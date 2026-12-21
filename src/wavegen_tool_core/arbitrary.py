"""Keysight volatile arbitrary-waveform and native sequence operations."""

from __future__ import annotations

from array import array
from collections.abc import Mapping
import csv
from dataclasses import dataclass
import json
import os
import re
import stat
import sys

from wavegen_tool_core._keysight_builtin import BUILTIN_ARBITRARY_PATHS
from wavegen_tool_core.capabilities import WavegenCapabilities
from wavegen_tool_core.errors import (
    VisaWriteError,
    WaveformParameterError,
    WaveformVerificationError,
)
from wavegen_tool_core.identity import SUPPORT_POLICY_MODE_PRODUCT
from wavegen_tool_core.transport import USB_TRANSPORT
from wavegen_tool_core.visa import (
    SYSTEM_ERROR_QUERY,
    IdentificationResult,
    ResourceManagerFactory,
    VisaSession,
    _capabilities_for_identity,
    _check_independent_channel_guard,
    _format_scpi_number,
    _normalize_finite_number,
    _normalize_load,
    _parse_error_queue_entry,
    _parse_status_number,
    _parse_status_output,
    _record_main_output,
    _require_hardware_free_model,
    _run_on_supported_instrument,
    _validate_channel,
    _validate_vpp_levels,
    _verify_configuration_readback,
)

_MIN_POINTS = 8
_MAX_POINTS = 16_000_000
# The 33500B datasheet measures a 1 MSa USB binary transfer at 13 s.
# Budget about 40 s for that amount of Float32 data, plus the session's base timeout.
_USB_UPLOAD_BYTES_PER_MS = 100
_MAX_CSV_ROW_BYTES = 256
_MAX_PREVIEW_POINTS = 10_000
_MAX_SEQUENCE_BYTES = 128 * 1024
_MAX_SEQUENCE_STEPS = 512
_MAX_REPEAT_COUNT = 1_000_000
_MAX_CATALOG_ENTRIES = 1024
_MAX_CATALOG_BYTES = 4 * 1024 * 1024
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,11}")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_PLAYBACK_FIELDS = frozenset({"name", "sample_rate_hz", "amplitude_vpp", "offset_v", "load"})
_SEQUENCE_FIELDS = _PLAYBACK_FIELDS | {"version", "trigger_source", "trigger_slope", "steps"}
_BUILTIN_NAME_ALIASES = {
    "EXPONENTIAL RISE": "EXP_RISE",
    "EXPONENTIAL FALL": "EXP_FALL",
    "D-LORENTZ": "D_LORENTZ",
    "NEGATIVE RAMP": "NEG_RAMP",
}
_ARGUMENT_FIELDS = {
    "upload-arbitrary": {"name", "path"},
    "configure-arbitrary": _PLAYBACK_FIELDS | {"load_builtin"},
    "configure-arbitrary-sequence": {"document"},
    "list-arbitrary-memory": set(),
    "clear-arbitrary-memory": {"confirm_clear"},
}
ARBITRARY_COMMANDS = frozenset(_ARGUMENT_FIELDS)


@dataclass(frozen=True)
class _Playback:
    name: str
    sample_rate_hz: float
    amplitude_vpp: float
    offset_v: float
    load: str


@dataclass(frozen=True)
class _Sequence:
    source: str
    slope: str | None
    steps: tuple[tuple[str, str, int], ...]

    def descriptor(self, name: str, waveforms: Mapping[str, str]) -> bytes:
        fields = [f'"{name}"']
        for waveform, mode, count in self.steps:
            fields.extend((f'"{waveforms[waveform]}"', str(count), mode, "lowAtStart", "4"))
        return ",".join(fields).encode("ascii")


def _open_regular(path: str, flags: int) -> int:
    # Avoid waiting on a named pipe or treating an instrument device as a local file.
    fd = os.open(path, flags | getattr(os, "O_NONBLOCK", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Expected a regular file.")
    except BaseException:
        os.close(fd)
        raise
    return fd


def _read_samples(path: object) -> array:
    samples = array("f")
    try:
        # Reject integer descriptors before open can bypass the regular-file opener.
        with open(os.fspath(path), "rb", opener=_open_regular) as stream:
            while line := stream.readline(_MAX_CSV_ROW_BYTES + 1):
                if len(samples) == _MAX_POINTS:
                    raise WaveformParameterError("Arbitrary CSV exceeds the 16 MSa input limit.")
                row = len(samples) + 1
                if len(line) > _MAX_CSV_ROW_BYTES:
                    raise WaveformParameterError(f"Arbitrary CSV row {row} is too long.")
                encoding = "utf-8-sig" if row == 1 else "utf-8"
                fields = next(csv.reader([line.decode(encoding)], strict=True))
                if len(fields) != 1 or not _NUMBER.fullmatch(fields[0].strip()):
                    raise WaveformParameterError(
                        f"Arbitrary CSV row {row} must contain one finite number."
                    )
                value = float(fields[0])
                if not -1.0 <= value <= 1.0:
                    raise WaveformParameterError(f"Arbitrary CSV row {row} must be within [-1, 1].")
                samples.append(value)
    except (OSError, TypeError, ValueError, csv.Error) as exc:
        raise WaveformParameterError("Could not read a valid UTF-8 arbitrary CSV file.") from exc
    if len(samples) < _MIN_POINTS:
        raise WaveformParameterError("Arbitrary CSV requires at least 8 samples.")
    return samples


@dataclass(frozen=True)
class ArbitraryCsvInspection:
    """Validated Float32 sample statistics and bounded indexed preview."""

    sample_count: int
    min_sample: float
    max_sample: float
    allocation_points: int
    preview_representation: str
    preview: tuple[tuple[int, float], ...]


def _allocation_points(sample_count: int) -> int:
    return (sample_count + 127) // 128 * 128


def inspect_arbitrary_csv(
    path: str | os.PathLike[str], *, preview_max_points: int = 2000,
) -> ArbitraryCsvInspection:
    """Inspect a local CSV without VISA, using the same parser as upload.

    Preview points are (zero-based sample index, Float32 value) pairs.
    A budget of zero disables preview; otherwise the budget is 4 to 10000.
    Large previews retain endpoints and each interior bucket's extrema in
    index order, with no more points than requested.
    """
    if type(preview_max_points) is not int or not (
        preview_max_points == 0 or 4 <= preview_max_points <= _MAX_PREVIEW_POINTS
    ):
        raise WaveformParameterError("CSV preview_max_points must be 0 or an integer from 4 to 10000.")
    samples = _read_samples(path)
    count = len(samples)
    if preview_max_points == 0:
        representation, preview = "none", ()
    elif count <= preview_max_points:
        representation, preview = "samples", tuple(enumerate(samples))
    else:
        representation = "min-max"
        points = [(0, samples[0])]
        buckets = (preview_max_points - 2) // 2
        for bucket in range(buckets):
            start = 1 + bucket * (count - 2) // buckets
            stop = 1 + (bucket + 1) * (count - 2) // buckets
            low = high = start
            low_value = high_value = samples[start]
            for index in range(start + 1, stop):
                value = samples[index]
                if value < low_value:
                    low, low_value = index, value
                if value > high_value:
                    high, high_value = index, value
            for index in sorted({low, high}):
                points.append((index, samples[index]))
        points.append((count - 1, samples[-1]))
        preview = tuple(points)
    return ArbitraryCsvInspection(
        count, min(samples), max(samples), _allocation_points(count),
        representation, preview,
    )


def read_arbitrary_sequence_file(path: str | os.PathLike[str]) -> dict[str, object]:
    """Read the bounded JSON document used by the Direct CLI."""
    try:
        with open(path, "rb", opener=_open_regular) as stream:
            raw = stream.read(_MAX_SEQUENCE_BYTES + 1)
        if len(raw) > _MAX_SEQUENCE_BYTES:
            raise WaveformParameterError("Arbitrary sequence JSON is too large.")
        document = json.loads(raw.decode("utf-8-sig"))
    except (OSError, TypeError, ValueError, RecursionError) as exc:
        raise WaveformParameterError("Could not read a valid UTF-8 sequence JSON file.") from exc
    if not isinstance(document, dict):
        raise WaveformParameterError("Sequence document must be a JSON object.")
    return document


def _name(value: object) -> str:
    if not isinstance(value, str) or not _NAME.fullmatch(value):
        raise WaveformParameterError(
            "Arbitrary name must start with an ASCII letter and contain at most "
            "12 letters, digits or underscores."
        )
    return value


def _playback(arguments: Mapping[str, object], *, name: str | None = None) -> _Playback:
    if name is None:
        name = _name(arguments.get("name"))
    rate = _normalize_finite_number(
        arguments.get("sample_rate_hz"), "sample rate", waveform="Arbitrary"
    )
    load = _normalize_load(arguments.get("load", "50"), waveform="Arbitrary")
    amplitude = _normalize_finite_number(
        arguments.get("amplitude_vpp"), "amplitude", waveform="Arbitrary"
    )
    offset = _normalize_finite_number(arguments.get("offset_v", 0), "offset", waveform="Arbitrary")
    _validate_vpp_levels(amplitude, offset, load, "Arbitrary")
    if rate < 1e-6:
        raise WaveformParameterError("Arbitrary sample rate must be at least 0.000001 Sa/s.")
    return _Playback(name, rate, amplitude, offset, load)


def _sequence(document: object) -> tuple[_Playback, _Sequence]:
    if not isinstance(document, Mapping) or document.keys() - _SEQUENCE_FIELDS:
        raise WaveformParameterError("Sequence document has invalid or unknown fields.")
    if type(document.get("version")) is not int or document["version"] != 1:
        raise WaveformParameterError("Sequence version must be the integer 1.")
    playback = _playback(document)
    source = document.get("trigger_source")
    if source not in ("bus", "external"):
        raise WaveformParameterError("Sequence trigger_source must be bus or external.")
    slope = document.get("trigger_slope", "positive" if source == "external" else None)
    if source == "bus" and "trigger_slope" in document:
        raise WaveformParameterError("Sequence trigger_slope requires the external trigger source.")
    if source == "external" and slope not in ("positive", "negative"):
        raise WaveformParameterError(
            "External sequence trigger_slope must be positive or negative."
        )
    steps = document.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= _MAX_SEQUENCE_STEPS:
        raise WaveformParameterError("Sequence must contain 1 to 512 steps.")
    normalized = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, Mapping) or step.keys() - {
            "waveform",
            "play_control",
            "repeat_count",
        }:
            raise WaveformParameterError(f"Sequence step {index} has invalid or unknown fields.")
        waveform = _name(step.get("waveform"))
        mode = step.get("play_control")
        if mode not in ("once", "repeat", "onceWaitTrig", "repeatTilTrig"):
            raise WaveformParameterError(f"Sequence step {index} has an unsupported play_control.")
        count = step.get("repeat_count")
        if mode == "repeat":
            if type(count) is not int or not 1 <= count <= _MAX_REPEAT_COUNT:
                raise WaveformParameterError(
                    f"Sequence step {index} requires repeat_count from 1 to 1000000."
                )
        elif "repeat_count" in step:
            raise WaveformParameterError(
                f"Sequence step {index} only supports repeat_count with repeat."
            )
        normalized.append((waveform, mode, count if mode == "repeat" else 0))
    return playback, _Sequence(source, slope, tuple(normalized))


def _check_capabilities(
    channel: int,
    capabilities: WavegenCapabilities,
    model: str,
    playback: _Playback | None,
) -> None:
    _validate_channel(channel, capabilities, model)
    limit = capabilities.max_arbitrary_sample_rate_hz
    if limit is None:
        raise WaveformParameterError(
            f"Keysight {model} does not support standard Arbitrary operations."
        )
    if playback is not None and playback.sample_rate_hz > limit:
        raise WaveformParameterError(
            f"Arbitrary sample rate exceeds {model}'s {_format_scpi_number(limit)} Sa/s limit."
        )


def _catalog(session: VisaSession, source: str) -> tuple[str, ...]:
    try:
        raw = session.query(f"{source}:DATA:VOLatile:CATalog?").strip()
        if len(raw) > _MAX_CATALOG_BYTES or "\n" in raw or "\r" in raw:
            raise ValueError
        entries = next(csv.reader([raw], skipinitialspace=True, strict=True))
        if entries == [""]:
            return ()
        if any(not 1 <= len(name) <= 255 or not name.isprintable() for name in entries):
            raise ValueError
        return tuple(entries)
    except Exception as exc:
        raise WaveformVerificationError("Could not read the volatile Arbitrary catalog.") from exc


def _lookup(catalog: tuple[str, ...], name: str, *, waveform_only: bool = False) -> str | None:
    accepted = {name.casefold() + suffix for suffix in ("", ".arb", ".barb", ".seq")}
    if waveform_only:
        accepted.remove(name.casefold() + ".seq")
    # Catalog names can include the original instrument drive and directory.
    matches = [
        entry for entry in catalog if re.split(r"[:/\\]", entry)[-1].casefold() in accepted
    ]
    if len(matches) > 1:
        raise WaveformVerificationError(f"Arbitrary memory contains ambiguous matches for {name}.")
    entry = next(iter(matches), None)
    if entry is not None and (not entry.isascii() or '"' in entry or ";" in entry):
        raise WaveformVerificationError(
            f"Arbitrary memory contains an unsafe catalog name for {name}."
        )
    return entry


def _lookup_builtin(catalog: tuple[str, ...], name: str, path: str) -> str | None:
    entry = _lookup(catalog, name)
    if entry is None:
        return None
    if entry.casefold() == path.casefold():
        return "full"
    if entry.casefold() == name.casefold():
        return "short"
    raise WaveformVerificationError(
        f"Arbitrary name {name} conflicts with a catalog entry of unconfirmed built-in origin."
    )


def _builtin_load_command(channel: int, path: str) -> str:
    return f'MMEMory:LOAD:DATA{channel} "{path}"'


def _count_query(session: VisaSession, command: str) -> int:
    try:
        response = session.query(command).strip()
        if not re.fullmatch(r"\+?[0-9]{1,10}", response):
            raise ValueError
        count = int(response)
        if count > _MAX_POINTS:
            raise ValueError
        return count
    except Exception as exc:
        raise WaveformVerificationError(
            "Could not verify the instrument's Arbitrary memory count."
        ) from exc


def _points_query(source: str, entry: str) -> str:
    argument = entry if _NAME.fullmatch(entry) else f'"{entry}"'
    return f"{source}:DATA:ATTRibute:POINts? {argument}"


def _require_no_error(session: VisaSession, *, before_write: bool = False) -> None:
    error = _parse_error_queue_entry(session.query(SYSTEM_ERROR_QUERY))
    if error.code:
        condition = "already contained" if before_write else "reported"
        raise WaveformVerificationError(f"Instrument {condition} SCPI error {error.code}.")


def _verify_builtin_source(
    session: VisaSession, source: str, name: str, path: str,
) -> None:
    message = (
        f"Arbitrary name {name} conflicts with a catalog entry of unconfirmed built-in origin."
    )
    try:
        selected = session.query(f"{source}:FUNCtion:ARBitrary?").strip()
    except Exception as exc:
        raise WaveformVerificationError(message) from exc
    if selected.casefold() != f'"{path}"'.casefold():
        raise WaveformVerificationError(message)
    try:
        error = _parse_error_queue_entry(session.query(SYSTEM_ERROR_QUERY))
    except Exception as exc:
        raise WaveformVerificationError(f"{message} Could not verify the SCPI error queue.") from exc
    if error.code:
        raise WaveformVerificationError(f"{message} Instrument reported SCPI error {error.code}.")


def _wait_for_completion(session: VisaSession) -> None:
    if session.query("*OPC?").strip() != "1":
        raise WaveformVerificationError("Arbitrary operation did not confirm completion.")


def _complete_write(session: VisaSession) -> None:
    _wait_for_completion(session)
    _require_no_error(session)


def _require_output_off(session: VisaSession, channel: int) -> None:
    _record_main_output(channel, None)
    state = _parse_status_output(session.query(f"OUTPut{channel}?"))
    _record_main_output(channel, state)
    if state != "off":
        raise WaveformVerificationError("Selected output must be OFF for this Arbitrary operation.")


def _require_sample_rate_uncoupled(session: VisaSession) -> None:
    try:
        state = session.query("RATE:COUPle:STATe?").strip().upper()
    except Exception as exc:
        raise WaveformVerificationError("Failed to query Arbitrary sample rate coupling.") from exc
    if state not in {"0", "OFF"}:
        raise WaveformVerificationError(
            "Arbitrary sample rate coupling must be confirmed off before configuring playback."
        )


def _binary_block(session: VisaSession, prefix: str, payload: bytes) -> bytes:
    length = str(len(payload))
    header = f"{prefix}#{len(length)}{length}".encode("ascii")
    termination = (session.write_termination or "\n").encode("ascii")
    return header + payload + termination


def _write_block(session: VisaSession, message: bytes) -> None:
    if session.write_raw(message) != len(message):
        raise OSError("Short VISA binary write.")


def _playback_commands(
    channel: int,
    name: str,
    playback: _Playback,
    sequence: _Sequence | None,
) -> tuple[str, ...]:
    source = f"SOURce{channel}"
    trigger = f"TRIGger{channel}"
    commands = (
        *(
            f"{source}:{mode}:STATe OFF"
            for mode in ("AM", "FM", "PM", "FSKey", "BPSK", "PWM", "BURSt", "SUM")
        ),
        f"{source}:FREQuency:MODE CW",
        f'{source}:FUNCtion:ARBitrary "{name}"',
        f"{source}:FUNCtion ARB",
        f"{source}:FUNCtion:ARBitrary:ADVance SRATe",
        f"OUTPut{channel}:LOAD {'50' if playback.load == '50' else 'INF'}",
        f"{source}:VOLTage:UNIT VPP",
        f"{source}:VOLTage {_format_scpi_number(playback.amplitude_vpp)}",
        f"{source}:VOLTage:OFFSet {_format_scpi_number(playback.offset_v)}",
        f"{source}:FUNCtion:ARBitrary:SRATe {_format_scpi_number(playback.sample_rate_hz)}",
    )
    if sequence is None:
        return commands
    if sequence.source == "bus":
        return (*commands, f"{trigger}:SOURce BUS")
    slope = "POSitive" if sequence.slope == "positive" else "NEGative"
    return (*commands, f"{trigger}:SOURce EXTernal", f"{trigger}:SLOPe {slope}")


def _plan(
    command: str,
    channel: int,
    source: str,
    name: str | None,
    playback: _Playback | None,
    sequence: _Sequence | None,
    builtin_path: str | None,
) -> tuple[str, ...]:
    if command == "list-arbitrary-memory":
        return (f"{source}:DATA:VOLatile:CATalog?", f"{source}:DATA:VOLatile:FREe?")
    if command == "upload-arbitrary":
        return (f"{source}:DATA:ARBitrary {name},<Float32 definite-length block>",)
    if command == "clear-arbitrary-memory":
        return (f"OUTPut{channel} OFF", f"{source}:DATA:VOLatile:CLEar")
    descriptor = (f"{source}:DATA:SEQuence <definite-length descriptor>",) if sequence else ()
    if builtin_path is not None:
        catalog = f"{source}:DATA:VOLatile:CATalog?"
        return (
            catalog,
            f"OUTPut{channel} OFF",
            _builtin_load_command(channel, builtin_path),
            catalog,
            *_playback_commands(channel, builtin_path, playback, None),
            f"{source}:FUNCtion:ARBitrary?",
        )
    return (
        f"OUTPut{channel} OFF",
        *descriptor,
        *_playback_commands(channel, name, playback, sequence),
    )


def _upload(
    session: VisaSession,
    source: str,
    channel: int,
    name: str,
    samples: array,
    *,
    transport: str,
) -> None:
    free = _count_query(session, f"{source}:DATA:VOLatile:FREe?")
    allocated_points = _allocation_points(len(samples))
    if allocated_points > free:
        raise WaveformParameterError(
            f"Arbitrary upload requires {allocated_points} allocated points but only {free} are available."
        )
    _require_output_off(session, channel)
    order = session.query("FORMat:BORDer?").strip().upper()
    if order not in {"NORM", "NORMAL", "SWAP", "SWAPPED"}:
        raise WaveformVerificationError("Could not resolve instrument binary byte order.")
    little_endian = order.startswith("SWAP")
    if (sys.byteorder == "little") != little_endian:
        samples.byteswap()
    _require_no_error(session, before_write=True)
    stage = "binary write"
    command = f"{source}:DATA:ARBitrary {name},<binary block>"
    scpi_error: int | None = None
    try:
        message = _binary_block(session, f"{source}:DATA:ARBitrary {name},", samples.tobytes())
        original_timeout = session.timeout if transport == USB_TRANSPORT else None
        completion_confirmed = False
        try:
            if original_timeout is not None:
                # The CSV point limit also bounds the extra time.
                bytes_per_ms = _USB_UPLOAD_BYTES_PER_MS
                transfer_ms = (len(message) + bytes_per_ms - 1) // bytes_per_ms
                session.timeout = original_timeout + transfer_ms
            _write_block(session, message)
            stage, command = "completion query", "*OPC?"
            _wait_for_completion(session)
            completion_confirmed = True
        finally:
            if original_timeout is not None:
                try:
                    session.timeout = original_timeout
                except Exception:
                    # A transfer failure remains the primary error.
                    if completion_confirmed:
                        stage, command = "VISA timeout restoration", "VI_ATTR_TMO_VALUE"
                        raise
        stage, command = "error queue query", SYSTEM_ERROR_QUERY
        error = _parse_error_queue_entry(session.query(SYSTEM_ERROR_QUERY))
        if error.code:
            scpi_error = error.code
            raise WaveformVerificationError(f"Instrument reported SCPI error {error.code}.")
        stage = "point count query"
        command = _points_query(source, name)
        points = _count_query(session, command)
        stage = "point count comparison"
        if points != len(samples):
            raise WaveformVerificationError("Uploaded point count did not match.")
    except Exception as exc:
        code = f", SCPI error {scpi_error}" if scpi_error is not None else ""
        raise VisaWriteError(
            f"Arbitrary upload failed during {stage} ({command}{code}). "
            "Volatile memory state may be uncertain.",
            output_state="off",
        ) from exc


def _apply_playback(
    session: VisaSession,
    context: IdentificationResult,
    source: str,
    channel: int,
    catalog: tuple[str, ...],
    playback: _Playback,
    sequence: _Sequence | None,
    *,
    builtin_path: str | None,
) -> bool:
    name = playback.name
    builtin_match = None
    if builtin_path is not None:
        builtin_match = _lookup_builtin(catalog, name, builtin_path)
        if builtin_match == "short":
            _verify_builtin_source(session, source, name, builtin_path)
    elif sequence is None:
        name = _lookup(catalog, name, waveform_only=True)
        if name is None:
            raise WaveformParameterError(
                "The named Arbitrary waveform is missing from the selected channel."
            )
    else:
        waveforms = {}
        for waveform in dict.fromkeys(step[0] for step in sequence.steps):
            entry = _lookup(catalog, waveform, waveform_only=True)
            if entry is None:
                raise WaveformParameterError(
                    f"Sequence waveform {waveform} is missing from the selected channel."
                )
            if _count_query(session, _points_query(source, entry)) < _MIN_POINTS:
                raise WaveformParameterError(f"Sequence waveform {waveform} has too few samples.")
            waveforms[waveform] = entry
    maximum = _parse_status_number(
        session.query(f"{source}:FUNCtion:ARBitrary:SRATe? MAXimum"),
        "Arbitrary maximum sample rate",
    )
    if playback.sample_rate_hz > maximum:
        raise WaveformParameterError(
            "Arbitrary sample rate exceeds the instrument's current limit."
        )
    _require_no_error(session, before_write=True)
    _record_main_output(channel, None)
    session.write(f"OUTPut{channel} OFF")
    _require_output_off(session, channel)
    loaded_builtin = builtin_path is not None and builtin_match is None
    if loaded_builtin:
        try:
            session.write(_builtin_load_command(channel, builtin_path))
            _complete_write(session)
            loaded_match = _lookup_builtin(_catalog(session, source), name, builtin_path)
            if loaded_match is None:
                raise WaveformVerificationError("Built-in waveform is missing after loading.")
        except Exception as exc:
            detail = f" {exc}" if isinstance(exc, WaveformVerificationError) else ""
            raise VisaWriteError(
                "Built-in Arbitrary load failed or could not be verified. "
                f"Volatile memory state may be uncertain.{detail}"
            ) from exc
        _require_output_off(session, channel)
    selection = builtin_path if builtin_path is not None else name
    if sequence is not None:
        try:
            message = _binary_block(
                session, f"{source}:DATA:SEQuence ", sequence.descriptor(name, waveforms)
            )
            _write_block(session, message)
            _complete_write(session)
        except Exception as exc:
            raise VisaWriteError(
                "Arbitrary sequence creation failed or could not be verified. Volatile memory state may be uncertain.",
                output_state="off",
            ) from exc
    for write in _playback_commands(channel, selection, playback, sequence):
        session.write(write)
    _complete_write(session)
    _require_output_off(session, channel)
    if builtin_path is not None:
        selected = session.query(f"{source}:FUNCtion:ARBitrary?").strip().casefold()
        if selected != f'"{builtin_path}"'.casefold():
            raise WaveformVerificationError("Selected Arbitrary waveform did not match the built-in.")
        _require_no_error(session)
    elif sequence is not None:
        catalog = _catalog(session, source)
        entry = _lookup(catalog, name)
        if entry is None or any(
            _lookup(catalog, waveform, waveform_only=True) is None for waveform in waveforms
        ):
            raise WaveformVerificationError(
                "Sequence or its waveform is missing from the Arbitrary catalog."
            )
        try:
            selected = session.query(f"{source}:FUNCtion:ARBitrary?").strip()
            if selected.startswith('"') and selected.endswith('"'):
                selected = selected[1:-1]
        except Exception as exc:
            raise WaveformVerificationError("Could not read the selected Arbitrary sequence.") from exc
        sequence_names = {name.casefold(), name.casefold() + ".seq"}
        if any(
            re.split(r"[:/\\]", value)[-1].casefold() not in sequence_names
            for value in (entry, selected)
        ):
            raise WaveformVerificationError(
                "Selected Arbitrary sequence did not match the requested name."
            )
        # Firmware may omit the path from either reply. When both replies
        # include it, the name alone cannot establish which sequence is selected.
        if all(re.search(r"[:/\\]", value) for value in (entry, selected)):
            catalog_path = entry.replace("\\", "/").casefold().removesuffix(".seq")
            selected_path = selected.replace("\\", "/").casefold().removesuffix(".seq")
            if catalog_path != selected_path:
                raise WaveformVerificationError(
                    "Selected Arbitrary sequence path did not match the catalog."
                )
        trigger = {f"TRIGger{channel}:SOURce": sequence.source}
        if sequence.slope is not None:
            trigger[f"TRIGger{channel}:SLOPe"] = sequence.slope
        _verify_configuration_readback(session, context, trigger, label="Arbitrary sequence")
        _require_no_error(session)
    return loaded_builtin


def run_arbitrary(
    command: str,
    arguments: Mapping[str, object],
    *,
    model: str | None = None,
    resource: str | None = None,
    backend: str | None = None,
    support_policy_mode: str = SUPPORT_POLICY_MODE_PRODUCT,
    expected_model_id: str | None = None,
    resource_manager_factory: ResourceManagerFactory | None = None,
) -> dict[str, object]:
    """Plan Arbitrary operations, or execute them on an admitted instrument."""
    if command not in ARBITRARY_COMMANDS:
        raise WaveformParameterError("Unknown Arbitrary operation.")
    if (model is None) == (resource is None):
        raise WaveformParameterError(
            "Arbitrary operations require either a planning model or a VISA resource."
        )
    if arguments.keys() - (_ARGUMENT_FIELDS[command] | {"channel"}):
        error = WaveformParameterError("Unsupported argument for this Arbitrary operation.")
        channel = arguments.get("channel", 1)
        if command == "clear-arbitrary-memory" and type(channel) is int:
            error.preflight_action = command
            error.affected_channel = channel
        raise error
    channel = _validate_channel(arguments.get("channel", 1))
    source = f"SOURce{channel}"
    playback = sequence = name = builtin_path = None
    if command == "configure-arbitrary":
        load_builtin = arguments.get("load_builtin", False)
        if type(load_builtin) is not bool:
            raise WaveformParameterError("load_builtin must be a boolean.")
        if load_builtin:
            requested = arguments.get("name")
            token = requested.upper() if isinstance(requested, str) and requested.isascii() else ""
            name = _BUILTIN_NAME_ALIASES.get(token, token)
            builtin_path = BUILTIN_ARBITRARY_PATHS.get(name)
            if builtin_path is None:
                raise WaveformParameterError(
                    "Unknown built-in Arbitrary name. Choose "
                    + ", ".join(BUILTIN_ARBITRARY_PATHS) + "."
                )
        playback = _playback(arguments, name=name)
        name = playback.name
    elif command == "configure-arbitrary-sequence":
        playback, sequence = _sequence(arguments.get("document"))
        name = playback.name
    elif command == "upload-arbitrary":
        name = _name(arguments.get("name"))
    elif command == "clear-arbitrary-memory" and arguments.get("confirm_clear") is not True:
        raise WaveformParameterError(
            "Clearing volatile Arbitrary memory requires explicit confirmation.",
            preflight_action=command, affected_channel=channel,
        )

    if model is not None:
        model_info, capabilities = _require_hardware_free_model(model, "Arbitrary")
        _check_capabilities(channel, capabilities, model_info.canonical_model, playback)

    samples = _read_samples(arguments.get("path")) if command == "upload-arbitrary" else None
    result = {"channel": channel, "status": "planned"}
    if name is not None:
        result["name"] = name
    if samples is not None:
        result["sample_count"] = len(samples)
    if playback is not None:
        result.update(
            sample_rate_hz=playback.sample_rate_hz,
            amplitude_vpp=playback.amplitude_vpp,
            offset_v=playback.offset_v,
            load=playback.load,
            output_state="off",
        )
    if sequence is not None:
        result.update(step_count=len(sequence.steps), trigger_source=sequence.source)
        if sequence.slope is not None:
            result["trigger_slope"] = sequence.slope
    if command == "clear-arbitrary-memory":
        result["output_state"] = "off"

    if model is not None:
        return dict(
            result,
            model=model_info.canonical_model,
            canonical_model_id=model_info.model_id,
            executed=False,
            commands=_plan(command, channel, source, name, playback, sequence, builtin_path),
        )

    def operate(session: VisaSession, context: IdentificationResult) -> None:
        capabilities = _capabilities_for_identity(context.identity)
        try:
            _check_capabilities(channel, capabilities, context.identity.model, playback)
        except WaveformParameterError as exc:
            if command == "clear-arbitrary-memory":
                exc.preflight_action = command
                exc.affected_channel = channel
            raise
        if command == "list-arbitrary-memory":
            catalog = _catalog(session, source)
            result.update(
                names=catalog[:_MAX_CATALOG_ENTRIES],
                catalog_truncated=len(catalog) > _MAX_CATALOG_ENTRIES,
                free_points=_count_query(session, f"{source}:DATA:VOLatile:FREe?"),
            )
            return
        try:
            _check_independent_channel_guard(session, capabilities, context)
        except WaveformVerificationError as exc:
            # Record the pre-write stage here, before even the OFF write.
            if command == "clear-arbitrary-memory":
                exc.preflight_action = command
                exc.affected_channel = channel
            raise
        if playback is not None and capabilities.channel_count > 1:
            _require_sample_rate_uncoupled(session)
        if command == "clear-arbitrary-memory":
            # Reading the error queue consumes an entry. Reject a prior
            # error here so it cannot be attributed to the destructive write.
            _require_no_error(session, before_write=True)
            _record_main_output(channel, None)
            session.write(f"OUTPut{channel} OFF")
            _require_output_off(session, channel)
            session.write(f"{source}:DATA:VOLatile:CLEar")
            _complete_write(session)
            _require_output_off(session, channel)
            return
        catalog = _catalog(session, source)
        if (samples is not None or sequence is not None) and _lookup(catalog, name) is not None:
            raise WaveformParameterError(
                f"Arbitrary name {name} already exists. Explicitly clear volatile memory before reusing it."
            )
        if samples is not None:
            _upload(session, source, channel, name, samples, transport=context.transport)
            result["output_state"] = "off"
        else:
            loaded_builtin = _apply_playback(
                session, context, source, channel, catalog, playback, sequence,
                builtin_path=builtin_path,
            )
            if builtin_path is not None:
                result["builtin_loaded"] = loaded_builtin

    identity, _ = _run_on_supported_instrument(
        resource,
        backend,
        operate,
        support_policy_mode=support_policy_mode,
        expected_model_id=expected_model_id,
        resource_manager_factory=resource_manager_factory,
        output_state_after_operation=result.get("output_state"),
    )
    return dict(
        result,
        status="completed",
        executed=True,
        model=identity.identity.model,
        canonical_model_id=identity.identity.canonical_model_id,
        manufacturer=identity.identity.manufacturer,
        backend=identity.backend,
        transport=identity.transport,
    )

"""Minimal stateful Keysight 33521B and multi-channel simulator."""

from __future__ import annotations

import csv
from copy import deepcopy
from dataclasses import dataclass, field as dataclass_field
import re
import math

from wavegen_tool_core._keysight_builtin import BUILTIN_ARBITRARY_PATHS
from wavegen_tool_core._modulation_shapes import MODULATION_SHAPE_SCPI
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.identity import (
    CANONICAL_MODEL_ID,
    ModelInfo,
    model_info_for_model_id,
)


SIMULATED_33521B_RESOURCE = "USB0::SIM::33521B::INSTR"
_ARBITRARY_CAPACITY = 1_000_000
_ARBITRARY_SEQUENCE_CAPACITY = 512
_DEFAULT_ARBITRARY_NAME = BUILTIN_ARBITRARY_PATHS["EXP_RISE"]
_DEFAULT_ARBITRARY_POINTS = 40
_BUILTIN_ARBITRARY_POINTS = 128  # Synthetic allocation for catalog operations.
_BARE_ARBITRARY_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,11}")
_MODULATION_FUNCTIONS = frozenset(value.casefold() for value in MODULATION_SHAPE_SCPI.values())
SIMULATED_33521B_IDN = "KEYSIGHT TECHNOLOGIES,33521B,SIM000001,1.0"


@dataclass
class SimulatedChannelState:
    """Channel-specific waveform state for simulated instruments."""

    bus_triggers: int = 0
    combine_source: str = "NONE"
    output_enabled: bool = False
    output_load: str = "50"
    output_polarity: str = "normal"
    sync_mode: str = "NORM"
    sync_polarity: str = "NORM"
    voltage_limit_low: float = -5.0
    voltage_limit_high: float = 5.0
    voltage_limit_enabled: bool = False
    autorange_enabled: bool = True
    voltage_unit: str = "VPP"
    active_function: str = "SIN"
    frequency_hz: float = 1000.0
    frequency_mode: str = "CW"
    list_frequencies_hz: tuple[float, ...] = ()
    list_dwell_s: float = 1.0
    list_runs: int = 0
    sweep_start_frequency_hz: float = 1000.0
    sweep_stop_frequency_hz: float = 10000.0
    sweep_spacing: str = "linear"
    sweep_time_s: float = 1.0
    sweep_hold_time_s: float = 0.0
    sweep_return_time_s: float = 0.0
    trigger_source: str = "immediate"
    trigger_timer_s: float = 1.0
    trigger_delay_s: float = 0.0
    trigger_count: int = 1
    continuous_trigger: bool = True
    burst_trigger_slope: str = "positive"
    phase_deg: float = 0.0
    amplitude_vpp: float = 0.1
    offset_v: float = 0.0
    square_duty_cycle_percent: float = 50.0
    ramp_symmetry_percent: float = 100.0
    pulse_width_s: float = 0.0001
    pulse_edge_time_s: float | None = 1e-8
    pulse_leading_edge_s: float = 1e-8
    pulse_trailing_edge_s: float = 1e-8
    noise_bandwidth_hz: float = 100000.0
    prbs_bit_rate_bps: float = 1000000.0
    prbs_pattern: str = "PN7"
    prbs_edge_time_s: float = 8.4e-9
    am_enabled: bool = False
    am_type: str = "normal"
    am_source: str = "internal"
    am_internal_function: str = "sine"
    am_internal_frequency_hz: float = 100.0
    am_depth_percent: float = 100.0
    fm_enabled: bool = False
    fm_source: str = "internal"
    fm_internal_function: str = "sine"
    fm_internal_frequency_hz: float = 10.0
    fm_deviation_hz: float = 100.0
    pm_enabled: bool = False
    pm_source: str = "internal"
    pm_internal_function: str = "sine"
    pm_internal_frequency_hz: float = 10.0
    pm_deviation_deg: float = 180.0
    fsk_enabled: bool = False
    fsk_source: str = "internal"
    fsk_hop_frequency_hz: float = 100.0
    fsk_rate_hz: float = 10.0
    bpsk_enabled: bool = False
    bpsk_source: str = "internal"
    bpsk_phase_shift_deg: float = 180.0
    bpsk_rate_hz: float = 10.0
    pwm_enabled: bool = False
    pwm_source: str = "internal"
    pwm_internal_function: str = "sine"
    pwm_internal_frequency_hz: float = 10.0
    pwm_deviation_s: float = 1e-6
    sum_enabled: bool = False
    sum_source: str = "internal"
    sum_internal_function: str = "sine"
    sum_internal_frequency_hz: float = 100.0
    sum_amplitude_percent: float = 0.1
    burst_enabled: bool = False
    burst_mode: str = "triggered"
    burst_gate_polarity: str = "normal"
    burst_count: int = 1
    burst_period_s: float = 1.0
    burst_phase_deg: float = 0.0
    arbitrary_points: dict[str, int] = dataclass_field(default_factory=dict)
    arbitrary_sequences: dict[str, tuple[tuple[str, int, str, str, int], ...]] = dataclass_field(
        default_factory=dict
    )
    selected_arbitrary: str | None = None
    arbitrary_sample_rate_hz: float = 40_000.0
    arbitrary_sample_advance: str = "SRATe"
    arbitrary_bus_triggers: int = 0
    arbitrary_catalog_short_names: bool = False

    @property
    def arbitrary_free_points(self) -> int:
        return _ARBITRARY_CAPACITY - sum(
            (points + 127) // 128 * 128 for points in self.arbitrary_points.values()
        )

    def clear_arbitrary_memory(self) -> None:
        self.arbitrary_points.clear()
        self.arbitrary_points[_DEFAULT_ARBITRARY_NAME] = _DEFAULT_ARBITRARY_POINTS
        self.arbitrary_sequences.clear()
        self.selected_arbitrary = _DEFAULT_ARBITRARY_NAME
        self.arbitrary_bus_triggers = 0


class Simulated33521BState:
    """Process-local state for registered simulated models (CH1 & CH2)."""

    def __init__(
        self,
        output_enabled: bool = False,
        output_load: str = "50",
        voltage_unit: str = "VPP",
        active_function: str = "SIN",
        frequency_hz: float = 1000.0,
        frequency_mode: str = "CW",
        sweep_start_frequency_hz: float = 1000.0,
        sweep_stop_frequency_hz: float = 10000.0,
        sweep_spacing: str = "linear",
        sweep_time_s: float = 1.0,
        sweep_hold_time_s: float = 0.0,
        sweep_return_time_s: float = 0.0,
        trigger_source: str = "immediate",
        trigger_timer_s: float = 1.0,
        phase_deg: float = 0.0,
        amplitude_vpp: float = 0.1,
        offset_v: float = 0.0,
        square_duty_cycle_percent: float = 50.0,
        ramp_symmetry_percent: float = 100.0,
        pulse_width_s: float = 0.0001,
        pulse_edge_time_s: float | None = 1e-8,
        pulse_leading_edge_s: float = 1e-8,
        pulse_trailing_edge_s: float = 1e-8,
        noise_bandwidth_hz: float = 100000.0,
        prbs_bit_rate_bps: float = 1000000.0,
        prbs_pattern: str = "PN7",
        prbs_edge_time_s: float = 8.4e-9,
        frequency_coupling: bool = False,
        voltage_coupling: bool = False,
        tracking: str = "OFF",
        error_queue: list[str] | None = None,
        model_id: str = CANONICAL_MODEL_ID,
        angle_unit: str = "DEG",
    ) -> None:
        self.angle_unit = angle_unit
        self.sync_enabled = False
        self.sync_source_channel = 1
        self.channels = {
            1: SimulatedChannelState(
                output_enabled=output_enabled,
                output_load=output_load,
                voltage_unit=voltage_unit,
                active_function=active_function,
                frequency_hz=frequency_hz,
                frequency_mode=frequency_mode,
                sweep_start_frequency_hz=sweep_start_frequency_hz,
                sweep_stop_frequency_hz=sweep_stop_frequency_hz,
                sweep_spacing=sweep_spacing,
                sweep_time_s=sweep_time_s,
                sweep_hold_time_s=sweep_hold_time_s,
                sweep_return_time_s=sweep_return_time_s,
                trigger_source=trigger_source,
                trigger_timer_s=trigger_timer_s,
                phase_deg=phase_deg,
                amplitude_vpp=amplitude_vpp,
                offset_v=offset_v,
                square_duty_cycle_percent=square_duty_cycle_percent,
                ramp_symmetry_percent=ramp_symmetry_percent,
                pulse_width_s=pulse_width_s,
                pulse_edge_time_s=pulse_edge_time_s,
                pulse_leading_edge_s=pulse_leading_edge_s,
                pulse_trailing_edge_s=pulse_trailing_edge_s,
                noise_bandwidth_hz=noise_bandwidth_hz,
                prbs_bit_rate_bps=prbs_bit_rate_bps,
                prbs_pattern=prbs_pattern,
                prbs_edge_time_s=prbs_edge_time_s,
            ),
            2: SimulatedChannelState(),
        }
        self.frequency_coupling = frequency_coupling
        self.frequency_coupling_mode = "RAT"
        self.frequency_coupling_ratio = 1.0
        self.frequency_coupling_offset = 0.0
        self.phase_sync_count = 0
        self.voltage_coupling = voltage_coupling
        self.tracking = tracking
        # The 33510B and 33512B report tracking only on the reference channel. Keep
        # that record apart from the Sync source, which can move on its own.
        self.tracking_reference_channel = 1
        self.error_queue = error_queue if error_queue is not None else []
        self.model_id = model_id
        _require_model_info(self.model_id)
        capabilities = capabilities_for_model_id(self.model_id)
        if capabilities is not None and capabilities.max_arbitrary_sample_rate_hz is not None:
            for channel_number in range(1, capabilities.channel_count + 1):
                self.channels[channel_number].clear_arbitrary_memory()

    @property
    def ch1(self) -> SimulatedChannelState:
        return self.channels[1]

    @property
    def ch2(self) -> SimulatedChannelState:
        return self.channels[2]

    @property
    def model_info(self) -> ModelInfo:
        return _require_model_info(self.model_id)

    @property
    def resource_name(self) -> str:
        return f"USB0::SIM::{self.model_info.canonical_model}::INSTR"

    @property
    def idn_response(self) -> str:
        return (
            "KEYSIGHT TECHNOLOGIES,"
            f"{self.model_info.canonical_model},SIM000001,1.0"
        )

    # Delegating properties for backward-compatible Channel 1 access:
    @property
    def output_enabled(self) -> bool:
        return self.ch1.output_enabled

    @output_enabled.setter
    def output_enabled(self, value: bool) -> None:
        self.ch1.output_enabled = value

    @property
    def output_load(self) -> str:
        return self.ch1.output_load

    @output_load.setter
    def output_load(self, value: str) -> None:
        self.ch1.output_load = value

    @property
    def voltage_unit(self) -> str:
        return self.ch1.voltage_unit

    @voltage_unit.setter
    def voltage_unit(self, value: str) -> None:
        self.ch1.voltage_unit = value

    @property
    def active_function(self) -> str:
        return self.ch1.active_function

    @active_function.setter
    def active_function(self, value: str) -> None:
        self.ch1.active_function = value

    @property
    def frequency_hz(self) -> float:
        return self.ch1.frequency_hz

    @frequency_hz.setter
    def frequency_hz(self, value: float) -> None:
        self.ch1.frequency_hz = value

    @property
    def frequency_mode(self) -> str:
        return self.ch1.frequency_mode

    @frequency_mode.setter
    def frequency_mode(self, value: str) -> None:
        self.ch1.frequency_mode = value

    @property
    def sweep_start_frequency_hz(self) -> float:
        return self.ch1.sweep_start_frequency_hz

    @sweep_start_frequency_hz.setter
    def sweep_start_frequency_hz(self, value: float) -> None:
        self.ch1.sweep_start_frequency_hz = value

    @property
    def sweep_stop_frequency_hz(self) -> float:
        return self.ch1.sweep_stop_frequency_hz

    @sweep_stop_frequency_hz.setter
    def sweep_stop_frequency_hz(self, value: float) -> None:
        self.ch1.sweep_stop_frequency_hz = value

    @property
    def sweep_spacing(self) -> str:
        return self.ch1.sweep_spacing

    @sweep_spacing.setter
    def sweep_spacing(self, value: str) -> None:
        self.ch1.sweep_spacing = value

    @property
    def sweep_time_s(self) -> float:
        return self.ch1.sweep_time_s

    @sweep_time_s.setter
    def sweep_time_s(self, value: float) -> None:
        self.ch1.sweep_time_s = value

    @property
    def sweep_hold_time_s(self) -> float:
        return self.ch1.sweep_hold_time_s

    @sweep_hold_time_s.setter
    def sweep_hold_time_s(self, value: float) -> None:
        self.ch1.sweep_hold_time_s = value

    @property
    def sweep_return_time_s(self) -> float:
        return self.ch1.sweep_return_time_s

    @sweep_return_time_s.setter
    def sweep_return_time_s(self, value: float) -> None:
        self.ch1.sweep_return_time_s = value

    @property
    def trigger_source(self) -> str:
        return self.ch1.trigger_source

    @trigger_source.setter
    def trigger_source(self, value: str) -> None:
        self.ch1.trigger_source = value

    @property
    def trigger_timer_s(self) -> float:
        return self.ch1.trigger_timer_s

    @trigger_timer_s.setter
    def trigger_timer_s(self, value: float) -> None:
        self.ch1.trigger_timer_s = value

    @property
    def phase_deg(self) -> float:
        return self.ch1.phase_deg

    @phase_deg.setter
    def phase_deg(self, value: float) -> None:
        self.ch1.phase_deg = value

    @property
    def amplitude_vpp(self) -> float:
        return self.ch1.amplitude_vpp

    @amplitude_vpp.setter
    def amplitude_vpp(self, value: float) -> None:
        self.ch1.amplitude_vpp = value

    @property
    def offset_v(self) -> float:
        return self.ch1.offset_v

    @offset_v.setter
    def offset_v(self, value: float) -> None:
        self.ch1.offset_v = value

    @property
    def square_duty_cycle_percent(self) -> float:
        return self.ch1.square_duty_cycle_percent

    @square_duty_cycle_percent.setter
    def square_duty_cycle_percent(self, value: float) -> None:
        self.ch1.square_duty_cycle_percent = value

    @property
    def ramp_symmetry_percent(self) -> float:
        return self.ch1.ramp_symmetry_percent

    @ramp_symmetry_percent.setter
    def ramp_symmetry_percent(self, value: float) -> None:
        self.ch1.ramp_symmetry_percent = value

    @property
    def pulse_width_s(self) -> float:
        return self.ch1.pulse_width_s

    @pulse_width_s.setter
    def pulse_width_s(self, value: float) -> None:
        self.ch1.pulse_width_s = value

    @property
    def pulse_edge_time_s(self) -> float | None:
        return self.ch1.pulse_edge_time_s

    @pulse_edge_time_s.setter
    def pulse_edge_time_s(self, value: float | None) -> None:
        self.ch1.pulse_edge_time_s = value

    @property
    def pulse_leading_edge_s(self) -> float:
        return self.ch1.pulse_leading_edge_s

    @pulse_leading_edge_s.setter
    def pulse_leading_edge_s(self, value: float) -> None:
        self.ch1.pulse_leading_edge_s = value

    @property
    def pulse_trailing_edge_s(self) -> float:
        return self.ch1.pulse_trailing_edge_s

    @pulse_trailing_edge_s.setter
    def pulse_trailing_edge_s(self, value: float) -> None:
        self.ch1.pulse_trailing_edge_s = value

    @property
    def noise_bandwidth_hz(self) -> float:
        return self.ch1.noise_bandwidth_hz

    @noise_bandwidth_hz.setter
    def noise_bandwidth_hz(self, value: float) -> None:
        self.ch1.noise_bandwidth_hz = value

    @property
    def prbs_bit_rate_bps(self) -> float:
        return self.ch1.prbs_bit_rate_bps

    @prbs_bit_rate_bps.setter
    def prbs_bit_rate_bps(self, value: float) -> None:
        self.ch1.prbs_bit_rate_bps = value

    @property
    def prbs_pattern(self) -> str:
        return self.ch1.prbs_pattern

    @prbs_pattern.setter
    def prbs_pattern(self, value: str) -> None:
        self.ch1.prbs_pattern = value

    @property
    def prbs_edge_time_s(self) -> float:
        return self.ch1.prbs_edge_time_s

    @prbs_edge_time_s.setter
    def prbs_edge_time_s(self, value: float) -> None:
        self.ch1.prbs_edge_time_s = value


class SimulatedResourceManagerFactory:
    """Explicit hardware-free factory context for one simulator state."""

    def __init__(self, state: Simulated33521BState) -> None:
        self.state = state

    @property
    def model_id(self) -> str:
        return self.state.model_id

    @property
    def resource_name(self) -> str:
        return self.state.resource_name

    def __call__(self, _pyvisa_library: str) -> SimulatedResourceManager:
        return SimulatedResourceManager(self.state)


class SimulatedResourceManager:
    """Small ResourceManager facade backed by one shared simulator state."""

    def __init__(self, state: Simulated33521BState | None = None) -> None:
        self.state = state or Simulated33521BState()
        self.closed = False

    def list_resources(self) -> tuple[str, ...]:
        self._ensure_open()
        return (self.state.resource_name,)

    def open_resource(
        self,
        resource_name: str,
        **kwargs: object,
    ) -> SimulatedResource:
        self._ensure_open()
        if resource_name != self.state.resource_name:
            raise ValueError("Unsupported simulated VISA resource.")
        return SimulatedResource(self.state)

    def close(self) -> None:
        self.closed = True

    def _ensure_open(self) -> None:
        if self.closed:
            raise RuntimeError("Simulated ResourceManager is closed.")


class SimulatedResource:
    """Minimum PyVISA-like session surface used by Wavegen Tool Core."""

    def __init__(self, state: Simulated33521BState) -> None:
        self.state = state
        self.timeout = 5000
        self.baud_rate = 9600
        self.read_termination: str | None = None
        self.write_termination: str | None = None
        self.writes: list[str] = []
        self.queries: list[str] = []
        self.closed = False

    def write(self, command: str) -> int:
        self._ensure_open()
        self._apply_write(command)
        self.writes.append(command)
        return len(command)

    def write_raw(self, message: bytes) -> int:
        self._ensure_open()
        match = re.match(rb'(SOURce[12]:DATA:(ARBitrary ([A-Za-z0-9_]+),|SEQuence ))#([1-9])', message)
        if match is None:
            raise ValueError("Unsupported simulated binary command.")
        header_end = match.end() + int(match[4])
        size = int(message[match.end():header_end])
        payload_end = header_end + size
        termination = (self.write_termination or "\n").encode("ascii")
        if message[payload_end:] != termination:
            raise ValueError("Invalid simulated binary block length or termination.")
        prefix = match[1].decode("ascii").strip()
        _, channel = self._target_channel_and_state(prefix)
        if match[3] is not None:
            name = match[3].decode("ascii")
            points, remainder = divmod(size, 4)
            if remainder or points < 8 or (points + 127) // 128 * 128 > channel.arbitrary_free_points:
                raise ValueError("Invalid simulated Arbitrary upload size.")
            self._check_arbitrary_duplicate(channel, name)
            channel.arbitrary_points[name] = points
        else:
            name, *fields = next(csv.reader([message[header_end:payload_end].decode("ascii")]))
            if not fields or len(fields) % 5:
                raise ValueError("Invalid simulated Arbitrary sequence descriptor.")
            self._check_arbitrary_duplicate(channel, name)
            used_steps = sum(len(steps) for steps in channel.arbitrary_sequences.values())
            if used_steps + len(fields) // 5 > _ARBITRARY_SEQUENCE_CAPACITY:
                raise ValueError("Simulated Arbitrary sequence memory has insufficient free steps.")
            steps = []
            for waveform, count, mode, marker, point in zip(
                fields[::5], fields[1::5], fields[2::5], fields[3::5], fields[4::5]
            ):
                waveform = _resolve_short_builtin_name(channel, waveform)
                points = channel.arbitrary_points.get(waveform, 0)
                if not 4 <= int(point) <= points - 3:
                    raise ValueError("Invalid simulated Arbitrary sequence segment or marker point.")
                steps.append((waveform, int(count), mode, marker, int(point)))
            channel.arbitrary_sequences[name] = tuple(steps)
        self.writes.append(f"{prefix}<binary block>")
        return len(message)

    @staticmethod
    def _check_arbitrary_duplicate(channel: SimulatedChannelState, name: str) -> None:
        names = (*channel.arbitrary_points, *channel.arbitrary_sequences)
        if any(existing.casefold() == name.casefold() for existing in names):
            raise ValueError("Duplicate simulated Arbitrary name.")

    def query(self, command: str) -> str:
        self._ensure_open()
        response = self._query_response(command)
        self.queries.append(command)
        return response

    def close(self) -> None:
        self.closed = True

    def _ensure_open(self) -> None:
        if self.closed:
            raise RuntimeError("Simulated VISA session is closed.")

    def _target_channel_and_state(
        self,
        command: str,
    ) -> tuple[int, SimulatedChannelState]:
        capabilities = capabilities_for_model_id(self.state.model_id)
        max_channels = capabilities.channel_count if capabilities else 1

        if "2" in command.split(":")[0] or "2" in command.split()[0]:
            ch = 2
        else:
            ch = 1

        if ch > max_channels:
            raise ValueError("Unsupported simulated SCPI command for model channel count.")
        return ch, self.state.channels[ch]

    def _apply_write(self, command: str) -> None:
        if command == "PHASe:SYNChronize":
            self.state.phase_sync_count += 1
            return
        caps = capabilities_for_model_id(self.state.model_id)
        if caps.channel_count == 2:
            if self._apply_dual_write(command):
                return
        self._apply_channel_write(command)
        if caps.channel_count != 2 or command == "*TRG":
            return
        # Tracking and coupling are native persistent instrument settings. Only
        # propagate channel-specific writes, not independent connector control.
        if not command.startswith(("SOURce1:", "SOURce2:", "OUTPut1:LOAD ", "OUTPut2:LOAD ")):
            return
        ch, _ = self._target_channel_and_state(command)
        if self.state.tracking != "OFF":
            self._copy_tracking(ch)
        elif self.state.frequency_coupling and command.startswith(f"SOURce{ch}:FREQuency "):
            self._couple_frequency(ch)
        if self.state.voltage_coupling and (
            command.startswith(f"SOURce{ch}:VOLTage ") or
            command.startswith(f"SOURce{ch}:VOLTage:OFFSet ") or
            command.startswith(f"SOURce{ch}:VOLTage:UNIT ") or
            command.startswith(f"SOURce{ch}:VOLTage:RANGe:AUTO ") or
            command.startswith(f"OUTPut{ch}:LOAD ")
        ):
            self._couple_voltage(ch)

    def _couple_frequency(self, ch):
        state = self.state
        f = state.channels[ch].frequency_hz
        if state.frequency_coupling_mode == "RAT":
            other = f * state.frequency_coupling_ratio if ch == 1 else f / state.frequency_coupling_ratio
        else:
            other = f + state.frequency_coupling_offset if ch == 1 else f - state.frequency_coupling_offset
        state.channels[3-ch].frequency_hz = other

    def _couple_voltage(self, ch):
        source, other = self.state.channels[ch], self.state.channels[3-ch]
        for key in ("amplitude_vpp", "offset_v", "output_load", "voltage_unit", "autorange_enabled"):
            setattr(other, key, getattr(source, key))

    def _copy_tracking(self, ch):
        source, other = self.state.channels[ch], self.state.channels[3-ch]
        # Programmed safety limits and connector enable remain explicit.
        for key in source.__dataclass_fields__:
            if key in {"output_enabled", "voltage_limit_low", "voltage_limit_high",
                       "voltage_limit_enabled", "combine_source", "bus_triggers",
                       "arbitrary_bus_triggers"}:
                continue
            setattr(other, key, deepcopy(getattr(source, key)))
        if self.state.tracking == "INV":
            other.output_polarity = "inverted" if source.output_polarity == "normal" else "normal"

    def _apply_dual_write(self, command: str) -> bool:
        match = re.fullmatch(r"SOURce([12]):(FREQuency:COUPle:(?:STATe|MODE|RATio|OFFSet)|VOLTage:COUPle:STATe|TRACk|COMBine:FEED) (.+)", command)
        if not match:
            match = re.fullmatch(r"SOURce([12]):(AM|FM|PM|PWM|SUM):SOURce (CH[12])", command)
            if match:
                ch, mode, source = match.groups()
                setattr(self.state.channels[int(ch)], mode.lower() + "_source", source.lower())
                return True
            return False
        ch, header, value = match.groups()
        ch = int(ch)
        state = self.state
        if header == "FREQuency:COUPle:STATe":
            state.frequency_coupling = value == "ON"
            if state.frequency_coupling:
                self._couple_frequency(ch)
        elif header == "FREQuency:COUPle:MODE":
            state.frequency_coupling_mode = "RAT" if value == "RATio" else "OFFS"
        elif header == "FREQuency:COUPle:RATio":
            ratio = _parse_finite_number(value)
            state.frequency_coupling_ratio = ratio if ch == 1 else 1 / ratio
            if state.frequency_coupling:
                self._couple_frequency(ch)
        elif header == "FREQuency:COUPle:OFFSet":
            offset = _parse_finite_number(value)
            state.frequency_coupling_offset = offset if ch == 1 else -offset
            if state.frequency_coupling:
                self._couple_frequency(ch)
        elif header == "VOLTage:COUPle:STATe":
            state.voltage_coupling = value == "ON"
            if state.voltage_coupling:
                self._couple_voltage(1)
        elif header == "TRACk":
            # In the 33510B/33512B simulator only the reference channel can release tracking;
            # an OFF write to the follower leaves it active, so a release
            # addressed to the wrong reference fails verification instead of
            # modelling unconfirmed hardware behavior as success.
            if (value == "OFF" and state.model_id in {"keysight-33510b", "keysight-33512b"}
                    and state.tracking != "OFF"
                    and ch != state.tracking_reference_channel):
                return True
            state.tracking = "INV" if value == "INVerted" else value
            if state.tracking != "OFF":
                state.tracking_reference_channel = ch
                state.sync_source_channel = ch
                state.frequency_coupling = state.voltage_coupling = False
                for channel in state.channels.values():
                    channel.combine_source = "NONE"
                self._copy_tracking(ch)
        elif header == "COMBine:FEED":
            state.channels[ch].combine_source = value
        return True

    def _apply_channel_write(self, command: str) -> None:
        if command in {"OUTPut:SYNC ON", "OUTPut:SYNC OFF"}:
            self.state.sync_enabled = command.endswith(" ON")
            return
        if command in {"OUTPut:SYNC:SOURce CH1", "OUTPut:SYNC:SOURce CH2"}:
            source_channel = int(command[-1])
            self._target_channel_and_state(f"OUTPut{source_channel}")
            self.state.sync_source_channel = source_channel
            return
        if command == "*TRG":
            for channel in self.state.channels.values():
                if channel.output_enabled and channel.trigger_source == "bus" and (
                    channel.burst_enabled or channel.frequency_mode in {"LIST", "SWE", "SWEEP", "SWEep"}
                ):
                    channel.bus_triggers += 1
                if (
                    channel.output_enabled and channel.active_function == "ARB"
                    and channel.trigger_source == "bus"
                    and channel.selected_arbitrary in channel.arbitrary_sequences
                ):
                    channel.arbitrary_bus_triggers += 1
            return
        if command == "UNIT:ANGLe DEGree":
            self.state.angle_unit = "DEG"
            return
        if command in {
            "SOURce1:FUNCtion:PULSe:HOLD WIDTh",
            "SOURce2:FUNCtion:PULSe:HOLD WIDTh",
        }:
            # Ensure channel 2 validation check if SOURce2
            if "SOURce2" in command:
                self._target_channel_and_state(command)
            return

        if command.startswith("SOURce1:FUNCtion:PULSe:TRANsition:BOTH MINimum"):
            ch_state = self.state.ch1
            ch_state.pulse_edge_time_s = 8.4e-9
            ch_state.pulse_leading_edge_s = 8.4e-9
            ch_state.pulse_trailing_edge_s = 8.4e-9
            return
        if command.startswith("SOURce2:FUNCtion:PULSe:TRANsition:BOTH MINimum"):
            _, ch_state = self._target_channel_and_state(command)
            ch_state.pulse_edge_time_s = 8.4e-9
            ch_state.pulse_leading_edge_s = 8.4e-9
            ch_state.pulse_trailing_edge_s = 8.4e-9
            return

        ch_num, ch_state = self._target_channel_and_state(command)
        prefix_ch = f"{ch_num}"

        source = f"SOURce{prefix_ch}"
        if command == f"INITiate{prefix_ch}:IMMediate":
            if (
                ch_state.frequency_mode != "LIST" or not ch_state.output_enabled
                or ch_state.continuous_trigger or ch_state.trigger_source != "immediate"
                or ch_state.trigger_count != len(ch_state.list_frequencies_hz)
                or not ch_state.list_frequencies_hz or ch_state.trigger_delay_s != 0
                or ch_state.frequency_hz != ch_state.list_frequencies_hz[0]
            ):
                raise ValueError("Invalid simulated single-pass frequency list.")
            # The simulator records initiation without emulating analog timing.
            ch_state.list_runs += 1
            return
        count_prefix = f"TRIGger{prefix_ch}:COUNt "
        if command.startswith(count_prefix):
            ch_state.trigger_count = int(command[len(count_prefix):])
            return
        if command.startswith(f"MMEMory:LOAD:DATA{prefix_ch} "):
            path = command.split(" ", 1)[1].strip('"')
            if path not in BUILTIN_ARBITRARY_PATHS.values():
                raise ValueError("Unknown simulated built-in Arbitrary file.")
            if any(
                existing.casefold() == path.casefold()
                for existing in (*ch_state.arbitrary_points, *ch_state.arbitrary_sequences)
            ):
                self.state.error_queue.append('+786,"Specified arb waveform already exists"')
                return
            if ch_state.arbitrary_free_points < _BUILTIN_ARBITRARY_POINTS:
                self.state.error_queue.append('-225,"Out of memory"')
                return
            ch_state.arbitrary_points[path] = _BUILTIN_ARBITRARY_POINTS
            return
        if command == f"{source}:DATA:VOLatile:CLEar":
            ch_state.clear_arbitrary_memory()
            return
        if command.startswith(f"{source}:FUNCtion:ARBitrary "):
            name = command.split(" ", 1)[1].strip('"')
            name = _resolve_short_builtin_name(ch_state, name)
            selected = next(
                (
                    existing
                    for existing in (*ch_state.arbitrary_points, *ch_state.arbitrary_sequences)
                    if existing.casefold() == name.casefold()
                ),
                None,
            )
            if selected is None:
                raise ValueError("Unknown simulated Arbitrary selection.")
            ch_state.selected_arbitrary = selected
            ch_state.arbitrary_bus_triggers = 0
            return
        if command.startswith(f"{source}:FUNCtion:ARBitrary:SRATe "):
            ch_state.arbitrary_sample_rate_hz = float(command.rsplit(" ", 1)[1])
            return

        if command == f"SOURce{prefix_ch}:AM:STATe ON":
            ch_state.am_enabled = True
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:FM:STATe ON":
            ch_state.fm_enabled = True
            ch_state.am_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:PM:STATe ON":
            ch_state.pm_enabled = True
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:FSKey:STATe ON":
            ch_state.fsk_enabled = True
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:BPSK:STATe ON":
            ch_state.bpsk_enabled = True
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:PWM:STATe ON":
            ch_state.pwm_enabled = True
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.sum_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:SUM:STATe ON":
            ch_state.sum_enabled = True
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.burst_enabled = False
            return
        if command == f"SOURce{prefix_ch}:BURSt:STATe ON":
            ch_state.burst_enabled = True
            ch_state.phase_deg = 0.0
            ch_state.am_enabled = False
            ch_state.fm_enabled = False
            ch_state.pm_enabled = False
            ch_state.fsk_enabled = False
            ch_state.bpsk_enabled = False
            ch_state.pwm_enabled = False
            ch_state.sum_enabled = False
            return

        exact_updates = {
            f"OUTPut{prefix_ch} OFF": ("output_enabled", False),
            f"OUTPut{prefix_ch} ON": ("output_enabled", True),
            f"INITiate{prefix_ch}:CONTinuous OFF": ("continuous_trigger", False),
            f"INITiate{prefix_ch}:CONTinuous ON": ("continuous_trigger", True),
            f"OUTPut{prefix_ch}:SYNC:MODE NORMal": ("sync_mode", "NORM"),
            f"OUTPut{prefix_ch}:SYNC:MODE CARRier": ("sync_mode", "CARR"),
            f"OUTPut{prefix_ch}:SYNC:POLarity NORMal": ("sync_polarity", "NORM"),
            f"OUTPut{prefix_ch}:SYNC:POLarity INVerted": ("sync_polarity", "INV"),
            f"OUTPut{prefix_ch}:POLarity NORMal": ("output_polarity", "normal"),
            f"OUTPut{prefix_ch}:POLarity INVerted": ("output_polarity", "inverted"),
            f"SOURce{prefix_ch}:VOLTage:LIMit:STATe OFF": ("voltage_limit_enabled", False),
            f"SOURce{prefix_ch}:VOLTage:LIMit:STATe ON": ("voltage_limit_enabled", True),
            f"SOURce{prefix_ch}:VOLTage:RANGe:AUTO OFF": ("autorange_enabled", False),
            f"SOURce{prefix_ch}:VOLTage:RANGe:AUTO ON": ("autorange_enabled", True),
            f"SOURce{prefix_ch}:VOLTage:UNIT VPP": ("voltage_unit", "VPP"),
            f"SOURce{prefix_ch}:FREQuency MINimum": ("frequency_hz", 0.000001),
            f"{source}:FUNCtion ARB": ("active_function", "ARB"),
            f"{source}:FUNCtion:ARBitrary:ADVance SRATe": ("arbitrary_sample_advance", "SRATe"),
            f"SOURce{prefix_ch}:FUNCtion SIN": ("active_function", "SIN"),
            f"SOURce{prefix_ch}:FUNCtion SQUare": ("active_function", "SQUARE"),
            f"SOURce{prefix_ch}:FUNCtion RAMP": ("active_function", "RAMP"),
            f"SOURce{prefix_ch}:FUNCtion TRIangle": ("active_function", "TRIANGLE"),
            f"SOURce{prefix_ch}:FUNCtion PULSe": ("active_function", "PULSE"),
            f"SOURce{prefix_ch}:FUNCtion DC": ("active_function", "DC"),
            f"SOURce{prefix_ch}:FUNCtion NOISe": ("active_function", "NOISE"),
            f"SOURce{prefix_ch}:FUNCtion PRBS": ("active_function", "PRBS"),
            f"TRIGger{prefix_ch}:SOURce IMMediate": ("trigger_source", "immediate"),
            f"TRIGger{prefix_ch}:SOURce BUS": ("trigger_source", "bus"),
            f"TRIGger{prefix_ch}:SOURce TIMer": ("trigger_source", "timer"),
            f"TRIGger{prefix_ch}:SOURce EXTernal": ("trigger_source", "external"),
            f"TRIGger{prefix_ch}:SLOPe POSitive": (
                "burst_trigger_slope",
                "positive",
            ),
            f"TRIGger{prefix_ch}:SLOPe NEGative": (
                "burst_trigger_slope",
                "negative",
            ),
            f"SOURce{prefix_ch}:FREQuency:MODE CW": ("frequency_mode", "CW"),
            f"SOURce{prefix_ch}:FREQuency:MODE SWEep": ("frequency_mode", "SWEep"),
            f"SOURce{prefix_ch}:FREQuency:MODE LIST": ("frequency_mode", "LIST"),
            f"SOURce{prefix_ch}:AM:STATe OFF": ("am_enabled", False),
            f"SOURce{prefix_ch}:AM:DSSC OFF": ("am_type", "normal"),
            f"SOURce{prefix_ch}:AM:DSSC ON": ("am_type", "dssc"),
            f"SOURce{prefix_ch}:AM:SOURce INTernal": ("am_source", "internal"),
            f"SOURce{prefix_ch}:FM:STATe OFF": ("fm_enabled", False),
            f"SOURce{prefix_ch}:FM:SOURce INTernal": ("fm_source", "internal"),
            f"SOURce{prefix_ch}:PM:STATe OFF": ("pm_enabled", False),
            f"SOURce{prefix_ch}:PM:SOURce INTernal": ("pm_source", "internal"),
            f"SOURce{prefix_ch}:FSKey:STATe OFF": ("fsk_enabled", False),
            f"SOURce{prefix_ch}:FSKey:SOURce INTernal": (
                "fsk_source",
                "internal",
            ),
            f"SOURce{prefix_ch}:BPSK:STATe OFF": ("bpsk_enabled", False),
            f"SOURce{prefix_ch}:BPSK:SOURce INTernal": (
                "bpsk_source",
                "internal",
            ),
            f"SOURce{prefix_ch}:PWM:STATe OFF": ("pwm_enabled", False),
            f"SOURce{prefix_ch}:SUM:STATe OFF": ("sum_enabled", False),
            f"SOURce{prefix_ch}:BURSt:STATe OFF": ("burst_enabled", False),
            f"SOURce{prefix_ch}:BURSt:MODE TRIGgered": (
                "burst_mode",
                "triggered",
            ),
            f"SOURce{prefix_ch}:BURSt:MODE GATed": ("burst_mode", "gated"),
            f"SOURce{prefix_ch}:BURSt:GATE:POLarity NORMal": (
                "burst_gate_polarity",
                "normal",
            ),
            f"SOURce{prefix_ch}:BURSt:GATE:POLarity INVerted": (
                "burst_gate_polarity",
                "inverted",
            ),
            f"SOURce{prefix_ch}:PWM:SOURce INTernal": (
                "pwm_source",
                "internal",
            ),
            f"SOURce{prefix_ch}:SUM:SOURce INTernal": (
                "sum_source",
                "internal",
            ),
            f"SOURce{prefix_ch}:SWEep:SPACing LINear": ("sweep_spacing", "linear"),
            f"SOURce{prefix_ch}:SWEep:SPACing LOGarithmic": (
                "sweep_spacing",
                "logarithmic",
            ),
            f"SOURce{prefix_ch}:FUNCtion:PULSe:WIDTh MINimum": (
                "pulse_width_s",
                16e-9,
            ),
        }
        update = exact_updates.get(command)
        if update is not None:
            setattr(ch_state, update[0], update[1])
            return

        modulation = re.fullmatch(
            rf"{source}:(AM|FM|PM|PWM|SUM):INTernal:FUNCtion (\w+)", command
        )
        if modulation:
            mode, value = modulation.groups()
            function = value.casefold()
            if function not in _MODULATION_FUNCTIONS:
                raise ValueError("Unsupported simulated modulation shape.")
            if function == "sinusoid":
                function = "sine"
            setattr(ch_state, f"{mode.lower()}_internal_function", function)
            return

        # Generic output load handling (1..10000 or INF)
        load_prefix = f"OUTPut{prefix_ch}:LOAD "
        if command.startswith(load_prefix):
            value = command[len(load_prefix) :].strip()
            if value == "INF":
                load = "high-z"
            else:
                num = _parse_finite_number(value)
                if not 1 <= num <= 10000:
                    raise ValueError("Simulated load out of range.")
                load = _format_number(num)
            # The load setting changes the displayed/programmed voltage, not
            # the source voltage (fixed 50-ohm series output impedance).
            def load_factor(termination):
                return 1.0 if termination == "high-z" else 1.0 + 50.0 / float(termination)

            scale = load_factor(ch_state.output_load) / load_factor(load)
            ch_state.amplitude_vpp *= scale
            ch_state.offset_v *= scale
            ch_state.output_load = load
            if load == "high-z" and ch_state.voltage_unit == "DBM":
                ch_state.voltage_unit = "VPP"
            return

        # Output polarity
        pol_prefix = f"OUTPut{prefix_ch}:POLarity "
        if command.startswith(pol_prefix):
            value = command[len(pol_prefix) :].strip().casefold()
            if value.startswith("norm"):
                ch_state.output_polarity = "normal"
                return
            if value.startswith("inv"):
                ch_state.output_polarity = "inverted"
                return
            raise ValueError("Unsupported simulated polarity.")

        # Voltage limits and autorange
        if command.startswith(f"SOURce{prefix_ch}:VOLTage:LIMit:LOW "):
            ch_state.voltage_limit_low = _parse_finite_number(
                command[len(f"SOURce{prefix_ch}:VOLTage:LIMit:LOW ") :]
            )
            return
        if command.startswith(f"SOURce{prefix_ch}:VOLTage:LIMit:HIGH "):
            ch_state.voltage_limit_high = _parse_finite_number(
                command[len(f"SOURce{prefix_ch}:VOLTage:LIMit:HIGH ") :]
            )
            return

        list_frequency_prefix = f"SOURce{prefix_ch}:LIST:FREQuency "
        if command.startswith(list_frequency_prefix):
            values = command[len(list_frequency_prefix) :].split(",")
            if not values or any(not value for value in values):
                raise ValueError("Malformed simulated frequency list.")
            ch_state.list_frequencies_hz = tuple(
                _parse_finite_number(value) for value in values
            )
            return

        edge_prefixes = (
            (
                f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:LEADing ",
                "pulse_leading_edge_s",
            ),
            (
                f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:TRAiling ",
                "pulse_trailing_edge_s",
            ),
        )
        for prefix, field in edge_prefixes:
            if command.startswith(prefix):
                ch_state.pulse_edge_time_s = None
                setattr(ch_state, field, _parse_finite_number(command[len(prefix) :]))
                return

        numeric_updates = (
            (f"SOURce{prefix_ch}:AM:INTernal:FREQuency ", "am_internal_frequency_hz"),
            (f"SOURce{prefix_ch}:AM:DEPTh ", "am_depth_percent"),
            (f"SOURce{prefix_ch}:FM:INTernal:FREQuency ", "fm_internal_frequency_hz"),
            (f"SOURce{prefix_ch}:FM:DEViation ", "fm_deviation_hz"),
            (f"SOURce{prefix_ch}:PM:INTernal:FREQuency ", "pm_internal_frequency_hz"),
            (f"SOURce{prefix_ch}:PM:DEViation ", "pm_deviation_deg"),
            (f"SOURce{prefix_ch}:FSKey:FREQuency ", "fsk_hop_frequency_hz"),
            (f"SOURce{prefix_ch}:FSKey:INTernal:RATE ", "fsk_rate_hz"),
            (f"SOURce{prefix_ch}:BPSK:PHASe ", "bpsk_phase_shift_deg"),
            (f"SOURce{prefix_ch}:BPSK:INTernal:RATE ", "bpsk_rate_hz"),
            (
                f"SOURce{prefix_ch}:PWM:INTernal:FREQuency ",
                "pwm_internal_frequency_hz",
            ),
            (f"SOURce{prefix_ch}:PWM:DEViation ", "pwm_deviation_s"),
            (
                f"SOURce{prefix_ch}:SUM:INTernal:FREQuency ",
                "sum_internal_frequency_hz",
            ),
            (f"SOURce{prefix_ch}:SUM:AMPLitude ", "sum_amplitude_percent"),
            (f"SOURce{prefix_ch}:FREQuency ", "frequency_hz"),
            (f"SOURce{prefix_ch}:FREQuency:STARt ", "sweep_start_frequency_hz"),
            (f"SOURce{prefix_ch}:FREQuency:STOP ", "sweep_stop_frequency_hz"),
            (f"SOURce{prefix_ch}:PHASe ", "phase_deg"),
            (f"SOURce{prefix_ch}:VOLTage:OFFSet ", "offset_v"),
            (f"SOURce{prefix_ch}:VOLTage ", "amplitude_vpp"),
            (f"SOURce{prefix_ch}:SWEep:TIME ", "sweep_time_s"),
            (f"SOURce{prefix_ch}:SWEep:HTIMe ", "sweep_hold_time_s"),
            (f"SOURce{prefix_ch}:SWEep:RTIMe ", "sweep_return_time_s"),
            (f"SOURce{prefix_ch}:LIST:DWELl ", "list_dwell_s"),
            (f"TRIGger{prefix_ch}:TIMer ", "trigger_timer_s"),
            (f"TRIGger{prefix_ch}:DELay ", "trigger_delay_s"),
            (f"SOURce{prefix_ch}:FUNCtion:SQUare:DCYCle ", "square_duty_cycle_percent"),
            (f"SOURce{prefix_ch}:FUNCtion:RAMP:SYMMetry ", "ramp_symmetry_percent"),
            (f"SOURce{prefix_ch}:FUNCtion:PULSe:WIDTh ", "pulse_width_s"),
            (f"SOURce{prefix_ch}:FUNCtion:NOISe:BANDwidth ", "noise_bandwidth_hz"),
            (f"SOURce{prefix_ch}:FUNCtion:PRBS:BRATe ", "prbs_bit_rate_bps"),
            (
                f"SOURce{prefix_ch}:FUNCtion:PRBS:TRANsition:BOTH ",
                "prbs_edge_time_s",
            ),
        )
        for prefix, field in numeric_updates:
            if command.startswith(prefix):
                setattr(ch_state, field, _parse_finite_number(command[len(prefix) :]))
                return

        burst_count_prefix = f"SOURce{prefix_ch}:BURSt:NCYCles "
        if command.startswith(burst_count_prefix):
            count = _parse_finite_number(command[len(burst_count_prefix) :])
            if not count.is_integer():
                raise ValueError("Malformed simulated Burst count.")
            ch_state.burst_count = int(count)
            return

        burst_numeric_updates = (
            (f"SOURce{prefix_ch}:BURSt:INTernal:PERiod ", "burst_period_s"),
            (f"SOURce{prefix_ch}:BURSt:PHASe ", "burst_phase_deg"),
        )
        for prefix, field in burst_numeric_updates:
            if command.startswith(prefix):
                setattr(ch_state, field, _parse_finite_number(command[len(prefix) :]))
                return

        both_edge_prefix = f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:BOTH "
        if command.startswith(both_edge_prefix):
            edge_time = _parse_finite_number(command[len(both_edge_prefix) :])
            ch_state.pulse_edge_time_s = edge_time
            ch_state.pulse_leading_edge_s = edge_time
            ch_state.pulse_trailing_edge_s = edge_time
            return

        pattern_prefix = f"SOURce{prefix_ch}:FUNCtion:PRBS:DATA "
        if command.startswith(pattern_prefix):
            pattern = command[len(pattern_prefix) :]
            if pattern not in {"PN7", "PN9", "PN11", "PN15", "PN20", "PN23"}:
                raise ValueError("Unsupported simulated PRBS pattern.")
            ch_state.prbs_pattern = pattern
            return

        raise ValueError("Unsupported simulated SCPI write.")

    def _query_response(self, command: str) -> str:
        if command == "OUTPut:SYNC?":
            return "1" if self.state.sync_enabled else "0"
        if command == "OUTPut:SYNC:SOURce?":
            return f"CH{self.state.sync_source_channel}"
        if command == "*IDN?":
            return self.state.idn_response

        if command == "SYSTem:ERRor?":
            if self.state.error_queue:
                return self.state.error_queue.pop(0)
            return '+0,"No error"'

        if command == "*OPC?":
            return "1"
        if command == "STATus:OPERation:CONDition?":
            return "0"
        if command == "FORMat:BORDer?":
            return "NORM"

        # Handle coupling & tracking queries:
        if command in {
            "SOURce1:FREQuency:COUPle:STATe?",
            "SOURce1:FREQuency:COUPle?",
            "FREQuency:COUPle:STATe?",
            "FREQuency:COUPle?",
        }:
            return "1" if self.state.frequency_coupling else "0"
        if command in {
            "SOURce1:VOLTage:COUPle:STATe?",
            "SOURce1:VOLTage:COUPle?",
            "VOLTage:COUPle:STATe?",
            "VOLTage:COUPle?",
        }:
            return "1" if self.state.voltage_coupling else "0"
        if command == "UNIT:ANGLe?":
            return self.state.angle_unit
        if command == "RATE:COUPle:STATe?":
            return "0"  # Simulated Arbitrary sample rates are independent.
        if command in {
            "SOURce1:TRACk?",
            "SOURce2:TRACk?",
            "TRACk?",
        }:
            if command == "SOURce2:TRACk?":
                self._target_channel_and_state(command)
            if (self.state.model_id in {"keysight-33510b", "keysight-33512b"}
                    and self.state.tracking != "OFF"):
                # The unprefixed query addresses CH1, like SOURce1.
                channel = 2 if command == "SOURce2:TRACk?" else 1
                if channel != self.state.tracking_reference_channel:
                    return "OFF"
            return self.state.tracking

        ch_num, ch_state = self._target_channel_and_state(command)
        prefix_ch = f"{ch_num}"

        source = f"SOURce{prefix_ch}"
        if command == f"{source}:FREQuency:COUPle:MODE?":
            return self.state.frequency_coupling_mode
        if command == f"{source}:FREQuency:COUPle:RATio?":
            ratio = self.state.frequency_coupling_ratio
            return _format_number(ratio if ch_num == 1 else 1 / ratio)
        if command == f"{source}:FREQuency:COUPle:OFFSet?":
            offset = self.state.frequency_coupling_offset
            return _format_number(offset if ch_num == 1 else -offset)
        if command == f"{source}:COMBine:FEED?":
            return ch_state.combine_source
        if command == f"{source}:FREQuency? MINimum":
            return "1e-6"
        if command == f"{source}:FREQuency? MAXimum":
            caps = capabilities_for_model_id(self.state.model_id)
            maximum = 200000.0 if ch_state.active_function in {"RAMP", "TRI"} else caps.max_sine_square_pulse_noise_frequency_hz
            return _format_number(maximum)
        if command == f"{source}:VOLTage?":
            return _format_number(_readback_amplitude(ch_state))
        if command == f"{source}:VOLTage:LOW?":
            return _format_number(ch_state.offset_v - ch_state.amplitude_vpp / 2)
        if command == f"{source}:VOLTage:HIGH?":
            return _format_number(ch_state.offset_v + ch_state.amplitude_vpp / 2)
        if command == f"{source}:DATA:VOLatile:CATalog?":
            names = (*ch_state.arbitrary_points, *(f"{name}.seq" for name in ch_state.arbitrary_sequences))
            if ch_state.arbitrary_catalog_short_names:
                names = tuple(_short_arbitrary_name(name) for name in names)
            return ",".join(f'"{name}"' for name in names)
        if command == f"{source}:DATA:VOLatile:FREe?":
            return str(ch_state.arbitrary_free_points)
        points_query = f"{source}:DATA:ATTRibute:POINts? "
        if command.startswith(points_query):
            argument = command[len(points_query):]
            if _BARE_ARBITRARY_NAME.fullmatch(argument):
                name = argument
            elif (
                len(argument) >= 3
                and argument.startswith('"')
                and argument.endswith('"')
                and '"' not in argument[1:-1]
                and not _BARE_ARBITRARY_NAME.fullmatch(argument[1:-1])
            ):
                name = argument[1:-1]
            else:
                raise ValueError("Invalid simulated Arbitrary point count query.")
            name = _resolve_short_builtin_name(ch_state, name)
            try:
                return str(ch_state.arbitrary_points[name])
            except KeyError as exc:
                raise ValueError("Unknown simulated Arbitrary waveform.") from exc
        if command == f"{source}:FUNCtion:ARBitrary:FREQuency?":
            points = ch_state.arbitrary_points.get(ch_state.selected_arbitrary)
            if not points:
                raise ValueError("No selected arbitrary waveform.")
            return _format_number(ch_state.arbitrary_sample_rate_hz / points)
        if command == f"{source}:FUNCtion:ARBitrary:SRATe? MAXimum":
            capabilities = capabilities_for_model_id(self.state.model_id)
            return str(capabilities.max_arbitrary_sample_rate_hz)

        responses = {
            f"{source}:FUNCtion:ARBitrary?": f'"{ch_state.selected_arbitrary or ""}"',
            f"{source}:FUNCtion:ARBitrary:SRATe?": _format_number(ch_state.arbitrary_sample_rate_hz),
            f"OUTPut{prefix_ch}?": "1" if ch_state.output_enabled else "0",
            f"OUTPut{prefix_ch}:SYNC:MODE?": ch_state.sync_mode,
            f"OUTPut{prefix_ch}:SYNC:POLarity?": ch_state.sync_polarity,
            f"SOURce{prefix_ch}:FUNCtion?": ch_state.active_function,
            f"SOURce{prefix_ch}:FREQuency?": _format_number(ch_state.frequency_hz),
            f"SOURce{prefix_ch}:FREQuency:MODE?": ch_state.frequency_mode,
            f"SOURce{prefix_ch}:LIST:FREQuency?": ",".join(
                _format_number(value) for value in ch_state.list_frequencies_hz
            ),
            f"SOURce{prefix_ch}:LIST:DWELl?": _format_number(ch_state.list_dwell_s),
            f"SOURce{prefix_ch}:FREQuency:STARt?": _format_number(
                ch_state.sweep_start_frequency_hz
            ),
            f"SOURce{prefix_ch}:FREQuency:STOP?": _format_number(
                ch_state.sweep_stop_frequency_hz
            ),
            f"SOURce{prefix_ch}:SWEep:SPACing?": ch_state.sweep_spacing,
            f"SOURce{prefix_ch}:SWEep:TIME?": _format_number(ch_state.sweep_time_s),
            f"SOURce{prefix_ch}:SWEep:HTIMe?": _format_number(ch_state.sweep_hold_time_s),
            f"SOURce{prefix_ch}:SWEep:RTIMe?": _format_number(ch_state.sweep_return_time_s),
            f"TRIGger{prefix_ch}:SOURce?": ch_state.trigger_source,
            f"TRIGger{prefix_ch}:SLOPe?": ch_state.burst_trigger_slope,
            f"TRIGger{prefix_ch}:TIMer?": _format_number(ch_state.trigger_timer_s),
            f"TRIGger{prefix_ch}:DELay?": _format_number(ch_state.trigger_delay_s),
            f"TRIGger{prefix_ch}:COUNt?": str(ch_state.trigger_count),
            f"INITiate{prefix_ch}:CONTinuous?": "1" if ch_state.continuous_trigger else "0",
            f"SOURce{prefix_ch}:PHASe?": _format_number(
                math.radians(ch_state.phase_deg) if self.state.angle_unit == "RAD" else ch_state.phase_deg
            ),
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition? MAXimum": "1e-6",
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:LEADing? MAXimum": "1e-6",
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:TRAiling? MAXimum": "1e-6",
            f"SOURce{prefix_ch}:FUNCtion:PULSe:WIDTh?": _format_number(
                ch_state.pulse_width_s
            ),
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition?": _format_number(
                ch_state.pulse_edge_time_s
                if ch_state.pulse_edge_time_s is not None
                else ch_state.pulse_leading_edge_s
            ),
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:LEADing?": _format_number(
                ch_state.pulse_leading_edge_s
            ),
            f"SOURce{prefix_ch}:FUNCtion:PULSe:TRANsition:TRAiling?": _format_number(
                ch_state.pulse_trailing_edge_s
            ),
            f"SOURce{prefix_ch}:FUNCtion:NOISe:BANDwidth?": _format_number(
                ch_state.noise_bandwidth_hz
            ),
            f"SOURce{prefix_ch}:FUNCtion:PRBS:BRATe?": _format_number(
                ch_state.prbs_bit_rate_bps
            ),
            f"SOURce{prefix_ch}:FUNCtion:PRBS:DATA?": ch_state.prbs_pattern,
            f"SOURce{prefix_ch}:FUNCtion:PRBS:TRANsition:BOTH?": _format_number(
                ch_state.prbs_edge_time_s
            ),
            f"SOURce{prefix_ch}:FUNCtion:SQUare:DCYCle?": _format_number(
                ch_state.square_duty_cycle_percent
            ),
            f"SOURce{prefix_ch}:FUNCtion:RAMP:SYMMetry?": _format_number(
                ch_state.ramp_symmetry_percent
            ),
            f"SOURce{prefix_ch}:VOLTage:UNIT?": ch_state.voltage_unit,
            f"SOURce{prefix_ch}:VOLTage:OFFSet?": _format_number(ch_state.offset_v),
            f"OUTPut{prefix_ch}:LOAD?": (
                "9.9E37"
                if ch_state.output_load == "high-z"
                else ch_state.output_load
            ),
            f"OUTPut{prefix_ch}:POLarity?": "NORM" if ch_state.output_polarity == "normal" else "INV",
            f"SOURce{prefix_ch}:VOLTage:LIMit:LOW?": _format_number(ch_state.voltage_limit_low),
            f"SOURce{prefix_ch}:VOLTage:LIMit:HIGH?": _format_number(ch_state.voltage_limit_high),
            f"SOURce{prefix_ch}:VOLTage:LIMit:STATe?": "1" if ch_state.voltage_limit_enabled else "0",
            f"SOURce{prefix_ch}:VOLTage:RANGe:AUTO?": "1" if ch_state.autorange_enabled else "0",
            f"SOURce{prefix_ch}:AM:STATe?": "1" if ch_state.am_enabled else "0",
            f"SOURce{prefix_ch}:AM:DSSC?": "1" if ch_state.am_type == "dssc" else "0",
            f"SOURce{prefix_ch}:AM:SOURce?": ch_state.am_source,
            f"SOURce{prefix_ch}:AM:INTernal:FUNCtion?": ch_state.am_internal_function,
            f"SOURce{prefix_ch}:AM:INTernal:FREQuency?": _format_number(
                ch_state.am_internal_frequency_hz
            ),
            f"SOURce{prefix_ch}:AM:DEPTh?": _format_number(ch_state.am_depth_percent),
            f"SOURce{prefix_ch}:FM:STATe?": "1" if ch_state.fm_enabled else "0",
            f"SOURce{prefix_ch}:FM:SOURce?": ch_state.fm_source,
            f"SOURce{prefix_ch}:FM:INTernal:FUNCtion?": ch_state.fm_internal_function,
            f"SOURce{prefix_ch}:FM:INTernal:FREQuency?": _format_number(
                ch_state.fm_internal_frequency_hz
            ),
            f"SOURce{prefix_ch}:FM:DEViation?": _format_number(
                ch_state.fm_deviation_hz
            ),
            f"SOURce{prefix_ch}:PM:STATe?": "1" if ch_state.pm_enabled else "0",
            f"SOURce{prefix_ch}:PM:SOURce?": ch_state.pm_source,
            f"SOURce{prefix_ch}:PM:INTernal:FUNCtion?": ch_state.pm_internal_function,
            f"SOURce{prefix_ch}:PM:INTernal:FREQuency?": _format_number(
                ch_state.pm_internal_frequency_hz
            ),
            f"SOURce{prefix_ch}:PM:DEViation?": _format_number(
                ch_state.pm_deviation_deg
            ),
            f"SOURce{prefix_ch}:FSKey:STATe?": "1" if ch_state.fsk_enabled else "0",
            f"SOURce{prefix_ch}:FSKey:SOURce?": ch_state.fsk_source,
            f"SOURce{prefix_ch}:FSKey:FREQuency?": _format_number(
                ch_state.fsk_hop_frequency_hz
            ),
            f"SOURce{prefix_ch}:FSKey:INTernal:RATE?": _format_number(
                ch_state.fsk_rate_hz
            ),
            f"SOURce{prefix_ch}:BPSK:STATe?": "1" if ch_state.bpsk_enabled else "0",
            f"SOURce{prefix_ch}:BPSK:SOURce?": ch_state.bpsk_source,
            f"SOURce{prefix_ch}:BPSK:PHASe?": _format_number(
                ch_state.bpsk_phase_shift_deg
            ),
            f"SOURce{prefix_ch}:BPSK:INTernal:RATE?": _format_number(
                ch_state.bpsk_rate_hz
            ),
            f"SOURce{prefix_ch}:PWM:STATe?": "1" if ch_state.pwm_enabled else "0",
            f"SOURce{prefix_ch}:PWM:SOURce?": ch_state.pwm_source,
            f"SOURce{prefix_ch}:PWM:INTernal:FUNCtion?": ch_state.pwm_internal_function,
            f"SOURce{prefix_ch}:PWM:INTernal:FREQuency?": _format_number(
                ch_state.pwm_internal_frequency_hz
            ),
            f"SOURce{prefix_ch}:PWM:DEViation?": _format_number(
                ch_state.pwm_deviation_s
            ),
            f"SOURce{prefix_ch}:SUM:STATe?": "1" if ch_state.sum_enabled else "0",
            f"SOURce{prefix_ch}:SUM:SOURce?": ch_state.sum_source,
            f"SOURce{prefix_ch}:SUM:INTernal:FUNCtion?": ch_state.sum_internal_function,
            f"SOURce{prefix_ch}:SUM:INTernal:FREQuency?": _format_number(
                ch_state.sum_internal_frequency_hz
            ),
            f"SOURce{prefix_ch}:SUM:AMPLitude?": _format_number(
                ch_state.sum_amplitude_percent
            ),
            f"SOURce{prefix_ch}:BURSt:STATe?": "1" if ch_state.burst_enabled else "0",
            f"SOURce{prefix_ch}:BURSt:MODE?": ch_state.burst_mode,
            f"SOURce{prefix_ch}:BURSt:GATE:POLarity?": ch_state.burst_gate_polarity,
            f"SOURce{prefix_ch}:BURSt:NCYCles?": str(ch_state.burst_count),
            f"SOURce{prefix_ch}:BURSt:INTernal:PERiod?": _format_number(
                ch_state.burst_period_s
            ),
            f"SOURce{prefix_ch}:BURSt:PHASe?": _format_number(
                math.radians(ch_state.burst_phase_deg)
                if self.state.angle_unit == "RAD" else ch_state.burst_phase_deg
            ),
        }
        try:
            return responses[command]
        except KeyError as exc:
            raise ValueError("Unsupported simulated SCPI query.") from exc


def _short_arbitrary_name(name: str) -> str:
    return next(
        (
            stem
            for stem, path in BUILTIN_ARBITRARY_PATHS.items()
            if path.casefold() == name.casefold()
        ),
        name,
    )


def _resolve_short_builtin_name(channel: SimulatedChannelState, name: str) -> str:
    if not channel.arbitrary_catalog_short_names or name.upper() not in BUILTIN_ARBITRARY_PATHS:
        return name
    matches = [
        entry for entry in channel.arbitrary_points
        if _short_arbitrary_name(entry).casefold() == name.casefold()
    ]
    if len(matches) > 1:
        raise ValueError("Ambiguous simulated Arbitrary name.")
    return matches[0] if matches else name


def _readback_amplitude(channel: SimulatedChannelState) -> float:
    """Return the nominal AC amplitude in the simulated instrument's selected unit."""
    if channel.voltage_unit == "VPP":
        return channel.amplitude_vpp
    function = channel.active_function.upper()
    if function in {"SIN", "SINUSOID"}:
        rms = channel.amplitude_vpp / (2 * math.sqrt(2))
    elif function in {"SQU", "SQUARE", "PULS", "PULSE"}:
        duty = (
            channel.square_duty_cycle_percent / 100 if function in {"SQU", "SQUARE"}
            else channel.pulse_width_s * channel.frequency_hz
        )
        rms = channel.amplitude_vpp * math.sqrt(duty * (1 - duty))
    elif function in {"RAMP", "TRI", "TRIANGLE"}:
        rms = channel.amplitude_vpp / (2 * math.sqrt(3))
    elif function in {"NOIS", "NOISE"}:
        rms = channel.amplitude_vpp / (2 * 4.6)
    elif function == "PRBS":
        rms = channel.amplitude_vpp / 2
    else:
        raise ValueError("Simulated waveform has no nominal AC RMS conversion.")
    if channel.voltage_unit == "VRMS":
        return rms
    if channel.voltage_unit == "DBM" and channel.output_load != "high-z":
        return 10 * math.log10(rms ** 2 / float(channel.output_load) / 0.001)
    raise ValueError("Unsupported simulated amplitude unit or load.")


def _parse_finite_number(value: str) -> float:
    try:
        number = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError("Malformed simulated SCPI number.") from exc
    if not math.isfinite(number):
        raise ValueError("Malformed simulated SCPI number.")
    return number


def _format_number(value: float) -> str:
    return format(value, ".15g")


def _require_model_info(model_id: str) -> ModelInfo:
    model_info = model_info_for_model_id(model_id)
    if model_info is None:
        raise ValueError(f"Unsupported simulated model ID {model_id!r}.")
    return model_info

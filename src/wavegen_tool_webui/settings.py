"""WebUI action translation using the existing structured Core contracts."""

from __future__ import annotations

from dataclasses import dataclass
import math

import wavegen_tool_core as core
from wavegen_tool_core.action_arguments import (
    CONFIGURE_COMMANDS,
    MODULATION_FIELDS,
    SETTINGS_READBACK_COMMANDS,
    ActionArgumentError,
    canonicalize_voltage_arguments,
    configuration_options,
    validate_action_arguments,
)

from wavegen_tool_core.dual_channel import DUAL_CHANNEL_COMMANDS
from wavegen_tool_core.arbitrary import ARBITRARY_COMMANDS

JOINT_ACTIONS = DUAL_CHANNEL_COMMANDS - {"dual-channel-status"}
WAVEFORM_ACTIONS = CONFIGURE_COMMANDS - {"configure-output", "configure-sync"}
SETTINGS_ACTIONS = CONFIGURE_COMMANDS | SETTINGS_READBACK_COMMANDS | {"sync-output", "read-settings"}
VERIFY_WAVEFORM = frozenset({
    "configure-square", "configure-ramp", "configure-triangle", "configure-prbs",
    "configure-square-sweep", "configure-ramp-sweep",
})


@dataclass(frozen=True)
class SettingsArguments:
    values: dict
    inspection: dict | None = None

    @property
    def channel(self) -> int | None:
        channel = self.values.get("channel")
        nested = self.values.get("arguments")
        if "waveform" in self.values and isinstance(nested, dict):
            channel = nested.get("channel", 1)
        return channel if type(channel) is int else None


def joint_action(action: str, arguments) -> bool:
    return action in JOINT_ACTIONS or (
        action == "output" and isinstance(arguments, SettingsArguments)
        and arguments.values.get("channel") == "all"
    )


def action_variant(action: str, values: dict) -> str | None:
    if action == "output" and values.get("channel") == "all":
        return "all"
    if action == "configure-tracked-waveform":
        return values["waveform"]
    if action not in WAVEFORM_ACTIONS:
        return None
    for field in sorted(MODULATION_FIELDS):
        if field in values:
            return field
    if "burst" in values:
        return values["burst"]["mode"]
    return None


def other_channel_source(values: dict) -> bool:
    return any(
        isinstance(values.get(field), dict)
        and str(values[field].get("source", "")).strip().casefold() in ("ch1", "ch2")
        for field in MODULATION_FIELDS
    )


def _strict_values(values: dict) -> None:
    """Reject coercion at the HTTP boundary, not physical parameter limits."""
    string_fields = {
        "load", "shape", "source", "am_type", "trigger_source", "trigger_slope",
        "mode", "polarity", "spacing", "pattern", "state", "waveform", "name", "path",
    }
    boolean_fields = {"verify_readback", "verify_waveform_readback", "confirm_output",
                      "voltage_limits_enabled", "autorange_enabled", "enabled", "load_builtin", "confirm_clear"}
    for key, value in values.items():
        if key in MODULATION_FIELDS or key in {"burst", "arguments"}:
            if not isinstance(value, dict):
                raise ActionArgumentError("Advanced settings must be an object.")
            _strict_values(value)
        elif key in boolean_fields:
            if type(value) is not bool:
                raise ActionArgumentError("Expected boolean.")
        elif key == "channel" and value == "all":
            continue
        elif key in {"channel", "source_channel", "reference_channel", "count"}:
            if type(value) is not int:
                raise ActionArgumentError("Expected integer.")
        elif key == "frequencies_hz":
            if not isinstance(value, list) or not all(
                type(item) in (int, float) and math.isfinite(item) for item in value
            ):
                raise ActionArgumentError("Expected finite frequency list.")
        elif key in string_fields:
            if key == "load" and type(value) in (int, float) and math.isfinite(value):
                continue
            if not isinstance(value, str):
                raise ActionArgumentError("Expected string.")
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ActionArgumentError("Expected finite number.")


def prepare_arguments(action: str, raw: dict) -> SettingsArguments:
    values = dict(raw)
    # Sequence documents have their own Core parser and complete planner.
    if action == "configure-arbitrary-sequence":
        _strict_values({k: v for k, v in values.items() if k != "document"})
    else:
        _strict_values(values)
    if action == "read-settings":
        if set(values) != {"channel"} or type(values["channel"]) is not int or values["channel"] < 1:
            raise ActionArgumentError("Read Settings requires a selected channel.")
        return SettingsArguments(values)
    if (action not in SETTINGS_ACTIONS | ARBITRARY_COMMANDS
            and not joint_action(action, SettingsArguments(values))):
        raise ActionArgumentError("Unsupported settings action.")
    if values.get("channel") == "all" and action != "output":
        raise ActionArgumentError("Expected integer channel.")
    if action == "configure-tracked-waveform":
        nested = values.get("arguments")
        if not isinstance(nested, dict) or nested.get("channel") == "all":
            raise ActionArgumentError("Expected tracked waveform settings.")
    verify = values.pop("verify_waveform_readback", None)
    if verify is not None and action not in VERIFY_WAVEFORM:
        raise ActionArgumentError("Waveform verification is unavailable for this action.")
    validate_action_arguments(action, values)
    if action in {"update-coupled-frequency", "update-coupled-voltage"}:
        # Core plans these optional-channel operations on CH1 by default.
        values.setdefault("channel", 1)
    if verify is not None:
        values["verify_waveform_readback"] = verify
    return SettingsArguments(values)


def configure(action: str, values: dict, *, model: str | None = None,
              connection: dict | None = None):
    """Dispatch only known configuration operations; Core owns all instrument I/O."""
    dry = connection is None
    prefix = "dry_run_" if dry else "configure_"
    name = action.removeprefix("configure-").replace("-", "_")
    if action not in CONFIGURE_COMMANDS:
        raise ValueError("Not a configuration action")
    operation = getattr(core, prefix + name)
    arguments = dict(values)
    if action == "configure-sync":
        arguments = {"config": core.SyncConfig(**arguments)}
    elif action == "configure-output":
        channel = arguments.pop("channel")
        arguments = {"config": core.OutputConfig(**arguments), "channel": channel}
    else:
        canonicalize_voltage_arguments(action, arguments)
        options = configuration_options(action, arguments, readback=not dry)
        verify = arguments.pop("verify_waveform_readback", None)
        arguments = {
            key: value for key, value in arguments.items()
            if key not in options and key not in MODULATION_FIELDS | {"burst", "verify_readback"}
        }
        arguments.update(options)
        if not dry and verify is not None:
            arguments["verify_waveform_readback"] = verify
    if dry:
        return operation(model, **arguments)
    return operation(**connection, **arguments)

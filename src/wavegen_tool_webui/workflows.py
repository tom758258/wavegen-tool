"""Workflow request translation; Core owns planning, validation and execution."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from wavegen_tool_core.basic_workflows import (
    BASIC_WORKFLOW_COMMANDS, QUICK_OUTPUT_PRESET, TIMED_OUTPUT, WAVEFORM_SEQUENCE,
    plan_basic_workflow, validate_basic_workflow,
)
from wavegen_tool_core.capabilities import capabilities_for_model_id
from wavegen_tool_core.dual_channel import is_dual_action, uses_other_channel_modulation
from wavegen_tool_core.errors import WaveformParameterError, WavegenError
from wavegen_tool_core.identity import registered_model_ids
from wavegen_tool_core.software_sequence import (
    SOFTWARE_SEQUENCE_ACTION, SOFTWARE_SEQUENCE_ACTIONS, SoftwareSequence, SoftwareSequenceError,
    parse_software_sequence_json, plan_software_sequence, validate_software_sequence,
)
from wavegen_tool_webui.arbitrary_files import FileInputError, InputFiles, StagedCsv

# A compact maximum-size native sequence nested in each of 250 steps fits
# within this portable-document bound. Keep the browser's byte limit aligned.
MAX_WORKFLOW_JSON_BYTES = 16 * 1024 * 1024
WORKFLOW_ACTIONS = BASIC_WORKFLOW_COMMANDS | {SOFTWARE_SEQUENCE_ACTION}
STOPPABLE_WORKFLOWS = WORKFLOW_ACTIONS - {QUICK_OUTPUT_PRESET}


@dataclass(frozen=True)
class WorkflowArguments:
    values: dict
    sequence: SoftwareSequence
    confirm_output: bool
    affected_channels: tuple[int, ...]
    staged: tuple[StagedCsv, ...] = ()

    @property
    def channel(self) -> int | None:
        return self.values.get("channel")

    @property
    def writes(self) -> bool:
        return self.sequence.writes

    @property
    def guarded_channels(self) -> set[int]:
        return self.sequence.guarded_channels(set(self.affected_channels))

    @property
    def enables_output(self) -> bool:
        return self.sequence.enables_output

    @property
    def file_paths(self) -> tuple[Path, ...]:
        return tuple(item.path for item in self.staged)


def validate_document(document: object) -> SoftwareSequence:
    sequence = validate_software_sequence(document)
    if any(step.action not in SOFTWARE_SEQUENCE_ACTIONS for step in sequence.steps):
        raise WaveformParameterError("Unsupported sequence action.")
    return sequence


def import_document(action: str, text: str, channel: int, model: str, mode: str) -> tuple[object, bool]:
    """Parse a portable document without resolving any imported filesystem paths."""
    document = parse_software_sequence_json(text.removeprefix("\ufeff"))
    if action == SOFTWARE_SEQUENCE_ACTION:
        sequence = validate_document(document)
    elif action == TIMED_OUTPUT:
        validate_basic_workflow(action, {"channel": channel, "waveform": document, "duration_s": 1})
    elif action == WAVEFORM_SEQUENCE:
        validate_basic_workflow(action, {"channel": channel, "waveforms": document})
    else:
        raise WaveformParameterError("Unsupported workflow document.")
    # Never resolve a portable upload path on the host. The upload schema
    # has already been validated; all other steps can be planned offline.
    def plan(candidate: str, live: bool) -> None:
        if action == SOFTWARE_SEQUENCE_ACTION:
            caps = capabilities_for_model_id(candidate)
            for step in sequence.steps:
                if step.action != "upload-arbitrary":
                    continue
                # Check Core capability and channel without resolving a portable path.
                if (caps is None or caps.max_arbitrary_sample_rate_hz is None
                        or not 1 <= step.arguments["channel"] <= caps.channel_count):
                    raise WaveformParameterError("Arbitrary upload is not supported in this context.")
            portable = deepcopy(document)
            # A zero wait stands in for each already checked upload, retaining
            # the original one-based document positions in planning errors.
            portable["steps"] = [
                {"action": "wait", "arguments": {"seconds": 0}}
                if step["action"] == "upload-arbitrary" else step
                for step in portable["steps"]
            ]
            plan_software_sequence(portable, candidate, product_live=live)
        else:
            values = ({"waveform": document, "duration_s": 1} if action == TIMED_OUTPUT
                      else {"waveforms": document})
            plan_basic_workflow(action, {"channel": channel, **values}, candidate, product_live=live)

    try:
        plan(model, mode == "live")
        return document, False
    except WavegenError as current_error:
        for candidate in registered_model_ids():
            try:
                plan(candidate, False)
                return document, True
            except WavegenError:
                continue
        raise current_error


def prepare_workflow(action: str, raw: dict, *, model: str, mode: str,
                     revision: int, files: InputFiles) -> WorkflowArguments:
    values = deepcopy(raw)
    confirm = values.pop("confirm_output", False)
    if type(confirm) is not bool:
        raise WaveformParameterError("Output confirmation must be boolean.")
    product_live = mode == "live"
    staged = []
    if action == SOFTWARE_SEQUENCE_ACTION:
        bindings = values.pop("file_bindings", {})
        if set(values) != {"document"} or not isinstance(bindings, dict):
            raise WaveformParameterError("Expected document and file bindings.")
        document = values["document"]
        original = validate_document(document)
        expected = {str(index) for index, step in enumerate(original.steps, 1)
                    if step.action == "upload-arbitrary"}
        if set(bindings) != expected:
            raise FileInputError("invalid_file_token")
        if any(not isinstance(token, str) for token in bindings.values()) or len(set(bindings.values())) != len(bindings):
            raise FileInputError("invalid_file_token")
        for index in sorted(expected, key=int):
            arguments = document["steps"][int(index) - 1]["arguments"]
            item = files.resolve(bindings[index], revision, original.steps[int(index) - 1].arguments["channel"], workflow=True)
            arguments["path"] = str(item.path)
            staged.append(item)
        sequence = validate_software_sequence(document, product_live=product_live)
    else:
        values.setdefault("channel", 1)
        if type(values["channel"]) is not int:
            raise WaveformParameterError("Expected integer channel.")
        sequence = validate_basic_workflow(action, values, product_live=product_live)
    caps = capabilities_for_model_id(model)
    if caps is None:
        raise WaveformParameterError("Unsupported model.")
    channels = set()
    for index, step in enumerate(sequence.steps, 1):
        arguments = step.arguments
        channel = arguments.get("channel")
        if type(channel) is int:
            if not 1 <= channel <= caps.channel_count:
                cause = WaveformParameterError("Unsupported channel.")
                raise SoftwareSequenceError(cause, {"failed_step": {"step": index}}) from cause
            channels.add(channel)
        if (is_dual_action(step.action, arguments) or uses_other_channel_modulation(arguments)
                or step.action == "trigger"):
            channels.update(range(1, caps.channel_count + 1))
    return WorkflowArguments(values, sequence, confirm, tuple(sorted(channels)), tuple(staged))


def safe_workflow_result(value, private: tuple[str, ...] = ()):
    """Keep structured counters and evidence, excluding host paths and raw diagnostics."""
    if isinstance(value, Mapping):
        return {
            **({"cleanup_error_count": len(value["cleanup_errors"])} if value.get("cleanup_errors") else {}),
            **{key: safe_workflow_result(item, private)
            for key, item in value.items()
            if key not in {"resource", "identity", "backend", "transport", "path",
                           "file_token", "file_bindings", "message", "cleanup_errors"}}
        }
    if isinstance(value, (list, tuple)):
        return [safe_workflow_result(item, private) for item in value]
    if isinstance(value, str):
        for item in private:
            if item:
                value = value.replace(item, "[redacted]")
    return value


def review_workflow(action: str, arguments: WorkflowArguments, model: str, mode: str) -> dict:
    if action == SOFTWARE_SEQUENCE_ACTION:
        result = plan_software_sequence(arguments.values["document"], model, product_live=mode == "live")
    else:
        result = plan_basic_workflow(action, arguments.values, model, product_live=mode == "live")
    return {
        **safe_workflow_result(result, tuple(str(path) for path in arguments.file_paths)),
        "channels": list(arguments.affected_channels),
        "writes": arguments.writes,
        "enables_output": arguments.enables_output,
        "contains_trigger": any(step.action == "trigger" for step in arguments.sequence.steps),
    }

"""Workflows through the WebUI, without instrument hardware."""

import asyncio
import json
from threading import Event

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from wavegen_tool_core import configure_sine, set_output  # noqa: E402

from webui_support import (  # noqa: E402
    FAKE_RESOURCE,
    FakeVisa,
    browser,
    context,
    detail,
    never_open,
    run,
    select,
    submit,
)


@pytest.mark.parametrize(("action", "arguments"), [
    ("apply-quick-output-preset", {"channel": 1, "preset": "square"}),
    ("run-timed-output", {"channel": 1, "waveform": {"action": "configure-sine",
        "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}}, "duration_s": 0.01}),
    ("run-output-cycle", {"channel": 1, "on_s": 0.01, "off_s": 0.01, "cycles": 2}),
    ("run-amplitude-ramp", {"channel": 1, "start_vpp": 0.1, "stop_vpp": 0.3,
        "step_vpp": 0.1, "dwell_s": 0.01}),
    ("run-frequency-step", {"channel": 1, "start_frequency_hz": 1000, "stop_frequency_hz": 2000,
        "frequency_step_hz": 500, "dwell_s": 0.01}),
    ("run-waveform-sequence", {"channel": 1, "waveforms": [{"waveform": {
        "action": "configure-sine", "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}},
        "duration_s": 0.01}]}),
    ("run-software-sequence", {"document": {"version": 1, "steps": [
        {"action": "wait", "arguments": {"seconds": 0}}], "loop_count": 2}}),
])
def test_workflow_review_and_dry_run(action, arguments):
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            before = await context(client)
            response = await client.post("/api/workflows/review", json={
                "revision": before["revision"], "action": action, "arguments": arguments,
            })
            assert response.status_code == 200, response.text
            review = response.json()["review"]
            assert review["status"] == "planned"
            assert review["cleanup"] is None
            assert review["execution_units"] >= 1
            assert (await context(client))["readback"] == before["readback"]
            if review["enables_output"]:
                refused = await submit(client, action, **arguments)
                assert refused.status_code == 400
                assert refused.json()["error"]["code"] == "output_confirmation_required"
            job = await run(client, action, **arguments, confirm_output=True)
            assert job["status"] == "finished", job
            assert job["result"]["status"] == "planned"
            assert job["result"]["executed"] is False
            assert job["result"]["execution_units"] == review["execution_units"]
            assert (await context(client))["readback"] == before["readback"]
            await select(client, mode="simulate")
            job = await run(client, action, **arguments, confirm_output=True)
            assert job["status"] == "finished", job
            assert job["result"]["status"] == "completed"
            assert job["result"]["completed_step_executions"] == review["execution_units"]
            if review["enables_output"]:
                assert job["result"]["cleanup"]["confirmed_off_channels"] == [1]

    asyncio.run(scenario())


@pytest.mark.parametrize(("action", "arguments"), [
    ("run-output-cycle", {"on_s": 20, "off_s": 1, "cycles": 2}),
    ("run-timed-output", {"waveform": {"action": "configure-sine",
        "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}}, "duration_s": 20}),
    ("run-waveform-sequence", {"waveforms": [{"waveform": {"action": "configure-sine",
        "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}}, "duration_s": 20}]}),
])
def test_workflow_foreground_stop_and_initial_off_guard(action, arguments):
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate")
            preset = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
            assert preset["status"] == "finished", preset
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            refused = await run(client, "apply-quick-output-preset", channel=1, preset="square")
            assert refused["status"] == "failed"
            assert refused["error"]["reason"] == "workflow_output_off"
            assert refused["result"]["cleanup"] is None
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            accepted = await submit(client, action, channel=1, confirm_output=True, **arguments)
            assert accepted.status_code == 202
            job_id = accepted.json()["job_id"]
            for _ in range(250):
                current = (await client.get("/api/jobs/" + job_id)).json()
                progress = current.get("progress") or {}
                if progress.get("current_action") == "wait":
                    break
                await asyncio.sleep(0.01)
            else:
                pytest.fail("No workflow wait checkpoint")
            assert current["cancellable"]
            assert (await submit(client, "output", channel=1, enabled=False)).status_code == 409
            stopped = await client.post("/api/jobs/" + job_id + "/cancel")
            assert stopped.status_code == 202
            job = await detail(client, job_id)
            assert job["status"] == "cancelled", job
            assert job["result"]["cleanup"]["confirmed_off_channels"] == [1]
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"

    asyncio.run(scenario())


def test_workflow_import_never_opens_csv_and_validates_document():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            revision = (await context(client))["revision"]
            document = {"version": 1, "steps": [{"action": "upload-arbitrary",
                "arguments": {"channel": 1, "name": "Example", "path": "not-selected.csv"}}]}
            response = await client.post("/api/workflows/import", json={
                "revision": revision, "action": "run-software-sequence", "channel": 1,
                "text": json.dumps(document),
            })
            assert response.status_code == 200, response.text
            assert response.json()["document"] == document
            refused = await submit(client, "run-software-sequence", document=document)
            assert refused.status_code == 400
            assert refused.json()["error"]["code"] == "invalid_file_token"
            document["steps"][0]["action"] = "clear-arbitrary-memory"
            response = await client.post("/api/workflows/import", json={
                "revision": revision, "action": "run-software-sequence", "channel": 1,
                "text": json.dumps(document),
            })
            assert response.status_code == 422
            assert (await context(client))["active_job"] is None

            document["steps"].insert(0, {"action": "wait", "arguments": {"seconds": 0}})
            response = await client.post("/api/workflows/import", json={
                "revision": revision, "action": "run-software-sequence", "channel": 1,
                "text": json.dumps(document),
            })
            assert response.status_code == 422
            error = response.json()["error"]
            assert error["code"] == "invalid_request"
            assert error["details"]["failed_step"]["step"] == 2
            assert error["reason"] == "workflow_step_action"
            assert (await context(client))["active_job"] is None

            # Planning must report the original position after a portable upload.
            document["steps"] = [
                {"action": "upload-arbitrary", "arguments": {
                    "channel": 1, "name": "WAVE_A", "path": "not-selected.csv",
                }},
                {"action": "configure-sine", "arguments": {
                    "frequency_hz": -1, "amplitude_vpp": 0.1,
                }},
            ]
            response = await client.post("/api/workflows/import", json={
                "revision": revision, "action": "run-software-sequence", "channel": 1,
                "text": json.dumps(document),
            })
            assert response.status_code == 422
            assert response.json()["error"]["details"]["failed_step"]["step"] == 2
            assert "not-selected.csv" not in response.text
            assert (await context(client))["active_job"] is None

            waveform = {"action": "configure-sine", "arguments": {
                "frequency_hz": 1000, "amplitude_vpp": 0.1,
            }}
            entries = [{"waveform": waveform, "duration_s": 1}, {"waveform": waveform}]
            response = await client.post("/api/workflows/import", json={
                "revision": revision, "action": "run-waveform-sequence", "channel": 1,
                "text": json.dumps(entries),
            })
            assert response.status_code == 422
            assert response.json()["error"] == {
                "code": "invalid_request", "reason": "workflow_waveform_entry",
                "details": {"failed_step": {"step": 2}},
            }
            assert (await context(client))["active_job"] is None

    asyncio.run(scenario())


def test_workflow_large_document_import_round_trip():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            revision = (await context(client))["revision"]
            step = {"action": "configure-sine-list-sweep", "arguments": {
                "channel": 1, "frequencies_hz": list(range(1000, 1128)),
                "dwell_s": 0.001, "amplitude_vpp": 0.1, "offset_v": 0,
                "load": "50", "trigger_source": "immediate",
            }}
            document = {"version": 1, "steps": [step] * 250}
            for formatting in ({"separators": (",", ":")}, {"indent": 2}):
                text = json.dumps(document, **formatting)
                assert len(text.encode("utf-8")) > 128 * 1024
                response = await client.post("/api/workflows/import", json={
                    "revision": revision, "action": "run-software-sequence",
                    "channel": 1, "text": text,
                })
                assert response.status_code == 200, response.text[:300]
                assert response.json()["document"] == document
                assert "warning" not in response.json()
            assert (await context(client))["active_job"] is None

    asyncio.run(scenario())


def test_workflow_multiple_csv_bindings_and_terminal_ownership():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            revision = (await context(client))["revision"]
            files = app.state.jobs.files
            tokens = []
            paths = []
            for sample in ("0", "0.5"):
                response = await client.post(
                    f"/api/arbitrary/files/workflow-csv/1?revision={revision}",
                    content=(sample + "\n") * 8, headers={"content-type": "application/octet-stream"},
                )
                assert response.status_code == 200, response.text
                token = response.json()["file_token"]
                tokens.append(token)
                paths.append(files.resolve(token, revision, 1, workflow=True).path)
            document = {"version": 1, "steps": [
                {"action": "wait", "arguments": {"seconds": 0}}
            ] * 200 + [
                {"action": "upload-arbitrary", "arguments": {"channel": 1, "name": name,
                    "path": "portable.csv"}} for name in ("WAVE_A", "WAVE_B")
            ]}
            invalid = await submit(client, "run-software-sequence", document=document,
                                   file_bindings={"201": tokens[0], "202": tokens[0]})
            assert invalid.status_code == 400
            assert all(path.exists() for path in paths)
            job = await run(client, "run-software-sequence", document=document,
                            file_bindings=dict(zip(("201", "202"), tokens)))
            assert job["status"] == "finished", job
            assert job["result"]["completed_step_executions"] == 202
            assert len(job["result"]["results"]) == 200
            assert not any(path.exists() for path in paths)
            assert not files.workflow_staged
            assert not any(token in json.dumps(job) for token in tokens)
            assert not any(str(path) in json.dumps(job) for path in paths)
            catalog = (await context(client))["readback"]["1:catalog"]["data"]
            assert {"WAVE_A", "WAVE_B"} <= set(catalog["known_segments"])

    asyncio.run(scenario())


def test_live_workflow_requires_write_authorization_even_for_off_only():
    async def scenario():
        factory = FakeVisa()
        async with browser(factory) as (client, _app):
            await select(client, mode="live", resource=FAKE_RESOURCE)
            identified = await run(client, "identify")
            assert identified["status"] == "finished", identified
            # Identification authorizes the existing Live context by default.
            # Revoke it explicitly to exercise the unauthorized admission path.
            current = await context(client)
            revoked = await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": False,
            })
            assert revoked.status_code == 200
            assert not (await context(client))["authorized"]
            before = list(factory.writes)
            document = {"version": 1, "steps": [
                {"action": "output", "arguments": {"channel": 1, "enabled": False}}
            ]}
            response = await submit(client, "run-software-sequence", document=document)
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "live_write_not_authorized"
            assert factory.writes == before

    asyncio.run(scenario())


def test_workflow_import_upload_context_and_review_reason():
    async def scenario():
        async with browser(never_open) as (client, _app):
            document = {"version": 1, "steps": [{"action": "upload-arbitrary",
                "arguments": {"channel": 2, "name": "WAVE_A", "path": "portable.csv"}}]}
            for model, channel, mismatch in (
                ("keysight-33521b", 2, True),
                ("keysight-33510b", 1, True),
                ("keysight-33512b", 2, False),
            ):
                await select(client, mode="dry-run", planning_model=model)
                document["steps"][0]["arguments"]["channel"] = channel
                reply = await client.post("/api/workflows/import", json={
                    "revision": (await context(client))["revision"],
                    "action": "run-software-sequence", "channel": 1, "text": json.dumps(document),
                })
                assert reply.status_code == 200, reply.text
                assert reply.json()["document"] == document
                assert (reply.json().get("warning") == "workflow_context_mismatch") is mismatch
            reply = await client.post("/api/workflows/review", json={
                "revision": (await context(client))["revision"], "action": "run-amplitude-ramp",
                "arguments": {"channel": 1, "start_vpp": 0.1, "stop_vpp": 0.5,
                              "step_vpp": 0.1, "dwell_s": 121},
            })
            assert reply.status_code == 422, reply.text
            assert reply.json()["error"]["reason"] == "workflow_ramp_dwell"
            assert (await context(client))["active_job"] is None

    asyncio.run(scenario())


def test_workflow_cleanup_evidence_survives_failed_refresh(monkeypatch):
    from wavegen_tool_core.errors import StatusQueryError
    from wavegen_tool_webui import device

    original_status = device.query_status

    def failed_status(**kwargs):
        raise StatusQueryError("private status diagnostic")

    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            assert (await run(client, "read-status"))["status"] == "finished"
            monkeypatch.setattr(device, "query_status", failed_status)
            job = await run(client, "run-timed-output", channel=1, waveform={
                "action": "configure-sine", "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            }, duration_s=0.001, confirm_output=True)
            assert job["status"] == "finished", job
            assert job["result"]["cleanup"]["confirmed_off_channels"] == [1]
            sources = (await context(client))["readback"]
            assert sources["1:basic"]["state"] == "stale"
            assert sources["1:output-evidence"]["data"] == {
                "output_state": "off", "source": "workflow_cleanup",
            }
            monkeypatch.setattr(device, "query_status", original_status)
            assert (await run(client, "output", channel=1, enabled=True, confirm_output=True))["status"] == "finished"
            sources = (await context(client))["readback"]
            assert "1:output-evidence" not in sources
            assert sources["1:basic"]["data"]["output_state"] == "on"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"

            monkeypatch.setattr(device, "query_status", failed_status)
            job = await run(client, "run-timed-output", channel=1, waveform={
                "action": "configure-sine", "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            }, duration_s=0.001, confirm_output=True)
            assert job["status"] == "finished", job
            assert "1:output-evidence" in (await context(client))["readback"]
            monkeypatch.setattr(device, "query_status", original_status)
            simulator = _app.state.jobs.device.simulators["keysight-33521b"]
            set_output(resource=simulator.resource_name, resource_manager_factory=simulator,
                       expected_model_id="keysight-33521b", state="on")
            rejected = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
            assert rejected["status"] == "failed"
            assert rejected["error"]["reason"] == "workflow_output_off"
            assert "1:output-evidence" not in (await context(client))["readback"]
            assert (await run(client, "status", channel=1))["result"]["output_state"] == "on"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"

            for action, kind in (("readback-output", "output"), ("readback-waveform", "waveform")):
                monkeypatch.setattr(device, "query_status", failed_status)
                job = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
                assert job["status"] == "finished", job
                assert (await context(client))["readback"]["1:output-evidence"]["data"]["output_state"] == "off"
                monkeypatch.setattr(device, "query_status", original_status)
                set_output(resource=simulator.resource_name, resource_manager_factory=simulator,
                           expected_model_id="keysight-33521b", state="on")
                observed = await run(client, action, channel=1)
                assert observed["status"] == "finished", observed
                sources = (await context(client))["readback"]
                assert sources["1:basic"]["state"] == "stale"
                assert sources[f"1:{kind}"]["data"]["settings"]["output_state"] == "on"
                assert sources["1:output-evidence"]["data"] == {
                    "output_state": "on", "source": kind,
                }
                assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"

    asyncio.run(scenario())


@pytest.mark.parametrize("kind, action, query", [
    ("output", "readback-output", "query_output_settings"),
    ("waveform", "readback-waveform", "query_waveform_settings"),
    ("topology", "dual-channel-status", "run_dual_channel"),
])
@pytest.mark.parametrize("state", ["off", "on"])
def test_workflow_derived_output_evidence_follows_source(monkeypatch, kind, action, query, state):
    from wavegen_tool_core import software_sequence
    from wavegen_tool_core.errors import StatusQueryError
    from wavegen_tool_webui import device

    def failed_read(*args, **kwargs):
        raise StatusQueryError("fixture read failure")

    async def scenario():
        async with browser(never_open) as (client, app):
            model = "keysight-33512b"
            await select(client, mode="simulate", planning_model=model)
            assert (await run(client, "read-status"))["status"] == "finished"
            # Isolate explicit cleanup confirmation from Basic and Topology.
            with monkeypatch.context() as patch:
                patch.setattr(device, "query_status", failed_read)
                patch.setattr(device, "run_dual_channel", failed_read)
                job = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
                assert job["status"] == "finished", job
            key = "1:output-evidence"
            source = "topology" if kind == "topology" else f"1:{kind}"
            initial = (await context(client))["readback"][key]
            assert initial["state"] == "available"
            assert initial["data"] == {"output_state": "off", "source": "workflow_cleanup"}
            with monkeypatch.context() as patch:
                patch.setattr(device, "query_advanced_mode", failed_read)
                assert (await run(client, "readback-advanced", channel=1))["status"] == "failed"
            assert (await context(client))["readback"][key] == initial

            simulator = app.state.jobs.device.simulators[model]
            external = {"resource": simulator.resource_name, "resource_manager_factory": simulator,
                        "expected_model_id": model, "channel": 1}
            set_output(**external, state=state)
            args = {} if kind == "topology" else {"channel": 1}
            assert (await run(client, action, **args))["status"] == "finished"
            before = (await context(client))["readback"]
            assert before[key]["state"] == "available"
            assert before[key]["data"] == {"output_state": state, "source": kind}
            set_output(**external, state="off" if state == "on" else "on")
            with monkeypatch.context() as patch:
                patch.setattr(device, query, failed_read)
                job = await run(client, action, **args)
                assert job["status"] == "failed", job
            after = (await context(client))["readback"]
            assert after[source]["state"] == after[key]["state"] == "stale"
            assert after[source]["last_success_at"] == before[source]["last_success_at"]
            assert after[key]["data"] == before[key]["data"]
            assert after[key]["last_success_at"] == before[key]["last_success_at"]
            assert (await run(client, action, **args))["status"] == "finished"
            restored = (await context(client))["readback"]
            assert restored[key]["state"] == "available"
            assert restored[key]["data"]["output_state"] != state

            if kind == "topology":
                # The same invalidation applies to an attempted sequence read,
                # without retrying the failed step to obtain a refresh.
                original_dual = software_sequence.run_dual_channel
                attempts = []

                def fail_execution(operation, values, **kwargs):
                    if kwargs.get("resource") is not None:
                        attempts.append(operation)
                        return failed_read()
                    return original_dual(operation, values, **kwargs)

                with monkeypatch.context() as patch:
                    patch.setattr(software_sequence, "run_dual_channel", fail_execution)
                    job = await run(client, "run-software-sequence", document={
                        "version": 1, "steps": [{"action": "wait", "arguments": {"seconds": 0}},
                                                {"action": "dual-channel-status", "arguments": {}}],
                    })
                    assert job["status"] == "failed", job
                    assert job["result"]["failed_step"]["step"] == 2
                    assert attempts == ["dual-channel-status"]
                after = (await context(client))["readback"]
                assert after[source]["state"] == after[key]["state"] == "stale"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"

    asyncio.run(scenario())


def test_workflow_latest_success_survives_refresh_cleanup_failure(monkeypatch):
    from wavegen_tool_core.errors import VisaCleanupError
    from wavegen_tool_webui import device

    def failed_refresh(**kwargs):
        raise VisaCleanupError("fixture readback cleanup")

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            original = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
            assert original["status"] == "finished"
            with monkeypatch.context() as patch:
                patch.setattr(device, "query_status", failed_refresh)
                completed = await run(client, "apply-quick-output-preset", channel=1, preset="square")
            assert completed["status"] == "failed", completed
            assert completed["error"]["cleanup_failed"]
            assert completed["result"]["status"] == "completed"
            assert completed["result"]["executed"] is True
            key = "apply-quick-output-preset:1"
            assert (await context(client))["latest_results"][key] == completed["job_id"]

            simulator = app.state.jobs.device.simulators["keysight-33521b"]
            set_output(resource=simulator.resource_name, resource_manager_factory=simulator,
                       expected_model_id="keysight-33521b", state="on")
            rejected = await run(client, "apply-quick-output-preset", channel=1, preset="triangle")
            assert rejected["status"] == "failed"
            assert (await context(client))["latest_results"][key] == completed["job_id"]
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"

    asyncio.run(scenario())


def test_workflow_preflight_rejection_invalidates_old_output_evidence():
    async def scenario():
        factory = FakeVisa()
        async with browser(factory) as (client, _app):
            await select(client, mode="live", resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            external = {
                "resource": factory.simulator.resource_name,
                "resource_manager_factory": factory.simulator,
                "expected_model_id": "keysight-33521b",
            }
            for fail_query in (False, True):
                assert (await run(client, "status", channel=1))["status"] == "finished"
                before = await context(client)
                assert before["readback"]["1:basic"]["data"]["output_state"] == "off"
                if fail_query:
                    factory.fail_read = True
                else:
                    set_output(**external, state="on")
                writes = list(factory.writes)
                try:
                    rejected = await run(client, "apply-quick-output-preset", channel=1, preset="sine")
                    assert rejected["status"] == "failed"
                    assert rejected["result"]["cleanup"] is None
                    assert factory.writes == writes
                    current = await context(client)
                    assert current["detected_model"] == before["detected_model"]
                    assert current["readback"]["1:basic"]["state"] == "stale"
                    assert "1:output-evidence" not in current["readback"]
                finally:
                    factory.fail_read = False
                    set_output(**external, state="off")

    asyncio.run(scenario())


@pytest.mark.parametrize("channel, query_failed, close_failed, missing_scope", [
    (1, False, False, False), (2, True, False, False), (1, True, True, False),
    (1, False, False, True),
])
def test_workflow_preflight_invalidates_only_the_unconfirmed_channel(
    monkeypatch, channel, query_failed, close_failed, missing_scope,
):
    from wavegen_tool_core.errors import StatusQueryError, WaveformVerificationError
    from wavegen_tool_core.simulator import SimulatedResource
    from wavegen_tool_webui.host import ShutdownController

    original_query = SimulatedResource.query

    if missing_scope:
        from wavegen_tool_core.software_sequence import SoftwareSequenceError
        from wavegen_tool_webui import device

        execute = device.run_software_sequence

        def without_scope(*args, **kwargs):
            try:
                return execute(*args, **kwargs)
            except SoftwareSequenceError as exc:
                exc.preflight_channels = None
                raise

        monkeypatch.setattr(device, "run_software_sequence", without_scope)

    def fail_close():
        raise OSError("Failed to close preflight session")

    def query(session, command):
        if command == f"OUTPut{channel}?":
            if close_failed:
                monkeypatch.setattr(session, "close", fail_close)
            if query_failed:
                raise OSError("Failed output read")
            return "1"
        return original_query(session, command)

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            assert (await run(client, "read-status"))["status"] == "finished"
            document = {"version": 1, "steps": [
                {"action": "configure-sine", "arguments": {
                    "channel": ch, "frequency_hz": 1000, "amplitude_vpp": 0.1,
                }} for ch in (1, 2)
            ]}
            error_type = StatusQueryError if query_failed else WaveformVerificationError
            monkeypatch.setattr(error_type, "__str__", lambda self: "Reworded guard")
            monkeypatch.setattr(SimulatedResource, "query", query)
            rejected = await run(client, "run-software-sequence", document=document)
            assert rejected["status"] == "failed"
            assert rejected["result"]["cleanup"] is None
            assert rejected["result"]["completed_step_executions"] == 0
            assert rejected["error"]["cleanup_failed"] is close_failed
            assert rejected["error"]["code"] == error_type.code
            assert rejected["error"].get("reason") == (None if query_failed else "workflow_output_off")
            assert "Reworded guard" not in json.dumps(rejected)
            sources = (await context(client))["readback"]
            assert sources["topology"]["state"] == "stale"
            assert sources[f"{channel}:basic"]["state"] == "stale"
            expected = "stale" if missing_scope else "available"
            assert sources[f"{channel}:advanced"]["state"] == expected
            assert sources[f"{3 - channel}:basic"]["state"] == expected
            if close_failed:
                assert await ShutdownController(app).prepare() == ("core_cleanup_unconfirmed", [])

    asyncio.run(scenario())


def test_live_workflow_opened_features_and_capability_rejection_preserve_identity():
    async def scenario():
        factory = FakeVisa()
        async with browser(factory) as (client, _app):
            await select(client, mode="live", resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            before = await context(client)
            document = {"version": 1, "steps": [{"action": "configure-square", "arguments": {
                "channel": 1, "frequency_hz": 1000, "amplitude_vpp": 0.1,
                "am": {"shape": "square", "modulation_frequency_hz": 10,
                       "depth_percent": 50},
            }}]}
            waveform = {"action": document["steps"][0]["action"], "arguments": {
                key: value for key, value in document["steps"][0]["arguments"].items()
                if key != "channel"
            }}
            # Non-sine modulation shapes are Product Live in every workflow
            # entry point; review plans them without instrument I/O.
            writes, queries = list(factory.writes), list(factory.queries)
            for action, arguments in (
                ("run-timed-output", {"channel": 1, "waveform": waveform, "duration_s": 1}),
                ("run-waveform-sequence", {"channel": 1, "waveforms": [
                    {"waveform": {"action": "configure-sine", "arguments": {
                        "frequency_hz": 1000, "amplitude_vpp": 0.1}}, "duration_s": 1},
                    {"waveform": waveform, "duration_s": 1},
                ]}),
                ("run-software-sequence", {"document": document}),
            ):
                response = await client.post("/api/workflows/review", json={
                    "revision": before["revision"], "action": action,
                    "arguments": arguments,
                })
                assert response.status_code == 200, response.text
                assert (await context(client))["active_job"] is None
            assert factory.writes == writes and factory.queries == queries
            # Capability limits still fail closed on the detected 33521B:
            # other-channel modulation and dual status need two channels.
            # The rejection must not be mistaken for a lost identity.
            wait = {"action": "wait", "arguments": {"seconds": 0}}
            cross = {"action": "configure-sine", "arguments": {
                "frequency_hz": 1000, "amplitude_vpp": 0.1,
                "am": {"source": "ch2", "depth_percent": 50},
            }}
            for steps in (
                [wait, cross],
                [wait, {"action": "dual-channel-status", "arguments": {}}],
            ):
                arguments = {"document": {"version": 1, "steps": steps}}
                reviewed = await client.post("/api/workflows/review", json={
                    "revision": before["revision"],
                    "action": "run-software-sequence", "arguments": arguments,
                })
                assert reviewed.status_code == 422, reviewed.text
                error = reviewed.json()["error"]
                assert error["code"] == "waveform_parameter_error"
                assert error["reason"] == "workflow_two_channel"
                assert error["details"]["failed_step"]["step"] == 2
                # Submission admits the document; Core preflight rejects it
                # before any write and identity is preserved.
                submitted = await submit(client, "run-software-sequence", **arguments)
                assert submitted.status_code == 202, submitted.text
                job = await detail(client, submitted.json()["job_id"])
                assert job["status"] == "failed", job
                assert job["error"]["code"] == "waveform_parameter_error"
                assert job["error"]["reason"] == "workflow_two_channel"
                assert (await context(client))["active_job"] is None
            assert factory.writes == writes
            current = await context(client)
            for key in ("detected_model", "authorized", "revision", "readback"):
                assert current[key] == before[key]
            # Arbitrary catalog steps and the opened shape execute Live.
            catalog = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [wait, {
                    "action": "list-arbitrary-memory", "arguments": {"channel": 1},
                }],
            })
            assert catalog["status"] == "finished", catalog
            executed = await run(client, "run-software-sequence", document=document)
            assert executed["status"] == "finished", executed
            assert factory.writes
            assert not factory.simulator.state.output_enabled
            writes = list(factory.writes)
            factory.idn = "Keysight Technologies,UNREGISTERED,fixture,1"
            rejected = await run(client, "run-software-sequence", document=document)
            assert rejected["status"] == "failed"
            assert rejected["error"]["code"] == "unsupported_instrument"
            assert "reason" not in rejected["error"]
            assert factory.writes == writes
            assert (await context(client))["detected_model"] is None

    asyncio.run(scenario())


def test_read_only_workflow_refreshes_requested_sources():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            assert (await run(client, "read-status"))["status"] == "finished"
            simulator = app.state.jobs.device.simulators["keysight-33521b"]
            configure_sine(resource=simulator.resource_name, resource_manager_factory=simulator,
                           expected_model_id="keysight-33521b", frequency_hz=2345, amplitude_vpp=0.1)
            document = {"version": 1, "steps": [{"action": "status", "arguments": {"channel": 1}}]}
            result = await run(client, "run-software-sequence", document=document)
            assert result["status"] == "finished", result
            assert set(result["result"]["refresh"]["sources"]) == {"1:basic"}
            assert (await context(client))["readback"]["1:basic"]["data"]["frequency_hz"] == 2345
            before = (await context(client))["readback"]
            for action, arguments in (("wait", {"seconds": 0}), ("read-errors", {})):
                document["steps"] = [{"action": action, "arguments": arguments}]
                result = await run(client, "run-software-sequence", document=document)
                assert result["status"] == "finished"
                assert "refresh" not in result["result"]
                assert (await context(client))["readback"] == before

    asyncio.run(scenario())


def test_read_only_workflow_failed_read_invalidates_only_attempted_source():
    async def scenario():
        factory = FakeVisa()
        async with browser(factory) as (client, _app):
            await select(client, mode="live", resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            status = {"action": "status", "arguments": {"channel": 1}}
            advanced = {"action": "readback-advanced", "arguments": {"channel": 1}}
            for completed in (0, 1):
                before = (await context(client))["readback"]
                assert before["1:basic"]["state"] == "available"
                assert before["1:advanced"]["state"] == "available"
                # Fail the first status or the second status of the same source.
                factory.fail_read_after = completed
                queries = len(factory.queries)
                writes = list(factory.writes)
                try:
                    job = await run(client, "run-software-sequence", document={
                        "version": 1, "steps": [status] * (completed + 1) + [advanced],
                    })
                    assert job["status"] == "failed", job
                    result = job["result"]
                    assert result["completed_step_executions"] == completed
                    assert result["failed_step"]["step"] == completed + 1
                    refresh = result["refresh"]
                    assert not refresh["ok"]
                    assert set(refresh["sources"]) == {"1:basic"}
                    assert refresh["sources"]["1:basic"]["state"] == "error"
                    current = await context(client)
                    basic = current["readback"]["1:basic"]
                    assert basic["state"] == "stale"
                    assert basic["data"] == before["1:basic"]["data"]
                    assert basic["last_success_at"] == before["1:basic"]["last_success_at"]
                    assert basic["error"]["stage"] == "readback"
                    assert basic["error"]["code"] == job["error"]["code"]
                    assert basic["attempted_at"] == refresh["sources"]["1:basic"]["attempted_at"]
                    assert "1:output-evidence" not in current["readback"]
                    assert current["readback"]["1:advanced"] == before["1:advanced"]
                    assert current["detected_model"] == "keysight-33521b"
                    assert factory.queries[queries:].count("OUTPut1?") == completed + 1
                    assert factory.writes == writes
                finally:
                    factory.fail_read_after = None
                assert (await run(client, "read-status"))["status"] == "finished"
                assert (await context(client))["readback"]["1:basic"]["state"] == "available"

    asyncio.run(scenario())


def test_workflow_review_reports_document_positions():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            revision = (await context(client))["revision"]
            waveform = {"action": "configure-sine", "arguments": {
                "frequency_hz": 1000, "amplitude_vpp": 0.1,
            }}
            for bad in (
                {"waveform": waveform, "duration_s": 10**12},
                {"waveform": {"action": "configure-sine", "arguments": {
                    "frequency_hz": -1, "amplitude_vpp": 0.1,
                }}, "duration_s": 1},
            ):
                response = await client.post("/api/workflows/review", json={
                    "revision": revision, "action": "run-waveform-sequence",
                    "arguments": {"channel": 1, "waveforms": [
                        {"waveform": waveform, "duration_s": 1}, bad,
                    ]},
                })
                assert response.status_code == 422, response.text
                assert response.json()["error"]["details"]["failed_step"]["step"] == 2
                assert (await context(client))["active_job"] is None

            for step, reason in (
                ({"action": "status", "arguments": {"channel": 2}}, "workflow_channel"),
                ({"action": "dual-channel-status", "arguments": {}}, "workflow_two_channel"),
            ):
                document = {"version": 1, "steps": [
                    {"action": "wait", "arguments": {"seconds": 0}}, step,
                ]}
                response = await client.post("/api/workflows/import", json={
                    "revision": revision, "action": "run-software-sequence", "channel": 1,
                    "text": json.dumps(document),
                })
                assert response.status_code == 200, response.text
                assert response.json()["warning"] == "workflow_context_mismatch"
                response = await client.post("/api/workflows/review", json={
                    "revision": revision, "action": "run-software-sequence",
                    "arguments": {"document": document},
                })
                assert response.status_code == 422, response.text
                error = response.json()["error"]
                assert error["code"] == "waveform_parameter_error"
                assert error["reason"] == reason
                assert error["details"]["failed_step"]["step"] == 2
                assert (await context(client))["active_job"] is None

    asyncio.run(scenario())


def test_workflow_review_model_capability_reasons():
    async def scenario():
        async with browser(never_open) as (client, _app):
            wait = {"action": "wait", "arguments": {"seconds": 0}}
            sine = {"action": "configure-sine", "arguments": {
                "frequency_hz": 1000, "amplitude_vpp": 0.1,
            }}

            def waveform_cases(waveform):
                return (
                    ("run-timed-output", {"channel": 1, "waveform": waveform, "duration_s": 1},
                     waveform, 1),
                    ("run-waveform-sequence", {"channel": 1, "waveforms": [
                        {"waveform": sine, "duration_s": 1}, {"waveform": waveform, "duration_s": 1},
                    ]}, [{"waveform": sine, "duration_s": 1}, {"waveform": waveform, "duration_s": 1}], 2),
                    sequence_case(waveform),
                )

            def sequence_case(step):
                document = {"version": 1, "steps": [wait, step]}
                return "run-software-sequence", {"document": document}, document, 2

            async def check_cases(compatible, incompatible, reason, cases):
                for action, arguments, document, position in cases:
                    await select(client, mode="dry-run", planning_model=compatible)
                    revision = (await context(client))["revision"]
                    payload = {"revision": revision, "action": action, "arguments": arguments}
                    accepted = await client.post("/api/workflows/review", json=payload)
                    assert accepted.status_code == 200, accepted.text
                    await select(client, planning_model=incompatible)
                    revision = (await context(client))["revision"]
                    imported = await client.post("/api/workflows/import", json={
                        "revision": revision, "action": action, "channel": 1,
                        "text": json.dumps(document),
                    })
                    assert imported.status_code == 200, imported.text
                    assert imported.json()["warning"] == "workflow_context_mismatch"
                    rejected = await client.post("/api/workflows/review", json={
                        **payload, "revision": revision,
                    })
                    assert rejected.status_code == 422, rejected.text
                    error = rejected.json()["error"]
                    assert error["code"] == "waveform_parameter_error"
                    assert error["reason"] == reason
                    assert error["details"]["failed_step"]["step"] == position
                    assert (await context(client))["active_job"] is None
                    assert (await client.get("/api/jobs")).json() == []

            cross = {"action": "configure-sine", "arguments": {
                **sine["arguments"], "am": {"source": "ch2", "depth_percent": 50},
            }}
            await check_cases("keysight-33512b", "keysight-33521b", "workflow_two_channel",
                              waveform_cases(cross))
            fast = {"action": "configure-sine", "arguments": {
                **sine["arguments"], "frequency_hz": 25e6,
            }}
            await check_cases("keysight-33521b", "keysight-33512b", "sine_frequency_range",
                              waveform_cases(fast))

            # The same model-dependent ceiling is used by the neighboring
            # waveform, modulation and native List planners. Keep their
            # diagnostic coverage here, not a duplicate Core limits matrix.
            pulse = {"frequency_hz": 1000, "pulse_width_s": 100e-6, "edge_time_s": 8.4e-9}
            for carrier, fields, reason in (
                ("square", {"frequency_hz": 25e6}, "carrier_frequency_range"),
                ("pulse", {"frequency_hz": 22e6, "pulse_width_s": 22e-9,
                           "edge_time_s": 8.4e-9}, "carrier_frequency_range"),
                ("noise", {"bandwidth_hz": 25e6}, "noise_bandwidth_range"),
                ("sine", {"frequency_hz": 1000, "am": {
                    "modulation_frequency_hz": 25e6, "depth_percent": 50}}, "modulation_frequency_range"),
                ("sine", {"frequency_hz": 1000, "fm": {
                    "modulation_frequency_hz": 25e6, "deviation_hz": 100}}, "modulation_frequency_range"),
                ("sine", {"frequency_hz": 1000, "sum": {
                    "modulation_frequency_hz": 25e6, "amplitude_percent": 10}}, "modulation_frequency_range"),
                ("pulse", {**pulse, "pwm": {
                    "modulation_frequency_hz": 25e6, "deviation_s": 10e-6}}, "modulation_frequency_range"),
                ("sine", {"frequency_hz": 1000, "fsk": {
                    "rate_hz": 10, "hop_frequency_hz": 25e6}}, "fsk_hop_frequency_range"),
                ("sine", {"frequency_hz": 18e6, "fm": {
                    "modulation_frequency_hz": 1000, "deviation_hz": 5e6}}, "fm_deviation_range"),
            ):
                waveform = {"action": "configure-" + carrier, "arguments": {"amplitude_vpp": 0.1, **fields}}
                await check_cases("keysight-33521b", "keysight-33512b", reason, waveform_cases(waveform))

            for carrier, start, stop in (
                ("sine", 1000, 25e6), ("square", 25e6, 1000), ("square", 1000, 25e6),
            ):
                step = {"action": f"configure-{carrier}-sweep", "arguments": {
                    "channel": 1, "start_frequency_hz": start, "stop_frequency_hz": stop,
                    "spacing": "linear", "sweep_time_s": 1, "amplitude_vpp": 0.1,
                }}
                await check_cases("keysight-33521b", "keysight-33512b", "sweep_frequency_range",
                                  (sequence_case(step),))
            for carrier in ("sine", "square"):
                step = {"action": f"configure-{carrier}-list-sweep", "arguments": {
                    "channel": 1, "frequencies_hz": [1000, 25e6], "dwell_s": 0.01,
                    "amplitude_vpp": 0.1,
                }}
                await check_cases("keysight-33521b", "keysight-33512b", "list_frequency_range",
                                  (sequence_case(step),))

            # Ramp and Triangle share a fixed waveform ceiling rather than
            # the model-wide Sine/Square ceiling. Invalid portable documents
            # cannot be imported on any model, but retain the step diagnosis.
            await select(client, planning_model="keysight-33512b")
            revision = (await context(client))["revision"]
            for carrier in ("ramp", "triangle"):
                for frequency, expected in ((200e3, 200), (201e3, 422)):
                    waveform = {"action": f"configure-{carrier}", "arguments": {
                        "frequency_hz": frequency, "amplitude_vpp": 0.1,
                    }}
                    sweep = {"action": f"configure-{carrier}-sweep", "arguments": {
                        "start_frequency_hz": 1000, "stop_frequency_hz": frequency,
                        "spacing": "linear", "sweep_time_s": 1, "amplitude_vpp": 0.1,
                    }}
                    native_list = {"action": f"configure-{carrier}-list-sweep", "arguments": {
                        "frequencies_hz": [1000, frequency], "dwell_s": 0.01, "amplitude_vpp": 0.1,
                    }}
                    for action, arguments, document, position in (
                        *waveform_cases(waveform), sequence_case(sweep), sequence_case(native_list),
                    ):
                        response = await client.post("/api/workflows/review", json={
                            "revision": revision, "action": action, "arguments": arguments,
                        })
                        assert response.status_code == expected, response.text
                        imported = await client.post("/api/workflows/import", json={
                            "revision": revision, "action": action, "channel": 1,
                            "text": json.dumps(document),
                        })
                        assert imported.status_code == expected, imported.text
                        if expected == 422:
                            for reply in (response, imported):
                                error = reply.json()["error"]
                                assert error["reason"] == "ramp_triangle_frequency_range"
                                assert error["details"]["failed_step"]["step"] == position
                        assert (await context(client))["active_job"] is None
                        assert (await client.get("/api/jobs")).json() == []

            frequency_step = {"channel": 1, "start_frequency_hz": 23e6, "stop_frequency_hz": 25e6,
                              "frequency_step_hz": 1e6, "dwell_s": 0.01}
            for model, status in (("keysight-33521b", 200), ("keysight-33512b", 422)):
                await select(client, planning_model=model)
                revision = (await context(client))["revision"]
                response = await client.post("/api/workflows/review", json={
                    "revision": revision, "action": "run-frequency-step", "arguments": frequency_step,
                })
                assert response.status_code == status, response.text
                if status == 422:
                    assert response.json()["error"]["reason"] == "list_frequency_range"
                assert (await context(client))["active_job"] is None
                assert (await client.get("/api/jobs")).json() == []

            playback = {"action": "configure-arbitrary", "arguments": {
                "channel": 1, "name": "EXP_RISE", "sample_rate_hz": 1e6, "amplitude_vpp": 0.1,
            }}
            native = {"action": "configure-arbitrary-sequence", "arguments": {
                "channel": 1, "document": {"version": 1, "name": "TEST_SEQ", "sample_rate_hz": 1e6,
                    "amplitude_vpp": 0.1, "trigger_source": "bus",
                    "steps": [{"waveform": "WAVE_A", "play_control": "once"}]},
            }}
            await check_cases("keysight-33512b", "keysight-33510b", "arbitrary_unsupported", (
                sequence_case({"action": "list-arbitrary-memory", "arguments": {"channel": 1}}),
                sequence_case(playback), sequence_case(native),
            ))
            playback["arguments"]["sample_rate_hz"] = 200e6
            native["arguments"]["document"]["sample_rate_hz"] = 200e6
            await check_cases("keysight-33521b", "keysight-33512b", "arbitrary_sample_rate_limit",
                              (sequence_case(playback), sequence_case(native)))
            # Direct submission still preserves Core's terminal planning error.
            job = await run(client, "run-software-sequence", document=sequence_case(playback)[2])
            assert job["status"] == "failed", job
            assert job["error"]["reason"] == "arbitrary_sample_rate_limit"
            assert job["result"]["failed_step"]["step"] == 2
            assert job["result"]["cleanup"] is None

    asyncio.run(scenario())


def test_workflow_review_fences_delayed_plans_and_refusals(monkeypatch):
    from wavegen_tool_webui import server

    original = server.review_workflow

    async def scenario():
        async with browser(never_open) as (client, _app):
            for invalid in (False, True):
                for fence in ("context", "epoch"):
                    await select(client, mode="dry-run", planning_model="keysight-33512b")
                    before = await context(client)
                    entered, release = Event(), Event()

                    def delayed(*args):
                        entered.set()
                        assert release.wait(5), "Review test gate timed out"
                        return original(*args)

                    monkeypatch.setattr(server, "review_workflow", delayed)
                    waveform = {"action": "configure-sine", "arguments": {
                        "frequency_hz": 25e6 if invalid else 1000, "amplitude_vpp": 0.1,
                    }}
                    request = {"revision": before["revision"], "action": "run-timed-output",
                               "arguments": {"waveform": waveform, "duration_s": 1}}
                    task = asyncio.create_task(client.post("/api/workflows/review", json=request))
                    try:
                        assert await asyncio.to_thread(entered.wait, 3)
                        if fence == "context":
                            await select(client, planning_model="keysight-33521b")
                            expected = "stale_context"
                        else:
                            reply = await client.post("/api/reconcile", json={})
                            assert reply.status_code == 200
                            client.headers["X-Wavegen-Mutation-Epoch"] = str(reply.json()["mutation_epoch"])
                            expected = "stale_mutation"
                    finally:
                        release.set()
                        response = await asyncio.wait_for(task, 5)
                    assert response.status_code == 409, response.text
                    assert response.json()["error"] == {"code": expected}
                    assert (await context(client))["active_job"] is None
                    assert (await client.get("/api/jobs")).json() == []
                    # A fresh request under the new generation is still usable.
                    monkeypatch.setattr(server, "review_workflow", original)
                    await select(client, planning_model="keysight-33521b")
                    request["revision"] = (await context(client))["revision"]
                    accepted = await client.post("/api/workflows/review", json=request)
                    assert accepted.status_code == 200, accepted.text

            # Same-generation discard after the worker has finished planning.
            before = await context(client)
            revision = before["revision"]
            headers = {"content-type": "application/octet-stream"}
            staged = await client.post(f"/api/arbitrary/files/workflow-csv/1?revision={revision}",
                                       content=b"0\n" * 8, headers=headers)
            standalone = await client.post(f"/api/arbitrary/files/csv/1?revision={revision}",
                                           content=b"0\n" * 8, headers=headers)
            assert staged.status_code == standalone.status_code == 200
            token = staged.json()["file_token"]
            standalone_token = standalone.json()["file_token"]
            request = {"revision": revision, "action": "run-software-sequence", "arguments": {
                "document": {"version": 1, "steps": [{"action": "upload-arbitrary",
                    "arguments": {"channel": 1, "name": "WAVE_A", "path": "portable.csv"}}]},
                "file_bindings": {"1": token},
            }}
            assert (await client.post("/api/workflows/review", json=request)).status_code == 200
            entered, release = Event(), Event()

            def delayed_completed(*args):
                result = original(*args)
                entered.set()
                assert release.wait(5), "Review test gate timed out"
                return result

            monkeypatch.setattr(server, "review_workflow", delayed_completed)
            task = asyncio.create_task(client.post("/api/workflows/review", json=request))
            try:
                assert await asyncio.to_thread(entered.wait, 3)
                discarded = await client.post("/api/arbitrary/discard", json={
                    "revision": revision, "channel": 1, "file_token": token,
                })
                assert discarded.status_code == 200
                assert (await context(client))["revision"] == revision
                assert (await context(client))["mutation_epoch"] == before["mutation_epoch"]
            finally:
                release.set()
                response = await asyncio.wait_for(task, 5)
            assert response.status_code == 400, response.text
            assert response.json()["error"] == {"code": "invalid_file_token"}
            assert (await client.post("/api/jobs", json=request)).status_code == 400
            assert (await client.get("/api/jobs")).json() == []
            assert (await client.post("/api/arbitrary/discard", json={
                "revision": revision, "channel": 1, "file_token": standalone_token,
            })).status_code == 200

    asyncio.run(scenario())


def test_workflow_csv_lost_response_receipt_is_discard_only():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            revision = (await context(client))["revision"]
            base = f"/api/arbitrary/files/workflow-csv/1?revision={revision}"
            headers = {"content-type": "application/octet-stream"}
            others = set()
            for _ in range(249):
                first = await client.post(base, content="0\n" * 8, headers=headers)
                assert first.status_code == 200
                others.add(first.json()["file_token"])
            assert len(others) == 249
            standalone = await client.post(
                f"/api/arbitrary/files/csv/1?revision={revision}",
                content="0\n" * 8, headers=headers,
            )
            assert standalone.status_code == 200
            receipt = "receipt-" + "a" * 32
            received = await client.post(base + "&receipt=" + receipt,
                                         content="0.5\n" * 8, headers=headers)
            assert received.status_code == 200
            token = received.json()["file_token"]
            path = app.state.jobs.files.resolve(token, revision, 1, workflow=True).path
            document = {"version": 1, "steps": [{"action": "upload-arbitrary",
                "arguments": {"channel": 1, "name": "WAVE_A", "path": "portable.csv"}}]}
            denied = await submit(client, "run-software-sequence", document=document,
                                  file_bindings={"1": receipt})
            assert denied.status_code == 400
            assert path.exists()
            blocked = await client.post(base, content="0\n" * 8, headers=headers)
            assert blocked.status_code == 400
            wrong_channel = await client.post("/api/arbitrary/discard", json={
                "revision": revision, "channel": 2, "file_token": receipt,
            })
            assert wrong_channel.status_code == 400
            assert path.exists()
            discarded = await client.post("/api/arbitrary/discard", json={
                "revision": revision, "channel": 1, "file_token": receipt,
            })
            assert discarded.status_code == 200
            assert not path.exists()
            assert set(app.state.jobs.files.workflow_staged) == others
            assert app.state.jobs.files.resolve(standalone.json()["file_token"], revision, 1).path.exists()
            replacement = await client.post(base + "&receipt=receipt-" + "b" * 32,
                                            content="0\n" * 8, headers=headers)
            assert replacement.status_code == 200

    asyncio.run(scenario())


def test_workflow_write_refresh_uses_executed_steps_and_actual_sources():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            assert (await run(client, "read-status"))["status"] == "finished"
            for channel in (1, 2):
                for action in ("readback-waveform", "readback-output", "list-arbitrary-memory"):
                    assert (await run(client, action, channel=channel))["status"] == "finished"
            revision = (await context(client))["revision"]
            files = app.state.jobs.files

            async def stage():
                response = await client.post(
                    f"/api/arbitrary/files/workflow-csv/1?revision={revision}",
                    content=b"0\n" * 8, headers={"content-type": "application/octet-stream"},
                )
                assert response.status_code == 200, response.text
                token = response.json()["file_token"]
                return token, files.resolve(token, revision, 1, workflow=True).path

            upload = {"action": "upload-arbitrary", "arguments": {
                "channel": 1, "name": "WAVE_A", "path": "portable.csv",
            }}
            wait = {"action": "wait", "arguments": {"seconds": 20}}
            before = (await context(client))["readback"]
            token, path = await stage()
            accepted = await submit(client, "run-software-sequence", document={
                "version": 1, "steps": [wait, upload],
            }, file_bindings={"2": token})
            assert accepted.status_code == 202
            job_id = accepted.json()["job_id"]
            for _ in range(250):
                current = (await client.get("/api/jobs/" + job_id)).json()
                if (current.get("progress") or {}).get("current_action") == "wait":
                    break
                await asyncio.sleep(0.01)
            else:
                pytest.fail("No workflow wait checkpoint")
            assert (await client.post("/api/jobs/" + job_id + "/cancel")).status_code == 202
            job = await detail(client, job_id)
            assert job["status"] == "cancelled", job
            assert job["result"]["completed_step_executions"] == 0
            assert job["result"]["cleanup"]["attempted_channels"] == []
            assert "refresh" not in job["result"]
            assert (await context(client))["readback"] == before
            assert not path.exists()
            assert not files.workflow_staged

            token, path = await stage()
            job = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [upload],
            }, file_bindings={"1": token})
            assert job["status"] == "finished", job
            assert set(job["result"]["refresh"]["sources"]) == {"1:catalog"}
            after = (await context(client))["readback"]
            assert {key: value for key, value in after.items() if key != "1:catalog"} == {
                key: value for key, value in before.items() if key != "1:catalog"
            }
            assert "WAVE_A" in after["1:catalog"]["data"]["known_segments"]
            assert not path.exists()
            assert not files.workflow_staged

            # Output OFF follows the standalone Basic-only refresh contract.
            off = {"action": "output", "arguments": {"channel": 1, "enabled": False}}
            job = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [off],
            })
            assert job["status"] == "finished", job
            assert set(job["result"]["refresh"]["sources"]) == {"1:basic"}
            current = (await context(client))["readback"]
            for key in ("1:advanced", "1:catalog", "2:basic", "2:advanced", "2:waveform", "2:output", "2:catalog"):
                assert current[key] == after[key]
            for key in ("1:waveform", "1:output", "topology"):
                assert current[key]["state"] == "stale"
                assert current[key]["last_success_at"] == after[key]["last_success_at"]

            # Explicit read in a mixed sequence is not lost, and actual
            # cleanup after ON still refreshes the affected output.
            on = {"action": "output", "arguments": {"channel": 1, "enabled": True}}
            read = {"action": "readback-advanced", "arguments": {"channel": 2}}
            job = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [read, on, off],
            }, confirm_output=True)
            assert job["status"] == "finished", job
            assert job["result"]["cleanup"]["confirmed_off_channels"] == [1]
            assert set(job["result"]["refresh"]["sources"]) == {"1:basic", "2:advanced"}
            current = (await context(client))["readback"]
            assert current["1:basic"]["data"]["output_state"] == "off"
            assert current["1:advanced"] == after["1:advanced"]

            # An initial CH1 OFF guard rejection must not invalidate a later,
            # unexecuted CH2 upload or its existing readback/catalog.
            assert (await run(client, "read-status"))["status"] == "finished"
            for channel in (1, 2):
                for action in ("readback-waveform", "readback-output", "list-arbitrary-memory"):
                    assert (await run(client, action, channel=channel))["status"] == "finished"
            before = (await context(client))["readback"]
            assert all(before[f"2:{kind}"]["state"] == "available"
                       for kind in ("basic", "advanced", "waveform", "output", "catalog"))
            response = await client.post(f"/api/arbitrary/files/workflow-csv/2?revision={revision}",
                                         content=b"0\n" * 8,
                                         headers={"content-type": "application/octet-stream"})
            assert response.status_code == 200
            token = response.json()["file_token"]
            path = files.resolve(token, revision, 2, workflow=True).path
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            external = {"resource": simulator.resource_name, "resource_manager_factory": simulator,
                        "expected_model_id": "keysight-33512b", "channel": 1}
            set_output(**external, state="on")
            try:
                rejected = await run(client, "run-software-sequence", document={
                    "version": 1, "steps": [off, {"action": "upload-arbitrary", "arguments": {
                        "channel": 2, "name": "UNEXECUTED", "path": "portable.csv",
                    }}],
                }, file_bindings={"2": token})
                assert rejected["status"] == "failed"
                assert rejected["error"]["reason"] == "workflow_output_off"
                assert rejected["result"]["completed_step_executions"] == 0
                assert rejected["result"]["cleanup"] is None
                assert "refresh" not in rejected["result"]
                current = (await context(client))["readback"]
                assert current["1:basic"]["state"] == "stale"
                assert current["1:catalog"] == before["1:catalog"]
                assert {key: value for key, value in current.items() if key.startswith("2:")} == {
                    key: value for key, value in before.items() if key.startswith("2:")
                }
                assert not path.exists()
                assert not files.workflow_staged
                assert (await run(client, "status", channel=1))["status"] == "finished"
                assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "on"
                assert (await run(client, "list-arbitrary-memory", channel=2))["status"] == "finished"
                catalog = (await context(client))["readback"]["2:catalog"]["data"]
                assert "UNEXECUTED" not in catalog["names"]
            finally:
                set_output(**external, state="off")

    asyncio.run(scenario())


def test_read_only_workflow_stop_does_not_refresh_unexecuted_read(monkeypatch):
    from wavegen_tool_webui import device

    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate", planning_model="keysight-33521b")
            assert (await run(client, "read-status"))["status"] == "finished"
            before = (await context(client))["readback"]
            calls = []
            original = device.query_status

            def observed(**kwargs):
                calls.append(kwargs["channel"])
                return original(**kwargs)

            monkeypatch.setattr(device, "query_status", observed)
            accepted = await submit(client, "run-software-sequence", document={
                "version": 1, "steps": [
                    {"action": "wait", "arguments": {"seconds": 20}},
                    {"action": "status", "arguments": {"channel": 1}},
                ],
            })
            assert accepted.status_code == 202
            job_id = accepted.json()["job_id"]
            for _ in range(250):
                current = (await client.get("/api/jobs/" + job_id)).json()
                if (current.get("progress") or {}).get("current_action") == "wait":
                    break
                await asyncio.sleep(0.01)
            else:
                pytest.fail("No workflow wait checkpoint")
            assert (await client.post("/api/jobs/" + job_id + "/cancel")).status_code == 202
            job = await detail(client, job_id)
            assert job["status"] == "cancelled", job
            assert job["result"]["completed_step_executions"] == 0
            assert "refresh" not in job["result"]
            assert calls == []
            assert (await context(client))["readback"] == before

    asyncio.run(scenario())

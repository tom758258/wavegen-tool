"""Errors through the WebUI, without instrument hardware."""

import asyncio
import json

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from wavegen_tool_core.simulator import (  # noqa: E402
    Simulated33521BState,
    SimulatedResourceManagerFactory,
)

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


def test_refresh_cleanup_failure_preserves_operation_result():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            visa.fail_read_cleanup = True
            identified = await run(client, "identify")
            assert identified["status"] == "failed"
            assert identified["result"]["model_id"] == "keysight-33521b"
            assert identified["error"]["cleanup_failed"] is True
            assert not identified["result"]["refresh"]["ok"]
            assert (await context(client))["detected_model"] == "keysight-33521b"
            operation = await run(client, "configure-sine", frequency_hz=4321)
            assert operation["status"] == "failed"
            assert operation["result"]["executed"] is True
            assert operation["error"]["cleanup_failed"] is True
            assert operation["error"]["stage"] == "readback"
            assert operation["error"]["channel"] == 1
            assert not operation["result"]["refresh"]["ok"]
            assert not visa.simulator.state.output_enabled
            assert (await context(client))["latest_results"]["configure-sine:1"] == operation["job_id"]
            # The selected output adapter shares the same post-operation refresh boundary.
            output = await run(client, "output", channel=1, enabled=False)
            assert output["status"] == "failed"
            assert output["result"]["executed"] is True
            assert output["result"]["output_state"] == "off"
            assert output["error"]["stage"] == "readback"
            assert output["error"]["cleanup_failed"] is True
            assert (await context(client))["latest_results"]["output:1"] == output["job_id"]
            writes = list(visa.writes)
            read = await run(client, "read-status")
            assert read["status"] == "failed"
            assert read["error"]["cleanup_failed"] is True
            assert visa.writes == writes
            visa.fail_read_cleanup = False
            assert (await run(client, "read-status"))["status"] == "finished"
            source = (await context(client))["readback"]["1:basic"]
            assert source["state"] == "available"
            assert source["data"]["frequency_hz"] == 4321
            assert "error" not in source

    asyncio.run(scenario())


def test_operation_error_preserves_only_safe_core_evidence():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            # Invalid parameters and partial write failure must not invent an OFF observation.
            invalid = await run(client, "configure-sine", frequency_hz=-1)
            assert invalid["status"] == "failed"
            assert invalid["error"]["output_state"] is None
            assert not visa.writes
            visa.fail_write = True
            failed = await run(client, "configure-sine")
            assert failed["status"] == "failed"
            assert failed["error"]["stage"] == "operation"
            assert failed["error"]["channel"] == 1
            assert failed["error"]["output_state"] is None
            assert visa.writes[0] == "OUTPut1 OFF"
            visa.fail_write = False
            visa.fail_write_cleanup = True
            visa.queries.clear()
            cleanup = await run(client, "configure-sine")
            assert cleanup["status"] == "failed"
            assert cleanup["error"]["cleanup_failed"] is True
            assert cleanup["error"]["stage"] == "operation"
            assert cleanup["error"]["channel"] == 1
            assert "OUTPut1?" not in visa.queries
            assert cleanup["error"]["output_state"] is None
            assert FAKE_RESOURCE not in json.dumps(cleanup)
            assert "Fixture write session cleanup failure" not in json.dumps(cleanup)
            assert not visa.simulator.state.output_enabled

    asyncio.run(scenario())


def test_live_joint_arbitrary_authorization_and_provenance_isolation():
    async def scenario():
        visa = FakeVisa()
        visa.simulator = SimulatedResourceManagerFactory(
            Simulated33521BState(model_id="keysight-33512b")
        )
        visa.idn = visa.simulator.state.idn_response
        async with browser(visa) as (client, _app):
            async def stage(content, channel=1):
                revision = (await context(client))["revision"]
                return await client.post(
                    f"/api/arbitrary/files/csv/{channel}?revision={revision}",
                    content=content,
                    headers={"content-type": "application/octet-stream"},
                )

            async def authorize(value):
                current = await context(client)
                response = await client.post("/api/authorization", json={
                    "revision": current["revision"], "authorized": value,
                })
                assert response.status_code == 200, response.text

            csv = b"0\n-1\n1\n0.5\n0\n-0.5\n1\n0\n"
            # Simulator provenance for the same model/channel must never be
            # presented as, or pruned by, Live catalog evidence.
            await select(client, mode="simulate", planning_model="keysight-33512b")
            token = (await stage(csv)).json()["file_token"]
            uploaded = await run(client, "upload-arbitrary", channel=1,
                                 name="WAVE_SIM", file_token=token)
            assert uploaded["status"] == "finished", uploaded
            known = (await context(client))["readback"]["1:catalog"]["data"]["known_segments"]
            assert "WAVE_SIM" in known

            # Planning model deliberately differs from the detected model:
            # Live admission and execution must follow the detected 33512B.
            await select(client, planning_model="keysight-33521b")
            await select(client, mode="live", resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            current = await context(client)
            assert current["planning_model"] == "keysight-33521b"
            assert current["detected_model"] == "keysight-33512b"
            await authorize(False)
            # Writes keep Live Write Authorization; group ON also keeps its
            # confirmation. Reads and group OFF stay authorization-free.
            for action, args, status, code in (
                ("configure-tracking", {"mode": "on", "reference_channel": 1},
                 403, "live_write_not_authorized"),
                ("clear-arbitrary-memory", {"channel": 1, "confirm_clear": True},
                 403, "live_write_not_authorized"),
                ("output", {"channel": "all", "enabled": True},
                 400, "output_confirmation_required"),
                ("output", {"channel": "all", "enabled": True, "confirm_output": True},
                 403, "live_write_not_authorized"),
                ("sync-output", {"state": "on", "confirm_output": True},
                 403, "live_write_not_authorized"),
            ):
                rejected = await submit(client, action, **args)
                assert rejected.status_code == status, rejected.text
                assert rejected.json()["error"]["code"] == code
            assert (await run(client, "output", channel="all",
                              enabled=False))["status"] == "finished"
            topology = await run(client, "dual-channel-status")
            assert topology["status"] == "finished", topology
            assert (await context(client))["readback"]["topology"]["state"] == "available"
            catalog = await run(client, "list-arbitrary-memory", channel=1)
            assert catalog["status"] == "finished", catalog
            assert catalog["result"]["known_segments"] == {}
            assert "WAVE_SIM" not in catalog["result"]["names"]

            await authorize(True)
            tracked = await run(client, "configure-tracking", mode="on",
                                reference_channel=1)
            assert tracked["status"] == "finished", tracked
            assert tracked["result"]["refresh"]["ok"]
            assert (await run(client, "configure-tracking",
                              mode="off"))["status"] == "finished"
            staged = await stage(csv)
            assert staged.status_code == 200, staged.text
            uploaded = await run(client, "upload-arbitrary", channel=1,
                                 name="WAVE_LIVE",
                                 file_token=staged.json()["file_token"])
            assert uploaded["status"] == "finished", uploaded
            catalog = (await context(client))["readback"]["1:catalog"]["data"]
            assert "WAVE_LIVE" in catalog["names"]
            assert catalog["known_segments"] == {}
            playback = await run(client, "configure-arbitrary", channel=1,
                                 name="WAVE_LIVE", sample_rate_hz=1e6,
                                 amplitude_vpp=0.1, offset_v=0, load="50")
            assert playback["status"] == "finished", playback
            assert (await submit(client, "clear-arbitrary-memory", channel=1,
                                 confirm_clear=False)).status_code == 422
            cleared = await run(client, "clear-arbitrary-memory", channel=1,
                                confirm_clear=True)
            assert cleared["status"] == "finished", cleared
            catalog = (await context(client))["readback"]["1:catalog"]["data"]
            assert "WAVE_LIVE" not in catalog["names"]
            assert catalog["known_segments"] == {}
            rejected = await submit(client, "sync-output", state="on")
            assert rejected.status_code == 400
            assert rejected.json()["error"]["code"] == "output_confirmation_required"
            assert (await run(client, "configure-sync", source_channel=1,
                              mode="normal", polarity="normal"))["status"] == "finished"
            assert (await run(client, "sync-output", state="on",
                              confirm_output=True))["status"] == "finished"
            assert (await run(client, "sync-output",
                              state="off"))["status"] == "finished"
            # Group ON with authorization and confirmation, then group OFF.
            group = await run(client, "output", channel="all", enabled=True,
                              confirm_output=True)
            assert group["status"] == "finished", group
            assert visa.simulator.state.ch1.output_enabled
            assert visa.simulator.state.ch2.output_enabled
            assert (await run(client, "output", channel="all",
                              enabled=False))["status"] == "finished"
            # Other-channel modulation refreshes both channels Live.
            modulated = await run(client, "configure-sine", channel=1, am={
                "source": "ch2", "depth_percent": 50,
            })
            assert modulated["status"] == "finished", modulated
            sources = modulated["result"]["refresh"]["sources"]
            assert {"1:waveform", "2:basic", "2:advanced", "2:waveform"} <= set(sources)
            assert (await run(client, "configure-sine",
                              channel=1))["status"] == "finished"
            # Amplitude Ramp is Product Live; confirmation still required.
            rejected = await submit(
                client, "run-amplitude-ramp", channel=1, start_vpp=0.1,
                stop_vpp=0.1, step_vpp=0.1, dwell_s=0.01,
            )
            assert rejected.status_code == 400
            assert rejected.json()["error"]["code"] == "output_confirmation_required"
            ramp = await run(
                client, "run-amplitude-ramp", channel=1, start_vpp=0.1,
                stop_vpp=0.1, step_vpp=0.1, dwell_s=0.01, confirm_output=True,
            )
            assert ramp["status"] == "finished", ramp
            # A Live software sequence may mix joint, Arbitrary catalog and
            # settings-readback steps; refresh reflects the real device.
            sequence = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [
                    {"action": "configure-tracking",
                     "arguments": {"mode": "on", "reference_channel": 1}},
                    {"action": "dual-channel-status", "arguments": {}},
                    {"action": "list-arbitrary-memory", "arguments": {"channel": 1}},
                    {"action": "readback-advanced", "arguments": {"channel": 1}},
                    {"action": "configure-tracking", "arguments": {"mode": "off"}},
                ],
            })
            assert sequence["status"] == "finished", sequence
            sources = sequence["result"]["refresh"]["sources"]
            assert {"topology", "1:catalog", "1:advanced"} <= set(sources)
            assert sources["1:catalog"]["data"]["known_segments"] == {}
            # Importing a sequence with an Arbitrary upload step is admitted
            # Live for a detected model that supports Arbitrary.
            document = {"version": 1, "steps": [{
                "action": "upload-arbitrary",
                "arguments": {"channel": 1, "name": "WAVE_IMPORT", "path": "wave.csv"},
            }]}
            imported = await client.post("/api/workflows/import", json={
                "revision": (await context(client))["revision"],
                "action": "run-software-sequence", "channel": 1,
                "text": json.dumps(document),
            })
            assert imported.status_code == 200, imported.text
            assert "warning" not in imported.json()
            assert not visa.simulator.state.output_enabled

            # Simulator evidence survived the Live catalog and Clear.
            await select(client, mode="simulate", planning_model="keysight-33512b")
            catalog = await run(client, "list-arbitrary-memory", channel=1)
            assert "WAVE_SIM" in catalog["result"]["known_segments"]

            # 33512B over @py is rejected by Core at every Live entry point.
            await select(client, mode="live", backend="@py")
            writes = list(visa.writes)
            identified = await run(client, "identify")
            assert identified["status"] == "failed", identified
            assert identified["error"]["code"] == "unsupported_connection_scope"
            assert visa.writes == writes
            # Arbitrary file reception before Identify fails closed, and a
            # detected 33510B still rejects Arbitrary by capability.
            refused = await stage(csv)
            assert refused.status_code == 409, refused.text
            assert refused.json()["error"]["code"] == "identify_required"
            visa.simulator = SimulatedResourceManagerFactory(
                Simulated33521BState(model_id="keysight-33510b")
            )
            visa.idn = visa.simulator.state.idn_response
            await select(client, backend="system")
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await context(client))["detected_model"] == "keysight-33510b"
            refused = await stage(csv)
            assert refused.status_code == 400, refused.text
            assert refused.json()["error"] == {
                "code": "operation_not_admitted", "reason": "arbitrary_unsupported",
            }

    asyncio.run(scenario())


def test_arbitrary_webui_file_lifetime_catalog_and_sequence(monkeypatch):
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="dry-run", planning_model="keysight-33512b")

            async def stage(content, channel=1, kind="csv"):
                revision = (await context(client))["revision"]
                return await client.post(
                    f"/api/arbitrary/files/{kind}/{channel}?revision={revision}",
                    content=content, headers={"content-type": "application/octet-stream"},
                )

            csv = b"0\n-1\n1\n0.5\n0\n-0.5\n1\n0\n"
            native_json = json.dumps({
                "version": 1, "name": "TEST_SEQ", "sample_rate_hz": 1e6,
                "amplitude_vpp": 0.1, "trigger_source": "bus",
                "steps": [{"waveform": "WAVE_A", "play_control": "once"}],
            }).encode()
            # The shared file route must distinguish capability from channel
            # admission before reception, for standalone and workflow inputs.
            for model, channel, expected in (
                ("keysight-33510b", 1, {"code": "operation_not_admitted", "reason": "arbitrary_unsupported"}),
                ("keysight-33521b", 2, {"code": "unsupported_channel"}),
            ):
                await select(client, planning_model=model)
                for kind, data in (("csv", csv), ("workflow-csv", csv), ("sequence", native_json)):
                    refused = await stage(data, channel=channel, kind=kind)
                    assert refused.status_code == 400, refused.text
                    assert refused.json()["error"] == expected
                    assert (await context(client))["active_job"] is None
                assert (await client.get("/api/jobs")).json() == []
            await select(client, planning_model="keysight-33512b")
            for kind, data in (("csv", csv), ("workflow-csv", csv), ("sequence", native_json)):
                accepted = await stage(data, kind=kind)
                assert accepted.status_code == 200, accepted.text
                if kind != "sequence":
                    discarded = await client.post("/api/arbitrary/discard", json={
                        "revision": (await context(client))["revision"], "channel": 1,
                        "file_token": accepted.json()["file_token"],
                    })
                    assert discarded.status_code == 200, discarded.text
            monkeypatch.setattr("wavegen_tool_webui.arbitrary_files.MAX_CSV_BYTES", 64)
            assert (await stage(b"0" * 65)).status_code == 400
            invalid = await stage(b"header\n")
            assert invalid.status_code == 422
            assert invalid.json()["error"]["reason"] == "csv_number"
            out_of_range = await stage(b"2\n" + csv)
            assert out_of_range.status_code == 422
            assert out_of_range.json()["error"]["reason"] == "csv_range"

            # An invalid replacement must revoke the previous same-channel
            # input, not leave it available for an unintended upload.
            old = (await stage(csv)).json()["file_token"]
            peer = (await stage(csv, channel=2)).json()["file_token"]
            assert (await stage(b"header\n")).status_code == 422
            assert (await submit(client, "upload-arbitrary", channel=1,
                                 name="OLD", file_token=old)).status_code == 400
            peer_upload = await run(client, "upload-arbitrary", channel=2,
                                    name="PEER", file_token=peer)
            assert peer_upload["status"] == "finished"

            # A failed OS cleanup after context commit must report the new
            # context and revoke the old token, retaining a bounded retry path.
            from pathlib import Path
            old = (await stage(csv)).json()["file_token"]
            peer = (await stage(csv, channel=2)).json()["file_token"]
            original_unlink = Path.unlink
            failed_paths = []
            peer_paths = []

            def fail_old_unlink(path, *args, **kwargs):
                if path.name == old:
                    failed_paths.append(path)
                    raise PermissionError("private path")
                if path.name == peer:
                    peer_paths.append(path)
                return original_unlink(path, *args, **kwargs)

            with monkeypatch.context() as patch:
                patch.setattr(Path, "unlink", fail_old_unlink)
                changed = await select(client, planning_model="keysight-33521b")
                assert changed["planning_model"] == "keysight-33521b"
                assert changed["warning"] == {"code": "file_cleanup_error"}
                assert "private path" not in json.dumps(changed)
                assert (await context(client))["revision"] == changed["revision"]
                assert (await submit(client, "upload-arbitrary", channel=1,
                                     name="OLD", file_token=old)).status_code == 400
                assert failed_paths and failed_paths[0].exists()
                assert peer_paths and not peer_paths[0].exists()
            retried = await select(client, planning_model="keysight-33521b")
            assert "warning" not in retried and not failed_paths[0].exists()
            await select(client, planning_model="keysight-33512b")

            # Explicit discard, unfinished reception and terminal Job deletion
            # all revoke ownership before retrying physical file cleanup.
            old = (await stage(csv)).json()["file_token"]
            peer = (await stage(csv, channel=2)).json()["file_token"]
            with monkeypatch.context() as patch:
                patch.setattr(Path, "unlink", fail_old_unlink)
                discarded = await client.post("/api/arbitrary/discard", json={
                    "revision": (await context(client))["revision"],
                    "channel": 1, "file_token": old,
                })
                assert discarded.status_code == 400
                assert discarded.json()["error"]["code"] == "file_cleanup_error"
                invalid_token = await submit(client, "upload-arbitrary", channel=1,
                                             name="OLD", file_token=old)
                assert invalid_token.json()["error"]["code"] == "invalid_file_token"
                assert (await run(client, "upload-arbitrary", channel=2,
                                  name="PEER", file_token=peer))["status"] == "finished"
            assert (await stage(csv)).status_code == 200
            assert not failed_paths[-1].exists()

            # Fault injection uses the host-owned directory, not a real instrument.
            directory = Path(app.state.jobs.files.directory.name)
            for kind in ("csv", "sequence"):
                def fail_input_unlink(path, *args, **kwargs):
                    if path.parent == directory:
                        raise PermissionError("private path")
                    return original_unlink(path, *args, **kwargs)

                with monkeypatch.context() as patch:
                    patch.setattr(Path, "unlink", fail_input_unlink)
                    # Use CH2 so a valid staged CH1 file is not superseded.
                    rejected = await stage(b"invalid", channel=2, kind=kind)
                    assert rejected.json()["error"]["code"] == "file_cleanup_error"
                    residue = set(directory.iterdir())
                    assert len(residue) == 2
                    for _ in range(2):
                        rejected = await stage(csv, channel=2)
                        assert rejected.json()["error"]["code"] == "file_cleanup_error"
                        assert set(directory.iterdir()) == residue
                await select(client, planning_model="keysight-33512b")
                # An unchanged context retains CH1, but retries revoked inputs.
                assert len(list(directory.iterdir())) == 1

            terminal = (await stage(csv, channel=2)).json()["file_token"]
            with monkeypatch.context() as patch:
                patch.setattr(Path, "unlink", fail_input_unlink)
                uploaded = await run(client, "upload-arbitrary", channel=2,
                                     name="TERMINAL", file_token=terminal)
                assert uploaded["status"] == "failed"
                assert uploaded["result"]["executed"] is False
                assert uploaded["error"] == {"code": "file_cleanup_error", "cleanup_failed": True}
                assert (directory / terminal).exists()
                assert (await submit(client, "upload-arbitrary", channel=2,
                                     name="OLD", file_token=terminal)).status_code == 400
            await select(client, planning_model="keysight-33512b")
            assert not (directory / terminal).exists()

            staged = await stage(csv)
            assert staged.status_code == 200, staged.text
            record = staged.json()
            token = record["file_token"]
            assert record["inspection"]["sample_count"] == 8
            assert record["inspection"]["allocation_points"] == 128
            assert record["inspection"]["min_sample"] == -1
            assert record["inspection"]["max_sample"] == 1
            assert set(record) == {"file_token", "inspection"}
            assert (await submit(client, "upload-arbitrary", channel=1,
                                 name="WAVE_A", path="/private/path")).status_code == 422
            assert (await submit(client, "upload-arbitrary", channel=2,
                                 name="WAVE_A", file_token=token)).status_code == 400
            upload = await run(client, "upload-arbitrary", channel=1, name="WAVE_A", file_token=token)
            assert upload["status"] == "finished", upload
            assert upload["result"]["executed"] is False
            assert not app.state.jobs.device.simulators
            job = app.state.jobs.get(upload["job_id"])
            assert not Path(job.arguments.values["path"]).exists()
            assert token not in json.dumps(upload)
            assert job.arguments.values["path"] not in json.dumps(upload)
            assert (await submit(client, "upload-arbitrary", channel=1,
                                 name="WAVE_A", file_token=token)).status_code == 400
            catalog = await run(client, "list-arbitrary-memory", channel=1)
            assert catalog["result"]["executed"] is False
            assert "names" not in catalog["result"] and "free_points" not in catalog["result"]

            await select(client, mode="simulate")
            # Exercise Core's real guard paths through the HTTP adapter.
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            token_on = (await stage(csv)).json()["file_token"]
            blocked_upload = await run(client, "upload-arbitrary", channel=1,
                                       name="BLOCKED", file_token=token_on)
            assert blocked_upload["status"] == "failed"
            assert blocked_upload["error"]["reason"] == "arbitrary_output_off"
            assert (await run(client, "status", channel=1))["result"]["output_state"] == "on"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"

            from wavegen_tool_core.simulator import SimulatedResource
            original_query = SimulatedResource.query

            def low_capacity(resource, command):
                if command == "SOURce1:DATA:VOLatile:FREe?":
                    return "0"
                return original_query(resource, command)

            with monkeypatch.context() as patch:
                patch.setattr(SimulatedResource, "query", low_capacity)
                token_full = (await stage(csv)).json()["file_token"]
                no_space = await run(client, "upload-arbitrary", channel=1,
                                     name="BLOCKED", file_token=token_full)
                assert no_space["status"] == "failed"
                assert no_space["error"]["reason"] == "arbitrary_capacity"

            fresh_record = (await stage(csv)).json()
            fresh = fresh_record["file_token"]
            source_id = fresh_record["inspection"]["source_id"]
            assert source_id != fresh and source_id != record["inspection"]["source_id"]
            upload = await run(client, "upload-arbitrary", channel=1, name="WAVE_A", file_token=fresh)
            assert upload["status"] == "finished", upload
            state = await context(client)
            known = state["readback"]["1:catalog"]["data"]["known_segments"]
            assert known["WAVE_A"]["sample_count"] == 8
            assert known["WAVE_A"]["source_id"] == source_id
            assert fresh not in json.dumps(state)
            duplicate = (await stage(csv)).json()
            repeated = await run(client, "upload-arbitrary", channel=1,
                                 name="WAVE_A", file_token=duplicate["file_token"])
            assert repeated["status"] == "failed"
            assert repeated["error"]["reason"] == "arbitrary_duplicate"
            assert duplicate["file_token"] not in json.dumps(repeated)
            assert (await submit(client, "upload-arbitrary", channel=1,
                                 name="WAVE_B", file_token=source_id)).status_code == 400
            other = await run(client, "list-arbitrary-memory", channel=2)
            assert "WAVE_A" not in other["result"]["names"]
            assert not other["result"]["known_segments"]

            def coupled_rate(resource, command):
                if command == "RATE:COUPle:STATe?":
                    return "1"
                return original_query(resource, command)

            with monkeypatch.context() as patch:
                patch.setattr(SimulatedResource, "query", coupled_rate)
                blocked_playback = await run(
                    client, "configure-arbitrary", channel=1, name="WAVE_A",
                    sample_rate_hz=1e6, amplitude_vpp=0.1, offset_v=0, load="50",
                )
                assert blocked_playback["status"] == "failed"
                assert blocked_playback["error"]["reason"] == "arbitrary_rate_coupling"
            playback = await run(client, "configure-arbitrary", channel=1, name="WAVE_A",
                                 sample_rate_hz=1e6, amplitude_vpp=0.1, offset_v=0, load="50")
            assert playback["status"] == "finished", playback
            assert playback["result"]["output_state"] == "off"

            document = {"version": 1, "name": "TEST_SEQ", "sample_rate_hz": 1e6,
                        "amplitude_vpp": 0.1, "offset_v": 0, "load": "50",
                        "trigger_source": "bus", "steps": [
                            {"waveform": "WAVE_A", "play_control": "repeat", "repeat_count": 3},
                            {"waveform": "WAVE_A", "play_control": "onceWaitTrig"},
                        ]}
            loaded = await stage(json.dumps(document).encode(), kind="sequence")
            assert loaded.status_code == 200, loaded.text
            assert loaded.json()["document"] == document
            normalized = {**document, "sample_rate_hz": "1000000",
                          "amplitude_vpp": "0.1", "offset_v": "0"}
            loaded_numeric = await stage(json.dumps(normalized).encode(), kind="sequence")
            assert loaded_numeric.status_code == 200
            canonical = loaded_numeric.json()["document"]
            assert canonical == document
            assert type(canonical["sample_rate_hz"]) is float
            assert type(canonical["amplitude_vpp"]) is float
            assert type(canonical["offset_v"]) is float
            invalid = {**document, "trigger_slope": "negative"}
            assert (await stage(json.dumps(invalid).encode(), kind="sequence")).status_code == 422
            missing = {**document, "steps": [{"waveform": "MISSING", "play_control": "once"}]}
            rejected = await run(client, "configure-arbitrary-sequence", channel=1, document=missing)
            assert rejected["status"] == "failed"
            assert rejected["error"]["reason"] == "arbitrary_missing"
            sequence = await run(client, "configure-arbitrary-sequence", channel=1, document=document)
            assert sequence["status"] == "finished", sequence
            assert sequence["result"]["step_count"] == 2
            assert sequence["result"]["output_state"] == "off"
            assert (await submit(client, "clear-arbitrary-memory", channel=1,
                                 confirm_clear=False)).status_code == 422
            cleared = await run(client, "clear-arbitrary-memory", channel=1, confirm_clear=True)
            assert cleared["status"] == "finished", cleared
            catalog = (await context(client))["readback"]["1:catalog"]["data"]
            assert "WAVE_A" not in catalog["names"]
            assert not catalog["known_segments"]
            replacement = (await stage(csv)).json()
            assert replacement["inspection"]["source_id"] != source_id
            reupload = await run(client, "upload-arbitrary", channel=1, name="WAVE_A",
                                 file_token=replacement["file_token"])
            assert reupload["status"] == "finished", reupload
            known = (await context(client))["readback"]["1:catalog"]["data"]["known_segments"]
            assert known["WAVE_A"]["source_id"] == replacement["inspection"]["source_id"]

            # Exercise the Core truncation boundary without filling 1024 entries.
            monkeypatch.setattr("wavegen_tool_core.arbitrary._MAX_CATALOG_ENTRIES", 1)
            outside = (await stage(csv)).json()
            uploaded = await run(client, "upload-arbitrary", channel=1, name="WAVE_B",
                                 file_token=outside["file_token"])
            assert uploaded["status"] == "finished", uploaded
            catalog = (await context(client))["readback"]["1:catalog"]["data"]
            assert catalog["catalog_truncated"] and len(catalog["names"]) == 1
            assert "WAVE_B" not in catalog["names"]
            assert catalog["known_segments"]["WAVE_B"]["source_id"] == outside["inspection"]["source_id"]
            other = await run(client, "list-arbitrary-memory", channel=2)
            assert "WAVE_B" not in other["result"]["known_segments"]
            # Evict the expensive preview arrays without removing compact
            # upload evidence from another channel's truncated catalog.
            for index in range(16):
                staged_other = (await stage(csv, channel=2)).json()
                uploaded_other = await run(client, "upload-arbitrary", channel=2,
                                           name=f"PEER_{index}", file_token=staged_other["file_token"])
                assert uploaded_other["status"] == "finished", uploaded_other
            refreshed = await run(client, "list-arbitrary-memory", channel=1)
            known = refreshed["result"]["known_segments"]
            assert known["WAVE_B"]["source_id"] == outside["inspection"]["source_id"]
            assert known["WAVE_B"]["sample_count"] == 8
            assert "preview" not in known["WAVE_B"]
            playback = await run(client, "configure-arbitrary", channel=1, name="WAVE_B",
                                 sample_rate_hz=1e6, amplitude_vpp=0.1, offset_v=0, load="50")
            assert playback["status"] == "finished" and playback["result"]["output_state"] == "off"
            # Core rejects an independent Clear before writing when a peer
            # modulation route is active. Do not erase the upload evidence.
            for ch in (1, 2):
                assert (await run(client, "configure-sine", channel=ch))["status"] == "finished"
            modulated = await run(client, "configure-sine", channel=1, am={
                "source": "ch2", "depth_percent": 50,
            })
            assert modulated["status"] == "finished", modulated
            from wavegen_tool_core.errors import WaveformVerificationError
            with monkeypatch.context() as patch:
                patch.setattr(WaveformVerificationError, "__str__", lambda self: "Reworded guard")
                rejected_clear = await run(client, "clear-arbitrary-memory", channel=1, confirm_clear=True)
            assert "Reworded guard" not in json.dumps(rejected_clear)
            assert rejected_clear["status"] == "failed"
            assert rejected_clear["error"]["reason"] == "independent_modulation"
            refreshed = await run(client, "list-arbitrary-memory", channel=1)
            assert refreshed["result"]["known_segments"]["WAVE_B"]["source_id"] == outside["inspection"]["source_id"]
            assert (await run(client, "configure-sine", channel=1))["status"] == "finished"
            assert (await run(client, "clear-arbitrary-memory", channel=1,
                              confirm_clear=True))["status"] == "finished"
            assert not (await context(client))["readback"]["1:catalog"]["data"]["known_segments"]
            # Unknown post-write failures still discard provenance.
            staged_again = (await stage(csv)).json()
            assert (await run(client, "upload-arbitrary", channel=1, name="WAVE_C",
                              file_token=staged_again["file_token"]))["status"] == "finished"
            from wavegen_tool_core.errors import WaveformParameterError
            from wavegen_tool_core.simulator import SimulatedResource

            query = SimulatedResource.query

            def fail_completion(session, command):
                if command == "*OPC?":
                    raise WaveformParameterError("Injected after Clear")
                return query(session, command)

            with monkeypatch.context() as patch:
                patch.setattr(SimulatedResource, "query", fail_completion)
                failed = await run(client, "clear-arbitrary-memory", channel=1, confirm_clear=True)
            assert failed["error"]["code"] == "waveform_parameter_error"
            assert (await context(client))["readback"]["1:catalog"]["state"] == "stale"
            refreshed = await run(client, "list-arbitrary-memory", channel=1)
            assert not refreshed["result"]["known_segments"]

    asyncio.run(scenario())


def test_joint_failure_projects_only_confirmed_channel_evidence(monkeypatch):
    from wavegen_tool_core.errors import VisaWriteError, WaveformVerificationError, StatusQueryError
    from wavegen_tool_webui import device

    original_joint = device.run_dual_channel
    original_status = device.query_status
    failed = False

    def joint(action, args, **kwargs):
        nonlocal failed
        if action == "output" and args.get("enabled"):
            failed = True
            raise VisaWriteError("private diagnostic").attach_cleanup_errors(("private cleanup",))
        if failed and action == "dual-channel-status":
            raise WaveformVerificationError("private topology diagnostic")
        return original_joint(action, args, **kwargs)

    def status(**kwargs):
        if failed and kwargs["channel"] == 2:
            raise StatusQueryError("private channel diagnostic")
        return original_status(**kwargs)

    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            assert (await run(client, "read-status"))["status"] == "finished"
            monkeypatch.setattr(device, "run_dual_channel", joint)
            monkeypatch.setattr(device, "query_status", status)
            result = await run(client, "output", channel="all", enabled=True, confirm_output=True)
            assert result["status"] == "failed"
            assert result["error"]["cleanup_failed"] is True
            assert result["error"]["output_state"] is None
            assert "private" not in json.dumps(result)
            sources = (await context(client))["readback"]
            assert sources["1:basic"]["state"] == "available"
            assert sources["1:basic"]["data"]["output_state"] == "off"
            assert sources["2:basic"]["state"] == "stale"
            assert sources["topology"]["state"] == "stale"
            assert "output:all" not in (await context(client))["latest_results"]
            assert result["result"] is None
            evidence = result["error"]["refresh"]
            assert evidence["complete"] and not evidence["ok"]
            assert evidence["sources"]["1:basic"]["data"]["output_state"] == "off"
            assert evidence["sources"]["2:basic"]["state"] == "error"
            assert "data" not in evidence["sources"]["2:basic"]
            monkeypatch.setattr(device, "run_dual_channel", original_joint)
            monkeypatch.setattr(device, "query_status", original_status)
            assert (await run(client, "read-status"))["status"] == "finished"
            assert (await context(client))["readback"]["2:basic"]["state"] == "available"
            retained = await detail(client, result["job_id"])
            assert retained["error"]["refresh"] == evidence
            assert retained["status"] == "failed"
            assert "output:all" not in (await context(client))["latest_results"]

    asyncio.run(scenario())


@pytest.mark.parametrize("model", ["keysight-33512b", "keysight-33521b"])
def test_phase_sync_readback_preservation_and_uncertain_failure(monkeypatch, model):
    from wavegen_tool_core.errors import WaveformVerificationError
    from wavegen_tool_webui import device

    original_joint = device.run_dual_channel
    fail_after_write = False

    def joint(action, args, **kwargs):
        result = original_joint(action, args, **kwargs)
        if action == "phase-sync" and fail_after_write:
            raise WaveformVerificationError("Injected post-write verification failure", output_state="off")
        return result

    async def scenario():
        nonlocal fail_after_write
        monkeypatch.setattr(device, "run_dual_channel", joint)
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate", planning_model=model)
            channels = (1, 2) if model == "keysight-33512b" else (1,)
            for ch in channels:
                assert (await run(client, "configure-sine", channel=ch,
                                  phase_deg=20))["status"] == "finished"
                assert (await run(client, "read-settings", channel=ch))["status"] == "finished"
            if len(channels) == 2:
                assert (await run(client, "dual-channel-status"))["status"] == "finished"
            before = (await context(client))["readback"]
            assert before["1:waveform"]["state"] == "available"
            sync = await run(client, "phase-sync")
            assert sync["status"] == "finished" and sync["result"]["phase_settings_preserved"]
            assert (await context(client))["readback"] == before
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            before_reject = (await context(client))["readback"]
            with monkeypatch.context() as patch:
                patch.setattr(WaveformVerificationError, "__str__", lambda self: "Reworded guard")
                rejected = await run(client, "phase-sync")
            assert "Reworded guard" not in json.dumps(rejected)
            assert rejected["status"] == "failed"
            assert rejected["error"]["reason"] == "joint_outputs_off"
            assert (await context(client))["readback"] == before_reject
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            for ch in channels:
                assert (await run(client, "read-settings", channel=ch))["status"] == "finished"
            if len(channels) == 2:
                assert (await run(client, "dual-channel-status"))["status"] == "finished"
            fail_after_write = True
            failed = await run(client, "phase-sync")
            assert failed["status"] == "failed"
            assert failed["error"]["code"] == "waveform_verification_error"
            state = (await context(client))["readback"]
            for ch in channels:
                assert state[f"{ch}:waveform"]["state"] == "stale"
                assert state[f"{ch}:basic"]["state"] == "stale"
            if len(channels) == 2:
                assert state["topology"]["state"] == "stale"
            assert (await run(client, "read-settings", channel=1))["status"] == "finished"
            assert (await context(client))["readback"]["1:waveform"]["state"] == "available"

    asyncio.run(scenario())

"""Readback through the WebUI, without instrument hardware."""

import asyncio
from threading import Event

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from wavegen_tool_core import AMConfig, configure_dc, configure_sine, set_output  # noqa: E402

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


def test_dual_readback_and_planning_stay_in_their_modes(monkeypatch):
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            result = await run(client, "read-status")
            assert result["result"]["ok"] is True
            sources = result["result"]["sources"]
            assert set(sources) == {"1:basic", "1:advanced", "2:basic", "2:advanced", "topology"}
            topology = sources["topology"]["data"]
            assert topology["frequency_coupling"]["enabled"] is False
            assert topology["voltage_coupling"] is False
            assert set(topology["channel_status"]) == {"1", "2"}
            dual = await run(client, "dual-channel-status")
            assert dual["status"] == "finished"
            assert "resource" not in dual["result"]
            assert "identity" not in dual["result"]
            # A failure on an unrelated source must not affect selected writes.
            from wavegen_tool_webui import device

            query = device.query_status

            def selected_status(*, channel, **connection):
                assert channel == 2, "Unexpected readback of unrelated channel"
                return query(channel=channel, **connection)

            with monkeypatch.context() as patch:
                patch.setattr(device, "query_status", selected_status)
                previous = (await context(client))["readback"]
                configured = await run(client, "configure-sine", channel=2, frequency_hz=2345)
                assert configured["status"] == "finished"
                assert set(configured["result"]["refresh"]["sources"]) == {"2:basic", "2:advanced", "2:waveform"}
                after = (await context(client))["readback"]
                assert after["1:basic"] == previous["1:basic"]
                assert after["1:advanced"] == previous["1:advanced"]
                assert after["topology"] == {**previous["topology"], "state": "stale"}

                on = await run(client, "output", channel=2, enabled=True, confirm_output=True)
                assert on["status"] == "finished"
                assert set(on["result"]["refresh"]["sources"]) == {"2:basic"}
                current = (await context(client))["readback"]
                assert current["2:basic"]["data"]["output_state"] == "on"
                for source in ("1:basic", "1:advanced", "2:advanced", "topology"):
                    assert current[source] == after[source]
                assert (await context(client))["latest_results"]["output:2"] == on["job_id"]
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            before = set(app.state.jobs.device.simulators)
            await select(client, mode="dry-run", planning_model="keysight-33510b")
            for action, args in (
                ("output", {"channel": 1, "enabled": False}), ("trigger", {}),
                ("status", {"channel": 1}), ("readback-advanced", {"channel": 1}),
                ("read-errors", {"max_reads": 2}), ("read-status", {}),
            ):
                assert (await submit(client, action, **args)).status_code == 400
            planned = await run(client, "dual-channel-status")
            assert planned["status"] == "finished"
            assert planned["result"]["executed"] is False
            assert (await context(client))["readback"] == {}
            assert set(app.state.jobs.device.simulators) == before
            assert app.state.jobs.device.simulators["keysight-33512b"] is simulator
            await select(client, planning_model="keysight-33521b")
            assert (await submit(client, "dual-channel-status")).status_code == 400
            await select(client, mode="simulate", planning_model="keysight-33512b")
            current = await run(client, "status", channel=2)
            assert current["result"]["output_state"] == "on"

    asyncio.run(scenario())


def test_selected_readback_invalidates_companion_after_observed_transition():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            await run(client, "read-status")
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            connection = {
                "resource": simulator.resource_name,
                "expected_model_id": "keysight-33512b",
                "resource_manager_factory": simulator,
                "channel": 2,
            }

            def configure_am():
                configure_sine(
                    **connection, frequency_hz=1000, amplitude_vpp=0.1,
                    am=AMConfig(modulation_frequency_hz=100, depth_percent=20),
                )

            configure_am()
            await run(client, "read-status")
            previous = (await context(client))["readback"]
            assert previous["2:advanced"]["data"]["advanced_mode"] == "AM"
            # Unchanged carrier must not unnecessarily invalidate its companion.
            await run(client, "status", channel=2)
            assert (await context(client))["readback"]["2:advanced"] == previous["2:advanced"]
            configure_dc(**connection, voltage_v=0.1)
            basic = await run(client, "status", channel=2)
            assert basic["status"] == "finished"
            current = (await context(client))["readback"]
            assert current["2:basic"]["data"]["function"] == "DC"
            assert current["2:advanced"] == {**previous["2:advanced"], "state": "stale"}
            assert current["1:basic"] == previous["1:basic"]
            assert current["1:advanced"] == previous["1:advanced"]
            assert current["topology"]["state"] == "stale"
            assert (await context(client))["latest_results"]["status:2"] == basic["job_id"]

            await run(client, "read-status")
            previous = (await context(client))["readback"]
            assert previous["2:advanced"]["data"]["advanced_mode"] == "CW"
            configure_am()
            advanced = await run(client, "readback-advanced", channel=2)
            assert advanced["status"] == "finished"
            current = (await context(client))["readback"]
            assert current["2:advanced"]["data"]["advanced_mode"] == "AM"
            assert current["2:basic"] == {**previous["2:basic"], "state": "stale"}
            assert current["1:basic"] == previous["1:basic"]
            assert current["1:advanced"] == previous["1:advanced"]
            assert (await context(client))["latest_results"]["readback-advanced:2"] == advanced["job_id"]
            await run(client, "read-status")
            assert all(entry["state"] == "available"
                       for entry in (await context(client))["readback"].values())

    asyncio.run(scenario())


@pytest.mark.parametrize(("mode", "change"), [
    ("live", "carrier"),
    ("simulate", "carrier"),
    ("simulate", "output"),
    ("simulate", "unchanged"),
])
def test_cancelled_aggregate_preserves_only_consistent_cached_sources(monkeypatch, mode, change):
    from wavegen_tool_webui import device

    async def scenario():
        visa = FakeVisa()
        async with browser(visa if mode == "live" else never_open) as (client, app):
            if mode == "live":
                await select(client, resource=FAKE_RESOURCE)
                assert (await run(client, "identify"))["status"] == "finished"
                simulator = visa.simulator
                model = "keysight-33521b"
            else:
                model = "keysight-33512b"
                await select(client, mode=mode, planning_model=model)
                await run(client, "read-status")
                simulator = app.state.jobs.device.simulators[model]
            connection = {
                "resource": simulator.resource_name,
                "expected_model_id": model,
                "resource_manager_factory": simulator,
                "channel": 1,
            }
            configure_sine(
                **connection, frequency_hz=1000, amplitude_vpp=0.1,
                am=AMConfig(modulation_frequency_hz=100, depth_percent=20),
            )
            baseline = await run(client, "read-status")
            assert baseline["result"]["ok"]
            previous = (await context(client))["readback"]
            assert previous["1:advanced"]["data"]["advanced_mode"] == "AM"

            if change == "carrier":
                configure_dc(**connection, voltage_v=0.1)
            elif change == "output":
                set_output(**connection, state="on")

            started, release = Event(), Event()
            query = device.query_status

            def pause_basic(**kwargs):
                assert kwargs["channel"] == 1
                result = query(**kwargs)
                started.set()
                if not release.wait(5):
                    raise RuntimeError("Timed out waiting for test cancellation")
                return result

            with monkeypatch.context() as patch:
                patch.setattr(device, "query_status", pause_basic)
                submitted = await submit(client, "read-status")
                assert submitted.status_code == 202
                job_id = submitted.json()["job_id"]
                try:
                    assert await asyncio.to_thread(started.wait, 3)
                    response = await client.post("/api/jobs/" + job_id + "/cancel", json={})
                    assert response.status_code == 202
                finally:
                    release.set()
                cancelled = await detail(client, job_id)
            assert cancelled["status"] == "cancelled"
            assert not cancelled["result"]["complete"]
            assert set(cancelled["result"]["sources"]) == {"1:basic"}
            current = await context(client)
            sources = current["readback"]
            assert sources["1:basic"]["state"] == "available"
            if change == "carrier":
                assert sources["1:basic"]["data"]["function"] == "DC"
                assert sources["1:advanced"] == {**previous["1:advanced"], "state": "stale"}
            else:
                assert sources["1:advanced"] == previous["1:advanced"]
                if change == "output":
                    assert sources["1:basic"]["data"]["output_state"] == "on"
            if mode == "simulate":
                for source in ("2:basic", "2:advanced"):
                    assert sources[source] == previous[source]
                expected = "available" if change == "unchanged" else "stale"
                assert sources["topology"] == {**previous["topology"], "state": expected}
            assert current["latest_results"]["read-status"] == baseline["job_id"]
            assert not visa.writes
            assert (await run(client, "read-status"))["result"]["ok"]
            assert all(entry["state"] == "available"
                       for entry in (await context(client))["readback"].values())

    asyncio.run(scenario())


def test_queued_cancel_preserves_readback(monkeypatch):
    from wavegen_tool_webui.device import ChannelSettings, OutputSettings, SineSettings

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            assert (await run(client, "read-status"))["result"]["ok"]
            from pathlib import Path
            from wavegen_tool_webui.settings import SettingsArguments

            csv = b"0\n-1\n1\n0.5\n0\n-0.5\n1\n0\n"

            async def stage():
                revision = (await context(client))["revision"]
                response = await client.post(
                    f"/api/arbitrary/files/csv/1?revision={revision}",
                    content=csv, headers={"content-type": "application/octet-stream"},
                )
                assert response.status_code == 200, response.text
                return response.json()["file_token"]

            token = await stage()
            known = await run(client, "upload-arbitrary", channel=1,
                              name="KNOWN_SEG", file_token=token)
            assert known["status"] == "finished"
            before = await context(client)
            assert before["readback"]["1:catalog"]["state"] == "available"
            jobs = app.state.jobs

            def unexpected_execute(*args):
                raise AssertionError("Cancelled queued job entered Core")

            with monkeypatch.context() as patch:
                patch.setattr(jobs.device, "execute", unexpected_execute)
                for action, arguments in (
                    ("configure-sine", SineSettings(1234, 0.1, channel=1)),
                    ("output", OutputSettings(channel=2, enabled=True, confirm_output=True)),
                    ("status", ChannelSettings(channel=1)),
                ):
                    # No yield between admission and cancellation: deterministic queued path.
                    job = jobs.submit(action, before["revision"], arguments)
                    jobs.cancel(job)
                    cancelled = await detail(client, job.job_id)
                    assert cancelled["status"] == "cancelled"
                    assert cancelled["result"] is None
                    current = await context(client)
                    assert current["readback"] == before["readback"]
                    assert current["latest_results"] == before["latest_results"]

                for cleanup_fails in (False, True):
                    token = await stage()
                    staged = jobs.files.resolve(token, before["revision"], 1)
                    unlink = Path.unlink

                    def fail_unlink(path, *args, **kwargs):
                        if path == staged.path and cleanup_fails:
                            raise PermissionError("injected cleanup failure")
                        return unlink(path, *args, **kwargs)

                    with monkeypatch.context() as cleanup_patch:
                        cleanup_patch.setattr(Path, "unlink", fail_unlink)
                        # Match the HTTP adapter's synchronous ownership transfer.
                        job = jobs.submit("upload-arbitrary", before["revision"], SettingsArguments({
                            "channel": 1, "name": "CANCELLED_SEG", "path": str(staged.path),
                        }, inspection=staged.inspection))
                        jobs.files.take(staged)
                        jobs.cancel(job)
                        cancelled = await detail(client, job.job_id)
                        assert cancelled["status"] == ("failed" if cleanup_fails else "cancelled")
                        assert cancelled["result"] is None
                        if cleanup_fails:
                            assert cancelled["error"] == {"code": "file_cleanup_error", "cleanup_failed": True}
                        current = await context(client)
                        assert current["readback"] == before["readback"]
                        assert current["latest_results"] == before["latest_results"]
                        rejected = await submit(client, "upload-arbitrary", channel=1,
                                                name="CANCELLED_SEG", file_token=token)
                        assert rejected.json()["error"]["code"] == "invalid_file_token"
                        assert staged.path.exists() == cleanup_fails
                    await select(client, planning_model="keysight-33512b")
                    assert not staged.path.exists()

            playback = await run(client, "configure-arbitrary", channel=1, name="KNOWN_SEG",
                                 sample_rate_hz=1e6, amplitude_vpp=0.1, offset_v=0, load="50")
            assert playback["status"] == "finished"

    asyncio.run(scenario())


@pytest.mark.parametrize("has_basic", [False, True])
def test_sine_partial_refresh_retains_new_advanced_on_matching_topology(monkeypatch, has_basic):
    from wavegen_tool_core.errors import StatusQueryError
    from wavegen_tool_webui import device

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            await run(client, "dual-channel-status")
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            connection = {
                "resource": simulator.resource_name,
                "expected_model_id": "keysight-33512b",
                "resource_manager_factory": simulator,
                "channel": 1,
            }
            configure_dc(**connection, voltage_v=0.1)
            if has_basic:
                await run(client, "read-status")
            else:
                await run(client, "status", channel=2)
                await run(client, "readback-advanced", channel=2)
                await run(client, "dual-channel-status")
            before = (await context(client))["readback"]
            assert ("1:basic" in before) == has_basic
            assert before["topology"]["data"]["channel_status"]["1"]["function"] == "DC"

            def fail_basic(**kwargs):
                assert kwargs["channel"] == 1
                raise StatusQueryError("Fixture Basic refresh failure")

            with monkeypatch.context() as patch:
                patch.setattr(device, "query_status", fail_basic)
                applied = await run(client, "configure-sine", channel=1, frequency_hz=1234)
            assert applied["status"] == "finished"
            assert applied["result"]["executed"] is True
            assert applied["result"]["refresh"]["ok"] is False
            current = await context(client)
            assert current["latest_results"]["configure-sine:1"] == applied["job_id"]
            partial = current["readback"]
            assert partial["1:basic"]["state"] == ("stale" if has_basic else "error")
            assert partial["1:advanced"]["state"] == "available"
            assert partial["1:advanced"]["data"]["advanced_mode"] == "CW"

            assert (await run(client, "dual-channel-status"))["status"] == "finished"
            observed = (await context(client))["readback"]
            assert observed["topology"]["state"] == "available"
            assert observed["topology"]["data"]["channel_status"]["1"]["frequency_hz"] == 1234
            for source in ("1:basic", "1:advanced", "2:basic", "2:advanced"):
                assert observed[source] == partial[source]

            # Matching Basic catches up without invalidating Advanced or topology.
            await run(client, "status", channel=1)
            caught_up = (await context(client))["readback"]
            assert caught_up["1:basic"]["state"] == "available"
            assert caught_up["1:advanced"] == observed["1:advanced"]
            assert caught_up["topology"] == observed["topology"]

            # A genuinely new carrier transition still invalidates older evidence.
            configure_dc(**connection, voltage_v=0.1)
            await run(client, "dual-channel-status")
            changed = (await context(client))["readback"]
            assert changed["1:basic"] == {**caught_up["1:basic"], "state": "stale"}
            assert changed["1:advanced"] == {**caught_up["1:advanced"], "state": "stale"}
            for source in ("2:basic", "2:advanced"):
                assert changed[source] == before[source]

    asyncio.run(scenario())


def test_topology_read_invalidates_contradictory_channel_evidence():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            await run(client, "readback-advanced", channel=1)
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            connection = {
                "resource": simulator.resource_name,
                "expected_model_id": "keysight-33512b",
                "resource_manager_factory": simulator,
                "channel": 1,
            }

            def configure_am(amplitude):
                configure_sine(
                    **connection, frequency_hz=1000, amplitude_vpp=amplitude,
                    am=AMConfig(modulation_frequency_hz=100, depth_percent=20),
                )

            # Carrier transitions must be detected even before a Basic read.
            configure_am(0.1)
            await run(client, "readback-advanced", channel=1)
            await run(client, "dual-channel-status")
            previous = (await context(client))["readback"]
            assert "1:basic" not in previous
            assert previous["1:advanced"]["state"] == "available"
            assert previous["1:advanced"]["data"]["advanced_mode"] == "AM"
            configure_dc(**connection, voltage_v=0.1)
            await run(client, "dual-channel-status")
            current = (await context(client))["readback"]
            assert "1:basic" not in current
            assert current["1:advanced"] == {**previous["1:advanced"], "state": "stale"}
            assert current["topology"]["state"] == "available"

            configure_am(0.1)
            await run(client, "read-status")
            previous = (await context(client))["readback"]
            unchanged = await run(client, "dual-channel-status")
            assert unchanged["status"] == "finished"
            current = (await context(client))["readback"]
            for source in ("1:basic", "1:advanced", "2:basic", "2:advanced"):
                assert current[source] == previous[source]

            for change in ("amplitude", "output", "carrier"):
                previous = (await context(client))["readback"]
                if change == "amplitude":
                    configure_am(0.2)
                elif change == "output":
                    set_output(**connection, state="on")
                else:
                    configure_dc(**connection, voltage_v=0.1)
                observed = await run(client, "dual-channel-status")
                assert observed["status"] == "finished"
                current = (await context(client))["readback"]
                assert current["topology"]["state"] == "available"
                assert current["1:basic"] == {**previous["1:basic"], "state": "stale"}
                expected = "stale" if change == "carrier" else "available"
                assert current["1:advanced"] == {**previous["1:advanced"], "state": expected}
                for source in ("2:basic", "2:advanced"):
                    assert current[source] == previous[source]

                if change == "carrier":
                    # A fresh Advanced read must survive repeated matching topology.
                    await run(client, "readback-advanced", channel=1)
                    advanced = (await context(client))["readback"]["1:advanced"]
                    assert advanced["state"] == "available"
                    assert advanced["data"]["advanced_mode"] == "CW"
                    await run(client, "dual-channel-status")
                    current = (await context(client))["readback"]
                    assert current["1:advanced"] == advanced

                # Catching up to a newer, agreeing topology must not stale it.
                topology = current["topology"]
                advanced = current["1:advanced"]
                await run(client, "status", channel=1)
                current = (await context(client))["readback"]
                assert current["1:basic"]["state"] == "available"
                assert current["topology"] == topology
                assert current["1:advanced"] == advanced
                assert (await run(client, "read-status"))["result"]["ok"]
                assert all(entry["state"] == "available"
                           for entry in (await context(client))["readback"].values())

    asyncio.run(scenario())


def test_settings_readback_output_sync_and_variant_results():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            square = await run(client, "configure-square", channel=2, frequency_hz=1234,
                               high_level_v=0.25, low_level_v=-0.15, duty_cycle_percent=40)
            assert square["status"] == "finished", square
            assert square["result"]["output_state"] == "off"
            wave = await run(client, "readback-waveform", channel=2)
            assert wave["status"] == "finished", wave
            assert wave["result"]["settings"]["duty_cycle_percent"] == 40
            assert wave["result"]["settings"]["high_level_v"] == pytest.approx(0.25)
            for mode, options in (
                ("am", {"modulation_frequency_hz": 10, "depth_percent": 25}),
                ("fm", {"modulation_frequency_hz": 10, "deviation_hz": 100}),
            ):
                job = await run(client, "configure-sine", channel=1, **{mode: options})
                assert job["status"] == "finished", job
                assert job["variant"] == mode
            latest = (await context(client))["latest_results"]
            assert "configure-sine:1:am" in latest and "configure-sine:1:fm" in latest
            read = await run(client, "read-settings", channel=1)
            assert read["status"] == "finished", read
            assert set(read["result"]["sources"]) == {"1:basic", "1:advanced", "1:waveform"}
            output = await run(client, "configure-output", channel=2, polarity="inverted")
            assert output["status"] == "finished", output
            result = await run(client, "readback-output", channel=2)
            assert result["status"] == "finished", result
            assert result["result"]["settings"]["polarity"] == "inverted"
            assert result["result"]["settings"]["output_state"] == "off"
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            sync = await run(client, "configure-sync", source_channel=2,
                             mode="carrier", polarity="normal")
            assert sync["status"] == "finished", sync
            assert sync["channel"] is None
            result = await run(client, "readback-sync")
            assert result["result"]["source_channel"] == 2
            assert (await submit(client, "sync-output", state="on")).status_code == 400
            for state in ("on", "off"):
                job = await run(client, "sync-output", state=state, confirm_output=state == "on")
                assert job["status"] == "finished", job
                result = await run(client, "readback-sync")
                assert result["result"]["settings"]["sync_state"] == state
            basic = await run(client, "status", channel=1)
            assert basic["result"]["output_state"] == "on"
            await run(client, "output", channel=1, enabled=False)
            # An independent full settings observation must invalidate an
            # older contradictory carrier without fabricating Basic evidence.
            factory = app.state.jobs.device.simulators["keysight-33512b"]
            configure_dc(factory.resource_name, 0.2, channel=2,
                         expected_model_id="keysight-33512b", resource_manager_factory=factory)
            wave = await run(client, "readback-waveform", channel=2)
            assert wave["result"]["function"] == "DC"
            cached = (await context(client))["readback"]
            assert cached["2:basic"]["state"] == "stale"
            assert cached["2:waveform"]["state"] == "available"

    asyncio.run(scenario())


def test_full_settings_observation_order_preserves_newer_evidence(monkeypatch):
    from dataclasses import asdict

    from wavegen_tool_webui import device

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            await run(client, "configure-sine", channel=1)
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            configure_dc(simulator.resource_name, voltage_v=0.2, channel=1,
                         expected_model_id="keysight-33512b", resource_manager_factory=simulator)
            await run(client, "dual-channel-status")
            old = (await context(client))["readback"]
            assert old["1:basic"]["state"] == "stale"
            assert old["topology"]["state"] == "available"
            await run(client, "readback-waveform", channel=1)
            current = (await context(client))["readback"]
            assert current["1:waveform"]["state"] == "available"
            assert current["topology"] == old["topology"]

            original = device.query_output_settings

            def earlier_output(**kwargs):
                data = asdict(original(**kwargs))
                data["settings"]["output_state"] = "on"
                return data

            with monkeypatch.context() as patch:
                patch.setattr(device, "query_output_settings", earlier_output)
                applied = await run(client, "configure-output", channel=1, polarity="inverted")
            assert applied["status"] == "finished"
            current = (await context(client))["readback"]
            assert current["1:output"]["state"] == "stale"
            assert current["1:waveform"]["state"] == "available"
            assert current["1:waveform"]["data"]["settings"]["output_state"] == "off"

    asyncio.run(scenario())


def test_full_settings_conflicts_use_current_overlapping_observations():
    from wavegen_tool_core import OutputConfig, configure_noise, configure_output, configure_prbs

    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="simulate", planning_model="keysight-33512b")
            await run(client, "configure-sine", channel=1)
            await run(client, "readback-output", channel=1)
            await run(client, "readback-waveform", channel=2)
            simulator = app.state.jobs.device.simulators["keysight-33512b"]
            connection = {
                "resource": simulator.resource_name,
                "expected_model_id": "keysight-33512b",
                "resource_manager_factory": simulator,
                "channel": 1,
            }

            def sine(amplitude, phase=0):
                configure_sine(**connection, frequency_hz=1000, amplitude_vpp=amplitude,
                               phase_deg=phase)

            sine(0.2)
            await run(client, "readback-waveform", channel=1)
            previous = (await context(client))["readback"]
            assert previous["1:basic"]["state"] == "stale"
            assert previous["1:waveform"]["state"] == "available"
            await run(client, "status", channel=1)
            matching = (await context(client))["readback"]
            assert matching["1:waveform"] == previous["1:waveform"]
            sine(0.25)
            await run(client, "readback-waveform", channel=1)
            previous = (await context(client))["readback"]
            sine(0.3)
            await run(client, "status", channel=1)
            current = (await context(client))["readback"]
            assert current["1:basic"]["state"] == "available"
            assert current["1:waveform"] == {**previous["1:waveform"], "state": "stale"}
            assert current["2:waveform"] == previous["2:waveform"]
            # An agreeing Output settings observation must not age out a
            # different source simply because the amplitude changed.
            assert current["1:output"] == previous["1:output"]

            await run(client, "readback-waveform", channel=1)
            await run(client, "readback-output", channel=1)
            await run(client, "dual-channel-status")
            previous = (await context(client))["readback"]
            assert previous["1:output"]["state"] == "available"
            assert previous["1:waveform"]["state"] == "available"
            sine(0.3, 90)
            configure_output(**connection, config=OutputConfig(autorange_enabled=False, polarity="inverted"))
            await run(client, "dual-channel-status")
            current = (await context(client))["readback"]
            assert current["1:waveform"] == {**previous["1:waveform"], "state": "stale"}
            assert current["1:output"] == {**previous["1:output"], "state": "stale"}
            assert current["topology"]["state"] == "available"
            await run(client, "readback-waveform", channel=1)
            await run(client, "readback-output", channel=1)
            matching = (await context(client))["readback"]
            assert matching["topology"] == current["topology"]
            assert matching["1:output"]["state"] == "available"
            sine(0.3, 45)
            await run(client, "readback-waveform", channel=1)
            changed = (await context(client))["readback"]
            assert changed["topology"] == {**matching["topology"], "state": "stale"}
            await run(client, "dual-channel-status")
            previous = (await context(client))["readback"]
            configure_output(**connection, config=OutputConfig(autorange_enabled=True, polarity="normal"))
            await run(client, "readback-output", channel=1)
            current = (await context(client))["readback"]
            assert current["topology"] == {**previous["topology"], "state": "stale"}
            assert current["1:output"]["state"] == "available"
            assert current["2:waveform"] == previous["2:waveform"]

            for configure, field, rates in (
                (configure_noise, "bandwidth_hz", (1000, 2000, 3000)),
                (configure_prbs, "bit_rate_bps", (1e6, 2e6, 3e6)),
            ):
                configure(**connection, amplitude_vpp=0.1, **{field: rates[0]})
                await run(client, "read-settings", channel=1)
                await run(client, "readback-output", channel=1)
                previous = (await context(client))["readback"]
                assert previous["1:basic"]["state"] == "available"
                assert previous["1:waveform"]["state"] == "available"
                configure(**connection, amplitude_vpp=0.1, **{field: rates[1]})
                await run(client, "status", channel=1)
                current = (await context(client))["readback"]
                assert current["1:basic"]["data"][field] == rates[1]
                assert current["1:waveform"] == {**previous["1:waveform"], "state": "stale"}
                assert current["1:output"] == previous["1:output"]
                assert current["2:waveform"] == previous["2:waveform"]
                await run(client, "readback-waveform", channel=1)
                matching = (await context(client))["readback"]
                assert matching["1:basic"] == current["1:basic"]
                assert matching["1:waveform"]["data"]["settings"][field] == rates[1]
                configure(**connection, amplitude_vpp=0.1, **{field: rates[2]})
                await run(client, "readback-waveform", channel=1)
                current = (await context(client))["readback"]
                assert current["1:waveform"]["state"] == "available"
                assert current["1:waveform"]["data"]["settings"][field] == rates[2]
                assert current["1:basic"] == {**matching["1:basic"], "state": "stale"}
                assert current["1:output"] == matching["1:output"]
                assert current["2:waveform"] == matching["2:waveform"]
                await run(client, "status", channel=1)
                assert (await context(client))["readback"]["1:waveform"] == current["1:waveform"]

    asyncio.run(scenario())


def test_joint_webui_operations_use_core_and_isolate_group_results():
    async def scenario():
        async with browser(never_open) as (client, app):
            await select(client, mode="dry-run", planning_model="keysight-33512b")
            for action, args in (
                ("configure-frequency-coupling", {"state": "on", "mode": "offset",
                                                "offset_hz": 1000, "reference_channel": 2}),
                ("configure-voltage-coupling", {"state": "on"}),
                ("configure-tracking", {"mode": "invert", "reference_channel": 1}),
                ("configure-tracked-waveform", {"waveform": "sine", "arguments": {
                    "channel": 2, "frequency_hz": 1000, "amplitude_vpp": 0.1}}),
                ("configure-combine", {"channel": 1, "source": "ch2"}),
                ("output", {"channel": "all", "enabled": True, "confirm_output": True}),
                ("phase-sync", {}),
            ):
                planned = await run(client, action, **args)
                assert planned["status"] == "finished", planned
                assert planned["result"]["executed"] is False
            # Core defaults these joint updates to CH1 when channel is absent.
            for action, args in (
                ("update-coupled-frequency", {"frequency_hz": 3000}),
                ("update-coupled-voltage", {"amplitude_vpp": 0.2, "offset_v": 0.05}),
            ):
                planned = await run(client, action, **args)
                assert planned["status"] == "finished"
                assert planned["channel"] == planned["result"]["channel"] == 1
                latest = (await context(client))["latest_results"]
                assert latest[f"{action}:1"] == planned["job_id"]
                assert action not in latest
            assert not app.state.jobs.device.simulators
            assert not (await context(client))["readback"]
            assert (await submit(client, "output", channel="all", enabled=True)).status_code == 400

            await select(client, mode="simulate")
            for ch in (1, 2):
                assert (await run(client, "configure-sine", channel=ch))["status"] == "finished"
            selected = await run(client, "output", channel=1, enabled=False)
            rejected = await run(client, "update-coupled-voltage", channel=1,
                                 amplitude_vpp=0.2, offset_v=0.05)
            assert rejected["status"] == "failed"
            assert rejected["error"]["reason"] == "voltage_coupling_required"
            freq = await run(client, "configure-frequency-coupling", state="on", mode="ratio",
                             ratio=2, reference_channel=1)
            assert freq["status"] == "finished", freq
            conflict = await run(client, "configure-tracking", mode="on", reference_channel=1)
            assert conflict["status"] == "failed"
            assert conflict["error"]["reason"] == "topology_conflict"
            updated = await run(client, "update-coupled-frequency", channel=2, frequency_hz=4000)
            assert updated["status"] == "finished", updated
            channels = updated["result"]["channel_status"]
            assert channels["1"]["frequency_hz"] == 2000
            assert channels["2"]["frequency_hz"] == 4000

            voltage = await run(client, "configure-voltage-coupling", state="on")
            assert voltage["status"] == "finished", voltage
            updated = await run(client, "update-coupled-voltage", channel=1,
                                amplitude_vpp=0.2, offset_v=0.05)
            assert updated["status"] == "finished", updated
            for ch in ("1", "2"):
                assert updated["result"]["channel_status"][ch]["offset_v"] == pytest.approx(0.05)
            on = await run(client, "output", channel="all", enabled=True, confirm_output=True)
            assert on["status"] == "finished", on
            assert on["result"]["output_states"] == {"1": "on", "2": "on"}
            off = await run(client, "output", channel="all", enabled=False)
            assert off["status"] == "finished", off
            assert off["result"]["output_states"] == {"1": "off", "2": "off"}
            results = (await context(client))["latest_results"]
            assert results["output:1"] == selected["job_id"]
            assert results["output:all"] == off["job_id"]
            assert off["affected_channels"] == [1, 2]
            for action in ("configure-frequency-coupling", "configure-voltage-coupling"):
                assert (await run(client, action, state="off"))["status"] == "finished"

            tracked = await run(client, "configure-tracking", mode="invert", reference_channel=1)
            assert tracked["status"] == "finished", tracked
            joint = await run(client, "configure-tracked-waveform", waveform="sine", arguments={
                "channel": 2, "frequency_hz": 3000, "amplitude_vpp": 0.2, "offset_v": 0.1,
            })
            assert joint["status"] == "finished", joint
            assert joint["channel"] == 2 and joint["affected_channels"] == [1, 2]
            assert joint["result"]["channel_status"]["1"]["offset_v"] == pytest.approx(0.1)
            assert joint["result"]["channel_status"]["2"]["offset_v"] == pytest.approx(0.1)
            assert (await context(client))["latest_results"]["configure-tracked-waveform:2:sine"] == joint["job_id"]
            assert (await run(client, "configure-tracking", mode="off"))["status"] == "finished"
            combined = await run(client, "configure-combine", channel=1, source="ch2")
            assert combined["status"] == "finished", combined
            assert combined["result"]["channel_status"]["1"]["combine_source"] == "ch2"
            assert (await run(client, "configure-combine", channel=1, source="none"))["status"] == "finished"
            sync = await run(client, "phase-sync")
            assert sync["status"] == "finished" and sync["result"]["phase_settings_preserved"]

            await select(client, mode="dry-run", planning_model="keysight-33521b")
            assert (await submit(client, "output", channel="all", enabled=False)).status_code == 400
            assert (await run(client, "phase-sync"))["status"] == "finished"
            await select(client, mode="dry-run", planning_model="keysight-33510b")
            assert (await submit(client, "list-arbitrary-memory", channel=1)).status_code == 400
            await select(client, mode="live")
            for action, args in (
                ("phase-sync", {}), ("output", {"channel": "all", "enabled": False}),
                ("configure-tracking", {"mode": "off"}),
                ("list-arbitrary-memory", {"channel": 1}),
            ):
                assert (await submit(client, action, **args)).status_code == 400

    asyncio.run(scenario())

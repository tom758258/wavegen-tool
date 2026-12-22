"""Foreground HTTP/SSE and public Core integration, without instrument hardware."""

import asyncio
import json
import socket
from pathlib import Path
from threading import Event

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from wavegen_tool_core.simulator import (  # noqa: E402
    Simulated33521BState,
    SimulatedResourceManagerFactory,
)
from wavegen_tool_webui import icons  # noqa: E402
from wavegen_tool_webui.device import Context, Device, Selection  # noqa: E402
from wavegen_tool_webui.server import ForegroundServer, create_app  # noqa: E402
from wavegen_tool_webui.host import ShutdownController  # noqa: E402

from webui_support import (  # noqa: E402
    FAKE_RESOURCE,
    FakeVisa,
    ORIGIN,
    browser,
    context,
    detail,
    never_open,
    run,
    select,
    submit,
)


@pytest.mark.parametrize("layout", ["source", "installed-src", "installed-src-with-other-icon"])
def test_application_icons_match_desktop_assets(layout, tmp_path, monkeypatch):
    assets = Path(__file__).resolve().parents[2] / "desktop" / "assets"
    if layout != "source":
        # A target installation inside another Python project's src directory
        # must use its own packaged assets, not that project's desktop assets.
        package = tmp_path / "src" / "wavegen_tool_webui"
        static = package / "static"
        static.mkdir(parents=True)
        (tmp_path / "pyproject.toml").write_text(
            '[project]\nname = "other-project"\n', encoding="utf-8",
        )
        monkeypatch.setattr(icons, "__file__", str(package / "icons.py"))
        for name in ("wavegen-icon.ico", "wavegen-icon.png"):
            (static / name).write_bytes((assets / name).read_bytes())
            if layout == "installed-src-with-other-icon":
                other = tmp_path / "desktop" / "assets"
                other.mkdir(parents=True, exist_ok=True)
                (other / name).write_bytes(b"unrelated icon")

    async def scenario():
        async with browser(never_open) as (client, _app):
            page = await client.get("/")
            assert 'href="/static/wavegen-icon.ico"' in page.text
            for name in ("wavegen-icon.ico", "wavegen-icon.png"):
                url = f"/static/{name}"
                response = await client.get(url)
                assert response.status_code == 200
                assert response.content == (assets / name).read_bytes()
                assert response.headers["content-type"].startswith("image/")
                head = await client.head(url)
                assert head.status_code == 200
                assert not head.content

    asyncio.run(scenario())


def test_session_and_sse_snapshot_after_fast_completion():
    async def scenario():
        async with browser(never_open) as (client, _app):
            health = (await client.get("/api/health")).json()
            assert health["application"] == "wavegen-tool-webui"
            assert health["version"]
            await select(client, mode="dry-run")
            job = await run(client, "configure-sine")
            assert job["result"]["executed"] is False
            assert job["result"]["commands"]

            url = "/api/events?job_id=" + job["job_id"] + "&host=" + health["host_id"]
            for headers in (
                {"host": "wrong.example"},
                {"origin": "http://wrong.example"},
                {"sec-fetch-site": "cross-site"},
                {"cookie": "unexpected=1"},
            ):
                assert (await client.get(url, headers=headers)).status_code in {400, 403}
            absent_origin = await client.post(
                "/api/jobs", json={"action": "scan", "revision": 0}, headers={"origin": ""}
            )
            assert absent_origin.status_code == 403
            for headers in ({}, {"Last-Event-ID": str(job["revision"])}):
                stream = await client.get(url, headers=headers)
                assert stream.headers["content-type"].startswith("text/event-stream")
                assert "event: finished\n" in stream.text
                (payload,) = (
                    line[6:] for line in stream.text.splitlines() if line.startswith("data: ")
                )
                assert json.loads(payload)["job_id"] == job["job_id"]
                assert "result" not in json.loads(payload)
            assert len((await client.get("/api/jobs")).json()) == 1
            observation = (await client.get("/api/observation")).json()
            assert observation["context"]["active_job"] is None
            assert observation["jobs"] == [{
                key: value for key, value in job.items() if key not in {"result", "error"}
            }]
            assert observation["scan_job_id"] is None
            # Observation shares the existing local session and generation gates.
            for headers in (
                {"host": "wrong.example"},
                {"origin": "http://wrong.example"},
                {"sec-fetch-site": "cross-site"},
                {"cookie": "unexpected=1"},
                {"X-Wavegen-Host": "old-host"},
            ):
                rejected = await client.get("/api/observation", headers=headers)
                assert rejected.status_code in {400, 403, 409}

    asyncio.run(scenario())


def test_default_http_port_preserves_exact_origin_and_session_guards():
    async def scenario():
        async with browser(never_open, port=80) as (client, app):
            health = (await client.get("/api/health")).json()
            assert health["host_id"] == app.state.host_id
            # Standard HTTP clients omit :80; the explicit spelling is equivalent.
            assert (await client.get("/api/health", headers={
                "Host": "127.0.0.1:80", "Origin": "http://127.0.0.1:80",
            })).status_code == 200
            await select(client, mode="dry-run")
            job = await run(client, "configure-sine")
            assert job["status"] == "finished" and job["result"]["executed"] is False
            for headers in (
                {"Host": "localhost"},
                {"Host": "127.1"},
                {"Host": "127.0.0.1:81"},
                {"Origin": "http://127.0.0.1:81"},
                {"Origin": "http://localhost"},
                {"Cookie": "unexpected=1"},
                {"Sec-Fetch-Site": "cross-site"},
                [("Host", "127.0.0.1"), ("Host", "127.0.0.1:80")],
                [("Origin", "http://127.0.0.1"), ("Origin", "http://127.0.0.1:80")],
            ):
                assert (await client.get("/api/health", headers=headers)).status_code in {400, 403}
            assert (await client.post("/api/jobs", headers={"Origin": ""}, json={})).status_code == 403

    asyncio.run(scenario())


def test_simulator_uses_per_model_state_and_dry_run_does_not_mutate_it():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="simulate")
            configured = await run(client, "configure-sine", frequency_hz=1234)
            assert configured["result"]["executed"] is True
            assert configured["model_id"] == "keysight-33521b"
            assert configured["channel"] == 1
            assert configured["created_at"] <= configured["completed_at"]
            assert configured["result"]["output_state"] == "off"
            assert configured["result"]["refresh"]["ok"]
            observation = (await client.get("/api/observation")).json()
            assert observation["context"]["readback"]["1:basic"]["data"]["frequency_hz"] == 1234
            assert observation["context"]["active_job"] is None
            assert observation["jobs"][0]["job_id"] == configured["job_id"]
            assert observation["jobs"][0]["status"] == "finished"

            await select(client, mode="dry-run")
            plan = await run(client, "configure-sine", frequency_hz=5678)
            assert plan["result"]["executed"] is False
            observation = (await client.get("/api/observation")).json()
            assert observation["context"]["readback"] == {}
            assert observation["context"]["active_job"] is None
            assert observation["jobs"][0]["job_id"] == plan["job_id"]
            assert observation["jobs"][0]["mode"] == "dry-run"
            await select(client, mode="simulate", planning_model="keysight-33512b")
            other = await run(client, "configure-sine", frequency_hz=2222)
            assert set(other["result"]["refresh"]["sources"]) == {"1:basic", "1:advanced", "1:waveform"}
            assert other["model_id"] == "keysight-33512b"
            assert other["sequence"] > configured["sequence"]
            prior = (await client.get("/api/jobs/" + configured["job_id"])).json()
            assert prior["model_id"] == configured["model_id"]
            assert prior["created_at"] == configured["created_at"]
            await select(client, planning_model="keysight-33521b")
            await run(client, "read-status")
            readback = (await context(client))["readback"]
            assert readback["1:basic"]["data"]["frequency_hz"] == 1234
            assert "2:basic" not in readback

    asyncio.run(scenario())


def test_live_context_policy_authorization_and_refresh_failure():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            denied = await submit(client, "configure-sine")
            assert denied.json()["error"]["code"] == "live_resource_required"
            assert visa.opens == []
            assert (
                await client.post("/api/authorization", json={"revision": 0, "authorized": True})
            ).status_code == 400
            scan = await run(client, "scan")
            assert scan["scan_resources"][0]["resource"] == FAKE_RESOURCE
            assert scan["result"] == {"resource_count": 1}
            assert FAKE_RESOURCE not in json.dumps(scan["result"])
            assert FAKE_RESOURCE not in json.dumps((await client.get("/api/jobs")).json())
            assert (await context(client))["resource"] == ""
            newer = await run(client, "scan")
            assert newer["scan_resources"][0]["resource"] == FAKE_RESOURCE
            old_detail = (await client.get("/api/jobs/" + scan["job_id"])).json()
            assert "scan_resources" not in old_detail
            assert old_detail["result"] == {"resource_count": 1}
            opens = list(visa.opens)
            observation = (await client.get("/api/observation")).json()
            assert observation["context"]["active_job"] is None
            assert observation["scan_job_id"] == newer["job_id"]
            assert [job["job_id"] for job in observation["jobs"]] == [
                newer["job_id"], scan["job_id"],
            ]
            assert FAKE_RESOURCE not in json.dumps(observation)
            assert visa.opens == opens
            scan = newer

            await select(client, resource=FAKE_RESOURCE, expected_model="keysight-33512b")
            assert "scan_resources" not in (await client.get(
                "/api/jobs/" + scan["job_id"]
            )).json()
            assert (await client.get("/api/observation")).json()["scan_job_id"] is None
            assert (await run(client, "identify"))["error"]["code"] == "unsupported_instrument"
            await select(client, expected_model=None)
            visa.idn = "Keysight Technologies,UNREGISTERED,fixture,1"
            assert (await run(client, "identify"))["status"] == "failed"
            # 33510B is Product Live now; identification succeeds and the
            # detected model is authoritative.
            visa.idn = "Keysight Technologies,33510B,fixture,1"
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await context(client))["detected_model"] == "keysight-33510b"
            assert visa.writes == []
            visa.idn = visa.simulator.state.idn_response
            assert (await run(client, "identify"))["status"] == "finished"
            current = await select(client, backend="@py")
            assert not current["authorized"]
            assert (await run(client, "identify"))["status"] == "finished"
            current = await context(client)
            assert not current["authorized"]
            assert (await submit(client, "configure-sine")).status_code == 403
            bypass = await client.post(
                "/api/jobs",
                json={
                    "revision": current["revision"],
                    "action": "configure-sine",
                    "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
                    "authorized": True,
                },
            )
            assert bypass.status_code == 422
            await client.post(
                "/api/authorization",
                json={
                    "revision": current["revision"],
                    "authorized": True,
                },
            )
            previous = (await context(client))["readback"]["1:basic"]
            visa.fail_read = True
            operation = await run(client, "configure-sine")
            assert operation["status"] == "finished"
            assert operation["result"]["executed"] is True
            assert operation["result"]["refresh"]["ok"] is False
            stale = (await context(client))["readback"]["1:basic"]
            assert stale["state"] == "stale"
            assert stale["last_success_at"] == previous["last_success_at"]
            assert stale["last_success_revision"] == previous["last_success_revision"]
            assert stale["attempted_at"] >= previous["attempted_at"]
            assert stale["context_revision"] == (await context(client))["revision"]
            assert visa.writes
            assert not visa.simulator.state.output_enabled
            assert FAKE_RESOURCE not in json.dumps(operation)

            # Core checks the physical identity again for each Live write request.
            writes = list(visa.writes)
            visa.idn = "Keysight Technologies,33512B,fixture,1"
            assert (await run(client, "configure-sine"))["error"][
                "code"
            ] == "unsupported_instrument"
            assert visa.writes == writes
            assert (await context(client))["detected_model"] is None

    asyncio.run(scenario())


def test_two_tabs_share_slot_through_cooperative_stop():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (first, app):
            await select(first, resource=FAKE_RESOURCE)
            assert (await run(first, "identify"))["status"] == "finished"
            assert not visa.writes
            visa.block_read = True
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=ORIGIN,
                cookies=first.cookies,
                headers=first.headers,
            ) as second:
                try:
                    replies = await asyncio.gather(
                        submit(first, "read-status"), submit(second, "read-status")
                    )
                    accepted, rejected = sorted(replies, key=lambda item: item.status_code)
                    assert accepted.status_code == 202
                    assert rejected.status_code == 409
                    assert rejected.json()["error"]["code"] == "busy"
                    job_id = accepted.json()["job_id"]
                    assert await asyncio.to_thread(visa.read_started.wait, 3)
                    stopped = await second.post("/api/jobs/" + job_id + "/cancel", json={})
                    assert stopped.status_code == 202
                    assert stopped.json()["status"] == "cancel_requested"
                    rejected = await submit(first, "read-status")
                    assert rejected.status_code == 409
                    assert rejected.json()["error"]["code"] == "stopping"
                    for action, args in (
                        ("output", {"channel": 1, "enabled": False}), ("trigger", {}),
                    ):
                        blocked = await submit(second, action, **args)
                        assert blocked.status_code == 409
                        assert blocked.json()["error"]["code"] == "stopping"
                    assert (await second.get("/api/health")).json()["status"] == "stopping"
                    assert (await context(second))["active_job"]["job_id"] == job_id
                    observation = (await second.get("/api/observation")).json()
                    assert observation["context"]["active_job"] == observation["jobs"][0]
                    assert observation["jobs"][0]["status"] == "cancel_requested"
                finally:
                    visa.release_read.set()
                cancelled = await detail(first, job_id)
                assert cancelled["status"] == "cancelled"
                assert cancelled["result"]["ok"] is False
                assert cancelled["result"]["complete"] is False
                observation = (await second.get("/api/observation")).json()
                assert observation["context"]["active_job"] is None
                assert observation["jobs"][0]["job_id"] == job_id
                assert observation["jobs"][0]["status"] == "cancelled"
                assert not visa.writes

    asyncio.run(scenario())


def test_cancelled_read_invalidates_known_identity_loss():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            visa.idn = "Keysight Technologies,UNREGISTERED,fixture,1"
            visa.block_idn = True
            submitted = await submit(client, "read-status")
            job_id = submitted.json()["job_id"]
            try:
                assert await asyncio.to_thread(visa.read_started.wait, 3)
                response = await client.post("/api/jobs/" + job_id + "/cancel", json={})
                assert response.status_code == 202
                assert (await client.get("/api/health")).json()["status"] == "stopping"
            finally:
                visa.release_read.set()
            assert (await detail(client, job_id))["status"] == "failed"
            current = await context(client)
            assert current["detected_model"] is None
            assert not current["authorized"]
            assert current["readback"] == {}
            assert current["active_job"] is None
            assert (await submit(client, "configure-sine")).status_code == 403
            assert not visa.writes

    asyncio.run(scenario())


def test_host_generation_rejects_old_context_even_with_new_session():
    async def scenario():
        first_visa, second_visa = FakeVisa(), FakeVisa()
        async with browser(first_visa) as (first, _app):
            await select(first, resource=FAKE_RESOURCE)
            assert (await run(first, "identify"))["status"] == "finished"
            old = await context(first)
        async with browser(second_visa) as (second, _app):
            await select(second, resource="TCPIP::replacement-fixture::INSTR")
            assert (await run(second, "identify"))["status"] == "finished"
            current = await context(second)
            assert current["revision"] == old["revision"]
            assert current["host_id"] != old["host_id"]
            opens = list(second_visa.opens)
            old_header = {"X-Wavegen-Host": old["host_id"]}
            selection = {
                key: old[key] for key in (
                    "revision", "mode", "resource", "backend", "expected_model", "planning_model"
                )
            }
            requests = [
                ("/api/context", selection),
                ("/api/jobs", {
                    "revision": old["revision"], "action": "configure-sine",
                    "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
                }),
                ("/api/authorization", {"revision": old["revision"], "authorized": False}),
                ("/api/jobs/expired/cancel", {}),
            ]
            for path, payload in requests:
                rejected = await second.post(path, json=payload, headers=old_header)
                assert rejected.status_code == 409
                assert rejected.json()["error"]["code"] == "stale_host"
            del second.headers["X-Wavegen-Host"]
            missing = await second.post("/api/jobs", json=requests[1][1])
            assert missing.status_code == 409
            second.headers["X-Wavegen-Host"] = current["host_id"]
            assert (await second.get("/api/context", headers=old_header)).status_code == 409
            assert (await second.get(
                "/api/events", params={"job_id": "expired", "host": old["host_id"]}
            )).status_code == 409
            assert second_visa.opens == opens
            assert not second_visa.writes
            assert (await context(second))["revision"] == current["revision"]

    asyncio.run(scenario())


@pytest.mark.parametrize(("action", "subscriber"), [
    ("read-status", False), ("read-status", True), ("identify", True),
])
def test_socket_shutdown_stops_admission_before_stream_drain(action, subscriber):
    async def scenario():
        visa = FakeVisa()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            app = create_app(port=port, live_factory=visa)
            server = ForegroundServer(app, port=port)
            task = asyncio.create_task(server.serve(sockets=[listener]))
            origin = f"http://127.0.0.1:{port}"
            try:
                for _ in range(300):
                    if server.started:
                        break
                    await asyncio.sleep(0.01)
                assert server.started
                async with httpx.AsyncClient(base_url=origin, trust_env=False) as client:
                    assert (await client.get("/")).status_code == 200
                    client.headers["Origin"] = origin
                    health = (await client.get("/api/health")).json()
                    host = health["host_id"]
                    client.headers["X-Wavegen-Host"] = host
                    client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
                    await select(client, resource=FAKE_RESOURCE)
                    assert (await run(client, "identify"))["status"] == "finished"
                    visa.block_read = action == "read-status"
                    visa.block_idn = action == "identify"
                    submitted = await submit(client, action)
                    assert submitted.status_code == 202
                    job_id = submitted.json()["job_id"]
                    assert await asyncio.to_thread(visa.read_started.wait, 3)

                    async def stop_and_release():
                        server.should_exit = True
                        for _ in range(200):
                            if app.state.jobs.availability == "stopping":
                                break
                            await asyncio.sleep(0.01)
                        assert app.state.jobs.availability == "stopping"
                        assert app.state.jobs.active is not None
                        assert app.state.jobs.active.stop.is_set() == (action == "read-status")
                        assert not task.done()
                        visa.release_read.set()

                    if subscriber:
                        async with client.stream(
                            "GET", "/api/events", params={"job_id": job_id, "host": host}
                        ) as response:
                            assert response.status_code == 200
                            lines = response.aiter_lines()
                            assert await asyncio.wait_for(anext(lines), 3)
                            await stop_and_release()
                            remaining = [line async for line in lines]
                            expected = "cancelled" if action == "read-status" else "finished"
                            assert f"event: {expected}" in remaining
                    else:
                        await stop_and_release()
                    await asyncio.wait_for(asyncio.shield(task), 5)
                    assert app.state.jobs.active is None
                    assert not visa.writes
            finally:
                visa.release_read.set()
                server.should_exit = True
                await asyncio.wait_for(asyncio.shield(task), 10)

    asyncio.run(scenario())


def test_mutation_fence_invalidates_late_admission_without_stopping_active_job():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            old = await context(client)
            epoch_header = {"X-Wavegen-Mutation-Epoch": str(old["mutation_epoch"])}
            visa.block_read = True
            submitted = await submit(client, "read-status")
            assert submitted.status_code == 202
            job_id = submitted.json()["job_id"]
            try:
                assert await asyncio.to_thread(visa.read_started.wait, 3)
                fenced = await client.post("/api/reconcile", json={})
                assert fenced.status_code == 200
                epoch = fenced.json()["mutation_epoch"]
                assert epoch == old["mutation_epoch"] + 1
                observation = (await client.get("/api/observation")).json()
                assert observation["context"]["mutation_epoch"] == epoch
                assert observation["context"]["active_job"] == observation["jobs"][0]
                assert observation["jobs"][0]["job_id"] == job_id
                repeated = await client.post("/api/reconcile", json={}, headers=epoch_header)
                assert repeated.json()["mutation_epoch"] == epoch
                selection = {
                    key: old[key] for key in (
                        "revision", "mode", "resource", "backend",
                        "expected_model", "planning_model",
                    )
                }
                for path, body in [
                    ("/api/context", selection),
                    ("/api/authorization", {"revision": old["revision"], "authorized": False}),
                    ("/api/jobs", {"action": "scan", "revision": old["revision"]}),
                    ("/api/jobs", {"action": "identify", "revision": old["revision"]}),
                    ("/api/jobs", {"action": "read-status", "revision": old["revision"]}),
                    ("/api/jobs", {
                        "action": "configure-sine", "revision": old["revision"],
                        "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
                    }),
                    ("/api/jobs/" + job_id + "/cancel", {}),
                ]:
                    rejected = await client.post(path, json=body, headers=epoch_header)
                    assert rejected.status_code == 409
                    assert rejected.json()["error"]["code"] == "stale_mutation"
                assert (await context(client))["active_job"]["status"] == "running"
                client.headers["X-Wavegen-Mutation-Epoch"] = str(epoch)
                cancelled = await client.post("/api/jobs/" + job_id + "/cancel", json={})
                assert cancelled.status_code == 202
            finally:
                visa.release_read.set()
            result = await detail(client, job_id)
            assert result["status"] == "cancelled"
            assert not result["result"]["ok"]
            assert not visa.writes
            assert (await context(client))["revision"] == old["revision"]
            assert (await context(client))["active_job"] is None
            assert len((await client.get("/api/jobs")).json()) == 2
            late = await client.post("/api/jobs", json={
                "action": "configure-sine", "revision": old["revision"],
                "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            }, headers=epoch_header)
            assert late.status_code == 409
            assert late.json()["error"]["code"] == "stale_mutation"
            assert not visa.writes
            # New epoch accepts a new explicit operation after cleanup.
            assert (await run(client, "read-status"))["status"] == "finished"

    asyncio.run(scenario())


def test_inactive_selection_cannot_restore_live_write_authorization():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            current = await context(client)
            revoked = await client.post(
                "/api/authorization",
                json={"revision": current["revision"], "authorized": False},
            )
            assert revoked.status_code == 200
            before = revoked.json()
            other = await select(client, planning_model="keysight-33512b")
            assert other == before
            assert (await run(client, "identify"))["status"] == "finished"
            assert not (await context(client))["authorized"]
            assert (await submit(client, "configure-sine")).status_code == 403
            assert not visa.writes
            # Expected model and mode are meaningful context changes; inactive
            # fields in a planning context do not modify saved Live settings.
            planned = await select(client, mode="simulate")
            unchanged = await select(client, resource="TCPIP::other-fixture::INSTR", backend="@py")
            assert unchanged == planned
            live = await select(client, mode="live")
            assert live["resource"] == FAKE_RESOURCE
            assert live["backend"] == "system"
            assert live["authorized"]

    asyncio.run(scenario())


def test_read_status_stopped_before_first_source_is_not_complete():
    stop = Event()
    stop.set()
    outcome = Device(never_open).execute(
        "read-status", Context(selection=Selection(mode="simulate")), None, stop,
    )
    assert outcome.cancelled
    assert outcome.error is None
    assert outcome.result == {"complete": False, "ok": False, "sources": {}}


def test_selected_controls_and_diagnostics_keep_live_authorization_and_core_guards():
    async def scenario():
        visa = FakeVisa()
        visa.simulator.state.error_queue.extend([
            '-100,"private fixture error text"', '-200,"second fixture error"',
        ])
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            current = await context(client)
            await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": False,
            })
            assert (await run(client, "status", channel=1))["status"] == "finished"
            assert (await run(client, "readback-advanced", channel=1))["status"] == "finished"
            assert len(visa.simulator.state.error_queue) == 2
            assert not visa.writes

            drained = await run(client, "read-errors", max_reads=1)
            assert drained["status"] == "finished"
            assert drained["result"]["errors"] == [{"code": -100}]
            assert drained["result"]["has_errors"] is True
            assert drained["result"]["limit_reached"] is True
            assert drained["result"]["empty_confirmed"] is False
            assert "private fixture" not in json.dumps(drained)
            remaining = await run(client, "read-errors", max_reads=2)
            assert remaining["result"]["errors"] == [{"code": -200}]
            assert remaining["result"]["empty_confirmed"] is True
            visa.simulator.state.error_queue.extend(['-222,"private fixture"', 'bad'])
            failed = await run(client, "read-errors", max_reads=3)
            assert failed["status"] == "failed"
            assert failed["result"]["errors"] == [{"code": -222}]
            assert failed["result"]["read_count"] == 2 and not failed["result"]["empty_confirmed"]
            assert "private fixture" not in json.dumps(failed)
            assert not visa.writes

            denied = await submit(client, "output", channel=1, enabled=True, confirm_output=True)
            assert denied.status_code == 403
            assert (await submit(client, "trigger")).status_code == 403
            assert (await submit(client, "dual-channel-status")).status_code == 400
            assert (await submit(client, "status", channel=2)).status_code == 400
            assert (await submit(client, "read-errors", max_reads=101)).status_code == 422
            assert not visa.writes

            # An authorized explicit ON is allowed without fresh OFF evidence.
            visa.fail_read = True
            assert (await run(client, "status", channel=1))["status"] == "failed"
            assert (await context(client))["readback"]["1:basic"]["state"] == "stale"
            visa.fail_read = False
            current = await context(client)
            await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": True,
            })
            denied = await submit(client, "output", channel=1, enabled=True)
            assert denied.status_code == 400
            assert denied.json()["error"]["code"] == "output_confirmation_required"
            assert not visa.writes
            enabled = await run(client, "output", channel=1, enabled=True, confirm_output=True)
            assert enabled["status"] == "finished"
            assert enabled["result"]["output_state"] == "on"
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "on"
            assert (await run(client, "trigger"))["status"] == "finished"
            assert "*TRG" in visa.writes

            current = await context(client)
            await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": False,
            })
            disabled = await run(client, "output", channel=1, enabled=False)
            assert disabled["status"] == "finished"
            assert disabled["result"]["output_state"] == "off"
            assert not visa.simulator.state.output_enabled
            assert (await context(client))["latest_results"]["output:1"] == disabled["job_id"]
            assert not any(command in {"*RST", "*RCL", "*CLS"} for command in visa.writes)
            assert FAKE_RESOURCE not in json.dumps(disabled)

    asyncio.run(scenario())


def test_system_information_snapshot_is_read_only_and_context_scoped():
    async def scenario():
        async with browser(never_open) as (client, _app):
            for model, channels in (
                ("keysight-33521b", 1),
                ("keysight-33512b", 2),
                ("keysight-33510b", 2),
            ):
                await select(client, mode="simulate", planning_model=model)
                configured = await run(client, "configure-sine", frequency_hz=1234)
                before = await context(client)
                assert "system-information-snapshot" not in before["latest_results"]
                for _ in range(2):
                    job = await run(client, "system-information-snapshot")
                    assert job["status"] == "finished", job
                    assert job["model_id"] == model and job["channel"] is None
                    assert job["result"] == {"model_id": model, "channel_count": channels}
                    after = await context(client)
                    assert after["revision"] == before["revision"]
                    assert after["readback"] == before["readback"]
                    assert after["latest_results"] == {
                        **before["latest_results"], "system-information-snapshot": job["job_id"],
                    }
                assert after["latest_results"]["configure-sine:1"] == configured["job_id"]
                status = await run(client, "status", channel=1)
                assert status["result"]["frequency_hz"] == 1234
                assert status["result"]["output_state"] == "off"
                assert (await submit(client, "identify")).status_code == 400
            await select(client, mode="dry-run")
            assert (await submit(client, "system-information-snapshot")).status_code == 400
            assert (await context(client))["latest_results"] == {}

        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await submit(client, "system-information-snapshot")).status_code == 409
            assert not visa.opens
            await run(client, "identify")
            await run(client, "configure-sine", frequency_hz=2345)
            before = await context(client)
            await client.post("/api/authorization", json={
                "revision": before["revision"], "authorized": False,
            })
            before = await context(client)
            writes, query_count = list(visa.writes), len(visa.queries)
            job = await run(client, "system-information-snapshot")
            assert job["status"] == "finished", job
            assert job["result"] == {
                "model_id": "keysight-33521b", "channel_count": 1, "transport": "tcpip",
            }
            assert visa.writes == writes
            assert visa.queries[query_count:] == ["*IDN?"]
            after = await context(client)
            assert after["revision"] == before["revision"]
            assert not after["authorized"]
            assert after["readback"] == before["readback"]
            assert after["latest_results"] == {
                **before["latest_results"], "system-information-snapshot": job["job_id"],
            }
            assert FAKE_RESOURCE not in json.dumps(job)
            visa.idn = "Keysight Technologies,UNREGISTERED,fixture-private,1"
            failed = await run(client, "system-information-snapshot")
            assert failed["status"] == "failed"
            assert "fixture-private" not in json.dumps(failed)
            assert visa.writes == writes
            assert (await context(client))["latest_results"] == {}
            assert (await client.get("/api/jobs/" + job["job_id"])).json() == job

    asyncio.run(scenario())


def test_live_latest_results_require_current_identification_generation():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            first = await run(client, "identify")
            status = await run(client, "status", channel=1)
            advanced = await run(client, "readback-advanced", channel=1)
            sine = await run(client, "configure-sine")
            output = await run(client, "output", channel=1, enabled=False)
            trigger = await run(client, "trigger")
            errors = await run(client, "read-errors")
            latest = {
                "identify": first["job_id"], "status:1": status["job_id"],
                "readback-advanced:1": advanced["job_id"], "configure-sine:1": sine["job_id"],
                "output:1": output["job_id"], "trigger": trigger["job_id"],
                "read-errors": errors["job_id"],
            }
            current = await context(client)
            assert current["latest_results"] == latest
            await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": False,
            })
            assert (await context(client))["latest_results"] == latest

            # A model match alone does not establish physical identity.
            visa.idn = "Keysight Technologies,33521B,fixture-replacement,1"
            identified = await run(client, "identify")
            assert identified["status"] == "finished"
            assert (await context(client))["latest_results"] == {"identify": identified["job_id"]}
            assert (await client.get("/api/jobs/" + output["job_id"])).json() == output
            assert "fixture-replacement" not in json.dumps((await context(client))["latest_results"])

            simulated = await select(client, mode="simulate")
            assert simulated["latest_results"] == {}
            sim = await run(client, "configure-sine")
            await select(client, mode="live")
            assert (await context(client))["latest_results"] == {}
            reconnected = await run(client, "identify")
            assert (await context(client))["latest_results"] == {"identify": reconnected["job_id"]}
            visa.idn = "Keysight Technologies,UNREGISTERED,fixture,1"
            assert (await run(client, "status", channel=1))["status"] == "failed"
            assert (await context(client))["latest_results"] == {}
            await select(client, mode="simulate")
            assert (await context(client))["latest_results"]["configure-sine:1"] == sim["job_id"]

    asyncio.run(scenario())


def test_extended_waveform_planners_and_advanced_mapping():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            models = (await client.get("/api/models")).json()
            for model in models:
                assert model["product_live"] is True
                expected = {"system": ["usb", "tcpip"], "@py": ["tcpip"]}
                if model["model_id"] == "keysight-33512b":
                    # 33512B over @py is contributor-validation only.
                    expected = {"system": ["usb", "tcpip"], "@py": []}
                assert model["product_live_connections"] == expected
                limits = model["settings_metadata"]["limits"]
                assert limits["counted_burst_max_sine_square_frequency_hz"] == 6e6
                assert limits["counted_burst_min_timed_carrier_rate_hz"] == 0.002001
                assert limits["fm_upper_frequency_margin_hz"] == 100000
            common = {"amplitude_vpp": 0.1, "offset_v": 0, "load": 50}
            static = {
                "sine": {"frequency_hz": 1000},
                "square": {"frequency_hz": 1000, "duty_cycle_percent": 40},
                "ramp": {"frequency_hz": 1000, "symmetry_percent": 30},
                "triangle": {"frequency_hz": 1000},
                "pulse": {"frequency_hz": 1000, "pulse_width_s": 100e-6,
                          "leading_edge_s": 10e-9, "trailing_edge_s": 20e-9},
                "noise": {"bandwidth_hz": 1000},
                "prbs": {"bit_rate_bps": 1e6, "pattern": "PN7", "edge_time_s": 8.4e-9},
            }
            for name, fields in static.items():
                planned = await run(client, "configure-" + name, **common, **fields)
                assert planned["status"] == "finished", planned
                assert planned["result"]["executed"] is False
                assert planned["result"]["commands"]
            dc = await run(client, "configure-dc", voltage_v=0.1, load=50)
            assert dc["status"] == "finished", dc
            modulation = {
                "am": ("sine", {"modulation_frequency_hz": 10, "depth_percent": 50}),
                "fm": ("square", {"modulation_frequency_hz": 10, "deviation_hz": 100}),
                "pm": ("ramp", {"modulation_frequency_hz": 10, "deviation_deg": 45}),
                "fsk": ("triangle", {"rate_hz": 10, "hop_frequency_hz": 2000}),
                "bpsk": ("sine", {"rate_hz": 10, "phase_shift_deg": 180}),
                "pwm": ("pulse", {"modulation_frequency_hz": 10, "deviation_s": 10e-6}),
                "sum": ("sine", {"modulation_frequency_hz": 10, "amplitude_percent": 10}),
            }
            for mode, (name, options) in modulation.items():
                fields = static[name]
                if mode == "pwm":
                    fields = {"frequency_hz": 1000, "pulse_width_s": 100e-6,
                              "edge_time_s": 10e-9}
                planned = await run(client, "configure-" + name, **common,
                                    **fields, **{mode: options})
                assert planned["status"] == "finished", planned
                assert planned["variant"] == mode
                assert planned["result"]["executed"] is False
            for mode, options in (
                ("counted", {"count": 5, "period_s": 0.02, "trigger_source": "immediate"}),
                ("gated", {"polarity": "normal"}),
            ):
                planned = await run(client, "configure-sine", **common, frequency_hz=1000,
                                    burst={"mode": mode, **options})
                assert planned["status"] == "finished", planned
                assert planned["variant"] == mode
            for carrier in ("sine", "square", "ramp", "triangle"):
                plan = await run(client, f"configure-{carrier}-sweep", **common,
                                 start_frequency_hz=1000, stop_frequency_hz=2000,
                                 spacing="linear", sweep_time_s=1)
                assert plan["status"] == "finished", plan
                plan = await run(client, f"configure-{carrier}-list-sweep", **common,
                                 frequencies_hz=[1000, 2000, 1000], dwell_s=0.001)
                assert plan["status"] == "finished", plan
            # Exercise the browser's nonzero decimal-second delay payloads
            # through both existing HTTP-to-Core planner routes.
            burst = await run(client, "configure-sine", **common, frequency_hz=1000,
                              burst={"mode": "counted", "count": 5, "period_s": 0.02,
                                     "trigger_delay_s": 12e-9})
            sweep = await run(client, "configure-sine-sweep", **common,
                              start_frequency_hz=1000, stop_frequency_hz=2000,
                              spacing="linear", sweep_time_s=1, trigger_delay_s=28e-9)
            for planned in (burst, sweep):
                assert planned["status"] == "finished", planned
                assert planned["result"]["executed"] is False
            assert (await context(client))["readback"] == {}
            for action, args in (
                ("readback-waveform", {"channel": 1}),
                ("readback-output", {"channel": 1}),
                ("readback-sync", {}),
                ("sync-output", {"state": "off"}),
            ):
                assert (await submit(client, action, **args)).status_code == 400

    asyncio.run(scenario())


def test_extended_live_admission_and_strict_request_fields():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            current = await context(client)
            await client.post("/api/authorization", json={
                "revision": current["revision"], "authorized": False,
            })
            opens = list(visa.opens)
            assert (await submit(client, "configure-square", frequency_hz=1000,
                                 amplitude_vpp=0.1)).status_code == 403
            assert visa.opens == opens
            # Settings readback is Product Live and read-only: it needs no
            # Live Write Authorization and performs no writes.
            for action, args in (
                ("readback-waveform", {"channel": 1}),
                ("readback-output", {"channel": 1}),
                ("readback-sync", {}),
            ):
                job = await run(client, action, **args)
                assert job["status"] == "finished", job
            assert not visa.writes
            sync_off = await run(client, "sync-output", state="off")
            assert sync_off["status"] == "finished", sync_off
            assert not any(command in {"*RST", "*CLS", "*RCL"} for command in visa.writes)
            rejected = await submit(client, "read-settings", channel="all")
            assert rejected.status_code == 422
            assert rejected.json()["error"]["code"] == "invalid_request"
            read = await run(client, "read-settings", channel=1)
            assert set(read["result"]["sources"]) == {"1:basic", "1:advanced", "1:waveform"}
            await select(client, mode="simulate")
            for bad in (
                {"frequency_hz": True, "amplitude_vpp": 0.1},
                {"frequency_hz": 1000, "amplitude_vpp": 0.1, "unexpected": 1},
                {"frequency_hz": 1000, "amplitude_vpp": 0.1, "am": {"depth_percent": 10}},
            ):
                assert (await submit(client, "configure-square", **bad)).status_code == 422

    asyncio.run(scenario())


def test_minimum_voltage_levels_and_live_features_execute():
    async def scenario():
        async with browser(never_open) as (client, _app):
            await select(client, mode="dry-run")
            for action, fields in (
                ("configure-sine", {"frequency_hz": 1000}),
                ("configure-square", {"frequency_hz": 1000, "duty_cycle_percent": 50}),
                ("configure-ramp", {"frequency_hz": 1000, "symmetry_percent": 100}),
                ("configure-triangle", {"frequency_hz": 1000}),
                ("configure-pulse", {"frequency_hz": 1000, "pulse_width_s": 100e-6,
                                     "edge_time_s": 10e-9}),
                ("configure-noise", {"bandwidth_hz": 1000}),
                ("configure-prbs", {"bit_rate_bps": 1e6, "pattern": "PN7",
                                    "edge_time_s": 8.4e-9}),
            ):
                response = await client.post("/api/jobs", json={
                    "revision": (await context(client))["revision"], "action": action,
                    "arguments": {**fields, "channel": 1, "load": 50,
                                  "high_level_v": 1.0005, "low_level_v": .9995},
                })
                assert response.status_code == 202, response.text
                job = await detail(client, response.json()["job_id"])
                assert job["status"] == "finished", job
                assert job["result"]["executed"] is False
        visa = FakeVisa()
        async with browser(visa) as (client, _app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "status", channel=1))["status"] == "finished"
            before = await context(client)
            for action, fields in (
                ("configure-square", {
                    "frequency_hz": 1000, "duty_cycle_percent": 50,
                    "am": {"shape": "square", "modulation_frequency_hz": 10,
                           "depth_percent": 50},
                }),
                ("configure-square", {
                    "frequency_hz": 1000, "duty_cycle_percent": 50,
                    "burst": {"mode": "counted", "count": 5, "period_s": .02,
                              "trigger_source": "immediate", "trigger_delay_s": 0},
                }),
                ("configure-square", {
                    "frequency_hz": 1000, "duty_cycle_percent": 50,
                    "burst": {"mode": "counted", "count": 5, "period_s": .02,
                              "trigger_source": "immediate", "start_phase_deg": 45},
                }),
                ("configure-triangle-sweep", {
                    "start_frequency_hz": 1000, "stop_frequency_hz": 2000,
                    "spacing": "linear", "sweep_time_s": 1,
                    "trigger_source": "external", "trigger_slope": "positive",
                }),
            ):
                # Non-sine shape, Trigger Delay, nonzero Burst phase and
                # External Sweep are Product Live now.
                job = await run(client, action, channel=1, amplitude_vpp=.1, **fields)
                assert job["status"] == "finished", job
                after = await context(client)
                assert after["detected_model"] == before["detected_model"]
                assert after["authorized"] == before["authorized"]
            assert visa.writes
            assert not visa.simulator.state.output_enabled

    asyncio.run(scenario())


@pytest.mark.parametrize("action", ["read-status", "identify"])
def test_launcher_shutdown_fences_and_drains_live_job(action):
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            visa.block_read = action == "read-status"
            visa.block_idn = action == "identify"
            response = await submit(client, action)
            assert response.status_code == 202
            controller = ShutdownController(app, timeout_s=0.05)
            try:
                assert await asyncio.to_thread(visa.read_started.wait, 3)
                writes = list(visa.writes)
                assert await controller.prepare() == ("timeout", [])
                assert (await context(client))["availability"] == "stopping"
                assert not app.state.jobs.task.done()
                assert controller.resume() == "still_stopping"
                assert (await submit(client, "read-status")).json()["error"]["code"] == "stale_mutation"
                health = (await client.get("/api/health")).json()
                client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
                assert (await submit(client, "read-status")).json()["error"]["code"] == "stopping"
            finally:
                visa.release_read.set()
            await asyncio.wait_for(asyncio.shield(app.state.jobs.task), 5)
            assert visa.writes == writes
            error, warnings = await controller.prepare()
            assert error is None
            assert isinstance(warnings, list)
            assert controller.resume() is None
            assert (await context(client))["availability"] == "ready"
            assert (await submit(client, "read-status")).json()["error"]["code"] == "stale_mutation"
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            assert (await run(client, "read-status"))["status"] == "finished"

    asyncio.run(scenario())


def test_launcher_retains_previous_live_output_warning_without_extra_io():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            await select(client, mode="dry-run")
            controller = ShutdownController(app)
            writes, queries = list(visa.writes), list(visa.queries)
            assert await controller.prepare() == (None, ["live_output_unconfirmed"])
            assert visa.writes == writes and visa.queries == queries
            assert controller.resume() is None
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            await select(client, mode="live", resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None

    asyncio.run(scenario())


def test_launcher_cleanup_error_retains_host_and_does_not_replay():
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            visa.fail_write_cleanup = True
            result = await run(client, "configure-sine")
            assert result["error"]["cleanup_failed"]
            writes = list(visa.writes)
            controller = ShutdownController(app)
            assert await controller.prepare() == ("core_cleanup_unconfirmed", [])
            assert controller.finish() == "not_prepared"
            assert controller.resume() is None
            assert await controller.prepare() == ("core_cleanup_unconfirmed", [])
            assert visa.writes == writes
            # A later, successful session cannot close the prior failed one.
            assert controller.resume() is None
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            visa.fail_write_cleanup = False
            assert (await run(client, "identify"))["status"] == "finished"
            assert await controller.prepare() == ("core_cleanup_unconfirmed", [])
            assert controller.finish() == "not_prepared"
            assert visa.writes == writes

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["query", "query_and_refresh", "session"])
def test_launcher_workflow_output_and_session_cleanup_are_distinct(failure):
    async def scenario():
        visa = FakeVisa()
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            visa.fail_workflow_cleanup_read = failure
            result = await run(client, "run-timed-output", channel=1, waveform={
                "action": "configure-sine",
                "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1},
            }, duration_s=0.001, confirm_output=True)
            assert visa.fail_workflow_cleanup_read is None
            assert result["status"] == "failed" and result["error"]["cleanup_failed"]
            cleanup = result["result"]["cleanup"]
            assert cleanup["attempted_channels"] == [1]
            assert cleanup["confirmed_off_channels"] == []
            assert len(cleanup["errors"]) == 1
            assert cleanup["errors"][0]["code"] == "status_query_error"
            assert bool(cleanup["errors"][0].get("cleanup_error_count")) == (failure == "session")
            controller = ShutdownController(app)
            writes, queries = list(visa.writes), list(visa.queries)
            expected = (("core_cleanup_unconfirmed", []) if failure == "session"
                        else (None, ["live_output_unconfirmed"] if failure == "query_and_refresh" else []))
            assert await controller.prepare() == expected
            assert visa.writes == writes and visa.queries == queries
            assert controller.resume() is None
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            visa.fail_read = False
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"
            # The original job remains failed. A fresh OFF from its observed
            # execution target resolves output risk, not a failed session.
            assert (await detail(client, result["job_id"]))["status"] == "failed"
            writes, queries = list(visa.writes), list(visa.queries)
            expected_after_off = ("core_cleanup_unconfirmed", []) if failure == "session" else (None, [])
            assert await controller.prepare() == expected_after_off
            assert visa.writes == writes and visa.queries == queries
            if failure == "session":
                assert controller.finish() == "not_prepared"
            else:
                assert controller.finish() is None

    asyncio.run(scenario())


def test_launcher_file_cleanup_can_retry_without_replaying(monkeypatch):
    async def scenario():
        async with browser(never_open) as (_client, app):
            controller = ShutdownController(app)
            assert await controller.prepare() == (None, [])

            def fail():
                raise OSError("fixture cleanup failure")

            with monkeypatch.context() as patch:
                patch.setattr(app.state.files.directory, "cleanup", fail)
                assert controller.finish() == "file_cleanup_error"
                assert not app.state.files.closed
                assert controller.resume() is None
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None
            assert app.state.files.closed

    asyncio.run(scenario())


def test_launcher_different_physical_identity_on_same_resource_keeps_prior_warning():
    async def scenario():
        visa = FakeVisa()
        original, original_idn = visa.simulator, visa.idn
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "output", channel=1, enabled=True,
                              confirm_output=True))["status"] == "finished"
            # A different simulated device uses the very same resource alias.
            # Even without explicit re-identification, Core status contains
            # the real identity that answered its readback.
            visa.simulator = SimulatedResourceManagerFactory(Simulated33521BState())
            visa.idn = "Keysight Technologies,33521B,fixture-replacement,1"
            assert (await run(client, "read-status"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            await select(client, mode="dry-run")
            await select(client, mode="live", resource=FAKE_RESOURCE)
            replacement = await run(client, "identify")
            assert replacement["status"] == "finished"
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"
            assert "fixture-replacement" not in json.dumps(replacement)
            assert "fixture-replacement" not in json.dumps(await context(client))
            controller = ShutdownController(app)
            writes, queries = list(visa.writes), list(visa.queries)
            assert await controller.prepare() == (None, ["live_output_unconfirmed"])
            assert visa.writes == writes and visa.queries == queries
            assert controller.resume() is None
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            visa.simulator, visa.idn = original, original_idn
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None

    asyncio.run(scenario())


@pytest.mark.parametrize("action", ["run-timed-output", "run-software-sequence"])
@pytest.mark.parametrize("replace_before_execution", [False, True])
@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_launcher_new_workflow_risk_survives_replacement_off_refresh(
    action, replace_before_execution, cleanup_fails,
):
    async def scenario():
        visa = FakeVisa()
        original, original_idn = visa.simulator, visa.idn
        replacement = SimulatedResourceManagerFactory(Simulated33521BState())
        replacement_idn = "Keysight Technologies,33521B,fixture-replacement,1"
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert not original.state.output_enabled
            assert app.state.jobs.shutdown_warnings() == []
            # Cover both directions: the prior candidate can itself be the
            # wrong instrument. Even successful cleanup on a different
            # identity cannot establish OFF on the actual execution target.
            execution = (replacement, replacement_idn) if replace_before_execution else (original, original_idn)
            refresh = (original, original_idn) if replace_before_execution else (replacement, replacement_idn)
            visa.simulator, visa.idn = execution
            if cleanup_fails:
                visa.workflow_replacement = refresh
                visa.fail_workflow_cleanup_read = "replacement"
            else:
                visa.workflow_switch_after_on = refresh
            if action == "run-timed-output":
                args = {"channel": 1, "waveform": {"action": "configure-sine",
                        "arguments": {"frequency_hz": 1000, "amplitude_vpp": 0.1}},
                        "duration_s": 0.001, "confirm_output": True}
            else:
                args = {"document": {"version": 1, "steps": [
                    {"action": "output", "arguments": {"channel": 1, "enabled": True}},
                    {"action": "wait", "arguments": {"seconds": 0.001}},
                    {"action": "output", "arguments": {"channel": 1, "enabled": False}},
                ]}, "confirm_output": True}
            result = await run(client, action, **args)
            assert result["status"] == ("failed" if cleanup_fails else "finished")
            if cleanup_fails:
                assert result["error"]["cleanup_failed"]
            assert result["result"]["cleanup"]["confirmed_off_channels"] == ([] if cleanup_fails else [1])
            assert visa.workflow_replacement is None and visa.workflow_switch_after_on is None
            assert execution[0].state.output_enabled and not refresh[0].state.output_enabled
            assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"
            assert not app.state.jobs.core_cleanup_failed
            controller = ShutdownController(app)
            writes, queries = list(visa.writes), list(visa.queries)
            assert await controller.prepare() == (None, ["live_output_unconfirmed"])
            assert visa.writes == writes and visa.queries == queries
            assert controller.resume() is None
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            # Fresh OFF from the refresh device cannot discharge the actual
            # execution target, even after the original context is abandoned.
            assert (await run(client, "read-status"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            await select(client, mode="dry-run")
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            await select(client, mode="live", resource=FAKE_RESOURCE)
            visa.simulator, visa.idn = execution
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "output", channel=1, enabled=False))["status"] == "finished"
            assert not execution[0].state.output_enabled
            assert app.state.jobs.shutdown_warnings() == []
            # Subsequent normal workflows do not re-open the resolved risk.
            visa.simulator, visa.idn = refresh
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, action, **args))["status"] == "finished"
            assert not refresh[0].state.output_enabled
            prior = await detail(client, result["job_id"])
            assert prior["status"] == result["status"]
            assert "fixture-replacement" not in json.dumps(prior)
            assert "fixture-replacement" not in json.dumps(await context(client))
            writes, queries = list(visa.writes), list(visa.queries)
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None
            assert visa.writes == writes and visa.queries == queries

    asyncio.run(scenario())


def test_launcher_failed_close_retains_paths_and_revokes_file_generation(monkeypatch):
    async def scenario():
        async with browser(never_open) as (client, app):
            before = await select(client, mode="dry-run")
            revision = before["revision"]
            headers = {"content-type": "application/octet-stream"}

            async def stage(kind):
                return await client.post(f"/api/arbitrary/files/{kind}/1?revision={revision}",
                                         content=b"0\n" * 8, headers=headers)

            assert (await stage("csv")).status_code == 200
            assert (await stage("workflow-csv")).status_code == 200
            files = app.state.files
            paths = {item.path for item in (*files.staged.values(), *files.workflow_staged.values())}
            assert len(paths) == 2 and all(path.exists() for path in paths)
            controller = ShutdownController(app)
            assert await controller.prepare() == (None, [])

            def fail():
                raise PermissionError("fixture directory cleanup failure")

            with monkeypatch.context() as patch:
                patch.setattr(files.directory, "cleanup", fail)
                assert controller.finish() == "file_cleanup_error"
                assert files.pending_cleanup == paths
                assert not files.staged and not files.workflow_staged
                assert controller.resume() is None
                snapshot = await context(client)
                assert snapshot["revision"] == revision
                assert snapshot["file_generation"] == before["file_generation"] + 1
                health = (await client.get("/api/health")).json()
                client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
                refused = await stage("csv")
                assert refused.json()["error"]["code"] == "file_cleanup_error"
                assert all(path.exists() for path in paths)
            assert (await stage("csv")).status_code == 200
            assert not any(path.exists() for path in paths)
            assert not files.pending_cleanup
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None

    asyncio.run(scenario())


@pytest.mark.parametrize("disconnect", [False, True])
def test_launcher_waits_for_offline_review_file_reader(monkeypatch, disconnect):
    from wavegen_tool_webui import server

    original = server.review_workflow

    async def scenario():
        async with browser(never_open) as (client, app):
            before = await select(client, mode="dry-run")
            revision = before["revision"]
            staged = await client.post(f"/api/arbitrary/files/workflow-csv/1?revision={revision}",
                                       content=b"0\n" * 8, headers={"content-type": "application/octet-stream"})
            assert staged.status_code == 200
            token = staged.json()["file_token"]
            path = app.state.files.workflow_staged[token].path
            request = {"revision": revision, "action": "run-software-sequence", "arguments": {
                "document": {"version": 1, "steps": [{"action": "upload-arbitrary",
                    "arguments": {"channel": 1, "name": "WAVE_A", "path": "portable.csv"}}]},
                "file_bindings": {"1": token},
            }}
            entered, release = Event(), Event()

            def delayed(*args):
                entered.set()
                assert release.wait(5)
                assert path.exists()
                return original(*args)

            monkeypatch.setattr(server, "review_workflow", delayed)
            task = asyncio.create_task(client.post("/api/workflows/review", json=request))
            controller = ShutdownController(app, timeout_s=0.05)
            try:
                assert await asyncio.to_thread(entered.wait, 3)
                if disconnect:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                assert await controller.prepare() == ("timeout", [])
                assert controller.finish() == "not_prepared"
                assert controller.resume() == "still_stopping"
                assert path.exists()
            finally:
                release.set()
                if not disconnect:
                    response = await asyncio.wait_for(task, 5)
                else:
                    await asyncio.wait_for(app.state.files.wait_reviews(), 5)
            if not disconnect:
                assert response.status_code == 409
                assert response.json()["error"]["code"] == "stale_mutation"
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None
            assert not path.exists()

    asyncio.run(scenario())


@pytest.mark.parametrize("scenario", [
    "workflow-status", "workflow-topology", "workflow-topology-refresh",
    "known-failed-status", "known-failed-on", "dual-partial-read", "phase-sync",
])
def test_launcher_output_risk_uses_actual_read_identity(scenario):
    async def exercise():
        visa = FakeVisa()
        topology = scenario in {"workflow-topology", "workflow-topology-refresh"}
        dual = topology or scenario in {"dual-partial-read", "phase-sync"}
        model = "keysight-33512b" if dual else "keysight-33521b"
        original = SimulatedResourceManagerFactory(Simulated33521BState(model_id=model))
        replacement = SimulatedResourceManagerFactory(Simulated33521BState(model_id=model))
        original_idn = original.state.idn_response
        replacement_idn = original_idn.split(",")
        replacement_idn[2] = "fixture-read-replacement"
        replacement_idn = ",".join(replacement_idn)
        visa.simulator, visa.idn = original, original_idn
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == []
            original.state.ch1.output_enabled = True
            writes = list(visa.writes)
            if scenario == "workflow-status":
                visa.workflow_switch_after_read = (replacement, replacement_idn)
                result = await run(client, "run-software-sequence", document={
                    "version": 1, "steps": [{"action": "status", "arguments": {"channel": 1}}],
                })
                assert result["status"] == "finished"
                assert result["result"]["results"][0]["output_state"] == "on"
                assert (await context(client))["readback"]["1:basic"]["data"]["output_state"] == "off"
            elif topology:
                # Swap devices so only the step or only its refresh sees CH1 ON.
                refresh_on = scenario == "workflow-topology-refresh"
                if refresh_on:
                    visa.simulator, visa.idn = replacement, replacement_idn
                    visa.workflow_switch_after_read = (original, original_idn)
                else:
                    visa.workflow_switch_after_read = (replacement, replacement_idn)
                result = await run(client, "run-software-sequence", document={
                    "version": 1, "steps": [{"action": "dual-channel-status"}],
                })
                assert result["status"] == "finished"
                step = result["result"]["results"][0]["channel_status"]["1"]
                readback = (await context(client))["readback"]
                refreshed = readback["topology"]["data"]["channel_status"]["1"]
                assert step["output_state"] == ("off" if refresh_on else "on")
                assert refreshed["output_state"] == ("on" if refresh_on else "off")
                visa.simulator, visa.idn = replacement, replacement_idn
            elif scenario == "phase-sync":
                before = (await context(client))["readback"]
                rejected = await run(client, "phase-sync")
                assert rejected["error"]["reason"] == "joint_outputs_off"
                assert (await context(client))["readback"] == before
                assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
                assert (await run(client, "status", channel=2))["status"] == "finished"
                assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
                visa.simulator, visa.idn = replacement, replacement_idn
            elif scenario == "known-failed-status":
                visa.fail_read = True
                assert (await run(client, "status", channel=1))["status"] == "failed"
                visa.fail_read = False
            elif scenario == "known-failed-on":
                visa.fail_write = True
                assert (await run(client, "output", channel=1, enabled=True,
                                  confirm_output=True))["status"] == "failed"
                visa.fail_write = False
                writes = list(visa.writes)
            else:
                visa.fail_read = True
                visa.workflow_switch_after_read = (replacement, replacement_idn)
                await run(client, "read-status")
                snapshot = await context(client)
                assert snapshot["readback"]["1:basic"]["state"] == "stale"
                assert snapshot["readback"]["2:basic"]["data"]["output_state"] == "off"
            assert visa.writes == writes
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            if dual or scenario == "workflow-status":
                assert (await run(client, "read-status"))["status"] == "finished"
                assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
                assert "fixture-read-replacement" not in json.dumps(await context(client))
            await select(client, mode="dry-run")
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            await select(client, mode="live", resource=FAKE_RESOURCE)
            visa.simulator, visa.idn = original, original_idn
            original.state.ch1.output_enabled = False
            assert (await run(client, "identify"))["status"] == "finished"
            assert (await run(client, "read-status"))["status"] == "finished"
            queries = list(visa.queries)
            controller = ShutdownController(app)
            assert await controller.prepare() == (None, [])
            assert controller.finish() is None
            assert visa.writes == writes and visa.queries == queries

    asyncio.run(exercise())


def test_launcher_retains_rejected_workflow_status_until_that_device_is_off():
    async def exercise():
        visa = FakeVisa()
        original = visa.simulator, visa.idn
        replacement = SimulatedResourceManagerFactory(Simulated33521BState(model_id="keysight-33512b"))
        other = replacement, replacement.state.idn_response
        async with browser(visa) as (client, app):
            await select(client, resource=FAKE_RESOURCE)
            assert (await run(client, "identify"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == []

            # The first Status reads OFF. The next session rejects the new
            # model before it can query any output on that device.
            visa.workflow_switch_after_read = other
            status = {"action": "status", "arguments": {"channel": 1}}
            job = await run(client, "run-software-sequence", document={
                "version": 1, "steps": [status, status],
            })
            assert job["error"]["code"] == "unsupported_instrument"
            assert job["result"]["completed_step_executions"] == 1
            await select(client, mode="dry-run")
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]

            await select(client, mode="live", resource=FAKE_RESOURCE)
            visa.simulator, visa.idn = original
            assert (await run(client, "identify"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == ["live_output_unconfirmed"]
            visa.simulator, visa.idn = other
            assert (await run(client, "identify"))["status"] == "finished"
            assert app.state.jobs.shutdown_warnings() == []
            assert not visa.writes

    asyncio.run(exercise())


@pytest.mark.parametrize("disconnect", [False, True])
@pytest.mark.parametrize("revocation", ["discard", "context", "job"])
def test_review_retains_input_until_last_reader_finishes(monkeypatch, disconnect, revocation):
    from wavegen_tool_webui import server

    original = server.review_workflow

    async def scenario():
        async with browser(never_open) as (client, app):
            before = await select(client, mode="dry-run")
            revision = before["revision"]
            staged = await client.post(f"/api/arbitrary/files/workflow-csv/1?revision={revision}",
                                       content=b"0\n" * 8, headers={"content-type": "application/octet-stream"})
            assert staged.status_code == 200
            token = staged.json()["file_token"]
            path = app.state.files.workflow_staged[token].path
            request = {"revision": revision, "action": "run-software-sequence", "arguments": {
                "document": {"version": 1, "steps": [{"action": "upload-arbitrary",
                    "arguments": {"channel": 1, "name": "WAVE_A", "path": "portable.csv"}}]},
                "file_bindings": {"1": token},
            }}
            entered, release = Event(), Event()
            read_finished = []

            def delayed(*args):
                entered.set()
                assert release.wait(5)
                assert path.exists()
                result = original(*args)
                read_finished.append(True)
                return result

            monkeypatch.setattr(server, "review_workflow", delayed)
            task = asyncio.create_task(client.post("/api/workflows/review", json=request))
            try:
                assert await asyncio.to_thread(entered.wait, 3)
                if disconnect:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                if revocation == "discard":
                    reply = await client.post("/api/arbitrary/discard", json={
                        "revision": revision, "channel": 1, "file_token": token,
                    })
                    assert reply.status_code == 200
                elif revocation == "context":
                    await select(client, mode="simulate")
                else:
                    reply = await client.post("/api/jobs", json=request)
                    assert reply.status_code == 202
                    job = await detail(client, reply.json()["job_id"])
                    assert job["status"] == "finished"
                assert token not in app.state.files.workflow_staged
                assert path.exists() and app.state.files.reviewing
            finally:
                release.set()
                if not disconnect:
                    response = await asyncio.wait_for(task, 5)
                    if revocation == "context":
                        assert response.status_code == 409
                        assert response.json()["error"]["code"] == "stale_context"
                    else:
                        assert response.status_code == 400
                        assert response.json()["error"]["code"] == "invalid_file_token"
                await asyncio.wait_for(app.state.files.wait_reviews(), 5)
            assert read_finished == [True] and not path.exists()
            assert not app.state.files.pending_cleanup
            controller = ShutdownController(app)
            warnings = ["simulated_output_unconfirmed"] if revocation == "context" else []
            assert await controller.prepare() == (None, warnings)
            assert controller.finish() is None

    asyncio.run(scenario())


def test_review_shared_path_defers_failed_deletion_until_last_reader(monkeypatch):
    from pathlib import Path
    from wavegen_tool_webui.arbitrary_files import InputFiles

    async def scenario():
        files = InputFiles()
        path = Path(files.directory.name) / "fixture"
        path.write_bytes(b"0\n")
        entered = [Event(), Event()]
        released = [Event(), Event()]

        def read(index):
            entered[index].set()
            assert released[index].wait(5)
            return path.read_bytes()

        original = Path.unlink
        failed = False

        def unlink(target, *args, **kwargs):
            nonlocal failed
            if target == path and not failed:
                failed = True
                raise PermissionError("Fixture deferred deletion failed")
            return original(target, *args, **kwargs)

        tasks = [asyncio.create_task(files.review(read, index, paths=(path,))) for index in range(2)]
        try:
            for event in entered:
                assert await asyncio.to_thread(event.wait, 3)
            monkeypatch.setattr(Path, "unlink", unlink)
            files.cleanup_path(path)
            assert path.exists() and not failed
            released[0].set()
            assert await tasks[0] == b"0\n"
            assert path.exists() and not failed
            released[1].set()
            assert await tasks[1] == b"0\n"
            await files.wait_reviews()
            assert failed and path.exists() and path in files.pending_cleanup
            files.retry_cleanup()
            assert not path.exists() and not files.pending_cleanup
        finally:
            for event in released:
                event.set()
            await asyncio.gather(*tasks, return_exceptions=True)
            await files.wait_reviews()
            files.close()

    asyncio.run(scenario())

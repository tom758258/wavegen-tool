"""Foreground HTTP/SSE and public Core integration, without instrument hardware."""

import asyncio
import json
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")

from wavegen_tool_core import AMConfig, configure_dc, configure_sine, set_output  # noqa: E402
from wavegen_tool_core.simulator import (  # noqa: E402
    Simulated33521BState,
    SimulatedResourceManagerFactory,
)
from wavegen_tool_webui import icons  # noqa: E402
from wavegen_tool_webui.device import Context, Device, Selection  # noqa: E402
from wavegen_tool_webui.server import ForegroundServer, create_app  # noqa: E402
from wavegen_tool_webui.host import ShutdownController  # noqa: E402

ORIGIN = "http://127.0.0.1:8030"
FAKE_RESOURCE = "TCPIP::fixture::INSTR"


@asynccontextmanager
async def browser(factory=None, *, port=8030):
    app = create_app(port=port, live_factory=factory)
    origin = "http://127.0.0.1" if port == 80 else f"http://127.0.0.1:{port}"
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin
        ) as client:
            page = await client.get("/")
            assert page.status_code == 200
            assert "HttpOnly" in page.headers["set-cookie"]
            client.headers["Origin"] = origin
            health = (await client.get("/api/health")).json()
            client.headers["X-Wavegen-Host"] = health["host_id"]
            client.headers["X-Wavegen-Mutation-Epoch"] = str(health["mutation_epoch"])
            yield client, app


async def context(client):
    return (await client.get("/api/context")).json()


async def select(client, **changes):
    current = await context(client)
    data = {
        field: current[field]
        for field in ("revision", "mode", "resource", "backend", "expected_model", "planning_model")
    }
    response = await client.post("/api/context", json={**data, **changes})
    assert response.status_code == 200, response.text
    return response.json()


async def submit(client, action, **args):
    payload = {"revision": (await context(client))["revision"], "action": action}
    if action == "configure-sine":
        payload["arguments"] = {"frequency_hz": 1000, "amplitude_vpp": 0.1, **args}
    elif args or action in {"readback-sync", "phase-sync"}:
        payload["arguments"] = args
    return await client.post("/api/jobs", json=payload)


async def detail(client, job_id):
    for _ in range(250):
        job = (await client.get("/api/jobs/" + job_id)).json()
        if job["status"] in {"finished", "failed", "cancelled"}:
            return job
        await asyncio.sleep(0.01)
    pytest.fail("Job did not finish")


async def run(client, action, **args):
    submitted = await submit(client, action, **args)
    assert submitted.status_code == 202, submitted.text
    return await detail(client, submitted.json()["job_id"])


def never_open(_backend):
    raise AssertionError("This request must make no Live VISA calls")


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


class FakeVisa:
    def __init__(self):
        self.simulator = SimulatedResourceManagerFactory(Simulated33521BState())
        self.idn = self.simulator.state.idn_response
        self.opens = []
        self.writes = []
        self.queries = []
        self.block_read = False
        self.fail_read = False
        self.fail_read_after = None
        self.fail_read_cleanup = False
        self.fail_workflow_cleanup_read = None
        self.workflow_replacement = None
        self.workflow_switch_after_on = None
        self.workflow_switch_after_read = None
        self.read_switch_pending = False
        self.fail_write_cleanup = False
        self.fail_write = False
        self.block_idn = False
        self.read_started = Event()
        self.release_read = Event()

    def __call__(self, library):
        owner = self
        if self.read_switch_pending:
            self.simulator, self.idn = self.workflow_switch_after_read
            self.workflow_switch_after_read = None
            self.read_switch_pending = False
            self.fail_read = False
        if self.workflow_switch_after_on is not None and "OUTPut1 ON" in self.writes:
            self.simulator, self.idn = self.workflow_switch_after_on
            self.workflow_switch_after_on = None
        manager = self.simulator(library)

        class Manager:
            def open_resource(self, address, **kwargs):
                owner.opens.append(address)
                real = manager.open_resource(owner.simulator.resource_name, **kwargs)

                class Session:
                    timeout = None
                    read_termination = None
                    write_termination = None
                    read_output = False
                    wrote = False
                    fail_cleanup_close = False

                    def query(self, command):
                        owner.queries.append(command)
                        if command == "*IDN?":
                            if owner.block_idn:
                                owner.read_started.set()
                                if not owner.release_read.wait(5):
                                    raise RuntimeError("Timed out waiting for IDN release")
                            return owner.idn
                        if command == "OUTPut1?":
                            self.read_output = True
                            if owner.workflow_switch_after_read is not None and not self.wrote:
                                owner.read_switch_pending = True
                        if owner.block_read and command == "OUTPut1?":
                            owner.read_started.set()
                            if not owner.release_read.wait(5):
                                raise RuntimeError("Timed out waiting for the test to release VISA")
                        if command == "OUTPut1?":
                            # Fail the read-only OFF confirmation after output
                            # was enabled and explicitly turned OFF, not preflight.
                            if (owner.fail_workflow_cleanup_read and not self.wrote
                                    and "OUTPut1 ON" in owner.writes
                                    and owner.writes[-1] == "OUTPut1 OFF"):
                                failure = owner.fail_workflow_cleanup_read
                                owner.fail_workflow_cleanup_read = None
                                self.fail_cleanup_close = failure == "session"
                                owner.fail_read = failure == "query_and_refresh"
                                if failure == "replacement":
                                    owner.simulator, owner.idn = owner.workflow_replacement
                                    owner.workflow_replacement = None
                                raise RuntimeError("Fixture workflow OFF confirmation failure")
                            if owner.fail_read or owner.fail_read_after == 0:
                                raise RuntimeError("Fixture read failure")
                            if owner.fail_read_after is not None:
                                owner.fail_read_after -= 1
                        return real.query(command)

                    def write(self, command):
                        self.wrote = True
                        owner.writes.append(command)
                        if (owner.workflow_replacement is not None and command == "OUTPut1 OFF"
                                and "OUTPut1 ON" in owner.writes):
                            raise RuntimeError("Fixture workflow OFF write failure")
                        if owner.fail_write and command != "OUTPut1 OFF":
                            raise RuntimeError("Fixture write failure")
                        return real.write(command)

                    def write_raw(self, command):
                        self.wrote = True
                        owner.writes.append("write_raw")
                        return real.write_raw(command)

                    def close(self):
                        real.close()
                        if self.fail_cleanup_close or (owner.fail_read_cleanup and self.read_output and not self.wrote):
                            raise RuntimeError("Fixture read session cleanup failure")
                        if owner.fail_write_cleanup and self.wrote:
                            raise RuntimeError("Fixture write session cleanup failure")

                return Session()

            def list_resources(self):
                return (FAKE_RESOURCE,)

            def close(self):
                manager.close()

        return Manager()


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
            cleanup = await run(client, "configure-sine")
            assert cleanup["status"] == "failed"
            assert cleanup["error"]["cleanup_failed"] is True
            assert cleanup["error"]["stage"] == "operation"
            assert cleanup["error"]["channel"] == 1
            assert cleanup["error"]["output_state"] == "off"
            assert FAKE_RESOURCE not in json.dumps(cleanup)
            assert "Fixture write session cleanup failure" not in json.dumps(cleanup)
            assert not visa.simulator.state.output_enabled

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
            rejected_clear = await run(client, "clear-arbitrary-memory", channel=1, confirm_clear=True)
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
            from wavegen_tool_core.errors import WaveformVerificationError
            from wavegen_tool_webui import device
            original = device.run_arbitrary

            def uncertain_clear(action, values, **kwargs):
                result = original(action, values, **kwargs)
                if action == "clear-arbitrary-memory":
                    raise WaveformVerificationError("Injected post-write verification failure.")
                return result

            monkeypatch.setattr(device, "run_arbitrary", uncertain_clear)
            assert (await run(client, "clear-arbitrary-memory", channel=1,
                              confirm_clear=True))["status"] == "failed"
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
            rejected = await run(client, "phase-sync")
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
    "workflow-status", "known-failed-status", "known-failed-on", "dual-partial-read",
])
def test_launcher_output_risk_uses_actual_read_identity(scenario):
    async def exercise():
        visa = FakeVisa()
        model = "keysight-33512b" if scenario == "dual-partial-read" else "keysight-33521b"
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
            if scenario in {"workflow-status", "dual-partial-read"}:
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

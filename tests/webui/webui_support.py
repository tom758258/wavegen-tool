"""Local HTTP client helpers and isolated simulated VISA sessions."""

import asyncio
from contextlib import asynccontextmanager
from threading import Event

import httpx
import pytest

from wavegen_tool_core.simulator import Simulated33521BState, SimulatedResourceManagerFactory
from wavegen_tool_webui.server import create_app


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

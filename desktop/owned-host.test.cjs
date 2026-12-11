"use strict";

const assert = require("node:assert/strict");
const { once } = require("node:events");
const http = require("node:http");
const { test } = require("node:test");
const { OwnedHost, allowedURL, verifyHealth } = require("./owned-host.cjs");

const application = "wavegen-tool-webui";
const version = "0.1.0";

async function fakeHealth(t, respond) {
  const server = http.createServer(respond);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => { server.closeAllConnections(); server.close(); });
  return server.address().port;
}

test("Health requires the private child identity and session cookie", async t => {
  let port;
  port = await fakeHealth(t, (request, response) => {
    assert.equal(request.headers.host, `127.0.0.1:${port}`);
    if (request.url === "/") {
      response.setHeader("Set-Cookie", `wavegen_session_${port}=secret; HttpOnly; SameSite=strict`);
      response.end("HTML");
    } else {
      assert.equal(request.headers.cookie, `wavegen_session_${port}=secret`);
      response.end(JSON.stringify({ application, version, host_id: "child", status: "ready" }));
    }
  });
  await verifyHealth({ port, version, host_id: "child" });
  await assert.rejects(verifyHealth({ port, version, host_id: "different" }));
  await assert.rejects(verifyHealth({ port, version: "other", host_id: "child" }));
});

test("Health is bounded even if the peer keeps writing", async t => {
  const port = await fakeHealth(t, (request, response) => {
    const writing = setInterval(() => response.write(" "), 10);
    response.on("close", () => clearInterval(writing));
  });
  await assert.rejects(verifyHealth({ port, version, host_id: "child" }, AbortSignal.timeout(80)));
});

test("navigation is limited to the exact, credential-free loopback authority", () => {
  const origin = "http://127.0.0.1:8030";
  assert.equal(allowedURL(origin + "/static/help/webui.html", origin), true);
  for (const url of ["/", "file:///index.html", "https://127.0.0.1:8030",
    "http://localhost:8030", "http://127.1:8030", "http://127.0.0.1:8031", "http://a@127.0.0.1:8030",
    "http://127.0.0.1:8030@elsewhere.test", "blob:" + origin + "/url"]) {
    assert.equal(allowedURL(url, origin), false, url);
  }
});

test("default HTTP port uses the canonical origin without accepting other authorities", () => {
  const host = Object.create(OwnedHost.prototype);
  host.identity = { port: 80, version, host_id: "child" };
  assert.equal(host.origin, "http://127.0.0.1");
  for (const url of ["http://127.0.0.1/", "http://127.0.0.1:80/",
    "http://127.0.0.1/static/help/webui.html"]) {
    assert.equal(allowedURL(url, host.origin), true, url);
  }
  for (const url of ["http://127.1/", "http://localhost/", "http://127.0.0.1:81/",
    "http://127.0.0.1:080/", "http://a@127.0.0.1/", "http://127.0.0.1@elsewhere.test/"]) {
    assert.equal(allowedURL(url, host.origin), false, url);
  }
});

test("uncertain acknowledgments are checked by ID without repeating mutations", async t => {
  const child = String.raw`
    const assert = require("node:assert/strict");
    const lines = require("node:readline").createInterface({ input: process.stdin });
    function send(event, request_id, fields = {}) {
      console.log(JSON.stringify({ event, request_id, ...fields }));
    }
    let count = 0;
    lines.on("line", line => {
      const { command, request_id } = JSON.parse(line);
      assert.deepEqual([command, request_id], [
        ["prepare_shutdown", 1], ["check_control", 1], ["resume", 2],
        ["prepare_shutdown", 3], ["shutdown", 4],
      ][count++]);
      if (count === 2) {
        send("shutdown_ready", 1, { warnings: ["simulated_output_unconfirmed"] });
        send("shutdown_ready", 1, { warnings: [] });
      }
      if (count === 3) send("resumed", 2);
      if (count === 4) send("shutdown_ready", 3, { warnings: [] });
      if (count === 5) {
        send("stopped", 4);
        setTimeout(() => process.exit(0), 40);
      }
    });
    console.log(JSON.stringify({event:"ready",application:"wavegen-tool-webui",port:8030,
      version:"0.1.0",host_id:"child"}));
  `;
  const host = new OwnedHost([process.execPath, "-e", child], {
    port: 8030, autoPort: false, version, controlTimeout: 500,
  });
  t.after(() => host.child.stdin.end());
  await once(host, "ready");
  await assert.rejects(host.control("prepare_shutdown"), /timed out/);
  await assert.rejects(host.control("shutdown"), /unconfirmed/);
  assert.deepEqual((await host.control("check_control")).warnings, ["simulated_output_unconfirmed"]);
  assert.equal((await host.control("resume")).event, "resumed");
  await host.control("prepare_shutdown");
  assert.equal((await host.control("shutdown")).event, "stopped");
  assert.equal(host.exitCode, 0);
});

test("startup refuses an out-of-range port even with the expected version", async () => {
  const event = JSON.stringify({event: "ready", application, version, port: 8130, host_id: "child"});
  const host = new OwnedHost([process.execPath, "-e", `console.log(${JSON.stringify(event)})`],
    { port: 8030, autoPort: true, version });
  await assert.rejects(host.startup(), /host_identity/);
  assert.equal(host.identity, null);
});

test("startup preserves the occupied-port error after the child exits", async () => {
  const child = `console.log(JSON.stringify({event:"startup_failed",code:"port_unavailable"}));`;
  const host = new OwnedHost([process.execPath, "-e", child],
    { port: 8030, autoPort: false, version });
  await assert.rejects(host.startup(), /port_unavailable/);
  assert.equal(host.exitCode, 0);
});

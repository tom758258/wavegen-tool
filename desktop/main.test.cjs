"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

// Exercise the actual controller without launching Electron or an instrument.
function controller({ verified, replies, response = 0, window }) {
  const calls = [];
  const messages = [];
  const fakeHost = {
    finished: false, pending: null, origin: "http://127.0.0.1:8030",
    async control(command) {
      calls.push(command);
      const reply = replies.shift();
      if (reply instanceof Error) throw reply;
      assert.ok(reply, "unexpected control command");
      return reply;
    },
    async verify() { calls.push("verify"); },
  };
  const app = {
    isPackaged: false, setAppUserModelId() {}, on() {},
    whenReady() { return new Promise(() => {}); },
    quit() { calls.push("quit"); },
    exit(code) { calls.push(["exit", code]); },
  };
  function BrowserWindow() { return window; }
  BrowserWindow.getAllWindows = () => [];
  const electron = {
    app, BrowserWindow,
    dialog: { async showMessageBox(options) { messages.push(options.message); return { response }; } },
    Tray: class { setToolTip() {} setContextMenu() {} on() {} destroy() {} },
    Menu: { buildFromTemplate: items => items },
  };
  const context = {
    require: name => name === "electron" ? electron : require(name),
    __dirname, process, setImmediate, URL, fakeHost, verifiedInitial: verified,
  };
  const source = fs.readFileSync(path.join(__dirname, "main.cjs"), "utf8");
  const api = vm.runInNewContext(source + `\nhost = fakeHost; verified = verifiedInitial;
    hostAvailable = true; ({ closeHost, reopen, openWindow })`, context);
  return { ...api, calls, messages, fakeHost };
}

test("unverified startup cannot resume admission; safe quit remains available", async () => {
  const c = controller({ verified: false, replies: [
    { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
  ] });
  await c.closeHost("resume");
  await c.reopen();
  assert.deepEqual(c.calls, []);
  assert.match(c.messages[0], /not been verified/);
  await c.closeHost("quit", true);
  assert.deepEqual(c.calls, ["prepare_shutdown", "shutdown", "quit"]);
});

test("unverified Host remains fenced when operator declines quit warning", async () => {
  const c = controller({ verified: false, replies: [
    { event: "shutdown_ready", warnings: ["live_output_unconfirmed"] },
    { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
  ] });
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["prepare_shutdown"]);
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["prepare_shutdown", "prepare_shutdown", "shutdown", "quit"]);
});

test("verified output warning can return to controls without committing shutdown", async () => {
  const c = controller({ verified: true, replies: [
    { event: "shutdown_ready", warnings: ["simulated_output_unconfirmed"] },
    { event: "resumed" },
  ] });
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["prepare_shutdown", "resume"]);
});

test("uncertain prepare acknowledgement is checked, not replayed", async () => {
  const c = controller({ verified: true, replies: [
    new Error("timeout"), { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
  ] });
  await c.closeHost("quit");
  c.fakeHost.pending = { command: "prepare_shutdown", id: 1 };
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["prepare_shutdown", "check_control", "shutdown", "quit"]);
});

test("stopped acknowledgement with nonzero exit requires explicit abnormal closure", async () => {
  for (const response of [0, 1]) {
    const c = controller({ verified: true, replies: [], response });
    Object.assign(c.fakeHost, {
      finished: true, exitCode: 1,
      pending: { command: "shutdown", id: 4, stopped: true },
    });
    await c.closeHost("quit");
    assert.match(c.messages[0], /exited without confirming shutdown/);
    assert.deepEqual(c.calls, response === 1 ? [["exit", 1]] : []);
  }
});

test("stopped acknowledgement with zero exit can complete a pending shutdown", async () => {
  const c = controller({ verified: true, replies: [{ event: "stopped" }] });
  Object.assign(c.fakeHost, {
    finished: true, exitCode: 0,
    pending: { command: "shutdown", id: 4, stopped: true },
  });
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["check_control", "quit"]);
});


test("main window is shown only after the actual WebUI renderer loads", async () => {
  for (const [url, pageLoaded, accepted] of [
    ["http://127.0.0.1:8030/", true, true],
    ["http://127.0.0.1:8030/", false, false],
    ["http://127.0.0.1:8031/", true, false],
  ]) {
    let visible = false;
    let destroyed = false;
    const window = {
      webContents: {
        on() {}, setWindowOpenHandler() {},
        getURL() { return url; },
        async executeJavaScript() { return pageLoaded; },
      },
      on() {},
      async loadURL() {},
      isDestroyed() { return destroyed; },
      show() { visible = true; },
      destroy() { destroyed = true; },
    };
    const c = controller({ verified: true, replies: [], window });
    if (accepted) await c.openWindow();
    else await assert.rejects(c.openWindow(), /WebUI did not load/);
    assert.equal(visible, accepted);
    assert.equal(destroyed, !accepted);
  }
});

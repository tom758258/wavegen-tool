"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

// Exercise the actual controller without launching Electron or an instrument.
function controller({ verified, replies, response = 0, window, onDialog }) {
  const calls = [];
  const messages = [];
  const dialogs = [];
  const recovery = [];
  const fakeHost = {
    finished: false, pending: null, origin: "http://127.0.0.1:8030", identity: { host_id: "child" },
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
  function BrowserWindow() { return typeof window === "function" ? window() : window; }
  BrowserWindow.getAllWindows = () => [];
  const electron = {
    app, BrowserWindow,
    dialog: { async showMessageBox(...args) {
      const options = args.at(-1);
      messages.push(options.message);
      dialogs.push(options);
      return { response: onDialog ? onDialog(options) : response };
    } },
    Tray: class { setToolTip() {} setContextMenu() {} on() {} destroy() {} },
    Menu: { buildFromTemplate: items => items },
  };
  const context = {
    require: name => name === "electron" ? electron : require(name),
    __dirname, process, URL, AbortController, clearTimeout,
    setTimeout: (callback, delay) => setTimeout(callback, delay === 12000 ? 100 : 1),
    setImmediate: callback => recovery.push(callback),
    fakeHost, verifiedInitial: verified,
  };
  const source = fs.readFileSync(path.join(__dirname, "main.cjs"), "utf8");
  const api = vm.runInNewContext(source + `\nhost = fakeHost; verified = verifiedInitial;
    hostAvailable = true; ({
      closeHost, reopen, openWindow, recoverWindow, menuItems,
      hostExited() { hostAvailable = false; fakeHost.finished = true; abnormalExit = true; },
    })`, context);
  return { ...api, calls, messages, dialogs, recovery, fakeHost };
}

test("unverified startup cannot resume admission; safe quit remains available", async () => {
  const c = controller({ verified: false, replies: [
    { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
  ] });
  await c.menuItems().find(item => item.label === "Return to controls").click();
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


function renderer({ url = "http://127.0.0.1:8030/", load, probe } = {}) {
  let visible = false;
  let destroyed = false;
  const listeners = new Map();
  const window = {
    webContents: {
      on(name, callback) { listeners.set(name, callback); },
      setWindowOpenHandler() {},
      getURL() { return url; },
      executeJavaScript: probe ?? (async () => ({ hostId: "child", version: "0.1.0" })),
    },
    on() {},
    loadURL: load ?? (async () => {}),
    isDestroyed() { return destroyed; },
    show() { visible = true; },
    destroy() { destroyed = true; visible = false; },
  };
  return { window, listeners, get visible() { return visible; }, get destroyed() { return destroyed; } };
}

test("main window waits for initialized same-Host renderer, not the static shell", async () => {
  let probes = 0;
  const view = renderer({ probe: async () => ++probes === 1
    ? { version: "—" } : { hostId: "child", version: "0.1.0" } });
  const c = controller({ verified: true, replies: [], window: view.window });
  await c.reopen();
  assert.equal(probes, 2);
  assert.equal(view.visible, true);
  assert.equal(view.destroyed, false);
  assert.equal(c.recovery.length, 0);
});

test("invalid or stalled renderer times out or fails without showing a main window", async () => {
  const never = () => new Promise(() => {});
  for (const options of [
    { probe: async () => ({ version: "—" }) }, // Static HTML, script missing.
    { probe: async () => ({ hostId: "other", version: "0.1.0" }) },
    { probe: async () => ({ hostId: "child", version: "other" }) },
    { url: "http://127.0.0.1:8031/" },
    { url: "http://127.0.0.1:8030/static/help/webui.html" },
    { load: never },
    { probe: never },
    { probe: async () => { throw new Error("renderer unavailable"); } },
  ]) {
    const view = renderer(options);
    const c = controller({ verified: true, replies: [], window: view.window });
    await c.reopen();
    assert.equal(view.visible, false);
    assert.equal(view.destroyed, true);
    assert.equal(c.recovery.length, 1);
    assert.deepEqual(c.calls, ["verify"]); // Keep the Host; recovery is explicit.
  }
});

test("Quit cancels stalled startup and uses the ordinary private shutdown once", async () => {
  for (const phase of ["load", "probe"]) {
    let release, started;
    const entered = new Promise(resolve => { started = resolve; });
    const pending = () => { started(); return new Promise(resolve => { release = resolve; }); };
    const view = renderer({ [phase]: pending });
    const c = controller({ verified: true, replies: [
      { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
    ], window: view.window });
    const reopening = c.reopen();
    await entered;
    await c.closeHost("quit");
    await c.closeHost("quit");
    await reopening;
    assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "shutdown", "quit"]);
    assert.equal(view.destroyed, true);
    assert.equal(c.recovery.length, 0);
    release({ hostId: "child", version: "0.1.0" });
    await Promise.resolve();
    assert.equal(view.visible, false);
  }
});

test("renderer crash during opening queues only one recovery", async () => {
  let started;
  const entered = new Promise(resolve => { started = resolve; });
  const view = renderer({ load: () => { started(); return new Promise(() => {}); } });
  const c = controller({ verified: true, replies: [], window: view.window });
  const reopening = c.reopen();
  await entered;
  view.listeners.get("render-process-gone")();
  await reopening;
  assert.equal(view.destroyed, true);
  assert.equal(c.recovery.length, 1);
  assert.deepEqual(c.calls, ["verify"]);
});

test("cancelled Quit during loading returns to a new renderer after safe resume", async () => {
  let started;
  const entered = new Promise(resolve => { started = resolve; });
  const stalled = renderer({ load: () => { started(); return new Promise(() => {}); } });
  const replacement = renderer();
  const windows = [stalled.window, replacement.window];
  const c = controller({ verified: true, response: 0, replies: [
    { event: "shutdown_ready", warnings: ["simulated_output_unconfirmed"] },
    { event: "resumed" },
  ], window: () => windows.shift() });
  const reopening = c.reopen();
  await entered;
  await c.closeHost("quit");
  await reopening;
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume", "verify"]);
  assert.equal(stalled.destroyed, true);
  assert.equal(replacement.visible, true);
  assert.equal(c.recovery.length, 0);
});

test("Return to controls reopens a missing window only after confirmed resume", async () => {
  let started;
  const entered = new Promise(resolve => { started = resolve; });
  const stalled = renderer({ load: () => { started(); return new Promise(() => {}); } });
  const replacement = renderer();
  const windows = [stalled.window, replacement.window];
  const c = controller({ verified: true, replies: [
    { event: "shutdown_incomplete", code: "still_stopping", command: "prepare_shutdown" },
    new Error("timeout"), { event: "resumed" }, { event: "resumed" },
  ], window: () => windows.shift() });
  const opening = c.reopen();
  await entered;
  await c.closeHost("quit");
  await opening;
  assert.equal(stalled.destroyed, true);
  const resume = c.menuItems().find(item => item.label === "Return to controls").click;
  await resume();
  assert.equal(replacement.visible, false);
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume"]);
  c.fakeHost.pending = { command: "resume", id: 2 };
  await resume();
  assert.equal(replacement.visible, true);
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume", "check_control", "verify"]);
  c.fakeHost.pending = null;
  await resume();
  assert.equal(replacement.visible, true);
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume", "check_control", "verify", "resume"]);
});

test("exited Host recovery offers closure instead of reopening controls", async () => {
  for (const duringDialog of [false, true]) {
    const c = controller({ verified: true, replies: [], onDialog(options) {
      if (options.buttons.includes("Reopen window")) c.hostExited();
      return 0;
    } });
    if (!duringDialog) c.hostExited();
    await c.recoverWindow("The Wavegen window could not be reopened.");
    assert.equal(c.dialogs.length, duringDialog ? 2 : 1);
    const last = c.dialogs.at(-1);
    assert.ok(last.buttons.includes("Close Wavegen Tool"));
    assert.ok(!last.buttons.includes("Reopen window"));
    assert.match(last.detail, /instrument.*restart/);
    assert.deepEqual(c.calls, [["exit", 1]]);
  }
});

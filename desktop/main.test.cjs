"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

// Exercise the actual controller without launching Electron or an instrument.
function controller({ verified, replies, response = 0, window, onDialog, startHost }) {
  const calls = [];
  const messages = [];
  const dialogs = [];
  const recovery = [];
  const appEvents = new Map();
  const fakeHost = {
    finished: false, pending: null, origin: "http://127.0.0.1:8030", identity: { host_id: "child" },
    async control(command) {
      calls.push(command);
      assert.equal(command === "check_control", Boolean(fakeHost.pending));
      const next = replies.shift();
      const reply = typeof next === "function" ? await next() : next;
      if (reply instanceof Error) throw reply;
      assert.ok(reply, "unexpected control command");
      // OwnedHost clears a reconciled request before returning its outcome.
      fakeHost.pending = null;
      return reply;
    },
    async verify() { calls.push("verify"); },
    async startup() { calls.push("startup"); await startHost(); },
    once() {},
  };
  const app = {
    isPackaged: false, setAppUserModelId() {},
    on(name, callback) { appEvents.set(name, callback); },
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
      return { response: onDialog ? await onDialog(options) : response };
    } },
    Tray: class { setToolTip() {} setContextMenu() {} on() {} destroy() {} },
    Menu: { buildFromTemplate: items => items },
  };
  const context = {
    require: name => name === "electron" ? electron
      : name === "./owned-host.cjs" && startHost
        ? { ...require(name), OwnedHost: function () { return fakeHost; } } : require(name),
    __dirname, process, URL, AbortController, clearTimeout,
    setTimeout: (callback, delay) => setTimeout(callback, delay === 12000 ? 100 : 1),
    setImmediate: callback => recovery.push(callback),
    fakeHost, verifiedInitial: verified,
  };
  const source = fs.readFileSync(path.join(__dirname, "main.cjs"), "utf8");
  const api = vm.runInNewContext(source + `\nhost = fakeHost; verified = verifiedInitial;
    hostAvailable = true; ({
      closeHost, reopen, openWindow, recoverWindow, menuItems, openHelp,
      start: () => startup().catch(startupFailed),
      hostExited() { hostAvailable = false; fakeHost.finished = true; abnormalExit = true; },
    })`, context);
  return { ...api, calls, messages, dialogs, recovery, fakeHost, appEvents };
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
  const view = renderer();
  const c = controller({ verified: true, window: view.window, replies: [
    { event: "shutdown_ready", warnings: ["simulated_output_unconfirmed"] },
    { event: "resumed" },
  ] });
  await c.reopen();
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume"]);
  assert.equal(view.visible, true);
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
    on(name, callback) { listeners.set(name, callback); },
    loadURL: load ?? (async () => {}),
    isDestroyed() { return destroyed; },
    show() { visible = true; },
    focus() {},
    removeMenu() {},
    destroy() {
      destroyed = true;
      visible = false;
      listeners.get("closed")?.();
    },
  };
  return { window, listeners, get visible() { return visible; }, get destroyed() { return destroyed; } };
}

function helpRenderer() {
  const loads = [];
  let active = false;
  const view = renderer({
    load: url => {
      // Electron can deliver the same cancellation to overlapping promises.
      // Require a single outstanding navigation on each actual window.
      assert.equal(active, false, "overlapping Help navigation");
      active = true;
      return new Promise((resolve, reject) => loads.push({
        url,
        resolve() { active = false; resolve(); },
        reject(error) { active = false; reject(error); },
      }));
    },
  });
  return Object.assign(view, { loads });
}

const englishHelp = "http://127.0.0.1:8030/static/help/webui.html?theme=light";
const chineseHelp = "http://127.0.0.1:8030/static/help/webui.zh-TW.html?theme=dark";

test("Help serializes navigation and coalesces waiting language/theme requests", async () => {
  for (const [outcome, latest] of [
    ["resolve", englishHelp], ["reject", englishHelp],
    ["resolve", chineseHelp], ["reject", chineseHelp],
  ]) {
    const view = helpRenderer();
    let windows = 0;
    const c = controller({
      verified: true, replies: [], window: () => { windows++; return view.window; },
    });
    const first = c.openHelp(englishHelp);
    // Same-URL repeats and multiple language/theme changes while loading.
    await c.openHelp(englishHelp);
    await c.openHelp(chineseHelp);
    await c.openHelp(englishHelp);
    await c.openHelp(latest);
    assert.equal(windows, 1);
    assert.deepEqual(view.loads.map(load => load.url), [englishHelp]);
    view.loads[0][outcome](new Error("ERR_ABORTED"));
    await new Promise(resolve => setImmediate(resolve));
    if (outcome === "resolve" && latest === englishHelp) {
      assert.equal(view.loads.length, 1);
    } else {
      assert.equal(view.destroyed, false);
      assert.equal(view.visible, false);
      assert.deepEqual(view.loads.map(load => load.url), [englishHelp, latest]);
      view.loads[1].resolve();
    }
    await first;
    assert.equal(view.visible, true);
    assert.equal(view.destroyed, false);
    assert.deepEqual(c.calls, []);
  }
});

test("Help reuses its window, closes on a current failure, and can be reopened", async () => {
  const original = helpRenderer();
  const replacement = helpRenderer();
  const windows = [original.window, replacement.window];
  const c = controller({ verified: true, replies: [], window: () => windows.shift() });
  let opening = c.openHelp(englishHelp);
  original.loads[0].resolve();
  await opening;
  assert.equal(original.visible, true);
  opening = c.openHelp(chineseHelp);
  original.loads[1].resolve();
  await opening;
  assert.equal(original.visible, true);
  assert.deepEqual(original.loads.map(load => load.url), [englishHelp, chineseHelp]);
  assert.equal(windows.length, 1);

  opening = c.openHelp(englishHelp);
  await c.openHelp(chineseHelp);
  original.loads[2].reject(new Error("ERR_ABORTED"));
  await new Promise(resolve => setImmediate(resolve));
  original.loads[3].reject(new Error("ERR_FAILED"));
  await opening;
  assert.equal(original.destroyed, true);

  opening = c.openHelp(englishHelp);
  replacement.loads[0].resolve();
  await opening;
  assert.equal(replacement.visible, true);
  assert.deepEqual(c.calls, []);
});

test("closing a Help window discards its queued requests without touching a replacement", async () => {
  const original = helpRenderer();
  const replacement = helpRenderer();
  const windows = [original.window, replacement.window];
  const c = controller({ verified: true, replies: [], window: () => windows.shift() });
  const stale = c.openHelp(englishHelp);
  await c.openHelp(chineseHelp);
  original.window.destroy();
  const opening = c.openHelp(chineseHelp);
  original.loads[0].reject(new Error("ERR_ABORTED"));
  await stale;
  assert.equal(original.loads.length, 1);
  assert.equal(replacement.destroyed, false);
  assert.equal(replacement.visible, false);
  replacement.loads[0].resolve();
  await opening;
  assert.equal(replacement.visible, true);
  assert.deepEqual(c.calls, []);
});

test("Quit during initial Host verification owns the shutdown result", async () => {
  for (const [outcome, beforeShutdown] of [
    ["reject", true], ["reject", false], ["resolve", true],
  ]) {
    let resolveStartup, rejectStartup, finishShutdown, startedShutdown;
    const enteredShutdown = new Promise(resolve => { startedShutdown = resolve; });
    const verification = new Promise((resolve, reject) => {
      resolveStartup = resolve;
      rejectStartup = reject;
    });
    const view = renderer();
    const c = controller({
      verified: false, window: view.window, startHost: () => verification, replies: [
        { event: "shutdown_ready", warnings: [] },
        () => {
          startedShutdown();
          return new Promise(resolve => { finishShutdown = resolve; });
        },
      ],
    });
    const starting = c.start();
    let prevented = false;
    c.appEvents.get("before-quit")({ preventDefault() { prevented = true; } });
    await enteredShutdown;
    assert.equal(prevented, true);
    function settleVerification() {
      if (outcome === "reject") rejectStartup(new Error("Host verification interrupted"));
      else resolveStartup();
    }
    if (beforeShutdown) {
      settleVerification();
      await starting;
      assert.equal(view.visible, false);
      assert.deepEqual(c.messages, []);
    }
    c.fakeHost.finished = true;
    c.fakeHost.exitCode = 0;
    finishShutdown({ event: "stopped" });
    await new Promise(resolve => setImmediate(resolve));
    if (!beforeShutdown) {
      settleVerification();
      await starting;
    }
    assert.deepEqual(c.calls, ["startup", "prepare_shutdown", "shutdown", "quit"]);
    assert.deepEqual(c.messages, []);
    assert.equal(view.visible, false);
  }
});

test("early Quit failure retains the unverified Host for explicit retry", async () => {
  let complete;
  const c = controller({ verified: false, startHost: () => new Promise(resolve => { complete = resolve; }),
    replies: [
      { event: "shutdown_incomplete", code: "still_stopping" },
      { event: "shutdown_ready", warnings: [] }, { event: "stopped" },
    ],
  });
  const starting = c.start();
  await c.closeHost("quit");
  complete();
  await starting;
  await c.menuItems().find(item => item.label === "Return to controls").click();
  await c.reopen();
  assert.deepEqual(c.calls, ["startup", "prepare_shutdown"]);
  assert.match(c.messages[0], /could not confirm safe shutdown/);
  assert.match(c.messages[1], /not been verified/);
  await c.closeHost("quit");
  assert.deepEqual(c.calls, ["startup", "prepare_shutdown", "prepare_shutdown", "shutdown", "quit"]);
});

test("genuine initial verification failure is still reported and exits abnormally", async () => {
  const c = controller({
    verified: false, startHost: async () => { throw new Error("Host identity mismatch"); },
    replies: [{ event: "shutdown_ready", warnings: [] }, { event: "stopped" }],
  });
  await c.start();
  assert.deepEqual(c.calls, ["startup", "prepare_shutdown", "shutdown", ["exit", 1]]);
  assert.match(c.messages[0], /could not start/);
});

test("early Quit with unconfirmed nonzero Host exit still requires abnormal closure", async () => {
  let rejectStartup;
  const c = controller({
    verified: false, response: 1,
    startHost: () => new Promise((_, reject) => { rejectStartup = reject; }),
    replies: [
      { event: "shutdown_ready", warnings: [] },
      () => {
        c.fakeHost.finished = true;
        c.fakeHost.exitCode = 1;
        c.fakeHost.pending = { command: "shutdown", id: 2, stopped: true };
        throw new Error("Host exit could not be confirmed");
      },
    ],
  });
  const starting = c.start();
  await c.closeHost("quit");
  rejectStartup(new Error("Host exited"));
  await starting;
  assert.deepEqual(c.calls, ["startup", "prepare_shutdown", "shutdown"]);
  assert.match(c.messages[0], /could not confirm safe shutdown/);
  assert.equal(c.messages.length, 1);
  await c.closeHost("quit");
  assert.match(c.messages[1], /exited without confirming shutdown/);
  assert.deepEqual(c.calls, ["startup", "prepare_shutdown", "shutdown", ["exit", 1]]);
});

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
  assert.equal(c.fakeHost.pending, null);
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

test("every Quit entry restores a missing window after confirmed resume without replay", async () => {
  for (const entry of ["menu", "app"]) {
    for (const pending of [null, "prepare_shutdown", "resume"]) {
      const view = renderer();
      const warning = { event: "shutdown_ready", warnings: ["simulated_output_unconfirmed"] };
      const c = controller({ verified: true, window: view.window, replies: [
        ...(pending === "resume" ? [] : [warning]), { event: "resumed" },
      ] });
      if (pending) c.fakeHost.pending = { command: pending, id: 1 };
      let prevented = false;
      if (entry === "menu") {
        c.menuItems().find(item => item.label === "Quit / Retry shutdown").click();
      } else {
        c.appEvents.get("before-quit")({ preventDefault() { prevented = true; } });
        assert.equal(prevented, true);
      }
      // Electron ignores callback return values. Drain the immediate fake
      // control/renderer replies before observing the public window outcome.
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(view.visible, true, `${entry}/${pending}`);
      assert.deepEqual(c.calls, [
        pending ? "check_control" : "prepare_shutdown",
        ...(pending === "resume" ? [] : ["resume"]), "verify",
      ]);
      assert.equal(c.recovery.length, 0);
    }
  }
});

test("window lost during a Quit warning is restored by the confirmed resume", async () => {
  const original = renderer();
  const replacement = renderer();
  const windows = [original.window, replacement.window];
  const c = controller({ verified: true, window: () => windows.shift(), replies: [
    { event: "shutdown_ready", warnings: ["live_output_unconfirmed"] }, { event: "resumed" },
  ], onDialog(options) {
    if (options.buttons?.includes("Return to controls")) {
      original.listeners.get("render-process-gone")();
    }
    return 0;
  } });
  await c.reopen();
  let prevented = false;
  original.listeners.get("close")({ preventDefault() { prevented = true; } });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(prevented, true);
  assert.equal(original.destroyed, true);
  assert.equal(replacement.visible, true);
  assert.deepEqual(c.calls, ["verify", "prepare_shutdown", "resume", "verify"]);
  assert.equal(c.dialogs.length, 1); // The in-flight Quit owns recovery.
});

test("Quit recovery never reopens before a confirmed resume", async () => {
  for (const entry of ["menu", "app"]) {
    for (const [pending, replies, expected, response] of [
      [null, [{ event: "shutdown_ready", warnings: [] }, { event: "stopped" }],
        ["prepare_shutdown", "shutdown", "quit"], 0],
      [null, [{ event: "shutdown_ready", warnings: ["live_output_unconfirmed"] }, { event: "stopped" }],
        ["prepare_shutdown", "shutdown", "quit"], 1],
      [null, [{ event: "shutdown_incomplete", code: "still_stopping" }], ["prepare_shutdown"], 0],
      [null, [{ event: "shutdown_incomplete", code: "core_cleanup_unconfirmed" }], ["prepare_shutdown"], 0],
      [null, [{ event: "shutdown_incomplete", code: "file_cleanup_error" }], ["prepare_shutdown"], 0],
      [null, [{ event: "shutdown_ready", warnings: ["unknown_warning"] }], ["prepare_shutdown"], 0],
      ["shutdown", [{ event: "stopped" }], ["check_control", "quit"], 0],
      ["resume", [new Error("timeout")], ["check_control"], 0],
      ["resume", [{ event: "control_not_received" }], ["check_control"], 0],
    ]) {
      const view = renderer();
      const c = controller({ verified: true, window: view.window, replies, response });
      if (pending) c.fakeHost.pending = { command: pending, id: 1 };
      if (entry === "menu") c.menuItems().find(item => item.label === "Quit / Retry shutdown").click();
      else c.appEvents.get("before-quit")({ preventDefault() {} });
      await new Promise(resolve => setImmediate(resolve));
      assert.deepEqual(c.calls, expected);
      assert.equal(view.visible, false);
    }
  }
});

test("every Reopen entry preserves pending control until explicit reconciliation", async () => {
  for (const entry of ["direct", "menu", "activate", "recovery"]) {
    for (const [command, replies, expected, visible] of [
      ["prepare_shutdown", [{ event: "shutdown_ready", warnings: [] }, { event: "resumed" }],
        ["check_control", "resume", "verify"], true],
      ["resume", [{ event: "resumed" }], ["check_control", "verify"], true],
      ["shutdown", [{ event: "stopped" }], ["check_control", "quit"], false],
    ]) {
      const view = renderer();
      const c = controller({ verified: true, window: view.window, replies });
      const pending = c.fakeHost.pending = { command, id: 1 };
      if (entry === "direct") await c.reopen();
      else if (entry === "menu") c.menuItems().find(item => item.label === "Reopen Wavegen Tool").click();
      else if (entry === "activate") c.appEvents.get("activate")();
      else await c.recoverWindow("The Wavegen window could not be reopened.");
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(view.visible, false, `${entry}/${command}`);
      assert.deepEqual(c.calls, []);
      assert.equal(c.fakeHost.pending, pending);
      assert.match(c.dialogs.at(-1).detail, /Return to controls.*Quit \/ Retry shutdown/);

      if (command === "shutdown") await c.closeHost("quit");
      else await c.menuItems().find(item => item.label === "Return to controls").click();
      assert.deepEqual(c.calls, expected);
      assert.equal(c.fakeHost.pending, null);
      assert.equal(view.visible, visible);
    }
  }
});

test("Reopen focuses an existing window only without a pending request", async () => {
  const view = renderer();
  let focused = 0;
  view.window.focus = () => { focused++; };
  const c = controller({ verified: true, window: view.window, replies: [
    new Error("timeout"), { event: "resumed" },
  ] });
  await c.reopen();
  await c.reopen();
  assert.equal(focused, 1);
  const pending = c.fakeHost.pending = { command: "resume", id: 1 };
  await c.reopen();
  assert.equal(focused, 1);
  assert.equal(c.fakeHost.pending, pending);
  await c.menuItems().find(item => item.label === "Return to controls").click();
  await c.reopen(); // Still unconfirmed after a failed check.
  assert.equal(focused, 1);
  assert.equal(c.fakeHost.pending, pending);
  await c.menuItems().find(item => item.label === "Return to controls").click();
  await c.reopen();
  assert.equal(focused, 2);
  assert.equal(view.visible, true);
  assert.deepEqual(c.calls, ["verify", "verify", "check_control", "check_control", "verify"]);
});


test("Help navigation admits bundled model pages but rejects unrelated URLs", async () => {
  const view = renderer();
  const c = controller({ verified: true, window: view.window, replies: [] });
  await c.openHelp(englishHelp);
  const guard = view.listeners.get("will-navigate");
  assert.equal(typeof guard, "function");
  const allowed = [englishHelp, chineseHelp,
    "http://127.0.0.1:8030/static/help/supported-models.html?theme=light",
    "http://127.0.0.1:8030/static/help/supported-models.zh-TW.html#support-matrix"];
  const blocked = ["http://127.0.0.1:8031/static/help/supported-models.html",
    "https://example.com/static/help/supported-models.html",
    "http://127.0.0.1:8030/", "http://127.0.0.1:8030/static/help/other.html"];
  for (const url of [...allowed, ...blocked]) {
    let prevented = false;
    guard({ url, preventDefault() { prevented = true; } }, url);
    assert.equal(prevented, blocked.includes(url), url);
  }
});

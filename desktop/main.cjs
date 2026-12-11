"use strict";

const { app, BrowserWindow, dialog, Menu, session, Tray } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { OwnedHost, allowedURL } = require("./owned-host.cjs");
const { version } = require("./package.json");

const title = "Wavegen Tool";
const WINDOW_STARTUP_MS = 12000;
const iconFolder = app.isPackaged ? path.join(__dirname, "assets")
  : path.resolve(__dirname, "../src/wavegen_tool_webui/static");
const icon = path.join(iconFolder, process.platform === "win32" ? "wavegen-icon.ico" : "wavegen-icon.png");
let host;
let mainWindow;
let helpNavigation;
let tray;
let browserSession;
let working = false;
let opening;
let closing = false;
let verified = false;
let prepared = false;
let hostAvailable = false;
let abnormalExit = false;
let startupQuit = false;

function launchOptions() {
  const args = process.argv.slice(app.isPackaged ? 1 : 2);
  if (!args.length) return { port: 8030, autoPort: true };
  if (args[0] !== "--port" || args.length !== 2 || !/^\d+$/.test(args[1])) {
    throw new Error("invalid_port");
  }
  const port = Number(args[1]);
  if (port < 1 || port > 65535) throw new Error("invalid_port");
  return { port, autoPort: false };
}

function hostCommand({ port, autoPort }) {
  const args = ["--port", String(port)];
  if (autoPort) args.push("--auto-port");
  if (app.isPackaged) {
    return [path.join(path.dirname(process.execPath), "wavegen-tool-webui-host.exe"), ...args];
  }
  const repo = path.dirname(__dirname);
  const python = process.env.WAVEGEN_DESKTOP_PYTHON || path.join(repo, ".venv",
    process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  return [python, "-m", "wavegen_tool_webui.host", ...args];
}

function finish() {
  closing = true;
  for (const window of BrowserWindow.getAllWindows()) window.destroy();
  tray?.destroy();
  if (abnormalExit) app.exit(1);
  else app.quit();
}

function menuItems() {
  return [
    { label: "Reopen Wavegen Tool", click: () => void reopen() },
    { label: "Return to controls", click: returnToControls },
    { type: "separator" },
    { label: "Quit / Retry shutdown", click: () => void closeHost("quit") },
  ];
}

function ensureTray() {
  if (process.platform !== "win32" || tray || !fs.existsSync(icon)) return;
  tray = new Tray(icon);
  tray.setToolTip(title);
  tray.setContextMenu(Menu.buildFromTemplate(menuItems()));
  tray.on("double-click", () => void reopen());
}

function inform(message, detail) {
  const options = { type: "warning", title, message, detail };
  return mainWindow && !mainWindow.isDestroyed()
    ? dialog.showMessageBox(mainWindow, options) : dialog.showMessageBox(options);
}

function harden(window, isHelp) {
  const contents = window.webContents;
  const allow = url => hostAvailable && allowedURL(url, host.origin) &&
    (isHelp ? /^(\/static\/help\/(?:webui|supported-models)(?:\.zh-TW)?\.html)$/.test(new URL(url).pathname)
      : new URL(url).pathname === "/");
  function guard(event, url) {
    if (!allow(event.url ?? url)) event.preventDefault();
  }
  contents.on("will-frame-navigate", guard);
  contents.on("will-navigate", guard);
  contents.on("will-redirect", guard);
  contents.on("will-attach-webview", event => event.preventDefault());
  contents.setWindowOpenHandler(({ url }) => {
    if (!isHelp && hostAvailable && allowedURL(url, host.origin) &&
        /^\/static\/help\/(?:webui|supported-models)(?:\.zh-TW)?\.html$/.test(new URL(url).pathname)) {
      void openHelp(url);
    }
    return { action: "deny" };
  });
  window.on("page-title-updated", event => event.preventDefault());
}

function newWindow(options) {
  return new BrowserWindow({
    title, icon, show: false, ...options,
    webPreferences: {
      session: browserSession, nodeIntegration: false, contextIsolation: true,
      sandbox: true, webSecurity: true, devTools: !app.isPackaged,
    },
  });
}

async function openHelp(url) {
  if (closing || !hostAvailable) return;
  if (helpNavigation && !helpNavigation.window.isDestroyed()) {
    helpNavigation.window.focus();
  } else {
    const window = newWindow({ width: 920, height: 760, title: "Wavegen Tool Help" });
    const navigation = helpNavigation = { window, pending: undefined, loading: false };
    harden(window, true);
    window.removeMenu();
    window.on("closed", () => {
      if (helpNavigation === navigation) helpNavigation = undefined;
    });
  }
  const navigation = helpNavigation;
  const { window } = navigation;
  navigation.pending = url;
  if (navigation.loading) return;

  // Electron cancellation events can reject more than one overlapping
  // loadURL promise. Serialize navigation and keep only the latest request.
  navigation.loading = true;
  try {
    while (!closing && hostAvailable && !window.isDestroyed() && navigation.pending !== undefined) {
      const next = navigation.pending;
      navigation.pending = undefined;
      try {
        await window.loadURL(next);
      } catch {
        if (closing || window.isDestroyed()) return;
        if (navigation.pending !== undefined) continue;
        window.destroy();
        return;
      }
      if (closing || !hostAvailable || window.isDestroyed()) return;
      // A successful load also satisfies an identical queued request.
      if (navigation.pending === next) navigation.pending = undefined;
      if (navigation.pending === undefined) window.show();
    }
  } finally {
    navigation.loading = false;
  }
}

async function openWindow(signal) {
  const window = mainWindow = newWindow({ width: 1200, height: 840, minWidth: 640, minHeight: 480 });
  harden(window, false);
  window.on("close", event => {
    if (closing) return;
    event.preventDefault();
    void closeHost("quit");
  });
  window.webContents.on("render-process-gone", () => {
    if (closing || window.isDestroyed()) return;
    ensureTray();
    window.destroy();
    if (opening) {
      opening.controller.abort(new Error("The Wavegen renderer stopped during startup."));
    } else if (!working) {
      void recoverWindow("The Wavegen window closed unexpectedly.").catch(() => {});
    }
    // An in-flight shutdown owns recovery: it will either report failure,
    // exit safely, or restore the window after a confirmed resume.
  });
  window.on("closed", () => {
    if (mainWindow === window) mainWindow = undefined;
  });
  let abort;
  const cancelled = new Promise((_, reject) => {
    abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    if (signal.aborted) abort();
  });
  async function load() {
    signal.throwIfAborted();
    await window.loadURL(host.origin);
    while (!window.isDestroyed()) {
      signal.throwIfAborted();
      const loaded = window.webContents.getURL();
      if (!allowedURL(loaded, host.origin) || new URL(loaded).pathname !== "/") {
        throw new Error("The Wavegen WebUI did not load.");
      }
      // Static HTML is not readiness. The existing browser script publishes
      // this marker only after its initial same-Host observation succeeds.
      const ready = await window.webContents.executeJavaScript(
        "({hostId: document.documentElement.dataset.wavegenReadyHost, " +
        "version: document.getElementById('version')?.textContent})"
      );
      signal.throwIfAborted();
      if (ready?.hostId === host.identity.host_id && ready.version === version) return;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error("The Wavegen window closed during startup.");
  }
  try {
    await Promise.race([load(), cancelled]);
    signal.throwIfAborted();
    if (window.isDestroyed() || !hostAvailable) {
      throw new Error("The Wavegen Host or window is unavailable.");
    }
    window.show();
  } catch (error) {
    ensureTray();
    if (!window.isDestroyed()) window.destroy();
    throw error;
  } finally {
    signal.removeEventListener("abort", abort);
  }
}

async function returnToControls() {
  if (verified && (!hostAvailable || host.finished)) {
    await reopen();
    return;
  }
  await closeHost("resume");
}

async function recoverWindow(message) {
  if (closing) return;
  if (!hostAvailable || host.finished) {
    const result = await dialog.showMessageBox({
      type: "warning", title, message: "The local Wavegen Host stopped unexpectedly.",
      detail: "Check any instrument that was in use, then close and restart Wavegen Tool.",
      buttons: ["Close Wavegen Tool", "Keep application"], defaultId: 1, cancelId: 1,
    });
    if (result.response === 0) await closeHost("quit");
    return;
  }
  const result = await dialog.showMessageBox({
    type: "warning", title, message,
    detail: "The local Host is still owned by Wavegen Tool.",
    buttons: ["Reopen window", "Quit safely"], defaultId: 0, cancelId: 1,
  });
  if (result.response === 0) await reopen();
  else await closeHost("quit");
}

async function reopen() {
  if (closing || working || !verified) return;
  if (!hostAvailable || host.finished) {
    await recoverWindow("The Wavegen window could not be reopened.");
    return;
  }
  // Reopening is not reconciliation of a private shutdown or resume request.
  // Keep the original request pending until an explicit recovery action.
  if (host.pending) {
    working = true;
    try {
      ensureTray();
      await inform("The local Host has an unconfirmed control request.",
        "Use Return to controls or Quit / Retry shutdown to check the original request before reopening.").catch(() => {});
    } finally {
      working = false;
    }
    return;
  }
  working = true;
  const attempt = opening = { controller: new AbortController(), quit: false };
  const { signal } = attempt.controller;
  const timer = setTimeout(() => {
    attempt.controller.abort(new Error("The Wavegen window startup timed out."));
  }, WINDOW_STARTUP_MS);
  let failed = false;
  try {
    await host.verify();
    signal.throwIfAborted();
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.focus();
    else await openWindow(signal);
    signal.throwIfAborted();
  } catch {
    failed = true;
    ensureTray();
  } finally {
    clearTimeout(timer);
    opening = undefined;
    working = false;
  }
  if (attempt.quit) {
    // A Quit during loading cancels only the renderer attempt. The Host
    // still follows its normal drain, warnings, and private shutdown.
    await closeHost("quit");
  } else if (failed) {
    setImmediate(() => void recoverWindow("The Wavegen window could not be reopened.").catch(() => {}));
  }
}

async function closeHost(intent, startupFailure = false) {
  if (closing) return;
  // An explicit Quit during initial Host verification owns the shutdown
  // outcome. Verification must not later publish a window or a startup error.
  if (intent === "quit" && !verified && !startupFailure) startupQuit = true;
  if (working) {
    if (intent === "quit" && opening) {
      opening.quit = true;
      opening.controller.abort(new Error("Window startup cancelled by Quit."));
    }
    return;
  }
  // A child that failed startup identity verification may only be stopped.
  if (intent === "resume" && !verified) {
    await inform("The local Host has not been verified.",
      "Retry shutdown, then restart Wavegen Tool. Controls cannot be resumed.").catch(() => {});
    return;
  }
  if (!host || (host.finished && !host.pending)) {
    if (intent === "quit") {
      if (host && host.exitCode !== 0) abnormalExit = true;
      finish();
    }
    return;
  }
  if (host.finished && (!host.pending.stopped || host.exitCode !== 0)) {
    if (intent !== "quit") return;
    working = true;
    try {
      const result = await dialog.showMessageBox({
        type: "warning", title, message: "The local Host exited without confirming shutdown.",
        detail: "Check any instrument that was in use before closing Wavegen Tool.",
        buttons: ["Keep window", "Close Wavegen Tool"], defaultId: 0, cancelId: 0,
      });
      if (result.response === 1) {
        abnormalExit = true;
        finish();
      }
    } finally {
      working = false;
    }
    return;
  }
  working = true;
  let resumed = false;
  try {
    const command = host.pending ? "check_control" : intent === "resume" ? "resume" :
      prepared ? "shutdown" : "prepare_shutdown";
    let reply = await host.control(command);
    if (reply.event === "shutdown_ready") {
      const valid = ["live_output_unconfirmed", "simulated_output_unconfirmed"];
      if (!Array.isArray(reply.warnings) || reply.warnings.some(value => !valid.includes(value))) {
        throw new Error("The Host returned an unrecognized shutdown warning.");
      }
      // Only commit after receiving and acting on the warnings for this prepare.
      let proceed = intent === "quit";
      if (proceed && reply.warnings.length) {
        if (startupFailure) throw new Error("Output requires operator confirmation.");
        const options = {
          type: "warning", title, message: reply.warnings.includes("live_output_unconfirmed")
            ? "Instrument output is on or could not be confirmed off."
            : "Simulated output is on or could not be confirmed off.",
          detail: "Check the output before closing. Closing Wavegen Tool does not turn it off.",
          buttons: [verified ? "Return to controls" : "Keep Host", "Quit anyway"], defaultId: 0, cancelId: 0,
        };
        const result = mainWindow && !mainWindow.isDestroyed()
          ? await dialog.showMessageBox(mainWindow, options) : await dialog.showMessageBox(options);
        proceed = result.response === 1;
      }
      if (!proceed && !verified) return;
      prepared = proceed;
      reply = await host.control(proceed ? "shutdown" : "resume");
    }
    if (reply.event === "stopped") {
      finish();
    } else if (reply.event === "resumed") {
      prepared = false;
      resumed = true;
    } else {
      if (reply.command === "prepare_shutdown" || reply.event === "shutdown_incomplete") prepared = false;
      if (reply.event === "control_not_received") {
        throw new Error("The Host confirmed the request was not processed. Choose the action again.");
      }
      const reasons = {
        core_cleanup_unconfirmed: "Instrument session cleanup could not be confirmed.",
        still_stopping: "The Host is still waiting for active work to finish.",
        file_cleanup_error: "The Host could not clean up a temporary file.",
      };
      throw new Error(reasons[reply.code] ?? "The Host did not finish safely. Wait for active work and retry.");
    }
  } catch (error) {
    ensureTray();
    await inform("Wavegen Tool could not confirm safe shutdown.", error.message).catch(() => {});
  } finally {
    working = false;
  }
  // All Quit/Resume entry points share this postcondition. Releasing the
  // control lock first lets reopen verify the same Host and renderer.
  if (resumed && verified && !closing && (!mainWindow || mainWindow.isDestroyed())) {
    await reopen();
  }
}

app.setAppUserModelId("io.github.tom758258.wavegen-tool");
app.on("before-quit", event => {
  if (!closing) {
    event.preventDefault();
    void closeHost("quit");
  }
});
app.on("window-all-closed", () => {});
app.on("activate", () => void reopen());

async function startup() {
  if (closing || startupQuit) return;
  const options = launchOptions();
  host = new OwnedHost(hostCommand(options), { ...options, version });
  hostAvailable = true;
  host.once("exited", code => {
    hostAvailable = false;
    if (verified && (!host.pending?.stopped || code !== 0) && !closing) abnormalExit = true;
    if (verified && !working && !closing) {
      ensureTray();
      void inform("The local Wavegen Host stopped unexpectedly.",
        "Check any instrument that was in use, then close and reopen Wavegen Tool.");
    }
  });
  await host.startup();
  if (closing || startupQuit) return;
  verified = true;
  browserSession = session.fromPartition("wavegen-desktop");
  browserSession.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  browserSession.setPermissionCheckHandler(() => false);
  browserSession.on("will-download", (event, item, contents) => {
    // The existing workflow and sequence export buttons produce local JSON blobs.
    const url = item.getURL();
    if (contents !== mainWindow?.webContents || !url.startsWith(`blob:${host.origin}/`) ||
        item.getMimeType() !== "application/json") event.preventDefault();
  });
  browserSession.webRequest.onBeforeRequest((details, callback) => {
    const localBlob = details.url.startsWith(`blob:${host.origin}/`);
    callback({ cancel: !hostAvailable || (!localBlob && !allowedURL(details.url, host.origin)) });
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: title, submenu: menuItems() },
    { role: "editMenu" },
  ]));
  await reopen();
}

async function startupFailed(error) {
  if (closing || startupQuit) return;
  abnormalExit = true;
  const reason = {
    port_unavailable: "The local port is unavailable. Start Wavegen Tool with --port followed by an available port.",
    invalid_port: "For a fixed port, use --port followed by a number between 1 and 65535.",
  }[error.message] ?? "The local WebUI Host did not start or could not be verified.";
  await inform("Wavegen Tool could not start.", reason).catch(() => {});
  if (closing) return;
  if (!host || host.finished) finish();
  else {
    ensureTray();
    await closeHost("quit", true);
  }
}

app.whenReady().then(startup).catch(startupFailed);

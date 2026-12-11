"use strict";

const { spawn } = require("node:child_process");
const { EventEmitter, once } = require("node:events");
const http = require("node:http");

const APPLICATION = "wavegen-tool-webui";
const STARTUP_MS = 12000;
const CONTROL_MS = 15000;
const MAX_LINE_BYTES = 8192;

function get(port, path, signal, cookie) {
  return new Promise((resolve, reject) => {
    const request = http.get({
      hostname: "127.0.0.1", port, path, signal, agent: false,
      headers: cookie ? { Cookie: cookie } : {},
    }, response => {
      if (response.statusCode !== 200) {
        response.destroy();
        reject(new Error("Invalid Host response"));
        return;
      }
      // The index is only used for its headers. Bound the health payload.
      if (path === "/") {
        resolve((response.headers["set-cookie"] ?? [])
          .map(value => value.split(";", 1)[0])
          .find(value => value.startsWith(`wavegen_session_${port}=`)));
        response.destroy();
        return;
      }
      let body = "";
      response.setEncoding("utf8");
      response.on("data", chunk => {
        body += chunk;
        if (Buffer.byteLength(body) > MAX_LINE_BYTES) {
          response.destroy(new Error("Oversized Host response"));
        }
      });
      response.on("error", reject);
      response.on("end", () => {
        try {
          resolve(JSON.parse(body));
        } catch (error) {
          reject(error);
        }
      });
    });
    request.on("error", reject);
  });
}

async function verifyHealth({ port, host_id, version }, signal = AbortSignal.timeout(1000)) {
  const cookie = await get(port, "/", signal);
  if (!cookie || cookie.endsWith("=")) throw new Error("Missing Host session");
  const health = await get(port, "/api/health", signal, cookie);
  if (health?.application !== APPLICATION || health.host_id !== host_id ||
      health.version !== version || !["ready", "busy", "stopping"].includes(health.status)) {
    throw new Error("Host identity could not be verified");
  }
}

function allowedURL(value, origin) {
  try {
    const url = new URL(value);
    const authorities = origin === "http://127.0.0.1" ? [origin, origin + ":80"] : [origin];
    return url.protocol === "http:" && url.origin === origin && !url.username && !url.password &&
      authorities.some(authority => value === authority || value.startsWith(authority + "/"));
  } catch {
    return false;
  }
}

class OwnedHost extends EventEmitter {
  constructor(argv, { port, autoPort, version, controlTimeout = CONTROL_MS }) {
    super();
    this.port = port;
    this.lastPort = Math.min(65535, port + (autoPort ? 99 : 0));
    this.version = version;
    this.controlTimeout = controlTimeout;
    this.requestId = 0;
    this.pending = null;
    this.identity = null;
    this.finished = false;
    this.child = spawn(argv[0], argv.slice(1), {
      windowsHide: true,
      stdio: ["pipe", "pipe", "ignore"],
    });
    this.child.stdin.on("error", () => {
      // An error can occur after data was partially written.
    });
    this.child.stdout.on("error", () => this.emit("invalid"));
    this.child.once("error", () => this.finish(null, "spawn_failed"));
    this.child.once("close", code => this.finish(code));
    let buffered = Buffer.alloc(0);
    let discard = false;
    this.child.stdout.on("data", chunk => {
      let start = 0;
      while (start < chunk.length) {
        const end = chunk.indexOf(10, start);
        const part = chunk.subarray(start, end < 0 ? chunk.length : end);
        if (!discard && buffered.length + part.length > MAX_LINE_BYTES) {
          discard = true;
          buffered = Buffer.alloc(0);
          this.emit("invalid");
        }
        if (!discard) buffered = Buffer.concat([buffered, part]);
        if (end < 0) break;
        if (!discard) this.receive(buffered);
        buffered = Buffer.alloc(0);
        discard = false;
        start = end + 1;
      }
    });
  }

  finish(code, reason) {
    if (this.finished) return;
    this.finished = true;
    this.exitCode = code;
    this.emit("exited", code, reason);
  }

  receive(line) {
    let message;
    try {
      message = JSON.parse(line.toString("utf8"));
    } catch {
      this.emit("invalid");
      return;
    }
    if (message?.event === "ready") {
      const { application, port, version, host_id } = message;
      if (this.identity || application !== APPLICATION || version !== this.version ||
          !Number.isInteger(port) || port < this.port || port > this.lastPort ||
          typeof host_id !== "string" || !host_id) {
        this.emit("invalid");
        return;
      }
      this.identity = { port, version, host_id };
      this.emit("ready");
    } else if (message?.event === "startup_failed") {
      this.emit("startupFailed", message.code);
    } else if (message?.event === "protocol_error") {
      this.emit("invalid");
    } else if (message?.request_id === this.pending?.id && this.pending) {
      this.emit("response", message);
    }
  }

  async startup(timeout = STARTUP_MS) {
    const signal = AbortSignal.timeout(timeout);
    let failure;
    const fail = reason => {
      failure ??= reason;
      this.emit("startupResult");
    };
    const ready = () => this.emit("startupResult");
    const exited = (_code, reason) => fail(reason ?? "host_exited");
    const invalid = () => fail("host_identity");
    this.on("ready", ready);
    this.on("invalid", invalid);
    this.on("startupFailed", fail);
    this.on("exited", exited);
    try {
      await once(this, "startupResult", { signal });
      if (failure) {
        // The child normally exits immediately after a startup error.
        if (!this.identity && !this.finished && failure === "port_unavailable") {
          await once(this, "exited", { signal });
        }
        throw new Error(failure);
      }
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          await this.verify(signal);
          if (failure) throw new Error(failure);
          return this.origin;
        } catch (error) {
          if (attempt === 2 || signal.aborted || this.finished || failure) throw error;
        }
      }
    } finally {
      this.off("ready", ready);
      this.off("invalid", invalid);
      this.off("startupFailed", fail);
      this.off("exited", exited);
    }
  }

  get origin() {
    return this.identity && new URL(`http://127.0.0.1:${this.identity.port}`).origin;
  }

  async verify(signal) {
    if (this.finished || !this.identity) throw new Error("Owned Host unavailable");
    const requestDeadline = AbortSignal.timeout(1000);
    await verifyHealth(this.identity, signal ? AbortSignal.any([signal, requestDeadline]) : requestDeadline);
    if (this.finished) throw new Error("Owned Host exited");
  }

  async control(command) {
    if (!this.pending && command === "check_control") throw new Error("No pending request");
    if (this.pending && command !== "check_control") throw new Error("Host response still unconfirmed");
    const pending = this.pending ??= { command, id: ++this.requestId };
    const { id } = pending;
    const terminal = {
      prepare_shutdown: "shutdown_ready", resume: "resumed", shutdown: "stopped",
    }[pending.command];
    return new Promise((resolve, reject) => {
      const finish = (error, reply) => {
        clearTimeout(timer);
        this.off("response", onResponse);
        this.off("exited", onExit);
        if (error) reject(error);
        else resolve({ command: pending.command, ...reply });
      };
      const onExit = code => {
        if (pending.stopped && code === 0) {
          this.pending = null;
          finish(null, { event: "stopped" });
        } else {
          finish(new Error("Host exit could not be confirmed"));
        }
      };
      const onResponse = reply => {
        if (![terminal, "shutdown_incomplete", "control_not_received", "control_unknown"].includes(reply.event)) return;
        if (pending.stopped) return;
        if (reply.event === "control_unknown") {
          finish(new Error("Host response still unconfirmed"));
        } else if (reply.event === "stopped") {
          pending.stopped = true;
        } else {
          this.pending = null;
          finish(null, reply);
        }
      };
      const timer = setTimeout(() => finish(new Error("Host response timed out")), this.controlTimeout);
      this.on("response", onResponse);
      this.on("exited", onExit);
      if (this.finished) {
        onExit(this.exitCode);
      } else if (!pending.stopped) {
        this.child.stdin.write(JSON.stringify({ command, request_id: id }) + "\n", error => {
          if (error) finish(error);
        });
      }
    });
  }
}

module.exports = { OwnedHost, allowedURL, verifyHealth };

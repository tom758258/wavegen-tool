const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const appSource = fs.readFileSync(
  path.join(__dirname, "../../src/wavegen_tool_webui/static/app.js"), "utf8"
);

function browser({ job = null, complete = null, activeJob = job, detailFailures = 0,
  selection = {}, draftField = false } = {}) {
  const elements = new Map();
  const requests = [];
  const sources = [];
  const context = {
    mode: "simulate", backend: "system", resource: "", expected_model: null,
    planning_model: "keysight-33521b", detected_model: null, authorized: false,
    revision: 1, readback: {}, active_job: activeJob, ...selection,
  };

  let currentJobs = job ? [job] : [];
  const peer = new Map();
  const posted = [];
  const field = { name: "frequency_hz", value: "1000", defaultValue: "1000" };
  function element() {
    return {
      value: "", textContent: "", children: [], listeners: new Map(), dataset: {},
      replaceChildren(...children) {
        this.children = children;
        if (children[0]?.value !== undefined) this.value = children[0].value;
      },
      append(...children) { this.children.push(...children); },
      addEventListener(name, callback) { this.listeners.set(name, callback); },
      setAttribute() {},
      querySelectorAll() { return []; },
    };
  }
  const document = {
    getElementById(id) {
      if (!elements.has(id)) {
        const next = element();
        if (id === "sine-form" && draftField) next.querySelectorAll = () => [field];
        elements.set(id, next);
      }
      return elements.get(id);
    },
    createElement: element,
    querySelectorAll: () => [],
    documentElement: { dataset: {} },
  };
  class Option {
    constructor(label, value) { this.label = label; this.value = value; }
  }
  class EventSource {
    constructor(url) {
      this.url = url;
      this.listeners = new Map();
      this.closed = false;
      sources.push(this);
    }
    addEventListener(name, callback) { this.listeners.set(name, callback); }
    close() { this.closed = true; }
    emit(name, data) { this.listeners.get(name)({ data: JSON.stringify(data) }); }
  }
  const localStorage = { getItem: () => null, setItem() {} };
  const window = { addEventListener: (name, fn) => peer.set(name, fn) };
  class BroadcastChannel {
    addEventListener(name, fn) { peer.set(name, fn); }
    postMessage(message) { posted.push(message); }
  }
  async function fetch(url, options = {}) {
    requests.push({ url, method: options.method ?? "GET", body: options.body });
    let payload;
    if (url === "/api/health") payload = { version: "fixture" };
    else if (url === "/api/models") payload = [{
      model_id: "keysight-33521b", display_name: "33521B",
      capabilities: { channel_count: 1 },
    }];
    else if (url === "/api/jobs") payload = currentJobs;
    else if (url === "/api/context" && options.method === "POST") {
      const selection = JSON.parse(options.body);
      Object.assign(context, selection, { revision: context.revision + 1,
        detected_model: null, authorized: false, readback: {} });
      payload = { ...context };
    }
    else if (url === "/api/context") payload = { ...context };
    else if (url === "/api/jobs/" + job?.job_id) {
      if (detailFailures > 0) {
        detailFailures--;
        throw new Error("Fixture detail disconnect");
      }
      payload = complete ?? job;
    }
    else throw new Error("Unexpected request: " + url);
    return { ok: true, json: async () => payload };
  }
  // Execute the actual browser entry script, with only browser/HTTP primitives stubbed.
  const inspect = new Function("document", "localStorage", "Option", "EventSource", "fetch",
    "window", "BroadcastChannel", appSource + "\nreturn () => ({ draftCount: drafts.size });")(
    document, localStorage, Option, EventSource, fetch, window, BroadcastChannel
  );
  return {
    get: id => document.getElementById(id),
    document, context, requests, sources, peer, posted, field, inspect,
    setJobs: jobs => { currentJobs = jobs; },
  };
}

async function settled() {
  // The fixture resolves every HTTP request immediately; drain the microtask chain.
  for (let i = 0; i < 60; i++) await Promise.resolve();
}

test("active job subscription, terminal snapshot and duplicate delivery", async () => {
  const job = {
    job_id: "fixture-job", action: "configure-sine", mode: "simulate",
    context_revision: 1, status: "running", revision: 2, cancellable: false,
  };
  const complete = {
    ...job, status: "finished", revision: 3, result: { executed: true },
  };
  const ui = browser({ job, complete });
  await settled();
  assert.equal(ui.sources.length, 1);
  const stream = ui.sources[0];
  assert.equal(stream.url, "/api/events?job_id=fixture-job");
  assert.equal(ui.get("apply").disabled, true);
  ui.context.active_job = null;
  const { result, ...snapshot } = complete;
  ui.setJobs([snapshot]);
  stream.emit("finished", snapshot);
  stream.emit("finished", snapshot);
  await settled();
  assert.equal(stream.closed, true);
  assert.equal(ui.get("history").children.length, 1);
  assert.deepEqual(JSON.parse(ui.get("result").textContent), { executed: true });
  assert.equal(ui.get("apply").disabled, false);
  assert.equal(ui.requests.filter(r => r.url === "/api/jobs/fixture-job").length, 1);
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

test("language, theme and device options do not submit jobs or reopen SSE", async () => {
  const ui = browser();
  await settled();
  const initialRequests = ui.requests.length;
  assert.equal(ui.get("apply").disabled, false);
  ui.get("language").value = "zh-TW";
  ui.get("language").listeners.get("change")();
  ui.get("theme").value = "dark";
  ui.get("theme").listeners.get("change")();
  ui.get("device-options").listeners.get("click")();
  await settled();
  assert.equal(ui.document.documentElement.lang, "zh-TW");
  assert.equal(ui.document.documentElement.dataset.theme, "dark");
  assert.equal(ui.requests.length, initialRequests);
  assert.equal(ui.sources.length, 0);
  assert.equal(ui.get("apply").disabled, false);
});

const running = {
  job_id: "fixture-job", action: "configure-sine", mode: "simulate",
  context_revision: 1, status: "running", revision: 2, cancellable: false,
};
const finished = { ...running, status: "finished", revision: 3 };
const completed = { ...finished, result: { executed: true } };

test("terminal detail recovery retains history and never resubmits", async () => {
  for (const detailFailures of [1, 2]) {
    const ui = browser({ job: running, complete: completed, detailFailures });
    await settled();
    ui.context.active_job = null;
    ui.setJobs([finished]);
    const source = ui.sources[0];
    source.emit("finished", finished);
    await settled();
    assert.equal(ui.get("history").children.length, 1);
    assert.equal(source.closed, true);
    assert.equal(ui.requests.filter(r => r.url === "/api/jobs/fixture-job").length, 2);
    if (detailFailures === 2) {
      ui.get("history").children[0].children[0].listeners.get("click")();
      await settled();
    }
    assert.deepEqual(JSON.parse(ui.get("result").textContent), { executed: true });
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("same revision reconnect and completion during initialization", async () => {
  const ui = browser({ job: running, detailFailures: 1 });
  await settled();
  const source = ui.sources[0];
  await source.onerror();
  assert.equal(ui.get("job-status").textContent, "Reconnecting");
  source.onopen();
  source.emit("started", running);
  await settled();
  assert.equal(ui.get("job-status").textContent, "Running");
  const raced = browser({ job: running, complete: completed, activeJob: null });
  await settled();
  assert.equal(raced.get("history").children.length, 1);
  assert.equal(raced.sources.length, 0);
  assert.ok(raced.requests.every(r => r.method === "GET"));
});

test("peer completion reconciles readback and history without instrument requests", async () => {
  const readback = frequency_hz => ({
    "1:basic": { state: "available", data: { function: "SIN", frequency_hz, output_state: "off" } },
  });
  const ui = browser({ selection: { readback: readback(1000) } });
  await settled();
  assert.ok(ui.get("readback").children[0].textContent.includes("1000 Hz"));
  ui.context.readback = readback(5000);
  ui.setJobs([finished]);
  ui.peer.get("message")();
  assert.ok(ui.get("readback").children[0].textContent.includes("Stale"));
  await settled();
  assert.ok(ui.get("readback").children[0].textContent.includes("5000 Hz"));
  assert.ok(!ui.get("readback").children[0].textContent.includes("Stale"));
  assert.equal(ui.get("history").children.length, 1);
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

test("explicit clear revokes selected resource without identify or scan", async () => {
  const ui = browser({ selection: { mode: "live", resource: "TCPIP::fixture::INSTR",
    detected_model: "keysight-33521b", authorized: true } });
  await settled();
  ui.get("resource").value = "";
  ui.get("resource").listeners.get("input")();
  assert.equal(ui.get("clear-resource").disabled, false);
  ui.get("clear-resource").listeners.get("click")();
  await settled();
  assert.equal(ui.context.resource, "");
  assert.equal(ui.context.authorized, false);
  assert.equal(ui.get("apply").disabled, true);
  assert.deepEqual(ui.requests.filter(r => r.method === "POST").map(r => r.url), ["/api/context"]);
});

test("draft retention bounded while current draft survives peer refresh", async () => {
  const ui = browser({ draftField: true, selection: { mode: "live" } });
  await settled();
  for (let i = 0; i < 100; i++) {
    ui.context.resource = "fixture-" + i;
    ui.context.revision++;
    ui.peer.get("message")();
    await settled();
    ui.field.value = String(i);
    ui.get("sine-form").listeners.get("input")();
  }
  assert.ok(ui.inspect().draftCount <= 64);
  ui.peer.get("focus")();
  await settled();
  assert.equal(ui.field.value, "99");
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

test("focus reconciliation recovers a terminal snapshot while SSE is disconnected", async () => {
  const ui = browser({ job: running, complete: completed, detailFailures: 1 });
  await settled();
  const source = ui.sources[0];
  await source.onerror();
  ui.context.active_job = null;
  ui.setJobs([finished]);
  ui.peer.get("focus")();
  await settled();
  assert.equal(source.closed, true);
  assert.equal(ui.get("history").children.length, 1);
  assert.deepEqual(JSON.parse(ui.get("result").textContent), { executed: true });
  assert.equal(ui.get("apply").disabled, false);
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const appSource = fs.readFileSync(
  path.join(__dirname, "../../src/wavegen_tool_webui/static/app.js"), "utf8"
);

function browser({ job = null, complete = null } = {}) {
  const elements = new Map();
  const requests = [];
  const sources = [];
  const context = {
    mode: "simulate", backend: "system", resource: "", expected_model: null,
    planning_model: "keysight-33521b", detected_model: null, authorized: false,
    revision: 1, readback: {}, active_job: job,
  };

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
      if (!elements.has(id)) elements.set(id, element());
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
  async function fetch(url, options = {}) {
    requests.push({ url, method: options.method ?? "GET" });
    let payload;
    if (url === "/api/health") payload = { version: "fixture" };
    else if (url === "/api/models") payload = [{
      model_id: "keysight-33521b", display_name: "33521B",
      capabilities: { channel_count: 1 },
    }];
    else if (url === "/api/jobs") payload = job ? [job] : [];
    else if (url === "/api/context") payload = { ...context };
    else if (complete && url === "/api/jobs/" + complete.job_id) payload = complete;
    else throw new Error("Unexpected request: " + url);
    return { ok: true, json: async () => payload };
  }
  // Execute the actual browser entry script, with only browser/HTTP primitives stubbed.
  new Function("document", "localStorage", "Option", "EventSource", "fetch", appSource)(
    document, localStorage, Option, EventSource, fetch
  );
  return {
    get: id => document.getElementById(id),
    document, context, requests, sources,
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
  stream.emit("finished", complete);
  stream.emit("finished", complete);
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

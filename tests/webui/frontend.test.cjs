const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const staticSource = name => fs.readFileSync(
  path.join(__dirname, "../../src/wavegen_tool_webui/static/", name), "utf8"
);
const editorSource = staticSource("editor.js").replace("export {SettingsEditor};", "");
const previewSource = staticSource("preview.js").replace("export {WavegenPreview};", "");
const workflowSource = staticSource("workflows.js").replace(/^import .*;\r?\n/gm, "").replace("export {WorkflowEditor};", "");
const appSource = editorSource + "\n" + previewSource + "\n" + workflowSource + "\n"
  + staticSource("app.js").replace(/^import .*;\r?\n/gm, "");
const editorApi = new Function(editorSource + "\nreturn SettingsEditor;")();
const previewApi = new Function(previewSource + "\nreturn WavegenPreview;")();

function browser({ job = null, complete = null, activeJob = job, detailFailures = 0,
  selection = {}, draftField = false, lostPath = null, fastTerminal = false,
  failRecovery = false, rejectMutation = false, lostResponse = "network", peerJob = false,
  loseFence = false, clipboardError = false, stagedFile = null, rejectReason = null,
  rejectCsvName = null, stagedSequence = null, contextWarning = null,
  rejectCode = "invalid_request", dualModelMetadata = {}, confirmGroupOn = () => false,
  fileGate = null, rejectSequenceName = null, simulateFocusLoss = false, nativeDisabledFocus = false, workflowReview = null,
  rejectDetails = null, workflowDiscardBusy = false, loseWorkflowCsv = false,
  invalidDiscardTokens = [], initialRead = null, acceptReads = false,
  originStorage = new Map(), cookies = new Map(), desktop = false, userAgent = "Chromium", acceptJobs = false } = {}) {
  const elements = new Map();
  const requests = [];
  const sources = [];
  const clipboardWrites = [];
  const downloads = [];
  class Blob {
    constructor(parts) {
      this.text = parts.join("");
      this.size = encodeURIComponent(this.text).replace(/%[0-9A-F]{2}/g,"x").length;
    }
  }
  const URL = {createObjectURL: blob => {downloads.push(blob.text);return "blob:fixture";}, revokeObjectURL() {}};
  const navigator = { userAgent, clipboard: { async writeText(value) {
    if (clipboardError) throw new Error("Fixture clipboard unavailable");
    clipboardWrites.push(value);
  } } };
  const context = {
    mode: "simulate", backend: "system", resource: "", expected_model: null,
    planning_model: "keysight-33521b", detected_model: null, authorized: false,
    host_id: "fixture-host", mutation_epoch: 0, revision: 1, readback: {}, active_job: activeJob, ...selection,
  };

  let currentJobs = job ? [job] : [];
  let readCounter = 0;
  let beforeObservation = null;
  let afterObservation = null;
  let detailMissing = false;
  let responseLost = false;
  let lateEpoch = null;
  let fenceLost = false;
  let heldDetail = null;
  let heldRead = initialRead;
  const jobDetails = new Map();
  const peer = new Map();
  const posted = [];
  function element() {
    const node = {
      value: "", children: [], listeners: new Map(), dataset: {}, attributes: {},
      style: {setProperty() {}},
      get textContent() { return (this._text ?? "") + this.children.map(child => child.textContent ?? "").join(""); },
      set textContent(value) { this._text = String(value); this.children = []; },
      contains(target) {
        const contains = child => child === target || child.children?.some(contains);
        return Boolean(contains(this));
      },
      replaceChildren(...children) {
        if (simulateFocusLoss && ["workspace-info","workspace-extra-actions","workspace-read-actions","latest-result","editor-fields","readback","basic-channels"].includes(this.id)
            && this.children.some(child => child.contains?.(document.activeElement))) {
          document.activeElement = document.body;
        }
        this._text = "";
        this.children = children;
        if (children[0]?.value !== undefined) this.value = children[0].value;
      },
      append(...children) { this.children.push(...children); },
      addEventListener(name, callback) { this.listeners.set(name, callback); },
      setAttribute(name, value) { this.attributes[name] = value; },
      focus() {
        if (!simulateFocusLoss || !this.disabled) document.activeElement = this;
      },
      click() {},
      scrollIntoView() { this.scrolledIntoView = true; },
      querySelectorAll() { return []; },
    };
    if (nativeDisabledFocus) {
      let disabled=false;
      Object.defineProperty(node,"disabled",{
        get(){return disabled;},
        set(value){
          disabled=Boolean(value);
          if (disabled && document.activeElement===node) document.activeElement=document.body;
        },
      });
    }
    let id;
    Object.defineProperty(node, "id", {
      get() { return id; },
      set(value) { id = value; elements.set(value, node); },
    });
    return node;
  }
  const document = {
    listeners: new Map(),
    get cookie() { return [...cookies.values()].join("; "); },
    set cookie(value) {
      const entry = value.split(";", 1)[0];
      cookies.set(entry.split("=", 1)[0], entry);
    },
    addEventListener(name, callback) { this.listeners.set(name, callback); },
    body: {},
    getElementById(id) {
      if (["stage4-sequence-total","phase-readback"].includes(id) && !elements.has(id)) return null;
      if (!elements.has(id)) {
        const next = element();
        if (id === "max-reads") next.value = "20";
        next.id = id;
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
    static CLOSED = 2;
    constructor(url) {
      this.url = url;
      this.listeners = new Map();
      this.closed = false;
      this.readyState = 0;
      sources.push(this);
    }
    addEventListener(name, callback) { this.listeners.set(name, callback); }
    close() { this.closed = true; this.readyState = EventSource.CLOSED; }
    emit(name, data) { this.listeners.get(name)({ data: JSON.stringify(data) }); }
  }
  const localStorage = { getItem: key => originStorage.get(key),
    setItem: (key, value) => originStorage.set(key, value) };
  const openedPages = [];
  let admissionTick;
  const readTimeouts = new Map();
  const window = { wavegenDesktop: desktop || undefined,
    addEventListener: (name, fn) => peer.set(name, fn), confirm: confirmGroupOn,
    open: (...args) => openedPages.push(args), setInterval: callback => { admissionTick = callback; },
    AbortController: class {
      constructor() { this.signal = {aborted: false}; }
      abort() { this.signal.aborted = true; }
    },
    setTimeout: (callback, delay) => { readTimeouts.set(callback, delay); return callback; },
    clearTimeout: callback => { readTimeouts.delete(callback); },
  };
  class BroadcastChannel {
    addEventListener(name, fn) { peer.set(name, fn); }
    postMessage(message) { posted.push(message); }
  }
  async function heldReply(url, payload) {
    if (heldRead?.url === url) {
      const gate = heldRead;
      heldRead = null;
      if (gate.body) return {ok: true, json: async () => {
        await gate.promise;
        return payload;
      }};
      await gate.promise;
    }
    return {ok: true, json: async () => payload};
  }
  async function fetch(url, options = {}) {
    requests.push({ url, method: options.method ?? "GET", body: options.body });
    let payload;
    const header = options.headers?.["X-Wavegen-Host"];
    if (header && header !== context.host_id) {
      return { ok: false, status: 409, json: async () => ({ error: { code: "stale_host" } }) };
    }
    const epoch = Number(options.headers?.["X-Wavegen-Mutation-Epoch"]);
    if (url === "/api/reconcile" && options.method === "POST") {
      if (epoch === context.mutation_epoch) context.mutation_epoch++;
      if (loseFence && !fenceLost) {
        fenceLost = true;
        throw new Error("Fixture lost fence response");
      }
      return heldReply(url, { host_id: context.host_id, mutation_epoch: context.mutation_epoch });
    }
    if (options.method === "POST" && epoch !== context.mutation_epoch) {
      return { ok: false, status: 409, json: async () => ({ error: { code: "stale_mutation" } }) };
    }
    if (responseLost && failRecovery && options.method !== "POST"
      && url === "/api/observation") throw new Error("Fixture recovery unavailable");
    if (url === lostPath && options.method === "POST") {
      if (rejectMutation) return { ok: false, status: 422, json: async () => ({
        error: { code: rejectCode, ...(rejectReason ? {reason: rejectReason} : {}),
          ...(rejectDetails ? {details: rejectDetails} : {}) }
      }) };
      const body = JSON.parse(options.body);
      if (lostResponse === "delayed") {
        lateEpoch = epoch;
        throw new Error("Fixture loss before admission");
      }
      if (url === "/api/jobs") {
        const accepted = { job_id: peerJob ? "peer-job" : "lost-response", action: body.action, mode: context.mode,
          context_revision: context.revision, channel: body.arguments?.channel ?? null,
          status: fastTerminal ? "finished" : "running",
          revision: fastTerminal ? 3 : 2, cancellable: body.action === "read-status" && !fastTerminal };
        context.active_job = fastTerminal ? null : accepted;
        currentJobs = [accepted];
        jobDetails.set("/api/jobs/" + accepted.job_id, { ...accepted, result: { executed: true } });
      } else if (url === "/api/context") {
        Object.assign(context, body, { revision: context.revision + 1, detected_model: null,
          authorized: false, readback: {} });
      } else if (url === "/api/authorization") {
        context.authorized = body.authorized;
        context.revision++;
      } else if (url.endsWith("/cancel")) {
        context.active_job = { ...context.active_job, status: "cancel_requested", revision: 3, cancellable: false };
        currentJobs = [context.active_job];
      }
      responseLost = true;
      if (lostResponse === "held") {
        const accepted = url === "/api/jobs" || url.endsWith("/cancel")
          ? currentJobs[0] : {...context};
        return heldReply(url, accepted);
      }
      if (lostResponse === "json") return { ok: true, status: 202, json: async () => { throw new Error("Fixture malformed JSON"); } };
      if (lostResponse === "shape") return { ok: true, status: 202, json: async () => ({}) };
      if (lostResponse === "server") return { ok: false, status: 503, json: async () => ({ error: { code: "internal_error" } }) };
      throw new Error("Fixture lost mutation response");
    }
    if (url === "/api/health") payload = { version: "fixture", host_id: context.host_id,
      mutation_epoch: context.mutation_epoch };
    else if (url === "/api/models") payload = [{
      model_id: "keysight-33521b", display_name: "33521B", product_live: true,
      product_live_connections: {system:["usb","tcpip"],"@py":["tcpip"]},
      capabilities: { channel_count: 1, max_arbitrary_sample_rate_hz: 250e6 },
      software_sequence_actions: ["configure-sine", "configure-square", "configure-pulse", "configure-arbitrary",
        "configure-arbitrary-sequence", "upload-arbitrary", "read-errors", "wait", "output", "status", "trigger"],
      settings_metadata: {limits: {am_depth_percent: [0, 100]}},
    }, { model_id: "keysight-33512b", display_name: "33512B", product_live: true,
      product_live_connections: {system:["usb","tcpip"],"@py":[]},
      capabilities: { channel_count: 2, max_arbitrary_sample_rate_hz: 160e6 },
      software_sequence_actions: ["configure-sine", "configure-square", "configure-pulse", "configure-arbitrary",
        "configure-arbitrary-sequence", "upload-arbitrary", "read-errors", "wait", "output", "status", "trigger"],
      settings_metadata: {limits:{frequency_hz:[1e-6,20e6],ramp_triangle_max_frequency_hz:200e3,voltage_by_load:{
        "50":{amplitude_vpp:[.001,10],peak_limit_v:5},
        "high-z":{amplitude_vpp:[.001,20],peak_limit_v:10},
      }},modulation_sources: {configurable_by_channel: {
        "1": ["internal", "ch2"], "2": ["internal", "ch1"],
      }}, ...dualModelMetadata} }];
    else if (url === "/api/observation") {
      if (beforeObservation) {
        const callback = beforeObservation;
        beforeObservation = null;
        callback();
      }
      const currentScan = context.mode === "live" ? currentJobs.find(item =>
        item.action === "scan" && item.context_revision === context.revision) : null;
      payload = { context: { ...context }, jobs: currentJobs.slice(),
        scan_job_id: currentScan?.job_id ?? null };
      if (afterObservation) {
        const callback = afterObservation;
        afterObservation = null;
        callback();
      }
    }
    else if (url.startsWith("/api/arbitrary/files/workflow-csv/") && stagedFile) {
      if (options.body?.name === rejectCsvName)
        return {ok:false,status:422,json:async()=>({error:{code:"waveform_parameter_error",reason:"csv_number"}})};
      if(loseWorkflowCsv){loseWorkflowCsv=false;throw new Error("Fixture lost accepted CSV response");}
      payload = stagedFile;
    }
    else if (url === "/api/arbitrary/discard" && options.method === "POST") {
      if (invalidDiscardTokens.includes(JSON.parse(options.body).file_token))
        return {ok:false,status:400,json:async()=>({error:{code:"invalid_file_token"}})};
      if (workflowDiscardBusy) {
        workflowDiscardBusy=false;
        return {ok:false,status:409,json:async()=>({error:{code:"busy"}})};
      }
      payload = {host_id:context.host_id,revision:context.revision,mutation_epoch:context.mutation_epoch};
    }
    else if ((url.startsWith("/api/arbitrary/files/csv/") && stagedFile)
      || (url.startsWith("/api/arbitrary/files/sequence/") && stagedSequence)) {
      if (fileGate) await fileGate;
      // As in file receipt, check admission again after the delayed bytes.
      const conflict = epoch !== context.mutation_epoch ? "stale_mutation"
        : context.active_job ? "busy"
        : Number(url.split("revision=")[1]) !== context.revision ? "stale_context" : null;
      if (conflict) return {ok:false,status:409,json:async()=>({error:{code:conflict}})};
      const csv = url.includes("/csv/");
      if (options.body?.name === (csv ? rejectCsvName : rejectSequenceName))
        return {ok:false,status:422,json:async()=>({error:{code:"waveform_parameter_error",
          ...(csv ? {reason:"csv_number"} : {})}})};
      payload = csv ? stagedFile : {document:stagedSequence};
    }
    else if (url === "/api/workflows/import") payload = {
      host_id: context.host_id, revision: context.revision, mutation_epoch: context.mutation_epoch,
      document: JSON.parse(JSON.parse(options.body).text),
    };
    else if (url === "/api/workflows/review" && workflowReview) {
      const bindings = JSON.parse(options.body).arguments.file_bindings ?? {};
      if (Object.values(bindings).some(token => invalidDiscardTokens.includes(token)))
        return {ok:false,status:400,json:async()=>({error:{code:"invalid_file_token"}})};
      payload = {host_id: context.host_id, revision: context.revision, mutation_epoch: context.mutation_epoch,
        review: workflowReview};
    }
    else if (url === "/api/jobs" && options.method === "POST" && acceptReads) {
      const body = JSON.parse(options.body);
      assert.ok(["read-settings","readback-sync","readback-output","status"].includes(body.action));
      const accepted = {job_id:"read-"+(++readCounter),action:body.action,channel:body.arguments?.channel ?? null,
        mode:context.mode,model_id:context.planning_model,context_revision:context.revision,status:"running",
        revision:1,sequence:readCounter,created_at:"2026-12-04T00:00:00.000001Z",cancellable:true};
      context.active_job=accepted;
      currentJobs=[accepted,...currentJobs]; payload=accepted;
    }
    else if (url === "/api/authorization" && options.method === "POST") {
      context.authorized = JSON.parse(options.body).authorized;
      context.revision++;
      payload = { ...context };
    }
    else if (url === "/api/jobs" && options.method === "POST" && acceptJobs) {
      const body = JSON.parse(options.body);
      const accepted = {job_id:"accepted-"+(++readCounter),action:body.action,
        channel:body.arguments?.channel ?? null,mode:context.mode,
        context_revision:context.revision,sequence:readCounter,status:"running",revision:1,cancellable:false};
      context.active_job=accepted;
      currentJobs=[accepted,...currentJobs]; payload=accepted;
    }
    else if (url === "/api/jobs") payload = currentJobs;
    else if (url === "/api/context" && options.method === "POST") {
      const selection = JSON.parse(options.body);
      Object.assign(context, selection, { revision: context.revision + 1,
        detected_model: null, authorized: false, readback: {} });
      payload = { ...context, ...(contextWarning ? {warning:{code:contextWarning}} : {}) };
    }
    else if (url === "/api/context") payload = { ...context };
    else if (jobDetails.has(url)) {
      payload = jobDetails.get(url);
      if (payload === null) return { ok: false, status: 404, json: async () => ({ error: { code: "job_not_found" } }) };
    }
    else if (url === "/api/jobs/" + job?.job_id) {
      if (detailFailures > 0) {
        detailFailures--;
        throw new Error("Fixture detail disconnect");
      }
      if (detailMissing) return { ok: false, status: 404, json: async () => ({ error: { code: "job_not_found" } }) };
      payload = complete ?? job;
    }
    else throw new Error("Unexpected request: " + url);
    if (Array.isArray(payload?.result?.resources)) {
      const resources = payload.result.resources;
      payload = { ...payload, scan_resources: resources, result: { resource_count: resources.length } };
    }
    if (heldDetail?.url === url) {
      const gate = heldDetail;
      heldDetail = null;
      await gate.promise;
    }
    return heldReply(url, payload);
  }
  // Execute the actual browser entry script, with only browser/HTTP primitives stubbed.
  const FormData = function () { return [["frequency_hz", "2000"], ["amplitude_vpp", "0.1"], ["channel", "1"]]; };
  const inspect = new Function("document", "localStorage", "Option", "EventSource", "fetch",
    "window", "BroadcastChannel", "FormData", "navigator", "Blob", "URL", "crypto", appSource + "\nreturn () => ({ draftCount: drafts.size, field: editorControls.find(c => c.spec.key === 'frequency_hz')?.input, stage4Preview: () => s4DualPreview(commandByKey.get(selectedCommand),stage4Draft,stage4Draft.preview.view), refresh: renderReadback, watch });")(
    document, localStorage, Option, EventSource, fetch, window, BroadcastChannel, FormData, navigator, Blob, URL,
    {randomUUID: (()=>{let n=0;return ()=>String(++n).padStart(32,"0");})()}
  );
  return {
    get: id => document.getElementById(id), downloads, openedPages,
    document, context, requests, sources, peer, posted, get field() { return inspect().field; }, inspect, clipboardWrites,
    pollAdmission: () => admissionTick(),
    expireAdmission: () => {
      assert.equal(readTimeouts.size, 1);
      [...readTimeouts.keys()][0]();
    },
    replyDeadlines: () => [...readTimeouts.values()],
    holdRead: (url, body = false) => {
      let release;
      const promise = new Promise(resolve => { release = resolve; });
      heldRead = {url, body, promise};
      return release;
    },
    setJobs: jobs => { currentJobs = jobs; },
    setDetail: (id, detail) => { jobDetails.set("/api/jobs/" + id, detail); },
    beforeObservation: callback => { beforeObservation = callback; },
    afterObservation: callback => { afterObservation = callback; },
    recover: () => { responseLost = false; },
    lateRejected: () => lateEpoch !== null && lateEpoch < context.mutation_epoch,
    expireDetail: () => { detailMissing = true; },
    holdDetail: id => {
      let release;
      const promise = new Promise(resolve => { release = resolve; });
      heldDetail = { url: "/api/jobs/" + id, promise };
      return release;
    },
  };
}

function chooseMode(ui,family,type) {
  ui.get("category-operating-mode").listeners.get("click")();
  ui.get("command-operating-mode").listeners.get("click")();
  ui.get("operating-family").value=family;
  ui.get("operating-family").listeners.get("change")();
  ui.get("operating-type").value=type;
  ui.get("operating-type").listeners.get("change")();
}
function chooseBus(ui,family="burst",type="counted") {
  chooseMode(ui,family,type);
  const source=ui.get("editor-trigger_source");
  source.value="bus"; ui.get("sine-form").listeners.get("input")({target:source});
  return ui.get("editor-bus-trigger");
}
function openWorkspace(ui,category,key) {
  if(category==="waveform") return chooseMode(ui,"cw",key);
  ui.get("category-"+category).listeners.get("click")();
  ui.get("command-"+key).listeners.get("click")();
}
async function readEditor(ui,{records=ui.context.readback, status="finished", error, keepContext=false, beforeComplete=()=>{}}={}) {
  const oldPosts=ui.requests.filter(r=>r.method==="POST").length;
  await ui.get("editor-read").listeners.get("click")();
  await settled();
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,oldPosts+1);
  const job=ui.context.active_job;
  assert.ok(job);
  beforeComplete();
  const sources={};
  for(const [key,value] of Object.entries(records)) {
    if(!key.startsWith(job.channel+":") && !(job.action==="readback-sync" && key==="sync")) continue;
    if(!/:(basic|advanced|waveform|output)$/.test(key) && key!=="sync")continue;
    sources[key]={...value,attempted_at:value.attempted_at??"2026-12-04T00:00:00.100001Z",
      ...(value.state==="available"?{last_success_at:value.last_success_at??"2026-12-04T00:00:00.200001Z"}:{})};
  }
  const direct=job.action==="readback-sync"?"sync":job.channel+(job.action==="readback-output"?":output":":basic");
  const result=job.action==="read-settings"?{complete:status==="finished",ok:Object.values(sources).every(x=>x.state==="available"),sources}:sources[direct]?.data;
  const terminal={...job,status,revision:2,completed_at:"2026-12-04T00:00:01.000001Z",result,...(error?{error}:{})};
  if(!keepContext) {
    // The host preserves the readback object identity used by peer fixtures.
    Object.assign(ui.context.readback,sources);
  }
  ui.context.active_job=null;
  ui.context.latest_results={...ui.context.latest_results,[job.action+(job.channel?":"+job.channel:"")]:job.job_id};
  ui.setJobs([terminal]);
  ui.setDetail(job.job_id,terminal);
  ui.sources.at(-1).emit(status,terminal);
  await settled();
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
  assert.equal(stream.url, "/api/events?job_id=fixture-job&host=fixture-host");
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

test("appearance restores from the Browser origin or the Desktop profile", () => {
  const originStorage = new Map();
  const cookies = new Map();
  const userAgent = "Chromium Electron/43";
  const selectAppearance = ui => {
    ui.get("language").listeners.get("click")();
    ui.get("theme").listeners.get("click")();
    ui.get("theme").listeners.get("click")();
  };
  const appearance = ui => [ui.document.documentElement.lang, ui.document.documentElement.dataset.theme];

  selectAppearance(browser({ originStorage }));
  assert.deepEqual(appearance(browser({ originStorage, userAgent })), ["zh-TW", "dark"]);
  selectAppearance(browser({ cookies, userAgent }));
  assert.equal(cookies.size, 0);
  assert.deepEqual(appearance(browser({ cookies, userAgent })), ["en", "system"]);

  const desktopStorage = new Map();
  selectAppearance(browser({ desktop: true, cookies, originStorage: desktopStorage }));
  const otherOrigin = new Map([["wavegen-language", "en"], ["wavegen-theme", "light"]]);
  assert.deepEqual(appearance(browser({ desktop: true, cookies, originStorage: otherOrigin })), ["zh-TW", "dark"]);
  assert.deepEqual(appearance(browser({ cookies, userAgent })), ["en", "system"]);
  assert.deepEqual(appearance(browser({ desktop: true, originStorage: desktopStorage })), ["zh-TW", "dark"]);
  const invalidCookies = new Map([["wavegen-tool.webui.theme", "wavegen-tool.webui.theme=invalid"]]);
  assert.deepEqual(appearance(browser({ desktop: true, cookies: invalidCookies, originStorage: desktopStorage })),
    ["zh-TW", "dark"]);

  const unavailable = () => { throw new Error("Storage unavailable"); };
  const blockedCookies = { values: unavailable, set: unavailable };
  const fallbackStorage = new Map();
  selectAppearance(browser({ desktop: true, cookies: blockedCookies, originStorage: fallbackStorage }));
  assert.deepEqual(appearance(browser({ desktop: true, cookies: blockedCookies, originStorage: fallbackStorage })),
    ["zh-TW", "dark"]);

  for (const writeCookie of [unavailable, () => {}]) {
    const savedCookies = new Map([
      ["wavegen-tool.webui.language", "wavegen-tool.webui.language=en"],
      ["wavegen-tool.webui.theme", "wavegen-tool.webui.theme=light"],
    ]);
    const readOnlyCookies = { values: () => savedCookies.values(), set: writeCookie };
    const originStorage = new Map();
    const options = { desktop: true, cookies: readOnlyCookies, originStorage };
    const ui = browser(options);
    assert.deepEqual(appearance(ui), ["en", "light"]);
    ui.get("language").listeners.get("click")();
    ui.get("theme").listeners.get("click")();
    assert.deepEqual(appearance(browser(options)), ["zh-TW", "dark"]);
    assert.deepEqual(appearance(browser({ desktop: true, cookies: savedCookies })), ["en", "light"]);
  }

  const ui = browser({ originStorage: { get: unavailable, set: unavailable } });
  assert.deepEqual(appearance(ui), ["en", "system"]);
  selectAppearance(ui);
  assert.deepEqual(appearance(ui), ["zh-TW", "dark"]);
});

test("language, theme and device options do not submit jobs or reopen SSE", async () => {
  const ui = browser();
  await settled();
  const initialRequests = ui.requests.length;
  assert.equal(ui.get("apply").disabled, false);
  ui.get("language").listeners.get("click")();
  ui.get("theme").listeners.get("click")(); ui.get("theme").listeners.get("click")();
  const gear = ui.get("device-options");
  const collapse = ui.get("device-collapse");
  const device = ui.get("device-content");
  const options = ui.get("options");
  device.hidden = false;
  options.hidden = true;
  gear.listeners.get("click")();
  assert.equal(options.hidden, false);
  assert.equal(ui.document.activeElement, ui.get("mode"));
  assert.equal(gear.attributes["aria-expanded"], "true");
  collapse.listeners.get("click")();
  assert.equal(device.hidden, true);
  assert.equal(options.hidden, true);
  assert.equal(gear.attributes["aria-expanded"], "false");
  gear.listeners.get("click")();
  assert.equal(device.hidden, false);
  assert.equal(collapse.attributes["aria-expanded"], "true");
  assert.equal(options.hidden, false);
  assert.equal(gear.attributes["aria-expanded"], "true");
  gear.listeners.get("click")();
  assert.equal(options.hidden, true);
  collapse.listeners.get("click")();
  assert.equal(device.hidden, true);
  gear.listeners.get("click")();
  assert.equal(device.hidden, false);
  assert.equal(options.hidden, false);
  await settled();
  assert.equal(ui.document.documentElement.lang, "zh-TW");
  assert.equal(ui.document.documentElement.dataset.theme, "dark");
  assert.equal(ui.requests.length, initialRequests);
  assert.equal(ui.sources.length, 0);
  assert.equal(ui.get("apply").disabled, false);
  ui.get("theme").listeners.get("click")();
  ui.get("language").listeners.get("click")();
  ui.get("show-commands").listeners.get("click")();
  ui.get("show-commands").listeners.get("click")();
  assert.equal(ui.get("workbench-section").hidden, true);
  ui.get("supported").listeners.get("click")();
  assert.equal(ui.document.activeElement, ui.get("support-system"));
  assert.ok(ui.get("info-content").textContent.includes("USB / TCPIP (LAN)"));
  ui.get("support-py").listeners.get("click")();
  assert.ok(!ui.get("info-content").textContent.includes("USB / TCPIP (LAN)"));
  assert.ok(ui.get("info-content").textContent.includes("Not supported on this backend"));
  assert.equal(ui.context.backend, "system");
  ui.document.listeners.get("keydown")({key:"Escape"});
  assert.equal(ui.get("info").hidden,true);
  assert.equal(ui.document.activeElement,ui.get("supported"));
  let prevented = false;
  ui.get("resource").listeners.get("keydown")({key:"Enter",isComposing:true,preventDefault(){prevented=true;}});
  assert.equal(prevented,true);
  assert.equal(ui.requests.length, initialRequests);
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
      ui.get("history").children[0].children[0].children[0].listeners.get("click")();
      await settled();
    }
    assert.deepEqual(JSON.parse(ui.get("result").textContent), { executed: true });
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("stalled terminal detail releases controls after bounded read-only recovery", async () => {
  const ui = browser({job:running, complete:completed});
  await settled();
  ui.context.active_job = null;
  ui.setJobs([finished]);
  const release = ui.holdDetail(running.job_id);
  ui.sources[0].emit("finished",finished);
  await settled();
  assert.equal(ui.get("apply").disabled,true);
  ui.expireAdmission();
  await settled();
  assert.equal(ui.get("apply").disabled,false);
  assert.equal(ui.get("history").children.length,1);
  assert.deepEqual(JSON.parse(ui.get("result").textContent),{executed:true});
  release();
  await settled();
  assert.equal(ui.get("history").children.length,1);
  assert.ok(ui.requests.every(r=>r.method==="GET"));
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
  const raced = browser({ job: finished, complete: completed, activeJob: null });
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
  assert.ok(ui.get("readback").children[0].textContent.includes("1 kHz"));
  ui.context.readback = readback(5000);
  ui.setJobs([finished]);
  ui.peer.get("message")();
  assert.ok(ui.get("readback").children[0].textContent.includes("Stale"));
  await settled();
  assert.ok(ui.get("readback").children[0].textContent.includes("5 kHz"));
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

test("expired watched job releases stale subscription only after reconciliation", async () => {
  for (const recovery of ["focus", "closed-stream", "new-active"]) {
    const ui = browser({ job: running, detailFailures: 1 });
    await settled();
    const source = ui.sources[0];
    await source.onerror();
    assert.equal(ui.get("job-status").textContent, "Reconnecting");
    const newer = { ...running, job_id: "new-active" };
    ui.context.active_job = recovery === "new-active" ? newer : null;
    ui.setJobs(recovery === "new-active" ? [newer] : []);
    ui.expireDetail();
    if (recovery === "closed-stream") {
      source.readyState = 2;
      await source.onerror();
    } else ui.peer.get("focus")();
    await settled();
    assert.equal(source.closed, true);
    assert.equal(ui.get("history").children.length, 0);
    if (recovery === "new-active") {
      assert.equal(ui.sources.length, 2);
      assert.equal(ui.get("apply").disabled, true);
      assert.equal(ui.get("job-status").textContent, "Running");
    } else {
      assert.equal(ui.sources.length, 1);
      assert.equal(ui.get("apply").disabled, false);
      assert.equal(ui.get("job-status").textContent, "Unknown");
      assert.equal(ui.get("error").hidden, false);
      assert.equal(ui.requests.filter(r => r.url === "/api/jobs/fixture-job").length, 2);
    }
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("current Scan resources recover without discovery or selecting a device", async () => {
  const scan = { ...running, action: "scan", mode: "live" };
  const done = { ...scan, status: "finished", revision: 3 };
  const resource = "TCPIP::fixture::INSTR";
  const complete = { ...done, result: { resources: [{ resource, model: "33521B" }] } };
  const choices = ui => ui.get("resources").children.map(option => option.value);
  for (const detailFailures of [0, 2]) {
    const ui = browser({ job: scan, complete, detailFailures, selection: { mode: "live" } });
    await settled();
    ui.context.active_job = null;
    ui.setJobs([done]);
    ui.sources[0].emit("finished", done);
    await settled();
    if (detailFailures) {
      assert.deepEqual(choices(ui), [""]);
      ui.get("history").children[0].children[0].children[0].listeners.get("click")();
      await settled();
    }
    assert.deepEqual(choices(ui), ["", resource]);
    assert.equal(ui.get("resources").disabled, false);
    assert.equal(ui.get("resources").value, "");
    assert.equal(ui.context.resource, "");
    assert.ok(!ui.get("result").textContent.includes(resource));
    assert.equal(ui.get("apply").disabled, true);
    // A newer Scan in the same context supersedes the old result.
    const newer = { ...done, job_id: "newer-scan" };
    ui.setJobs([newer, done]);
    ui.peer.get("focus")();
    await settled();
    assert.deepEqual(choices(ui), [""]);
    assert.equal(ui.get("resources").disabled, true);
    // Switching backend also invalidates the former discovery list.
    ui.context.backend = "@py";
    ui.context.revision++;
    ui.peer.get("focus")();
    await settled();
    assert.deepEqual(choices(ui), [""]);
    ui.get("history").children[1].children[0].children[0].listeners.get("click")();
    await settled();
    assert.deepEqual(choices(ui), [""]);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
  const raced = browser({ job: done, complete, activeJob: null, selection: { mode: "live" } });
  await settled();
  assert.deepEqual(choices(raced), ["", resource]);
  assert.equal(raced.get("resources").disabled, false);
  assert.equal(raced.context.resource, "");
  assert.ok(raced.requests.every(r => r.method === "GET"));
  // A rejected choice must be retryable without first selecting the placeholder.
  const rejected = browser({ job: done, complete, activeJob: null, selection: { mode: "live" },
    lostPath: "/api/context", rejectMutation: true, simulateFocusLoss: true, nativeDisabledFocus: true });
  await settled();
  const picker = rejected.get("resources");
  for (let attempt = 1; attempt <= 2; attempt++) {
    assert.deepEqual(choices(rejected), ["", resource]);
    assert.equal(picker.value, "");
    assert.equal(picker.disabled, false);
    picker.focus();
    picker.value = resource;
    picker.listeners.get("change")();
    assert.equal(rejected.document.activeElement, rejected.get("device-heading"));
    await settled();
    assert.equal(picker.value, "");
    assert.equal(rejected.get("resource").value, "");
    assert.equal(rejected.context.resource, "");
    assert.equal(rejected.document.activeElement, picker);
    const posts = rejected.requests.filter(r => r.method === "POST");
    assert.equal(posts.length, attempt);
    assert.ok(posts.every(r => r.url === "/api/context" && JSON.parse(r.body).resource === resource));
  }
  // Uncertain context mutations must still fence and observe, never identify or replay.
  for (const lostResponse of ["delayed", "network"]) {
    const uncertain = browser({ job: done, complete, activeJob: null, selection: { mode: "live" },
      lostPath: "/api/context", lostResponse });
    await settled();
    uncertain.get("resources").value = resource;
    uncertain.get("resources").listeners.get("change")();
    await settled();
    assert.equal(uncertain.get("resources").value, "");
    const committed = lostResponse === "network" ? resource : "";
    assert.equal(uncertain.context.resource, committed);
    assert.equal(uncertain.get("resource").value, committed);
    assert.deepEqual(choices(uncertain), committed ? [""] : ["", resource]);
    assert.deepEqual(uncertain.requests.filter(r => r.method === "POST").map(r => r.url),
      ["/api/context", "/api/reconcile"]);
  }
  const admitted = browser({ job: done, complete, activeJob: null, selection: { mode: "live" },
    lostPath: "/api/jobs", lostResponse: "held", simulateFocusLoss: true, nativeDisabledFocus: true });
  await settled();
  admitted.get("resources").focus();
  admitted.get("resources").value = resource;
  admitted.get("resources").listeners.get("change")();
  await settled();
  assert.equal(admitted.context.resource, resource);
  assert.equal(admitted.get("resource").value, resource);
  assert.deepEqual(choices(admitted), [""]);
  assert.equal(admitted.get("resources").disabled, true);
  assert.equal(admitted.document.activeElement, admitted.get("device-heading"));
  const posts = admitted.requests.filter(r => r.method === "POST");
  assert.deepEqual(posts.map(r => r.url), ["/api/context", "/api/jobs"]);
  assert.equal(JSON.parse(posts[0].body).resource, resource);
  assert.equal(JSON.parse(posts[1].body).action, "identify");
  const stale = browser({ job: done, complete, activeJob: null, selection: { mode: "live" } });
  // The newer Scan is present before initialization's history request.
  stale.setJobs([{ ...done, job_id: "newer-scan" }, done]);
  await settled();
  stale.get("history").children[1].children[0].children[0].listeners.get("click")();
  await settled();
  assert.deepEqual(choices(stale), [""]);
  assert.ok(stale.requests.every(r => r.method === "GET"));
});

test("closed SSE reopens retained active job once and recovers on focus", async () => {
  for (const detailFailures of [0, 1]) {
    const ui = browser({ job: running, detailFailures });
    await settled();
    const original = ui.sources[0];
    original.readyState = 2;
    await original.onerror();
    await settled();
    assert.equal(original.closed, true);
    assert.equal(ui.sources.length, 2);
    assert.equal(ui.sources[1].url, original.url);
    assert.equal(ui.get("apply").disabled, true);
    // If the replacement is also permanently closed, no automatic loop.
    const replacement = ui.sources[1];
    replacement.readyState = 2;
    await replacement.onerror();
    await settled();
    assert.equal(ui.sources.length, 2);
    ui.peer.get("focus")();
    await settled();
    assert.equal(replacement.closed, true);
    assert.equal(ui.sources.length, 3);
    assert.equal(ui.get("apply").disabled, true);
    const recovered = ui.sources[2];
    recovered.onopen();
    recovered.emit("started", running);
    assert.equal(ui.get("job-status").textContent, "Running");
    ui.context.active_job = null;
    ui.setJobs([finished]);
    ui.setDetail(running.job_id, completed);
    original.emit("finished", finished);
    recovered.emit("finished", finished);
    recovered.emit("finished", finished);
    await settled();
    assert.equal(recovered.closed, true);
    assert.equal(ui.get("history").children.length, 1);
    assert.deepEqual(JSON.parse(ui.get("result").textContent), { executed: true });
    assert.equal(ui.get("apply").disabled, false);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("latest terminal Scan reconciles peer and reload choices without stale resources", async () => {
  const scan = { ...running, action: "scan", mode: "live" };
  const done = { ...scan, status: "finished", revision: 3 };
  const oldResource = "TCPIP::fixture-old::INSTR";
  const newResource = "TCPIP::fixture-new::INSTR";
  const complete = { ...done, result: { resources: [{ resource: oldResource, model: "33521B" }] } };
  const choices = ui => ui.get("resources").children.map(option => option.value);
  for (const outcome of ["finished", "empty", "failed", "cancelled", "unavailable"]) {
    const ui = browser({ job: done, complete, activeJob: null, selection: { mode: "live" } });
    await settled();
    assert.deepEqual(choices(ui), ["", oldResource]);
    assert.equal(ui.get("resources").value, "");
    const newer = { ...done, job_id: "newer-scan",
      status: ["failed", "cancelled"].includes(outcome) ? outcome : "finished" };
    ui.setJobs([newer, done]);
    ui.setDetail(newer.job_id, outcome === "unavailable" ? null : {
      ...newer, result: { resources: outcome === "finished" ? [{ resource: newResource }] : [] },
    });
    ui.peer.get("message")();
    assert.equal(ui.get("resources").disabled, true);
    await settled();
    assert.deepEqual(choices(ui), outcome === "finished" ? ["", newResource] : [""]);
    assert.equal(ui.get("resources").disabled, outcome !== "finished");
    assert.equal(ui.get("resources").value, "");
    assert.equal(ui.context.resource, "");
    const beforeHistory = choices(ui);
    ui.get("history").children[1].children[0].children[0].listeners.get("click")();
    await settled();
    assert.deepEqual(choices(ui), beforeHistory);
    if (outcome === "unavailable") {
      ui.setDetail(newer.job_id, { ...newer, result: { resources: [{ resource: newResource }] } });
      ui.peer.get("focus")();
      await settled();
      assert.deepEqual(choices(ui), ["", newResource]);
      assert.equal(ui.get("resources").disabled, false);
    }
    ui.context.revision++;
    ui.peer.get("focus")();
    await settled();
    assert.deepEqual(choices(ui), [""]);
    assert.equal(ui.get("resources").disabled, true);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("stalled Scan detail cannot retain old choices or block Launcher resume", async () => {
  const scan = {...finished,action:"scan",mode:"live"};
  const oldResource = "TCPIP::fixture-old::INSTR";
  const newResource = "TCPIP::fixture-new::INSTR";
  const ui = browser({job:scan,activeJob:null,selection:{mode:"live",availability:"ready"},
    complete:{...scan,result:{resources:[{resource:oldResource}]}}});
  const choices = () => ui.get("resources").children.map(option=>option.value);
  await settled();
  assert.deepEqual(choices(),["",oldResource]);
  const newer = {...scan,job_id:"newer-scan"};
  ui.setJobs([newer,scan]);
  ui.setDetail(newer.job_id,{...newer,result:{resources:[{resource:newResource}]}});
  ui.context.availability="stopping";
  ui.context.mutation_epoch++;
  const release=ui.holdDetail(newer.job_id);
  await ui.pollAdmission();
  await settled();
  ui.expireAdmission();
  await settled();
  assert.deepEqual(choices(),[""]);
  assert.equal(ui.get("resources").disabled,true);
  ui.context.availability="ready";
  ui.context.mutation_epoch++;
  await ui.pollAdmission();
  await settled();
  assert.deepEqual(choices(),["",newResource]);
  assert.equal(ui.get("resources").disabled,false);
  release();
  await settled();
  assert.deepEqual(choices(),["",newResource]);
  assert.ok(ui.requests.every(r=>r.method==="GET"));
});

test("ambiguous Job admission reconciles all actions without replay, including fast completion", async () => {
  const live = { mode: "live", resource: "TCPIP::fixture::INSTR", detected_model: "keysight-33521b",
    authorized: true, readback: { "1:basic": { state: "available",
      data: { function: "SIN", frequency_hz: 1000, output_state: "off" } } } };
  for (const action of ["scan", "identify", "read-status", "configure-sine"]) {
    const ui = browser({ selection: live, lostPath: "/api/jobs" });
    await settled();
    if (action === "identify") ui.get("device-form").listeners.get("submit")({ preventDefault() {} });
    else if (action === "configure-sine") ui.get("sine-form").listeners.get("submit")({ preventDefault() {} });
    else ui.get(action).listeners.get("click")();
    await settled();
    assert.equal(ui.context.active_job.action, action);
    assert.equal(ui.get("apply").disabled, true);
    assert.equal(ui.sources.length, 1);
    if (action !== "scan") {
      assert.ok(ui.get("readback").children.every(row => row.textContent.includes("Stale") ||
        (action === "identify" && row.textContent.includes("Output: Unknown") && !row.textContent.includes("Output: OFF"))));
    }
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs").length, 1);
  }
  for (const options of [{ fastTerminal: true }, { failRecovery: true }, { rejectMutation: true },
    { lostResponse: "json", fastTerminal: true }, { lostResponse: "shape", fastTerminal: true },
    { lostResponse: "server", fastTerminal: true }]) {
    const ui = browser({ lostPath: "/api/jobs", ...options });
    await settled();
    ui.get("read-status").listeners.get("click")();
    await settled();
    assert.equal(ui.get("apply").disabled, !!options.failRecovery);
    assert.equal(ui.get("history").children.length, options.fastTerminal ? 1 : 0);
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
    if (options.failRecovery) {
      ui.recover();
      ui.peer.get("focus")();
      await settled();
      assert.equal(ui.sources.length, 1);
      assert.equal(ui.get("apply").disabled, true);
    }
  }
  // An unrelated active peer job observed after recovery is not our submitted result.
  const peer = browser({ lostPath: "/api/jobs", peerJob: true, failRecovery: true });
  await settled();
  peer.get("read-status").listeners.get("click")();
  await settled();
  peer.recover();
  peer.peer.get("focus")();
  await settled();
  const active = peer.context.active_job;
  const completed = { ...active, status: "finished", revision: 3, cancellable: false };
  peer.context.active_job = null;
  peer.setJobs([completed]);
  peer.setDetail(active.job_id, { ...completed, result: { executed: true } });
  peer.sources[0].emit("finished", completed);
  await settled();
  assert.equal(peer.get("history").children.length, 1);
  assert.equal(peer.get("result").textContent, "");
  assert.equal(peer.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
});

test("ambiguous context, authorization and cancel reconcile without repeating mutations", async () => {
  const live = { mode: "live", resource: "TCPIP::fixture::INSTR", detected_model: "keysight-33521b",
    authorized: true };
  for (const [id, value] of [["mode", "simulate"], ["backend", "@py"],
    ["expected-model", "keysight-33512b"], ["planning-model", "keysight-33512b"],
    ["resource", "TCPIP::other-fixture::INSTR"], ["clear-resource", ""], ["authorized", false]]) {
    const ui = browser({ selection: live, lostPath: id === "authorized" ? "/api/authorization" : "/api/context" });
    await settled();
    if (id === "clear-resource") ui.get(id).listeners.get("click")();
    else if (id === "resource") {
      ui.get(id).value = value;
      ui.get("device-form").listeners.get("submit")({ preventDefault() {} });
    } else {
      if (id === "authorized") ui.get(id).checked = value;
      else ui.get(id).value = value;
      ui.get(id).listeners.get("change")();
    }
    await settled();
    assert.equal(ui.get("resource").value, ui.context.resource);
    assert.equal(ui.get("backend").value, ui.context.backend);
    assert.equal(ui.get("mode").value, ui.context.mode);
    assert.equal(ui.get("authorized").checked, ui.context.authorized);
    assert.equal(ui.get("expected-model").value, ui.context.expected_model ?? "");
    assert.equal(ui.get("planning-model").value, ui.context.planning_model);
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
  }
  const job = { ...running, action: "read-status", mode: "live", cancellable: true };
  const ui = browser({ selection: live, job, lostPath: "/api/jobs/" + job.job_id + "/cancel" });
  await settled();
  await ui.sources[0].onerror();
  ui.get("cancel").listeners.get("click")();
  await settled();
  assert.equal(ui.get("job-status").textContent, "Stopping");
  assert.equal(ui.get("cancel").hidden, true);
  assert.equal(ui.get("apply").disabled, true);
  assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
});

test("committed context cleanup warning keeps the new selection and reports the failure", async () => {
  const ui=browser({selection:{mode:"dry-run"},contextWarning:"file_cleanup_error"});
  await settled();
  ui.get("planning-model").value="keysight-33512b";
  await ui.get("planning-model").listeners.get("change")(); await settled();
  assert.equal(ui.context.planning_model,"keysight-33512b");
  assert.equal(ui.get("planning-model").value,"keysight-33512b");
  assert.ok(ui.get("error").textContent.includes("Temporary file cleanup failed"));
  assert.equal(ui.requests.filter(x=>x.method==="POST").length,1);
});

test("host replacement with same revision discards previous observation and locks old page", async () => {
  const ui = browser({ job: running });
  await settled();
  assert.equal(ui.document.documentElement.dataset.wavegenReadyHost, "fixture-host");
  const old = ui.sources[0];
  ui.context.host_id = "replacement-host";
  ui.context.active_job = null;
  ui.setJobs([]);
  ui.peer.get("focus")();
  await settled();
  assert.equal(old.closed, true);
  assert.equal(ui.document.documentElement.dataset.wavegenReadyHost, undefined);
  assert.equal(ui.get("apply").disabled, true);
  assert.equal(ui.get("authorized").checked, false);
  assert.equal(ui.get("history").children.length, 0);
  assert.equal(ui.get("result-panel").hidden, true);
  assert.ok(ui.get("error").textContent.includes("Reload"));
  old.emit("finished", finished);
  await settled();
  assert.equal(ui.get("history").children.length, 0);
  assert.ok(ui.requests.every(r => r.method === "GET"));
});


test("uncertain mutation is fenced before observation; lost fence acknowledgement is retryable", async () => {
  for (const action of ["scan", "identify", "read-status", "configure-sine"]) {
    const ui = browser({ selection: { mode: "live", resource: "TCPIP::fixture::INSTR",
      detected_model: "keysight-33521b", authorized: true },
      lostPath: "/api/jobs", lostResponse: "delayed" });
    await settled();
    if (action === "identify") ui.get("device-form").listeners.get("submit")({ preventDefault() {} });
    else if (action === "configure-sine") ui.get("sine-form").listeners.get("submit")({ preventDefault() {} });
    else ui.get(action).listeners.get("click")();
    await settled();
    assert.ok(ui.lateRejected());
    const submitted = ui.requests.findIndex(r => r.method === "POST" && r.url === "/api/jobs");
    assert.equal(ui.requests[submitted + 1].url, "/api/reconcile");
    assert.equal(ui.requests[submitted + 2].url, "/api/observation");
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs").length, 1);
    assert.equal(ui.sources.length, 0);
  }
  const live = { mode: "live", resource: "TCPIP::fixture::INSTR",
    detected_model: "keysight-33521b", authorized: true };
  for (const [id, value] of [["mode", "simulate"], ["backend", "@py"],
    ["expected-model", "keysight-33512b"], ["planning-model", "keysight-33512b"],
    ["resource", "TCPIP::other-fixture::INSTR"], ["clear-resource", ""], ["authorized", false]]) {
    const ui = browser({ selection: live, lostResponse: "delayed",
      lostPath: id === "authorized" ? "/api/authorization" : "/api/context" });
    await settled();
    if (id === "clear-resource") ui.get(id).listeners.get("click")();
    else if (id === "resource") {
      ui.get(id).value = value;
      ui.get("device-form").listeners.get("submit")({ preventDefault() {} });
    } else {
      if (id === "authorized") ui.get(id).checked = value;
      else ui.get(id).value = value;
      ui.get(id).listeners.get("change")();
    }
    await settled();
    assert.ok(ui.lateRejected());
    assert.equal(ui.context.revision, 1);
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
  }
  const job = { ...running, action: "read-status", mode: "live", cancellable: true };
  const cancel = browser({ selection: live, job, lostResponse: "delayed",
    lostPath: "/api/jobs/" + job.job_id + "/cancel" });
  await settled();
  cancel.get("cancel").listeners.get("click")();
  await settled();
  assert.ok(cancel.lateRejected());
  assert.equal(cancel.context.active_job.status, "running");
  assert.equal(cancel.get("apply").disabled, true);
  assert.equal(cancel.get("cancel").hidden, false);
  const ui = browser({ lostPath: "/api/jobs", lostResponse: "delayed", loseFence: true });
  await settled();
  ui.get("read-status").listeners.get("click")();
  await settled();
  assert.equal(ui.get("apply").disabled, true);
  ui.peer.get("focus")();
  await settled();
  assert.equal(ui.get("apply").disabled, false);
  assert.ok(ui.lateRejected());
  assert.equal(ui.context.mutation_epoch, 1);
  assert.equal(ui.requests.filter(r => r.url === "/api/reconcile").length, 2);
  assert.equal(ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs").length, 1);
});

test("history preserves safe provenance and order while browsing older results", async () => {
  const old = { ...finished, job_id: "old", sequence: 1, model_id: "keysight-33521b",
    action: "trigger", channel: null, created_at: "2026-01-01T00:00:00Z", completed_at: "2026-01-01T00:00:01Z" };
  const recent = { ...old, job_id: "recent", sequence: 2, model_id: "keysight-33512b",
    action: "output", channel: 2, status: "failed",
    created_at: "2026-01-01T00:01:00Z", completed_at: "2026-01-01T00:01:01Z" };
  const ui = browser();
  ui.setJobs([recent, old]);
  ui.setDetail(old.job_id, { ...old, result: { executed: true } });
  ui.setDetail(recent.job_id, { ...recent, result: null, error: {code: "fixture_failure"} });
  await settled();
  const labels = () => ui.get("history").children.map(row => row.textContent);
  const before = labels();
  assert.ok(before[0].includes("Request failed"));
  assert.ok(before[1].includes("Executed"));
  assert.ok(before[0].includes("33512B"));
  assert.ok(before[1].includes("33521B"));
  assert.ok(!before.join("").includes("keysight-"));
  const oldButton = ui.get("history").children[1].children[0].children[0];
  oldButton.focus();
  oldButton.listeners.get("click")();
  await settled();
  assert.deepEqual(labels(), before);
  assert.equal(ui.document.activeElement, ui.get("history").children[1].children[0].children[0]);
  const result = JSON.parse(ui.get("result").textContent);
  assert.equal(result.job.model_id, old.model_id);
  assert.equal(result.job.channel, null);
  assert.equal(result.job.action, "trigger");
  await ui.get("copy-result").listeners.get("click")();
  assert.deepEqual(JSON.parse(ui.clipboardWrites[0]), result);
  ui.get("history").children[0].children[0].children[0].listeners.get("click")();
  await settled();
  const failed = JSON.parse(ui.get("result").textContent);
  assert.equal(failed.job.action, "output");
  assert.equal(failed.job.channel, 2);
  assert.equal(failed.job.status, "failed");
  assert.equal(failed.error.code, "fixture_failure");
  await ui.get("copy-result").listeners.get("click")();
  assert.deepEqual(JSON.parse(ui.clipboardWrites[1]), failed);
  assert.deepEqual(labels(), before);
  assert.equal(result.job.created_at, old.created_at);
  assert.equal(ui.context.planning_model, "keysight-33521b");
  // A peer refresh must not steal focus from an unrelated control.
  ui.get("language").focus();
  ui.peer.get("message")();
  await settled();
  assert.equal(ui.document.activeElement, ui.get("language"));
});

test("one authoritative observation reconciles every implemented action and current Scan", async () => {
  const resource = "TCPIP::fixture-old::INSTR";
  const newResource = "TCPIP::fixture-new::INSTR";
  const live = { mode: "live", resource: "TCPIP::fixture::INSTR",
    detected_model: "keysight-33521b", authorized: true };
  const old = { ...finished, mode: "live", action: "scan", job_id: "old-scan", sequence: 1 };
  const choices = ui => ui.get("resources").children.map(option => option.value);
  const readback = frequency_hz => ({
    "1:basic": { state: "available", data: { function: "SIN", frequency_hz, output_state: "off" } },
  });

  for (const outcome of ["finished", "empty", "failed", "cancelled", "running", "missing"]) {
    const ui = browser({ job: old, activeJob: null, selection: live,
      complete: { ...old, result: { resource_count: 1 }, scan_resources: [{ resource }] } });
    await settled();
    assert.deepEqual(choices(ui), ["", resource]);
    const newer = { ...old, job_id: "new-scan", sequence: 2,
      status: ["empty", "missing"].includes(outcome) ? "finished" : outcome,
      revision: outcome === "running" ? 2 : 3 };
    ui.beforeObservation(() => {
      ui.setJobs([newer, old]);
      ui.context.active_job = outcome === "running" ? newer : null;
      ui.setDetail(old.job_id, { ...old, result: { resource_count: 1 } });
      ui.setDetail(newer.job_id, outcome === "missing" ? null : {
        ...newer, result: { resource_count: outcome === "finished" ? 1 : 0 },
        ...(["finished", "empty"].includes(outcome)
          ? { scan_resources: outcome === "finished" ? [{ resource: newResource }] : [] } : {}),
      });
    });
    const before = ui.requests.length;
    ui.peer.get("focus")();
    assert.equal(ui.get("resources").disabled, true);
    await settled();
    assert.deepEqual(choices(ui), outcome === "finished" ? ["", newResource] : [""]);
    assert.equal(ui.get("resources").disabled, outcome !== "finished");
    assert.equal(ui.get("resources").value, "");
    assert.equal(ui.get("history").children.length, outcome === "running" ? 1 : 2);
    assert.equal(ui.sources.length, outcome === "running" ? 1 : 0);
    const requests = ui.requests.slice(before);
    assert.equal(requests.filter(r => r.url === "/api/observation").length, 1);
    assert.ok(requests.every(r => r.method === "GET" && r.url !== "/api/jobs" && r.url !== "/api/context"));
    ui.get("history").children.at(-1).children[0].children[0].listeners.get("click")();
    await settled();
    assert.deepEqual(choices(ui), outcome === "finished" ? ["", newResource] : [""]);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }

  // Cover the other supported action/mode combinations through the same path.
  for (const [mode, actions] of [["live", ["identify", "read-status", "configure-sine"]],
    ["simulate", ["read-status", "configure-sine"]], ["dry-run", ["configure-sine"]]]) {
    for (const action of actions) {
      for (const status of ["finished", "failed", "running"]) {
        const ui = browser({ selection: { ...(mode === "live" ? live : { mode }),
          readback: mode === "dry-run" ? {} : readback(1000) } });
        await settled();
        const newer = { ...finished, job_id: "peer-job", sequence: 1, mode, action, status,
          revision: status === "running" ? 2 : 3, cancellable: status === "running" && action === "read-status" };
        ui.beforeObservation(() => {
          ui.setJobs([newer]);
          ui.context.active_job = status === "running" ? newer : null;
          if (status === "finished" && mode !== "dry-run") ui.context.readback = readback(4321);
        });
        const before = ui.requests.length;
        ui.peer.get("message")();
        await settled();
        assert.equal(ui.get("history").children.length, status === "running" ? 0 : 1);
        assert.equal(ui.sources.length, status === "running" ? 1 : 0);
        assert.equal(ui.get("apply").disabled, status === "running");
        if (status === "finished" && mode !== "dry-run") {
          assert.ok(ui.get("readback").children[0].textContent.includes("4.321 kHz"));
        }
        const requests = ui.requests.slice(before);
        assert.deepEqual(requests.map(r => r.url), status === "running"
          ? ["/api/observation"] : ["/api/observation", "/api/jobs/peer-job"]);
        assert.ok(requests.every(r => r.method === "GET"));
      }
    }
  }
});

test("a Scan detail invalidated after observation cannot retain or restore old choices", async () => {
  const resource = "TCPIP::fixture-old::INSTR";
  const old = { ...finished, action: "scan", mode: "live", job_id: "old-scan", sequence: 1 };
  const newer = { ...old, job_id: "new-scan", sequence: 2 };
  const choices = ui => ui.get("resources").children.map(option => option.value);
  const ui = browser({ job: old, activeJob: null, selection: { mode: "live" },
    complete: { ...old, result: { resource_count: 1 }, scan_resources: [{ resource }] } });
  await settled();
  assert.deepEqual(choices(ui), ["", resource]);
  ui.afterObservation(() => {
    ui.setJobs([newer, old]);
    ui.setDetail(old.job_id, { ...old, result: { resource_count: 1 } });
    ui.setDetail(newer.job_id, { ...newer, result: { resource_count: 0 }, scan_resources: [] });
  });
  ui.peer.get("focus")();
  await settled();
  // The completed snapshot was valid when captured. A subsequent old detail
  // explicitly lacking selection data must invalidate the displayed choices.
  ui.get("history").children[0].children[0].children[0].listeners.get("click")();
  await settled();
  assert.deepEqual(choices(ui), [""]);
  assert.equal(ui.get("resources").disabled, true);
  ui.peer.get("message")();
  await settled();
  assert.equal(ui.get("history").children.length, 2);
  assert.deepEqual(choices(ui), [""]);
  assert.ok(ui.requests.every(r => r.method === "GET"));

  // A reload captures the old terminal Scan, but its detail is invalidated
  // before the response is fetched. It must not restore stale selection data.
  const reload = browser({ job: old, activeJob: null, selection: { mode: "live" },
    complete: { ...old, result: { resource_count: 1 }, scan_resources: [{ resource }] } });
  reload.afterObservation(() => {
    reload.setJobs([newer, old]);
    reload.setDetail(old.job_id, { ...old, result: { resource_count: 1 } });
    reload.setDetail(newer.job_id, { ...newer, result: { resource_count: 0 }, scan_resources: [] });
  });
  await settled();
  assert.deepEqual(choices(reload), [""]);
  assert.equal(reload.get("resources").disabled, true);
  reload.peer.get("focus")();
  await settled();
  assert.equal(reload.get("history").children.length, 2);
  assert.deepEqual(choices(reload), [""]);
  assert.ok(reload.requests.every(r => r.method === "GET"));
});



test("command workbench consolidates operating modes and retains operator entries, channel controls and category filters", async () => {
  const ui = browser({selection:{planning_model:"keysight-33512b"}});
  await settled();
  const initialRequests = ui.requests.length;
  const allCategories = () => ui.get("categories").children;
  const entries = () => ui.get("command-list").children.flatMap(panel =>
    panel.children.filter(button => button.attributes["aria-pressed"] !== undefined));
  const expected = [
    ["output",2,true], ["operating-mode",1,true], ["channel-status",1,["status"]],
    ["trigger-sync",2,[]], ["dual-channel",6,["tracking"]], ["arbitrary",3,true],
    ["system",2,[]], ["workflows",7,["quick-output-preset","timed-output",
      "output-cycle","amplitude-ramp","frequency-step","waveform-sequence"]]
  ];
  assert.deepEqual(allCategories().map(button=>button.id),expected.map(([id])=>"category-"+id));
  ui.get("language").listeners.get("click")();
  assert.deepEqual(allCategories().map(button=>button.id),expected.map(([id])=>"category-"+id));
  ui.get("language").listeners.get("click")();
  const visited = new Set();
  let sharedChannels=0;
  for(const [id,count,channels] of expected) {
    ui.get("category-"+id).listeners.get("click")();
    const commands=entries();
    assert.equal(commands.length,count);
    if(id==="dual-channel") {
      const order=["group-output","dual-channel-status","frequency-coupling","voltage-coupling","tracking","combine"].map(key=>"command-"+key);
      assert.deepEqual(commands.map(c=>c.id),order);
      ui.get("language").listeners.get("click")();
      assert.deepEqual(entries().map(c=>c.id),order);
      ui.get("language").listeners.get("click")();
    }
    assert.ok(ui.get("command-list").children.every(panel=>panel.children.every(button=>!button.id.startsWith("group-"))));
    for(const command of commands) {
      const key=command.id.slice("command-".length);
      assert.ok(!visited.has(key));
      visited.add(key);
      command.listeners.get("click")();
      const needsChannel=channels===true || channels.includes(key);
      if(needsChannel) sharedChannels++;
      assert.equal(ui.get("workspace-channel").hidden,!needsChannel,key);
      assert.equal(ui.get("latest-result-panel").hidden,false,key);
      assert.ok(ui.get("latest-result").textContent.includes("current execution context"),key);
      assert.ok(!ui.get("latest-detail").listeners.has("click"));
      assert.ok(!ui.get("raw-workspace-source").listeners.has("click"));
    }
  }
  assert.equal(visited.size,24);
  assert.equal(sharedChannels,14);
  ui.get("category-operating-mode").listeners.get("click")();
  ui.get("command-filter").value = "AM";
  ui.get("command-filter").listeners.get("input")();
  assert.equal(entries().length, 1);
  assert.equal(entries()[0].textContent,"Waveform Setup");
  ui.get("command-filter").value = "";
  ui.get("command-filter").listeners.get("input")();
  assert.equal(entries().length, 1);
  ui.get("category-operating-mode").listeners.get("click")();
  ui.get("command-filter").value = "Ramp";
  ui.get("command-filter").listeners.get("input")();
  assert.equal(entries().length, 1);
  assert.equal(entries()[0].textContent,"Waveform Setup");
  entries()[0].listeners.get("click")();
  assert.equal(ui.get("sine-form").hidden, false);
  assert.equal(ui.get("workspace-execute").hidden, true);
  ui.get("command-filter").value="no-such-command";
  ui.get("command-filter").listeners.get("input")();
  assert.equal(ui.get("workspace-title").textContent,"Select a command");
  assert.equal(ui.get("latest-result-panel").hidden,true);
  assert.equal(ui.get("apply").hidden,true);
  assert.equal(ui.get("workspace-execute").hidden,true);
  ui.get("category-system").listeners.get("click")();
  assert.equal(ui.get("command-filter").value,"no-such-command");
  assert.equal(ui.get("workspace-title").textContent,"Select a command");
  ui.get("command-filter").value="diagnostics";ui.get("command-filter").listeners.get("input")();
  assert.equal(ui.get("workspace-title").textContent,"Diagnostics");
  assert.equal(ui.get("workspace-execute").hidden,false);
  assert.equal(ui.requests.length,initialRequests);
});

test("adaptive channel and relationship summaries do not invent independent or OFF state", async () => {
  const single = browser();
  await settled();
  assert.equal(single.get("readback").children.length, 1);
  assert.equal(single.get("relationship").hidden, true);
  assert.ok(single.get("readback").children[0].textContent.includes("Output: Unknown"));
  const entry = data => ({ state: "available", data });
  const dual = browser({ selection: { planning_model: "keysight-33512b", readback: {
    "1:advanced": entry({advanced_mode: "CW", settings: {}}),
    "2:advanced": entry({advanced_mode: "CW", settings: {}}),
    topology: entry({frequency_coupling: {enabled: false}, voltage_coupling: false,
      channel_status: {"1": {tracking: "off", combine_source: "none"},
        "2": {tracking: "off", combine_source: "none"}}}),
  } } });
  await settled();
  assert.equal(dual.get("readback").children.length, 2);
  assert.equal(dual.get("relationship").hidden, false);
  assert.equal(dual.get("relationship-status").textContent, "Independent");
  dual.context.readback = { ...dual.context.readback, "2:advanced": {state: "error"} };
  dual.peer.get("focus")();
  await settled();
  assert.equal(dual.get("relationship-status").textContent, "Partial");
  dual.context.readback = { "1:advanced": entry({advanced_mode: "CW", settings: {}}),
    "2:advanced": entry({advanced_mode: "AM", settings: {source: "ch1"}}) };
  dual.peer.get("focus")();
  await settled();
  assert.equal(dual.get("relationship-status").textContent, "CH1 → CH2 Other-channel modulation · Partial");
  const live = browser({ selection: { mode: "live", resource: "fixture", detected_model: null } });
  await settled();
  assert.equal(live.get("readback").children.length,2);
  assert.equal(live.get("basic-channels").children.length,2);
  assert.equal(live.get("relationship").hidden,true);
  for(const card of live.get("readback").children) {
    assert.ok(card.textContent.includes("Output: Unknown"));
    assert.ok(card.textContent.includes("Frequency: —"));
  }
  for(const card of live.get("basic-channels").children){
    const actions=card.children.at(-1).children;
    assert.ok(actions.slice(0,2).every(b=>b.disabled));
    assert.ok(actions[2].children.every(b=>b.disabled));
  }
});


test("confirmed channel relationships guide independent operations without replacing Core admission", async () => {
  const available = data => ({state: "available", data});
  const cases = [
    ["Frequency coupling", {frequency_coupling: {enabled: true, mode: "ratio", ratio: 1}}, {}],
    ["Voltage coupling", {voltage_coupling: true}, {}],
    ["Tracking", {channel_status: {"1": {tracking: "on", combine_source: "none"},
      "2": {tracking: "on", combine_source: "none"}}}, {}],
    ["Combine", {channel_status: {"1": {tracking: "off", combine_source: "ch2"},
      "2": {tracking: "off", combine_source: "none"}}}, {}],
    ["Other-channel modulation", {}, {"1:advanced": available({advanced_mode: "AM", settings: {source: "ch2"}})}],
  ];
  for (const [label, topology, sources] of cases) {
    const requiresGroup = ["Frequency coupling","Voltage coupling","Tracking"].includes(label);
    const ui = browser({selection: {planning_model: "keysight-33512b", readback: {
      "1:basic": available({function: "SIN", output_state: requiresGroup ? "on" : "off"}),
      "2:basic": available({function: "SIN", output_state: requiresGroup ? "on" : "off"}),
      "1:advanced": available({advanced_mode: "CW", settings: {}}),
      "2:advanced": available({advanced_mode: "CW", settings: {}}),
      topology: available({frequency_coupling: {enabled: false}, voltage_coupling: false,
        channel_status: {"1": {tracking: "off", combine_source: "none"},
          "2": {tracking: "off", combine_source: "none"}}, ...topology}),
      ...sources,
    }}});
    await settled();
    assert.equal(ui.get("relationship-guidance").hidden, false);
    assert.ok(ui.get("relationship-guidance").textContent.includes("independent"));
    for (const ch of [1, 2]) {
      const buttons = ui.get("basic-channels").children[ch - 1].children.at(-1).children;
      buttons[0].listeners.get("click")();
      assert.equal(ui.get("workspace-relationship").hidden, false);
      assert.ok(ui.get("workspace-relationship-status").textContent.includes(label));
       buttons[1].listeners.get("click")();
      assert.equal(ui.get("workspace-relationship").hidden, false);
      openWorkspace(ui,"output","output");
      assert.equal(ui.get("workspace-relationship").hidden, false);
      assert.equal(ui.get("workspace-off").disabled, requiresGroup);
      assert.equal(ui.get("channel-"+ch+"-output-off").disabled, requiresGroup);
      if (requiresGroup) {
        assert.ok(ui.get("workspace-reason").textContent.includes("Turn All OFF"),ui.get("workspace-reason").textContent);
        assert.ok(ui.get("relationship-guidance").textContent.includes("Turn All OFF"),ui.get("relationship-guidance").textContent);
        await ui.get("workspace-off").listeners.get("click")();await settled();
        await ui.get("channel-"+ch+"-output-off").listeners.get("click")();await settled();
        assert.ok(ui.requests.every(r => r.method==="GET"));
      }
      assert.equal(ui.get("read-status").disabled, false);
       assert.equal(chooseBus(ui).disabled,false);
    }
    ui.get("workspace-manage-relationship").listeners.get("click")();
    assert.equal(ui.get("workspace-title").textContent, "Dual Channel Status");
    assert.equal(ui.get("workspace-relationship").hidden, true);
     ui.get("category-operating-mode").listeners.get("click")();
    ui.get("language").listeners.get("click")();
    assert.ok(ui.get("workspace-relationship-status").textContent.includes("通道關係"));
    if (requiresGroup) {
      assert.ok(ui.get("relationship-guidance").textContent.includes("全部關閉"));
      openWorkspace(ui,"dual-channel","group-output");
      const walk=n=>[n,...(n.children??[]).flatMap(walk)];
      const off=walk(ui.get("workspace-extra-actions")).find(n=>n.textContent.includes("全部關閉")&&n.listeners?.has("click"));
      assert.equal(off.disabled,false);
      openWorkspace(ui,"output","output");
    }
    const previous = ui.context.readback;
    ui.context.readback = Object.fromEntries(Object.entries(previous).map(([key, entry]) =>
      [key, {...entry, state: "stale"}]));
    ui.peer.get("message")();
    await settled();
    assert.equal(ui.get("relationship-guidance").hidden, true);
    assert.equal(ui.get("workspace-relationship").hidden, true);
    assert.equal(ui.get("workspace-off").disabled,false);
    ui.context.readback = {};
    ui.peer.get("focus")();
    await settled();
    assert.equal(ui.get("relationship-guidance").hidden, true);
    assert.equal(ui.get("workspace-relationship").hidden, true);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
  const independent = browser({selection: {planning_model: "keysight-33512b", readback: {
    "1:advanced": available({advanced_mode: "CW", settings: {}}),
    "2:advanced": available({advanced_mode: "CW", settings: {}}),
    topology: available({frequency_coupling: {enabled: false}, voltage_coupling: false,
      channel_status: {"1": {tracking: "off", combine_source: "none"},
        "2": {tracking: "off", combine_source: "none"}}}),
  }}});
  await settled();
  assert.equal(independent.get("relationship-status").textContent, "Independent");
  assert.equal(independent.get("relationship-guidance").hidden, true);
  assert.equal(independent.get("workspace-relationship").hidden, true);
  const partial = browser({selection: {mode: "live", resource: "fixture",
    detected_model: "keysight-33512b", authorized: false, readback: {
      "1:advanced": available({advanced_mode: "AM", settings: {source: "ch2"}}),
    }}});
  await settled();
  assert.equal(partial.get("relationship-guidance").hidden, false);
  assert.equal(partial.get("relationship-status").textContent, "CH2 → CH1 Other-channel modulation · Partial");
  assert.equal(partial.get("workspace-off").disabled, false);
  assert.equal(partial.get("workspace-on").disabled, true);
  assert.ok(partial.requests.every(r => r.method === "GET"));
});

test("explicit output actions and trigger obey mode, authorization and unknown-state rules", async () => {
  const live = browser({ selection: { mode: "live", resource: "fixture",
    detected_model: "keysight-33521b", authorized: false },
    lostPath: "/api/jobs", rejectMutation: true });
  await settled();
  assert.equal(live.get("workspace-on").disabled, true);
  assert.equal(live.get("workspace-off").disabled, false);
  const liveTrigger=chooseBus(live);
  assert.equal(liveTrigger.disabled,true);
  await live.get("workspace-on").listeners.get("click")();
  await liveTrigger.listeners.get("click")();
  assert.equal(live.requests.filter(r => r.method === "POST").length, 0);
  await live.get("workspace-off").listeners.get("click")();
  await settled();
  const off = JSON.parse(live.requests.find(r => r.method === "POST").body);
  assert.deepEqual(off.arguments, {channel: 1, enabled: false, confirm_output: false});

  const sim = browser({ lostPath: "/api/jobs", rejectMutation: true });
  await settled();
  assert.equal(sim.get("workspace-on").disabled, false);
  await sim.get("workspace-on").listeners.get("click")();
  await settled();
  const on = JSON.parse(sim.requests.find(r => r.method === "POST").body);
  assert.deepEqual(on.arguments, {channel: 1, enabled: true, confirm_output: true});
  const simTrigger=chooseBus(sim);
  assert.equal(simTrigger.disabled,false);
  await simTrigger.listeners.get("click")();
  await settled();
  const trigger=JSON.parse(sim.requests.filter(r=>r.method==="POST").at(-1).body);
  assert.equal(trigger.action,"trigger");assert.equal(trigger.arguments,undefined);

  const dry = browser({ selection: { mode: "dry-run" } });
  await settled();
  assert.equal(dry.get("workspace-on").disabled, true);
  assert.equal(dry.get("workspace-off").disabled, true);
  assert.equal(chooseBus(dry).disabled,true);
});

test("latest successful result is separate from history selection and current draft", async () => {
  const good = { ...completed, model_id: "keysight-33521b", channel: 1, sequence: 1 };
  const failed = { ...good, job_id: "failed-job", sequence: 2, status: "failed",
    result: null, error: {code: "fixture_error"} };
  const ui = browser({ job: good, activeJob: null, complete: good, draftField: true,
    selection: { latest_results: {"configure-sine:1": good.job_id} } });
  ui.setJobs([failed, good]);
  ui.setDetail(failed.job_id, failed);
  await settled();
  assert.ok(ui.get("latest-result").textContent.includes("Applied"));
  ui.field.value = "3333";
  ui.get("sine-form").listeners.get("input")();
  const initialLatest = ui.get("latest-result").textContent;
  ui.get("history").children[0].children[0].children[0].listeners.get("click")();
  await settled();
  assert.ok(ui.get("result").textContent.includes("fixture_error"));
  assert.equal(ui.get("latest-result").textContent, initialLatest);
  assert.equal(ui.field.value, "3333");
  assert.equal(ui.requests.filter(r => r.method === "POST").length, 0);
});

test("latest results wait for confirmed context and ignore late detail during recovery", async () => {
  const good = { ...completed, mode: "live", model_id: "keysight-33521b", channel: 1,
    sequence: 1, result: {executed: true, frequency_hz: 2222} };
  const live = { mode: "live", resource: "TCPIP::fixture::INSTR", detected_model: "keysight-33521b",
    authorized: true, latest_results: {"configure-sine:1": good.job_id} };
  for (const [id, value] of [["mode", "simulate"], ["expected-model", "keysight-33512b"],
    ["clear-resource", ""], ["authorized", false]]) {
    const ui = browser({job: good, activeJob: null, complete: good, draftField: true,
      selection: live, lostPath: id === "authorized" ? "/api/authorization" : "/api/context",
      failRecovery: true});
    await settled();
    assert.ok(ui.get("latest-result").textContent.includes("2.222 kHz"));
    ui.field.value = "3333";
    ui.get("sine-form").listeners.get("input")();
    if (id === "clear-resource") ui.get(id).listeners.get("click")();
    else {
      if (id === "authorized") ui.get(id).checked = value;
      else ui.get(id).value = value;
      ui.get(id).listeners.get("change")();
    }
    await settled();
    assert.equal(ui.get("apply").disabled, true);
    assert.equal(ui.get("latest-result").textContent, "Result context not confirmed.");
    ui.get("language").listeners.get("click")();
    await settled();
    assert.ok(!ui.get("latest-result").textContent.includes("2.222 kHz"));
    ui.get("history").children[0].children[0].children[0].listeners.get("click")();
    await settled();
    assert.ok(ui.get("result").textContent.includes("2222"));
    assert.ok(!ui.get("latest-result").textContent.includes("2.222 kHz"));
    if (id !== "authorized") ui.context.latest_results = {};
    ui.recover();
    ui.peer.get("focus")();
    await settled();
    assert.equal(ui.get("latest-result").textContent.includes("2.222 kHz"), id === "authorized");
    if (id === "authorized") assert.equal(ui.field.value, "3333");
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);
  }

  // Observation contains a summary, not a result. Hold the detail response
  // while a context change has an uncertain outcome.
  const {result, ...snapshot} = good;
  const ui = browser({selection: {...live, latest_results: {}}, lostPath: "/api/context",
    failRecovery: true});
  await settled();
  ui.setJobs([snapshot]);
  ui.setDetail(good.job_id, good);
  ui.context.latest_results = live.latest_results;
  const release = ui.holdDetail(good.job_id);
  ui.peer.get("message")();
  await settled();
  assert.ok(ui.requests.some(r => r.url === "/api/jobs/" + good.job_id));
  ui.get("mode").value = "simulate";
  ui.get("mode").listeners.get("change")();
  await settled();
  release();
  await settled();
  assert.equal(ui.get("latest-result").textContent, "Result context not confirmed.");
  ui.context.latest_results = {};
  ui.recover();
  ui.peer.get("focus")();
  await settled();
  assert.equal(ui.get("latest-result").textContent, "Run this command to show the latest successful result for the current execution context.");
  assert.equal(ui.requests.filter(r => r.method === "POST" && r.url !== "/api/reconcile").length, 1);

  // A peer's re-identification can invalidate latest references without
  // changing the selection or numeric revision.
  const peer = browser({selection: {...live, latest_results: {}}});
  await settled();
  peer.setJobs([snapshot]);
  peer.setDetail(good.job_id, good);
  peer.context.latest_results = live.latest_results;
  const releasePeer = peer.holdDetail(good.job_id);
  peer.peer.get("message")();
  await settled();
  assert.ok(peer.requests.some(r => r.url === "/api/jobs/" + good.job_id));
  peer.context.latest_results = {};
  peer.peer.get("message")();
  await settled();
  releasePeer();
  await settled();
  assert.equal(peer.get("latest-result").textContent, "Run this command to show the latest successful result for the current execution context.");
  assert.ok(peer.requests.every(r => r.method === "GET"));
});

test("channel shortcuts open the unified mode and preserve locked settings", async () => {
  const available = data => ({state: "available", data});
  const cases = [
    ["SIN","CW",{}], ["SIN","AM",{}], ["SQU","BURST",{burst_mode:"counted"}],
    ["SQU","BURST",{burst_mode:"gated"}], ["SIN","SWEEP",{}], ["SIN","LIST",{}], ["ARB","CW",{}],
  ];
  for (const [fn,mode,settings] of cases) {
    const ui = browser({selection: {planning_model: "keysight-33512b", readback: {
      "2:basic": available({function: fn, output_state: "off"}),
      "2:advanced": available({advanced_mode: mode, settings}),
    }}});
    await settled();
    const shortcuts = () => ui.get("basic-channels").children[1].children.at(-1).children;
    shortcuts()[0].listeners.get("click")();
    assert.equal(shortcuts().length,3);
    assert.equal(shortcuts()[2].children.filter(b=>!b.hidden).length,1);
    assert.equal(ui.get("channel-2-output-on").hidden,false);
    assert.equal(ui.get("channel-2-output-off").hidden,true);
    assert.equal(ui.get("workspace-title").textContent,fn==="ARB"?"Arbitrary Waveform":"Waveform Setup");
    if(fn!=="ARB") assert.equal(ui.get("operating-family").value,mode==="BURST"?"burst":mode==="SWEEP"||mode==="LIST"?"sweep":mode==="AM"?"modulation":"cw");
    assert.equal(ui.get("channel").value, "2");
    assert.equal(ui.get("workspace-channel").hidden, false);
    assert.equal(ui.document.activeElement, ui.get("workspace-title"));
    assert.equal(ui.get("workspace-title").scrolledIntoView, true);
    shortcuts()[1].listeners.get("click")();
    assert.equal(ui.get("workspace-title").textContent, "Output Setup");
    assert.equal(ui.get("workspace-channel").hidden, false);
    assert.equal(ui.requests.filter(r => r.method === "POST").length, 0);
  }
  const unknown = browser({selection: {readback: {
    "1:advanced": {state: "stale", data: {advanced_mode: "AM", settings: {}}},
  }}});
  await settled();
  unknown.get("basic-channels").children[0].children.at(-1).children[0].listeners.get("click")();
  assert.equal(unknown.get("workspace-title").textContent,"Waveform Setup");
  for (const state of ["running", "cancel_requested"]) {
    const activeJob = {...running, status: state, channel: 1, cancellable: false};
    const ui = browser({job: activeJob, draftField: true,
      selection: {planning_model: "keysight-33512b"}});
    await settled();
    ui.field.value = "3333";
    ui.get("sine-form").listeners.get("input")();
    const shortcuts = ui.get("basic-channels").children[1].children.at(-1).children.slice(0,2);
    for (const button of shortcuts) {
      assert.equal(button.disabled, true);
      button.listeners.get("click")();
    }
    assert.equal(ui.get("channel").value, "1");
    assert.equal(ui.field.value, "3333");
    assert.equal(ui.get("apply").title, state === "running"
      ? "Another job is active." : "Waiting for the active job to stop.");
    assert.equal(ui.requests.filter(r => r.method === "POST").length, 0);
  }
});

test("selected read marks the requested source reading and result labels reflect action semantics", async () => {
  for (const [action, source] of [["status", "basic"], ["readback-advanced", "advanced"]]) {
    const activeJob = {...running, action, channel: 2};
    const ui = browser({job: activeJob, selection: {planning_model: "keysight-33512b"}});
    await settled();
    assert.ok(ui.get("readback").children[1].textContent.includes(
      (source === "basic" ? "Waveform" : "Operating Mode") + ": — · Reading"));
    assert.ok(!ui.get("readback").children[0].textContent.includes("Reading"));
  }
  const cases = [
    ["dual-channel-status", "dual-channel", "dual-channel-status", "simulate", true, "Readback"],
    ["dual-channel-status", "dual-channel", "dual-channel-status", "dry-run", false, "Planned"],
    ["trigger","operating-mode","operating-mode","simulate",true,"Executed"],
    ["read-errors", "system", "diagnostics", "simulate", undefined, "Drain result"],
    ["output", "output", "output", "simulate", true, "Applied"],
    ["configure-sine","operating-mode","operating-mode","simulate",true,"Applied"],
    ["status", "channel-status", "status", "simulate", undefined, "Readback"],
    ["read-settings", "operating-mode", "operating-mode", "simulate", undefined, "Readback"],
  ];
  for (const [action, cat, key, mode, executed, label] of cases) {
    const channel = ["output", "configure-sine", "status", "read-settings"].includes(action) ? 1 : null;
    const job = {...completed, action, mode, channel, result: {executed,
      ...(action === "configure-sine" ? {refresh: {ok: false}} : {})}};
    const latestKey = channel ? action + ":" + channel : action;
    const ui = browser({job, activeJob: null, complete: job, selection: {
      mode, planning_model: "keysight-33512b", latest_results: {[latestKey]: job.job_id},
    }});
    await settled();
    ui.get("category-"+cat).listeners.get("click")();
    const command = ui.get("command-list").children.flatMap(panel => panel.children)
      .find(button => button.id === "command-" + key);
    command.listeners.get("click")();
    if(action==="trigger") chooseBus(ui);
    await settled();
    assert.ok(ui.get("latest-result").textContent.includes(label+" ·"));
    ui.get("history").children[0].children[0].children[0].listeners.get("click")();
    await settled();
    assert.ok(ui.get("result-summary").textContent.includes(label));
    const json = ui.get("result").textContent;
    const before = ui.requests.length;
    await ui.get("copy-result").listeners.get("click")();
    assert.equal(ui.clipboardWrites.at(-1), json);
    ui.get("language").listeners.get("click")();
    await settled();
    const localized = {Readback: "讀回", Planned: "已規劃", Executed: "已執行",
      "Drain result": "錯誤佇列讀取結果", Applied: "已套用"}[label];
    assert.ok(ui.get("result-summary").textContent.includes(localized));
     assert.ok(ui.get("latest-result").textContent.includes(localized + " · "
      + (mode === "dry-run" ? "僅規劃" : "模擬")));
    if (action === "configure-sine") assert.ok(ui.get("result-summary").textContent.includes("未能完整更新讀回狀態"));
    assert.equal(ui.get("copy-status").textContent, "已複製");
    assert.equal(ui.get("result").textContent, json);
    assert.equal(ui.get("result-panel").open, true);
    ui.get("language").listeners.get("click")();
    assert.ok(ui.get("result-summary").textContent.includes(label));
     assert.ok(ui.get("latest-result").textContent.includes(label + " · "
      + (mode === "dry-run" ? "Dry-run" : "Simulate")));
    assert.equal(ui.get("copy-status").textContent, "Copied");
    assert.equal(ui.get("result").textContent, json);
    assert.equal(ui.requests.length, before);
  }
});

test("selected read preserves unaffected sources and stale companion is not confirmed", async () => {
  const available = data => ({state: "available", data});
  const baseline = {
    "1:basic": available({function: "SIN", output_state: "off"}),
    "2:basic": available({function: "SIN", output_state: "off"}),
    "1:advanced": available({advanced_mode: "CW", settings: {}}),
    "2:advanced": available({advanced_mode: "CW", settings: {}}),
    topology: available({frequency_coupling: {enabled: false}, voltage_coupling: false,
      channel_status: {"1": {tracking: "off", combine_source: "none"},
        "2": {tracking: "off", combine_source: "none"}}}),
  };
  for (const action of ["status", "readback-advanced", "dual-channel-status"]) {
    const job = {...running, action, channel: action === "dual-channel-status" ? null : 1};
    const ui = browser({job, selection: {planning_model: "keysight-33512b", readback: baseline}});
    await settled();
    assert.ok(ui.get("readback").children[1].textContent.includes("Output: OFF"));
    assert.ok(ui.get("readback").children[1].textContent.includes("Operating Mode: Continuous · Available"));
    assert.equal(ui.get("live-state").textContent, "Simulate · Partial");
    if (action === "status") assert.equal(ui.get("relationship-status").textContent, "Independent");
    assert.equal(ui.get("workspace-off").disabled, true);
  }
  const ui = browser({selection: {planning_model: "keysight-33512b", readback: {
    ...baseline,
    "2:basic": available({function: "DC", output_state: "off"}),
    "2:advanced": {...available({advanced_mode: "AM", settings: {source: "ch1"}}), state: "stale"},
    topology: {...baseline.topology, state: "stale"},
  }}});
  await settled();
  assert.ok(ui.get("readback").children[1].textContent.includes("Operating Mode: AM · Stale"));
  assert.equal(ui.get("live-state").textContent, "Simulate · Partial");
  assert.equal(ui.get("relationship-guidance").hidden, true);
  ui.get("basic-channels").children[1].children.at(-1).children[0].listeners.get("click")();
  assert.equal(ui.get("workspace-title").textContent,"Waveform Setup");
  assert.equal(ui.get("channel").value, "2");
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

test("empty copy and focused numeric wheel do not mutate data", async () => {
  const ui = browser({draftField: true});
  await settled();
  assert.equal(ui.get("copy-result").disabled, true);
  await ui.get("copy-result").listeners.get("click")();
  assert.equal(ui.clipboardWrites.length, 0);
  assert.equal(ui.get("copy-status").textContent, "");
  for (const id of ["sine-form", "max-reads"]) {
    const target = {type: "number"};
    let prevented = false;
    const event = {target, preventDefault() { prevented = true; }};
    ui.document.activeElement = null;
    ui.get(id).listeners.get("wheel")(event);
    assert.equal(prevented, false);
    ui.document.activeElement = target;
    ui.get(id).listeners.get("wheel")(event);
    assert.equal(prevented, true);
  }
  assert.ok(ui.requests.every(r => r.method === "GET"));
});

test("selected detail copy failure relocalizes without refetching or changing JSON", async () => {
  const ui = browser({job: completed, activeJob: null, complete: completed, clipboardError: true});
  await settled();
  ui.get("history").children[0].children[0].children[0].listeners.get("click")();
  await settled();
  const json = ui.get("result").textContent;
  const before = ui.requests.length;
  await ui.get("copy-result").listeners.get("click")();
  assert.equal(ui.get("copy-status").textContent, "Copy failed");
  ui.get("language").listeners.get("click")();
  assert.equal(ui.get("copy-status").textContent, "複製失敗");
  assert.equal(ui.get("result").textContent, json);
  assert.equal(ui.requests.length, before);
});


test("shared editor covers admitted carrier shapes and omits inapplicable fields", () => {
  const basic = ["sine", "square", "ramp", "triangle", "pulse", "dc", "noise", "prbs"];
  const actions = basic.map(name => "configure-" + name);
  const meta = {settings_metadata: {
    advanced_modes_by_waveform: {
      sine: ["am", "fm", "pm", "fsk", "bpsk", "sum", "burst", "sweep", "list-sweep"],
      square: ["am", "fm", "pm", "fsk", "bpsk", "sum", "burst", "sweep", "list-sweep"],
      ramp: ["am", "fm", "pm", "fsk", "bpsk", "sum", "burst", "sweep", "list-sweep"],
      triangle: ["am", "fm", "pm", "fsk", "bpsk", "sum", "burst", "sweep", "list-sweep"],
      pulse: ["am", "pwm", "sum", "burst"], prbs: ["burst"], dc: [], noise: [],
    },
    modulation_sources: {configurable_by_channel: {"1": ["internal", "ch2"], "2": ["internal", "ch1"]}},
  }};
  for (const name of basic) {
    const entry = {key: name, category: "waveform", actions: ["configure-" + name]};
    const result = editorApi.payload(entry, name, editorApi.defaults(entry, name), meta, "simulate", 1);
    assert.equal(result.action, "configure-" + name);
    assert.equal(result.args.channel, 1);
    if (name === "dc") assert.deepEqual(result.args, {channel: 1, load: 50, voltage_v: .1});
    if (name === "pulse") assert.ok(!("duty_cycle_percent" in result.args));
    if (["noise", "dc", "prbs"].includes(name)) assert.ok(!("phase_deg" in result.args));
  }
  for (const key of ["am", "fm", "pm", "fsk", "bpsk", "pwm", "sum"]) {
    const entry = {key, advanced: key, category: "modulation", actions};
    const carriers = editorApi.carriers(entry, meta);
    assert.ok(carriers.length);
    for (const carrier of carriers) {
      const draft = editorApi.defaults(entry, carrier);
      const request = editorApi.payload(entry, carrier, draft, meta, "simulate", 1);
      assert.ok(request.args[key]);
      if (["am", "fm", "pm", "pwm", "sum"].includes(key)) {
        draft.source = "ch2";
        const other = editorApi.payload(entry, carrier, draft, meta, "simulate", 1);
        assert.equal(other.args[key].source, "ch2");
        assert.ok(!("shape" in other.args[key]));
        assert.ok(!("modulation_frequency_hz" in other.args[key]));
        assert.equal(editorApi.payload(entry, carrier, draft, meta, "live", 1).args[key].source, "ch2");
      }
    }
  }
  const counted = {key: "counted", advanced: "burst", category: "burst", actions};
  const draft = editorApi.defaults(counted, "sine");
  const omitted = editorApi.payload(counted, "sine", draft, meta, "simulate", 1).args.burst;
  assert.ok(!("trigger_delay_s" in omitted));
  draft.delay_enabled = true;
  assert.equal(editorApi.payload(counted, "sine", draft, meta, "simulate", 1).args.burst.trigger_delay_s, 0);
  assert.equal(editorApi.payload(counted, "sine", draft, meta, "live", 1).args.burst.trigger_delay_s, 0);
  for (const [input, factor, expected] of [
    ["0", 1e-9, 0], ["4", 1e-9, 4e-9], ["8", 1e-9, 8e-9], ["12", 1e-9, 12e-9],
    ["28", 1e-9, 28e-9], ["100", 1e-9, 100e-9], ["1000", 1e-9, 1e-6],
    [".012", 1e-6, 12e-9], ["1.2e-8", 1, 12e-9], ["1", 1e-9, 1e-9],
  ]) {
    const delay = editorApi.scaleDecimal(input, factor);
    assert.equal(delay, expected);
    assert.equal(editorApi.scaleDecimal(delay, factor, true), Number(input));
    for (const entry of [counted, {key: "frequency-sweep", category: "sweep"}]) {
      const values = {...editorApi.defaults(entry, "sine"), delay_enabled: true, trigger_delay_s: delay};
      const result = editorApi.payload(entry, "sine", values, meta, "simulate", 1);
      if (expected === 1e-9) assert.equal(result, null);
      else {
        assert.equal((result.args.burst ?? result.args).trigger_delay_s, expected);
        const live = editorApi.payload(entry, "sine", values, meta, "live", 1).args;
        assert.equal((live.burst ?? live).trigger_delay_s, expected);
      }
    }
  }
  for (const [input, factor, expected] of [
    ["12", 1e3, 12000], ["3.3", .001, .0033], ["8.4", 1e-9, 8.4e-9], ["0.1", 1, .1],
  ]) assert.equal(editorApi.scaleDecimal(input, factor), expected);
  draft.trigger_source = "bus";
  const bus = editorApi.payload(counted, "sine", draft, meta, "simulate", 1).args.burst;
  assert.ok(!("period_s" in bus) && !("trigger_timer_s" in bus));
  const gated = {...counted, key: "gated"};
  assert.deepEqual(editorApi.payload(gated, "sine", draft, meta, "simulate", 1).args.burst,
    {start_phase_deg: 0, polarity: "normal", mode: "gated"});
  const liveAm = {key: "am", advanced: "am", category: "modulation", actions};
  const amDraft = {...editorApi.defaults(liveAm, "sine"), shape: "square"};
  assert.equal(editorApi.payload(liveAm, "sine", amDraft, meta, "live", 1).args.am.shape, "square");
  const phaseDraft = {...editorApi.defaults(counted, "sine"), start_phase_deg: 90};
  assert.equal(editorApi.payload(counted, "sine", phaseDraft, meta, "live", 1).args.burst.start_phase_deg, 90);
  const sweepEntry = {key: "frequency-sweep", category: "sweep", actions: ["configure-sine-sweep"]};
  const sweepDraft = {...editorApi.defaults(sweepEntry, "sine"), trigger_source: "external"};
  assert.equal(editorApi.payload(sweepEntry, "sine", sweepDraft, meta, "live", 1).args.trigger_source, "external");
  for (const key of ["frequency-sweep", "list-sweep"]) {
    const entry = {key, category: "sweep", actions: ["configure-sine-sweep"]};
    const d = editorApi.defaults(entry, "sine");
    d.trigger_source = "bus"; d.frequencies_hz = [1000, 2000, 1000];
    const req = editorApi.payload(entry, "sine", d, meta, "simulate", 1);
    assert.ok(!("frequency_hz" in req.args));
    if (key === "list-sweep") {
      assert.deepEqual(req.args.frequencies_hz, [1000, 2000, 1000]);
      assert.ok(!("dwell_s" in req.args));
    }
  }
});

test("voltage forms, output updates and readback copy preserve explicit draft semantics", () => {
  const sine = {key: "sine", category: "waveform", actions: ["configure-sine"]};
  const d = editorApi.defaults(sine, "sine");
  d.amplitude_vpp = 2; d.offset_v = .25;
  d.voltage_form = "levels";
  editorApi.convertForm(d, "voltage_form", "amplitude");
  assert.equal(d.high_level_v, 1.25); assert.equal(d.low_level_v, -.75);
  d.voltage_form = "amplitude";
  editorApi.convertForm(d, "voltage_form", "levels");
  assert.equal(d.amplitude_vpp, 2); assert.equal(d.offset_v, .25);
  const raw = {function: "SIN", settings: {amplitude: -30, amplitude_unit: "DBM",
    high_level_v: .4, low_level_v: -.2, load: 50}};
  const values = editorApi.readbackValues(sine, "sine", raw);
  const copied = editorApi.mergeReadback(sine, "sine", d, values, null, "simulate", 1);
  assert.equal(copied.voltage_form, "levels"); assert.equal(copied.high_level_v, .4);
  assert.equal(copied.amplitude_vpp, 2);
  const output = {key: "output-setup", category: "output"};
  const od = editorApi.defaults(output, null);
  assert.equal(editorApi.payload(output, null, od, null, "simulate", 1), null);
  const read = editorApi.mergeReadback(output, null, od,
    {voltage_limit_low: -.5, voltage_limit_high: .5, polarity: "inverted"}, null, "simulate", 1);
  assert.equal(read.voltage_limit_low, -.5);
  assert.equal(read.update_voltage_limit_low, false);
  read.update_polarity = true;
  assert.deepEqual(editorApi.payload(output, null, read, null, "simulate", 1).args,
    {channel: 1, polarity: "inverted"});
  for (const mode of ["simulate", "live"]) {
    for (const [load, expected] of [
      ["50", 50], ["100", 100], ["75.5", 75.5], ["1", 1], ["10000", 10000],
      ["1e2", 100], ["high-z", "high-z"], [100, 100],
      ["", 123], ["invalid", 123], ["0", 123], ["10001", 123], [null, 123], [undefined, 123],
    ]) {
      const record = mode === "simulate" ? {settings: {load}} : {load};
      const incoming = editorApi.readbackValues(output, null, record);
      const original = {...od, load_ohm: 123};
      const next = editorApi.mergeReadback(output, null, original, incoming, null, mode, 1);
      assert.equal(next.update_load, false);
      assert.equal(editorApi.payload(output, null, next, null, mode, 1), null);
      const selected = {...original, update_load: true};
      const copied = editorApi.mergeReadback(output, null, selected, incoming, null, mode, 1);
      assert.deepEqual(editorApi.payload(output, null, copied, null, mode, 1).args,
        {channel: 1, load: expected});
      assert.equal(copied.update_polarity, false);
    }
    for (const load of ["50", "high-z", "75.5"]) {
      const incoming = editorApi.readbackValues(sine, "sine", {settings: {load}});
      assert.equal(incoming.load, load === "75.5" ? undefined : load);
    }
  }
});

test("theoretical preview is bounded and distinguishes frequency, timing and unknown data", () => {
  const sine = {frequency_hz: 1000, amplitude_vpp: .1, offset_v: 0, phase_deg: 0};
  const model = previewApi.build("configure-sine", sine);
  assert.ok(Math.abs(model.value(.00025) - .05) < 1e-12);
  const high = previewApi.build("configure-sine", {...sine, frequency_hz: 30e6});
  const samples = previewApi.samples(high, 0, 1, 10000000);
  assert.equal(samples.length, 2048);
  assert.ok(samples.every(p => p.low === -.05 && p.high === .05));
  assert.equal(previewApi.build("configure-sine", {...sine, frequency_hz: ""}), null);
  assert.equal(previewApi.build("configure-sine", {...sine, burst: {mode: "gated", start_phase_deg: 0}}, "timing"), null);
  const am = previewApi.build("configure-sine", {...sine, am: {modulation_frequency_hz: 10, depth_percent: 0}});
  assert.ok(Math.abs(am.value(.00025) - .025) < 1e-12);
  for (const am_type of ["normal", "dssc"]) {
    const modulated = previewApi.build("configure-sine", {
      frequency_hz: 1e6, amplitude_vpp: 2, offset_v: .2,
      am: {modulation_frequency_hz: 1, shape: "sine", depth_percent: 100, am_type},
    });
    const trough = am_type === "normal" ? .75 : .5;
    const interval = modulated.bounds(trough - .0005, trough + .0005);
    assert.ok(interval[0] > .196 && interval[1] < .204, interval);
    const crest = modulated.bounds(.2495, .2505);
    assert.ok(crest[0] < -.79 && crest[1] > 1.19);
  }
  // The integrated source phase is continuous across cycles and retains
  // non-zero mean for asymmetric Square; Ramp supports arbitrary symmetry.
  for (const other of [
    {kind: "square", duty_cycle_percent: 25},
    {kind: "ramp", symmetry_percent: 30},
    {kind: "pulse", pulse_width_s: .025, leading_edge_s: .001, trailing_edge_s: .002},
  ]) {
    Object.assign(other, {frequency_hz: 10, amplitude_vpp: .1, offset_v: 0});
    const args = {...sine, fm: {source: "ch2", deviation_hz: 100}};
    const signal = previewApi.build("configure-sine", args, "signal", other);
    assert.ok(signal && Number.isFinite(signal.value(.123)));
    assert.ok(previewApi.build("configure-sine", args, "source", other));
    assert.ok(previewApi.build("configure-sine", args, "carrier", other));
  }
  const squareSource = {kind: "square", frequency_hz: 10, amplitude_vpp: .1, offset_v: 0,
    duty_cycle_percent: 25};
  const fm = previewApi.build("configure-sine", {...sine, frequency_hz: 101,
    fm: {source: "ch2", deviation_hz: 10}}, "signal", squareSource);
  // One 0.1 s source cycle integrates to -0.05 s at 25% duty.
  assert.ok(Math.abs(fm.value(.1) - .05 * Math.sin(2 * Math.PI * 9.6)) < 1e-12);
  const list = previewApi.build("configure-sine-list-sweep", {frequencies_hz: [1000, 2000, 1000], trigger_source: "bus"});
  assert.equal(list.xUnit, "step"); assert.equal(list.value(2.5), 1000);
  const log = previewApi.build("configure-sine-sweep", {start_frequency_hz: 100, stop_frequency_hz: 10000,
    sweep_time_s: 2, hold_time_s: 1, return_time_s: 1, spacing: "logarithmic", trigger_source: "immediate"});
  assert.ok(Math.abs(log.value(1) - 1000) < 1e-9);
  assert.ok(Math.abs(log.value(3.5) - 5050) < 1e-9);
  for (const trigger_delay_s of [undefined, 0, 2]) {
    const sweep = previewApi.build("configure-sine-sweep", {start_frequency_hz: 1000,
      stop_frequency_hz: 2000, sweep_time_s: 1, hold_time_s: 0, return_time_s: 0,
      spacing: "linear", trigger_source: "bus",
      ...(trigger_delay_s === undefined ? {} : {trigger_delay_s})});
    assert.equal(sweep.timeOrigin, "sweep-start");
    assert.equal(sweep.triggerDelay, trigger_delay_s ?? null);
    assert.equal(sweep.duration, 1);
    assert.equal(sweep.value(.5), 1500);
  }
  assert.equal(list.timeOrigin, undefined);
});

test("waveform navigation and explicit read preserve other settings", async () => {
  const ui = browser({acceptReads:true,confirmGroupOn:()=>true,selection: {readback: {
    "1:waveform": {state: "available", data: {function: "SIN", settings: {
      frequency_hz: 3333, amplitude: .2, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0, load: 50}}},
    "1:advanced": {state: "available", data: {advanced_mode: "CW", settings: {}}},
  }}});
  await settled();
  const requests = ui.requests.length;
  ui.field.value = "2222"; ui.get("sine-form").listeners.get("input")();
  await readEditor(ui);
  assert.equal(ui.field.value, "3333");
  chooseMode(ui,"cw","square");
  assert.equal(ui.field.value, "1000");
  ui.field.value = "4321"; ui.get("sine-form").listeners.get("input")();
  chooseMode(ui,"cw","sine");
  assert.equal(ui.field.value, "3333");
  ui.get("preview-source-readback").listeners.get("click")();
  assert.ok(ui.get("preview-note").textContent.includes("Theoretical"));
  assert.equal(ui.get("editor-reset").listeners.has("click"),false);
  assert.equal(ui.get("editor-use").listeners.has("click"),false);
  chooseMode(ui,"cw","square");
  assert.equal(ui.field.value,"4321");
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,1);
});

test("counted burst timing uses delay and period for PRBS bits and periodic cycles", () => {
  for (const kind of ["prbs", "sine"]) {
    const args = {bit_rate_bps: 1e6, frequency_hz: 1e6, amplitude_vpp: .1, offset_v: 0,
      burst: {mode: "counted", count: 100, start_phase_deg: 0, trigger_delay_s: .0002}};
    for (const [trigger_source, periodKey] of [["immediate", "period_s"], ["timer", "trigger_timer_s"], ["bus", null]]) {
      const burst = {...args.burst, trigger_source, ...(periodKey ? {[periodKey]: .001} : {})};
      const model = previewApi.build("configure-" + kind, {...args, burst}, "timing");
      assert.equal(model.value(0), 0);
      assert.equal(model.value(.0002), 1);
      assert.equal(model.value(.00031), 0);
      assert.ok(model.duration >= (periodKey ? .001 : .0003));
    }
  }
});

test("invalid cross-field settings cannot be copied or previewed", () => {
  const model = {settings_metadata: {limits: {
    voltage_by_load: {
      "50": {amplitude_vpp: [.001, 10], offset_v: [-5, 5], peak_limit_v: 5},
      "high-z": {amplitude_vpp: [.002, 20], offset_v: [-10, 10], peak_limit_v: 10},
    },
    pulse_min_width_s: 16e-9, edge_time_s: [8.4e-9, 1e-6], frequency_hz: [1e-6, 30e6],
    prbs_bit_rate_bps: [.001, 50e6], duty_cycle_percent: [.01, 99.99], sum_amplitude_percent: [0, 100],
    trigger_delay_s: [0, 1000], trigger_delay_step_s: 4e-9,
    ramp_triangle_max_frequency_hz: 200000, fsk_hop_frequency_hz: [1e-6, 30e6],
    fm_deviation_hz: [1e-6, 15e6], fm_upper_frequency_margin_hz: 100000,
    counted_burst_max_sine_square_frequency_hz: 6e6, counted_burst_min_timed_carrier_rate_hz: .002001,
    sweep_time_s_by_spacing: {linear: [.001, 8000], logarithmic: [.001, 500]},
  }}};
  const sine = {key: "sine", category: "waveform"};
  const original = editorApi.defaults(sine, "sine");
  const copied = editorApi.mergeReadback(sine, "sine", original,
    {load: "50", voltage_form: "amplitude", amplitude_vpp: 8, offset_v: 4}, model, "simulate", 1);
  assert.equal(copied, original);
  const pulse = {key: "pulse", category: "waveform"};
  const p = {...editorApi.defaults(pulse, "pulse"), pulse_width_s: 16e-9, edge_time_s: 1e-6};
  assert.equal(editorApi.payload(pulse, "pulse", p, model, "simulate", 1, {preview: true}), null);
  const square = {key: "square", category: "waveform"};
  const s = {...editorApi.defaults(square, "square"), frequency_hz: 20e6, duty_cycle_percent: 10};
  assert.equal(editorApi.payload(square, "square", s, model, "simulate", 1, {preview: true}), null);
  const pwm = {key: "pwm", category: "modulation"};
  const w = {...editorApi.defaults(pwm, "pulse"), pulse_width_s: 100e-9, deviation_s: 95e-9};
  assert.equal(editorApi.payload(pwm, "pulse", w, model, "simulate", 1, {preview: true}), null);
  const counted = {key: "counted", category: "burst"};
  const gated = {key: "gated", category: "burst"};
  const sweep = {key: "frequency-sweep", category: "sweep"};
  const validDraft = (entry, carrier, patch, valid) => {
    const values = {...editorApi.defaults(entry, carrier), ...patch};
    for (const preview of [false, true]) {
      assert.equal(Boolean(editorApi.payload(entry, carrier, values, model, "simulate", 1, {preview})), valid);
    }
  };
  for (const carrier of ["sine", "prbs"]) {
    const rate = carrier === "sine" ? 1000 : 1e6;
    const boundary = 5 / rate + 1e-6;
    for (const [trigger_source, period] of [["immediate", "period_s"], ["timer", "trigger_timer_s"]]) {
      validDraft(counted, carrier, {trigger_source, [period]: 5 / rate}, false);
      validDraft(counted, carrier, {trigger_source, [period]: boundary}, true);
    }
    validDraft(counted, carrier, {trigger_source: "bus", period_s: 0}, true);
    for (const entry of [counted, gated]) {
      validDraft(entry, carrier, {start_phase_deg: .05}, false);
      validDraft(entry, carrier, {start_phase_deg: -45.1}, true);
      const draft = editorApi.defaults(entry, carrier);
      const incoming = {start_phase_deg: .05, ...(carrier === "sine" ? {frequency_hz: 2000} : {bit_rate_bps: 2e6})};
      const copied = editorApi.mergeReadback(entry, carrier, draft, incoming, model, "simulate", 1);
      assert.equal(copied.start_phase_deg, draft.start_phase_deg);
      assert.equal(carrier === "sine" ? copied.frequency_hz : copied.bit_rate_bps, carrier === "sine" ? 2000 : 2e6);
      assert.equal(copied.delay_enabled, false);
    }
  }
  for (const carrier of ["sine", "square", "ramp", "triangle"]) {
    validDraft(sweep, carrier, {spacing: "logarithmic", sweep_time_s: 500, hold_time_s: 1}, false);
    validDraft(sweep, carrier, {spacing: "logarithmic", sweep_time_s: 499, hold_time_s: 1}, true);
    validDraft(sweep, carrier, {trigger_source: "timer", trigger_timer_s: .5}, false);
    validDraft(sweep, carrier, {trigger_source: "timer", trigger_timer_s: 1}, true);
    validDraft(sweep, carrier, {delay_enabled: true, trigger_delay_s: 1e-9}, false);
    validDraft(sweep, carrier, {delay_enabled: true, trigger_delay_s: 12e-9}, true);
  }
  validDraft(counted, "sine", {delay_enabled: true, trigger_delay_s: 1e-9}, false);
  for (const carrier of ["sine", "square"]) {
    for (const trigger_source of ["immediate", "timer", "bus", "external"]) {
      for (const frequency_hz of [6e6, 6000001, 10e6]) {
        validDraft(counted, carrier, {trigger_source, frequency_hz}, frequency_hz === 6e6);
      }
    }
    validDraft(gated, carrier, {frequency_hz: 10e6}, true);
    const draft = editorApi.defaults(counted, carrier);
    const copied = editorApi.mergeReadback(counted, carrier, draft, {frequency_hz: 10e6}, model, "simulate", 1);
    assert.equal(copied.frequency_hz, draft.frequency_hz);
  }
  for (const trigger_source of ["immediate", "timer", "bus", "external"]) {
    for (const frequency_hz of [.002, .002001]) {
      validDraft(counted, "sine", {trigger_source, frequency_hz, period_s: 8000, trigger_timer_s: 8000},
        frequency_hz >= .002001 || !["immediate", "timer"].includes(trigger_source));
    }
  }
  const fsk = {key: "fsk", category: "modulation"};
  const fm = {key: "fm", category: "modulation"};
  for (const carrier of ["sine", "square", "ramp", "triangle"]) {
    const maximum = ["ramp", "triangle"].includes(carrier) ? 200000 : 30e6;
    for (const hop_frequency_hz of [maximum, maximum + 1]) {
      validDraft(fsk, carrier, {hop_frequency_hz}, hop_frequency_hz === maximum);
    }
    for (const deviation_hz of [100000, 100001, 150000]) {
      validDraft(fm, carrier, {frequency_hz: maximum, deviation_hz}, deviation_hz === 100000);
    }
    validDraft(fm, carrier, {frequency_hz: 1000, deviation_hz: 1001}, false);
    validDraft(fm, carrier, {frequency_hz: 1000, deviation_hz: 1000}, true);
    const fskDraft = editorApi.defaults(fsk, carrier);
    const fskCopy = editorApi.mergeReadback(fsk, carrier, fskDraft,
      {hop_frequency_hz: maximum + 1}, model, "simulate", 1);
    assert.equal(fskCopy.hop_frequency_hz, fskDraft.hop_frequency_hz);
    const fmDraft = {...editorApi.defaults(fm, carrier), frequency_hz: maximum};
    const fmCopy = editorApi.mergeReadback(fm, carrier, fmDraft,
      {deviation_hz: 150000}, model, "simulate", 1);
    assert.equal(fmCopy.deviation_hz, fmDraft.deviation_hz);
  }

  // Use the same payload gate for Apply, Preview and Readback Copy.
  const checkCopy = (entry, carrier, initial, incoming, accepted) => {
    const draft = {...editorApi.defaults(entry, carrier), ...initial};
    const next = editorApi.mergeReadback(entry, carrier, draft, incoming, model, "simulate", 1);
    if (accepted) {
      for (const [key, value] of Object.entries(incoming)) assert.deepEqual(next[key], value);
      assert.ok(editorApi.payload(entry, carrier, next, model, "simulate", 1));
    } else assert.equal(next, draft);
  };
  for (const entry of [{key: "prbs", category: "waveform"}, counted, gated]) {
    const initial = {bit_rate_bps: 50e6, trigger_source: "bus", edge_time_s: 20e-9};
    for (const edge_time_s of [8.4e-9, 20e-9, 21e-9, 1e-6]) {
      const accepted = edge_time_s <= 20e-9;
      validDraft(entry, "prbs", {...initial, edge_time_s}, accepted);
      checkCopy(entry, "prbs", initial, {edge_time_s}, accepted);
    }
  }
  for (const [entry, settings] of [[fm, {deviation_hz: 10e6}], [fsk, {hop_frequency_hz: 20e6}]]) {
    const initial = {frequency_hz: 10e6, ...settings, duty_cycle_percent: 50};
    for (const duty_cycle_percent of [20, 31.99, 32, 50, 68, 68.01, 80]) {
      const accepted = duty_cycle_percent >= 32 && duty_cycle_percent <= 68;
      validDraft(entry, "square", {...initial, duty_cycle_percent}, accepted);
      checkCopy(entry, "square", initial, {duty_cycle_percent}, accepted);
    }
    validDraft(entry, "sine", initial, true);
  }
  const sum = {key: "sum", category: "modulation"};
  for (const carrier of ["sine", "square", "ramp", "triangle", "pulse"]) {
    for (const [load, amplitude_vpp, offset_v, boundary] of [
      ["50", 8, 0, 25], ["50", 8, 1, 0], ["high-z", 16, 0, 25], ["high-z", 16, 2, 0],
    ]) {
      for (const voltage_form of ["amplitude", "levels"]) {
        const initial = {load, amplitude_vpp, offset_v, voltage_form,
          high_level_v: offset_v + amplitude_vpp / 2, low_level_v: offset_v - amplitude_vpp / 2,
          amplitude_percent: boundary};
        for (const amplitude_percent of [boundary, boundary + 1, 50]) {
          const accepted = amplitude_percent === boundary;
          validDraft(sum, carrier, {...initial, amplitude_percent}, accepted);
          checkCopy(sum, carrier, initial, {amplitude_percent}, accepted);
        }
      }
    }
  }
  const list = {key: "list-sweep", category: "sweep"};
  for (const carrier of ["sine", "square", "ramp", "triangle"]) {
    for (const spacing of ["linear", "logarithmic"]) {
      const initial = {spacing, start_frequency_hz: 1000, stop_frequency_hz: 2000};
      for (const stop_frequency_hz of [500, 1000, 2000]) {
        const accepted = stop_frequency_hz !== 1000;
        validDraft(sweep, carrier, {...initial, stop_frequency_hz}, accepted);
        checkCopy(sweep, carrier, initial, {stop_frequency_hz}, accepted);
      }
    }
    validDraft(list, carrier, {frequencies_hz: [1000, 1000, 500]}, true);
  }
  // Output partial updates must never select unrequested fields.
  const output = {key: "output-setup", category: "output"};
  const pair = {update_voltage_limit_low: true, update_voltage_limit_high: true};
  const state = {update_voltage_limits_enabled: true};
  for (const [patch, expected] of [
    [{update_voltage_limit_low: true}, null],
    [{update_voltage_limit_high: true}, null],
    [pair, {channel: 1, voltage_limit_low: -1, voltage_limit_high: 1}],
    [{...pair, update_load: true}, null],
    [{...pair, update_load: true, ...state, voltage_limits_enabled: true},
      {channel: 1, load: 50, voltage_limit_low: -1, voltage_limit_high: 1, voltage_limits_enabled: true}],
    [{update_load: true, ...state}, {channel: 1, load: 50, voltage_limits_enabled: false}],
    [state, {channel: 1, voltage_limits_enabled: false}],
    [{...state, voltage_limits_enabled: true}, null],
    [{update_load: true}, {channel: 1, load: 50}],
    [{...pair, voltage_limit_low: 0, voltage_limit_high: .001}, {channel: 1, voltage_limit_low: 0, voltage_limit_high: .001}],
    [{...pair, voltage_limit_low: 0, voltage_limit_high: .0009}, null],
  ]) {
    const draft = {...editorApi.defaults(output, null), ...patch};
    const payload = editorApi.payload(output, null, draft, model, "simulate", 1);
    assert.deepEqual(payload?.args ?? null, expected);
  }
  const pm = {key: "pm", category: "modulation"};
  const base = editorApi.defaults(pm, "sine");
  for (const frequency_hz of [100, 200, 201]) {
    const draft = {...base, frequency_hz, modulation_frequency_hz: 10};
    const valid = frequency_hz > 200;
    assert.equal(Boolean(editorApi.payload(pm, "sine", draft, model, "simulate", 1)), valid);
    assert.equal(Boolean(editorApi.payload(pm, "sine", draft, model, "simulate", 1, {preview: true})), valid);
    const copied = editorApi.mergeReadback(pm, "sine", base,
      {frequency_hz, source: "internal", shape: "sine", modulation_frequency_hz: 10},
      model, "simulate", 1);
    assert.equal(copied.frequency_hz, valid ? frequency_hz : base.frequency_hz);
    assert.equal(Boolean(previewApi.build("configure-sine", {
      frequency_hz, amplitude_vpp: .1, offset_v: 0,
      pm: {modulation_frequency_hz: 10, deviation_deg: 45},
    })), valid);
  }
});

test("sweep preview labels trigger delay separately from sweep time without issuing jobs", async () => {
  const ui = browser({selection: {readback: {
    "1:waveform": {state: "available", data: {function: "SIN", settings: {
      frequency_hz: 1000, amplitude: .1, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0, load: 50}}},
    "1:advanced": {state: "available", data: {advanced_mode: "SWEEP", settings: {
      start_frequency_hz: 1000, stop_frequency_hz: 2000, sweep_time_s: 1, hold_time_s: 0,
      return_time_s: 0, spacing: "linear", trigger_source: "bus", trigger_delay_s: 2}}},
  }}});
  await settled();
  const before = ui.requests.length;
  chooseMode(ui,"sweep","linear");
  const note = () => ui.get("preview-note").textContent;
  assert.ok(note().includes("Time zero is the sweep start"));
  assert.ok(note().includes("Stored trigger delay is unknown"));
  const field = ui.get("editor-delay_enabled");
  field.checked = true; ui.get("sine-form").listeners.get("input")({target: field});
  assert.ok(note().includes("Trigger delay (s): 0"));
  const wrap = ui.get("editor-fields").children.find(label => label.children[1]?.children[0]?.id === "editor-trigger_delay_s").children[1];
  const [delay] = wrap.children;
  assert.equal(wrap.children.length,1);
  delay.value="1.2e-8";ui.get("sine-form").listeners.get("input")({target:delay});
  assert.ok(note().includes("Trigger delay (s): 1.2e-8"));
  assert.equal(ui.get("apply").disabled, false);
  delay.value="1e-9";ui.get("sine-form").listeners.get("input")({target:delay});
  assert.equal(ui.get("apply").disabled, true);
  assert.ok(note().includes("Preview unavailable"));
  ui.get("preview-source-readback").listeners.get("click")();
  assert.ok(note().includes("Trigger delay (s): 2"));
  ui.get("language").listeners.get("click")();
  assert.ok(note().includes("時間零點為掃頻開始"));
  assert.ok(note().includes("觸發延遲（秒）： 2"));
  assert.equal(ui.requests.length, before);
});

test("system information shows selected model without internal metadata and preview range protects focused numbers", async () => {
  const ui = browser();
  await settled();
  const before = ui.requests.length;
  ui.get("category-system").listeners.get("click")();
  ui.get("command-information").listeners.get("click")();
  const info=ui.get("workspace-info").textContent;
  assert.ok(info.includes("33521B"));
  assert.ok(info.includes("Planning model"));
  assert.ok(info.includes("Simulate"));
  assert.ok(!info.includes("manifest") && !info.includes("33512B") && !info.includes("HTTP/JSON"));
  assert.equal(ui.get("workspace-execute").disabled,false);
  assert.equal(ui.get("workspace-execute").textContent,"Read system information");
  assert.equal(ui.requests.length, before);
  for (const key of ["start", "end", "low", "high"]) {
    const field = ui.get("preview-" + key);
    field.type = "number"; field.focus();
    let prevented = false;
    field.listeners.get("wheel")({target: field, preventDefault() { prevented = true; }});
    assert.ok(prevented);
  }
});

test("system information reads explicitly in simulation and retains only context-scoped successful information", async () => {
  const open = ui => {
    ui.get("category-system").listeners.get("click")();
    ui.get("command-information").listeners.get("click")();
  };
  for (const [mode,detected,enabled] of [["simulate",null,true],["dry-run",null,false],
    ["live",null,false],["live","keysight-33521b",true]]) {
    const ui=browser({lostPath:"/api/jobs",rejectMutation:true,selection:{mode,detected_model:detected,
      resource:mode==="live"?"TCPIP::fixture::INSTR":""}});
    await settled();open(ui);
    assert.equal(ui.get("workspace-execute").className,"secondary");
    assert.equal(ui.get("workspace-execute").disabled,!enabled);
    if(enabled) {
      ui.get("workspace-execute").listeners.get("click")();await settled();
      const requests=ui.requests.filter(r=>r.method==="POST" && r.url==="/api/jobs");
      assert.equal(requests.length,1);
      assert.deepEqual(JSON.parse(requests[0].body),{revision:1,action:"system-information-snapshot"});
      assert.ok(ui.get("latest-result").textContent.includes("current execution context"));
    }
  }
  const job={...completed,job_id:"info-record",action:"system-information-snapshot",mode:"simulate",
    model_id:"keysight-33512b",completed_at:"2026-12-04T01:00:00Z",result:{model_id:"keysight-33512b",channel_count:2}};
  const ui=browser({job,complete:job,activeJob:null,selection:{planning_model:"keysight-33512b",
    latest_results:{"system-information-snapshot":job.job_id},readback:{"1:basic":{state:"available",
      last_success_at:"2026-12-05T01:00:00Z",data:{function:"SIN"}}}}});
  await settled();open(ui);await settled();
  const visible=ui.get("latest-result").textContent;
  assert.ok(visible.includes("33512B") && visible.includes("Channels2"));
  assert.ok(visible.includes(new Date(job.completed_at).toLocaleString("en-GB",{hour12:false})));
  assert.ok(!visible.includes(new Date("2026-12-05T01:00:00Z").toLocaleString("en-GB",{hour12:false})));
  assert.equal(ui.get("workspace-info").textContent,"");
  ui.get("language").listeners.get("click")();
  assert.ok(ui.get("latest-result").textContent.includes("模擬型號"));
  ui.context.planning_model="keysight-33521b";ui.context.latest_results={};ui.context.revision++;
  ui.peer.get("message")();await settled();
  assert.ok(ui.get("workspace-info").textContent.includes("33521B"));
  assert.ok(!ui.get("latest-result").textContent.includes("33512B"));
});

test("Sync workspace shows the latest successful operation rather than an older configuration", async () => {
  const off = {job_id: "sync-off-result", sequence: 3, action: "sync-output", mode: "simulate",
    context_revision: 1, status: "finished", revision: 3, result: {executed: true, sync_state: "off"}};
  const config = {...off, job_id: "sync-config-result", sequence: 2, action: "configure-sync",
    result: {executed: true, source_channel: 1}};
  for (const mode of ["live", "simulate"]) {
    const previous = mode === "simulate";
    const currentOff = {...off, mode};
    const failed = {...currentOff, job_id: "sync-failed", sequence: 4, status: "failed",
      result: null, error: {code: "fixture_failure"}};
    const ui = browser({selection: {mode,
      ...(mode === "live" ? {resource: "TCPIP::fixture::INSTR", detected_model: "keysight-33521b"} : {}),
      latest_results: {
        "sync-output": currentOff.job_id, ...(previous ? {"configure-sync": config.job_id} : {})
      }
    }});
    ui.setJobs(previous ? [failed, currentOff, config] : [currentOff]);
    ui.setDetail(currentOff.job_id, currentOff);
    await settled();
    ui.get("category-trigger-sync").listeners.get("click")();
    ui.get("command-sync-output").listeners.get("click")();
    await settled();
    assert.ok(ui.get("latest-result").textContent.includes("OFF"));
  }
});


test("known other-channel FM previews attribute Source and Carrier to the correct channel", async () => {
  for (const receiver of ["1", "2"]) {
    const source = receiver === "1" ? "2" : "1";
    const ui = browser({selection: {planning_model: "keysight-33512b", readback: {
      [source + ":waveform"]: {state: "available", data: {function: "SQU", settings: {
        frequency_hz: 10, amplitude: .2, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0,
        duty_cycle_percent: 25, load: 50}}},
      [source + ":advanced"]: {state: "available", data: {advanced_mode: "CW", settings: {}}},
    }}});
    await settled();
    const before = ui.requests.length;
    ui.get("channel").value = receiver;
    ui.get("channel").listeners.get("change")();
    chooseMode(ui,"modulation","fm");
    const input = ui.get("editor-source");
    input.value = "ch" + source;
    ui.get("sine-form").listeners.get("input")({target: input});
    for (const view of ["source", "carrier", "signal"]) {
      ui.get("preview-view").value = view;
      ui.get("preview-view").listeners.get("change")();
      const note = ui.get("preview-note").textContent;
      assert.ok(note.startsWith("CH" + (view === "source" ? source : receiver) + " · "), note);
    }
    assert.equal(ui.requests.length, before);
  }
});

test("minimum voltage forms, observed-only load, and pulse tolerance preserve valid settings", () => {
  const sine = {key: "sine", category: "waveform"};
  const model = {settings_metadata: {limits: {
    voltage_by_load: {"50": {amplitude_vpp: [.001, 10], offset_v: [-5, 5], peak_limit_v: 5},
      "high-z": {amplitude_vpp: [.002, 20], offset_v: [-10, 10], peak_limit_v: 10}},
    pulse_min_width_s: 16e-9, edge_time_s: [8.4e-9, 1e-6], frequency_hz: [1e-6, 30e6],
  }}};
  for (const [load, amplitude_vpp, offset_v] of [["50", .001, 1], ["50", .001, 4], ["high-z", .002, 4]]) {
    const draft = {...editorApi.defaults(sine, "sine"), load, amplitude_vpp, offset_v};
    draft.voltage_form = "levels";
    editorApi.convertForm(draft, "voltage_form", "amplitude");
    assert.ok(editorApi.payload(sine, "sine", draft, model, "simulate", 1));
    draft.voltage_form = "amplitude";
    editorApi.convertForm(draft, "voltage_form", "levels");
    assert.equal(draft.amplitude_vpp, amplitude_vpp);
    assert.equal(draft.offset_v, offset_v);
  }
  const raw = {settings: {load: "75", amplitude: .1, amplitude_unit: "VPP", offset_v: 0,
    frequency_hz: 1000, phase_deg: 0}};
  const observed = editorApi.readbackValues(sine, "sine", raw, undefined, {observed: true});
  assert.equal(observed.load, 75);
  assert.equal(editorApi.readbackValues(sine, "sine", raw).load, undefined);
  assert.equal(editorApi.payload(sine, "sine", observed, model, "simulate", 1), null);
  const request = editorApi.payload(sine, "sine", observed, model, "simulate", 1, {preview: true, observed: true});
  assert.equal(request.args.load, 75);
  assert.ok(previewApi.build(request.action, request.args));
  const pulse = {key: "pulse", category: "waveform"};
  const draft = {...editorApi.defaults(pulse, "pulse"), edge_time_s: 1e-6, pulse_width_s: 1.2499995e-6};
  assert.ok(editorApi.payload(pulse, "pulse", draft, model, "simulate", 1));
  draft.pulse_width_s = 1.249998e-6;
  assert.equal(editorApi.payload(pulse, "pulse", draft, model, "simulate", 1), null);
  // A midpoint within 1 ps of both bounds is not valid when the entire
  // width window itself is inverted by more than 1 ps.
  for (const entry of [pulse, {key: "am", category: "modulation"},
    {key: "sum", category: "modulation"}, {key: "counted", category: "burst"},
    {key: "gated", category: "burst"}]) {
    for (const [edge_time_s, accepted] of [[400e-9, true], [400.0003e-9, true], [400.00064e-9, false]]) {
      const values = {...editorApi.defaults(entry, "pulse"), frequency_hz: 1e6,
        edge_time_s, pulse_width_s: 500e-9};
      for (const preview of [false, true]) {
        assert.equal(Boolean(editorApi.payload(entry, "pulse", values, model, "simulate", 1, {preview})), accepted);
      }
    }
  }
});

test("gated signal retains peaks and nonperiodic other-channel source is independently viewable", () => {
  const args = {frequency_hz: 1000, amplitude_vpp: 1, offset_v: 0,
    burst: {mode: "gated", start_phase_deg: 0, polarity: "normal"}};
  const gated = previewApi.build("configure-sine", args);
  const points = previewApi.samples(gated, 0, 4, 1000);
  assert.equal(Math.min(...points.map(p => p.low)), -.5);
  assert.equal(Math.max(...points.map(p => p.high)), .5);
  const am = {...args, burst: undefined, am: {source: "ch2", depth_percent: 50}};
  for (const other of [{kind: "dc", voltage_v: .1},
    {kind: "noise", amplitude_vpp: .1, offset_v: 0, bandwidth_hz: 1000},
    {kind: "prbs", amplitude_vpp: .1, offset_v: 0, bit_rate_bps: 1e6}]) {
    assert.ok(previewApi.build("configure-sine", am, "source", other));
    assert.equal(previewApi.build("configure-sine", am, "signal", other), null);
  }
});

test("partial readback explicitly identifies retained AM depth", async () => {
  const ui = browser({acceptReads:true,confirmGroupOn:()=>true,selection: {readback: {
    "1:waveform": {state: "available", data: {function: "SIN", settings: {
      frequency_hz: 1000, amplitude: .1, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0, load: 50}}},
    "1:advanced": {state: "available", data: {advanced_mode: "AM", settings: {
      source: "internal", shape: "sine", internal_frequency_hz: 20, depth_percent: 120}}},
  }}});
  await settled();
  chooseMode(ui,"modulation","am");
  const requests = ui.requests.length;
  await readEditor(ui);
  assert.equal(ui.get("editor-depth_percent").value, "50");
  assert.equal(ui.get("editor-modulation_frequency_hz").value, "20");
  assert.ok(ui.get("editor-copy-note").textContent.includes("Depth (%)"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,1);
});

test("list edits restore an editable row focus and localize the fixed unit", async () => {
  const ui = browser();
  await settled();
  const before = ui.requests.length;
  chooseMode(ui,"sweep","list-sweep");
  const list = () => ui.get("editor-fields").children.find(node => node.className === "editor-full editor-list");
  const rows = () => list().children[1].children[0].children[1].children;
  const button = list().children[0].children.at(-1);
  button.focus();
  button.listeners.get("click")();
  assert.equal(ui.document.activeElement.id, "editor-frequencies_hz:3");
  const move = rows()[0].children[2].children[0].children[1];
  move.focus();
  move.listeners.get("click")();
  assert.equal(ui.document.activeElement.id, "editor-frequencies_hz:1");
  const remove = rows()[1].children[2].children[0].children[2];
  remove.focus();
  remove.listeners.get("click")();
  assert.equal(ui.document.activeElement.id, "editor-frequencies_hz:1");
  ui.get("language").listeners.get("click")();
  assert.equal(rows()[0].children[1].children[0].children.length,1);
  assert.ok(ui.get("editor-frequencies_hz:0").attributes["aria-label"].includes("Hz"));
  assert.ok(ui.get("editor-help-frequencies_hz").textContent.includes("有序頻率點清單"));
  assert.equal(ui.get("editor-frequencies_hz:0").attributes["aria-describedby"],"editor-help-frequencies_hz");
  assert.equal(ui.requests.length, before);
});

test("readback preview remains usable after an output resistance change", async () => {
  const ui = browser({acceptReads:true,confirmGroupOn:()=>true,selection: {readback: {
    "1:waveform": {state: "available", data: {function: "SIN", settings: {
      frequency_hz: 1000, amplitude: .1, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0, load: "75"}}},
    "1:advanced": {state: "available", data: {advanced_mode: "CW", settings: {}}},
  }}});
  await settled();
  const before = ui.requests.length;
  ui.get("preview-source-readback").listeners.get("click")();
  assert.ok(ui.get("preview-note").textContent.includes("Theoretical"));
  assert.equal(ui.get("editor-load").value, "50");
  await readEditor(ui);
  assert.ok(ui.get("editor-copy-note").textContent.includes("Load (75 Ω → 50 Ω)"));
  assert.equal(ui.get("editor-load").value, "50");
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,1);
  for (const amplitude_unit of ["VRMS", "DBM"]) {
    const incoming = {function: "SIN", settings: {frequency_hz: 2000, amplitude: 1, amplitude_unit, load: 50}};
    const omitted = {};
    const values = editorApi.readbackValues({key: "sine", category: "waveform"}, "sine", incoming, undefined, {omitted});
    assert.equal(omitted.voltage_form, "1 " + amplitude_unit);
    assert.equal(values.amplitude_vpp, undefined);
    assert.equal(editorApi.readbackValues({key: "sine", category: "waveform"}, "sine",
      {settings: {...incoming.settings, high_level_v: .4, low_level_v: -.2}}).voltage_form, "levels");
  }
});

test("basic Read Settings obtains active-mode evidence without overwriting draft", async () => {
  for (const mode of ["simulate", "live"]) {
    const ui = browser({selection: {mode, planning_model: "keysight-33512b",
      ...(mode === "live" ? {resource: "TCPIP::fixture::INSTR", detected_model: "keysight-33512b"} : {})},
      lostPath: "/api/jobs", rejectMutation: true});
    await settled();
    ui.get("channel").value = "2";
    ui.get("channel").listeners.get("change")();
    ui.field.value = "2222";
    ui.get("sine-form").listeners.get("input")();
    await ui.get("editor-read").listeners.get("click")();
    const posts = ui.requests.filter(r => r.url === "/api/jobs" && r.method === "POST");
    assert.equal(posts.length, 1);
    const sent = JSON.parse(posts[0].body);
    assert.equal(sent.action, "read-settings");
    assert.deepEqual(sent.arguments, {channel: 2});
    assert.equal(ui.field.value, "2222");
  }
  const w = {state: "available", data: {function: "SIN", settings: {
    frequency_hz: 3333, amplitude: .2, amplitude_unit: "VPP", offset_v: 0, phase_deg: 0, load: 50}}};
  const ui = browser({selection: {readback: {"1:waveform": w}}});
  await settled();
  ui.get("preview-source-readback").listeners.get("click")();
  assert.ok(ui.get("preview-note").textContent.includes("Preview unavailable"));
  for (const [state, advanced_mode, available] of [["available", "CW", true],
    ["stale", "CW", false], ["available", "AM", false]]) {
    ui.context.readback = {"1:waveform": w, "1:advanced": {state, data: {advanced_mode, settings: {}}}};
    ui.peer.get("focus")();
    await settled();
    assert.equal(ui.get("preview-note").textContent.includes("Theoretical"), available);
  }
});

test("modulated interval bounds retain local extrema without inventing opposite peaks", () => {
  const a = {frequency_hz: 1000, amplitude_vpp: 1, offset_v: 0};
  const common = {modulation_frequency_hz: 1, source: "internal", shape: "sine"};
  for (const [action, args] of [
    ["configure-sine", {...a, fm: {...common, deviation_hz: 10}}],
    ["configure-sine", {...a, pm: {...common, deviation_deg: 1}}],
    ["configure-sine", {...a, fsk: {rate_hz: 1, hop_frequency_hz: 2000}}],
    ["configure-sine", {...a, bpsk: {rate_hz: 1, phase_shift_deg: 180}}],
    ["configure-pulse", {...a, pulse_width_s: .0001, edge_time_s: 1e-8,
      pwm: {...common, deviation_s: 1e-6}}],
    ["configure-sine", {...a, am: {...common, depth_percent: 50}}],
    ["configure-sine", {...a, sum: {...common, amplitude_percent: 10}}],
    ["configure-sine", a],
  ]) {
    const model = previewApi.build(action, args);
    const lo = .00055, hi = .00081;
    const [point] = previewApi.samples(model, lo, hi, 1);
    assert.ok(point.high < 0, JSON.stringify(point));
    for (let i = 0; i <= 100; i++) {
      const v = model.value(lo + (hi - lo) * i / 100);
      assert.ok(v >= point.low - 1e-10 && v <= point.high + 1e-10);
    }
    if (action === "configure-pulse") assert.deepEqual([point.low, point.high], [-.5, -.5]);
  }
  const bpsk = previewApi.build("configure-sine", {...a, bpsk: {rate_hz: 1, phase_shift_deg: 180}});
  const crossing = bpsk.bounds(.4999, .5001);
  assert.ok(crossing[0] < 0 && crossing[1] <= 1e-10);
  assert.equal(previewApi.samples(bpsk, 0, 1000, 100000).length, 2048);
  const extreme = previewApi.build("configure-sine", {...a,
    bpsk: {rate_hz: 1, phase_shift_deg: 180}});
  assert.ok(extreme.bounds((Number.MAX_SAFE_INTEGER - 4) / 2, Number.MAX_SAFE_INTEGER / 2).every(Number.isFinite));
  const pwm = previewApi.build("configure-pulse", {...a, pulse_width_s: .0001, edge_time_s: 1e-8,
    pwm: {...common, deviation_s: 1e-6}});
  assert.ok(pwm.bounds(.000099, .000101)[1] > .4);
  const detail = previewApi.build("configure-sine", {...a, fsk: {rate_hz: 1, hop_frequency_hz: 2000}}, "detail");
  assert.deepEqual(detail.bounds(.1, .2), [1000, 1000]);
  assert.deepEqual(detail.bounds(.49, .51), [1000, 2000]);
});

test("periodic preview preserves peaks at large absolute phase boundaries", () => {
  // A sawtooth discontinuity must retain its one-sided limits even when
  // the absolute phase's floating-point spacing exceeds a fixed epsilon.
  for (const symmetry_percent of [100, 0]) {
    const a = {frequency_hz: 100000, amplitude_vpp: 1, offset_v: 0, symmetry_percent};
    for (const options of [{fm: {source: "internal", shape: "sine",
      modulation_frequency_hz: 1, deviation_hz: 1}}, {fsk: {rate_hz: 1, hop_frequency_hz: 100001}}, {}]) {
      const model = previewApi.build("configure-ramp", {...a, ...options});
      for (const base of [20, 0, -20]) {
        const lo = base + .000008, hi = base + .000011;
        const [point] = previewApi.samples(model, lo, hi, 1);
        assert.ok(point.low <= -.5 + 1e-8 && point.high >= .5 - 1e-8, JSON.stringify(point));
        for (let i = 0; i <= 100; i++) {
          const v = model.value(lo + (hi - lo) * i / 100);
          assert.ok(v >= point.low - 1e-10 && v <= point.high + 1e-10);
        }
      }
    }
  }
  // A boundary at the start excludes the preceding side, and an interval
  // wholly inside one segment must not invent the opposite peak.
  for (const cycle of [0, 2000000, -2000000]) {
    for (const [kind, args, expected] of [
      ["ramp", {symmetry_percent: 100}, [-1, -.5]],
      ["ramp", {symmetry_percent: 0}, [.5, 1]],
      ["square", {duty_cycle_percent: 50}, [1, 1]],
    ]) {
      assert.deepEqual(previewApi.periodicBounds(kind, cycle, cycle + .25, args), expected);
      assert.deepEqual(previewApi.periodicBounds(kind, cycle - .1, cycle, args), [-1, 1]);
    }
    assert.deepEqual(previewApi.periodicBounds("square", cycle + .25, cycle + .5, {}), [-1, 1]);
    assert.deepEqual(previewApi.periodicBounds("square", cycle + .5, cycle + .75, {}), [-1, -1]);
    assert.deepEqual(previewApi.periodicBounds("triangle", cycle + .4, cycle + .6, {}), [
      Math.min(previewApi.shape("triangle", cycle + .4), previewApi.shape("triangle", cycle + .6)), 1]);
    assert.deepEqual(previewApi.periodicBounds("sine", cycle + .55, cycle + .81, {}).slice(0, 1), [-1]);
    const pulse = {frequency_hz: 100000, pulse_width_s: 1e-6, leading_edge_s: 10e-9, trailing_edge_s: 20e-9};
    assert.deepEqual(previewApi.periodicBounds("pulse", cycle + .2, cycle + .4, pulse), [-1, -1]);
    assert.deepEqual(previewApi.periodicBounds("pulse", cycle - .01, cycle + .01, pulse), [-1, 1]);
  }
});


test("joint workspaces retain explicit group and coupling payloads and open Live", async () => {
  let accept = false;
  const prompts = [];
  const ui = browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},
    lostPath:"/api/jobs",rejectMutation:true,
    confirmGroupOn: message => { prompts.push(message); return accept; }});
  await settled();
  const open = (category,key) => {
    ui.get("category-"+category).listeners.get("click")();
    ui.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-"+key).listeners.get("click")();
  };
  const descendants = node => [node,...(node.children??[]).flatMap(descendants)];
  const button = label => [...descendants(ui.get("workspace-info")),...descendants(ui.get("workspace-extra-actions"))].find(n=>n.textContent===label&&n.listeners?.has("click"));
  const post = () => JSON.parse(ui.requests.filter(x=>x.url==="/api/jobs"&&x.method==="POST").at(-1).body);
  // Revealed actions follow their disclosure in DOM/forward keyboard order.
  for (const key of ["frequency-coupling","voltage-coupling","group-output"]) {
    open("dual-channel",key);
    const toggle=ui.get("stage4-"+key+"-toggle");
    const group=descendants(ui.get("workspace-extra-actions")).find(n=>n.children?.includes(toggle));
    const actions=toggle.attributes["aria-controls"].split(" ").map(id=>ui.get(id));
    const before=ui.requests.length;
    assert.equal(toggle.hidden,false);
    toggle.listeners.get("click")();
    assert.equal(toggle.attributes["aria-expanded"],"true");
    assert.deepEqual(group.children.filter(n=>!n.hidden&&!n.disabled).map(n=>n.id),[toggle.id,...actions.map(n=>n.id)]);
    toggle.listeners.get("click")();
    assert.ok(actions.every(n=>n.hidden));
    assert.equal(ui.requests.length,before);
  }
  open("dual-channel","frequency-coupling");
  assert.equal(button("Enable coupling").disabled,false);
  for (const label of ["Enable coupling","Disable coupling","Update frequency"]) assert.ok(ui.get("workspace-extra-actions").contains(button(label)));
  for (const label of ["Read CH1 settings","Read CH2 settings","Read dual-channel status"]) {
    assert.ok(descendants(ui.get("workspace-read-actions")).some(n=>n.textContent===label&&n.listeners?.has("click")));
  }
  await button("Enable coupling").listeners.get("click")();
  await settled();
  assert.deepEqual(post().arguments,{state:"on",mode:"ratio",reference_channel:1,ratio:1});
  await button("Disable coupling").listeners.get("click")();
  await settled();
  assert.deepEqual(post().arguments,{state:"off"});
  open("dual-channel","group-output");
  assert.ok(descendants(ui.get("workspace-info")).some(n=>
    n.textContent?.includes("Turn All OFF does not require outputs to be OFF first")));
  assert.ok(!descendants(ui.get("workspace-info")).some(n=>
    n.textContent?.includes("Joint configuration requires both")));
  const beforeOn = ui.requests.length;
  await button("Turn All ON").listeners.get("click")();
  await settled();
  assert.equal(ui.requests.length,beforeOn);
  assert.equal(prompts.length,1);
  assert.ok(prompts[0].includes("No output will change"));
  accept = true;
  await button("Turn All ON").listeners.get("click")();
  await settled();
  assert.equal(prompts.length,2);
  assert.equal(ui.requests.filter(x=>x.url==="/api/jobs" && x.method==="POST").length,3);
  assert.deepEqual(post().arguments,{channel:"all",enabled:true,confirm_output:true});
  assert.ok(ui.get("workspace-extra-actions").contains(button("Turn All ON")));
  assert.ok(ui.get("workspace-extra-actions").contains(button("Turn All OFF")));
  await button("Turn All OFF").listeners.get("click")();
  await settled();
  assert.equal(prompts.length,2);
  assert.deepEqual(post().arguments,{channel:"all",enabled:false,confirm_output:false});
  const simulate=browser({selection:{planning_model:"keysight-33512b"},
    lostPath:"/api/jobs",rejectMutation:true,
    confirmGroupOn: message => { prompts.push(message); return accept; }});
  await settled();
  simulate.get("category-dual-channel").listeners.get("click")();
  simulate.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-group-output").listeners.get("click")();
  const groupButton=label=>descendants(simulate.get("workspace-extra-actions")).find(n=>n.textContent===label&&n.listeners?.has("click"));
  accept=false;
  await groupButton("Turn All ON").listeners.get("click")();
  assert.equal(simulate.requests.filter(x=>x.method==="POST").length,0);
  assert.equal(prompts.length,3);
  accept=true;
  await groupButton("Turn All ON").listeners.get("click")();
  await settled();
  const groupPosts=simulate.requests.filter(x=>x.url==="/api/jobs"&&x.method==="POST");
  assert.equal(groupPosts.length,1);
  assert.deepEqual(JSON.parse(groupPosts[0].body).arguments,{channel:"all",enabled:true,confirm_output:true});
  open("dual-channel","tracking");
  assert.equal(ui.get("sine-form").hidden,false);
  assert.equal(ui.get("editor-carrier").children.length,8);
  open("arbitrary","native-sequence");
  assert.equal(ui.get("stage4-sequence-name").value,"TEST_SEQ");
  assert.equal(ui.get("stage4-trigger_source").value,"bus");
  assert.equal(ui.get("workspace-extra-actions").hidden,false);
  assert.ok(descendants(ui.get("workspace-extra-actions")).some(n=>n.textContent==="Run"&&n.listeners?.has("click")));
  assert.ok(descendants(ui.get("workspace-read-actions")).some(n=>n.textContent==="Read catalog"&&n.listeners?.has("click")));
  const count=ui.requests.length;
  button("Add step").listeners.get("click")();
  assert.ok(ui.get("stage4-step-summary-1").textContent.includes("Step 2"));
  assert.equal(ui.document.activeElement,ui.get("stage4-step-summary-1"));
  assert.equal(ui.get("stage4-step-summary-1").scrolledIntoView,true);
  assert.equal(ui.requests.length,count);
  open("arbitrary","arbitrary-memory");
  assert.equal(ui.get("workspace-read-actions").hidden,false);
  assert.ok(descendants(ui.get("workspace-read-actions")).some(n=>n.textContent==="Read catalog"&&n.listeners?.has("click")));
  assert.equal(ui.get("workspace-extra-actions").hidden,true);
  assert.equal(ui.get("workspace-extra-actions").children.length,0);
  assert.equal(button("Clear all").disabled,true);
  ui.get("stage4-clear-memory").open=true;
  ui.get("stage4-clear-memory").listeners.get("toggle")();
  ui.get("stage4-confirm-clear").checked=true;
  ui.get("stage4-confirm-clear").listeners.get("change")();
  assert.equal(button("Clear all").disabled,false);
  await button("Clear all").listeners.get("click")();
  await settled();
  assert.deepEqual(post().arguments,{channel:1,confirm_clear:true});

  const live=browser({selection:{mode:"live",resource:"TCPIP::fixture::INSTR",
    detected_model:"keysight-33512b",authorized:true}});
  await settled();
  live.get("category-dual-channel").listeners.get("click")();
  assert.equal(live.get("workspace-reason").textContent,"");
  live.get("category-arbitrary").listeners.get("click")();
  live.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-native-sequence").listeners.get("click")();
  live.inspect().refresh();
  assert.equal(live.get("workspace-reason").textContent,"");
  assert.ok(live.requests.every(x=>x.method==="GET"));
  const unauthorized=browser({selection:{mode:"live",resource:"TCPIP::fixture::INSTR",
    detected_model:"keysight-33512b",authorized:false}});
  await settled();
  unauthorized.get("category-dual-channel").listeners.get("click")();
  const writeButtons=descendants(unauthorized.get("workspace-extra-actions")).filter(n=>n.listeners?.has("click"));
  assert.ok(writeButtons.some(n=>n.disabled));
  assert.ok(writeButtons.some(n=>!n.disabled)); // Group OFF needs no write authorization.
});

test("tracked editor and arbitrary previews preserve physical units, bounds and unknown timing", () => {
  const entry={key:"tracking",category:"dual-channel",actions:["configure-tracked-waveform"]};
  const model={settings_metadata:{waveforms:["sine","square","ramp","triangle","pulse","dc","noise","prbs"],
    advanced_modes_by_waveform:{sine:["am","fm","burst","sweep","list-sweep"]}}};
  const draft=editorApi.defaults(entry,"sine");
  const basic=editorApi.payload(entry,"sine",draft,model,"simulate",2);
  assert.equal(basic.action,"configure-tracked-waveform");
  assert.equal(basic.args.waveform,"sine");
  assert.equal(basic.args.arguments.channel,2);
  assert.equal(editorApi.payload(entry,"sine",draft,model,"simulate",2,{preview:true}).action,"configure-sine");
  const incoming={tracked_mode:"am",source:"internal",shape:"sine",modulation_frequency_hz:123,
    depth_percent:73,am_type:"normal",frequency_hz:2000,amplitude_vpp:.3,offset_v:.2,
    voltage_form:"amplitude",load:"50"};
  const copied=editorApi.mergeReadback(entry,"sine",draft,incoming,model,"simulate",2);
  assert.equal(copied.tracked_mode,"am");
  assert.equal(copied.modulation_frequency_hz,123);
  assert.equal(copied.depth_percent,73);
  const fm=editorApi.mergeReadback(entry,"sine",copied,{tracked_mode:"fm",source:"internal",
    shape:"sine",modulation_frequency_hz:321,deviation_hz:125},model,"simulate",2);
  assert.equal(fm.tracked_mode,"fm");
  assert.equal(fm.modulation_frequency_hz,321);
  assert.equal(fm.deviation_hz,125);
  draft.tracked_mode="am";
  const mod=editorApi.payload(entry,"sine",draft,model,"simulate",2);
  assert.equal(mod.args.arguments.am.source,"internal");
  draft.source="ch1";
  assert.equal(editorApi.payload(entry,"sine",draft,model,"simulate",2),null);
  draft.source="internal";draft.tracked_mode="list-sweep";
  assert.equal(editorApi.payload(entry,"sine",draft,model,"simulate",2),null);
  const inspection={sample_count:8,min_sample:-1,max_sample:1,preview_representation:"min-max",
    preview:[[0,0],[1,-1],[6,1],[7,0]]};
  const playback={sample_rate_hz:1e6,amplitude_vpp:.2,offset_v:.5};
  const a=previewApi.arbitrary(inspection,playback,"voltage");
  assert.equal(a.duration,8e-6);
  assert.equal(a.low,.4);assert.equal(a.high,.6);
  assert.equal(a.value(1e-6),.4);assert.equal(a.value(6e-6),.6);
  assert.ok(Number.isNaN(a.value(3e-6)));
  assert.equal(a.decimated,true);
  for (const view of ["normalized","voltage"]) {
    const m=previewApi.arbitrary(inspection,playback,view);
    assert.ok(Number.isNaN(m.value(-.25e-6)));
    assert.ok(Number.isNaN(m.value(8e-6)));
    assert.ok(Number.isNaN(m.value(9e-6)));
    assert.ok(Number.isNaN(m.value(2.75e-6)));
    assert.equal(m.value(7.75e-6),view==="normalized"?0:.5);
  }
  for(const name of ["CARDIAC","EXP_RISE","EXP_FALL","GAUSSIAN","HAVERSINE","LORENTZ","D_LORENTZ","NEG_RAMP","SINC"]){
    const built=previewApi.builtin(name,playback,"normalized");
    assert.equal(built.quality,"schematic");
    assert.equal(built.xUnit,"normalized");
  }
  const first=previewApi.build("configure-sine",{frequency_hz:1000,amplitude_vpp:2,offset_v:.5});
  const second=previewApi.build("configure-sine",{frequency_hz:2000,amplitude_vpp:1,offset_v:3});
  const combined=previewApi.combine(first,second,3);
  for(const time of [0,.000125,.00025,.000375,.0005]){
    assert.equal(combined.value(time),first.value(time)+second.value(time)-3);
    assert.ok(Math.abs(previewApi.inverted(first,.5).value(time)-(1-first.value(time)))<1e-12);
  }
  // A complete CSV remains drawable inside every known sample interval;
  // min/max gaps and times outside the half-open duration stay unavailable.
  const full=previewApi.arbitrary({...inspection,preview_representation:"samples",
    preview:[[0,0],[1,-1],[2,0],[3,0],[4,0],[5,0],[6,1],[7,0]]},playback,"normalized");
  const lines=[];
  const transforms=[];
  const ctx={setTransform(...args){transforms.push(args);},clearRect(){},beginPath(){},moveTo(x,y){lines.push([x,y]);},lineTo(x,y){lines.push([x,y]);},
    stroke(){},fillText(){},save(){},rect(){},clip(){},restore(){}};
  const canvas={clientWidth:500,ownerDocument:{defaultView:{devicePixelRatio:1}},getContext:()=>ctx};
  const draw=(m,start,end)=>previewApi.draw(canvas,m,{start,end,low:-2,high:2},{});
  for(const index of [0,1,7]){
    const g=draw(full,(index+.2)/1e6,(index+.8)/1e6);
    assert.ok(g);
    assert.equal(full.value((index+.5)/1e6),index===1?-1:0);
    assert.equal(lines.at(-2)[0],g.left);
    assert.equal(lines.at(-1)[0],g.right);
  }
  for (const dpr of [1,1.25,1.5,2]) {
    canvas.ownerDocument.defaultView.devicePixelRatio=dpr;
    const g=draw(full,.2e-6,.8e-6);
    assert.equal(canvas.width,500*dpr);
    assert.equal(canvas.height,240*dpr);
    assert.deepEqual(transforms.at(-1),[dpr,0,0,dpr,0,0]);
    assert.equal(g.width,500);
    assert.equal(lines.at(-2)[0],g.left);
    assert.equal(lines.at(-1)[0],g.right);
  }
  assert.equal(draw(full,8e-6,9e-6),null);
  assert.equal(draw(a,2.2e-6,2.8e-6),null);
  for (const [action,args] of [
    ["configure-noise",{bandwidth_hz:1000,amplitude_vpp:1,offset_v:0}],
    ["configure-prbs",{bit_rate_bps:1000,pattern:"PN7",edge_time_s:8.4e-9,amplitude_vpp:1,offset_v:0}],
  ]) {
    const m=previewApi.build(action,args);
    const original=previewApi.samples(m,0,1e-8,2);
    const inverted=previewApi.samples(previewApi.inverted(m,0),0,1e-8,2);
    assert.deepEqual(inverted.map(p=>[p.low,p.high,p.value]),
      original.map(p=>[-p.high,-p.low,-p.value]));
  }
  const gated=previewApi.build("configure-sine",{
    frequency_hz:1000,amplitude_vpp:1,offset_v:0,burst:{mode:"gated",start_phase_deg:0},
  });
  assert.equal(previewApi.dual([first,gated]).quality,"schematic");
  assert.equal(previewApi.combine(first,gated,0).quality,"schematic");
  const overlay=previewApi.dual([first,second]);
  assert.equal(overlay.low,Math.min(first.low,second.low));
  assert.equal(overlay.high,Math.max(first.high,second.high));
  const doc={sample_rate_hz:1e6,steps:[{waveform:"A",play_control:"repeat",repeat_count:3},
    {waveform:"B",play_control:"onceWaitTrig"}]};
  const timing=previewApi.sequenceTiming(doc,()=>100);
  assert.ok(Math.abs(timing.steps[0].duration-.0003)<1e-12);
  assert.equal(timing.steps[1].waiting,true);assert.equal(timing.total,null);
  assert.equal(previewApi.sequenceTiming(doc,()=>undefined).steps[0].duration,null);
});

test("Stage 4 workspace previews and confirmed CSV provenance survive unrelated history", async () => {
  const wave=(f,amp,offset)=>({state:"available",data:{function:"SIN",settings:{
    frequency_hz:f,amplitude:amp,amplitude_unit:"VPP",offset_v:offset,phase_deg:0,load:"50"}}});
  const cw={state:"available",data:{advanced_mode:"CW",settings:{}}};
  const topology={state:"available",data:{frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{polarity:"normal",tracking:"off",combine_source:"ch2"},
      "2":{polarity:"normal",tracking:"off",combine_source:"none"}}}};
  const inspection={source_id:"fixture-source-a",sample_count:8,min_sample:-1,max_sample:1,
    preview_representation:"samples",preview:[[0,-1],[7,1]]};
  const catalog={state:"available",data:{names:["WAVE_A"],known_segments:{
    WAVE_A:{...inspection,source_id:"different-source"}}}};
  const ui=browser({selection:{mode:"simulate",planning_model:"keysight-33512b",readback:{
    "1:waveform":wave(1000,2,.5),"2:waveform":wave(2000,1,1),
    "1:advanced":cw,"2:advanced":cw,topology,"1:catalog":catalog}},
    stagedFile:{file_token:"fixture-token",inspection},rejectCsvName:"invalid.csv"});
  await settled();
  const open=(category,key)=>{
    ui.get("category-"+category).listeners.get("click")();
    ui.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-"+key).listeners.get("click")();
  };
  const change=(id,value,event="change")=>{const el=ui.get(id);if(id==="theme"||id==="language"){for(let i=0;i<3&&el.value!==String(value);i++)el.listeners.get("click")();assert.equal(el.value,String(value));return;}el.value=String(value);el.listeners.get(event)();};
  const descendants=n=>[n,...(n.children??[]).flatMap(descendants)];
  const button=label=>[...descendants(ui.get("workspace-info")),...descendants(ui.get("workspace-extra-actions"))].find(n=>n.textContent===label&&n.listeners?.has("click"));
  open("dual-channel","group-output");
  assert.ok(Math.abs(ui.inspect().stage4Preview().traces[0].value(.000125)-1.7071067811865475)<1e-12);
  open("dual-channel","voltage-coupling");
  assert.equal(ui.inspect().stage4Preview(),null);
  assert.equal(ui.get("preview-operation-fields").hidden,true);
  assert.ok(ui.get("preview-note").textContent.includes("Enable voltage coupling"));
  topology.data.voltage_coupling=true;
  const voltage=ui.inspect().stage4Preview();
  assert.ok(voltage && Math.abs(voltage.traces[1].high-.05)<1e-12);
  topology.data.voltage_coupling=false;
  open("dual-channel","frequency-coupling");
  ui.context.readback["1:waveform"]=wave(20e6,2,.5);
  change("stage4-ratio",1000,"input");
  assert.equal(ui.inspect().stage4Preview(),null);
  change("stage4-ratio",1,"input");
  assert.ok(ui.inspect().stage4Preview());
  change("stage4-reference_channel",2);
  change("stage4-ratio",1000,"input");
  assert.ok(ui.inspect().stage4Preview());
  change("stage4-ratio",1000.1,"input");
  assert.equal(ui.inspect().stage4Preview(),null);
  open("arbitrary","arbitrary-waveform");
  // Active Combine is incompatible with independent Arbitrary writes.
  topology.data.channel_status["1"].combine_source = "none";
  ui.inspect().refresh();
  delete ui.context.readback["1:catalog"];
  ui.inspect().refresh();
  assert.ok(descendants(ui.get("latest-result")).some(n=>n.textContent==="Free points: Unknown"));
  const input=ui.get("stage4-file-csv");
  input.files=[{name:"test.csv"}];
  input.focus();
  await input.listeners.get("change")(); await settled();
  assert.equal(ui.document.activeElement,ui.get("stage4-file-csv"));
  assert.ok(ui.document.activeElement !== input);
  assert.ok(descendants(ui.get("latest-result")).some(n=>n.textContent==="Free points: Unknown"));
  const requestCount=ui.requests.length;
  change("language","zh-TW");
  assert.ok(descendants(ui.get("workspace-info")).some(n=>n.textContent?.includes("最小值 -1 · 最大值 1")));
  change("language","en");
  assert.ok(descendants(ui.get("workspace-info")).some(n=>n.textContent?.includes("Min -1 · Max 1")));
  assert.equal(ui.requests.length,requestCount);
  ui.context.readback["1:catalog"]=catalog;
  ui.inspect().refresh();
  // A same-name segment from a different staged input is not proof.
  assert.equal(button("Apply playback").disabled,true);
  ui.get("preview-in").listeners.get("click")();
  assert.equal(ui.get("preview-start").value,"0.000002");
  change("stage4-source","builtin");
  assert.equal(ui.get("preview-start").value,"0");
  assert.equal(ui.get("preview-end").value,"1");
  ui.get("preview-in").listeners.get("click")();
  change("stage4-source","csv");
  assert.equal(ui.get("preview-end").value,"0.000008");
  change("preview-view","voltage");
  assert.equal(ui.get("preview-end").value,"0.000008");
  catalog.data.known_segments.WAVE_A=inspection;
  open("dual-channel","group-output"); open("arbitrary","arbitrary-waveform");
  // Catalog confirmation is enough even without any upload job in history
  // (e.g. a lost response followed by authoritative readback).
  assert.equal(button("Apply playback").disabled,false);
  // The bounded verified upload can be outside the truncated Core list.
  catalog.data.catalog_truncated=true;
  catalog.data.names=["OTHER"];
  open("dual-channel","group-output"); open("arbitrary","arbitrary-waveform");
  assert.equal(button("Apply playback").disabled,false);
  assert.ok(descendants(ui.get("latest-result")).some(n=>n.textContent.includes("Verified upload (outside catalog)")));
  catalog.data.known_segments.WAVE_A={source_id:inspection.source_id,sample_count:8};
  ui.inspect().refresh();
  assert.equal(button("Apply playback").disabled,false);
  change("stage4-source","memory");
  assert.ok(ui.get("stage4-memory").children.some(o=>o.value==="WAVE_A"));
  change("stage4-memory","WAVE_A");
  assert.equal(button("Apply playback").disabled,false);
  change("stage4-source","csv");
  catalog.data.names=["WAVE_A"]; catalog.data.catalog_truncated=false;
  change("stage4-playback-sample-rate",160000001,"input");
  assert.equal(button("Apply playback").disabled,true);
  assert.ok(ui.get("preview-note").textContent.includes("unavailable") ||
    ui.get("preview-note").textContent.includes("Unavailable"));
  const rateId="stage4-playback-sample-rate";
  change(rateId,1e-6,"input");
  assert.equal(Number(ui.get(rateId).min),1e-6);
  assert.equal(Number(ui.get(rateId).max),160e6);
  assert.equal(Number(ui.get(rateId).value),1e-6);
  assert.equal(button("Apply playback").disabled,false);
  change(rateId,5e-7,"input");
  assert.equal(button("Apply playback").disabled,true);
  change(rateId,1e-6,"input");
  assert.equal(button("Apply playback").disabled,false);
  open("dual-channel","group-output");open("arbitrary","arbitrary-waveform");
  assert.equal(Number(ui.get(rateId).min),1e-6);
  assert.equal(Number(ui.get(rateId).value),1e-6);
  change(rateId,1e6,"input");
  catalog.data.known_segments.WAVE_A={...inspection,source_id:"different-source"};
  ui.inspect().refresh();
  // A new workspace render re-evaluates the current catalog.
  open("dual-channel","group-output"); open("arbitrary","arbitrary-waveform");
  assert.equal(button("Apply playback").disabled,true);
  delete catalog.data.known_segments.WAVE_A;
  catalog.data.names=[];
  open("dual-channel","group-output"); open("arbitrary","arbitrary-waveform");
  assert.equal(button("Apply playback").disabled,true);
  catalog.data.names=["WAVE_A"];
  catalog.data.known_segments.WAVE_A=inspection;
  open("dual-channel","group-output"); open("arbitrary","arbitrary-waveform");
  assert.equal(button("Upload CSV").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("name already exists"));
  assert.equal(button("Apply playback").disabled,false);
  const beforeDuplicate=ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length;
  await button("Upload CSV").listeners.get("click")(); await settled();
  assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,beforeDuplicate);
  change("stage4-csv-name","WAVE_B","input");
  assert.equal(button("Upload CSV").disabled,false);
  change("stage4-csv-name","WAVE_A","input");
  assert.equal(button("Upload CSV").disabled,true);
  catalog.state="stale";ui.peer.get("focus")();await settled();
  assert.equal(button("Upload CSV").disabled,false);
  catalog.state="available";ui.peer.get("focus")();await settled();
  assert.equal(button("Upload CSV").disabled,true);
  const replacement=ui.get("stage4-file-csv");
  replacement.files=[{name:"invalid.csv"}];
  replacement.focus();
  const rejected=replacement.listeners.get("change")();
  ui.get("command-filter").focus();
  await rejected; await settled();
  assert.equal(ui.document.activeElement,ui.get("command-filter"));
  assert.equal(button("Upload CSV").disabled,true);
  assert.equal(button("Apply playback").disabled,true);
  assert.ok(!descendants(ui.get("workspace-info")).some(n=>n.textContent?.startsWith("test.csv ·")));
  assert.ok(ui.get("error").textContent.includes("finite number"));

  // A response must not steal focus moved to a newly selected control while
  // the file request was pending, even when that control belongs to a new workspace.
  const sequence={version:1,name:"IMPORTED",sample_rate_hz:1e6,amplitude_vpp:.1,
    offset_v:0,load:"50",trigger_source:"bus",steps:[{waveform:"WAVE_A",play_control:"once"}]};
  for (const [kind,reject,cross,conflict,externalFocus] of [
    ["csv",false,true],["csv",true,true],
    ["sequence",true,false],["sequence",false,false],
    ["csv",true,true,"busy"],["sequence",true,false,"stale_mutation"],
    ["sequence",true,false,"stale_context"],["csv",true,true,"busy",true],
  ]) {
    let release;
    const fileGate=new Promise(resolve=>{release=resolve;});
    const delayed=browser({selection:{planning_model:"keysight-33512b"},
      stagedFile:{file_token:"new-token",inspection},stagedSequence:sequence,
      rejectCsvName:"invalid.csv",rejectSequenceName:"invalid.json",fileGate,simulateFocusLoss:true});
    await settled();
    const go=key=>{
      delayed.get("category-arbitrary").listeners.get("click")();
      delayed.get("command-list").children.flatMap(p=>p.children)
        .find(b=>b.id==="command-"+key).listeners.get("click")();
    };
    go(kind==="csv"?"arbitrary-waveform":"native-sequence");
    const chooser=delayed.get("stage4-file-"+kind);
    chooser.files=[{name:(reject?"invalid":"valid")+(kind==="csv"?".csv":".json")}];
    chooser.focus();
    const operation=chooser.listeners.get("change")();
    if (cross) go("native-sequence");
    const summary=delayed.get("stage4-step-summary-0");
    const focused=externalFocus ? delayed.get("command-filter") : summary;
    focused.focus();
    const peerJob={job_id:"file-peer",action:"read-status",mode:"simulate",context_revision:1,
      status:"running",revision:1,cancellable:false};
    if(conflict==="busy") {
      delayed.context.active_job=peerJob; delayed.setJobs([peerJob]);
    } else if(conflict==="stale_mutation") delayed.context.mutation_epoch++;
    else if(conflict==="stale_context") delayed.context.revision++;
    release(); await operation; await settled();
    const expectedFocus=()=>externalFocus ? focused : delayed.get(
      conflict==="stale_context" ? "workspace-title" : "stage4-step-summary-0");
    assert.equal(delayed.document.activeElement,expectedFocus());
    if(!conflict && (cross||reject)) assert.equal(delayed.document.activeElement,summary);
    assert.ok(delayed.get("stage4-step-summary-0").textContent.includes(
      kind==="sequence"&&!reject?"WAVE_A":"—"));
    assert.equal(delayed.requests.filter(x=>x.method==="POST").length,1);
    if (conflict) assert.ok(delayed.requests.filter(x=>x.url==="/api/observation").length>=2);
    if (conflict==="busy") {
      const stream=delayed.sources.find(s=>s.url.includes("job_id=file-peer"));
      assert.ok(stream);
      const done={...peerJob,status:"finished",revision:2};
      delayed.context.active_job=null; delayed.setJobs([done]);
      delayed.setDetail(done.job_id,{...done,result:{executed:true}});
      stream.emit("finished",done); await settled();
      assert.equal(delayed.document.activeElement,expectedFocus());
      assert.equal(delayed.requests.filter(x=>x.method==="POST").length,1);
      assert.equal(stream.closed,true);
    }
    if (cross) {
      go("arbitrary-waveform");
      const upload=descendants(delayed.get("workspace-info")).find(n=>n.textContent==="Upload CSV" && typeof n.disabled === "boolean");
      assert.equal(upload.disabled,reject);
    }
  }

  // A second tab can replace the token while this tab still holds its draft.
  // A definite rejection must not re-enable the same Upload or Discard.
  for (const [lostPath, rejectCode, label] of [
    ["/api/jobs", "invalid_file_token", "Upload CSV"],
    ["/api/arbitrary/discard", "file_cleanup_error", "Discard staged file"],
  ]) {
    const peer = browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
      stagedFile:{file_token:"old-token",inspection},lostPath,rejectMutation:true,rejectCode});
    await settled();
    peer.get("category-arbitrary").listeners.get("click")();
    peer.get("command-list").children.flatMap(p=>p.children)
      .find(b=>b.id==="command-arbitrary-waveform").listeners.get("click")();
    const file=peer.get("stage4-file-csv");
    file.files=[{name:"old.csv"}];
    await file.listeners.get("change")(); await settled();
    const find=caption=>descendants(peer.get("workspace-info"))
      .find(n=>n.textContent===caption&&n.listeners?.has("click"));
    assert.equal(find("Upload CSV").disabled,false);
    await find(label).listeners.get("click")(); await settled();
    assert.equal(find("Upload CSV").disabled,true);
    assert.equal(find("Discard staged file"),undefined);
    assert.ok(!descendants(peer.get("workspace-info")).some(n=>n.textContent?.startsWith("old.csv ·")));
    assert.equal(peer.requests.filter(x=>x.url===lostPath&&x.method==="POST").length,1);
  }
});


test("Live CSV playback eligibility follows the explicit upload, not simulator provenance", async () => {
  const descendants = n => [n,...(n.children??[]).flatMap(descendants)];
  const inspection={source_id:"live-source-a",sample_count:8,min_sample:-1,max_sample:1,
    preview_representation:"samples",preview:[[0,-1],[7,1]]};
  const entry=data=>({state:"available",data});
  const catalog=entry({names:[],known_segments:{},free_points:100,catalog_truncated:false});
  const basic=entry({function:"SIN",output_state:"off"});
  const advanced=entry({advanced_mode:"CW",settings:{}});
  const topology=entry({frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{tracking:"off",combine_source:"none",output_state:"off"},
      "2":{tracking:"off",combine_source:"none",output_state:"off"}}});
  const ui=browser({selection:{mode:"live",resource:"fixture",backend:"system",
    detected_model:"keysight-33512b",authorized:true,readback:{
      "1:basic":basic,"2:basic":basic,"1:advanced":advanced,"2:advanced":advanced,
      topology,"1:catalog":catalog}},
    stagedFile:{file_token:"live-token",inspection},acceptJobs:true});
  await settled();
  ui.get("category-arbitrary").listeners.get("click")();
  ui.get("command-list").children.flatMap(p=>p.children)
    .find(b=>b.id==="command-arbitrary-waveform").listeners.get("click")();
  const button=label=>[...descendants(ui.get("workspace-info")),
    ...descendants(ui.get("workspace-extra-actions"))]
    .find(n=>n.textContent===label&&n.listeners?.has("click"));
  const observe=async jobs=>{
    if (jobs) ui.setJobs(jobs);
    ui.peer.get("message")();
    await settled();
  };
  const input=ui.get("stage4-file-csv");
  input.files=[{name:"live.csv"}];
  await input.listeners.get("change")(); await settled();
  assert.equal(button("Upload CSV").disabled,false,"upload enabled");
  assert.equal(button("Apply playback").disabled,true,"staged not uploaded");
  catalog.data.names=["WAVE_A"];
  await observe();
  assert.equal(button("Apply playback").disabled,true,"same-name catalog not proof");
  catalog.data.names=[];
  await observe();
  await button("Upload CSV").listeners.get("click")(); await settled();
  const job=ui.context.active_job;
  assert.equal(job.action,"upload-arbitrary");
  assert.equal(button("Apply playback").disabled,true,"upload running");
  catalog.data.names=["WAVE_A"];
  const done={...job,status:"finished",revision:2};
  ui.context.active_job=null; ui.setJobs([done]);
  ui.setDetail(job.job_id,{...done,result:{name:"WAVE_A",channel:1}});
  ui.beforeObservation(()=>{throw new Error("Fixture observation unavailable");});
  ui.sources.at(-1).emit("finished",done); await settled();
  assert.equal(button("Apply playback").disabled,true,"failed observation fences playback");
  ui.peer.get("focus")();
  await settled();
  assert.deepEqual(catalog.data.known_segments,{});
  assert.equal(button("Apply playback").disabled,false,"observation recovers the admitted upload");
  const name=ui.get("stage4-csv-name");
  name.value="WAVE_B"; name.listeners.get("input")();
  assert.equal(button("Apply playback").disabled,true,"renamed away");
  name.value="WAVE_A"; name.listeners.get("input")();
  assert.equal(button("Apply playback").disabled,false,"renamed back");
  catalog.data.catalog_truncated=true; catalog.data.names=["OTHER"];
  await observe();
  assert.equal(button("Apply playback").disabled,false,"truncated cannot disprove");
  catalog.data.catalog_truncated=false; catalog.data.names=["WAVE_A"];
  await observe();
  assert.equal(button("Apply playback").disabled,false,"catalog restored");
  catalog.state="stale"; await observe();
  assert.equal(button("Apply playback").disabled,true,"stale catalog");
  catalog.state="available"; await observe();
  assert.equal(button("Apply playback").disabled,false,"catalog current again");
  const clearOther={...done,action:"clear-arbitrary-memory",job_id:"peer-clear-ch2",channel:2,sequence:done.sequence+1};
  await observe([clearOther,done]);
  assert.equal(button("Apply playback").disabled,false,"a clear on CH2 preserves CH1");
  const clear={...clearOther,job_id:"peer-clear-ch1",channel:1,sequence:done.sequence+2};
  const replacement={...done,job_id:"peer-upload",sequence:done.sequence+3};
  // This tab sees only the final catalog, where the peer has reused WAVE_A.
  await observe([replacement,clear,clearOther,done]);
  assert.equal(button("Apply playback").disabled,true,"clear withdraws the old CSV proof");
  await button("Apply playback").listeners.get("click")();
  const requests=ui.requests.filter(r=>r.method==="POST" && r.url==="/api/jobs");
  assert.deepEqual(requests.map(r=>JSON.parse(r.body).action),["upload-arbitrary"]);
  const source=ui.get("stage4-source");
  source.value="memory"; source.listeners.get("change")();
  const memory=ui.get("stage4-memory");
  memory.value="WAVE_A"; memory.listeners.get("change")();
  assert.equal(button("Apply playback").disabled,false,"memory source by name");
  // Removing Live write authorization blocks playback again.
  const authorized=ui.get("authorized");
  authorized.checked=false; await authorized.listeners.get("change")(); await settled();
  assert.equal(button("Apply playback").disabled,true,"authorization missing");
});

test("relationship area state matches the overview for partial topology failures", async () => {
  const entry=data=>({state:"available",data});
  const basic=entry({function:"SIN",output_state:"off"});
  const advanced=entry({advanced_mode:"CW",settings:{}});
  const topologyData={frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{tracking:"off",combine_source:"none"},
      "2":{tracking:"off",combine_source:"none"}}};
  const cases=[
    ["live",{state:"error",data:topologyData},advanced,advanced,"Partial · Stale","Partial"],
    ["live",{state:"error"},advanced,advanced,"Partial","Partial"],
    ["live",entry(topologyData),{state:"error"},advanced,"Partial","Partial"],
    ["live",{state:"stale",data:topologyData},{state:"stale",data:advanced.data},
      {state:"stale",data:advanced.data},"Stale",null],
    ["live",{state:"error"},{state:"error"},{state:"error"},"Unavailable",null],
    ["live",undefined,undefined,undefined,"Unavailable",null],
    ["simulate",{state:"error"},advanced,advanced,"Partial","Simulate · Partial"],
    ["simulate",undefined,undefined,undefined,"Unknown",null],
    ["dry-run",undefined,undefined,undefined,"Unavailable","Dry-run"],
  ];
  for (const [mode,topology,adv1,adv2,expected,overview] of cases) {
    const readback={"1:basic":basic,"2:basic":basic};
    if (topology) readback.topology=topology;
    if (adv1) readback["1:advanced"]=adv1;
    if (adv2) readback["2:advanced"]=adv2;
    const ui=browser({selection:{mode,resource:"fixture",detected_model:"keysight-33512b",
      planning_model:"keysight-33512b",authorized:true,readback}});
    await settled();
    assert.equal(ui.get("relationship-status").textContent,expected,mode+" "+expected);
    if (overview) assert.equal(ui.get("live-state").textContent,overview,mode+" overview");
  }
  const complete=browser({selection:{mode:"live",resource:"fixture",
    detected_model:"keysight-33512b",authorized:true,readback:{
      "1:basic":basic,"2:basic":basic,"1:advanced":advanced,"2:advanced":advanced,
      topology:entry(topologyData)}}});
  await settled();
  assert.equal(complete.get("relationship-status").textContent,"Independent");
  assert.equal(complete.get("live-state").textContent,"Available");
});

test("Stage 4 readback transitions preserve the visible memory draft and current evidence", async () => {
  const descendants = n => [n,...(n.children??[]).flatMap(descendants)];
  const open = (ui,category,key) => {
    ui.get("category-"+category).listeners.get("click")();
    ui.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-"+key).listeners.get("click")();
  };
  const change = (ui,id,value,event="change") => {
    const el=ui.get(id); el.value=String(value); el.listeners.get(event)();
  };
  const button = (ui,label) => [...descendants(ui.get("workspace-info")),...descendants(ui.get("workspace-extra-actions"))].find(n=>n.textContent===label&&n.listeners?.has("click"));
  const catalog = {state:"available",data:{names:["WAVE_A"],free_points:100,catalog_truncated:false}};
  const topology = {state:"available",data:{frequency_coupling:{enabled:false},
    voltage_coupling:false,channel_status:{"1":{output_state:"off"},"2":{output_state:"off"}}}};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback:{"1:catalog":catalog,topology}},
    lostPath:"/api/jobs",rejectMutation:true,rejectReason:"arbitrary_missing"});
  await settled();
  open(ui,"arbitrary","arbitrary-waveform");
  change(ui,"stage4-source","memory");
  change(ui,"stage4-memory","WAVE_A");
  assert.equal(button(ui,"Apply playback").disabled,false);
  assert.ok(ui.get("workspace-extra-actions").contains(button(ui,"Apply playback")));
  await button(ui,"Apply playback").listeners.get("click")();
  await settled();
  assert.equal(ui.get("stage4-memory").value,"WAVE_A");
  assert.ok(ui.get("stage4-memory").children.some(o=>o.value==="WAVE_A"&&o.label==="WAVE_A"));
  assert.equal(button(ui,"Apply playback").disabled,false);
  assert.ok(ui.get("error").textContent.includes("referenced waveform is missing"));
  catalog.data.names=["WAVE_A","WAVE_A","UNIQUE","CASE.arb","case.barb"];
  catalog.data.catalog_truncated=true;
  catalog.data.known_segments={WAVE_A:{sample_count:8},UNIQUE:{sample_count:16},EXTRA:{sample_count:8}};
  ui.inspect().refresh();
  // The real observation also updates admission buttons after rendering.
  open(ui,"arbitrary","arbitrary-waveform");
  assert.equal(button(ui,"Apply playback").disabled,true);
  assert.equal(ui.get("stage4-memory").value,"WAVE_A");
  assert.ok(ui.get("stage4-memory").children.some(o=>o.value==="WAVE_A"&&o.label.includes("Not confirmed")));
  assert.ok(!ui.get("stage4-memory").children.some(o=>o.value==="CASE"||o.value==="case"));
  assert.equal(ui.get("stage4-memory").children.filter(o=>o.value==="UNIQUE").length,1);
  assert.ok(ui.get("stage4-memory").children.some(o=>o.value==="EXTRA"));
  const catalogTable=descendants(ui.get("latest-result")).find(n=>n.className==="stage4-table");
  assert.equal(catalogTable.children.filter(row=>row.children[0]?.textContent==="WAVE_A").length,2);
  change(ui,"stage4-memory","UNIQUE");
  assert.equal(button(ui,"Apply playback").disabled,false);
  change(ui,"stage4-memory","WAVE_A");
  catalog.data.catalog_truncated=false;
  catalog.data.names=[];
  ui.inspect().refresh();
  // The previous name is visible only as an unconfirmed draft, never an admitted reference.
  assert.equal(ui.get("stage4-memory").value,"WAVE_A");
  assert.ok(ui.get("stage4-memory").children.some(o=>o.value==="WAVE_A"&&o.label.includes("Not confirmed")));
  open(ui,"arbitrary","native-sequence");
  // With a current empty catalog, a retained/imported name remains marked
  // unconfirmed. Initial no-catalog input also transitions on explicit read.
  const empty=browser({selection:{planning_model:"keysight-33512b"}});
  await settled();
  open(empty,"arbitrary","native-sequence");
  const card=empty.get("stage4-step-0");
  card.open=true; card.listeners.get("toggle")();
  change(empty,"stage4-step-wave-0","MISSING","input");
  empty.get("stage4-step-wave-0").focus();
  empty.context.readback["1:catalog"]={state:"available",data:{names:["NEW_WAVE"]}};
  empty.inspect().refresh();
  const step=empty.get("stage4-step-wave-0");
  assert.equal(step.value,"MISSING");
  assert.ok(step.children.some(o=>o.value==="NEW_WAVE"));
  assert.ok(step.children.some(o=>o.value==="MISSING"&&o.label.includes("Not confirmed")));
  assert.equal(empty.document.activeElement,step);
  open(ui,"arbitrary","arbitrary-memory");
  ui.inspect().watch({job_id:"clear-peer",action:"clear-arbitrary-memory",channel:1,mode:"simulate",
    status:"running",revision:1,context_revision:1,cancellable:false});
  await settled();
  assert.ok(ui.get("latest-result").textContent.includes("Memory catalog · Readback · Stale"));
  const dual=browser({selection:{planning_model:"keysight-33512b",readback:{topology}}});
  await settled(); open(dual,"dual-channel","dual-channel-status");
  dual.inspect().watch({job_id:"group-peer",action:"output",variant:"all",affected_channels:[1,2],mode:"simulate",
    status:"running",revision:1,context_revision:1,cancellable:false});
  await settled();
  const table=descendants(dual.get("latest-result")).find(n=>n.className==="stage4-table");
  assert.equal(table.children[0].children[0].textContent,"Stale");
});

test("Stage 4 invalid preview bounds, native timing, and stacked/step interactions", async () => {
  const wave=(f,amp,load="50")=>({state:"available",data:{function:"SIN",settings:{
    frequency_hz:f,amplitude:amp,amplitude_unit:"VPP",offset_v:0,phase_deg:0,load}}});
  const cw={state:"available",data:{advanced_mode:"CW",settings:{}}};
  const topology={state:"available",data:{frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{polarity:"NORM",tracking:"off",combine_source:"none"},
      "2":{polarity:"NORM",tracking:"off",combine_source:"none"}}}};
  const catalog={state:"available",data:{names:["WAVE_A"],known_segments:{WAVE_A:{sample_count:8}}}};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback:{
    "1:waveform":wave(1000,8),"2:waveform":wave(1000,8),"1:advanced":cw,"2:advanced":cw,
    topology,"1:catalog":catalog}}});
  await settled();
  const descendants=n=>[n,...(n.children??[]).flatMap(descendants)];
  const open=(category,key)=>{
    ui.get("category-"+category).listeners.get("click")();
    ui.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-"+key).listeners.get("click")();
  };
  const change=(id,value,event="change")=>{const el=ui.get(id);if(id==="theme"||id==="language"){for(let i=0;i<3&&el.value!==String(value);i++)el.listeners.get("click")();assert.equal(el.value,String(value));return;}el.value=String(value);el.listeners.get(event)();};
  const button=label=>[...descendants(ui.get("workspace-info")),...descendants(ui.get("workspace-extra-actions"))].find(n=>n.textContent===label&&n.listeners?.has("click"));
  const strokes=[];
  const canvasContext={strokeStyle:"",setTransform(){},clearRect(){},beginPath(){},moveTo(){},lineTo(){},
    stroke(){strokes.push(this.strokeStyle)},fillText(){},save(){},rect(){},clip(){},restore(){}};
  ui.get("preview-canvas").getContext=()=>canvasContext;
  open("dual-channel","combine"); change("stage4-combine","ch2"); change("preview-view","result");
  assert.equal(ui.inspect().stage4Preview(),null);
  strokes.length=0; change("preview-view","source");
  assert.equal(ui.inspect().stage4Preview()?.channel,2);
  assert.equal(strokes.at(-1),"#7954ad");
  assert.ok(ui.get("preview-note").textContent.startsWith("CH2"));
  change("preview-view","receiver");
  assert.equal(ui.inspect().stage4Preview()?.channel,1);
  assert.equal(strokes.at(-1),"#0b66c3");
  change("preview-view","result");
  assert.equal(ui.inspect().stage4Preview(),null);
  ui.context.readback["2:waveform"]=wave(1000,1);
  assert.ok(ui.inspect().stage4Preview());
  ui.context.readback["2:waveform"]=wave(1000,8,"high-z");
  assert.equal(ui.inspect().stage4Preview()?.combineLoadUncertain,true);
  // Receiver reversal uses the same channel attribution for source and result.
  change("stage4-receiver",2); change("stage4-combine","ch1");
  change("preview-view","source"); assert.equal(strokes.at(-1),"#0b66c3");
  change("preview-view","result"); assert.equal(strokes.at(-1),"#7954ad");
  open("dual-channel","group-output");
  // A non-CW other-channel source cannot be replaced by its CW carrier.
  topology.data.channel_status["1"].combine_source="none";
  ui.context.readback["1:waveform"]=wave(1000,1);
  ui.context.readback["2:waveform"]=wave(100,1);
  ui.context.readback["1:advanced"]={state:"available",data:{advanced_mode:"AM",settings:{source:"ch2",depth_percent:100}}};
  ui.context.readback["2:advanced"]=cw;
  assert.ok(Number.isFinite(ui.inspect().stage4Preview().traces[0].value(.00825)));
  for(const settings of [
    {advanced_mode:"FSK",settings:{source:"internal",hop_frequency_hz:200,rate_hz:100}},
    {advanced_mode:"BPSK",settings:{source:"internal",phase_shift_deg:180,rate_hz:100}},
  ]){
    ui.context.readback["2:advanced"]={state:"available",data:settings};
    ui.inspect().refresh();
    const partial=ui.inspect().stage4Preview();
    assert.deepEqual(partial.missingChannels,[1]);
    assert.ok(Number.isNaN(partial.traces[0].value(.00825)));
    assert.ok(Number.isFinite(partial.traces[1].value(.00825)));
    change("preview-view","overlay");
    assert.ok(ui.get("preview-note").textContent.includes("CH1 · Unavailable"));
    change("preview-view","stacked");
  }
  ui.context.readback["1:advanced"]=cw;
  ui.context.readback["2:advanced"]=cw;
  ui.inspect().refresh();
  assert.equal(ui.get("preview-legend").hidden,false);
  assert.equal(ui.get("preview-legend-ch2").hidden,true);
  assert.equal(ui.get("preview-legend-secondary").hidden,false);
  const legendRequests=ui.requests.length;
  for (const lang of ["zh-TW","en"]) {
    change("language",lang);
    for (const theme of ["dark","light","system"]) {
      change("theme",theme);
      change("preview-view","overlay");
      assert.equal(ui.get("preview-legend").hidden,false);
      assert.equal(ui.get("preview-legend-ch2").hidden,false);
      assert.equal(ui.get("preview-legend-secondary").hidden,true);
      change("preview-view","stacked");
      assert.equal(ui.get("preview-legend-ch2").hidden,true);
      assert.equal(ui.get("preview-legend-secondary").hidden,false);
    }
  }
  assert.equal(ui.requests.length,legendRequests);
  chooseMode(ui,"cw","sine");
  assert.equal(ui.get("preview-legend").hidden,true);
  assert.equal(ui.get("preview-legend-secondary").hidden,true);
  open("dual-channel","group-output");
  const start=ui.get("preview-start");
  start.focus(); start.value="-2"; start.listeners.get("input")();
  const before=ui.requests.length;
  ui.peer.get("resize")();
  assert.equal(start.value,"-2"); assert.equal(ui.requests.length,before);
  ui.get("preview-fit").listeners.get("click")();
  assert.equal(start.value,"0");
  open("arbitrary","arbitrary-waveform"); change("channel",2); change("stage4-source","builtin");
  assert.equal(ui.get("preview-legend").hidden,true);
  assert.equal(ui.get("preview-legend-secondary").hidden,true);
  assert.equal(strokes.at(-1),"#7954ad");
  assert.ok(ui.get("preview-note").textContent.startsWith("CH2"));
  change("channel",1); open("dual-channel","group-output");
  for(const event of ["wheel","pointerdown","pointerup","pointercancel","pointermove","pointerleave"])
    assert.ok(ui.get("preview-canvas-secondary").listeners.has(event));
  open("arbitrary","native-sequence");
  const firstCard=ui.get("stage4-step-0");
  firstCard.open=true; firstCard.listeners.get("toggle")();
  change("stage4-step-wave-0","WAVE_A");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("8 µs"));
  assert.ok(ui.get("stage4-step-summary-0").textContent.includes("8 µs"));
  assert.ok(!descendants(ui.get("workspace-info")).some(n=>["Structure","Timing"].includes(n.textContent)&&n.listeners?.has("click")));
  catalog.data.names=["WAVE_A","WAVE_A","UNIQUE"];
  catalog.data.catalog_truncated=true;
  catalog.data.known_segments.UNIQUE={sample_count:16};
  ui.inspect().refresh();
  assert.equal(ui.get("stage4-step-wave-0").value,"WAVE_A");
  assert.ok(ui.get("stage4-step-wave-0").children.some(o=>o.value==="WAVE_A"&&o.label.includes("Not confirmed")));
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("Unknown"));
  change("stage4-step-wave-0","UNIQUE");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("16 µs"));
  catalog.data.names=["WAVE_A"];
  catalog.data.catalog_truncated=false;
  delete catalog.data.known_segments.UNIQUE;
  ui.inspect().refresh();
  change("stage4-step-wave-0","WAVE_A");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("8 µs"));
  change("stage4-step-mode-0","repeat");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("16 µs"));
  change("stage4-step-mode-0","onceWaitTrig");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("Unknown"));
  assert.ok(ui.get("stage4-step-summary-0").textContent.includes("Wait for trigger"));
  change("stage4-step-mode-0","once");
  const step=ui.get("stage4-step-wave-0");
  step.focus();
  catalog.data.names.push("NEW_WAVE");
  ui.inspect().refresh();
  assert.ok(step.children.some(o=>o.value==="NEW_WAVE"));
  assert.equal(ui.document.activeElement,step);
  assert.equal(step.value,"WAVE_A");
  catalog.data.names=["NEW_WAVE"];
  delete catalog.data.known_segments.WAVE_A;
  ui.inspect().refresh();
  assert.ok(step.children.some(o=>o.value==="WAVE_A"&&o.label.includes("Not confirmed")));
  assert.equal(step.value,"WAVE_A");
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("Unknown"));
  change("stage4-step-wave-0","NEW_WAVE");
  assert.equal(step.value,"NEW_WAVE");
  catalog.data.names=["WAVE_A","NEW_WAVE"];
  catalog.data.known_segments.WAVE_A={sample_count:8};
  ui.inspect().refresh();
  change("stage4-step-wave-0","WAVE_A");
  change("stage4-sequence-sample-rate",160000001,"input");
  const nativeApply=()=>descendants(ui.get("workspace-extra-actions")).find(n=>n.textContent==="Apply"&&n.listeners?.has("click"));
  assert.equal(nativeApply().disabled,true);
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("Check the setting values"));
  assert.ok(ui.get("stage4-step-summary-0").textContent.includes("Unknown"));
  const sequenceRate="stage4-sequence-sample-rate";
  change(sequenceRate,1e-6,"input");
  assert.equal(Number(ui.get(sequenceRate).min),1e-6);
  assert.equal(Number(ui.get(sequenceRate).max),160e6);
  assert.equal(Number(ui.get(sequenceRate).value),1e-6);
  assert.equal(nativeApply().disabled,false);
  change(sequenceRate,5e-7,"input");assert.equal(nativeApply().disabled,true);
  change(sequenceRate,160e6,"input");assert.equal(nativeApply().disabled,false);
  change(sequenceRate,160e6+1,"input");assert.equal(nativeApply().disabled,true);
  change(sequenceRate,1e6,"input");
  button("Add step").listeners.get("click")();
  assert.equal(ui.document.activeElement.id,"stage4-step-summary-1");
  assert.ok(ui.get("stage4-step-summary-0").textContent.includes("8 µs"));
  assert.ok(ui.get("stage4-step-summary-1").textContent.includes("Unknown"));
  assert.ok(ui.get("stage4-sequence-total").textContent.includes("Check the setting values"));
  assert.equal(nativeApply().disabled,true);
  button("Move down").listeners.get("click")();
  assert.equal(ui.document.activeElement.id,"stage4-step-summary-1");
  assert.ok(ui.get("stage4-step-summary-1").textContent.includes("8 µs"));
  assert.ok(ui.get("stage4-step-summary-0").textContent.includes("Unknown"));
  assert.equal(nativeApply().disabled,true);

  // Both supported capacity limits at once: collapsed cards must not own
  // 512 copies of the catalog. Expand, update and close only one step.
  const names=Array.from({length:1024},(_,i)=>"W"+i);
  const largeCatalog={state:"available",data:{names,free_points:1000}};
  const large=browser({selection:{planning_model:"keysight-33512b",readback:{"1:catalog":largeCatalog}},
    stagedSequence:{version:1,name:"LARGE",sample_rate_hz:1e6,amplitude_vpp:.1,offset_v:0,
      load:"50",trigger_source:"bus",steps:Array.from({length:512},(_,i)=>({waveform:"W"+i,play_control:"once"}))}});
  await settled();
  large.get("category-arbitrary").listeners.get("click")();
  large.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-native-sequence").listeners.get("click")();
  const file=large.get("stage4-file-sequence"); file.files=[{name:"large.json"}];
  file.focus();
  await file.listeners.get("change")(); await settled();
  assert.equal(large.document.activeElement,large.get("stage4-file-sequence"));
  assert.ok(large.document.activeElement !== file);
  const fields=()=>descendants(large.get("workspace-info")).filter(n=>n.id?.startsWith("stage4-step-wave-"));
  assert.equal(descendants(large.get("workspace-info")).filter(n=>n.className?.split(" ").includes("native-step-card")).length,512);
  assert.equal(fields().length,0);
  assert.ok(large.get("stage4-step-summary-511").textContent.includes("W511"));
  const last=large.get("stage4-step-511");
  last.open=true;last.listeners.get("toggle")();
  assert.equal(fields().length,1);
  const select=fields()[0];
  assert.equal(select.children.length,1025);
  assert.equal(select.value,"W511");
  select.focus();
  names[0]="NEW_WAVE"; large.inspect().refresh();
  assert.equal(fields()[0],select);
  assert.ok(select.children.some(o=>o.value==="NEW_WAVE"));
  assert.equal(large.document.activeElement,select);
  select.value="NEW_WAVE";select.listeners.get("change")();
  last.open=false;last.listeners.get("toggle")();
  assert.equal(fields().length,0);
  assert.ok(large.get("stage4-step-summary-511").textContent.includes("NEW_WAVE"));
  last.open=true;last.listeners.get("toggle")();
  assert.equal(fields()[0].value,"NEW_WAVE");
  assert.equal(large.requests.filter(x=>x.method==="POST").length,1);
});

test("joint preview honors model capability, readback evidence, uncertainty and settings retention", async () => {
  const wave=(amplitude=2)=>({state:"available",data:{function:"SIN",settings:{
    frequency_hz:1000,amplitude,amplitude_unit:"VPP",offset_v:0,phase_deg:0,load:"50"}}});
  const cw={state:"available",data:{advanced_mode:"CW",settings:{}}};
  const output=(polarity="normal",enabled=false,low=-5,high=5)=>({state:"available",data:{settings:{
    polarity,voltage_limits_enabled:enabled,voltage_limit_low:low,voltage_limit_high:high}}});
  const topology={state:"available",data:{frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{polarity:"NORM",tracking:"off",combine_source:"none"},
      "2":{polarity:"NORM",tracking:"off",combine_source:"none"}}}};
  const open=(ui,category,key)=>{
    ui.get("category-"+category).listeners.get("click")();
    ui.get("command-list").children.flatMap(p=>p.children).find(b=>b.id==="command-"+key).listeners.get("click")();
  };
  const change=(ui,id,value,event="change")=>{
    const e=ui.get(id);e.value=String(value);e.listeners.get(event)();
  };
  const descendants=n=>[n,...(n.children??[]).flatMap(descendants)];
  const single=browser({selection:{planning_model:"keysight-33521b",readback:{
    "1:waveform":wave(),"1:advanced":cw,"1:output":output("inverted")}}});
  await settled();
  open(single,"trigger-sync","phase-sync");
  assert.equal(single.get("editor-preview").hidden,true);
  assert.ok(single.get("phase-readback").textContent.includes("CH1"));
  assert.ok(single.get("phase-readback").textContent.includes("0°") || single.get("phase-readback").textContent.includes("0 °"));
  assert.equal(single.get("phase-readback").children.length,1);
  assert.equal(single.get("workspace-read-actions").children.length,1);
  single.context.readback["1:waveform"].data.settings.phase_deg=90;
  single.inspect().refresh();
  assert.ok(single.get("phase-readback").textContent.includes("90"));
  single.context.readback["1:waveform"].state="stale";
  single.inspect().refresh();
  assert.ok(single.get("phase-readback").textContent.includes("Unknown"));
  single.context.readback["1:waveform"].state="available";
  open(single,"dual-channel","tracking");
  assert.equal(single.get("apply").disabled,true);
  assert.equal(single.get("editor-preview").hidden,false);
  assert.equal(single.get("preview-view").disabled,true);
  assert.equal(single.get("stage4-reference_channel").disabled,true);
  assert.equal(single.get("preview-canvas-secondary").hidden,true);
  assert.equal(single.inspect().stage4Preview(),null);
  // Unsupported Tracking must not dispatch the shared Read Settings action.
  // The same selected read remains available from a supported workspace.
  for (const [fixture,allowed] of [
    [single,false],
    [browser({selection:{mode:"live",resource:"TCPIP::fixture::INSTR",
      detected_model:"keysight-33512b",authorized:true}}),true],
    [browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"}}),false],
    [browser({selection:{planning_model:"keysight-33512b"}}),true],
  ]) {
    await settled();
    open(fixture,"dual-channel","tracking");
    assert.equal(fixture.get("editor-read").disabled,!allowed);
    if (!allowed) {
      const before=fixture.requests.length;
      await fixture.get("editor-read").listeners.get("click")();
      await settled();
      assert.equal(fixture.requests.length,before);
    }
     chooseMode(fixture,"cw","sine");
    assert.equal(fixture.get("editor-read").disabled,fixture.context.mode==="dry-run");
  }

  const ui=browser({acceptReads:true,confirmGroupOn:()=>true,dualModelMetadata:{advanced_modes_by_waveform:{sine:["am","fm"]}},
    selection:{planning_model:"keysight-33512b",readback:{
    "1:waveform":wave(),"2:waveform":wave(1),"1:advanced":cw,"2:advanced":cw,
    "1:output":output(),"2:output":output("normal",true,-.2,.2),topology}}});
  await settled();
  const count=ui.requests.length;
  open(ui,"dual-channel","group-output");
  assert.equal(ui.get("preview-source-tabs").hidden,true);
  assert.equal(ui.get("preview-source-readback").attributes["aria-pressed"],"true");
  ui.context.readback["1:advanced"]={state:"available",data:{advanced_mode:"BURST",
    settings:{burst_mode:"gated",gate_polarity:"normal",phase_deg:0}}};
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().quality,"schematic");
  assert.ok(ui.get("preview-note").textContent.includes("Trigger/gate timing is unknown"));
  ui.context.readback["1:advanced"]=cw;
  ui.inspect().refresh();
  open(ui,"dual-channel","tracking");
  assert.equal(ui.inspect().stage4Preview(),null);
  ui.context.readback["2:output"]=output();
  ui.context.readback["1:advanced"]={state:"available",data:{advanced_mode:"AM",
    settings:{source:"internal",shape:"sine",internal_frequency_hz:10,depth_percent:100}}};
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().conservativeBounds,true);
  assert.equal(ui.inspect().stage4Preview().voltageLimitsUncertain,false);
  ui.context.readback["1:advanced"]=cw;
  open(ui,"dual-channel","voltage-coupling");
  topology.data.voltage_coupling=true;
  ui.inspect().refresh();
  assert.equal(ui.get("preview-operation-fields").hidden,true);
  change(ui,"stage4-amplitude_vpp",2,"input");
  ui.context.readback["2:output"]=output("normal",true,-.2,.2);
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview(),null);
  ui.context.readback["2:output"].state="stale";
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().voltageLimitsUncertain,true);
  ui.context.readback["2:output"]=output();
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().voltageLimitsUncertain,false);
  change(ui,"stage4-offset_v",.5,"input");
  assert.equal(ui.inspect().stage4Preview().traces[0].low,-.5);
  assert.equal(ui.inspect().stage4Preview().traces[1].high,1.5);
  ui.get("preview-source-readback").listeners.get("click")();
  assert.equal(ui.inspect().stage4Preview().traces[1].high,.5);
  assert.equal(ui.get("preview-operation-single").hidden,true);
  ui.get("preview-source-draft").listeners.get("click")();
  assert.equal(ui.inspect().stage4Preview().traces[1].high,1.5);
  change(ui,"stage4-amplitude_vpp",100,"input");
  assert.equal(ui.inspect().stage4Preview(),null);
  assert.ok(ui.get("preview-note").textContent.includes("Invalid"));
  assert.ok(ui.get("preview-note").textContent.includes("Amplitude"));
  ui.get("language").listeners.get("click")();
  assert.ok(ui.get("preview-note").textContent.includes("無效"));
  assert.ok(ui.get("preview-note").textContent.includes("振幅"));
  ui.get("language").listeners.get("click")();
  change(ui,"stage4-amplitude_vpp",2,"input");
  change(ui,"stage4-offset_v",0,"input");
  assert.ok(ui.inspect().stage4Preview());

  // Compare the conservative joint envelope rather than the smaller normal
  // AM drawing. The legal trace itself must keep the half-carrier amplitude.
  topology.data.voltage_coupling=false;
  ui.context.readback["1:waveform"]=wave(1);
  ui.context.readback["2:waveform"]=wave(.1);
  const normalAm={state:"available",data:{advanced_mode:"AM",settings:{
    source:"internal",shape:"sine",internal_frequency_hz:10,depth_percent:100}}};
  ui.context.readback["1:advanced"]=normalAm;
  ui.context.readback["1:output"]=output("normal",true,-.75,.75);
  ui.context.readback["2:output"]=output("normal",true,-.75,.75);
  open(ui,"dual-channel","tracking");
  assert.equal(ui.inspect().stage4Preview(),null); // Enable
  ui.context.readback["1:waveform"]=wave(.5);
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().traces[0].high,.25);
  ui.context.readback["1:waveform"]=wave(1);
  topology.data.channel_status["1"].tracking="on";
  topology.data.channel_status["2"].tracking="on";
  change(ui,"stage4-previewOperation","update");
  await readEditor(ui);
  assert.equal(ui.get("editor-tracked_mode").value,"am");
  assert.equal(ui.get("editor-depth_percent").value,"100");
  assert.equal(ui.inspect().stage4Preview(),null); // Tracked Waveform
  topology.data.channel_status["1"].tracking="off";
  topology.data.channel_status["2"].tracking="off";
  topology.data.voltage_coupling=true;
  open(ui,"dual-channel","voltage-coupling");
  change(ui,"stage4-amplitude_vpp",1,"input");
  assert.equal(ui.inspect().stage4Preview(),null);
  change(ui,"stage4-amplitude_vpp",.5,"input");
  assert.ok(ui.inspect().stage4Preview());
  topology.data.voltage_coupling=false;
  open(ui,"dual-channel","combine");
  change(ui,"stage4-combine","ch2");
  change(ui,"preview-view","result");
  assert.equal(ui.inspect().stage4Preview(),null);
  change(ui,"preview-view","receiver");
  assert.equal(ui.inspect().stage4Preview().high,.5);
  change(ui,"preview-view","result");
  ui.context.readback["1:waveform"]=wave(.5);
  ui.inspect().refresh();
  assert.ok(ui.inspect().stage4Preview());
  ui.context.readback["1:waveform"]=wave(1);
  ui.context.readback["1:output"].state="stale";
  ui.inspect().refresh();
  assert.equal(ui.inspect().stage4Preview().voltageLimitsUncertain,true);

  // Tracking Enable preserves its reference, whereas a tracked waveform
  // update rewrites both channels. Exercise asymmetric limits in both directions.
  for (const ref of [1,2]) {
    const peer=3-ref;
    const trackingTopology={state:"available",data:{
      frequency_coupling:{enabled:false},voltage_coupling:false,
      channel_status:{"1":{polarity:"NORM",tracking:"off",combine_source:"none"},
        "2":{polarity:"NORM",tracking:"off",combine_source:"none"}}}};
    const signals={"1:waveform":wave(1),"2:waveform":wave(1),
      "1:advanced":cw,"2:advanced":cw,"1:output":output(),"2:output":output(),
      topology:trackingTopology};
    signals[ref+":waveform"].data.settings.offset_v=.25;
    signals[ref+":advanced"]=normalAm;
    const trackingUi=browser({acceptReads:true,confirmGroupOn:()=>true,dualModelMetadata:{advanced_modes_by_waveform:{sine:["am"]}},
      selection:{planning_model:"keysight-33512b",readback:signals}});
    await settled();
    const before=trackingUi.requests.length;
    open(trackingUi,"dual-channel","tracking");
    change(trackingUi,"stage4-reference_channel",ref);
    for (const mode of ["on","invert"]) {
      change(trackingUi,"stage4-tracking",mode);
      for (const [refLimited,peerLimited] of [[false,false],[true,false],[false,true],[true,true]]) {
        signals[ref+":output"]=output("normal",refLimited,-.5,1);
        signals[peer+":output"]=output("normal",peerLimited,-.5,1);
        trackingUi.inspect().refresh();
        const result=trackingUi.inspect().stage4Preview();
        assert.equal(Boolean(result),!peerLimited,`Enable CH${ref} ${mode}: ref=${refLimited}, peer=${peerLimited}`);
        if (result) {
          assert.equal(result.traces[ref-1].low,-.25);
          assert.equal(result.traces[ref-1].high,.75);
          assert.equal(result.traces[peer-1].low,-.25);
          assert.equal(result.traces[peer-1].high,.75);
          assert.ok(Math.abs(result.traces[ref-1].value(.00025) -
            (mode==="invert" ? .5-result.traces[peer-1].value(.00025) : result.traces[peer-1].value(.00025)))<1e-12);
        }
      }
    }
    signals[ref+":output"]=output("normal",true,-.5,1);
    signals[peer+":output"]=output();
    signals[peer+":output"].state="stale";
    trackingUi.inspect().refresh();
    assert.equal(trackingUi.inspect().stage4Preview().voltageLimitsUncertain,true);
    signals[peer+":waveform"]=wave(1);
    signals[peer+":waveform"].data.settings.offset_v=.25;
    signals[peer+":advanced"]=normalAm;
    trackingTopology.data.channel_status["1"].tracking="on";
    trackingTopology.data.channel_status["2"].tracking="on";
    change(trackingUi,"channel",ref);
    change(trackingUi,"stage4-previewOperation","update");
    await readEditor(trackingUi);
    assert.equal(trackingUi.get("editor-tracked_mode").value,"am");
    for (const [refLimited,peerLimited] of [[false,false],[true,false],[false,true],[true,true]]) {
      signals[ref+":output"]=output("normal",refLimited,-.5,1);
      signals[peer+":output"]=output("normal",peerLimited,-.5,1);
      trackingUi.inspect().refresh();
      assert.equal(Boolean(trackingUi.inspect().stage4Preview()),!refLimited&&!peerLimited,
        `Update CH${ref}: ref=${refLimited}, peer=${peerLimited}`);
    }
    signals[ref+":output"]=output();
    signals[peer+":output"]=output();
    trackingTopology.data.channel_status[String(ref)].tracking="on";
    trackingTopology.data.channel_status[String(peer)].tracking="off";
    trackingUi.inspect().refresh();
    assert.equal(trackingUi.get("preview-operation-fields").hidden,false);
    change(trackingUi,"channel",peer);
    trackingUi.inspect().refresh();
    assert.ok(trackingUi.inspect().stage4Preview());
    assert.equal(trackingUi.get("preview-operation-fields").hidden,false);
    change(trackingUi,"channel",ref);
    trackingUi.inspect().refresh();
    change(trackingUi,"stage4-previewOperation","enable");
    change(trackingUi,"stage4-tracking","off");
    assert.equal(trackingUi.get("preview-operation-fields").hidden,true);
    assert.equal(trackingUi.get("preview-operation-single").textContent,"Tracked waveform");
    assert.ok(trackingUi.inspect().stage4Preview());
    trackingUi.get("preview-source-readback").listeners.get("click")();
    assert.equal(trackingUi.get("preview-operation-single").hidden,true);
    assert.ok(trackingUi.inspect().stage4Preview());
    trackingUi.get("preview-source-draft").listeners.get("click")();
    assert.equal(trackingUi.get("preview-operation-single").textContent,"Tracked waveform");
    trackingTopology.state="stale";
    trackingUi.inspect().refresh();
    assert.equal(trackingUi.get("preview-operation-single").textContent,"Tracked waveform");
    assert.equal(trackingUi.inspect().stage4Preview(),null);
    trackingTopology.state="available";
    trackingUi.inspect().refresh();
    change(trackingUi,"stage4-tracking","on");
    assert.equal(trackingUi.get("preview-operation-fields").hidden,false);
    assert.equal(trackingUi.get("stage4-previewOperation").value,"update");
    trackingTopology.data.channel_status["1"].tracking="off";
    trackingTopology.data.channel_status["2"].tracking="off";
    trackingUi.inspect().refresh();
    change(trackingUi,"stage4-tracking","off");
    assert.equal(trackingUi.get("preview-operation-fields").hidden,true);
    assert.equal(trackingUi.inspect().stage4Preview(),null);
    assert.ok(trackingUi.get("preview-note").textContent.includes("Disabling tracking"));
    trackingUi.get("language").listeners.get("click")();
    assert.ok(trackingUi.get("preview-note").textContent.includes("停用追蹤"));
    assert.equal(trackingUi.requests.filter(r=>r.method==="POST").length,1);
  }

  // Active tracking can preview the editable waveform before either
  // channel's current waveform has been read. Do not default to an empty
  // reference-copy preview or show a redundant choice in that case.
  const activeTopology={state:"available",data:{frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":{polarity:"NORM",tracking:"on",combine_source:"none"},
      "2":{polarity:"NORM",tracking:"on",combine_source:"none"}}}};
  const unread=browser({selection:{planning_model:"keysight-33512b",readback:{topology:activeTopology}}});
  await settled();
  open(unread,"dual-channel","tracking");
  assert.equal(unread.get("preview-operation-fields").hidden,true);
  assert.equal(unread.get("preview-operation-single").textContent,"Tracked waveform");
  assert.ok(unread.inspect().stage4Preview());
  unread.get("preview-source-readback").listeners.get("click")();
  assert.equal(unread.get("preview-operation-single").hidden,true);
  assert.equal(unread.inspect().stage4Preview(),null);
  unread.get("preview-source-draft").listeners.get("click")();
  assert.ok(unread.inspect().stage4Preview());
  unread.context.readback["1:waveform"]=wave(.5);
  unread.context.readback["1:advanced"]=cw;
  unread.inspect().refresh();
  assert.equal(unread.get("preview-operation-fields").hidden,false);
  assert.equal(unread.get("stage4-previewOperation").value,"update");
  change(unread,"stage4-previewOperation","enable");
  assert.ok(unread.inspect().stage4Preview());
  assert.equal(unread.requests.filter(r=>r.method==="POST").length,0);

  // A CH2 inverted reference reports inv/off; either viewed channel keeps
  // the tracked-waveform preview, while a mixed pair has no joint preview.
  const invertedTopology={state:"available",data:{frequency_coupling:{enabled:false},
    voltage_coupling:false,channel_status:{
      "1":{polarity:"INV",tracking:"off",combine_source:"none"},
      "2":{polarity:"NORM",tracking:"inv",combine_source:"none"}}}};
  const inverted=browser({acceptReads:true,selection:{planning_model:"keysight-33512b",readback:{
    topology:invertedTopology,"1:waveform":wave(.5),"2:waveform":wave(.5),
    "1:advanced":cw,"2:advanced":cw,"1:output":output("inverted"),"2:output":output()}}});
  await settled();
  open(inverted,"dual-channel","tracking");
  assert.equal(inverted.get("preview-operation-fields").hidden,false);
  change(inverted,"stage4-previewOperation","update");
  assert.ok(inverted.inspect().stage4Preview());
  change(inverted,"channel",2);
  inverted.inspect().refresh();
  assert.equal(inverted.get("preview-operation-fields").hidden,false);
  change(inverted,"stage4-previewOperation","update");
  assert.ok(inverted.inspect().stage4Preview());
  invertedTopology.data.channel_status["1"].tracking="on";
  inverted.inspect().refresh();
  assert.equal(inverted.inspect().stage4Preview(),null);
  assert.equal(inverted.requests.filter(r=>r.method==="POST").length,0);

  // A reference can be drawable alone but exceed the copied peer's limits.
  // The automatic choice should use the valid update, without discarding a
  // configuration the operator explicitly selected while it was available.
  const limited=browser({selection:{planning_model:"keysight-33512b",readback:{
    topology:activeTopology,"1:waveform":wave(2),"2:waveform":wave(.1),
    "1:advanced":cw,"2:advanced":cw,"1:output":output(),"2:output":output("normal",true,-.2,.2)}}});
  await settled();
  open(limited,"dual-channel","tracking");
  assert.equal(limited.get("preview-operation-fields").hidden,true);
  assert.equal(limited.get("preview-operation-single").textContent,"Tracked waveform");
  assert.equal(limited.inspect().stage4Preview().traces[0].low,-.05);
  assert.equal(limited.inspect().stage4Preview().traces[1].high,.05);
  limited.get("preview-source-readback").listeners.get("click")();
  assert.equal(limited.get("preview-operation-single").hidden,true);
  limited.get("preview-source-draft").listeners.get("click")();
  assert.equal(limited.get("preview-operation-single").textContent,"Tracked waveform");
  limited.context.readback["2:output"]=output();
  limited.inspect().refresh();
  assert.equal(limited.get("preview-operation-fields").hidden,false);
  change(limited,"stage4-previewOperation","enable");
  assert.ok(limited.inspect().stage4Preview());
  limited.context.readback["2:output"]=output("normal",true,-.2,.2);
  limited.inspect().refresh();
  assert.equal(limited.get("preview-operation-fields").hidden,false);
  assert.equal(limited.get("stage4-previewOperation").value,"enable");
  assert.equal(limited.inspect().stage4Preview(),null);
  assert.ok(limited.get("preview-note").textContent.includes("channel limits"));
  limited.get("language").listeners.get("click")();
  assert.ok(limited.get("preview-note").textContent.includes("通道限制"));
  limited.get("language").listeners.get("click")();
  change(limited,"stage4-previewOperation","update");
  assert.equal(limited.get("preview-operation-fields").hidden,true);
  assert.ok(limited.inspect().stage4Preview());
  assert.equal(limited.requests.filter(r=>r.method==="POST").length,0);

  // Automatic selection must work in both directions, not just when the
  // reference becomes unavailable. Check every availability transition.
  const availability={both:[.02,.2],enable:[.02,.02],update:[2,.2],neither:[2,.02]};
  const evidenceFor=(target,state)=>{
    const [amplitude,limit]=availability[state];
    Object.assign(target.context.readback,{"1:waveform":wave(amplitude),"2:waveform":wave(amplitude),
      "1:advanced":cw,"2:advanced":cw,"1:output":output("normal",true,-limit,limit),
      "2:output":output("normal",true,-limit,limit)});
  };
  for(const from of Object.keys(availability))for(const to of Object.keys(availability)){
    const candidate=browser({selection:{planning_model:"keysight-33512b",readback:{topology:activeTopology}}});
    evidenceFor(candidate,from);await settled();open(candidate,"dual-channel","tracking");
    evidenceFor(candidate,to);candidate.inspect().refresh();
    assert.equal(Boolean(candidate.inspect().stage4Preview()),to!=="neither",from+" → "+to);
    assert.equal(candidate.get("preview-operation-fields").hidden,["enable","update"].includes(to),from+" → "+to);
    if(to==="enable"||to==="update")assert.equal(candidate.get("preview-operation-single").textContent,
      to==="enable"?"Tracking configuration":"Tracked waveform");
    assert.equal(candidate.requests.filter(r=>r.method==="POST").length,0);
  }
  for(const intent of ["enable","update"])for(const to of Object.keys(availability)){
    const candidate=browser({selection:{planning_model:"keysight-33512b",readback:{topology:activeTopology}}});
    evidenceFor(candidate,"both");await settled();open(candidate,"dual-channel","tracking");
    change(candidate,"stage4-previewOperation",intent);evidenceFor(candidate,to);candidate.inspect().refresh();
    const hidden=candidate.get("preview-operation-fields").hidden;
    assert.equal(hidden?candidate.get("preview-operation-single").textContent:candidate.get("stage4-previewOperation").value,
      hidden?(intent==="enable"?"Tracking configuration":"Tracked waveform"):intent);
    assert.equal(Boolean(candidate.inspect().stage4Preview()),to==="both"||to===intent);
    assert.equal(candidate.requests.filter(r=>r.method==="POST").length,0);
  }

  // LIST/SWEEP are observed modes, not writable tracked modes. Copy the
  // compatible carrier while explicitly disclosing the retained draft mode.
  open(ui,"dual-channel","tracking");
  const trackedMode=ui.get("editor-tracked_mode");
  trackedMode.value="cw"; ui.get("sine-form").listeners.get("input")({target:trackedMode});
  for (const mode of ["LIST","SWEEP","CW"]) {
    ui.context.readback["1:waveform"]=wave(.5);
    ui.context.readback["1:waveform"].data.settings.frequency_hz=4000;
    ui.context.readback["1:advanced"]={state:"available",data:{advanced_mode:mode,settings:{}}};
    ui.inspect().refresh();
    await readEditor(ui);
    assert.equal(ui.get("editor-tracked_mode").value,"cw");
    assert.equal(ui.get("editor-frequency_hz").value,"4000");
    const note=ui.get("editor-copy-note").textContent;
    assert.equal(note.includes(mode+" → Continuous"),mode!=="CW");
  }
  for (const key of ["frequency-coupling","voltage-coupling"]) {
    open(ui,"dual-channel",key);
    change(ui,"stage4-update_channel",2);
    assert.ok(!descendants(ui.get("workspace-info")).some(n=>n.textContent==="Reset draft"&&n.listeners?.has("click")));
    open(ui,"dual-channel","group-output");open(ui,"dual-channel",key);
    assert.equal(ui.get("stage4-update_channel").value,"2");
  }
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,4);
});


test("workflow review gates execution and ordered steps remain local until explicit review", async () => {
  const ui = browser({workflowReview: {status:"planned", execution_units:2, step_count:2,
    loop_count:1, channels:[], total_wait_seconds:2, writes:false, enables_output:false, steps:[]}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.ok(ui.get("workspace-extra-actions").contains(ui.get("workflow-run")));
  assert.ok(ui.get("workspace-extra-actions").contains(ui.get("workflow-review")));
  const category = ui.get("workflow-action-category");
  category.value="wait";category.listeners.get("change")();
  ui.get("workflow-add-wait").listeners.get("click")();
  ui.get("workflow-add-wait").listeners.get("click")();
  assert.equal(ui.get("workflow-step-1-up").disabled,true);
  assert.equal(ui.get("workflow-step-2-up").disabled,false);
  ui.get("workflow-step-2-up").listeners.get("click")();
  assert.ok(ui.get("workflow-step-2-summary").textContent.startsWith("1"));
  assert.ok(ui.requests.every(r=>r.method==="GET"));
  await ui.get("workflow-review").listeners.get("click")();
  await settled();
  const review = ui.requests.filter(r=>r.url==="/api/workflows/review");
  assert.equal(review.length,1);
  assert.deepEqual(JSON.parse(review[0].body).arguments.document,
    {version:1,loop_count:1,steps:[{action:"wait",arguments:{seconds:1}},{action:"wait",arguments:{seconds:1}}]});
  assert.equal(ui.get("workflow-run").disabled,false);
  assert.ok(ui.get("workflow-review-result").textContent.includes("Review passed"));
  assert.ok(!ui.get("workspace-info").textContent.includes("Execution Review"));
  ui.get("workflow-step-1-remove").listeners.get("click")();
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.ok(ui.get("workflow-review-result").textContent.includes("Review required"));
  await ui.get("workflow-step-2-remove").listeners.get("click")();
  assert.equal(ui.document.activeElement,ui.get("workflow-action-category"));
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});


test("all workflows show command-relevant review details and applicable schedules", async () => {
  const review={status:"planned",step_count:1,loop_count:1,execution_units:1,channels:[1],total_wait_seconds:1,
    writes:true,enables_output:false,contains_trigger:false,steps:[]};
  const wait=seconds=>({action:"wait",seconds});
  const output=enabled=>({action:"output",channel:1,enabled});
  const schedules={
    "output-cycle":{loop_count:100,steps:[output(true),wait(2),output(false),wait(1)],total_wait_seconds:300},
    "amplitude-ramp":{steps:[
      {action:"configure-sine",amplitude_vpp:.1},output(true),wait(.1),
      {action:"update-sine-amplitude",amplitude_vpp:.2},wait(.1),output(false),
    ],total_wait_seconds:.2},
    "frequency-step":{steps:[
      {action:"run-sine-list-sweep-once",frequencies_hz:[1000,2000,2500],dwell_s:.1,seconds:.3},
    ],total_wait_seconds:.3},
    "waveform-sequence":{steps:[
      {action:"configure-sine"},output(true),wait(1),output(false),
      {action:"configure-square"},output(true),wait(3),output(false),
    ],total_wait_seconds:4},
    "software-sequence":{steps:[wait(1)]},
  };
  const ui=browser({selection:{planning_model:"keysight-33512b"},workflowReview:review});
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  await settled();
  for(const [command,label] of [
    ["quick-output-preset","Planned output"],["timed-output","Output duration"],
    ["output-cycle","ON / OFF duration"],["amplitude-ramp","Amplitude range"],
    ["frequency-step","Frequency range"],["waveform-sequence","Waveform steps"],
    ["software-sequence","Execution units"]
  ]){
    openWorkspace(ui,"workflows",command);
    Object.assign(review,{step_count:1,execution_units:1,total_wait_seconds:1,loop_count:1,steps:[]},schedules[command]);
    const preview=()=>walk(ui.get("workspace-info")).find(n=>n.id==="workflow-preview");
    assert.equal(Boolean(preview()),Boolean(schedules[command]),command);
    if(preview())assert.ok(preview().textContent.includes("Review the current settings"));
    if(command==="timed-output"){
      const freq=ui.get("workflow-step-1-frequency_hz");freq.value="2345";freq.listeners.get("input")();
    }
    if(command==="amplitude-ramp"){
      const freq=ui.get("workflow-frequency_hz");freq.value="2345";freq.listeners.get("input")();
    }
    if(command==="frequency-step"){
      const amp=ui.get("workflow-amplitude_vpp");amp.value="0.25";amp.listeners.get("input")();
      const offset=ui.get("workflow-offset_v");offset.value="0.1";offset.listeners.get("input")();
      const load=ui.get("workflow-load");load.value="high-z";load.listeners.get("change")();
    }
    if(command==="waveform-sequence"){
      ui.get("workflow-add-sine").listeners.get("click")();
      ui.get("workflow-add-square").listeners.get("click")();
      const card=ui.get("workflow-step-2");card.open=true;card.listeners.get("toggle")();
      const duration=ui.get("workflow-step-2-duration");duration.value="3";duration.listeners.get("input")();
      Object.assign(review,{step_count:2,execution_units:2,total_wait_seconds:4});
    }
    if(command==="software-sequence"){
      const category=ui.get("workflow-action-category");category.value="wait";category.listeners.get("change")();
      ui.get("workflow-add-wait").listeners.get("click")();
    }
    assert.equal(ui.get("workflow-run").disabled,true,command);
    await ui.get("workflow-review").listeners.get("click")();await settled();
    const plan=ui.get("workflow-review-result");
    const segments=preview()?walk(preview()).filter(n=>n.className==="workflow-plot-segment"):[];
    if(command==="output-cycle"){
      assert.equal(segments.length,6);
      assert.equal(segments.at(-1).title,"OFF · 1 s · 8 s → 9 s");
      assert.ok(preview().textContent.includes("100"));
    }else if(command==="amplitude-ramp" || command==="frequency-step"){
      assert.equal(segments[0].title,command==="amplitude-ramp"?"100 mVpp · 100 ms · 0 s → 100 ms":"1 kHz · 100 ms · 0 s → 100 ms");
      assert.equal(segments.at(-1).title,command==="amplitude-ramp"?"200 mVpp · 100 ms · 100 ms → 200 ms":"2.5 kHz · 100 ms · 200 ms → 300 ms");
    }else if(command==="waveform-sequence"){
      assert.deepEqual(segments.map(n=>n.title),["1. Sine · 1 s · 0 s → 1 s","2. Square · 3 s · 1 s → 4 s"]);
    }else if(command==="software-sequence"){
      assert.ok(preview().textContent.includes("0 s → 1 s"));
    }
    assert.equal(plan.hidden,false,command);
    assert.ok(plan.textContent.includes(label),command);
    assert.ok(plan.textContent.includes("Review passed"),command);
    assert.ok(!ui.get("workspace-info").textContent.includes("Execution Review"),command);
    assert.equal(ui.get("workflow-run").disabled,false,command);
    if(command==="quick-output-preset"){
      assert.ok(!plan.textContent.includes("Execution units"));
      assert.ok(!plan.textContent.includes("Scheduled wait"));
    } else if(command==="timed-output") {
      const rows=Object.fromEntries(plan.children[1].children.map(row=>row.children.map(cell=>cell.textContent)));
      assert.equal(rows.Waveform,"Sine");
      assert.equal(rows["Output duration"],"1 s");
      assert.ok(rows["Waveform settings"].includes("2.345 kHz"));
      assert.ok(rows["Waveform settings"].includes("100 mVpp"));
      assert.ok(rows["Waveform settings"].includes("0 V"));
      assert.ok(rows["Waveform settings"].includes("50 Ω"));
      const sent=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
      assert.equal(sent.arguments.waveform.arguments.frequency_hz,2345);
      assert.ok(!Object.hasOwn(rows,"Scheduled wait"));
    } else {
      assert.ok(plan.textContent.includes("Scheduled wait"),command);
      if(command==="amplitude-ramp")assert.ok(plan.textContent.includes("2.345 kHz"));
      if(command==="frequency-step")for(const value of ["250 mVpp","100 mV","High Z"])assert.ok(plan.textContent.includes(value));
      if(command==="waveform-sequence"){
        assert.ok(plan.textContent.includes("1. Sine · 1 s"));
        assert.ok(plan.textContent.includes("2. Square · 3 s"));
        assert.ok(plan.textContent.includes("4 s"));
      }
    }
    ui.get("language").listeners.get("click")();
    assert.ok(plan.textContent.includes("檢查通過"),command);
    if(command==="timed-output") {
      const rows=Object.fromEntries(plan.children[1].children.map(row=>row.children.map(cell=>cell.textContent)));
      assert.equal(rows["波形"],"正弦波");
      assert.equal(rows["輸出時間"],"1 s");
      assert.ok(rows["波形設定"].includes("頻率"));
      assert.ok(rows["波形設定"].includes("2.345 kHz"));
      assert.ok(!Object.hasOwn(rows,"排程等待"));
    }
    if(command==="waveform-sequence"){
      assert.ok(plan.textContent.includes("1. 正弦波 · 1 s"));
      assert.ok(plan.textContent.includes("2. 方波 · 3 s"));
    }
    ui.get("language").listeners.get("click")();
  }
  // Timed Output accepts advanced waveforms, not just CW. Compare the
  // accepted request's mode-specific settings with the reviewed summary.
  openWorkspace(ui,"workflows","timed-output");
  const desc=n=>[n,...(n.children??[]).flatMap(desc)];
  for(const [category,mode,key,value,en,zh,expected] of [
    ["modulation","am","depth_percent","73","Depth","深度","73"],
    ["modulation","fm","deviation_hz","123","Frequency deviation","頻率偏移","123 Hz"],
    ["modulation","pm","deviation_deg","37","Phase deviation","相位偏移","37 °"],
    ["modulation","fsk","hop_frequency_hz","3456","Hop frequency","跳頻頻率","3.456 kHz"],
    ["modulation","bpsk","phase_shift_deg","90","Phase shift","相位移","90 °"],
    ["modulation","pwm","deviation_s","0.00002","Width deviation","寬度偏移","20 µs"],
    ["modulation","sum","amplitude_percent","13","Sum amplitude","相加振幅","13"],
    ["burst","counted","count","7","Count (cycles)","計數（週期）","7"],
    ["burst","gated","start_phase_deg","30","Burst start phase","突發起始相位","30 °"]
  ]){
    const select=ui.get("workflow-action-category");select.value=category;select.listeners.get("change")();
    ui.get("workflow-add-"+mode).listeners.get("click")();
    const card=desc(ui.get("workspace-info")).find(n=>/^workflow-step-\d+$/.test(n.id??""));
    const field=ui.get(card.id+"-"+key);field.value=value;field.listeners.get("input")();
    assert.equal(ui.get("workflow-run").disabled,true,mode);
    await ui.get("workflow-review").listeners.get("click")();await settled();
    const plan=ui.get("workflow-review-result");
    const rows=()=>Object.fromEntries(plan.children[1].children.map(row=>row.children.map(cell=>cell.textContent)));
    assert.ok(rows()["Advanced settings"].includes(en),mode);
    assert.ok(rows()["Advanced settings"].includes(expected),mode);
    ui.get("language").listeners.get("click")();
    assert.ok(rows()["進階設定"].includes(zh),mode);
    assert.ok(rows()["進階設定"].includes(expected),mode);
    ui.get("language").listeners.get("click")();
  }
  openWorkspace(ui,"output","output");
  assert.equal(ui.get("workflow-review-result").hidden,true);
  assert.equal(ui.get("workflow-review-result").textContent,"");
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow schedules preserve reviewed burst and trigger conditions without promising playback", async () => {
  const burst={count:3,trigger_source:"bus",period_s:null,start_phase_deg:0};
  const configure={action:"configure-sine",channel:1,frequency_hz:1000,amplitude_vpp:.1};
  const output=enabled=>({action:"output",channel:1,enabled});
  const wait=seconds=>({action:"wait",seconds});
  const review={status:"planned",step_count:8,loop_count:1,execution_units:8,channels:[1],
    total_wait_seconds:4,writes:true,enables_output:true,contains_trigger:false,steps:[
      configure,output(true),wait(1),output(false),{...configure,burst},output(true),wait(3),output(false),
    ]};
  const ui=browser({selection:{planning_model:"keysight-33512b"},workflowReview:review,confirmGroupOn:()=>true});
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  async function load(doc){
    const file=ui.get("workflow-load");
    file.files=[{size:500,text:async()=>JSON.stringify(doc)}];
    await file.listeners.get("change")();await settled();
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,false);
  }
  await settled();
  openWorkspace(ui,"workflows","waveform-sequence");
  const cw={action:"configure-sine",arguments:{frequency_hz:1000,amplitude_vpp:.1}};
  const counted={...cw,arguments:{...cw.arguments,burst:{mode:"counted",count:3,trigger_source:"bus"}}};
  await load([{waveform:cw,duration_s:1},{waveform:counted,duration_s:3}]);
  const preview=()=>ui.get("workflow-preview");
  const segments=()=>walk(preview()).filter(n=>n.className==="workflow-plot-segment");
  assert.deepEqual(segments().map(n=>n.title),["1. Sine · 1 s · 0 s → 1 s",
    "2. Sine · Counted burst · BUS trigger required · 3 s · 1 s → 4 s"]);
  assert.ok(preview().textContent.includes("No BUS trigger is scheduled"));
  assert.ok(preview().textContent.includes("not guaranteed waveform playback durations"));
  ui.get("language").listeners.get("click")();
  assert.ok(preview().textContent.includes("計數突發 · 須由 BUS 觸發"));
  ui.get("language").listeners.get("click")();
  openWorkspace(ui,"workflows","software-sequence");
  const software=[{...counted,arguments:{...counted.arguments,channel:1}},
    {action:"output",arguments:{channel:1,enabled:true}},{action:"wait",arguments:{seconds:1}},
    {action:"trigger",arguments:{}},{action:"wait",arguments:{seconds:3}},
    {action:"output",arguments:{channel:1,enabled:false}}];
  Object.assign(review,{step_count:6,execution_units:6,contains_trigger:true,steps:[
    {...configure,burst},output(true),wait(1),{action:"trigger"},wait(3),output(false),
  ]});
  await load({version:1,steps:software});
  const rows=()=>walk(preview()).filter(n=>n.className==="workflow-timeline-row");
  assert.deepEqual(rows().map(n=>n.children[1].textContent),[
    "CH1 · ON · Sine · Counted burst · BUS trigger required",
    "CH1 · ON · Sine · Counted burst · BUS trigger required",
  ]);
  assert.ok(preview().textContent.includes("Bus Trigger · Trigger timing unknown"));
  assert.ok(preview().textContent.includes("does not establish playback start or completion"));
  ui.get("language").listeners.get("click")();
  assert.ok(rows().every(n=>n.children[1].textContent.includes("計數突發 · 須由 BUS 觸發")));
  ui.get("language").listeners.get("click")();
  const operations=()=>walk(preview()).filter(n=>n.className?.includes("workflow-preview-step"));
  // A Core joint plan supplies the carrier/channel, not the nested settings.
  const tracking={action:"configure-tracking",arguments:{mode:"on",reference_channel:1}};
  const tracked={action:"configure-tracked-waveform",arguments:{waveform:"sine",arguments:software[0].arguments}};
  const group=enabled=>({action:"output",arguments:{channel:"all",enabled}});
  const trackedSteps=[tracking,tracked,group(true),software[2],software[3],software[4],group(false)];
  const trackedPlan={action:"configure-tracked-waveform",channel:1,waveform:"sine",channels:[1,2],output_state:"off"};
  const trackingPlan={action:"configure-tracking",tracking:"on",reference_channel:1,channels:[1,2],output_state:"off"};
  const groupPlan=enabled=>({action:"output",channel:"all",channels:[1,2],requested_output_state:enabled?"on":"off"});
  Object.assign(review,{step_count:7,execution_units:7,channels:[1,2],total_wait_seconds:4,steps:[
    trackingPlan,trackedPlan,groupPlan(true),wait(1),{action:"trigger"},wait(3),groupPlan(false),
  ].map((step,i)=>({...step,step:i+1}))});
  await load({version:1,steps:trackedSteps});
  assert.deepEqual(rows().map(row=>row.children.slice(1).map(n=>n.textContent)),[
    ["CH1 · ON · Sine · Counted burst · BUS trigger required","CH2 · ON · Sine · Counted burst · BUS trigger required"],
    ["CH1 · ON · Sine · Counted burst · BUS trigger required","CH2 · ON · Sine · Counted burst · BUS trigger required"],
  ]);
  assert.ok(operations().some(n=>n.textContent.includes("Sine · Counted burst · BUS trigger required")));
  ui.get("language").listeners.get("click")();
  assert.ok(rows().every(row=>row.children.slice(1).every(n=>n.textContent.includes("計數突發 · 須由 BUS 觸發"))));
  ui.get("language").listeners.get("click")();
  // Portable imports retain Core-accepted spellings; only the preview is normalized.
  for(const [settings,en,zh] of [
    [{burst:{mode:"counted",count:3,trigger_source:" BUS "}},"BUS trigger required","須由 BUS 觸發"],
    [{burst:{mode:"counted",count:3,trigger_source:" EXTERNAL "}},"External trigger required","須由外部觸發"],
    [{burst:{mode:"counted",count:3,trigger_source:" TIMER ",trigger_timer_s:1}},"Timer trigger","計時器觸發"],
    [{am:{am_type:" DSSC ",depth_percent:50}},"AM-DSSC","AM-DSSC"],
    [{burst:{mode:"counted",count:3,trigger_source:"BU\u017f"}},"BUS trigger required","須由 BUS 觸發"],
    [{burst:{mode:"counted",count:3,trigger_source:"\u0085BUS\u0085"}},"BUS trigger required","須由 BUS 觸發"],
    [{burst:{mode:"counted",count:3,trigger_source:"\u001c IMMEDIATE \u001f"}},"Immediate trigger","立即觸發"],
    [{am:{am_type:"D\u017f\u017fC",depth_percent:50}},"AM-DSSC","AM-DSSC"],
    [{am:{am_type:"D\u00dfC",depth_percent:50}},"AM-DSSC","AM-DSSC"],
    [{am:{am_type:"D\u1e9eC",depth_percent:50}},"AM-DSSC","AM-DSSC"],
  ]){
    const imported={...tracked,arguments:{waveform:"sine",arguments:{channel:1,frequency_hz:1000,amplitude_vpp:.1,...settings}}};
    await load({version:1,steps:[tracking,imported,...trackedSteps.slice(2)]});
    assert.ok(rows().every(row=>row.children.slice(1).every(n=>n.textContent.includes(en))),en);
    assert.ok(operations().some(n=>n.textContent.includes(en)),en);
    ui.get("language").listeners.get("click")();
    assert.ok(rows().every(row=>row.children.slice(1).every(n=>n.textContent.includes(zh))),zh);
    assert.ok(operations().some(n=>n.textContent.includes(zh)),zh);
    // Display normalization must not change the portable document or Review.
    const submitted=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
    assert.deepEqual(submitted.arguments.document.steps[1].arguments,imported.arguments);
    await ui.get("workflow-save").listeners.get("click")();await settled();
    assert.deepEqual(JSON.parse(ui.downloads.at(-1)).steps[1].arguments,imported.arguments);
    ui.get("language").listeners.get("click")();
  }
  // Sweep action names already identify the mode; add only its trigger condition.
  const sweeps=[
    {action:"configure-sine-sweep",arguments:{channel:1,start_frequency_hz:1000,stop_frequency_hz:2000,spacing:"linear",sweep_time_s:1,amplitude_vpp:.1,trigger_source:"external"}},
    {action:"configure-sine-list-sweep",arguments:{channel:1,frequencies_hz:[1000,2000],amplitude_vpp:.1,trigger_source:"bus"}},
  ];
  Object.assign(review,{step_count:2,execution_units:2,channels:[1],total_wait_seconds:0,steps:sweeps.map((s,i)=>({
    action:s.action,step:i+1,...s.arguments
  }))});
  await load({version:1,steps:sweeps});
  assert.ok(operations().some(n=>/Sine · Frequency Sweep · CH1 · External trigger required/i.test(n.textContent)));
  assert.ok(operations().some(n=>/Sine · List Sweep · CH1 · BUS trigger required/i.test(n.textContent)));
  ui.get("language").listeners.get("click")();
  assert.ok(operations().some(n=>n.textContent.includes("正弦波 · 頻率掃頻 · CH1 · 須由外部觸發")));
  assert.ok(operations().some(n=>n.textContent.includes("正弦波 · 清單掃頻 · CH1 · 須由 BUS 觸發")));
  ui.get("language").listeners.get("click")();
  // Zero scheduled waits still expose known configuration/trigger information.
  const noWait=[software[0],software[1],software[3],software[5]];
  Object.assign(review,{step_count:4,execution_units:4,channels:[1],total_wait_seconds:0,steps:[
    {...configure,burst},output(true),{action:"trigger"},output(false),
  ].map((step,i)=>({...step,step:i+1}))});
  await load({version:1,steps:noWait});
  assert.equal(rows().length,0);
  assert.ok(operations().some(n=>n.textContent.includes("Counted burst · BUS trigger required")));
  assert.ok(preview().textContent.includes("No scheduled waits."));
  ui.get("language").listeners.get("click")();
  assert.ok(operations().some(n=>n.textContent.includes("計數突發 · 須由 BUS 觸發")));
  ui.get("language").listeners.get("click")();
  const remove=walk(ui.get("workspace-info")).find(n=>n.id?.match(/^workflow-step-\d+-remove$/));
  assert.ok(remove);
  await remove.listeners.get("click")();
  assert.ok(!preview().textContent.includes("BUS trigger required"));
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("Live workflow Run shares explicit resource admission and explains authorization", async () => {
  const selected = {mode:"live",resource:"fixture-original",detected_model:"keysight-33521b",authorized:true};
  const cases = [
    ["quick-output-preset", null, true, false],
    ["timed-output", null, true, true],
    ["software-sequence", {action:"status",arguments:{channel:1}}, false, false],
    ["software-sequence", {action:"output",arguments:{channel:1,enabled:false}}, true, false],
  ];
  for(const [workspace,step,writes,enables_output] of cases){
    const review={status:"planned",execution_units:1,step_count:1,loop_count:1,
      channels:[1],total_wait_seconds:0,writes,enables_output,steps:[]};
    const ui=browser({selection:selected,workflowReview:review,confirmGroupOn:()=>true,
      lostPath:"/api/jobs",rejectMutation:true});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-"+workspace).listeners.get("click")();
    if(step){
      const document={version:1,steps:[step]};
      const input=ui.get("workflow-load");
      input.files=[{name:"portable.json",size:100,text:async()=>JSON.stringify(document)}];
      await input.listeners.get("change")();await settled();
    }
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,false);
    for(const value of ["fixture-other",""]){
      ui.get("resource").value=value;ui.get("resource").listeners.get("input")();
      assert.equal(ui.get("workflow-run").disabled,true);
      assert.equal(ui.get("read-status").disabled,true);
      assert.equal(ui.get("workspace-on").disabled,true);
      assert.equal(ui.get("workspace-off").disabled,true);
      assert.equal(ui.get("workflow-run-reason").hidden,false);
      assert.ok(ui.get("workflow-run-reason").textContent.includes("VISA resource"));
      await ui.get("workflow-run").listeners.get("click")();await settled();
    }
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
    ui.get("resource").value=selected.resource;ui.get("resource").listeners.get("input")();
    assert.equal(ui.get("workflow-run").disabled,false);
    assert.equal(ui.get("workflow-run-reason").hidden,true);

    // A committed authorization change invalidates the old review. Review
    // again; read-only remains allowed, while OFF-only also needs write permission.
    ui.context.authorized=false;ui.context.revision++;
    ui.peer.get("focus")();await settled();
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,writes);
    assert.equal(ui.get("workflow-run-reason").hidden,!writes);
    if(writes){
      assert.ok(ui.get("workflow-run-reason").textContent.includes("Live write authorization"));
      assert.equal(ui.get("workflow-run").title,ui.get("workflow-run-reason").textContent);
      await ui.get("workflow-run").listeners.get("click")();await settled();
      assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
    }
    ui.get("language").listeners.get("click")();
    if(writes)assert.ok(ui.get("workflow-run-reason").textContent.includes("授權寫入實機"));
    ui.context.authorized=true;ui.context.revision++;
    ui.peer.get("focus")();await settled();
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,false);
    assert.equal(ui.get("workflow-run-reason").hidden,true);
    await ui.get("workflow-run").listeners.get("click")();await settled();
    const posts=ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST");
    assert.equal(posts.length,1);
    assert.equal(JSON.parse(posts[0].body).arguments.confirm_output,enables_output);
  }
});

test("workflow invalid local draft explains the blocked review and recovers without submitting", async () => {
  const ui=browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
    workflowReview:{status:"planned",execution_units:4,step_count:4,loop_count:1,
      channels:[1],total_wait_seconds:1,writes:true,enables_output:true,steps:[]}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-timed-output").listeners.get("click")();
  const frequency=ui.get("workflow-step-1-frequency_hz");
  const reason=ui.get("workflow-run-reason");
  assert.equal(ui.get("workflow-review").attributes["aria-describedby"],reason.id);
  for(const value of ["-1","21000000",""]){
    frequency.value=value;frequency.listeners.get("input")();
    assert.equal(ui.get("workflow-review").disabled,true);
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.ok(!reason.hidden && reason.textContent.includes("Step 1") && reason.textContent.includes("Frequency"));
  }
  ui.get("language").listeners.get("click")();
  assert.ok(ui.get("workflow-run-reason").textContent.includes("步驟 1"));
  assert.ok(ui.get("workflow-run-reason").textContent.includes("頻率"));
  const corrected=ui.get("workflow-step-1-frequency_hz");
  corrected.value="1000";corrected.listeners.get("input")();
  assert.equal(ui.get("workflow-review").disabled,false);
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.ok(ui.get("workflow-run-reason").textContent.includes("檢查"));
  assert.ok(ui.requests.every(r=>r.method==="GET"));
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  assert.equal(ui.get("workflow-run-reason").hidden,true);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow nested editors retain shared Pulse duty, sample-rate units and local preview collapse", async () => {
  const ui = browser();
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-timed-output").listeners.get("click")();
  ui.get("workflow-add-pulse").listeners.get("click")();
  assert.equal(ui.get("workflow-step-2-duty").textContent, "Derived duty cycle (%): 10");
  const width = ui.get("workflow-step-2-pulse_width_s");
  width.value = "0.0002"; width.listeners.get("input")();
  assert.equal(ui.get("workflow-step-2-duty").textContent, "Derived duty cycle (%): 20");
  ui.get("command-output-cycle").listeners.get("click")();
  const preview = ui.get("workflow-preview");
  assert.equal(preview.open, true);
  preview.open = false; preview.listeners.get("toggle")();
  ui.get("language").listeners.get("click")();
  assert.equal(ui.get("workflow-preview").open, false);
  ui.get("command-timed-output").listeners.get("click")();
  assert.ok(ui.get("workflow-step-2-duty").textContent.includes("20"));
  ui.get("command-software-sequence").listeners.get("click")();
  const cat = ui.get("workflow-action-category");
  cat.value = "arbitrary"; cat.listeners.get("change")();
  ui.get("workflow-add-arbitrary-waveform:configure-arbitrary").listeners.get("click")();
  const card = ui.get("workflow-step-1"); card.open = true; card.listeners.get("toggle")();
  const rate=ui.get("workflow-step-1-sample_rate_hz");
  assert.ok(rate.attributes["aria-label"].includes("Sa/s"));
  assert.equal(rate.value,"1000000");
  assert.ok(ui.requests.every(r=>r.method==="GET"));
});

test("counted burst and nested LIST explain the actual units and keep workflow edits local", async () => {
  const ui = browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},
    dualModelMetadata:{advanced_modes_by_waveform:{sine:["burst","list-sweep"],prbs:["burst"]}},
    confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:3,step_count:3,
      loop_count:1,channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();
  chooseMode(ui,"burst","counted");
  const carrier = ui.get("editor-carrier");
  carrier.value="prbs";carrier.listeners.get("change")();
  function checkCount(input, bits, zh) {
    const unit = zh ? (bits ? "位元" : "週期") : (bits ? "bits" : "cycles");
    assert.ok(input.attributes["aria-label"].includes(unit));
    const help = ui.get(input.attributes["aria-describedby"]);
    assert.ok(help.textContent.includes(unit));
    assert.ok(!help.textContent.includes(zh ? (bits ? "週期" : "位元") : (bits ? "cycles" : "bits")));
  }
  checkCount(ui.get("editor-count"),true,false);
  ui.get("language").listeners.get("click")();
  checkCount(ui.get("editor-count"),true,true);
  ui.get("editor-carrier").value="sine";ui.get("editor-carrier").listeners.get("change")();
  checkCount(ui.get("editor-count"),false,true);
  ui.get("language").listeners.get("click")();
  checkCount(ui.get("editor-count"),false,false);
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const burst={mode:"counted",count:100,start_phase_deg:0,trigger_source:"immediate",period_s:.02};
  const doc={version:1,steps:[
    {action:"configure-prbs",arguments:{channel:1,bit_rate_bps:1e6,pattern:"PN7",amplitude_vpp:.1,offset_v:0,load:"50",burst}},
    {action:"configure-sine",arguments:{channel:1,frequency_hz:1000,amplitude_vpp:.1,offset_v:0,load:"50",burst}},
    {action:"configure-sine-list-sweep",arguments:{channel:1,frequencies_hz:[1000,2000],dwell_s:.001,
      amplitude_vpp:.1,offset_v:0,load:"50",trigger_source:"immediate"}},
  ]};
  const file=ui.get("workflow-load");
  file.files=[{size:2000,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const cards=()=>walk(ui.get("workspace-info")).filter(n=>n.className==="stage4-step workflow-step");
  const ids=cards().map(n=>n.id);
  assert.equal(ids.length,3);
  for(const card of cards()){card.open=true;card.listeners.get("toggle")();}
  const get=(i,key)=>ui.get(ids[i]+(key?"-"+key:""));
  function checkList(zh, count) {
    const inputs=Array.from({length:count},(_,i)=>get(2,"frequencies_hz-"+i));
    const table=walk(get(2)).find(n=>n.className==="editor-list-table");
    assert.ok(table);
    const heading=walk(get(2)).find(n=>n.className==="row editor-list-toolbar");
    const unitLabel=(zh?"有序頻率清單":"Ordered frequencies")+" (Hz)";
    assert.ok(heading.textContent.includes(unitLabel));
    assert.ok(table.children[0].textContent.includes(unitLabel));
    assert.equal(walk(table).filter(n=>n.className==="editor-point").length,count);
    assert.equal(walk(table).filter(n=>n.className==="field-help").length,0);
    assert.ok(inputs.every(input=>table.contains(input)));
    const id=inputs[0].attributes["aria-describedby"];
    assert.ok(id);
    const help=ui.get(id);
    assert.ok(get(2).contains(help));
    assert.ok(help.textContent.includes(zh?"點數":"Points"));
    assert.ok(help.textContent.includes("1 – 128"));
    assert.ok(help.textContent.includes(zh?"名義範圍":"Nominal range"));
    assert.ok(help.textContent.includes("20000000 Hz"));
    for(const input of inputs){
      assert.equal(input.attributes["aria-describedby"],id);
      assert.ok(input.attributes["aria-label"].includes(unitLabel));
    }
  }
  checkCount(get(0,"count"),true,false);checkCount(get(1,"count"),false,false);checkList(false,2);
  const before=ui.requests.length;
  ui.get("language").listeners.get("click")();
  checkCount(get(0,"count"),true,true);checkCount(get(1,"count"),false,true);checkList(true,2);
  assert.equal(ui.requests.length,before);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  get(2,"list-add").listeners.get("click")();
  assert.equal(ui.document.activeElement,get(2,"frequencies_hz-2"));
  assert.equal(get(2,"frequencies_hz-2").scrolledIntoView,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  checkList(true,3);
  const input=get(2,"frequencies_hz-2");
  assert.equal(input.value,"2000");
  input.value="3000";input.listeners.get("input")();
  get(2,"list-up-2").listeners.get("click")();
  assert.equal(ui.document.activeElement,get(2,"frequencies_hz-1"));
  assert.equal(get(2,"frequencies_hz-1").scrolledIntoView,true);
  get(2,"list-remove-2").listeners.get("click")();
  checkList(true,2);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const review=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.document;
  assert.deepEqual(review.steps[2].arguments.frequencies_hz,[1000,3000]);
  assert.equal(review.steps[0].arguments.burst.count,100);
  assert.equal(review.steps[1].arguments.burst.count,100);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow cleanup evidence displays only the confirmed output, not fresh waveform settings", async () => {
  const ui = browser({selection:{planning_model:"keysight-33512b",readback:{
    "1:basic": {state:"stale",data:{function:"SIN",output_state:"on"}},
    "1:output-evidence": {state:"available",data:{output_state:"off",source:"workflow_cleanup"}},
    "2:basic": {state:"stale",data:{function:"SIN",output_state:"on"}},
  }}});
  await settled();
  assert.equal(ui.get("readback").children[0].dataset.state,"off");
  assert.ok(ui.get("readback").children[0].textContent.includes("Confirmed by workflow cleanup"));
  assert.ok(ui.get("readback").children[0].textContent.includes("Stale"));
  assert.equal(ui.get("readback").children[1].dataset.state,"unknown");
  for(const kind of ["output","waveform"]){
    ui.context.readback["1:"+kind]={state:"available",data:{settings:{output_state:"on"}}};
    ui.peer.get("focus")(); await settled();
    assert.equal(ui.get("readback").children[0].dataset.state,"unknown");
    ui.context.readback["1:output-evidence"]={state:"available",data:{output_state:"on",source:kind}};
    ui.peer.get("focus")(); await settled();
    assert.equal(ui.get("readback").children[0].dataset.state,"on");
    ui.context.readback["1:"+kind].state="stale";
    ui.peer.get("focus")(); await settled();
    assert.equal(ui.get("readback").children[0].dataset.state,"unknown");
    delete ui.context.readback["1:"+kind];
    ui.context.readback["1:output-evidence"]={state:"available",data:{output_state:"off",source:"workflow_cleanup"}};
  }
  ui.context.readback.topology={state:"available",data:{channel_status:{"1":{output_state:"off"}}}};
  ui.context.readback["1:output-evidence"]={state:"available",data:{output_state:"off",source:"topology"}};
  ui.peer.get("focus")(); await settled();
  assert.equal(ui.get("readback").children[0].dataset.state,"off");
  ui.context.readback.topology.state="stale";
  ui.peer.get("focus")(); await settled();
  assert.equal(ui.get("readback").children[0].dataset.state,"unknown");
  ui.context.readback["1:basic"]={state:"available",data:{function:"SIN",output_state:"on"}};
  ui.peer.get("focus")(); await settled();
  assert.equal(ui.get("readback").children[0].dataset.state,"on");
});


test("workflow output channel choices respect model and Live policy", async () => {
  for (const [selection, expected] of [
    [{planning_model:"keysight-33521b"}, ["1"]],
    [{planning_model:"keysight-33512b"}, ["1","2","all"]],
    [{planning_model:"keysight-33512b",mode:"live",detected_model:"keysight-33512b",resource:"fixture",authorized:true}, ["1","2","all"]],
  ]) {
    const ui=browser({selection});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
    const category=ui.get("workflow-action-category");
    category.value="output";category.listeners.get("change")();
    ui.get("workflow-add-output:output").listeners.get("click")();
    const card=ui.get("workflow-step-1");
    card.open=true;card.listeners.get("toggle")();
    assert.deepEqual(ui.get("workflow-step-1-channel").children.map(x=>x.value),expected);
  }
});

test("workflow import and card expansion preserve reviewed document and external focus", async () => {
  const document={version:1,steps:[{action:"status",arguments:{}}]};
  const ui=browser({confirmGroupOn:()=>true,simulateFocusLoss:true,workflowReview:{
    status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
    total_wait_seconds:0,writes:false,enables_output:false,steps:[],
  }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const input=ui.get("workflow-load");
  let release;
  const gate=new Promise(resolve=>release=resolve);
  input.files=[{name:"portable.json",size:100,text:()=>gate}];
  input.focus();
  const importing=input.listeners.get("change")();
  await settled();
  ui.get("theme").focus();
  release(JSON.stringify(document));
  await importing;await settled();
  assert.equal(ui.document.activeElement.id,"theme");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  const first=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.document;
  const card=ui.get("workflow-step-1");
  card.open=true;card.listeners.get("toggle")();
  assert.equal(ui.get("workflow-run").disabled,false);
  assert.equal(ui.get("workflow-step-1-channel").value,"1");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const second=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.document;
  assert.deepEqual(second,first);
  assert.deepEqual(second.steps[0].arguments,{});

  const rejected=browser({lostPath:"/api/workflows/import",rejectMutation:true,rejectCode:"invalid_request",
    rejectDetails:{failed_step:{step:2}},simulateFocusLoss:true});
  await settled();
  rejected.get("category-workflows").listeners.get("click")();
  rejected.get("command-timed-output").listeners.get("click")();
  const bad=rejected.get("workflow-load");
  let rejectRelease;
  const rejectGate=new Promise(resolve=>rejectRelease=resolve);
  bad.files=[{name:"invalid.json",size:10,text:()=>rejectGate}];
  bad.focus();
  const failing=bad.listeners.get("change")();
  await settled();
  rejected.get("theme").focus();
  rejectRelease("{}");
  await failing;await settled();
  assert.equal(rejected.document.activeElement.id,"theme");
  assert.ok(rejected.get("workflow-step-1-summary").textContent.includes("Sine"));
  assert.ok(rejected.get("workflow-document-error").textContent.includes("Step 2"));
});


test("nested workflow native import preserves review until confirmed replacement", async () => {
  let accept=false, prompts=0;
  const document={version:1,name:"REPLACEMENT",sample_rate_hz:1e6,amplitude_vpp:.1,
    offset_v:0,load:"50",trigger_source:"bus",steps:[{waveform:"WAVE_B",play_control:"once"}]};
  const ui=browser({selection:{mode:"dry-run"},stagedSequence:document,rejectSequenceName:"invalid.json",
    confirmGroupOn:()=>{prompts++;return accept;},workflowReview:{
      status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
      total_wait_seconds:0,writes:true,enables_output:false,steps:[],
    }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const category=ui.get("workflow-action-category");
  category.value="arbitrary";category.listeners.get("change")();
  ui.get("workflow-add-native-sequence:configure-arbitrary-sequence").listeners.get("click")();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const text=()=>walk(ui.get("workflow-review-result")).map(n=>n.textContent).join(" ");
  assert.ok(text().includes("Arbitrary waveform references and available memory are not verified"));
  const requests=ui.requests.length;
  ui.get("language").listeners.get("click")();
  assert.ok(text().includes("尚未驗證任意波形參照及可用記憶體容量"));
  assert.equal(ui.get("workflow-run").disabled,false);
  ui.get("language").listeners.get("click")();
  assert.equal(ui.requests.length,requests);
  async function load(name){
    const file=ui.get("workflow-step-1-native-load");
    file.files=[{name,size:100,text:async()=>JSON.stringify(document)}];
    await file.listeners.get("change")();await settled();
  }
  await load("invalid.json");
  assert.equal(prompts,0);
  assert.equal(ui.get("workflow-step-1-native-name").value,"TEST_SEQ");
  assert.equal(ui.get("workflow-run").disabled,false);
  await load("native.json");
  assert.equal(prompts,1);
  assert.equal(ui.get("workflow-step-1-native-name").value,"TEST_SEQ");
  assert.equal(ui.get("workflow-run").disabled,false);
  accept=true;await load("native.json");
  assert.equal(prompts,2);
  assert.equal(ui.get("workflow-step-1-native-name").value,"REPLACEMENT");
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
});


test("workflow review rejection retains structured reason and translates on language change", async () => {
  for(const [code,reason,english,chinese,limit] of [
    ["unsupported_instrument","product_live_feature","not supported for live operation on this connection","此連線不支援此功能的實機操作"],
    ["waveform_parameter_error","workflow_channel","does not support this step's channel","不支援此步驟的通道"],
    ["waveform_parameter_error","workflow_two_channel","requires a two-channel model","需要雙通道型號"],
    ["waveform_parameter_error","arbitrary_unsupported","does not support Arbitrary operations","不支援任意波形操作"],
    ["waveform_parameter_error","arbitrary_sample_rate_limit","sample rate exceeds","取樣率超出","160 MSa/s"],
    ["waveform_parameter_error","sine_frequency_range","Sine frequency is outside","正弦波頻率超出","20 MHz"],
    ["waveform_parameter_error","carrier_frequency_range","Carrier frequency","載波頻率超出","20 MHz"],
    ["waveform_parameter_error","ramp_triangle_frequency_range","Ramp or Triangle frequency","斜波或三角波頻率超出","200 kHz"],
    ["waveform_parameter_error","noise_bandwidth_range","Noise bandwidth","雜訊頻寬超出","0.001 Hz – 20 MHz"],
    ["waveform_parameter_error","sweep_frequency_range","Sweep frequency","掃頻頻率超出","20 MHz"],
    ["waveform_parameter_error","list_frequency_range","List frequency","頻率清單超出","20 MHz"],
    ["waveform_parameter_error","modulation_frequency_range","Internal modulation frequency","內部調變頻率超出",null],
    ["waveform_parameter_error","fsk_hop_frequency_range","FSK hop frequency","FSK 跳頻頻率超出",null],
    ["waveform_parameter_error","fm_deviation_range","FM deviation","FM 頻率偏移超出",null],
  ]){
    const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,lostPath:"/api/workflows/review",
      rejectMutation:true,rejectCode:code,rejectReason:reason,rejectDetails:{failed_step:{step:2}}});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
    const file=ui.get("workflow-load");
    const document={version:1,steps:[{action:"wait",arguments:{seconds:0}},
      {action:"status",arguments:{channel:2}}]};
    file.files=[{name:"sequence.json",size:100,text:async()=>JSON.stringify(document)}];
    await file.listeners.get("change")();await settled();
    await ui.get("workflow-review").listeners.get("click")();await settled();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    const texts=()=>walk(ui.get("workflow-review-result")).map(n=>n.textContent).join(" ");
    assert.ok(texts().includes(english));
    if(limit)assert.ok(texts().includes(limit));
    if(["modulation_frequency_range","fsk_hop_frequency_range","fm_deviation_range","ramp_triangle_frequency_range"].includes(reason))
      assert.ok(!texts().includes("20 MHz"));
    assert.ok(texts().includes("Step 2"));
    assert.ok(!texts().includes("differs from the expected model"));
    assert.equal(ui.get("workflow-run").disabled,true);
    const count=ui.requests.length;
    ui.get("language").listeners.get("click")();
    assert.ok(texts().includes(chinese));
    if(limit)assert.ok(texts().includes(limit));
    assert.ok(texts().includes("步驟 2"));
    assert.ok(!texts().includes("Step 2"));
    assert.ok(!ui.get("error").textContent.includes("型號與預期不符"));
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.equal(ui.requests.length,count);
  }
});


test("workflow timeline shows selected and group output states from the Core plan", async () => {
  const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,workflowReview:{
    status:"planned",execution_units:6,step_count:6,loop_count:1,channels:[1,2],
    total_wait_seconds:3,writes:true,enables_output:true,steps:[
      {step:1,action:"output",channel:"all",requested_output_state:"on"},
      {step:2,action:"wait",seconds:1},
      {step:3,action:"output",channel:1,enabled:false},
      {step:4,action:"wait",seconds:1},
      {step:5,action:"output",channel:"all",requested_output_state:"off"},
      {step:6,action:"wait",seconds:1},
    ],
  }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const document={version:1,steps:[
    {action:"output",arguments:{channel:"all",enabled:true}},
    {action:"wait",arguments:{seconds:1}},
    {action:"output",arguments:{channel:1,enabled:false}},
    {action:"wait",arguments:{seconds:1}},
    {action:"output",arguments:{channel:"all",enabled:false}},
    {action:"wait",arguments:{seconds:1}},
  ]};
  const file=ui.get("workflow-load");
  file.files=[{size:400,text:async()=>JSON.stringify(document)}];
  await file.listeners.get("change")();await settled();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const rows=walk(ui.get("workflow-preview")).filter(n=>n.className==="workflow-timeline-row");
  assert.deepEqual(rows.map(row=>row.children.slice(1).map(n=>n.textContent)),[
    ["CH1 · ON · —","CH2 · ON · —"],
    ["CH1 · OFF · —","CH2 · ON · —"],
    ["CH1 · OFF · —","CH2 · OFF · —"],
  ]);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow large portable document saves the exact validated text and reloads it", async () => {
  const ui=browser({confirmGroupOn:()=>true});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const step={action:"configure-sine-list-sweep",arguments:{channel:1,
    frequencies_hz:Array.from({length:128},(_,i)=>1000+i),dwell_s:.001,
    amplitude_vpp:.1,offset_v:0,load:"50",trigger_source:"immediate"}};
  const document={version:1,steps:Array.from({length:250},()=>step)};
  const text=JSON.stringify(document);
  assert.ok(text.length>128*1024);
  async function load(text,size=text.length){
    const file=ui.get("workflow-load");file.files=[{size,text:async()=>text}];
    await file.listeners.get("change")();await settled();
  }
  await load(text);
  assert.equal(ui.get("workflow-save").disabled,false);
  await ui.get("workflow-save").listeners.get("click")();await settled();
  assert.equal(ui.downloads.length,1);
  const exported=ui.downloads[0];
  const request=ui.requests.filter(r=>r.url==="/api/workflows/import").at(-1);
  assert.equal(JSON.parse(request.body).text,exported);
  assert.deepEqual(JSON.parse(exported),{...document,loop_count:1});
  await load(exported);
  assert.equal(ui.get("workflow-save").disabled,false);
  const count=ui.requests.length;
  await load("",16*1024*1024+1);
  assert.equal(ui.requests.length,count);
  assert.ok(ui.get("workflow-document-error").textContent.includes("size"));
  assert.equal(ui.get("workflow-save").disabled,false);
});


test("workflow imports retain hidden verification through unrelated edits and show reviewed effects", async () => {
  const ui=browser({selection:{mode:"dry-run"},confirmGroupOn:()=>true,workflowReview:{
    status:"planned",execution_units:3,step_count:3,loop_count:1,channels:[1],
    total_wait_seconds:0,writes:true,enables_output:false,steps:[],
  }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const doc={version:1,steps:[
    {action:"configure-sine",arguments:{channel:1,frequency_hz:1000,amplitude_vpp:.1,
      am:{modulation_frequency_hz:10,depth_percent:50},verify_readback:true}},
    {action:"read-errors",arguments:{max_reads:20}},
    {action:"configure-arbitrary",arguments:{channel:1,name:"EXP_RISE",sample_rate_hz:1e6,amplitude_vpp:.1,load_builtin:true}},
  ]};
  const file=ui.get("workflow-load");
  file.files=[{size:1000,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  const frequency=ui.get("workflow-step-1-frequency_hz");
  frequency.value="2000";frequency.listeners.get("input")();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const request=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
  assert.equal(request.arguments.document.steps[0].arguments.frequency_hz,2000);
  assert.equal(request.arguments.document.steps[0].arguments.verify_readback,true);
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const texts=walk(ui.get("workflow-review-result")).map(n=>n.textContent).join(" ");
  assert.ok(texts.includes("Drain error queue"));
  assert.ok(texts.includes("Load built-in waveform if needed"));
  assert.ok(texts.includes("EXP_RISE"));
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});


test("workflow imports display Core-accepted choices and defaults without changing the reviewed document", async () => {
  const review={status:"planned",execution_units:6,step_count:6,loop_count:1,channels:[1,2],
    total_wait_seconds:0,writes:true,enables_output:false,steps:[]};
  const sine={action:"configure-sine",arguments:{frequency_hz:1000,amplitude_vpp:.1,load:"\u0085HIGH-Z\u0085",
    am:{am_type:"D\u1e9eC",modulation_frequency_hz:10,depth_percent:50}}};
  const software={version:1,steps:[
    sine,
    {action:"configure-output",arguments:{channel:1,load:"HIGH-Z",polarity:"\u0085NORMAL\u0085",autorange_enabled:false}},
    {action:"configure-sine-sweep",arguments:{channel:1,start_frequency_hz:1000,stop_frequency_hz:2000,
      spacing:"\u0085LINEAR\u0085",sweep_time_s:1,amplitude_vpp:.1,trigger_source:"BU\u017f"}},
    {action:"configure-arbitrary",arguments:{channel:1,name:"EXP_RISE",sample_rate_hz:1e6,amplitude_vpp:.1,load:50}},
    {action:"configure-arbitrary-sequence",arguments:{channel:1,document:{version:1,name:"TEST_SEQ",
      sample_rate_hz:1e6,amplitude_vpp:.1,trigger_source:"external",steps:[{waveform:"WAVE_A",play_control:"once"}]}}},
    {action:"configure-tracked-waveform",arguments:{waveform:"sine",arguments:{...sine.arguments,channel:1}}},
  ]};
  for(const [entry,document] of [
    ["timed-output",sine],
    ["waveform-sequence",[{waveform:sine,duration_s:1}]],
    ["software-sequence",software],
  ]){
    const ui=browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},
      dualModelMetadata:{advanced_modes_by_waveform:{sine:["am","sweep"]}},
      confirmGroupOn:()=>true,workflowReview:review});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-"+entry).listeners.get("click")();
    const file=ui.get("workflow-load");
    file.files=[{size:2000,text:async()=>JSON.stringify(document)}];
    await file.listeners.get("change")();await settled();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    const cards=()=>walk(ui.get("workspace-info")).filter(n=>n.className==="stage4-step workflow-step");
    const ids=cards().map(n=>n.id);
    const get=key=>{
      const [index,...rest]=String(key).split("-");
      return ui.get(ids[Number(index)-1]+(rest.length?"-"+rest.join("-"):""));
    };
    const reviewDraft=async()=>{
      assert.equal(ui.get("workflow-review").disabled,false);
      await ui.get("workflow-review").listeners.get("click")();await settled();
      return JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments;
    };
    const initial=await reviewDraft();
    const count=entry==="software-sequence"?6:1;
    assert.equal(ids.length,count);
    for(let i=1;i<=count;i++){
      const card=get(i);card.open=true;card.listeners.get("toggle")();
    }
    assert.deepEqual(await reviewDraft(),initial);
    assert.equal(get("1-load").value,"high-z");
    assert.equal(get("1-am_type").value,"dssc");
    const setNumber=(key,value)=>{const el=get(key);el.value=value;el.listeners.get("input")();};
    setNumber("1-frequency_hz","2000");
    if(entry==="software-sequence"){
      assert.equal(get("2-load_mode").value,"high-z");
      assert.equal(get("2-polarity").value,"normal");
      get("2-autorange_enabled").value="true";get("2-autorange_enabled").listeners.get("change")();
      const outputGroup=walk(get("2")).find(n=>n.className==="row output-update-choices");
      assert.equal(outputGroup.children.length,5);
      const shared=get("2-output-update-help");
      for(const choice of outputGroup.children)
        assert.equal(choice.children[0].attributes["aria-describedby"],shared.id);
      const toggle=(key,checked)=>{const el=get("2-update_"+key);el.checked=checked;el.listeners.get("change")();};
      // Both Output Setup surfaces keep unselected fields visible and inactive.
      const visibleField=key=>walk(get("2")).find(n=>n.id===get("2").id+"-"+key);
      const checkDisabled=(key,disabled)=>{
        assert.ok(visibleField(key),key+" must remain visible");
        assert.equal(visibleField(key).disabled,disabled);
      };
      for(const key of ["voltage_limit_low","voltage_limit_high","voltage_limits_enabled","load_ohm"])
        checkDisabled(key,true);
      for(const key of ["load_mode","polarity","autorange_enabled"])checkDisabled(key,false);
      toggle("load",false);
      checkDisabled("load_mode",true);checkDisabled("load_ohm",true);
      const onlySelected=await reviewDraft();
      assert.deepEqual(onlySelected.document.steps[1].arguments,{channel:1,polarity:"normal",autorange_enabled:true});
      toggle("load",true);
      assert.equal(get("2-load_mode").value,"high-z");
      checkDisabled("load_ohm",true);
      get("2-load_mode").value="resistance";get("2-load_mode").listeners.get("change")();
      checkDisabled("load_ohm",false);
      setNumber("2-load_ohm","0");
      assert.equal(ui.get("workflow-review").disabled,true);
      toggle("load",false);
      checkDisabled("load_ohm",true);
      assert.deepEqual((await reviewDraft()).document.steps[1].arguments,onlySelected.document.steps[1].arguments);
      toggle("load",true);
      assert.equal(get("2-load_ohm").value,"0");
      assert.equal(ui.get("workflow-review").disabled,true);
      get("2-load_mode").value="high-z";get("2-load_mode").listeners.get("change")();
      checkDisabled("load_ohm",true);
      toggle("voltage_limit_low",true);
      checkDisabled("voltage_limit_low",false);checkDisabled("voltage_limit_high",false);
      assert.equal(ui.get("workflow-review").disabled,true); // load + bounds requires explicit limit state
      toggle("voltage_limits_enabled",true);
      setNumber("2-voltage_limit_low","-2");
      setNumber("2-voltage_limit_high","-2");
      assert.equal(ui.get("workflow-review").disabled,true); // invalid paired range
      setNumber("2-voltage_limit_high","2");
      const pair=await reviewDraft();
      assert.deepEqual(pair.document.steps[1].arguments,{channel:1,load:"high-z",polarity:"normal",
        voltage_limit_low:-2,voltage_limit_high:2,voltage_limits_enabled:false,autorange_enabled:true});
      toggle("voltage_limit_low",false);
      checkDisabled("voltage_limit_low",true);checkDisabled("voltage_limit_high",true);
      const withoutPair=await reviewDraft();
      assert.ok(!Object.hasOwn(withoutPair.document.steps[1].arguments,"voltage_limit_low"));
      assert.ok(!Object.hasOwn(withoutPair.document.steps[1].arguments,"voltage_limit_high"));
      toggle("voltage_limit_low",true);
      assert.equal(get("2-voltage_limit_low").value,"-2");
      assert.equal(get("2-voltage_limit_high").value,"2");
      assert.equal(get("3-trigger_source").value,"bus");
      assert.equal(get("3-spacing").value,"linear");
      setNumber("3-stop_frequency_hz","3000");
      assert.equal(get("4-offset_v").value,"0");
      assert.equal(get("4-load").value,"50");
      assert.equal(get("5-native-offset_v").value,"0");
      assert.equal(get("5-native-load-value").value,"50");
      assert.equal(get("5-native-slope").value,"positive");
      setNumber("5-native-amplitude_vpp","0.2");
      assert.equal(get("6-load").value,"high-z");
      assert.equal(get("6-am_type").value,"dssc");
      setNumber("6-frequency_hz","3000");
    }
    const edited=await reviewDraft();
    const a=entry==="timed-output"?edited.waveform.arguments:
      entry==="waveform-sequence"?edited.waveforms[0].waveform.arguments:edited.document.steps[0].arguments;
    assert.equal(a.frequency_hz,2000);
    assert.equal(a.load,"high-z");
    assert.equal(a.am.am_type,"dssc");
    assert.equal(a.am.depth_percent,50);
    assert.equal(a.am.modulation_frequency_hz,10);
    if(entry==="software-sequence"){
      const steps=edited.document.steps;
      assert.equal(steps[1].arguments.load,"high-z");
      assert.equal(steps[1].arguments.autorange_enabled,true);
      assert.equal(steps[1].arguments.polarity,"normal");
      assert.equal(steps[1].arguments.voltage_limit_low,-2);
      assert.equal(steps[1].arguments.voltage_limit_high,2);
      assert.equal(steps[1].arguments.voltage_limits_enabled,false);
      assert.equal(steps[2].arguments.trigger_source,"bus");
      assert.equal(steps[2].arguments.stop_frequency_hz,3000);
      assert.equal(steps[2].arguments.spacing,"linear");
      assert.deepEqual(steps[3],software.steps[3]);
      assert.deepEqual(steps[4].arguments.document,{...software.steps[4].arguments.document,amplitude_vpp:.2});
      assert.equal(steps[5].arguments.arguments.frequency_hz,3000);
      assert.equal(steps[5].arguments.arguments.load,"high-z");
      assert.equal(steps[5].arguments.arguments.am.am_type,"dssc");
      assert.equal(steps[5].arguments.arguments.am.depth_percent,50);
    }
    assert.equal(ui.get("workflow-run").disabled,false);
    await ui.get("workflow-save").listeners.get("click")();await settled();
    const saved=JSON.parse(ui.downloads.at(-1));
    assert.deepEqual(saved,entry==="timed-output"?edited.waveform:entry==="waveform-sequence"?edited.waveforms:edited.document);
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
  }
  // Core accepts these spellings; opening and saving must preserve the original
  // document, while editing another field must retain the canonical semantics.
  for(const [settings,expected] of [
    [{burst:{mode:"counted",count:3,trigger_source:"BU\u017f"}},{trigger_source:"bus"}],
    [{burst:{mode:"counted",count:3,trigger_source:"\u0085BUS\u0085"}},{trigger_source:"bus"}],
    [{burst:{mode:"counted",count:3,trigger_source:"external",trigger_slope:"po\u017fitive"}},
      {trigger_source:"external",trigger_slope:"positive"}],
    [{burst:{mode:"gated",polarity:"\u0085INVERTED\u0085"}},{polarity:"inverted"}],
    [{am:{am_type:"D\u1e9eC",modulation_frequency_hz:10,depth_percent:50}},{am_type:"dssc"}],
  ]){
    const waveform={action:"configure-sine",arguments:{frequency_hz:1000,amplitude_vpp:.1,...settings}};
    for(const [entry,doc] of [
      ["timed-output",waveform],
      ["waveform-sequence",[{waveform,duration_s:1}]],
      ["software-sequence",{version:1,loop_count:1,steps:[{...waveform,arguments:{...waveform.arguments,channel:1}}]}],
    ]){
      const ui=browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},
        dualModelMetadata:{advanced_modes_by_waveform:{sine:["am","burst"]}},
        confirmGroupOn:()=>true,workflowReview:review});
      await settled();openWorkspace(ui,"workflows",entry);
      const file=ui.get("workflow-load");
      file.files=[{size:500,text:async()=>JSON.stringify(doc)}];
      await file.listeners.get("change")();await settled();
      const walk=n=>[n,...(n.children??[]).flatMap(walk)];
      const card=walk(ui.get("workspace-info")).find(n=>n.className==="stage4-step workflow-step");
      const field=key=>ui.get(card.id+"-"+key);
      const reviewDraft=async()=>{
        assert.equal(ui.get("workflow-review").disabled,false,entry);
        await ui.get("workflow-review").listeners.get("click")();await settled();
        return JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments;
      };
      const initial=await reviewDraft();
      card.open=true;card.listeners.get("toggle")();
      for(const [key,value] of Object.entries(expected))assert.equal(field(key).value,value,entry+" "+key);
      assert.deepEqual(await reviewDraft(),initial);
      if(entry==="timed-output"){
        for(const zh of [false,true]){
          if(zh)ui.get("language").listeners.get("click")();
          for(const [key,value] of Object.entries(expected))
            assert.ok(ui.get("workflow-review-result").textContent.includes(editorApi.label(key,zh)+": "+editorApi.option(value,zh)),key);
        }
        ui.get("language").listeners.get("click")();
      }
      await ui.get("workflow-save").listeners.get("click")();await settled();
      assert.deepEqual(JSON.parse(ui.downloads.at(-1)),doc);
      field("frequency_hz").value="2000";field("frequency_hz").listeners.get("input")();
      assert.equal(ui.get("workflow-run").disabled,true);
      const edited=await reviewDraft();
      const args=entry==="timed-output"?edited.waveform.arguments:
        entry==="waveform-sequence"?edited.waveforms[0].waveform.arguments:edited.document.steps[0].arguments;
      assert.equal(args.frequency_hz,2000);
      for(const [key,value] of Object.entries(expected))assert.equal((args.burst??args.am)[key],value);
      assert.equal(ui.get("workflow-run").disabled,false);
      assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
    }
  }
  // Output Setup accepts arbitrary numeric resistance, unlike waveform loads.
  // Import validates in Core; display projection must not rewrite a portable
  // value until a real edit, nor block an unrelated output setting change.
  for(const [load,ohms] of [
    ["\u0085 50 \u0085",50],["\u001c75\u001f",75],["５０",50],["1_000",1000],
    [50,50],[" 5e1 ",50],["\u0661\u0662.\u0665",12.5],["𝟡𝟘",90],["1e\u0662",100],
  ]){
    const doc={version:1,loop_count:1,steps:[{action:"configure-output",arguments:{channel:1,load,autorange_enabled:false}}]};
    const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,workflowReview:review});
    await settled();openWorkspace(ui,"workflows","software-sequence");
    const loadFile=async document=>{
      const file=ui.get("workflow-load");file.files=[{size:500,text:async()=>JSON.stringify(document)}];
      await file.listeners.get("change")();await settled();
    };
    const reviewDraft=async()=>{
      assert.equal(ui.get("workflow-review").disabled,false,String(load));
      await ui.get("workflow-review").listeners.get("click")();await settled();
      return JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.document;
    };
    const saveDraft=async()=>{
      await ui.get("workflow-save").listeners.get("click")();await settled();
      return JSON.parse(ui.downloads.at(-1));
    };
    await loadFile(doc);
    const initial=await reviewDraft();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    const card=walk(ui.get("workspace-info")).find(n=>n.className==="stage4-step workflow-step");
    card.open=true;card.listeners.get("toggle")();
    const field=key=>ui.get(card.id+"-"+key);
    assert.equal(field("load_mode").value,"resistance");
    assert.equal(field("load_ohm").value,String(ohms),String(load));
    assert.equal(ui.get("workflow-run").disabled,false);
    assert.deepEqual(await reviewDraft(),initial);
    assert.deepEqual(await saveDraft(),doc);
    const autorange=field("autorange_enabled");
    autorange.value="true";autorange.listeners.get("change")();
    assert.equal(ui.get("workflow-run").disabled,true);
    const edited=await reviewDraft();
    assert.deepEqual(edited.steps[0].arguments,{channel:1,load:ohms,autorange_enabled:true});
    assert.deepEqual(await saveDraft(),edited);
    await loadFile(edited);
    assert.deepEqual(await reviewDraft(),edited);
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
  }

});

test("workflow CSV replacement revokes previous review and token before failed receipt", async () => {
  const ui=browser({stagedFile:{file_token:"old-token",inspection:{sample_count:8}},rejectCsvName:"bad.csv",workflowDiscardBusy:true,
    confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,
      channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const file=ui.get("workflow-load");
  const doc={version:1,steps:[{action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_A",path:"portable.csv"}}]};
  file.files=[{size:200,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  const select=async name=>{
    const input=ui.get("workflow-step-1-csv");input.files=[{name}];
    await input.listeners.get("change")();await settled();
  };
  await select("good.csv");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  // A rejected discard must also revoke Run, while keeping a cleanup reference.
  await select("bad.csv");
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.requests.filter(r=>r.url.includes("/workflow-csv/")).length,1);
  await select("bad.csv");
  const mutations=ui.requests.filter(r=>r.method==="POST");
  assert.equal(mutations.at(-2).url,"/api/arbitrary/discard");
  assert.equal(JSON.parse(mutations.at(-2).body).file_token,"old-token");
  assert.ok(mutations.at(-1).url.includes("/workflow-csv/"));
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.equal(mutations.filter(r=>r.url==="/api/jobs").length,0);
  await select("good.csv");
  assert.equal(ui.get("workflow-review").disabled,false);
  assert.equal(ui.get("workflow-run").disabled,true);
});

test("Output Cycle uses available waveform evidence without issuing a query", async () => {
  const ui=browser({selection:{readback:{
    "1:basic":{state:"stale",data:{function:"SIN"}},
    "1:waveform":{state:"available",data:{function:"SQU",settings:{frequency_hz:2000}}},
  }},workflowReview:{status:"planned",execution_units:8,step_count:4,loop_count:2,
    channels:[1],total_wait_seconds:4,writes:true,enables_output:true,steps:[]}});
  await settled();
  const count=ui.requests.length;
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-output-cycle").listeners.get("click")();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  assert.ok(walk(ui.get("workspace-info")).some(n=>n.textContent==="Current waveform: Square"));
  assert.equal(ui.requests.length,count);
  const waveform=()=>walk(ui.get("workspace-info")).find(n=>n.textContent?.startsWith("Current waveform:"))?.textContent;
  const review=ui.get("workflow-review").listeners.get("click")();
  ui.get("theme").listeners.get("click")(); ui.get("theme").listeners.get("click")();
  assert.equal(waveform(),"Current waveform: Unknown");
  await review;await settled();
  assert.equal(waveform(),"Current waveform: Square");
  assert.equal(ui.get("workflow-run").disabled,false);
  // A genuine loss of evidence must not be mistaken for the transient lock.
  ui.context.readback["1:waveform"].state="stale";
  ui.get("language").listeners.get("click")();
  assert.ok(walk(ui.get("workspace-info")).some(n=>n.textContent==="目前波形：未知"));
  ui.get("language").listeners.get("click")();
  assert.equal(waveform(),"Current waveform: Unknown");
  assert.equal(ui.get("workflow-run").disabled,false);
  assert.deepEqual(ui.requests.slice(count).filter(r=>r.method==="POST").map(r=>r.url),["/api/workflows/review"]);
});


test("workflow staged draft survives same-context cache pressure",async()=>{
  const ui=browser({selection:{planning_model:"keysight-33512b"},stagedFile:{file_token:"pinned-token",inspection:{sample_count:8}},
    confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();ui.get("category-workflows").listeners.get("click")();ui.get("command-software-sequence").listeners.get("click")();
  const file=ui.get("workflow-load");file.files=[{size:200,text:async()=>JSON.stringify({version:1,steps:[{action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_A",path:"portable.csv"}}]})}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  const input=ui.get("workflow-step-1-csv");input.files=[{name:"good.csv"}];await input.listeners.get("change")();await settled();
  const before=ui.requests.length;
  for(const channel of [1,2]){
    ui.get("channel").value=String(channel);ui.get("channel").listeners.get("change")();
     for(const cat of ["operating-mode","arbitrary","output","dual-channel","workflows"]){
      ui.get("category-"+cat).listeners.get("click")();
      const buttons=ui.get("command-list").children.flatMap(p=>p.children).filter(b=>b.id?.startsWith("command-")).map(b=>b.id);
      for(const id of buttons){
        if(id==="command-software-sequence")continue;
        ui.get(id).listeners.get("click")();
        if(cat==="operating-mode"){
          for(const family of ["cw","modulation","burst","sweep"]){
            ui.get("operating-family").value=family;ui.get("operating-family").listeners.get("change")();
            const types=ui.get("operating-type").children.filter(x=>!x.disabled).map(x=>x.value);
            for(const type of types){
              ui.get("operating-type").value=type;ui.get("operating-type").listeners.get("change")();
              const carriers=ui.get("editor-carrier").children.map(x=>x.value);
              for(const carrier of carriers){ui.get("editor-carrier").value=carrier;ui.get("editor-carrier").listeners.get("change")();}
            }
          }
        }
      }
    }
  }
  assert.equal(ui.inspect().draftCount,64);
  ui.get("category-workflows").listeners.get("click")();ui.get("command-software-sequence").listeners.get("click")();
  assert.equal(ui.get("workflow-review").disabled,false);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const req=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
  assert.equal(req.arguments.file_bindings["1"],"pinned-token");
  assert.equal(ui.requests.slice(before).filter(r=>r.method==="POST").length,1);
});

test("workflow Live imported delay remains explicit until deliberately removed", async()=>{
  const ui=browser({selection:{mode:"live",planning_model:"keysight-33512b",detected_model:"keysight-33512b",resource:"fixture",authorized:true},
    confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();ui.get("command-software-sequence").listeners.get("click")();
  const doc={version:1,steps:[{action:"configure-sine-sweep",arguments:{channel:1,start_frequency_hz:1000,stop_frequency_hz:2000,spacing:"linear",sweep_time_s:1,amplitude_vpp:.1,trigger_source:"immediate",trigger_delay_s:0}}]};
  const file=ui.get("workflow-load");file.files=[{size:400,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  const amp=ui.get("workflow-step-1-amplitude_vpp");amp.value="0.2";amp.listeners.get("input")();
  const request=async()=>{await ui.get("workflow-review").listeners.get("click")();await settled();return JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.document.steps[0].arguments;};
  assert.equal((await request()).trigger_delay_s,0);
  const delay=ui.get("workflow-step-1-delay_enabled");assert.equal(delay.checked,true);
  delay.checked=false;delay.listeners.get("change")();
  assert.equal(Object.hasOwn(await request(),"trigger_delay_s"),false);
});

test("workflow cross-channel modulation is identified in all waveform reviews",async()=>{
  for(const command of ["timed-output","waveform-sequence","software-sequence"]){
    const ui=browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},confirmGroupOn:()=>true,
      workflowReview:{status:"planned",execution_units:4,step_count:4,loop_count:1,channels:[1,2],total_wait_seconds:1,writes:true,enables_output:true,steps:[]}});
    await settled();ui.get("category-workflows").listeners.get("click")();ui.get("command-"+command).listeners.get("click")();
    const wave={action:"configure-sine",arguments:{frequency_hz:1000,amplitude_vpp:.1,am:{source:"ch2",depth_percent:50}}};
    const doc=command==="timed-output"?wave:command==="waveform-sequence"?[{waveform:wave,duration_s:1}]:{version:1,steps:[wave]};
    const file=ui.get("workflow-load");file.files=[{size:400,text:async()=>JSON.stringify(doc)}];await file.listeners.get("change")();await settled();
    await ui.get("workflow-review").listeners.get("click")();await settled();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    assert.ok(walk(ui.get("workflow-review-result")).some(n=>n.textContent?.includes("Configure other-channel modulation: CH2")));
  }
});

test("lost workflow CSV response retains discard-only receipt without replay",async()=>{
  const ui=browser({stagedFile:{file_token:"new-token",inspection:{sample_count:8}},loseWorkflowCsv:true,
    confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();ui.get("category-workflows").listeners.get("click")();ui.get("command-software-sequence").listeners.get("click")();
  const file=ui.get("workflow-load");file.files=[{size:200,text:async()=>JSON.stringify({version:1,steps:[{action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_A",path:"portable.csv"}}]})}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  const select=async()=>{const input=ui.get("workflow-step-1-csv");input.files=[{name:"good.csv"}];await input.listeners.get("change")();await settled();};
  await select();
  const uploads=()=>ui.requests.filter(r=>r.url.includes("/workflow-csv/"));
  assert.equal(uploads().length,1);
  const receipt=uploads()[0].url.split("&receipt=")[1];assert.ok(receipt.startsWith("receipt-"));
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  await select();
  assert.equal(uploads().length,2);
  const discard=ui.requests.filter(r=>r.url==="/api/arbitrary/discard").at(-1);
  assert.equal(JSON.parse(discard.body).file_token,receipt);
  assert.equal(ui.get("workflow-review").disabled,false);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments.file_bindings["1"],"new-token");
});

test("workflow Run recovery retains discard-only CSV handles without replay", async () => {
  for (const [options, admitted, missingSibling] of [
    [{lostResponse:"delayed"}, false, false],
    [{fastTerminal:true}, true, false],
    [{rejectMutation:true,rejectCode:"invalid_file_token"}, false, true],
  ]) {
    const stagedFile={file_token:"old-1",inspection:{sample_count:8}};
    const invalidDiscardTokens=[];
    const count=missingSibling?2:1;
    const ui=browser({lostPath:"/api/jobs",...options,stagedFile,invalidDiscardTokens,
      simulateFocusLoss:true,confirmGroupOn:()=>true,workflowReview:{status:"planned",execution_units:count,
        step_count:count,loop_count:1,channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
    const doc={version:1,steps:Array.from({length:count},(_,i)=>({
      action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_"+(i+1),path:"portable.csv"},
    }))};
    const file=ui.get("workflow-load");
    file.files=[{size:400,text:async()=>JSON.stringify(doc)}];
    await file.listeners.get("change")();await settled();
    async function select(i,token){
      stagedFile.file_token=token;
      const input=ui.get("workflow-step-"+i+"-csv");
      input.files=[{name:token+".csv"}];
      await input.listeners.get("change")();await settled();
    }
    for(let i=1;i<=count;i++){
      const card=ui.get("workflow-step-"+i);
      card.open=true;card.listeners.get("toggle")();
      await select(i,"old-"+i);
    }
    const posts=path=>ui.requests.filter(r=>r.url===path && r.method==="POST");
    const review=async()=>{
      await ui.get("workflow-review").listeners.get("click")();await settled();
      return JSON.parse(posts("/api/workflows/review").at(-1).body).arguments.file_bindings;
    };
    const bindings=Object.fromEntries(Array.from({length:count},(_,i)=>[String(i+1),"old-"+(i+1)]));
    assert.deepEqual(await review(),bindings);
    assert.equal(ui.get("workflow-run").disabled,false);
    if(admitted)invalidDiscardTokens.push("old-1");
    if(missingSibling)invalidDiscardTokens.push("old-2");
    ui.get("workflow-run").focus();
    await ui.get("workflow-run").listeners.get("click")();await settled();
    if(missingSibling)assert.equal(ui.document.activeElement,ui.get("workspace-title"));
    assert.equal(posts("/api/jobs").length,1);
    assert.equal(ui.context.active_job,null);
    assert.equal(ui.get("history").children.length,admitted?1:0);
    assert.equal(ui.lateRejected(),options.lostResponse==="delayed");
    assert.equal(posts("/api/reconcile").length,missingSibling?0:1);
    assert.equal(posts("/api/arbitrary/discard").length,0);
    // A fresh render must still offer cleanup, never reuse the old binding.
    ui.get("command-quick-output-preset").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
    assert.equal(ui.get("workflow-review").disabled,true);
    assert.equal(ui.get("workflow-run").disabled,true);
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    for(let i=1;i<=count;i++){
      const discard=walk(ui.get("workspace-info")).find(n=>n.id==="workflow-step-"+i+"-discard");
      assert.ok(discard && !discard.disabled,"Retain discard access for every uncertain binding");
    }
    if(missingSibling){
      // Explicit discard of the missing sibling is harmless; the valid
      // sibling must remain reachable until its own replacement/discard.
      await ui.get("workflow-step-2-discard").listeners.get("click")();await settled();
      assert.equal(JSON.parse(posts("/api/arbitrary/discard").at(-1).body).file_token,"old-2");
      assert.equal(ui.get("workflow-review").disabled,true);
    }
    const start=ui.requests.length;
    await select(1,"new-1");
    const mutations=ui.requests.slice(start).filter(r=>r.method==="POST");
    assert.equal(mutations.length,2);
    assert.equal(mutations[0].url,"/api/arbitrary/discard");
    assert.equal(JSON.parse(mutations[0].body).file_token,"old-1");
    assert.ok(mutations[1].url.includes("/workflow-csv/"));
    if(missingSibling){
      assert.equal(ui.get("workflow-review").disabled,true);
      await select(2,"new-2");
    }
    assert.equal(ui.get("workflow-review").disabled,false);
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.deepEqual(await review(),Object.fromEntries(Array.from({length:count},(_,i)=>[String(i+1),"new-"+(i+1)])));
    assert.equal(ui.get("workflow-run").disabled,false);
    assert.equal(posts("/api/jobs").length,1);
  }
});

test("workflow Review invalid CSV binding retains cleanup handles and requires fresh selections", async () => {
  const stagedFile={file_token:"old-1",inspection:{sample_count:8}}, invalidDiscardTokens=[];
  const ui=browser({stagedFile,invalidDiscardTokens,simulateFocusLoss:true,confirmGroupOn:()=>true,workflowReview:{
    status:"planned",execution_units:2,step_count:2,loop_count:1,channels:[1],
    total_wait_seconds:0,writes:true,enables_output:false,steps:[],
  }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const doc={version:1,steps:[1,2].map(i=>({action:"upload-arbitrary",
    arguments:{channel:1,name:"WAVE_"+i,path:"portable.csv"}}))};
  const file=ui.get("workflow-load");
  file.files=[{size:400,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  async function select(i,token){
    stagedFile.file_token=token;
    const input=ui.get("workflow-step-"+i+"-csv");
    input.files=[{name:token+".csv"}];
    await input.listeners.get("change")();await settled();
  }
  for(const i of [1,2]){
    const card=ui.get("workflow-step-"+i);
    card.open=true;card.listeners.get("toggle")();
    await select(i,"old-"+i);
  }
  const posts=path=>ui.requests.filter(r=>r.url===path&&r.method==="POST");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  invalidDiscardTokens.push("old-2");
  ui.get("workflow-review").focus();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.document.activeElement,ui.get("workspace-title"));
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  for(const i of [1,2]){
    const card=walk(ui.get("workspace-info")).find(n=>n.id==="workflow-step-"+i);
    const texts=walk(card).map(n=>n.textContent).join(" ");
    assert.ok(texts.includes("not authorized"));
    assert.ok(!texts.includes("Samples 8"));
    assert.equal(ui.get("workflow-step-"+i+"-discard").disabled,false);
  }
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(posts("/api/workflows/review").length,2);
  assert.equal(posts("/api/jobs").length,0);
  assert.equal(posts("/api/arbitrary/discard").length,0);
  await select(2,"new-2");
  assert.equal(ui.get("workflow-review").disabled,true);
  await select(1,"new-1");
  assert.equal(ui.get("workflow-review").disabled,false);
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.deepEqual(posts("/api/arbitrary/discard").map(r=>JSON.parse(r.body).file_token),["old-2","old-1"]);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.deepEqual(JSON.parse(posts("/api/workflows/review").at(-1).body).arguments.file_bindings,
    {"1":"new-1","2":"new-2"});
  assert.equal(ui.get("workflow-run").disabled,false);
  assert.equal(posts("/api/jobs").length,0);
  // A response must not steal focus if it is already outside the workspace.
  invalidDiscardTokens.push("new-2");
  ui.get("language").focus();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.document.activeElement,ui.get("language"));
  assert.equal(ui.get("workflow-run").disabled,true);
  assert.equal(posts("/api/jobs").length,0);
});

test("workflow timeline retains independent output and carrier evidence across other operations", async () => {
  const steps=[
    {action:"configure-sine",arguments:{channel:1,frequency_hz:1000,amplitude_vpp:.1}},
    {action:"output",arguments:{channel:1,enabled:true}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-output",arguments:{channel:2,load:50}},
    {action:"wait",arguments:{seconds:1}},
    {action:"trigger",arguments:{}},
    {action:"wait",arguments:{seconds:1}},
    {action:"output",arguments:{channel:1,enabled:false}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-arbitrary",arguments:{channel:2,name:"EXP_RISE",sample_rate_hz:1e6,amplitude_vpp:.1}},
    {action:"wait",arguments:{seconds:1}},
    {action:"phase-sync",arguments:{}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-square",arguments:{channel:2,frequency_hz:1000,amplitude_vpp:.1}},
    {action:"configure-combine",arguments:{channel:2,source:"ch1"}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-combine",arguments:{channel:2,source:"none"}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-tracking",arguments:{mode:"on",reference_channel:2}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-tracking",arguments:{mode:"off",reference_channel:2}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-sine",arguments:{channel:1,frequency_hz:1000,amplitude_vpp:.1}},
    {action:"configure-combine",arguments:{channel:1,source:"ch2"}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-combine",arguments:{channel:1,source:"none"}},
    {action:"wait",arguments:{seconds:1}},
    {action:"configure-tracking",arguments:{mode:"invert",reference_channel:1}},
    {action:"wait",arguments:{seconds:1}},
  ];
  const planned=steps.map(({action,arguments:a},i)=>({step:i+1,action,...a,
    ...(["configure-sine","configure-square","configure-output","configure-arbitrary","phase-sync","configure-combine","configure-tracking"].includes(action)?{output_state:"off"}:{}),
    ...(["phase-sync","configure-combine","configure-tracking"].includes(action)?{channels:[1,2]}:{}),
    ...(action==="configure-tracking"?{tracking:a.mode}:{})}));
  const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,
    workflowReview:{status:"planned",execution_units:steps.length,step_count:steps.length,loop_count:1,
      channels:[1,2],total_wait_seconds:13,writes:true,enables_output:true,contains_trigger:true,steps:planned}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const file=ui.get("workflow-load");
  file.files=[{size:1000,text:async()=>JSON.stringify({version:1,steps})}];
  await file.listeners.get("change")();await settled();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const rows=walk(ui.get("workflow-preview")).filter(n=>n.className==="workflow-timeline-row");
  assert.deepEqual(rows.map(row=>row.children.slice(1).map(n=>n.textContent)),[
    ["CH1 · ON · Sine","CH2 · Unknown · —"],
    ["CH1 · ON · Sine","CH2 · OFF · —"],
    ["CH1 · ON · Sine","CH2 · OFF · —"],
    ["CH1 · OFF · Sine","CH2 · OFF · —"],
    ["CH1 · OFF · Sine","CH2 · OFF · EXP_RISE"],
    ["CH1 · OFF · Sine","CH2 · OFF · EXP_RISE"],
    ["CH1 · OFF · Sine","CH2 · OFF · —"],
    ["CH1 · OFF · Sine","CH2 · OFF · Square"],
    ["CH1 · OFF · Square","CH2 · OFF · Square"],
    ["CH1 · OFF · Square","CH2 · OFF · Square"],
    ["CH1 · OFF · —","CH2 · OFF · Square"],
    ["CH1 · OFF · Sine","CH2 · OFF · Square"],
    ["CH1 · OFF · Sine","CH2 · OFF · Sine"],
  ]);
  assert.ok(walk(ui.get("workflow-preview")).some(n=>n.textContent==="Bus Trigger · Trigger timing unknown"));
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow fixed frequency units preserve small physical values", async () => {
  const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,
    workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1,2],
      total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  function checkUnits(id){
    const field=ui.get(id);
    assert.ok(field.attributes["aria-label"].includes("Hz"));
    field.value="1e-3";field.listeners.get("input")();
  }
  ui.get("command-amplitude-ramp").listeners.get("click")();
  checkUnits("workflow-frequency_hz");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const last=()=>JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body).arguments;
  assert.equal(last().frequency_hz,.001);
  ui.get("command-frequency-step").listeners.get("click")();
  for(const key of ["start_frequency_hz","stop_frequency_hz","frequency_step_hz"])checkUnits("workflow-"+key);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  for(const key of ["start_frequency_hz","stop_frequency_hz","frequency_step_hz"])assert.equal(last()[key],.001);
  ui.get("command-software-sequence").listeners.get("click")();
  const doc={version:1,steps:[
    {action:"configure-frequency-coupling",arguments:{state:"on",mode:"offset",reference_channel:1,offset_hz:1000}},
    {action:"update-coupled-frequency",arguments:{channel:1,frequency_hz:1000}},
  ]};
  const file=ui.get("workflow-load");
  file.files=[{size:400,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  for(const i of [1,2]){
    const card=ui.get("workflow-step-"+i);
    card.open=true;card.listeners.get("toggle")();
  }
  checkUnits("workflow-step-1-offset_hz");
  checkUnits("workflow-step-2-frequency_hz");
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(last().document.steps[0].arguments.offset_hz,.001);
  assert.equal(last().document.steps[1].arguments.frequency_hz,.001);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow CSV discard and channel changes restore focus after unlocking", async () => {
  const stagedFile={file_token:"first",inspection:{sample_count:8}}, invalidDiscardTokens=[];
  const ui=browser({selection:{planning_model:"keysight-33512b"},stagedFile,invalidDiscardTokens,
    simulateFocusLoss:true,confirmGroupOn:()=>true,workflowReview:{
      status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
      total_wait_seconds:0,writes:true,enables_output:false,steps:[],
    }});
  await settled();
  ui.get("category-workflows").listeners.get("click")();
  ui.get("command-software-sequence").listeners.get("click")();
  const file=ui.get("workflow-load");
  file.files=[{size:200,text:async()=>JSON.stringify({version:1,steps:[
    {action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_A",path:"portable.csv"}}]})}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");
  card.open=true;card.listeners.get("toggle")();
  const prefix="workflow-step-1-";
  async function select(token){
    stagedFile.file_token=token;
    const input=ui.get(prefix+"csv");
    input.files=[{name:token+".csv"}];input.focus();
    await input.listeners.get("change")();await settled();
    assert.equal(ui.get("workflow-review").disabled,false);
  }
  async function discard(token,invalid=false,external=false){
    await select(token);
    if(invalid)invalidDiscardTokens.push(token);
    const control=ui.get(prefix+"discard");control.focus();
    const operation=control.listeners.get("click")();
    if(external)ui.get("language").focus();
    await operation;await settled();
    assert.equal(ui.document.activeElement,ui.get(external?"language":prefix+"csv"));
    assert.equal(ui.get(prefix+"csv").disabled,false);
    assert.equal(ui.get("workflow-review").disabled,true);
    assert.equal(ui.get("workflow-run").disabled,true);
  }
  await discard("first");
  await discard("expired",true);
  await discard("external",false,true);
  await select("channel-change");
  const channel=ui.get(prefix+"channel");channel.focus();
  channel.value="2";channel.listeners.get("change")();await settled();
  assert.equal(ui.document.activeElement,ui.get(prefix+"channel"));
  assert.equal(ui.get(prefix+"channel").value,"2");
  assert.equal(ui.get(prefix+"channel").disabled,false);
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  const discards=ui.requests.filter(r=>r.url==="/api/arbitrary/discard"&&r.method==="POST").map(r=>JSON.parse(r.body));
  assert.deepEqual(discards.map(r=>[r.file_token,r.channel]),[
    ["first",1],["expired",1],["external",1],["channel-change",1]]);
  await select("new-channel");
  assert.ok(ui.requests.some(r=>r.url.startsWith("/api/arbitrary/files/workflow-csv/2?")));
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const review=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
  assert.equal(review.arguments.document.steps[0].arguments.channel,2);
  assert.deepEqual(review.arguments.file_bindings,{"1":"new-channel"});
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
});

test("workflow direct incomplete fields identify the parameter in both languages", async () => {
  const sine={action:"configure-sine",arguments:{frequency_hz:1000,amplitude_vpp:.1}};
  const cases=[
    ["timed-output",null,"workflow-step-1-duration","Duration","持續時間","1",true],
    ["waveform-sequence",[{waveform:sine,duration_s:1}],"workflow-step-1-duration","Duration","持續時間","1",true],
    ["output-cycle",null,"workflow-off_s","OFF duration","OFF 時間","1",false],
    ["amplitude-ramp",null,"workflow-stop_vpp","Stop amplitude","結束振幅","0.5",false],
    ["frequency-step",null,"workflow-frequency_step_hz","Frequency step","頻率步進","1000",false],
    ["software-sequence",{version:1,steps:[{action:"wait",arguments:{seconds:1}}]},"workflow-step-1-seconds","Wait seconds","等待秒數","0",true],
    ["software-sequence",{version:1,steps:[{action:"read-errors",arguments:{max_reads:20}}]},"workflow-step-1-max_reads","Maximum reads","最多讀取次數","20",true],
    ["software-sequence",{version:1,steps:[{action:"configure-arbitrary-sequence",arguments:{channel:1,document:{
      version:1,name:"TEST_SEQ",sample_rate_hz:1e6,amplitude_vpp:.1,trigger_source:"bus",
      steps:[{waveform:"WAVE_A",play_control:"once"}]}}}]},"workflow-step-1-native-wave-0","Waveform name","波形名稱","WAVE_A",true],
  ];
  for(const [entry,doc,id,en,zh,correct,step] of cases){
    const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true,
      workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
        total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
    await settled();
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-"+entry).listeners.get("click")();
    if(doc){
      const file=ui.get("workflow-load");
      file.files=[{size:500,text:async()=>JSON.stringify(doc)}];
      await file.listeners.get("change")();await settled();
      const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
    }
    assert.equal(ui.get("workflow-review").disabled,false);
    const field=ui.get(id);field.value="";field.listeners.get("input")();
    assert.equal(ui.get("workflow-review").disabled,true);
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.equal(field.attributes["aria-invalid"],"true");
    assert.ok(ui.get("workflow-run-reason").textContent.includes(en),entry+" "+en);
    if(step)assert.ok(ui.get("workflow-run-reason").textContent.includes("Step 1"));
    ui.get("language").listeners.get("click")();
    assert.ok(ui.get("workflow-run-reason").textContent.includes(zh),entry+" "+zh);
    if(step)assert.ok(ui.get("workflow-run-reason").textContent.includes("步驟 1"));
    const corrected=ui.get(id);
    assert.equal(corrected.attributes["aria-invalid"],"true");
    corrected.value=correct;corrected.listeners.get("input")();
    assert.equal(corrected.attributes["aria-invalid"],"false");
    assert.equal(ui.get("workflow-review").disabled,false);
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.equal(ui.requests.filter(r=>r.url==="/api/workflows/review").length,0);
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,false);
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
  }
});


test("Launcher idle shutdown and resume reconcile existing tabs without focus or instrument requests", async () => {
  const ui = browser({selection: {availability: "ready"}});
  await settled();
  assert.equal(ui.get("read-status").disabled, false);
  const initialRequests = ui.requests.length;
  await ui.pollAdmission();
  assert.deepEqual(ui.requests.slice(initialRequests).map(r=>r.url), ["/api/health"]);
  ui.context.availability = "stopping";
  ui.context.mutation_epoch++;
  await ui.pollAdmission();
  await settled();
  assert.equal(ui.get("tool-state").dataset.state, "cancel_requested");
  assert.equal(ui.get("read-status").disabled, true);
  const before = ui.requests.length;
  ui.get("help").listeners.get("click")();
  assert.deepEqual(ui.openedPages.at(-1), ["/static/help/webui.html?theme=system", "_blank", "noopener"]);
  ui.get("language").listeners.get("click")();
  ui.get("theme").listeners.get("click")(); ui.get("theme").listeners.get("click")();
  ui.get("help").listeners.get("click")();
  assert.deepEqual(ui.openedPages.at(-1), ["/static/help/webui.zh-TW.html?theme=dark", "_blank", "noopener"]);
  assert.equal(ui.requests.length, before);
  ui.context.availability = "ready";
  ui.context.mutation_epoch++;
  await ui.pollAdmission();
  await settled();
  assert.equal(ui.get("tool-state").dataset.state, "ready");
  assert.equal(ui.get("read-status").disabled, false);
  assert.deepEqual(ui.requests.slice(before).map(r=>r.url), ["/api/health", "/api/observation"]);
  assert.ok(ui.requests.slice(initialRequests).every(r=>r.method === "GET"));
});

test("initial Launcher reads recover without replay or accepting an abandoned snapshot", async () => {
  for (const url of ["/api/health", "/api/models", "/api/observation"]) {
    for (const body of [false, true]) {
      let release;
      const promise = new Promise(resolve => { release = resolve; });
      const ui = browser({selection:{availability:"ready"}, initialRead:{url,body,promise}});
      await settled();
      assert.equal(ui.get("read-status").disabled,true);
      assert.equal(ui.get("apply").disabled,true);
      assert.equal(ui.document.documentElement.dataset.wavegenReadyHost, undefined);
      const before = ui.requests.length;
      await ui.pollAdmission(); // The existing initial read still owns the poll.
      ui.peer.get("focus")();
      await settled();
      assert.equal(ui.requests.length,before);
      ui.expireAdmission();
      await settled();
      assert.equal(ui.get("read-status").disabled,true);
      // Retry must observe the current shutdown fence, not the abandoned reply.
      ui.context.availability = "stopping";
      ui.context.mutation_epoch++;
      await ui.pollAdmission();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"cancel_requested");
      assert.equal(ui.get("read-status").disabled,true);
      assert.equal(ui.get("apply").disabled,true);
      release();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"cancel_requested");
      assert.equal(ui.get("read-status").disabled,true);
      ui.context.availability = "ready";
      ui.context.mutation_epoch++;
      await ui.pollAdmission();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"ready");
      assert.equal(ui.get("read-status").disabled,false);
      assert.equal(ui.get("apply").disabled,false);
      assert.equal(ui.document.documentElement.dataset.wavegenReadyHost, "fixture-host");
      assert.equal(ui.get("error").textContent,"");
      assert.ok(ui.requests.every(r=>r.method==="GET"));
    }
  }
});

test("initial Launcher retry cannot replace an already pinned Host", async () => {
  for (const url of ["/api/models", "/api/observation"]) {
    let release;
    const promise = new Promise(resolve => { release = resolve; });
    const ui = browser({initialRead:{url,body:true,promise}});
    await settled();
    ui.expireAdmission();
    await settled();
    ui.context.host_id = "replacement-host";
    await ui.pollAdmission();
    await settled();
    assert.equal(ui.get("read-status").disabled,true);
    assert.equal(ui.get("apply").disabled,true);
    assert.equal(ui.get("authorized").checked,false);
    assert.ok(ui.get("error").textContent.includes("Reload"));
    assert.equal(ui.document.documentElement.dataset.wavegenReadyHost, undefined);
    assert.equal(ui.sources.length,0);
    const before = ui.requests.length;
    release();
    await settled();
    ui.peer.get("focus")();
    await ui.pollAdmission();
    await settled();
    assert.equal(ui.requests.length,before);
    assert.equal(ui.get("apply").disabled,true);
    assert.ok(ui.requests.every(r=>r.method==="GET"));
  }
});


test("stalled Launcher health or observation read locks controls and allows later recovery", async () => {
  for (const path of ["/api/health", "/api/observation"]) {
    for (const body of [false, true]) {
      const ui = browser({selection:{availability:"ready"}});
      await settled();
      assert.equal(ui.get("read-status").disabled,false);
      ui.context.availability = "stopping";
      ui.context.mutation_epoch++;
      const release = ui.holdRead(path, body);
      const stalled = ui.pollAdmission();
      await settled();
      ui.expireAdmission();
      await stalled;
      await settled();
      assert.equal(ui.get("read-status").disabled,true);
      await ui.pollAdmission();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"cancel_requested");
      ui.context.availability = "ready";
      ui.context.mutation_epoch++;
      await ui.pollAdmission();
      await settled();
      assert.equal(ui.get("read-status").disabled,false);
      release(); // The abandoned response must not undo the newer snapshot.
      await settled();
      assert.equal(ui.get("read-status").disabled,false);
      assert.ok(ui.requests.every(r=>r.method==="GET"));
    }
  }
});


test("Launcher reconciliation retries the read after a confirmed mutation fence without replay", async () => {
  const ui = browser({lostPath:"/api/jobs"});
  await settled();
  const release = ui.holdRead("/api/observation", true);
  ui.get("read-status").listeners.get("click")();
  await settled();
  ui.expireAdmission();
  await settled();
  assert.equal(ui.get("read-status").disabled,true);
  assert.equal(ui.sources.length,0);
  await ui.pollAdmission();
  await settled();
  assert.equal(ui.sources.length,1);
  assert.equal(ui.get("read-status").disabled,true);
  release();
  await settled();
  assert.equal(ui.sources.length,1);
  assert.equal(ui.requests.filter(r=>r.method==="POST" && r.url==="/api/jobs").length,1);
  assert.equal(ui.requests.filter(r=>r.method==="POST" && r.url==="/api/reconcile").length,1);
});


test("Launcher failed close invalidates CSV bindings and Review without replacing drafts", async () => {
  const stagedFile={file_token:"standalone-token",inspection:{sample_count:8,min_sample:-1,max_sample:1,
    allocation_points:128,source_id:"fixture-source",preview_representation:"samples",preview:[[0,-1],[7,1]]}};
  const ui=browser({selection:{availability:"ready",file_generation:0},stagedFile,confirmGroupOn:()=>true,
    workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,
      channels:[1],total_wait_seconds:0,writes:true,enables_output:false,steps:[]}});
  await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const button=label=>walk(ui.get("workspace-info")).find(n=>n.textContent===label&&n.listeners?.has("click"));
  const openArbitrary=()=>{
    ui.get("category-arbitrary").listeners.get("click")();
    ui.get("command-arbitrary-waveform").listeners.get("click")();
  };
  const openWorkflow=()=>{
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
  };
  openArbitrary();
  const csv=ui.get("stage4-file-csv");
  csv.files=[{name:"standalone.csv"}];
  await csv.listeners.get("change")();await settled();
  const name=ui.get("stage4-csv-name");name.value="KEEP_NAME";name.listeners.get("input")();
  assert.equal(button("Upload CSV").disabled,false);
  openWorkflow();
  const doc={version:1,steps:[{action:"upload-arbitrary",arguments:{channel:1,name:"WAVE_A",path:"portable.csv"}}]};
  const file=ui.get("workflow-load");
  file.files=[{size:200,text:async()=>JSON.stringify(doc)}];
  await file.listeners.get("change")();await settled();
  const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
  stagedFile.file_token="workflow-token";
  const select=async()=>{const input=ui.get("workflow-step-1-csv");input.files=[{name:"workflow.csv"}];
    await input.listeners.get("change")();await settled();};
  await select();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
  const before=ui.requests.length;
  ui.context.availability="stopping";
  ui.context.mutation_epoch++;
  ui.context.file_generation++;
  const releaseObservation=ui.holdRead("/api/observation",true);
  await ui.pollAdmission();await settled();
  ui.expireAdmission();await settled();
  assert.equal(ui.get("workflow-run").disabled,true);
  ui.context.availability="ready";
  ui.context.mutation_epoch++;
  await ui.pollAdmission();await settled();
  releaseObservation();await settled();
  assert.equal(ui.get("workflow-review").disabled,true);
  assert.equal(ui.get("workflow-run").disabled,true);
  openArbitrary();
  assert.equal(ui.get("stage4-csv-name").value,"KEEP_NAME");
  assert.equal(button("Upload CSV").disabled,true);
  assert.ok(ui.requests.slice(before).every(r=>r.method==="GET"));
  openWorkflow();
  stagedFile.file_token="fresh-workflow-token";
  await select();
  assert.equal(ui.get("workflow-review").disabled,false);
  assert.equal(ui.get("workflow-run").disabled,true);
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false);
});


test("Launcher recovers from stalled mutation headers or body without replay", async () => {
  const live = {mode:"live",resource:"TCPIP::fixture::INSTR",detected_model:"keysight-33521b",
    authorized:true,availability:"ready"};
  for (const body of [false,true]) {
    for (const path of ["/api/context","/api/authorization","/api/jobs","/api/jobs/"+running.job_id+"/cancel"]) {
      const cancelling = path.endsWith("/cancel");
      const job = cancelling ? {...running,action:"read-status",mode:"live",cancellable:true} : null;
      const ui = browser({selection:live,job,lostPath:path,lostResponse:"held",
        fastTerminal:path==="/api/jobs"});
      await settled();
      const release = ui.holdRead(path,body);
      if (path==="/api/context") {
        ui.get("mode").value="simulate";
        ui.get("mode").listeners.get("change")();
      } else if (path==="/api/authorization") {
        ui.get("authorized").checked=false;
        ui.get("authorized").listeners.get("change")();
      } else ui.get(cancelling?"cancel":"read-status").listeners.get("click")();
      await settled();
      assert.equal(ui.get("mode").disabled,true,path);
      ui.context.availability="stopping";
      ui.context.mutation_epoch++;
      if (cancelling) {
        const done={...job,status:"cancelled",revision:4};
        ui.context.active_job=null;
        ui.setJobs([done]);
        ui.setDetail(job.job_id,{...done,result:{}});
      }
      ui.expireAdmission();
      await settled();
      assert.equal(ui.get("mode").disabled,true,path);
      ui.context.availability="ready";
      ui.context.mutation_epoch++;
      await ui.pollAdmission();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"ready",path);
      assert.equal(ui.get("mode").disabled,false,path);
      if (path==="/api/context") assert.equal(ui.get("mode").value,"simulate");
      if (path==="/api/authorization") assert.equal(ui.get("authorized").checked,false);
      const count=ui.requests.length;
      release();
      await settled();
      assert.equal(ui.get("tool-state").dataset.state,"ready",path);
      assert.equal(ui.requests.length,count,path);
      assert.equal(ui.requests.filter(r=>r.url===path&&r.method==="POST").length,1,path);
      assert.equal(ui.requests.filter(r=>r.url==="/api/reconcile").length,1,path);
    }
  }
});

test("stalled mutation fence reply can be confirmed by the same Host epoch", async () => {
  for (const body of [false,true]) {
    const ui=browser({lostPath:"/api/jobs",lostResponse:"delayed"});
    await settled();
    const release=ui.holdRead("/api/reconcile",body);
    ui.get("read-status").listeners.get("click")();
    await settled();
    assert.equal(ui.get("apply").disabled,true);
    ui.expireAdmission();
    await settled();
    assert.equal(ui.get("apply").disabled,true);
    await ui.pollAdmission();
    await settled();
    assert.equal(ui.get("apply").disabled,false);
    assert.ok(ui.lateRejected());
    const count=ui.requests.length;
    release();
    await settled();
    assert.equal(ui.requests.length,count);
    assert.equal(ui.requests.filter(r=>r.url==="/api/reconcile").length,1);
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,1);
  }
});


test("slow CSV inspection and offline Review use a longer deadline and never install an abandoned reply", async () => {
  for (const body of [false,true]) {
    const stagedFile={file_token:"abandoned-token",inspection:{sample_count:8,min_sample:-1,max_sample:1,
      allocation_points:128,source_id:"fixture-source",preview_representation:"samples",preview:[[0,-1],[7,1]]}};
    const ui=browser({selection:{availability:"ready"},stagedFile,confirmGroupOn:()=>true,
      workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[],
        total_wait_seconds:1,writes:false,enables_output:false,steps:[]}});
    await settled();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    const upload=()=>walk(ui.get("workspace-info")).find(n=>n.textContent==="Upload CSV"&&n.listeners?.has("click"));
    ui.get("category-arbitrary").listeners.get("click")();
    ui.get("command-arbitrary-waveform").listeners.get("click")();
    const path="/api/arbitrary/files/csv/1?revision=1";
    const release=ui.holdRead(path,body);
    const input=ui.get("stage4-file-csv");
    input.files=[{name:"fixture.csv"}];
    const pending=input.listeners.get("change")();
    await settled();
    assert.deepEqual(ui.replyDeadlines(),[120000]);
    assert.equal(upload().disabled,true);
    ui.context.availability="stopping";
    ui.context.mutation_epoch++;
    ui.expireAdmission();
    await pending;
    ui.context.availability="ready";
    ui.context.mutation_epoch++;
    await ui.pollAdmission();await settled();
    release();await settled();
    assert.equal(upload().disabled,true);
    assert.equal(ui.requests.filter(r=>r.url===path&&r.method==="POST").length,1);
    ui.get("category-workflows").listeners.get("click")();
    ui.get("command-software-sequence").listeners.get("click")();
    const category=ui.get("workflow-action-category");
    category.value="wait";category.listeners.get("change")();
    ui.get("workflow-add-wait").listeners.get("click")();
    const reviewPath="/api/workflows/review";
    const releaseReview=ui.holdRead(reviewPath,body);
    const reviewing=ui.get("workflow-review").listeners.get("click")();
    await settled();
    assert.deepEqual(ui.replyDeadlines(),[120000]);
    assert.equal(ui.get("workflow-run").disabled,true);
    ui.context.availability="stopping";
    ui.context.mutation_epoch++;
    ui.expireAdmission();await reviewing;
    ui.context.availability="ready";
    ui.context.mutation_epoch++;
    await ui.pollAdmission();await settled();
    releaseReview();await settled();
    assert.equal(ui.get("workflow-run").disabled,true);
    assert.equal(ui.get("workflow-review").disabled,false);
    assert.equal(ui.requests.filter(r=>r.url===reviewPath&&r.method==="POST").length,1);
    assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,false);
  }
});

// Keep normal presentation aligned with the authoritative record and retain raw evidence.
test("history labels, affected channels and same-observation results preserve provenance", async () => {
  const result={function:"SIN",frequency_hz:7654321,amplitude:0.1,amplitude_unit:"VPP",offset_v:0,output_state:"off",load:50,
    sample_rate_hz:250e6,voltage_limit_low:-1,voltage_limit_high:1,source:"internal",mode:"counted"};
  const job={...completed,job_id:"status-record",sequence:1,action:"status",channel:1,mode:"simulate",
    model_id:"keysight-33521b",context_revision:1,created_at:"2026-12-04T00:00:00.000001Z",
    completed_at:"2026-12-04T00:00:01.000003Z",result};
  const observation={state:"available",data:result,last_success_at:"2026-12-04T00:00:01.000002Z"};
  const ui=browser({job,complete:job,activeJob:null,simulateFocusLoss:true,selection:{
    readback:{"1:basic":observation,"1:waveform":observation},latest_results:{"status:1":job.job_id}}});
  await settled();
  ui.get("category-channel-status").listeners.get("click")();
  ui.get("command-status").listeners.get("click")();
  await settled();
  assert.equal(ui.get("workspace-info").textContent.includes("7.654321 MHz"),false);
  for (const label of ["Sample rate","Voltage limit low","Voltage limit high","Frequency"])
    assert.ok(ui.get("latest-result").textContent.includes(label));
  assert.equal(ui.get("latest-result").textContent.split("7.654321 MHz").length,2);
  await ui.get("history-"+job.job_id).listeners.get("click")();
  await settled();
  assert.equal(JSON.parse(ui.get("result").textContent).frequency_hz,7654321);
  const detail=ui.get("detail-readback-source");
  detail.value="1:basic";detail.listeners.get("change")();
  assert.equal(ui.get("result-panel").open,true);
  assert.deepEqual(JSON.parse(ui.get("result").textContent).data,result);
  ui.get("language").listeners.get("click")();
  assert.equal(ui.get("result-panel").open,true);
  assert.deepEqual(JSON.parse(ui.get("result").textContent).data,result);
  for (const label of ["取樣率","電壓下限","電壓上限","頻率","來源內部","模式計數突發"])
    assert.ok(ui.get("latest-result").textContent.includes(label),label);
  // Authorization changes the context revision, not the observation or the
  // retained latest-result reference within the same Live identity.
  const liveJob={...job,job_id:"live-status-record",mode:"live"};
  const liveObservation={...observation,context_revision:1};
  const live=browser({job:liveJob,complete:liveJob,activeJob:null,selection:{
    mode:"live",resource:"TCPIP::fixture::INSTR",detected_model:"keysight-33521b",authorized:true,
    readback:{"1:basic":liveObservation},latest_results:{"status:1":liveJob.job_id}}});
  await settled();
  live.get("category-channel-status").listeners.get("click")();
  live.get("command-status").listeners.get("click")();
  await settled();
  const occurrences=()=>live.get("latest-result").textContent.split("7.654321 MHz").length-1;
  assert.equal(occurrences(),1);
  live.context.authorized=false;live.context.revision++;
  live.peer.get("message")();await settled();
  assert.equal(occurrences(),1);
  // A later observation must not be suppressed, even with identical values.
  live.context.readback["1:basic"]={...liveObservation,context_revision:2,last_success_at:"2026-12-04T00:00:01.000004Z"};
  live.peer.get("message")();await settled();
  assert.equal(occurrences(),2);
  // Losing the authoritative latest-result reference must drop the old job,
  // not leave its data in the active workspace.
  live.context.latest_results={};
  live.context.readback["1:basic"]={...live.context.readback["1:basic"],data:{...result,frequency_hz:1234}};
  live.peer.get("message")();await settled();
  assert.equal(occurrences(),0);
  assert.ok(live.get("latest-result").textContent.includes("1.234 kHz"));
  assert.ok(live.requests.every(r=>r.method==="GET"));
  // A newer observation with identical numbers is distinct, including sub-ms precision.
  ui.context.readback["1:basic"]={...observation,last_success_at:"2026-12-04T00:00:01.000004Z"};
  ui.peer.get("message")();await settled();
  assert.ok(ui.get("latest-result").textContent.includes("7.654321 MHz"));
  chooseMode(ui,"cw","sine");
  const raw=ui.get("detail-readback-source");
  raw.value="1:waveform";raw.listeners.get("change")();
  assert.deepEqual(JSON.parse(ui.get("result").textContent).data,result);
  raw.focus();ui.inspect().refresh();
  assert.equal(ui.document.activeElement.id,"detail-readback-source");
  ui.get("language").focus();ui.inspect().refresh();
  assert.equal(ui.document.activeElement,ui.get("language"));
  ui.get("category-channel-status").listeners.get("click")();
  ui.get("command-status").listeners.get("click")();
  chooseMode(ui,"cw","sine");
  assert.deepEqual(JSON.parse(ui.get("result").textContent).data,result);
  const failedRead={state:"error",error:{code:"readback_failed"},attempted_at:"2026-12-04T00:00:02Z"};
  ui.context.readback["1:output"]=failedRead;ui.peer.get("message")();await settled();
  assert.ok(ui.get("detail-readback-source").children.some(option=>option.value==="1:output"));
  raw.value="1:output";raw.listeners.get("change")();
  assert.deepEqual(JSON.parse(ui.get("result").textContent),failedRead);
  const labels=[
    ["read-settings","讀取設定"],["readback-waveform","波形讀回"],["readback-output","輸出設定讀回"],
    ["configure-sync","同步設定"],["readback-sync","同步讀回"],["configure-output","輸出設定"],
    ["output","群組輸出"],["configure-sine","正弦波 · 計數突發"]
  ];
  ui.setJobs(labels.map(([action],i)=>({...job,job_id:"label-"+i,sequence:i+2,action,
    ...(i===6?{variant:"all",channel:null,affected_channels:[1,2]}:i===7?{variant:"counted"}:{})})));
  ui.peer.get("message")();await settled();
  for(const [i,[,expected]] of labels.entries()){
    const row=ui.get("history").children.find(n=>n.children[0].children[0].id==="history-label-"+i);
    assert.equal(row.children[0].textContent,expected);
    if(i===6)assert.equal(row.children[4].textContent,"CH1 / CH2");
  }
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
});

test("edited Live resource remains explicitly locked and checkbox guidance is bilingual", async () => {
  const ui=browser({selection:{mode:"live",resource:"TCPIP::fixture::INSTR",detected_model:"keysight-33521b",authorized:true}});
  await settled();
  const resource=ui.get("resource");
  resource.value="TCPIP::different-fixture::INSTR";resource.listeners.get("input")();
  assert.equal(ui.get("authorized").disabled,true);
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(ui.get("write-state").textContent.includes("not confirmed"));
  assert.ok(ui.get("device-summary").textContent.includes("Confirmed VISA resource"));
  assert.ok(ui.get("device-summary").textContent.includes("Edited resource not confirmed"));
  assert.ok(ui.get("detected-model-label").textContent.includes("previous selection"));
  ui.get("language").listeners.get("click")();
  assert.ok(ui.get("write-state").textContent.includes("尚未確認"));
  resource.value="TCPIP::fixture::INSTR";resource.listeners.get("input")();
  assert.ok(ui.get("write-state").textContent.includes("已授權"));
  assert.equal(ui.get("authorized").disabled,false);
  assert.ok(!ui.get("detected-model-label").textContent.includes("先前選取"));
  ui.get("category-output").listeners.get("click")();ui.get("command-output-setup").listeners.get("click")();
  const checks=ui.get("editor-fields").children[0].children[1].children;
  assert.equal(checks.length,5);
  assert.ok(checks.every(label=>label.children[0].checked===false));
  assert.ok(ui.get("editor-warning").textContent.includes("勾選"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
});

// Native disabled controls can lose focus before the POST settles; the
// workspace landmark remains available even while a job is admitted.
test("workspace read rejection restores focus without replay or stealing external focus", async () => {
  const walk=node=>[node,...(node.children??[]).flatMap(walk)];
  for (const [category,key,label,action] of [["arbitrary","arbitrary-memory","Read catalog","list-arbitrary-memory"],["dual-channel","frequency-coupling","Read CH1 settings","read-settings"]]) {
    for (const moveFocus of [false,true]) {
      const ui=browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
        simulateFocusLoss:true,nativeDisabledFocus:true,lostPath:"/api/jobs",rejectMutation:true});
      await settled();
      ui.get("category-"+category).listeners.get("click")();
      ui.get("command-"+key).listeners.get("click")();
      const read=()=>walk(ui.get("workspace-read-actions")).find(n=>n.textContent===label&&n.listeners?.has("click"));
      read().focus();
      const pending=read().listeners.get("click")();
      assert.equal(ui.document.activeElement,ui.get("workspace-title"));
      if(moveFocus)ui.get("language").focus();
      await pending; await settled();
      assert.equal(read().disabled,false);
      assert.equal(ui.document.activeElement,moveFocus?ui.get("language"):read());
      const posts=ui.requests.filter(r=>r.method==="POST");
      assert.equal(posts.length,1);
      assert.deepEqual(JSON.parse(posts[0].body),{revision:1,action,arguments:{channel:1}});
    }
  }
});

test("admitted workspace read retains a focus landmark through completion", async () => {
  const walk=node=>[node,...(node.children??[]).flatMap(walk)];
  for (const moveFocus of [false,true]) {
    const ui=browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
      simulateFocusLoss:true,nativeDisabledFocus:true,lostPath:"/api/jobs",lostResponse:"held"});
    await settled();
    ui.get("category-arbitrary").listeners.get("click")();
    ui.get("command-arbitrary-memory").listeners.get("click")();
    const read=()=>walk(ui.get("workspace-read-actions")).find(n=>n.textContent==="Read catalog"&&n.listeners?.has("click"));
    read().focus();
    await read().listeners.get("click")(); await settled();
    assert.equal(ui.document.activeElement,ui.get("workspace-title"));
    assert.equal(read().disabled,true);
    if(moveFocus)ui.get("language").focus();
    const job={...ui.context.active_job,status:"finished",revision:3,cancellable:false};
    ui.context.active_job=null;ui.setJobs([job]);ui.setDetail(job.job_id,{...job,result:{executed:true}});
    ui.sources[0].emit("finished",job);await settled();
    assert.equal(read().disabled,false);
    assert.equal(ui.document.activeElement,moveFocus?ui.get("language"):ui.get("workspace-title"));
    assert.equal(ui.requests.filter(r=>r.method==="POST").length,1);
  }
});

test("form and resource operations retain keyboard focus without replay or stealing focus", async () => {
  for (const target of ["frequency","apply","scan","resource","read-status","channel-1-output-off"]) {
    for (const moveFocus of [false,true]) {
      const live = ["scan","resource"].includes(target);
      const ui = browser({selection:{mode:live?"live":"simulate",planning_model:"keysight-33512b"},
        simulateFocusLoss:true,nativeDisabledFocus:true,
        lostPath:target==="resource"?"/api/context":"/api/jobs",rejectMutation:true});
      await settled();
      if (["frequency","apply"].includes(target)) {
  chooseMode(ui,"cw","sine");
      }
      if(target==="channel-1-output-off")ui.get("channel-1-output-toggle").listeners.get("click")();
      const control=()=>target==="frequency"?ui.field:ui.get(target);
      if (target==="resource") {
        control().value="TCPIP::fixture::INSTR";
        control().listeners.get("input")();
      }
      const heading=live?"device-heading":["frequency","apply"].includes(target)?"workspace-title":target.startsWith("channel-")?"basic-heading":"channel-heading";
      control().focus();
      if (["frequency","apply","resource"].includes(target)) {
        ui.get(target==="resource"?"device-form":"sine-form").listeners.get("submit")({preventDefault(){}});
      } else control().listeners.get("click")();
      assert.equal(ui.document.activeElement,ui.get(heading));
      if (moveFocus) ui.get("language").focus();
      await settled();
      assert.equal(control().disabled,false);
      assert.equal(ui.document.activeElement,moveFocus?ui.get("language"):control());
      const posts=ui.requests.filter(r=>r.method==="POST");
      assert.equal(posts.length,1);
      const body=JSON.parse(posts[0].body);
      if (target==="resource") {
        assert.equal(posts[0].url,"/api/context");
        assert.equal(body.resource,"TCPIP::fixture::INSTR");
      } else {
        assert.equal(posts[0].url,"/api/jobs");
        assert.equal(body.action,({frequency:"configure-sine",apply:"configure-sine",scan:"scan",
          "read-status":"read-status","channel-1-output-off":"output"})[target]);
        if (target==="channel-1-output-off") assert.deepEqual(body.arguments,{channel:1,enabled:false,confirm_output:false});
      }
    }
  }
});

test("admitted form and resource jobs retain a landmark until completion", async () => {
  for (const target of ["frequency","scan","resource"]) {
    for (const moveFocus of [false,true]) {
      const live=target!=="frequency";
      const ui=browser({selection:{mode:live?"live":"simulate",planning_model:"keysight-33512b"},
        simulateFocusLoss:true,nativeDisabledFocus:true,lostPath:"/api/jobs",lostResponse:"held"});
      await settled();
      if (!live) {
  chooseMode(ui,"cw","sine");
      }
      if(target==="channel-1-output-off")ui.get("channel-1-output-toggle").listeners.get("click")();
      const control=()=>target==="frequency"?ui.field:ui.get(target);
      if (target==="resource") {
        control().value="TCPIP::fixture::INSTR";control().listeners.get("input")();
      }
      const heading=ui.get(live?"device-heading":"workspace-title");
      control().focus();
      if(target==="scan")control().listeners.get("click")();
      else ui.get(live?"device-form":"sine-form").listeners.get("submit")({preventDefault(){}});
      assert.equal(ui.document.activeElement,heading);
      if (moveFocus) ui.get("language").focus();
      await settled();
      assert.ok(ui.context.active_job);
      assert.equal(control().disabled,true);
      assert.equal(ui.document.activeElement,moveFocus?ui.get("language"):heading);
      const job={...ui.context.active_job,status:"finished",revision:3,cancellable:false};
      ui.context.active_job=null;ui.setJobs([job]);
      ui.setDetail(job.job_id,{...job,result:target==="scan"?{resource_count:0}:{executed:true}});
      ui.sources[0].emit("finished",job);await settled();
      assert.equal(control().disabled,false);
      assert.equal(ui.document.activeElement,moveFocus?ui.get("language"):heading);
      const posts=ui.requests.filter(r=>r.method==="POST");
      assert.equal(posts.length,target==="resource"?2:1);
      assert.equal(JSON.parse(posts.at(-1).body).action,({frequency:"configure-sine",scan:"scan",resource:"identify"})[target]);
      if(target==="resource")assert.equal(JSON.parse(posts[0].body).resource,"TCPIP::fixture::INSTR");
    }
  }
});

test("focus recovery does not restore an operation from a departed workspace or context", async () => {
  const ui=browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
    simulateFocusLoss:true,nativeDisabledFocus:true,lostPath:"/api/jobs",rejectMutation:true});
  await settled();
  chooseMode(ui,"cw","sine");
  ui.field.focus();
  ui.get("sine-form").listeners.get("submit")({preventDefault(){}});
  assert.equal(ui.document.activeElement,ui.get("workspace-title"));
  ui.get("category-output").focus();
  ui.get("category-output").listeners.get("click")();
  await settled();
  assert.equal(ui.document.activeElement,ui.get("category-output"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,1);

  // The uncertain POST is fenced and reconciled with a different context.
  // A matching ID is not authority to restore the old action.
  const changed=browser({selection:{mode:"simulate",planning_model:"keysight-33512b"},
    simulateFocusLoss:true,nativeDisabledFocus:true,lostPath:"/api/jobs",lostResponse:"delayed"});
  await settled();
  chooseMode(changed,"cw","sine");
  changed.field.focus();
  changed.get("sine-form").listeners.get("submit")({preventDefault(){}});
  assert.equal(changed.document.activeElement,changed.get("workspace-title"));
  changed.context.revision++;
  await settled();
  assert.equal(changed.document.activeElement,changed.get("workspace-title"));
  assert.equal(changed.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,1);
  assert.equal(changed.requests.filter(r=>r.method==="POST"&&r.url==="/api/reconcile").length,1);
});

test("operator result summaries hide engineering fields, keep detail explicit and preserve exact data",async()=>{
  const diagnostics={...completed,job_id:"diagnostics-result",action:"read-errors",mode:"simulate",model_id:"keysight-33521b",
    result:{backend:"system",transport:"usb",errors:[{code:-222}],has_errors:true,empty_confirmed:false,limit_reached:true,read_count:20,max_reads:20,internal_secret_key:"fixture-only"}};
  const ui=browser({job:diagnostics,complete:diagnostics,activeJob:null,selection:{latest_results:{"read-errors":diagnostics.job_id}}});
  await settled();
  ui.get("category-system").listeners.get("click")();ui.get("command-diagnostics").listeners.get("click")();await settled();
  for(const locale of ["en","zh"]){
    const text=ui.get("latest-result").textContent;
    assert.ok(text.includes("-222"));assert.ok(text.includes(locale==="en"?"Read limit reached":"已達讀取上限"));
    assert.ok(!text.includes("fixture-only")&&!text.includes("internal_secret_key")&&!text.includes("usb")&&!text.includes("keysight-"));
    if(locale==="en")ui.get("language").listeners.get("click")();
  }
  assert.ok(!ui.get("result-panel").open);
  await ui.get("history-"+diagnostics.job_id).listeners.get("click")();await settled();
  assert.equal(ui.get("result-panel").open,true);
  assert.equal(JSON.parse(ui.get("result").textContent).internal_secret_key,"fixture-only");
  const scan={...running,action:"scan",mode:"live"},done={...scan,status:"finished",revision:3,result:{resource_count:0}};
  const foreground=browser({job:scan,complete:done,selection:{mode:"live"}});await settled();
  foreground.context.active_job=null;foreground.setJobs([done]);foreground.sources[0].emit("finished",done);await settled();
  assert.ok(!foreground.get("result-panel").open);
  const status=browser({selection:{mode:"simulate",readback:{"1:basic":{state:"available",data:{function:"SIN",frequency_hz:1e6,amplitude:0.1,amplitude_unit:"VPP",load:"50",output_state:"off"}},"1:advanced":{state:"available",data:{advanced_mode:"CW",settings:{}}}}}});
  await settled();
  assert.equal(status.get("tool-state").className,"state-indicator state-ok");
  assert.equal(status.get("live-state").className,"state-indicator state-ok");
  assert.ok(status.get("live-state").textContent.includes("Simulate"));
  const card=status.get("readback").children[0].textContent;
  assert.ok(card.includes("1 MHz")&&card.includes("100 mVpp")&&card.includes("50 Ω"));
  assert.ok(status.requests.every(r=>r.method==="GET"));
});

test("operator summaries cover waveform, modulation, dry-run and workflow cleanup without losing exact evidence",async()=>{
  const cases=[
    ["configure-sine","sine","waveform","simulate","configure-sine:1",{executed:true,frequency_hz:1000000,amplitude_vpp:0.1,offset_v:0.1,load:"50",output_state:"off",backend:"system",transport:"usb"},["1 MHz","100 mVpp","50 Ω","OFF"]],
    ["configure-sine","am","modulation","simulate","configure-sine:1:am",{executed:true,frequency_hz:1000,am:{source:"internal",depth_percent:20,modulation_frequency_hz:100}},["1 kHz","20 %","100 Hz"]],
    ["configure-sine","sine","waveform","dry-run","configure-sine:1",{executed:false,frequency_hz:1000,output_state:"off",commands:["fixture_scpi"]},["Planned","1 kHz","Planned Output state"]],
    ["run-timed-output","timed-output","workflows","simulate","run-timed-output:1",{status:"completed",executed:true,step_count:3,execution_units:3,completed_step_executions:3,cleanup:{attempted_channels:[1],confirmed_off_channels:[1],errors:[]}},["Workflow result","Confirmed OFF","CH1"]]
  ];
  for(const [action,key,category,mode,resultKey,result,expected] of cases){
    const job={...completed,action,channel:1,mode,model_id:"keysight-33521b",result,variant:key==="am"?"am":undefined};
    const ui=browser({job,complete:job,activeJob:null,selection:{mode,latest_results:{[resultKey]:job.job_id}}});
     await settled();if(category==="modulation")chooseMode(ui,category,key);else openWorkspace(ui,category,key);await settled();
    const visible=ui.get("latest-result").textContent;
    for(const fragment of expected)assert.ok(visible.includes(fragment),key+": "+fragment+" in "+visible);
    assert.ok(!visible.includes("fixture_scpi")&&!visible.includes("keysight-")&&!visible.includes("usb"));
    assert.ok(!visible.includes("Frequency (Hz)")&&!visible.includes("Amplitude (Vpp)")&&!visible.includes("Offset (V)"));
    await ui.get("history-"+job.job_id).listeners.get("click")();await settled();
    for(const [name,value] of Object.entries(result))assert.deepEqual(JSON.parse(ui.get("result").textContent)[name],value);
  }
});

test("operator readback shows Core Burst and PRBS modulation settings with their actual units in both languages",async()=>{
  const cases=[
    [{advanced_mode:"BURST",settings:{burst_mode:"counted",count:"infinite",period_s:0.02,trigger_source:"immediate",phase_deg:0,trigger_delay_s:0}},
      ["Cycle count","Infinite cycles","20 ms"],["週期數","無限週期","20 ms"],"SIN"],
    [{advanced_mode:"BURST",settings:{burst_mode:"counted",count:17,period_s:0.02}},
      ["Bit count","17","20 ms"],["位元數","17","20 ms"],"PRBS"],
    [{advanced_mode:"BURST",settings:{burst_mode:"counted",count:"infinite",period_s:0.02}},
      ["Bit count","Infinite bits"],["位元數","無限位元"],"PRBS"],
    [{advanced_mode:"BURST",settings:{burst_mode:"counted",count:17}},
      ["Count","17"],["計數","17"],"PRBS","stale"],
    [{advanced_mode:"BURST",settings:{burst_mode:"counted",count:"infinite"}},
      ["Count","Infinite"],["計數","無限"]],
    [{advanced_mode:"BURST",settings:{burst_mode:"gated",gate_polarity:"inverted",phase_deg:0}},
      ["Gate polarity","Inverted"],["閘控極性","反相"]],
    [{advanced_mode:"AM",settings:{source:"internal",internal_function:"prbs",internal_frequency_hz:1000000,depth_percent:20}},
      ["Internal waveform","PRBS","Internal bit rate","1 Mbps"],["內部波形","PRBS","內部位元率","1 Mbps"]],
    [{advanced_mode:"FM",settings:{source:"internal",internal_function:"sinusoid",shape:"sine",internal_frequency_hz:1000,deviation_hz:100}},
      ["Internal frequency","1 kHz"],["內部頻率","1 kHz"]]
  ];
  for(const [value,enExpected,zhExpected,carrier,basicState="available"] of cases){
    const data={channel:1,...value};
    const readback={"1:advanced":{state:"available",data}};
    if(carrier) readback["1:basic"]={state:basicState,data:{channel:1,function:carrier,output_state:"off"}};
    const ui=browser({selection:{mode:"simulate",readback}});
    await settled();ui.get("category-operating-mode").listeners.get("click")();
    for(const [locale,expected] of [["en",enExpected],["zh",zhExpected]]){
      const visible=ui.get("latest-result").textContent;
      for(const fragment of expected)assert.ok(visible.includes(fragment),fragment+" in "+visible);
      if(value.settings.burst_mode==="counted" && (carrier!=="SIN" || basicState!=="available"))
        assert.ok(!visible.includes("Cycle count")&&!visible.includes("週期數")&&!visible.includes("Infinite cycles")&&!visible.includes("無限週期"));
      if(value.settings.burst_mode==="counted" && (!carrier || basicState!=="available"))
        assert.ok(!visible.includes("Bit count")&&!visible.includes("位元數")&&!visible.includes("Infinite bits")&&!visible.includes("無限位元"));
      assert.ok(!visible.includes("See Result Detail")&&!visible.includes("請查看結果明細"));
      if(locale==="en")ui.get("language").listeners.get("click")();
    }
    const detail=ui.get("detail-readback-source");
    detail.value="1:advanced";detail.listeners.get("change")();
    assert.deepEqual(JSON.parse(ui.get("result").textContent).data,data);
    assert.ok(ui.requests.every(r=>r.method==="GET"));
  }
});

test("dual-channel readback and relationship use shared operator labels without changing evidence",async()=>{
  const topology={frequency_coupling:{enabled:true,mode:"ratio",ratio:2,offset_hz:0},voltage_coupling:false,
    channel_status:{"1":{function:"SIN",frequency_hz:1000000,amplitude_vpp:0.1,offset_v:0.1,load:"50",output_state:"off",amplitude_unit:"VPP",tracking:"inv",combine_source:"ch2",autorange_enabled:true,polarity:"normal"},
      "2":{function:"SQU",frequency_hz:2000000,amplitude_vpp:0.1,offset_v:0,load:"INF",output_state:"off",amplitude_unit:"VPP",tracking:"off",combine_source:"none",autorange_enabled:false,polarity:"inverted"}}};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback:{topology:{state:"available",data:topology}}}});
  await settled();ui.get("category-dual-channel").listeners.get("click")();ui.get("command-dual-channel-status").listeners.get("click")();
  for(const [locale,expected] of [["en",["Sine","Square","1 MHz","2 MHz","100 mVpp","100 mV","50 Ω","High Z","Enabled","Disabled","Inverted","Ratio 2","CH2","Partial"]],
    ["zh",["正弦波","方波","1 MHz","2 MHz","100 mVpp","100 mV","50 Ω","High Z","啟用","停用","反相","比例 2","CH2","部分可用"]]]){
    const visible=ui.get("latest-result").textContent+" "+ui.get("relationship-status").textContent;
    for(const fragment of expected)assert.ok(visible.includes(fragment),fragment+" in "+visible);
    assert.ok(!visible.includes("1000000 Hz")&&!visible.includes("ratio 2")&&!visible.includes(": inv")&&!visible.includes(": ch2")&&!visible.includes("truefalse"));
    if(locale==="en")ui.get("language").listeners.get("click")();
  }
  assert.deepEqual(ui.context.readback.topology.data,topology);
  assert.ok(ui.requests.every(r=>r.method==="GET"));
  const dry=browser({selection:{mode:"dry-run",planning_model:"keysight-33512b"},lostPath:"/api/jobs",rejectMutation:true});
  await settled();openWorkspace(dry,"dual-channel","dual-channel-status");
  const read=dry.get("workspace-execute");
  assert.equal(read.className,"secondary");
  assert.equal(read.textContent,"Plan read");
  dry.get("language").listeners.get("click")();
  assert.equal(read.textContent,"規劃讀取");
  assert.equal(read.disabled,false);
  await read.listeners.get("click")();await settled();
  const posts=dry.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs");
  assert.equal(posts.length,1);
  assert.equal(JSON.parse(posts[0].body).action,"dual-channel-status");
});

test("device data indicators distinguish failed, partial, stale, reading and unread sources",async()=>{
  const error={state:"error",error:{code:"readback_failed"}};
  const basic={state:"available",data:{function:"SIN",output_state:"off"}};
  const advanced={state:"available",data:{advanced_mode:"CW",settings:{}}};
  const cases=[
    ["simulate",{"1:basic":error,"1:advanced":error},null,"error","Read failed","讀取失敗"],
    ["live",{"1:basic":error,"1:advanced":error},null,"error","Read failed","讀取失敗"],
    ["simulate",{"1:basic":{...error,data:basic.data},"1:advanced":error},null,"error","Read failed · Stale","讀取失敗 · 已過期"],
    ["simulate",{"1:basic":basic,"1:advanced":error},null,"warning","Partial","部分可用"],
    ["simulate",{"1:basic":{...basic,state:"stale"}},null,"warning","Stale","已過期"],
    ["simulate",{}, {...running,action:"read-status"},"warning","Reading","讀取中"],
    ["simulate",{},null,"idle","Unknown","未知"],
    ["simulate",{"1:basic":basic,"1:advanced":advanced},null,"ok","Available","可用"],
    ["dry-run",{},null,"idle","Dry-run","僅規劃"]
  ];
  for(const [mode,readback,job,tone,enLabel,zhLabel] of cases){
    const ui=browser({job,selection:{mode,readback,...(mode==="live"?{resource:"USB::fixture::INSTR",detected_model:"keysight-33521b"}:{})}});
    await settled();
    assert.equal(ui.get("live-state").className,"state-indicator state-"+tone);
    assert.ok(ui.get("live-state").textContent.includes(enLabel),ui.get("live-state").textContent);
    ui.get("language").listeners.get("click")();
    assert.ok(ui.get("live-state").textContent.includes(zhLabel),ui.get("live-state").textContent);
    assert.ok(ui.requests.every(r=>r.method==="GET"));
  }
});

test("read-only Sync marker is localized without admitting it as a write option",async()=>{
  const data={source_channel:1,settings:{sync_state:"on",sync_mode:"marker",polarity:"normal"}};
  const ui=browser({selection:{mode:"simulate",readback:{sync:{state:"available",data}}}});
  await settled();
  ui.get("category-trigger-sync").listeners.get("click")();ui.get("command-sync-output").listeners.get("click")();
  for(const [locale,expected] of [["en","Marker"],["zh","標記"]]){
    const visible=ui.get("latest-result").textContent;
    assert.ok(visible.includes(expected)&&!visible.includes("See Result Detail")&&!visible.includes("請查看結果明細"),visible);
    if(locale==="en")ui.get("language").listeners.get("click")();
  }
  const detail=ui.get("detail-readback-source");
  detail.value="sync";detail.listeners.get("change")();
  assert.deepEqual(JSON.parse(ui.get("result").textContent).data,data);
  assert.ok(ui.requests.every(r=>r.method==="GET"));
});

test("explicit Read Settings copies fresh compatible values only, with consent for edits", async () => {
  // Full Simulate Read Settings has three independently timed sources.
  const record=(data,n)=>({state:"available",context_revision:1,data,
    attempted_at:"2026-12-04T00:00:00."+n+"00001Z",last_success_at:"2026-12-04T00:00:00."+n+"00002Z"});
  const records=frequency_hz=>{
    const common={frequency_hz,amplitude:.1,amplitude_unit:"VPP",offset_v:0,load:"50",output_state:"off"};
    return {"1:basic":record({channel:1,function:"SIN",...common},1),
      "1:advanced":record({channel:1,advanced_mode:"CW",settings:{}},2),
      "1:waveform":record({channel:1,function:"SIN",settings:{...common,phase_deg:13}},3)};
  };
  let consent=false, prompts=0;
  const ui=browser({acceptReads:true,confirmGroupOn:()=>{prompts++;return consent;}});
  await settled();
  await readEditor(ui,{records:records(2300)});
  assert.equal(ui.field.value,"2300");
  assert.equal(prompts,0);
  assert.ok(ui.get("latest-result").textContent.includes("2.3 kHz"));
  const result=()=>ui.get("latest-result").textContent;
  for(const value of ["2.3 kHz","100 mVpp","50 Ω","13 °"]) assert.equal(result().split(value).length,2,value);
  assert.ok(result().includes("Matching fields shown once under Waveform"));
  for(const source of ["CH1 · Status","CH1 · Waveform","CH1 · Operating mode"]) assert.ok(result().includes(source),source);
  const sourceDetail=ui.get("detail-readback-source");
  sourceDetail.value="1:basic";sourceDetail.listeners.get("change")();
  assert.deepEqual(JSON.parse(ui.get("result").textContent),ui.context.readback["1:basic"]);
  sourceDetail.value="1:waveform";sourceDetail.listeners.get("change")();
  assert.deepEqual(JSON.parse(ui.get("result").textContent),ui.context.readback["1:waveform"]);
  // Different observations, even with identical values, must stay separate.
  const basic=ui.context.readback["1:basic"];
  ui.context.readback["1:basic"]={...basic,attempted_at:"2026-12-04T00:00:02.000001Z",
    last_success_at:"2026-12-04T00:00:02.000002Z"};
  ui.peer.get("message")();await settled();
  assert.ok(!result().includes("Matching fields shown once under Waveform"));
  assert.ok(result().split("2.3 kHz").length>2);
  ui.context.readback["1:basic"]={...basic,state:"stale"};
  ui.peer.get("message")();await settled();
  assert.ok(!result().includes("Matching fields shown once under Waveform"));
  assert.ok(result().includes("Stale"));
  ui.context.readback["1:basic"]=basic;
  ui.peer.get("message")();await settled();
  assert.equal(result().split("2.3 kHz").length,2);
  // Contradictory same-batch fields cannot be silently reconciled.
  const conflicting=browser({acceptReads:true});
  await settled();
  const conflict=records(2300);
  conflict["1:basic"].data.frequency_hz=2400;
  await readEditor(conflicting,{records:conflict});
  const distinct=conflicting.get("latest-result").textContent;
  assert.ok(distinct.includes("2.3 kHz")&&distinct.includes("2.4 kHz"));
  assert.ok(!distinct.includes("Matching fields shown once under Waveform"));
  assert.ok(conflicting.requests.filter(r=>r.method==="POST").every(r=>JSON.parse(r.body).action==="read-settings"));
  ui.field.value="3456";ui.get("sine-form").listeners.get("input")();
  await readEditor(ui,{records:records(2400)});
  assert.equal(ui.field.value,"3456");
  assert.equal(prompts,1);
  assert.ok(ui.get("latest-result").textContent.includes("2.4 kHz"));
  consent=true;
  await readEditor(ui,{records:records(2500)});
  assert.equal(ui.field.value,"2500");
  assert.equal(prompts,2);
  await readEditor(ui,{records:records(2600)});
  assert.equal(ui.field.value,"2600");
  assert.equal(prompts,2);
  for(const status of ["failed","cancelled"]) {
    await readEditor(ui,{records:records(2700),status,error:{code:"readback_failed"},keepContext:true});
    assert.equal(ui.field.value,"2600");
  }
  await readEditor(ui,{records:records(2800),keepContext:true});
  assert.equal(ui.field.value,"2600"); // no matching current observation
  await readEditor(ui,{records:records(2900),beforeComplete:()=>openWorkspace(ui,"output","output-setup")});
  assert.equal(ui.get("workspace-title").textContent,"Output Setup");
  chooseMode(ui,"cw","square");
  assert.equal(ui.field.value,"1000");
  chooseMode(ui,"cw","sine");
  assert.equal(ui.field.value,"2600");
  ui.context.readback=records(3100);
  ui.peer.get("message")();await settled();
  assert.equal(ui.field.value,"2600"); // peer observation does not edit settings
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,8);
  for(const r of ui.requests.filter(r=>r.method==="POST"))
    assert.equal(JSON.parse(r.body).action,"read-settings");
});

test("operating mode reads select supported observed subtypes without sending a write",async()=>{
  let prompts=0;
  const ui=browser({acceptReads:true,confirmGroupOn:()=>{prompts++;return true;},
    selection:{planning_model:"keysight-33512b"}});
  await settled();
  ui.get("category-operating-mode").listeners.get("click")();
  assert.deepEqual(ui.get("operating-family").children.map(x=>x.value),["cw","modulation","burst","sweep"]);
  const records=(advanced_mode,settings)=>({
    "1:waveform":{state:"available",data:{function:"SIN",settings:{frequency_hz:2000,amplitude:.1,amplitude_unit:"VPP",offset_v:0,load:50}}},
    "1:advanced":{state:"available",data:{advanced_mode,settings}},
  });
  await readEditor(ui,{records:records("AM-DSSC",{source:"internal",shape:"sine",internal_frequency_hz:20,depth_percent:35})});
  assert.equal(ui.get("operating-family").value,"modulation");
  assert.equal(ui.get("operating-type").value,"am-dssc");
  assert.deepEqual(ui.get("operating-type").children.map(x=>x.value),["am","am-dssc","fm","pm","fsk","bpsk","pwm","sum"]);
  assert.equal(ui.get("editor-depth_percent").value,"35");
  assert.equal(prompts,0);
  await readEditor(ui,{records:records("SWEEP",{spacing:"logarithmic",start_frequency_hz:1000,stop_frequency_hz:2000,sweep_time_s:1,hold_time_s:0,return_time_s:0,trigger_source:"bus"})});
  assert.equal(ui.get("operating-family").value,"sweep");
  assert.equal(ui.get("operating-type").value,"logarithmic");
  assert.equal(ui.get("editor-trigger_source").value,"bus");
  assert.equal(prompts,0);
  ui.get("operating-type").value="list-sweep";ui.get("operating-type").listeners.get("change")();
  assert.equal(ui.get("operating-type").value,"list-sweep");
  assert.equal(ui.get("channel").value,"1");
  ui.get("channel").value="2";ui.get("channel").listeners.get("change")();
  assert.equal(ui.get("operating-family").value,"cw");
  ui.get("channel").value="1";ui.get("channel").listeners.get("change")();
  assert.equal(ui.get("operating-type").value,"list-sweep");
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,2);

  // A partial read may confirm carrier fields but cannot consume an unapplied
  // mode selection. The next full read must still ask before replacing it.
  let accept=true, partialPrompts=0;
  const partialUi=browser({acceptReads:true,confirmGroupOn:()=>{partialPrompts++;return accept;}});
  await settled();
  chooseMode(partialUi,"modulation","am");
  const full=records("CW",{});
  full["1:waveform"].data.settings.frequency_hz=2345;
  full["1:basic"]={state:"available",data:{channel:1,function:"SIN",frequency_hz:2345,
    amplitude:.1,amplitude_unit:"VPP",offset_v:0,output_state:"off",load:50}};
  await readEditor(partialUi,{records:{...full,"1:advanced":{state:"error",error:{code:"readback_failed"}}}});
  assert.equal(partialUi.get("operating-family").value,"modulation");
  assert.equal(partialUi.get("operating-type").value,"am");
  assert.equal(partialUi.get("editor-frequency_hz").value,"2345");
  assert.equal(partialPrompts,1);
  accept=false;
  await readEditor(partialUi,{records:full});
  assert.equal(partialPrompts,2);
  assert.equal(partialUi.get("operating-family").value,"modulation");
  assert.equal(partialUi.get("operating-type").value,"am");
  assert.ok(partialUi.get("latest-result").textContent.includes("Continuous"));
  accept=true;
  await readEditor(partialUi,{records:full});
  assert.equal(partialPrompts,3);
  assert.equal(partialUi.get("operating-family").value,"cw");
  assert.equal(partialUi.get("editor-frequency_hz").value,"2345");
  await readEditor(partialUi,{records:full});
  assert.equal(partialPrompts,3);
  assert.equal(partialUi.requests.filter(r=>r.method==="POST").length,4);
  for(const r of partialUi.requests.filter(r=>r.method==="POST"))
    assert.equal(JSON.parse(r.body).action,"read-settings");
});

test("output setup retains fixed fields and submits only explicitly selected groups", async () => {
  const ui=browser({selection:{planning_model:"keysight-33512b"},lostPath:"/api/jobs",rejectMutation:true});
  await settled();openWorkspace(ui,"output","output-setup");
  const fields=()=>ui.get("editor-fields").children.map(n=>n.children[0]?.textContent);
  const before=fields();
  const shared=ui.get("editor-output-update-help");
  for (const key of ["load","polarity","voltage_limit_low","voltage_limits_enabled","autorange_enabled"])
    assert.equal(ui.get("editor-update_"+key).attributes["aria-describedby"],shared.id);
  const toggle=(key,value)=>{const input=ui.get("editor-update_"+key);input.checked=value;ui.get("sine-form").listeners.get("input")({target:input});};
  const change=(key,value)=>{const input=ui.get("editor-"+key);input.value=String(value);ui.get("sine-form").listeners.get("input")({target:input});};
  assert.equal(ui.get("apply").disabled,true);
  assert.equal(ui.get("editor-load_ohm").disabled,true);
  const reason=()=>ui.get("workspace-reason").textContent;
  toggle("load",true);
  for (const value of [0,10001,""]) {
    change("load_ohm",value);
    assert.equal(ui.get("apply").disabled,true);
    assert.ok(reason().includes("Resistance") && reason().includes("1 to 10000"));
  }
  await ui.get("sine-form").listeners.get("submit")({preventDefault(){}});
  assert.ok(reason().includes("Resistance") && reason().includes("1 to 10000"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
  ui.get("language").listeners.get("click")();await settled();
  assert.ok(reason().includes("電阻") && reason().includes("1 至 10000"));
  ui.get("language").listeners.get("click")();await settled();
  // An invalid retained resistance must not block High Z or another group.
  change("load_ohm",0);change("load_mode","high-z");
  assert.equal(ui.get("apply").disabled,false);
  assert.equal(reason(),"");
  change("load_mode","resistance");
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(reason().includes("Resistance"));
  toggle("load",false);toggle("voltage_limits_enabled",true);
  change("voltage_limits_enabled","false");
  assert.equal(ui.get("apply").disabled,false);
  assert.equal(reason(),"");
  toggle("voltage_limits_enabled",false);toggle("load",true);
  assert.equal(ui.get("editor-load_ohm").value,"0");
  assert.equal(ui.get("apply").disabled,true);
  change("load_ohm",75);
  assert.equal(reason(),"");
  assert.equal(ui.get("editor-load_ohm").disabled,false);
  change("load_mode","high-z");assert.equal(ui.get("editor-load_ohm").disabled,true);
  change("load_mode","resistance");assert.equal(ui.get("editor-load_ohm").value,"75");
  toggle("load",false);assert.equal(ui.get("editor-load_ohm").disabled,true);
  toggle("load",true);assert.equal(ui.get("editor-load_ohm").value,"75");
  toggle("voltage_limit_low",true);assert.equal(ui.get("editor-voltage_limit_high").disabled,false);
  assert.equal(ui.get("apply").disabled,true);
  toggle("voltage_limits_enabled",true);
  change("voltage_limit_low","");change("voltage_limit_high",2);
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(reason().includes("Voltage limit low") && reason().includes("valid number"));
  change("voltage_limit_low",-2);change("voltage_limit_high","");
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(reason().includes("Voltage limit high") && reason().includes("valid number"));
  change("voltage_limit_high",-2);
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(reason().includes("0.001 V"));
  change("voltage_limit_high",2);change("voltage_limits_enabled","true");
  assert.equal(reason(),"");
  toggle("polarity",true);change("polarity","inverted");
  assert.deepEqual(fields(),before);
  assert.equal(ui.get("editor-autorange_enabled").disabled,true);
  assert.equal(ui.get("apply").disabled,false);
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
  await ui.get("sine-form").listeners.get("submit")({preventDefault(){}});await settled();
  const request=JSON.parse(ui.requests.find(r=>r.method==="POST"&&r.url==="/api/jobs").body);
  assert.equal(request.action,"configure-output");
  assert.deepEqual(request.arguments,{channel:1,load:75,polarity:"inverted",voltage_limit_low:-2,voltage_limit_high:2,voltage_limits_enabled:true});
  ui.get("channel").value="2";ui.get("channel").listeners.get("change")();
  assert.equal(ui.get("editor-load_ohm").disabled,true);
  ui.get("channel").value="1";ui.get("channel").listeners.get("change")();
  assert.equal(ui.get("editor-load_ohm").value,"75");
  assert.equal(ui.get("editor-load_ohm").disabled,false);
});

test("Bus Trigger is available only in applicable editors and remains instrument-wide",async()=>{
  const ui=browser({selection:{planning_model:"keysight-33512b"},dualModelMetadata:{advanced_modes_by_waveform:{sine:["am","burst","sweep","list-sweep"]}},
    lostPath:"/api/jobs",rejectMutation:true});
  await settled();
  const descend=n=>[n,...(n.children??[]).flatMap(descend)];
  const button=()=>descend(ui.get("editor-fields")).find(n=>n.id==="editor-bus-trigger");
  for(const [family,type] of [["cw","sine"],["modulation","am"],["burst","gated"]]){
    chooseMode(ui,family,type);assert.equal(button(),undefined);
  }
  for(const [family,type] of [["burst","counted"],["sweep","linear"],["sweep","logarithmic"],["sweep","list-sweep"]]){
    chooseBus(ui,family,type);assert.ok(button());assert.equal(button().disabled,false);
    const choices=ui.get("editor-trigger_source").children.filter(o=>o.value!=="bus").map(o=>o.value);
    for(const other of choices){
      const source=ui.get("editor-trigger_source");
      source.value=other;ui.get("sine-form").listeners.get("input")({target:source});
      assert.equal(button(),undefined);
    }
  }
  openWorkspace(ui,"dual-channel","tracking");
  const tracked=ui.get("editor-tracked_mode");tracked.value="counted";ui.get("sine-form").listeners.get("input")({target:tracked});
  const trigger=ui.get("editor-trigger_source");trigger.value="bus";ui.get("sine-form").listeners.get("input")({target:trigger});
  assert.ok(button());assert.equal(button().disabled,false);
  openWorkspace(ui,"arbitrary","native-sequence");
  const native=()=>descend(ui.get("workspace-info")).find(n=>n.textContent==="Bus Trigger"&&n.listeners?.has("click"));
  assert.ok(native());assert.equal(native().disabled,false);
  const source=ui.get("stage4-trigger_source");
  source.value="external";source.listeners.get("change")();
  assert.equal(native(),undefined);
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
  const bus=ui.get("stage4-trigger_source");bus.value="bus";bus.listeners.get("change")();
  await native().listeners.get("click")();await settled();
  const post=JSON.parse(ui.requests.find(r=>r.method==="POST"&&r.url==="/api/jobs").body);
  assert.equal(post.action,"trigger");assert.equal(post.arguments,undefined);
});

test("instrument-wide trigger evidence preserves configuration and workflow trigger steps",async()=>{
  const config={...completed,job_id:"configured-burst",action:"configure-sine",variant:"counted",channel:1,mode:"simulate",
    model_id:"keysight-33512b",sequence:1,result:{executed:true,frequency_hz:1234}};
  const trigger={...completed,job_id:"bus-event",action:"trigger",channel:null,mode:"simulate",
    model_id:"keysight-33512b",sequence:2,result:{executed:true}};
  const ui=browser({job:config,complete:config,activeJob:null,selection:{planning_model:"keysight-33512b",
    latest_results:{"configure-sine:1:counted":config.job_id,trigger:trigger.job_id}},
    workflowReview:{status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1,2],total_wait_seconds:0,
      writes:true,enables_output:false,contains_trigger:true,steps:[]}});
  ui.setJobs([trigger,config]);ui.setDetail(config.job_id,config);ui.setDetail(trigger.job_id,trigger);
  await settled();chooseBus(ui);await settled();
  assert.ok(ui.get("latest-result").textContent.includes("1.234 kHz"));
  assert.ok(ui.get("latest-result").textContent.includes("Bus Trigger (instrument-wide)"));
  assert.ok(ui.get("latest-result").textContent.includes("playback completion is not confirmed"));
  ui.get("channel").value="2";ui.get("channel").listeners.get("change")();
  chooseBus(ui);await settled();
  assert.ok(!ui.get("latest-result").textContent.includes("1.234 kHz"));
  assert.ok(ui.get("latest-result").textContent.includes("Bus Trigger (instrument-wide)"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
  openWorkspace(ui,"workflows","software-sequence");
  const category=ui.get("workflow-action-category");category.value="trigger-sync";category.listeners.get("change")();
  const add=ui.get("workflow-add-trigger:trigger");assert.equal(add.disabled,false);
  add.listeners.get("click")();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  const review=JSON.parse(ui.requests.filter(r=>r.url==="/api/workflows/review").at(-1).body);
  assert.deepEqual(review.arguments.document.steps,[{action:"trigger",arguments:{}}]);
  assert.equal(ui.requests.filter(r=>r.url==="/api/jobs"&&r.method==="POST").length,0);

  // A valid instrument-wide result belongs only in applicable workspaces.
  // Revoking write authorization does not invalidate historical evidence.
  for (const [mode, authorized] of [["simulate",false],["live",true],["live",false]]) {
    const historical = {...trigger, job_id:"native-trigger-"+mode+"-"+authorized, mode,
      model_id:"keysight-33521b", created_at:"2026-12-04T00:00:00Z", completed_at:"2026-12-04T00:00:01Z"};
    const scoped = browser({selection:{mode, planning_model:"keysight-33521b",
      ...(mode==="live" ? {resource:"fixture",detected_model:"keysight-33521b",authorized} : {}),
      latest_results:{trigger:historical.job_id}}});
    scoped.setJobs([historical]);scoped.setDetail(historical.job_id,historical);
    await settled();
    openWorkspace(scoped,"arbitrary","native-sequence");await settled();
    assert.equal(scoped.get("latest-result").textContent.includes("Bus Trigger (instrument-wide)"),true);
    scoped.get("history").children[0].children[0].children[0].listeners.get("click")();
    await settled();
    const detail=JSON.parse(scoped.get("result").textContent);
    assert.equal(detail.job.action,"trigger");
    assert.equal(detail.job.channel,null);
    chooseBus(scoped);await settled();
    assert.ok(scoped.get("latest-result").textContent.includes("Bus Trigger (instrument-wide)"));
    if(mode==="live" && !authorized) assert.equal(scoped.get("editor-bus-trigger").disabled,true);
    assert.equal(scoped.requests.filter(r=>r.method==="POST").length,0);
  }
});

test("instrument-wide and settings details resolve independently through failure and late arrival",async()=>{
  const cfg={...completed,job_id:"cfg-independent",action:"configure-sine",variant:"counted",channel:1,mode:"simulate",model_id:"keysight-33521b",result:{executed:true,frequency_hz:2345}};
  const trg={...completed,job_id:"trigger-independent",action:"trigger",channel:null,mode:"simulate",model_id:"keysight-33521b",result:{executed:true}};
  for(const missing of [cfg,trg]){
    const ui=browser({selection:{latest_results:{"configure-sine:1:counted":cfg.job_id,trigger:trg.job_id}}});
    ui.setDetail(cfg.job_id,missing===cfg?null:cfg);ui.setDetail(trg.job_id,missing===trg?null:trg);
    await settled();chooseBus(ui);await settled();
    const gets=ui.requests.filter(r=>r.url==="/api/jobs/"+cfg.job_id||r.url==="/api/jobs/"+trg.job_id);
    assert.equal(gets.length,2);
    const result=ui.get("latest-result").textContent;
    assert.ok(result.includes("Result detail unavailable"));
    if(missing===cfg)assert.ok(result.includes("playback completion is not confirmed"));
    else assert.ok(result.includes("2.345 kHz"));
    assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
  }
  const ui=browser({selection:{latest_results:{"configure-sine:1:counted":cfg.job_id,trigger:trg.job_id}}});
  ui.setDetail(cfg.job_id,cfg);ui.setDetail(trg.job_id,trg);
  await settled();const release=ui.holdDetail(cfg.job_id);
  chooseBus(ui);await settled();
  assert.ok(ui.get("latest-result").textContent.includes("playback completion is not confirmed"));
  chooseMode(ui,"cw","sine");release();await settled();
  assert.ok(!ui.get("latest-result").textContent.includes("2.345 kHz"));
  assert.ok(!ui.get("latest-result").textContent.includes("playback completion is not confirmed"));
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);
});

test("fixed numeric help presents model ranges and conditional limits without submitting",async()=>{
  const ui=browser({selection:{planning_model:"keysight-33512b"},confirmGroupOn:()=>true});
  await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  for(const key of ["timed-output","waveform-sequence","software-sequence"]){
    openWorkspace(ui,"workflows",key);
    const fields=walk(ui.get("workspace-info"));
    assert.ok(fields.some(n=>n.id==="workflow-action-category"),key);
    assert.ok(fields.some(n=>n.id==="workflow-add-sine"),key);
    assert.ok(!fields.some(n=>n.id==="workflow-action-filter"),key);
  }
  const loop=ui.get("workflow-loop"), count=()=>ui.get("workflow-loop-count");
  assert.ok(count().disabled);
  assert.ok(ui.get(count().attributes["aria-describedby"]).textContent.includes("1–10000"));
  loop.checked=true;loop.listeners.get("change")();
  assert.equal(count().disabled,false);
  count().value="5";count().listeners.get("input")();
  const toggle=ui.get("workflow-loop");
  toggle.checked=false;toggle.listeners.get("change")();
  assert.equal(count().disabled,true);
  assert.equal(count().value,"5");
  openWorkspace(ui,"workflows","amplitude-ramp");
  assert.ok(ui.get("help-workflow-frequency_hz").textContent.includes("0.000001 – 20000000 Hz"),"ramp frequency");
  assert.ok(ui.get("help-workflow-start_vpp").textContent.includes("0.001 – 10 Vpp"),"ramp voltage");
  openWorkspace(ui,"workflows","frequency-step");
  assert.ok(ui.get("help-workflow-start_frequency_hz").textContent.includes("20000000 Hz"),"step frequency");
  assert.ok(ui.get("help-workflow-frequency_step_hz").textContent.includes("point count"),"step increment");
  openWorkspace(ui,"output","output-setup");
  assert.ok(ui.get("editor-help-voltage_limit_low").textContent.includes("model and output load"),"output low");
  assert.ok(ui.get("editor-help-voltage_limit_high").textContent.includes("0.001 V"),"output high");
  openWorkspace(ui,"arbitrary","arbitrary-waveform");
  assert.ok(ui.get("help-stage4-playback-amplitude").textContent.includes("model, load, offset"),"arb amplitude");
  assert.ok(ui.get("help-stage4-playback-amplitude").textContent.includes("50 Ω: 0.001 – 10 Vpp"),"arb nominal envelope");
  assert.ok(ui.get("help-stage4-playback-offset").textContent.includes("model, load and amplitude"),"arb offset");
  ui.get("language").listeners.get("click")();await settled();
  assert.ok(ui.get("help-stage4-playback-amplitude").textContent.includes("機型、負載、偏移"),"translated range help");
  assert.equal(ui.requests.filter(r=>r.method==="POST").length,0);

  openWorkspace(ui,"workflows","software-sequence");
  const document={version:1,steps:[
    {action:"read-errors",arguments:{max_reads:20}},
    {action:"configure-frequency-coupling",arguments:{state:"on",mode:"ratio",reference_channel:1,ratio:1}},
    {action:"update-coupled-frequency",arguments:{channel:1,frequency_hz:1000}},
  ]};
  const file=ui.get("workflow-load");
  file.files=[{size:400,text:async()=>JSON.stringify(document)}];
  await file.listeners.get("change")();await settled();
  for(const i of [1,2,3]){
    const card=ui.get("workflow-step-"+i);
    card.open=true;card.listeners.get("toggle")();
  }
  function checkDirectRanges(zh) {
    for(const [i,key,expected] of [
      [1,"max_reads",zh?"整數 1–100":"Integer 1–100"],
      [2,"ratio","0.001–1000"],
      [3,"frequency_hz",zh?"耦合時還受兩通道限制":"coupling also constrains both channels"],
    ]){
      const input=ui.get("workflow-step-"+i+"-"+key);
      const help=ui.get(input.attributes["aria-describedby"]);
      assert.ok(help.textContent.includes(expected),key);
      assert.ok(!help.textContent.includes(zh?"沒有可獨立列出":"No standalone numeric range"),key);
    }
  }
  checkDirectRanges(true);
  const before=ui.requests.length;
  ui.get("language").listeners.get("click")();await settled();
  checkDirectRanges(false);
  assert.equal(ui.requests.length,before);
  assert.deepEqual(ui.requests.filter(r=>r.method==="POST").map(r=>r.url),["/api/workflows/import"]);
});

test("preview sources and single-view presentation remain local",async()=>{
  const ui=browser();await settled();chooseMode(ui,"cw","sine");
  const before=ui.requests.length;
  assert.equal(ui.get("preview-source-tabs").hidden,false);
  assert.equal(ui.get("preview-source-draft").attributes["aria-pressed"],"true");
  assert.equal(ui.get("preview-view-field").hidden,true);
  for(const id of ["workspace-channel","operating-family","operating-type","planning-model","backend","preview-start"])
    assert.ok(ui.get(id+"-help").textContent.length);
  ui.get("preview-source-readback").listeners.get("click")();
  assert.equal(ui.get("preview-source-readback").attributes["aria-pressed"],"true");
  ui.get("preview-source-draft").listeners.get("click")();
  chooseMode(ui,"modulation","am");
  assert.equal(ui.get("preview-view-field").hidden,false);
  assert.equal(ui.requests.length,before);
  const dry=browser({selection:{mode:"dry-run"}});await settled();chooseMode(dry,"cw","sine");
  assert.equal(dry.get("preview-source-tabs").hidden,true);
  assert.equal(dry.get("preview-source-readback").disabled,true);
});

test("state controls do not infer OFF from unknown or stale evidence",async()=>{
  const ui=browser({lostPath:"/api/jobs",rejectMutation:true});await settled();
  openWorkspace(ui,"output","output");
  const toggle=ui.get("workspace-output-toggle"),on=ui.get("workspace-on"),off=ui.get("workspace-off");
  assert.equal(toggle.hidden,false);assert.equal(on.hidden,true);assert.equal(off.hidden,true);
  const count=ui.requests.length;toggle.listeners.get("click")();
  assert.equal(on.hidden,false);assert.equal(off.hidden,false);assert.equal(ui.requests.length,count);
  ui.context.readback["1:basic"]={state:"available",data:{output_state:"on"}};
  ui.inspect().refresh();
  assert.equal(ui.get("channel-1-output-off").hidden,false);
  assert.equal(ui.get("channel-1-output-on").hidden,true);
  ui.context.readback["1:basic"].state="stale";ui.inspect().refresh();
  assert.equal(ui.get("channel-1-output-toggle").hidden,false);
  assert.ok(ui.get("channel-1-output-toggle").textContent.includes("Unknown"));
  assert.equal(ui.requests.length,count);
  const live=browser({selection:{mode:"live",resource:"fixture",detected_model:"keysight-33521b",authorized:false}});
  await settled();openWorkspace(live,"output","output");
  assert.equal(live.get("workspace-off").hidden,false);
  assert.equal(live.get("workspace-off").disabled,false);
  assert.equal(live.get("workspace-on").disabled,true);
  openWorkspace(live,"trigger-sync","sync-output");
  assert.equal(live.get("sync-off").hidden,false);
  assert.equal(live.get("sync-off").disabled,false);
  assert.equal(live.get("sync-on").disabled,true);

  const joint=browser({selection:{planning_model:"keysight-33512b",readback:{
    topology:{state:"available",data:{frequency_coupling:{enabled:false}}},
  }},lostPath:"/api/jobs",rejectMutation:true});
  await settled();openWorkspace(joint,"dual-channel","frequency-coupling");
  const pair=()=>joint.get("stage4-frequency-coupling-toggle").attributes["aria-controls"].split(" ").map(id=>joint.get(id));
  const ratio=()=>joint.get("stage4-ratio");
  const editRatio=value=>{ratio().value=value;ratio().listeners.get("input")();};
  const before=joint.requests.length;
  assert.equal(pair()[0].hidden,false);assert.equal(pair()[0].disabled,false);
  for(const value of ["0","1001",""]){
    editRatio(value);
    const [enable,disable]=pair();
    assert.equal(enable.hidden,false);assert.equal(enable.disabled,true);
    assert.ok(enable.textContent.includes("Enable coupling"));
    assert.ok(enable.title&&enable.textContent.includes(enable.title));
    assert.equal(disable.hidden,true);
    await enable.listeners.get("click")();
  }
  joint.get("language").listeners.get("click")();
  assert.ok(pair()[0].textContent.includes("啟用耦合"));
  assert.ok(pair()[0].textContent.includes("請檢查設定數值與已選欄位"));
  joint.get("language").listeners.get("click")();
  assert.equal(joint.requests.length,before);
  editRatio("2");
  assert.equal(pair()[0].disabled,false);
  assert.equal(pair()[0].hidden,false);
  assert.ok(!pair()[0].textContent.includes("Check the setting"));
  // Unknown evidence still provides the available explicit OFF action.
  editRatio("0");joint.context.readback.topology.state="stale";
  joint.peer.get("message")();await settled();
  assert.equal(pair()[1].hidden,false);assert.equal(pair()[1].disabled,false);
  assert.ok(pair()[1].textContent.includes("Unknown"));
  joint.context.readback.topology.state="available";
  joint.peer.get("message")();await settled();editRatio("2");
  await pair()[0].listeners.get("click")();await settled();
  const posts=joint.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs");
  assert.equal(posts.length,1);
  assert.deepEqual(JSON.parse(posts[0].body).arguments,{state:"on",mode:"ratio",reference_channel:1,ratio:2});
});
test("memory clear is collapsed and native sequence duplicate is local",async()=>{
  const ui=browser({selection:{planning_model:"keysight-33512b"}});await settled();
  const walk=node=>[node,...(node.children??[]).flatMap(walk)];
  openWorkspace(ui,"arbitrary","arbitrary-memory");
  assert.equal(ui.get("stage4-clear-memory").open,false);
  assert.ok(ui.get("stage4-memory-catalog").textContent.includes("Free points"));
  const clear=ui.get("stage4-clear-memory"),confirm=ui.get("stage4-confirm-clear");
  const clearButton=walk(clear).find(n=>n.textContent==="Clear all"&&n.listeners?.has("click"));
  clear.open=true;clear.listeners.get("toggle")();confirm.checked=true;confirm.listeners.get("change")();
  assert.equal(clearButton.disabled,false);
  clear.open=false;clear.listeners.get("toggle")();assert.equal(confirm.checked,false);assert.equal(clearButton.disabled,true);
  openWorkspace(ui,"arbitrary","native-sequence");
  const card=ui.get("stage4-step-0");
  const wrapper=walk(ui.get("workspace-info")).find(n=>n.className?.split(" ").includes("native-step-card")&&n.contains(card));
  const header=wrapper.children[0],fields=wrapper.children[1];
  const summary=ui.get("stage4-step-summary-0");
  assert.equal(header.children[0]===card,true,"title precedes step actions in header");
  assert.equal(summary.attributes["aria-controls"],fields.id);
  assert.equal(fields.hidden,true);
  assert.ok(header.children[1].children.some(n=>n.textContent==="Duplicate step"));
  card.open=true;card.listeners.get("toggle")();
  assert.equal(fields.hidden,false);
  const wave=ui.get("stage4-step-wave-0");wave.value="WAVE_A";wave.listeners.get("input")();
  const before=ui.requests.length;
  const duplicate=walk(ui.get("workspace-info")).find(n=>n.textContent==="Duplicate step"&&n.listeners?.has("click"));
  card.open=false;card.listeners.get("toggle")();
  assert.equal(fields.hidden,true);
  assert.ok(header.children[1].contains(duplicate));
  duplicate.listeners.get("click")();
  assert.ok(ui.get("stage4-step-summary-1").textContent.includes("WAVE_A"));
  assert.equal(ui.get("stage4-step-wave-1").value,"WAVE_A");
  assert.equal(ui.get("stage4-step-1").open,true);
  assert.equal(ui.get("stage4-step-fields-1").hidden,false);
  assert.equal(ui.requests.length,before);
});

test("single-channel dual workspaces retain disabled settings without dispatch",async()=>{
  const ui=browser();await settled();
  const walk=node=>[node,...(node.children??[]).flatMap(walk)];
  for(const [key,field] of [["frequency-coupling","stage4-reference_channel"],["voltage-coupling","stage4-update_channel"],
      ["tracking","editor-carrier"],["combine","stage4-receiver"],["group-output",null],["dual-channel-status",null]]){
    openWorkspace(ui,"dual-channel",key);
    assert.ok(ui.get("workspace-reason").textContent.toLowerCase().includes("not support"));
    if(field)assert.equal(ui.get(field).disabled,true,key);
    if(key==="dual-channel-status"){
      const status=()=>ui.get("workspace-info").textContent;
      assert.ok(status().includes("Frequency coupling: Unavailable"));
      assert.ok(status().includes("Voltage coupling: Unavailable"));
      ui.get("language").listeners.get("click")();
      assert.ok(status().includes("頻率耦合：不可用")||status().includes("頻率耦合: 不可用"));
      assert.ok(status().includes("電壓耦合：不可用")||status().includes("電壓耦合: 不可用"));
      ui.get("language").listeners.get("click")();
    }
    for(const node of [...walk(ui.get("workspace-info")),...walk(ui.get("workspace-extra-actions")),...walk(ui.get("workspace-read-actions"))]){
      if(node.listeners?.has("click")){assert.equal(node.disabled,true,key);await node.listeners.get("click")();}
    }
    assert.equal(ui.requests.filter(r=>r.method==="POST").length,0,key);
  }
});

test("history summaries use retained job details and translate without replay", async () => {
  const record = (job_id, sequence, action, status, mode="simulate") => ({
    ...finished, job_id, sequence, action, status, mode, model_id:"keysight-33512b"
  });
  const rows = [
    [record("coupling",8,"update-coupled-voltage","failed"), {error:{code:"waveform_parameter_error",reason:"voltage_coupling_required"}}, "Voltage coupling must be active"],
    [record("cleanup",7,"configure-sine","failed"), {error:{code:"waveform_parameter_error",cleanup_failed:true}}, "Cleanup failed"],
    [record("unknown",6,"configure-sine","failed"), {error:{code:"unknown_fixture",reason:"unknown_reason"}}, "Request failed"],
    [record("refresh",5,"configure-sine","finished"), {result:{executed:true,refresh:{ok:false}}}, "Status readback could not"],
    [record("partial",4,"read-settings","finished"), {result:{ok:false}}, "Some status values"],
    [record("plan",3,"configure-sine","finished","dry-run"), {result:{executed:false}}, "Planned"],
    [record("stopped",2,"run-timed-output","cancelled"), {}, "Cancelled"],
    [record("out",1,"output","finished"), {result:{executed:true,output_state:"off"}}, "Output: OFF"],
  ];
  const ui=browser();
  for (const [job,detail] of rows) ui.setDetail(job.job_id,{...job,...detail});
  ui.setDetail("unknown",null);
  ui.setJobs(rows.map(([job])=>job));
  await settled();
  const summaries=()=>ui.get("history").children.map(row=>row.children.at(-1).textContent);
  for (const [i, row] of rows.entries()) if(i!==2) assert.ok(summaries()[i].includes(row[2]),row[0].job_id);
  assert.ok(summaries()[2].includes("unavailable"));
  assert.equal(ui.get("apply").disabled,false);
  ui.setDetail("unknown",{...rows[2][0],...rows[2][1]});
  ui.peer.get("focus")();await settled();
  assert.ok(summaries()[2].includes("Request failed"));
  const count=ui.requests.length;
  ui.get("language").listeners.get("click")();
  assert.ok(summaries()[0].includes("電壓耦合"));
  assert.ok(summaries()[1].includes("清理失敗"));
  assert.ok(summaries()[4].includes("部分"));
  assert.equal(ui.requests.length,count);
  assert.equal(ui.get("result-panel").open,undefined);
  await ui.get("history-coupling").listeners.get("click")();await settled();
  assert.equal(JSON.parse(ui.get("result").textContent).error.reason,"voltage_coupling_required");
  assert.ok(ui.get("result-summary").textContent.includes("電壓耦合"));
  assert.ok(ui.requests.every(request=>request.method==="GET"));
});

test("joint operation guards follow confirmed state and preserve explicit recovery", async () => {
  const available=data=>({state:"available",data});
  const state=(tracking="off",combine_source="none",fn="SIN",output_state="off")=>({tracking,combine_source,function:fn,output_state});
  const topology={frequency_coupling:{enabled:false},voltage_coupling:false,
    channel_status:{"1":state(),"2":state()}};
  const readback={topology:available(topology),"1:basic":available({function:"SIN",output_state:"off"}),
    "2:basic":available({function:"SIN",output_state:"off"})};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback},
    lostPath:"/api/jobs",rejectMutation:true});
  await settled();
  const descendants=node=>[node,...(node.children??[]).flatMap(descendants)];
  const button=label=>descendants(ui.get("workspace-extra-actions")).find(n=>n.textContent.includes(label)&&n.listeners?.has("click"));
  const posts=()=>ui.requests.filter(r=>r.method==="POST").length;
  const observe=async()=>{ui.peer.get("focus")();await settled();};
  openWorkspace(ui,"dual-channel","voltage-coupling");
  assert.equal(button("Update voltage").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("Voltage coupling must be active"));
  await button("Update voltage").listeners.get("click")();await settled();
  assert.equal(posts(),0);
  topology.voltage_coupling=true;
  await observe();
  assert.equal(button("Update voltage").disabled,false);
  assert.equal(ui.get("stage4-reason").hidden,true);
  await button("Update voltage").listeners.get("click")();await settled();
  assert.equal(posts(),1);
  // An unrelated draft edit does not establish a coupling state.
  readback.topology.state="stale";await observe();
  assert.equal(button("Update voltage").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("Read dual-channel status"));
  ui.get("language").listeners.get("click")();
  assert.ok(ui.get("stage4-reason").textContent.includes("讀取雙通道狀態"));
  ui.get("language").listeners.get("click")();
  readback.topology.state="available";
  topology.voltage_coupling=false;
  await observe();
  openWorkspace(ui,"dual-channel","frequency-coupling");
  assert.equal(button("Update frequency").disabled,true);
  topology.frequency_coupling.enabled=true;await observe();
  assert.equal(button("Update frequency").disabled,false);
  readback["2:advanced"]=available({advanced_mode:"SWEEP",settings:{}});
  await observe();
  assert.equal(button("Update frequency").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("CW frequency mode"));
  delete readback["2:advanced"];topology.frequency_coupling.enabled=false;await observe();
  openWorkspace(ui,"dual-channel","tracking");
  assert.equal(ui.get("apply").disabled,true);
  topology.channel_status={"1":state("on"),"2":state("on")};await observe();
  assert.equal(ui.get("apply").disabled,false);
  topology.channel_status={"1":state("on"),"2":state("off")};await observe();
  assert.equal(ui.get("apply").disabled,false);
  topology.channel_status={"1":state("off"),"2":state("inv")};await observe();
  assert.equal(ui.get("apply").disabled,false);
  openWorkspace(ui,"dual-channel","group-output");
  assert.equal(button("Turn All ON").disabled,false);
  assert.equal(button("Turn All OFF").disabled,false);
  topology.channel_status={"1":state("on"),"2":state("inv")};await observe();
  assert.equal(button("Turn All ON").disabled,true);
  assert.equal(button("Turn All OFF").disabled,false);
  openWorkspace(ui,"dual-channel","tracking");
  assert.equal(ui.get("apply").disabled,true);
  const mixedTrack=ui.get("stage4-tracking");mixedTrack.value="off";
  mixedTrack.listeners.get("change")();
  assert.equal(button("Apply tracking").disabled,false);
  readback.topology.state="stale";await observe();
  assert.equal(ui.get("apply").disabled,true);
  readback.topology.state="available";
  topology.channel_status={"1":state("on"),"2":state("on")};await observe();
  openWorkspace(ui,"dual-channel","voltage-coupling");
  assert.equal(button("Update voltage").disabled,true);
  assert.equal(button("Enable coupling").disabled,true);
  openWorkspace(ui,"dual-channel","tracking");
  const track=ui.get("stage4-tracking");track.value="off";track.listeners.get("change")();
  assert.equal(button("Apply tracking").disabled,false);
  topology.channel_status={"1":state("off","none","SIN","on"),"2":state()};
  readback["1:basic"]=available({function:"SIN",output_state:"on"});await observe();
  openWorkspace(ui,"trigger-sync","phase-sync");
  assert.equal(button("Synchronize phase").disabled,true);
  openWorkspace(ui,"dual-channel","group-output");
  assert.equal(ui.get("stage4-group-output-toggle").disabled,false);
  const off=button("Turn All OFF");
  assert.equal(off.disabled,false);
  assert.equal(posts(),1);
  // Known non-DC restriction and independent writes after coupling.
  readback["1:basic"]=available({function:"DC",output_state:"off"});
  topology.channel_status={"1":state("off","none","DC"),"2":state()};
  topology.voltage_coupling=true;await observe();
  openWorkspace(ui,"dual-channel","voltage-coupling");
  assert.equal(button("Update voltage").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("DC/non-DC"));
  chooseMode(ui,"cw","sine");
  assert.equal(ui.get("apply").disabled,true);
  assert.ok(ui.get("workspace-reason").textContent.includes("voltage coupling"));
  openWorkspace(ui,"trigger-sync","sync-output");
  assert.equal(ui.get("apply").disabled,true);
  assert.equal(ui.get("sync-on").disabled,true);
  assert.equal(ui.get("sync-off").disabled,false);
  openWorkspace(ui,"dual-channel","voltage-coupling");
  assert.equal(button("Disable coupling").disabled,false);
  assert.equal(posts(),1);
});

test("workflow run blocks confirmed ON controlled output but preserves review and dry-run",async()=>{
  for(const mode of ["simulate","dry-run"]){
    const readback={"1:basic":{state:"available",data:{function:"SIN",output_state:"on"}}};
    const ui=browser({selection:{mode,readback},workflowReview:{
      status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
      total_wait_seconds:0,writes:true,enables_output:false,steps:[{action:"configure-sine",channel:1}]
    }});
    await settled();openWorkspace(ui,"workflows","quick-output-preset");
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,mode==="simulate");
    if(mode==="simulate"){
      assert.ok(ui.get("workflow-run").title.includes("CH1"));
      readback["1:basic"].data.output_state="off";
      ui.peer.get("focus")();await settled();
      assert.equal(ui.get("workflow-run").disabled,false);
    }
    assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
  }
});

test("coupling drafts reject absolute limits in planning and simulation, preserving legal recovery", async () => {
  for (const mode of ["simulate","dry-run"]) {
    const available=data=>({state:"available",data});
    const state={tracking:"off",combine_source:"none",function:"SIN",output_state:"off"};
    const topology={frequency_coupling:{enabled:true},voltage_coupling:true,channel_status:{"1":state,"2":state}};
    const readback={topology:available(topology),"1:basic":available({function:"SIN",output_state:"off"}),
      "2:basic":available({function:"SIN",output_state:"off"})};
    const ui=browser({selection:{mode,planning_model:"keysight-33512b",readback},lostPath:"/api/jobs",rejectMutation:true});
    await settled();
    const walk=n=>[n,...(n.children??[]).flatMap(walk)];
    const button=label=>walk(ui.get("workspace-extra-actions")).find(n=>n.textContent.includes(label)&&n.listeners?.has("click"));
    const edit=(key,value,event="input")=>{const field=ui.get("stage4-"+key);field.value=String(value);field.listeners.get(event)();};
    const posts=()=>ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length;
    openWorkspace(ui,"dual-channel","voltage-coupling");
    for(const [amp,offset] of [[21,0],[.0009,0],[20,.1],[2,9.1]]) {
      edit("amplitude_vpp",amp);edit("offset_v",offset);
      assert.equal(button("Update voltage").disabled,true);
      assert.ok(ui.get("stage4-reason").textContent.includes("0.001"));
      await button("Update voltage").listeners.get("click")();await settled();
      assert.equal(posts(),0);
    }
    edit("amplitude_vpp",20);edit("offset_v",0);
    assert.equal(button("Update voltage").disabled,false);
    edit("amplitude_vpp",.001);
    assert.equal(button("Update voltage").disabled,false);
    assert.equal(button("Disable coupling").disabled,false);
    openWorkspace(ui,"dual-channel","frequency-coupling");
    for(const value of [.0000001,20000001]){
      edit("frequency_hz",value);assert.equal(button("Update frequency").disabled,true);
      await button("Update frequency").listeners.get("click")();await settled();
      assert.equal(posts(),0);
    }
    for(const value of [.000001,20000000]){
      edit("frequency_hz",value);assert.equal(button("Update frequency").disabled,false);
    }
    topology.frequency_coupling.enabled=false;ui.peer.get("focus")();await settled();
    edit("mode","offset","change");edit("offset_hz",20000001);
    assert.equal(button("Enable coupling").disabled,true);
    edit("offset_hz",-20000001);assert.equal(button("Enable coupling").disabled,true);
    edit("offset_hz",-20000000);assert.equal(button("Enable coupling").disabled,false);
    assert.equal(posts(),0);
  }
});

test("confirmed catalog and inconsistent topology guard tracking and group ON without blocking release", async () => {
  const available=data=>({state:"available",data});
  const state=(tracking="off",combine_source="none")=>({tracking,combine_source,function:"SIN",output_state:"off"});
  const topology={frequency_coupling:{enabled:false},voltage_coupling:false,channel_status:{"1":state(),"2":state()}};
  const readback={topology:available(topology),"1:basic":available({function:"SIN",output_state:"off"}),
    "2:basic":available({function:"SIN",output_state:"off"}),sync:available({settings:{sync_state:"off"}}),
    "1:catalog":available({names:["CUSTOM"],free_points:100})};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback},lostPath:"/api/jobs",rejectMutation:true});
  await settled();
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const button=label=>walk(ui.get("workspace-extra-actions")).find(n=>n.textContent.includes(label)&&n.listeners?.has("click"));
  const observe=async()=>{ui.peer.get("focus")();await settled();};
  const track=mode=>{const f=ui.get("stage4-tracking");f.value=mode;f.listeners.get("change")();};
  const posts=()=>ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length;
  openWorkspace(ui,"dual-channel","tracking");track("on");
  assert.equal(button("Apply tracking").disabled,true);
  assert.ok(ui.get("stage4-reason").textContent.includes("compatible waveform memory"));
  await button("Apply tracking").listeners.get("click")();await settled();assert.equal(posts(),0);
  readback["1:catalog"].state="stale";await observe();assert.equal(button("Apply tracking").disabled,false);
  readback["1:catalog"]=available({names:["INT:\\BUILTIN\\EXP_RISE.ARB"]});await observe();
  assert.equal(button("Apply tracking").disabled,false);
  readback["1:catalog"]=available({names:[]});await observe();assert.equal(button("Apply tracking").disabled,false);
  readback["1:catalog"]=available({names:["CUSTOM"]});
  topology.channel_status={"1":state("on"),"2":state("on")};await observe();
  assert.equal(ui.get("apply").disabled,true);
  track("off");assert.equal(button("Apply tracking").disabled,false);
  openWorkspace(ui,"dual-channel","group-output");assert.equal(button("Turn All ON").disabled,true);
  delete readback["1:catalog"];topology.frequency_coupling.enabled=true;await observe();
  assert.equal(button("Turn All ON").disabled,true);
  assert.equal(button("Turn All OFF").disabled,false);
  await button("Turn All ON").listeners.get("click")();await settled();assert.equal(posts(),0);
  openWorkspace(ui,"trigger-sync","phase-sync");assert.equal(button("Synchronize phase").disabled,false);
  openWorkspace(ui,"dual-channel","frequency-coupling");assert.equal(button("Disable coupling").disabled,false);
  topology.frequency_coupling.enabled=false;topology.channel_status={"1":state("off","ch2"),"2":state("off","ch1")};
  await observe();openWorkspace(ui,"dual-channel","group-output");
  assert.equal(button("Turn All ON").disabled,true);
  topology.channel_status={"1":state("off"),"2":state("inv")};await observe();
  assert.equal(button("Turn All ON").disabled,false);
  topology.channel_status={"1":state("on"),"2":state("inv")};await observe();
  assert.equal(button("Turn All ON").disabled,true);
  assert.equal(button("Turn All OFF").disabled,false);
  openWorkspace(ui,"dual-channel","tracking");track("off");
  assert.equal(button("Apply tracking").disabled,false);
  openWorkspace(ui,"dual-channel","group-output");
  topology.channel_status={"1":state(),"2":state()};await observe();
  assert.equal(button("Turn All ON").disabled,false);
  assert.equal(posts(),0);
});

test("reviewed independent workflows block confirmed coupling but joint recovery and unknown state remain available", async () => {
  const available=data=>({state:"available",data});
  const state={tracking:"off",combine_source:"none",function:"SIN",output_state:"off"};
  for (const mode of ["simulate","dry-run"]) {
    const topology={frequency_coupling:{enabled:false},voltage_coupling:true,channel_status:{"1":state,"2":state}};
    const readback={topology:available(topology),"1:basic":available({function:"SIN",output_state:"off"}),
      "2:basic":available({function:"SIN",output_state:"off"})};
    const ui=browser({selection:{mode,planning_model:"keysight-33512b",readback},workflowReview:{
      status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1],
      total_wait_seconds:0,writes:true,enables_output:false,steps:[{action:"configure-sine",channel:1}]
    }});
    await settled();openWorkspace(ui,"workflows","quick-output-preset");
    await ui.get("workflow-review").listeners.get("click")();await settled();
    assert.equal(ui.get("workflow-run").disabled,mode==="simulate");
    if(mode==="simulate"){
      assert.ok(ui.get("workflow-run").title.includes("voltage coupling"));
      await ui.get("workflow-run").listeners.get("click")();await settled();
      assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
      ui.get("language").listeners.get("click")();
      assert.ok(ui.get("workflow-run").title.includes("電壓耦合"));
      readback.topology.state="stale";ui.peer.get("focus")();await settled();
      assert.equal(ui.get("workflow-run").disabled,false);
      readback.topology.state="available";topology.voltage_coupling=false;ui.peer.get("focus")();await settled();
      assert.equal(ui.get("workflow-run").disabled,false);
    }
  }
  const topology={frequency_coupling:{enabled:false},voltage_coupling:true,channel_status:{"1":state,"2":state}};
  const readback={topology:available(topology),"1:basic":available({function:"SIN",output_state:"off"}),
    "2:basic":available({function:"SIN",output_state:"off"})};
  const ui=browser({selection:{planning_model:"keysight-33512b",readback},confirmGroupOn:()=>true,workflowReview:{
    status:"planned",execution_units:1,step_count:1,loop_count:1,channels:[1,2],
    total_wait_seconds:0,writes:true,enables_output:false,steps:[{action:"output",channel:"all",requested_output_state:"off"}]
  }});
  await settled();openWorkspace(ui,"workflows","software-sequence");
  const file=ui.get("workflow-load");file.files=[{size:120,text:async()=>JSON.stringify({version:1,steps:[
    {action:"output",arguments:{channel:"all",enabled:false}}
  ]})}];await file.listeners.get("change")();await settled();
  await ui.get("workflow-review").listeners.get("click")();await settled();
  assert.equal(ui.get("workflow-run").disabled,false,ui.get("workflow-run").title);
  assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
});

test("reviewed software sequence shares initial operation guards without predicting later state", async () => {
  const available=data=>({state:"available",data});
  const state={tracking:"off",combine_source:"none",function:"SIN",output_state:"off"};
  const step=(action,args)=>({action,arguments:args});
  const voltage=step("update-coupled-voltage",{channel:1,amplitude_vpp:.2,offset_v:.05});
  const frequency=step("update-coupled-frequency",{channel:1,frequency_hz:1000});
  const enable=step("configure-voltage-coupling",{state:"on"});
  const upload=step("upload-arbitrary",{channel:1,name:"TEST",path:"portable.csv"});
  const native=step("configure-arbitrary-sequence",{channel:1,document:{version:1,name:"TEST",
    sample_rate_hz:1e6,amplitude_vpp:.1,offset_v:0,load:"50",trigger_source:"bus",
    steps:[{waveform:"WAVE_A",play_control:"once"}]}});
  for(const [steps,plans,reason,zh,fix] of [
    [[voltage],[{action:voltage.action,channel:1,channels:[1,2]}],"Voltage coupling must be active","電壓耦合","voltage"],
    [[step("wait",{seconds:0}),frequency],[{action:"wait",seconds:0},{action:frequency.action,channel:1,channels:[1,2]}],"Frequency coupling must be active","頻率耦合","frequency"],
    [[upload],[{action:upload.action,channel:1,name:"TEST"}],"name already exists","已有此名稱","catalog"],
    [[native],[{action:native.action,channel:1,name:"TEST"}],"name already exists","已有此名稱","catalog"],
    [[enable,voltage],[{action:enable.action,state:"on",channels:[1,2]},{action:voltage.action,channel:1,channels:[1,2]}],"","",""],
  ]){
    for(const mode of ["simulate","dry-run"]){
      const topology={frequency_coupling:{enabled:false},voltage_coupling:false,channel_status:{"1":state,"2":state}};
      const catalog=available({names:["TEST","WAVE_A"],catalog_truncated:true});
      const readback={topology:available(topology),"1:basic":available(state),"2:basic":available(state),"1:catalog":catalog};
      const ui=browser({selection:{mode,planning_model:"keysight-33512b",readback},confirmGroupOn:()=>true,
        stagedFile:{file_token:"initial-guard-token",inspection:{sample_count:8}},
        workflowReview:{status:"planned",execution_units:steps.length,step_count:steps.length,loop_count:1,channels:[1,2],
          total_wait_seconds:0,writes:true,enables_output:false,steps:plans}});
      await settled();openWorkspace(ui,"workflows","software-sequence");
      const file=ui.get("workflow-load");file.files=[{size:500,text:async()=>JSON.stringify({version:1,steps})}];
      await file.listeners.get("change")();await settled();
      if(steps[0].action==="upload-arbitrary"){
        const card=ui.get("workflow-step-1");card.open=true;card.listeners.get("toggle")();
        const csv=ui.get("workflow-step-1-csv");csv.files=[{name:"test.csv"}];await csv.listeners.get("change")();await settled();
      }
      assert.equal(ui.get("workflow-review").disabled,false,steps[0].action+" review");
      await ui.get("workflow-review").listeners.get("click")();await settled();
      const blocked=mode==="simulate"&&Boolean(reason);
      assert.equal(ui.get("workflow-run").disabled,blocked,steps[0].action+" "+mode+" "+ui.get("workflow-run").title);
      if(!blocked)continue;
      const index=steps[0].action==="wait"?2:1;
      assert.ok(ui.get("workflow-run-reason").textContent.includes("Step "+index));
      assert.ok(ui.get("workflow-run-reason").textContent.includes(reason),ui.get("workflow-run").title);
      await ui.get("workflow-run").listeners.get("click")();await settled();
      assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
      ui.get("language").listeners.get("click")();
      assert.ok(ui.get("workflow-run-reason").textContent.includes("步驟 "+index));
      assert.ok(ui.get("workflow-run-reason").textContent.includes(zh));
      if(fix==="catalog"){
        catalog.state="stale";ui.peer.get("focus")();await settled();
        assert.equal(ui.get("workflow-run").disabled,false);
        catalog.state="available";ui.peer.get("focus")();await settled();
        assert.equal(ui.get("workflow-run").disabled,true);
        catalog.data.names=["WAVE_A"];
      }else{
        readback.topology.state="stale";ui.peer.get("focus")();await settled();
        assert.equal(ui.get("workflow-run").disabled,true);
        assert.ok(ui.get("workflow-run-reason").textContent.includes("讀取雙通道狀態"));
        readback.topology.state="available";
        if(fix==="voltage")topology.voltage_coupling=true;
        else topology.frequency_coupling.enabled=true;
      }
      ui.peer.get("focus")();await settled();
      assert.equal(ui.get("workflow-run").disabled,false,ui.get("workflow-run").title);
      assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
    }
  }
});

test("confirmed Arbitrary names block new sequence creation but not local editing or unknown catalog", async () => {
  const available=data=>({state:"available",data});
  const catalog=available({names:["INT:\\BUILTIN\\TEST_SEQ.ARB"],catalog_truncated:true});
  const walk=n=>[n,...(n.children??[]).flatMap(walk)];
  const document={version:1,name:"TEST_SEQ",sample_rate_hz:1e6,amplitude_vpp:.1,offset_v:0,load:"50",trigger_source:"bus",steps:[{waveform:"WAVE_A",play_control:"once"}]};
  for (const mode of ["simulate","dry-run"]) {
    const ui=browser({selection:{mode,planning_model:"keysight-33512b",readback:{"1:catalog":catalog}},stagedSequence:document});
    await settled();openWorkspace(ui,"arbitrary","native-sequence");
    const chooser=ui.get("stage4-file-sequence");chooser.files=[{name:"valid.json"}];
    await chooser.listeners.get("change")();await settled();
    const find=()=>walk(ui.get("workspace-extra-actions")).find(n=>n.textContent===(mode==="simulate"?"Apply":"Run")&&n.listeners?.has("click"));
    const setName=name=>{const f=ui.get("stage4-sequence-name");f.value=name;f.listeners.get("input")();};
    assert.equal(find().disabled,mode==="simulate");
    if(mode==="dry-run")continue;
    assert.ok(ui.get("stage4-reason").textContent.includes("name already exists"));
    await find().listeners.get("click")();await settled();
    assert.equal(ui.requests.filter(r=>r.method==="POST"&&r.url==="/api/jobs").length,0);
    setName("OTHER_SEQ");assert.equal(find().disabled,false);
    setName("test_seq");assert.equal(find().disabled,true);
    ui.get("language").listeners.get("click")();
    assert.ok(ui.get("stage4-reason").textContent.includes("已有此名稱"));
    ui.get("language").listeners.get("click")();
    catalog.state="stale";ui.peer.get("focus")();await settled();assert.equal(find().disabled,false);
    catalog.state="available";catalog.data.names=["OTHER"];ui.peer.get("focus")();await settled();assert.equal(find().disabled,false);
    catalog.data.names=["TEST_SEQ"];ui.peer.get("focus")();await settled();assert.equal(find().disabled,true);
  }
});

test("group ON confirmation and amplitude ramp text name the actual mode", async () => {
  const available = data => ({state: "available", data});
  const state = {tracking: "off", combine_source: "none", function: "SIN", output_state: "off"};
  const readback = () => ({
    topology: available({frequency_coupling: {enabled: false}, voltage_coupling: false,
      channel_status: {"1": state, "2": state}}),
    "1:basic": available({function: "SIN", output_state: "off"}),
    "2:basic": available({function: "SIN", output_state: "off"}),
    "1:advanced": available({advanced_mode: "CW", settings: {}}),
    "2:advanced": available({advanced_mode: "CW", settings: {}}),
    sync: available({settings: {sync_state: "off"}}),
  });
  const walk = n => [n, ...(n.children ?? []).flatMap(walk)];
  for (const [mode, en, zh, forbidden] of [
    ["live", "live instrument", "實機", /simulated|模擬/],
    ["simulate", "simulated", "模擬", /live instrument|實機/],
    ["dry-run", "No output will change", "不會變更輸出", /simulated|live instrument|模擬|實機/],
  ]) {
    let accept = false;
    const prompts = [];
    const ui = browser({
      selection: {mode, planning_model: "keysight-33512b", readback: readback(),
        ...(mode === "live" ? {resource: "TCPIP::fixture::INSTR",
          detected_model: "keysight-33512b", authorized: true} : {})},
      lostPath: "/api/jobs", rejectMutation: true,
      confirmGroupOn: message => { prompts.push(message); return accept; },
    });
    await settled();
    openWorkspace(ui, "dual-channel", "group-output");
    const button = () => [...walk(ui.get("workspace-info")),
      ...walk(ui.get("workspace-extra-actions"))]
      .find(n => ["Turn All ON", "全部開啟"].some(label => n.textContent.endsWith(label)) && n.listeners?.has("click"));
    assert.equal(button().disabled, false, mode);
    await button().listeners.get("click")(); await settled();
    assert.equal(ui.requests.filter(r => r.method === "POST").length, 0, mode + " cancel");
    assert.ok(prompts.at(-1).includes(en), prompts.at(-1));
    assert.ok(!forbidden.test(prompts.at(-1)), prompts.at(-1));
    ui.get("language").listeners.get("click")(); await settled();
    accept = false;
    await button().listeners.get("click")(); await settled();
    assert.ok(prompts.at(-1).includes(zh), prompts.at(-1));
    assert.ok(!forbidden.test(prompts.at(-1)), prompts.at(-1));
    ui.get("language").listeners.get("click")(); await settled();
    accept = true;
    await button().listeners.get("click")(); await settled();
    const posts = ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs");
    assert.equal(posts.length, 1, mode + " accept");
    assert.deepEqual(JSON.parse(posts[0].body).arguments,
      {channel: "all", enabled: true, confirm_output: true});
    openWorkspace(ui, "workflows", "amplitude-ramp");
    assert.ok(!/Simulate and Dry-run only|僅適用模擬及規劃/.test(
      ui.get("workspace-purpose").textContent), ui.get("workspace-purpose").textContent);
    assert.ok(!/Simulate \/ Dry-run only|僅模擬／規劃/.test(
      ui.get("workspace-info").textContent), mode);
  }
});

test("overview state includes live topology without masking partial failures", async () => {
  const available = data => ({state: "available", data});
  const error = {state: "error", error: {code: "readback_failed"}};
  const basic = available({function: "SIN", output_state: "off"});
  const advanced = available({advanced_mode: "CW", settings: {}});
  const topologyData = {frequency_coupling: {enabled: false}, voltage_coupling: false,
    channel_status: {"1": {tracking: "off", combine_source: "none"},
      "2": {tracking: "off", combine_source: "none"}}};
  const dual = () => ({
    "1:basic": basic, "2:basic": basic,
    "1:advanced": advanced, "2:advanced": advanced,
    topology: available(topologyData),
  });
  const cases = [
    ["live", "keysight-33512b", dual(), "Available", "ok"],
    ["live", "keysight-33512b", {...dual(), topology: error}, "Partial", "warning"],
    ["live", "keysight-33512b",
      {...dual(), topology: {state: "stale", data: topologyData}}, "Partial", "warning"],
    ["live", "keysight-33512b",
      Object.fromEntries(Object.entries(dual()).filter(([key]) => key !== "topology")),
      "Partial", "warning"],
    ["live", "keysight-33512b", {...dual(), "1:basic": error}, "Partial", "warning"],
    ["live", "keysight-33512b",
      Object.fromEntries(Object.keys(dual()).map(key => [key, error])),
      "Read failed", "error"],
    ["simulate", "keysight-33512b", {...dual(), topology: error},
      "Simulate · Partial", "warning"],
    ["simulate", "keysight-33512b", dual(), "Simulate · Available", "ok"],
    ["live", "keysight-33521b",
      {"1:basic": basic, "1:advanced": advanced}, "Available", "ok"],
    ["live", "keysight-33521b",
      {"1:basic": basic, "1:advanced": error}, "Partial", "warning"],
    ["dry-run", "keysight-33512b", {...dual(), topology: error}, "Dry-run", "idle"],
  ];
  for (const [mode, model, readback, label, tone] of cases) {
    const ui = browser({selection: {mode, planning_model: model, readback,
      ...(mode === "live" ? {resource: "TCPIP::fixture::INSTR", detected_model: model} : {})}});
    await settled();
    assert.equal(ui.get("live-state").textContent, label, mode + " " + model);
    assert.equal(ui.get("live-state").className, "state-indicator state-" + tone);
    assert.ok(ui.requests.every(r => r.method === "GET"));
  }
});

test("workflow output confirmation names live, simulated, and planned output", async () => {
  for (const [mode, en, review, forbidden] of [
    ["live", "live instrument output", "Live Output ON requires explicit confirmation", /simulated|planned/i],
    ["simulate", "simulated output", "Simulated Output ON requires explicit confirmation", /live instrument|planned/i],
    ["dry-run", "No output will change", "Planned Output ON requires explicit confirmation", /live instrument|simulated/i],
  ]) {
    let accept = false;
    const prompts = [];
    const ui = browser({
      selection: {mode, planning_model: "keysight-33512b",
        ...(mode === "live" ? {resource: "TCPIP::fixture::INSTR",
          detected_model: "keysight-33512b", authorized: true} : {})},
      confirmGroupOn: message => { prompts.push(message); return accept; },
      workflowReview: {status: "planned", execution_units: 1, step_count: 1,
        loop_count: 1, channels: [1], total_wait_seconds: 0, writes: true,
        enables_output: true, steps: []},
    });
    await settled();
    openWorkspace(ui, "workflows", "timed-output");
    await ui.get("workflow-review").listeners.get("click")(); await settled();
    assert.equal(ui.get("workflow-run").disabled, false, mode);
    assert.ok(ui.get("workflow-review-result").textContent.includes(review), mode);
    assert.ok(!forbidden.test(ui.get("workflow-review-result").textContent), mode);
    await ui.get("workflow-run").listeners.get("click")(); await settled();
    assert.equal(ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs").length, 0, mode);
    assert.ok(prompts.at(-1).includes(en), prompts.at(-1));
    assert.ok(!forbidden.test(prompts.at(-1)), prompts.at(-1));
    accept = true;
    await ui.get("workflow-run").listeners.get("click")(); await settled();
    const posts = ui.requests.filter(r => r.method === "POST" && r.url === "/api/jobs");
    assert.equal(posts.length, 1, mode);
    assert.equal(JSON.parse(posts[0].body).arguments.confirm_output, true);
  }
});

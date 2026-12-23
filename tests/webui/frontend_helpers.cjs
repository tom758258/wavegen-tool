const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const staticSource = name => fs.readFileSync(
  path.join(__dirname, "../../src/wavegen_tool_webui/static/", name), "utf8"
);
const moduleSource = name => staticSource(name).replace(/^(?:import|export) .*;\r?\n/gm, "");
const editorSource = moduleSource("editor.js");
const previewSource = moduleSource("preview.js");
const appSource = [editorSource, previewSource, moduleSource("workflows.js"),
  moduleSource("i18n.js"), moduleSource("presentation.js"), moduleSource("app.js")].join("\n");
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
      model_id: "keysight-33521b", vendor_id: "keysight", canonical_model: "33521B",
      display_name: "Keysight 33521B", product_live: true,
      product_live_connections: {system:["usb","tcpip"],"@py":["tcpip"]},
      capabilities: { channel_count: 1, max_arbitrary_sample_rate_hz: 250e6 },
      software_sequence_actions: ["configure-sine", "configure-square", "configure-pulse", "configure-arbitrary",
        "configure-arbitrary-sequence", "upload-arbitrary", "read-errors", "wait", "output", "status", "trigger"],
      settings_metadata: {limits: {am_depth_percent: [0, 100]}},
    }, { model_id: "keysight-33512b", vendor_id: "keysight", canonical_model: "33512B",
      display_name: "Keysight 33512B", product_live: true,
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
    "window", "BroadcastChannel", "FormData", "navigator", "Blob", "URL", "crypto", appSource + "\nreturn () => ({ draftCount: drafts.size, field: editorControls.find(c => c.spec.key === 'frequency_hz')?.input, dualChannelPreview: () => dualChannelPreview(commandByKey.get(selectedCommand),activeWorkspaceDraft,activeWorkspaceDraft.preview.view), refresh: renderReadback, watch });")(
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

const running = {
  job_id: "fixture-job", action: "configure-sine", mode: "simulate",
  context_revision: 1, status: "running", revision: 2, cancellable: false,
};
const finished = { ...running, status: "finished", revision: 3 };
const completed = { ...finished, result: { executed: true } };

module.exports = {
  browser, chooseBus, chooseMode, openWorkspace, readEditor, settled,
  editorApi, previewApi, running, finished, completed,
};

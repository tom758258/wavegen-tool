const en = {
  theme: "Theme", systemTheme: "System", light: "Light", dark: "Dark", language: "Language",
  help: "Help", device: "Device / Resource", supported: "Supported devices",
  options: "Device options", mode: "Execution mode", live: "Live", simulate: "Simulate",
  "dry-run": "Dry-run", backend: "VISA backend", resource: "VISA resource",
  liveResources: "Discovered resources", expectedModel: "Expected model",
  detectedModel: "Detected model", planningModel: "Planning model", auto: "Auto",
  selectResource: "Select a resource", clearResource: "Clear resource", authorized: "Authorize Live writes",
  identify: "Identify", scan: "Scan device", "read-status": "Read status",
  sine: "Sine", "configure-sine": "Configure Sine", channel: "Channel",
  frequency: "Frequency (Hz)", amplitude: "Amplitude (Vpp)", offset: "Offset (V)",
  phase: "Phase (°)", load: "Load", apply: "Apply", cancel: "Cancel", close: "Close",
  results: "Job results", resultDetail: "Result detail",
  queued: "Queued", running: "Running", cancel_requested: "Stopping",
  finished: "Completed", failed: "Failed", cancelled: "Cancelled", reconnecting: "Reconnecting",
  output: "Output", off: "OFF", on: "ON", stale: "Stale", unknown: "Unknown",
  liveSupported: "Live supported", planningOnly: "Simulate / Dry-run",
  refreshFailed: "Operation completed. Status readback could not be fully refreshed.",
  helpText: "Choose Dry-run to see a Sine command plan or Simulate to apply settings to a virtual instrument. Live requires an explicit resource and recognized device. Sine configuration leaves the selected output off.",
  requestFailed: "Request failed", busy: "Another job is active.", stopping: "Waiting for the active job to stop.",
  stale_context: "Device settings changed in another tab. Check the current selection and retry.",
  stale_mutation: "Request admission changed. Check the current status before retrying.",
  live_resource_required: "Select an explicit VISA resource.",
  live_write_not_authorized: "Enable Live write authorization in Device options.",
  identify_required: "Identify the selected instrument first.",
  unsupported_instrument: "The detected instrument is unsupported or differs from the expected model.",
  unsupported_connection_scope: "This VISA backend does not support the selected connection.",
  invalid_request: "Check the request fields.", job_not_cancellable: "This job cannot be cancelled now.",
  job_not_found: "The job record is no longer available.",
  readback_failed: "Status readback failed.", readbackPartial: "Some status values could not be read.",
  mutation_outcome_unknown: "Request outcome uncertain. Check current status and history before retrying.",
  stale_host: "The local host or session changed. Reload this page before operating.",
};
const zh = {
  theme: "主題", systemTheme: "系統", light: "淺色", dark: "深色", language: "語言",
  help: "說明", device: "裝置／資源", supported: "支援的裝置", options: "裝置設定",
  mode: "執行模式", live: "實機", simulate: "模擬", "dry-run": "僅規劃",
  backend: "VISA 後端", resource: "VISA 資源", liveResources: "找到的資源",
  expectedModel: "預期型號", detectedModel: "偵測到的型號", planningModel: "規劃型號",
  auto: "自動", selectResource: "選取資源", clearResource: "清除資源", authorized: "授權寫入實機",
  identify: "辨識", scan: "掃描裝置", "read-status": "讀取狀態",
  sine: "正弦波", "configure-sine": "設定正弦波", channel: "通道",
  frequency: "頻率 (Hz)", amplitude: "振幅 (Vpp)", offset: "偏移 (V)", phase: "相位 (°)",
  load: "負載", apply: "套用", cancel: "取消", close: "關閉",
  results: "作業結果", resultDetail: "結果明細", queued: "已排程", running: "執行中",
  cancel_requested: "停止中", finished: "已完成", failed: "失敗", cancelled: "已取消",
  reconnecting: "重新連線中", output: "輸出", off: "關閉", on: "開啟", stale: "已過期",
  unknown: "未知", liveSupported: "支援實機", planningOnly: "模擬／僅規劃",
  refreshFailed: "操作已完成，但未能完整更新讀回狀態。",
  helpText: "選擇「僅規劃」查看正弦波指令計畫，或選擇「模擬」將設定套用至虛擬儀器。實機操作需明確指定資源並完成辨識。設定正弦波後，所選通道的輸出維持關閉。",
  requestFailed: "請求失敗", busy: "已有作業在執行。", stopping: "正在等待作業停止。",
  stale_context: "其他分頁已變更裝置設定。請確認目前選項後重試。",
  stale_mutation: "請求受理狀態已變更。請確認目前狀態後再試。",
  live_resource_required: "請明確選取 VISA 資源。",
  live_write_not_authorized: "請在裝置設定中授權寫入實機。",
  identify_required: "請先辨識選取的儀器。",
  unsupported_instrument: "不支援偵測到的儀器，或型號與預期不符。",
  unsupported_connection_scope: "此 VISA 後端不支援選取的連線。",
  invalid_request: "請檢查請求欄位。", job_not_cancellable: "目前無法取消這筆作業。",
  job_not_found: "已無法取得這筆作業紀錄。",
  readback_failed: "讀取狀態失敗。", readbackPartial: "部分狀態無法讀取。",
  mutation_outcome_unknown: "請求結果不確定。再次操作前請確認目前狀態及歷史紀錄。",
  stale_host: "本機主程式或工作階段已變更。請重新載入頁面後再操作。",
};

const $ = (id) => document.getElementById(id);
const sine = $("sine-form");
const terminal = new Set(["finished", "failed", "cancelled"]);
const eventNames = ["accepted", "started", "cancel_requested", ...terminal];
const drafts = new Map();
const draftLimit = 64;
const history = new Map();

let language = localStorage.getItem("wavegen-language") === "zh-TW" ? "zh-TW" : "en";
let context;
let hostId;
let hostInvalid = false;
let mutationUncertain = false;
let mutationEpoch = 0;
let uncertainEpoch = null;
let models = [];
let discovered = [];
let scanJobId = null;
let scanResourcesLoaded = false;
let draftKey;
let active;
let pending = false;
let statusKey = "";
let errorKey = "";
let activeStream;
let shownJob = null;
let detailRequest = 0;
let syncing = false;
let syncRequested = false;
let syncRevision = 0;
let contextUncertain = false;
const tabs = typeof BroadcastChannel === "function" ? new BroadcastChannel("wavegen-context") : null;

function t(key) {
  return (language === "zh-TW" ? zh : en)[key] ?? key;
}

function invalidateHost() {
  hostInvalid = true;
  mutationUncertain = false;
  uncertainEpoch = null;
  contextUncertain = true;
  ++syncRevision;
  syncing = false;
  syncRequested = false;
  activeStream?.source.close();
  activeStream = null;
  active = null;
  context = null;
  history.clear();
  drafts.clear();
  draftKey = null;
  shownJob = null;
  ++detailRequest;
  selectScan(null);
  $("resource").value = "";
  $("authorized").checked = false;
  $("detected-model").textContent = "—";
  $("result").textContent = "";
  $("result-panel").hidden = true;
  statusKey = "unknown";
  errorKey = "stale_host";
  renderReadback();
  renderHistory();
  renderStatus();
  updateButtons();
}

function uncertainMutation(epoch) {
  const error = new Error("mutation_outcome_unknown");
  error.ambiguous = true;
  error.epoch = epoch;
  return error;
}

async function api(path, body, epoch = mutationEpoch) {
  if (hostInvalid) throw new Error("stale_host");
  const mutation = body !== undefined;
  const headers = hostId ? { "X-Wavegen-Host": hostId } : {};
  const request = mutation ? {
    method: "POST", headers: { ...headers, "Content-Type": "application/json",
      "X-Wavegen-Mutation-Epoch": String(epoch) },
    body: JSON.stringify(body),
  } : { headers };
  let response, payload;
  try {
    response = await fetch(path, request);
    payload = await response.json();
  } catch (error) {
    if (mutation) throw uncertainMutation(epoch);
    throw error;
  }
  if (hostInvalid) throw new Error("stale_host");
  if (!response.ok) {
    const code = payload?.error?.code;
    if (code === "stale_host" || code === "invalid_session") {
      invalidateHost();
      throw new Error("stale_host");
    }
    if (mutation && (response.status >= 500 || !code)) throw uncertainMutation(epoch);
    const error = new Error(code ?? "requestFailed");
    error.status = response.status;
    throw error;
  }
  if (mutation) {
    const contextReply = path === "/api/context" || path === "/api/authorization";
    const valid = path === "/api/reconcile"
      ? payload?.host_id === hostId && Number.isSafeInteger(payload.mutation_epoch)
        && payload.mutation_epoch > epoch
      : contextReply
        ? payload?.host_id === hostId && Number.isInteger(payload.revision)
          && Number.isSafeInteger(payload.mutation_epoch)
        : typeof payload?.job_id === "string" && Number.isInteger(payload.revision)
        && ["queued", "running", "cancel_requested", ...terminal].includes(payload.status);
    if (!valid) throw uncertainMutation(epoch);
  }
  return payload;
}

function replaceOptions(element, choices, selected) {
  element.replaceChildren(...choices.map(([key, label]) => new Option(label, key)));
  if (choices.some(([key]) => key === selected)) element.value = selected;
}

function renderHistory() {
  $("history").replaceChildren(...Array.from(history.values(), (job) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.textContent = [job.action, job.mode, job.status].map(t).concat([
      job.model_id, job.channel ? "CH" + job.channel : null, job.created_at,
    ].filter(Boolean)).join(" · ");
    button.addEventListener("click", () => showDetail(job.job_id).catch(showError));
    item.append(button);
    return item;
  }));
}

function renderStatus() {
  $("job-status").textContent = statusKey ? t(statusKey) : "";
  const message = en[errorKey] ? t(errorKey) : t("requestFailed") + " (" + errorKey + ")";
  $("error").textContent = errorKey ? message : "";
  $("error").hidden = !errorKey;
}

function showError(error) {
  errorKey = hostInvalid ? "stale_host" : error.message || "requestFailed";
  renderStatus();
}

function updateButtons() {
  const current = context;
  const locked = pending || syncing || contextUncertain || !!active || !current;
  const live = current?.mode === "live";
  const resourceDirty = $("resource").value.trim() !== current?.resource;
  for (const id of ["mode", "channel"]) $(id).disabled = locked;
  for (const id of ["backend", "expected-model", "resource", "scan"]) {
    $(id).disabled = locked || !live;
  }
  $("resources").disabled = locked || !live || !discovered.length;
  $("planning-model").disabled = locked || live;
  $("authorized").disabled = locked || !live || !current?.resource || resourceDirty;
  $("identify").disabled = locked || !live || !$("resource").value.trim();
  $("clear-resource").disabled = locked || !live || (!current?.resource && !$("resource").value.trim());
  $("read-status").disabled = locked || current?.mode === "dry-run"
    || (live && (resourceDirty || !current?.detected_model));
  $("apply").disabled = locked || (live && (resourceDirty || !current?.detected_model || !current?.authorized));
  for (const field of sine.querySelectorAll("input, select")) field.disabled = locked;
  $("cancel").hidden = !active?.cancellable;
  $("cancel").disabled = pending || syncing || contextUncertain || hostInvalid;
}

function renderReadback() {
  const rows = Object.entries(context?.readback ?? {}).filter(([key]) => key.endsWith(":basic"));
  const changing = active && active.mode !== "dry-run" && active.action !== "scan";
  $("readback").replaceChildren(...rows.map(([key, entry]) => {
    const row = document.createElement("li");
    const data = entry.data;
    const channel = "CH" + key.split(":")[0];
    const state = data
      ? [data.function, data.frequency_hz === null ? null : data.frequency_hz + " Hz",
        t("output") + " " + t(data.output_state)].filter(Boolean).join(" · ")
      : t("unknown");
    row.textContent = channel + " · " + state + ((entry.state === "stale" || contextUncertain || syncing || pending || changing) && data ? " · " + t("stale") : "");
    return row;
  }));
}

function renderModelOptions() {
  const choices = models.map((model) => [model.model_id, model.display_name]);
  replaceOptions($("planning-model"), choices, context?.planning_model);
  replaceOptions($("expected-model"), [["", t("auto")], ...choices], context?.expected_model ?? "");
  renderResourceOptions();
}

function renderResourceOptions() {
  const selected = $("resources").value;
  replaceOptions($("resources"), [["", t("selectResource")], ...discovered.map((entry) => [
    entry.resource, entry.model ? entry.resource + " · " + entry.model : entry.resource,
  ])], selected);
}

function isCurrentScan(job, selection = context) {
  return selection?.mode === "live" && job?.action === "scan"
    && job.context_revision === selection.revision;
}

function selectScan(job) {
  const jobId = job?.job_id ?? null;
  if (scanJobId === jobId) return;
  scanJobId = jobId;
  scanResourcesLoaded = false;
  discovered = [];
  renderResourceOptions();
  updateButtons();
}

function restoreScanResources(job) {
  if (!isCurrentScan(job) || job.job_id !== scanJobId || job.status !== "finished"
    || !Array.isArray(job.scan_resources)) return;
  scanResourcesLoaded = true;
  discovered = job.scan_resources;
  renderResourceOptions();
  updateButtons();
}

function renderPreferences() {
  document.documentElement.lang = language;
  document.documentElement.dataset.theme = $("theme").value;
  for (const item of document.querySelectorAll("[data-text]")) item.textContent = t(item.dataset.text);
  for (const item of document.querySelectorAll("[data-label]")) item.setAttribute("aria-label", t(item.dataset.label));
  renderModelOptions();
  renderReadback();
  renderHistory();
  renderStatus();
}

function renderContext(next) {
  const previous = context;
  context = next;
  mutationEpoch = Math.max(mutationEpoch, next.mutation_epoch ?? 0);
  if (previous && (previous.revision !== next.revision || previous.backend !== next.backend
    || previous.mode !== next.mode)) selectScan(null);
  $("mode").value = next.mode;
  $("backend").value = next.backend;
  $("resource").value = next.resource;
  $("detected-model").textContent = models.find((item) => item.model_id === next.detected_model)?.display_name ?? "—";
  $("authorized").checked = next.authorized;
  renderModelOptions();
  const modelId = next.mode === "live" ? next.detected_model : next.planning_model;
  const channels = models.find((item) => item.model_id === modelId)?.capabilities.channel_count ?? 1;
  replaceOptions($("channel"), Array.from({ length: channels }, (_, i) => [String(i + 1), "CH" + (i + 1)]), $("channel").value);
  restoreDraft();
  renderReadback();
  updateButtons();
}

function restoreDraft() {
  if (!context) return;
  const { mode, backend, resource, expected_model, planning_model, detected_model } = context;
  const selection = mode === "live" ? [backend, resource, expected_model, detected_model] : [planning_model];
  const key = JSON.stringify([mode, ...selection, $("channel").value]);
  if (key === draftKey) return;
  draftKey = key;
  const saved = drafts.get(key);
  if (saved) {
    drafts.delete(key);
    drafts.set(key, saved);
  }
  for (const input of sine.querySelectorAll("input[name], select[name=load]")) {
    input.value = saved?.[input.name] ?? (input.name === "load" ? "50" : input.defaultValue);
  }
}

function rememberJob(job) {
  const previous = history.get(job.job_id);
  if (previous && terminal.has(previous.status)
    && (!terminal.has(job.status) || previous.revision > job.revision)) return;
  const { scan_resources: _selection, ...safeJob } = job;
  const entry = { ...previous, ...safeJob };
  const records = previous
    ? [...history].map(([id, item]) => [id, id === job.job_id ? entry : item])
    : [[job.job_id, entry], ...history];
  records.sort((left, right) => (right[1].sequence ?? 0) - (left[1].sequence ?? 0));
  history.clear();
  for (const [id, item] of records.slice(0, 32)) history.set(id, item);
}

function notifyTabs() {
  tabs?.postMessage("changed");
}

function requestSync() {
  if (hostInvalid) return;
  syncRequested = true;
  if (!context) return;
  contextUncertain = true;
  renderReadback();
  updateButtons();
  if (!pending && !syncing) {
    syncRequested = false;
    refreshContext(null, mutationUncertain).catch(showError);
  }
}

function releaseUnavailableJob(subscription) {
  if (activeStream !== subscription || terminal.has(active?.status)) return false;
  subscription.source.close();
  activeStream = null;
  active = null;
  contextUncertain = true;
  statusKey = "unknown";
  errorKey = "job_not_found";
  renderStatus();
  return true;
}

async function refreshContext(skipScanDetail = null, observeOnly = false) {
  if (hostInvalid) return;
  const ticket = ++syncRevision;
  syncing = true;
  contextUncertain = true;
  renderReadback();
  updateButtons();
  try {
    if (uncertainEpoch !== null) {
      const fenced = await api("/api/reconcile", {}, uncertainEpoch);
      if (ticket !== syncRevision) return;
      mutationEpoch = Math.max(mutationEpoch, fenced.mutation_epoch);
      uncertainEpoch = null;
      notifyTabs();
    }
    const jobs = await api("/api/jobs");
    const next = await api("/api/context");
    if (ticket !== syncRevision) return;
    if (next.host_id !== hostId) {
      invalidateHost();
      return;
    }
    for (const job of [...jobs].reverse()) {
      if (terminal.has(job.status)) rememberJob(job);
    }
    const resourceDraft = context?.revision === next.revision ? $("resource").value : next.resource;
    renderContext(next);
    $("resource").value = resourceDraft;
    const latestScan = [next.active_job, ...jobs].find(job => isCurrentScan(job, next));
    selectScan(latestScan);
    if (next.active_job) watch(next.active_job, !observeOnly);
    const watched = activeStream;
    const observed = jobs.find(job => job.job_id === watched?.jobId);
    if (observed && terminal.has(observed.status)) {
      watched.receive(observed).catch(showError);
    } else if (watched && !next.active_job && !observed && !terminal.has(active?.status)) {
      // History is bounded, and the two snapshots can race a completion.
      // Confirm the missing record rather than inferring a terminal outcome.
      try {
        const detail = await api("/api/jobs/" + watched.jobId);
        if (ticket !== syncRevision) return;
        await watched.receive(detail, detail);
        if (ticket !== syncRevision) return;
      } catch (error) {
        if (ticket !== syncRevision) return;
        if (error.status !== 404) throw error;
        releaseUnavailableJob(watched);
      }
    }
    // A job may finish between the history and context responses.
    for (const job of jobs) {
      if (terminal.has(job.status) || job.job_id === next.active_job?.job_id
        || job.job_id === activeStream?.jobId || terminal.has(history.get(job.job_id)?.status)) continue;
      try {
        const detail = await api("/api/jobs/" + job.job_id);
        if (ticket !== syncRevision) return;
        if (terminal.has(detail.status)) {
          rememberJob(detail);
          restoreScanResources(detail);
        }
      } catch (error) {
        if (ticket !== syncRevision) return;
        if (error.status !== 404) {
          rememberJob({ ...job, status: "unknown" });
          showError(error);
        }
      }
    }
    // A peer or a reload may first observe a Scan that is already terminal.
    // Recover only its current detail, never a new discovery operation.
    if (latestScan?.status === "finished" && latestScan.job_id === scanJobId
      && !scanResourcesLoaded && activeStream?.jobId !== scanJobId) {
      if (scanJobId !== skipScanDetail) {
        try {
          const detail = await api("/api/jobs/" + latestScan.job_id);
          if (ticket !== syncRevision) return;
          rememberJob(detail);
          restoreScanResources(detail);
        } catch (error) {
          if (ticket !== syncRevision) return;
          if (latestScan.job_id === scanJobId) showError(error);
        }
      }
    }
    renderHistory();
    contextUncertain = false;
    mutationUncertain = false;
  } finally {
    if (ticket === syncRevision) {
      syncing = false;
      renderReadback();
      updateButtons();
      if (syncRequested && !pending) requestSync();
    }
  }
}

async function showDetail(jobId, supplied = null) {
  const request = ++detailRequest;
  const job = supplied ?? await api("/api/jobs/" + jobId);
  if (request !== detailRequest) return;
  shownJob = jobId;
  if (terminal.has(job.status)) {
    rememberJob(job);
    renderHistory();
    restoreScanResources(job);
  }
  const result = { ...job.result };
  if (job.created_at) {
    result.job = { job_id: job.job_id, mode: job.mode, model_id: job.model_id,
      channel: job.channel, context_revision: job.context_revision, status: job.status,
      created_at: job.created_at, completed_at: job.completed_at };
  }
  if (job.error) result.error = job.error;
  $("result").textContent = JSON.stringify(result, null, 2);
  $("result-panel").hidden = false;
  $("result-panel").open = true;
}

function watch(job, showResult = true) {
  if (isCurrentScan(job)) selectScan(job);
  const replacing = activeStream?.jobId === job.job_id;
  if (replacing) {
    showResult = showResult && activeStream.showResult;
    if (activeStream.source.readyState !== EventSource.CLOSED || terminal.has(active?.status)) {
      activeStream.receive(job).catch(showError);
      return;
    }
    // A CLOSED EventSource will never reconnect itself. watch() receives a
    // current host snapshot here, so reopen observation of the existing job.
    if (active?.job_id === job.job_id && active.revision > job.revision) job = active;
  }
  activeStream?.source.close();
  const source = new EventSource("/api/events?job_id=" + encodeURIComponent(job.job_id)
    + "&host=" + encodeURIComponent(hostId));
  const subscription = { jobId: job.job_id, source, showResult };
  const selectedDetail = shownJob;
  const selectedDetailRequest = detailRequest;
  activeStream = subscription;
  let revision = 0;
  let disconnected = false;

  async function receive(next, detail = null) {
    if (activeStream !== subscription || next.job_id !== subscription.jobId
      || next.revision <= revision) return;
    revision = next.revision;
    active = next;
    statusKey = next.status;
    renderStatus();
    renderReadback();
    updateButtons();
    if (!terminal.has(next.status)) return;

    source.close();
    rememberJob(next);
    renderHistory();
    notifyTabs();
    try {
      let complete = detail;
      if (!complete) {
        try {
          complete = await api("/api/jobs/" + next.job_id);
        } catch (error) {
          // Retry only the existing detail, never the instrument operation.
          if (error.status === 404) throw error;
          complete = await api("/api/jobs/" + next.job_id);
        }
      }
      rememberJob(complete);
      renderHistory();
      if (activeStream !== subscription) return;
      if (showResult && shownJob === selectedDetail && detailRequest === selectedDetailRequest) {
        await showDetail(complete.job_id, complete);
      }
      restoreScanResources(complete);
      if (complete.error) errorKey = complete.error.code;
      else if (complete.result?.refresh?.ok === false) errorKey = "refreshFailed";
      else if (complete.action === "read-status" && complete.result?.ok === false) errorKey = "readbackPartial";
    } catch (error) {
      if (activeStream === subscription) showError(error);
    } finally {
      if (activeStream === subscription) {
        active = null;
        activeStream = null;
        renderStatus();
        // Do not immediately repeat an exhausted terminal detail retry.
        await refreshContext(next.action === "scan" ? next.job_id : null);
      }
    }
  }

  subscription.receive = receive;
  for (const name of eventNames) {
    source.addEventListener(name, (event) => receive(JSON.parse(event.data)).catch(showError));
  }
  source.onopen = () => {
    if (activeStream !== subscription) return;
    disconnected = false;
    if (active?.job_id === subscription.jobId) {
      statusKey = active.status;
      renderStatus();
    }
  };
  source.onerror = async () => {
    if (activeStream !== subscription || terminal.has(active?.status)
      || (disconnected && source.readyState !== EventSource.CLOSED)) return;
    disconnected = true;
    statusKey = "reconnecting";
    renderStatus();
    try {
      const detail = await api("/api/jobs/" + job.job_id);
      await receive(detail, detail);
    } catch (error) {
      if (error.status === 404 && releaseUnavailableJob(subscription)) {
        refreshContext().catch(showError);
      }
      // Native EventSource reconnects unless permanently CLOSED.
    }
    // Permit one automatic reconciliation for the original subscription.
    // A failed replacement waits for focus/peer recovery instead of looping.
    if (!replacing && activeStream === subscription && source.readyState === EventSource.CLOSED
      && !terminal.has(active?.status)) requestSync();
  };
  receive(job).catch(showError);
}

async function perform(operation) {
  if (pending || syncing || contextUncertain || hostInvalid) return;
  pending = true;
  errorKey = "";
  renderStatus();
  renderReadback();
  updateButtons();
  try {
    await operation();
  } catch (error) {
    showError(error);
    if (hostInvalid) return;
    if (error.ambiguous) {
      mutationUncertain = true;
      uncertainEpoch = error.epoch;
      contextUncertain = true;
      statusKey = "unknown";
      renderStatus();
      renderReadback();
      notifyTabs();
      // A POST may have committed even without a response. Observe, never replay.
      syncRequested = false;
      await refreshContext(null, true).catch(() => {
        contextUncertain = true;
      });
    } else if (error.status === 409) await refreshContext().catch(showError);
    else if (context) renderContext(context);
  } finally {
    pending = false;
    renderReadback();
    updateButtons();
    if (syncRequested && !syncing) requestSync();
  }
}

async function changeSelection(resource = context.resource) {
  const next = await api("/api/context", {
    revision: context.revision, resource, mode: $("mode").value, backend: $("backend").value,
    expected_model: $("expected-model").value || null, planning_model: $("planning-model").value,
  });
  renderContext(next);
  notifyTabs();
}

async function startJob(action, args) {
  const data = { revision: context.revision, action, ...(args ? { arguments: args } : {}) };
  watch(await api("/api/jobs", data));
  notifyTabs();
}

$("theme").value = localStorage.getItem("wavegen-theme") ?? "system";
if (!$("theme").value) $("theme").value = "system";
$("language").value = language;
$("theme").addEventListener("change", () => {
  localStorage.setItem("wavegen-theme", $("theme").value);
  renderPreferences();
});
$("language").addEventListener("change", () => {
  language = $("language").value;
  localStorage.setItem("wavegen-language", language);
  renderPreferences();
});
$("device-options").addEventListener("click", () => {
  $("options").hidden = !$("options").hidden;
  $("device-options").setAttribute("aria-expanded", String(!$("options").hidden));
});
$("resource").addEventListener("input", updateButtons);
$("resource").addEventListener("change", updateButtons);

for (const id of ["mode", "backend", "expected-model", "planning-model"]) {
  $(id).addEventListener("change", () => perform(async () => {
    const previous = context;
    await changeSelection();
    if (context.mode === "simulate" && (previous.mode !== "simulate"
      || previous.planning_model !== context.planning_model)) await startJob("read-status");
  }));
}

$("authorized").addEventListener("change", () => perform(async () => {
  const next = await api("/api/authorization", { revision: context.revision, authorized: $("authorized").checked });
  renderContext(next);
  notifyTabs();
}));
$("clear-resource").addEventListener("click", () => perform(async () => {
  await changeSelection("");
  $("resources").value = "";
}));
$("device-form").addEventListener("submit", (event) => {
  event.preventDefault();
  perform(async () => {
    await changeSelection($("resource").value);
    if (context.resource) await startJob("identify");
  });
});
$("resources").addEventListener("change", () => {
  if ($("resources").value) perform(async () => {
    await changeSelection($("resources").value);
    await startJob("identify");
  });
});
for (const action of ["scan", "read-status"]) {
  $(action).addEventListener("click", () => perform(() => startJob(action)));
}
sine.addEventListener("input", () => {
  if (!draftKey) return;
  drafts.delete(draftKey);
  drafts.set(draftKey, Object.fromEntries(
    Array.from(sine.querySelectorAll("input[name], select[name=load]"), (field) => [field.name, field.value])
  ));
  if (drafts.size > draftLimit) drafts.delete(drafts.keys().next().value);
});
$("channel").addEventListener("change", restoreDraft);
sine.addEventListener("submit", (event) => {
  event.preventDefault();
  const args = Object.fromEntries(Array.from(new FormData(sine), ([key, value]) => [
    key, value === "high-z" ? value : Number(value),
  ]));
  perform(() => startJob("configure-sine", args));
});
$("cancel").addEventListener("click", () => perform(async () => {
  const subscription = activeStream;
  const next = await api("/api/jobs/" + active.job_id + "/cancel", {});
  if (activeStream === subscription) await subscription?.receive(next);
  notifyTabs();
}));

function openInfo(kind) {
  $("info-title").textContent = t(kind);
  $("info-content").replaceChildren();
  if (kind === "supported") {
    const list = document.createElement("ul");
    for (const model of models) {
      const item = document.createElement("li");
      item.textContent = model.display_name + " · " + model.capabilities.channel_count
        + " CH · " + t(model.product_live ? "liveSupported" : "planningOnly");
      list.append(item);
    }
    $("info-content").append(list);
  } else {
    const content = document.createElement("p");
    content.textContent = t("helpText");
    $("info-content").append(content);
  }
  $("info").showModal();
}
for (const kind of ["help", "supported"]) $(kind).addEventListener("click", () => openInfo(kind));

renderPreferences();
updateButtons();
tabs?.addEventListener("message", requestSync);
window.addEventListener("focus", requestSync);
api("/api/health")
  .then(async (health) => {
    hostId = health.host_id;
    mutationEpoch = health.mutation_epoch ?? 0;
    if (!hostId) throw new Error("stale_host");
    $("version").textContent = health.version;
    models = await api("/api/models");
    await refreshContext();
  })
  .catch(showError);

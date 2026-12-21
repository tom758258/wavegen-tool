import {SettingsEditor} from "./editor.js";
import {WavegenPreview} from "./preview.js";
import {WorkflowEditor} from "./workflows.js";
import {en, zh, groupLabels, workspacePurposes, localizedEntry, translate, translatedText} from "./i18n.js";
import {classifyResult, displayValue, engineeringValue, loadLabel, numericUnit, voltageUnit} from "./presentation.js";
import {operatorField, presentationGroups, presentationHidden, valueLabel, waveformEntry, waveformLabel} from "./presentation.js";

const themes = ["system", "light", "dark"];
const languages = ["en", "zh-TW"];

function readLocalAppearance(name) {
  try { return localStorage.getItem(`wavegen-${name}`); } catch (_) { return null; }
}

function parseDesktopAppearance(stored, choices) {
  if (!stored) return null;
  const [value, timestamp = "0", extra] = stored.split(":");
  const savedAt = Number(timestamp);
  if (!choices.includes(value) || extra !== undefined || !/^\d+$/.test(timestamp)
      || !Number.isSafeInteger(savedAt)) return null;
  return { value, savedAt };
}

function readDesktopAppearance(name, choices) {
  const local = parseDesktopAppearance(readLocalAppearance(name), choices);
  try {
    // The host-wide cookie works across ports. A newer local value can survive a failed cookie write.
    const prefix = `wavegen-tool.webui.${name}=`;
    const entry = document.cookie.split(";").map(cookie => cookie.trim())
      .find(cookie => cookie.startsWith(prefix));
    const cookie = parseDesktopAppearance(entry?.slice(prefix.length), choices);
    if (cookie && (!local || cookie.savedAt >= local.savedAt)) return cookie;
  } catch (_) {}
  return local;
}

function readAppearancePreference(name, choices) {
  if (window.wavegenDesktop === true) {
    return readDesktopAppearance(name, choices)?.value ?? choices[0];
  }
  const local = readLocalAppearance(name);
  return choices.includes(local) ? local : choices[0];
}

function saveAppearancePreference(name, value, choices) {
  const desktop = window.wavegenDesktop === true;
  let stored = value;
  if (desktop) {
    const previous = readDesktopAppearance(name, choices)?.savedAt ?? 0;
    stored = `${value}:${Math.max(Date.now(), previous + 1)}`;
  }
  try { localStorage.setItem(`wavegen-${name}`, stored); } catch (_) {}
  if (desktop) {
    try {
      document.cookie = `wavegen-tool.webui.${name}=${stored}; Path=/; Max-Age=31536000; SameSite=Strict`;
    } catch (_) {}
  }
}

// These are UI entry mappings, not a second model or policy registry.
const dualAndArbitraryKeys = new Set(["frequency-coupling", "voltage-coupling", "tracking", "combine",
  "group-output", "dual-channel-status", "phase-sync", "arbitrary-waveform", "arbitrary-memory", "native-sequence"]);
const dualAndArbitraryActions = new Set(["configure-frequency-coupling", "update-coupled-frequency",
  "configure-voltage-coupling", "update-coupled-voltage", "configure-tracking", "configure-tracked-waveform",
  "configure-combine", "phase-sync", "upload-arbitrary", "configure-arbitrary",
  "list-arbitrary-memory", "clear-arbitrary-memory", "configure-arbitrary-sequence"]);
const arbitraryActions = new Set(["upload-arbitrary", "configure-arbitrary",
  "list-arbitrary-memory", "clear-arbitrary-memory", "configure-arbitrary-sequence"]);
const builtinWaveformNames = ["CARDIAC", "EXP_RISE", "EXP_FALL", "GAUSSIAN", "HAVERSINE",
  "LORENTZ", "D_LORENTZ", "NEG_RAMP", "SINC"];
const carrierActions = ["sine", "square", "ramp", "triangle"].map(x => "configure-" + x);
const waveActions = [...carrierActions, "configure-pulse", "configure-dc", "configure-noise", "configure-prbs"];
const editorCategories = [
  ["system", "System", "系統", [
    ["information", "System Information", "系統資訊", ["system-information-snapshot"], "offline"],
    ["diagnostics", "Diagnostics", "診斷", ["read-errors"], "diagnostics"],
  ]],
  ["channel-status", "Channel Status", "通道狀態", [
    ["status", "Channel Status", "通道狀態", ["status"], "read"],
    ["readback-advanced", "Advanced Mode Readback", "進階模式讀回", ["readback-advanced"], "read"],
  ]],
  ["waveform", "Waveform", "波形", [
    ["sine", "Sine", "正弦波", ["configure-sine"], "sine"],
    ["square", "Square", "方波", ["configure-square"]],
    ["ramp", "Ramp", "斜坡波", ["configure-ramp"]],
    ["triangle", "Triangle", "三角波", ["configure-triangle"]],
    ["pulse", "Pulse", "脈衝波", ["configure-pulse"]],
    ["dc", "DC", "直流", ["configure-dc"]],
    ["noise", "Noise", "雜訊", ["configure-noise"]],
    ["prbs", "PRBS", "PRBS", ["configure-prbs"]],
  ]],
  ["modulation", "Modulation", "調變", [
    ["am", "AM", "AM", waveActions, null, null, "am"],
    ["fm", "FM", "FM", waveActions, null, null, "fm"],
    ["pm", "PM", "PM", waveActions, null, null, "pm"],
    ["fsk", "FSK", "FSK", waveActions, null, null, "fsk"],
    ["bpsk", "BPSK", "BPSK", waveActions, null, null, "bpsk"],
    ["pwm", "PWM", "PWM", waveActions, null, null, "pwm"],
    ["sum", "Sum", "訊號相加", waveActions, null, null, "sum"],
  ]],
  ["burst", "Burst", "突發", [
    ["counted", "Counted", "計數突發", waveActions, null, null, "burst"],
    ["gated", "Gated", "閘控突發", waveActions, null, null, "burst"],
  ]],
  ["sweep", "Sweep", "掃頻", [
    ["frequency-sweep", "Frequency Sweep", "頻率掃頻", carrierActions.map(x => x + "-sweep")],
    ["list-sweep", "List Sweep", "清單掃頻", carrierActions.map(x => x + "-list-sweep")],
  ]],
  ["output", "Output", "輸出", [
    ["output", "Output Control", "輸出控制", ["output"], "output"],
    ["output-setup", "Output Setup", "輸出設定", ["configure-output"]],
  ]],
  ["trigger-sync", "Trigger & Sync", "觸發與同步", [
    ["trigger", "Bus Trigger", "軟體觸發（Bus）", ["trigger"], "trigger"],
    ["sync-output", "Sync Output", "同步輸出", ["configure-sync", "sync-output", "readback-sync"]],
    ["phase-sync", "Phase Sync", "相位同步", ["phase-sync"]],
  ]],
  ["arbitrary", "Arbitrary", "任意波形", [
    ["arbitrary-waveform", "Arbitrary Waveform", "任意波形", ["upload-arbitrary", "configure-arbitrary"]],
    ["arbitrary-memory", "Arbitrary Memory", "任意波形記憶體", ["list-arbitrary-memory", "clear-arbitrary-memory"]],
    ["native-sequence", "Native Arbitrary Sequence", "原生任意波形序列", ["configure-arbitrary-sequence"]],
  ]],
  ["dual-channel", "Dual Channel", "雙通道", [
    ["group-output", "Group Output", "群組輸出", ["output"]],
    ["dual-channel-status", "Dual Channel Status", "雙通道狀態", ["dual-channel-status"], "dual"],
    ["frequency-coupling", "Frequency Coupling", "頻率耦合", ["configure-frequency-coupling", "update-coupled-frequency"]],
    ["voltage-coupling", "Voltage Coupling", "電壓耦合", ["configure-voltage-coupling", "update-coupled-voltage"]],
    ["tracking", "Tracking", "追蹤", ["configure-tracking", "configure-tracked-waveform"]],
    ["combine", "Combine", "合併", ["configure-combine"]],
  ]],
  ["workflows", "Workflows", "工作流程", [
    ["quick-output-preset", "Quick Output Preset", "快速輸出預設", ["apply-quick-output-preset"]],
    ["timed-output", "Timed Output", "定時輸出", ["run-timed-output"]],
    ["output-cycle", "Output Cycle", "輸出循環", ["run-output-cycle"]],
    ["amplitude-ramp", "Amplitude Ramp", "振幅漸變", ["run-amplitude-ramp"]],
    ["frequency-step", "Frequency Step", "頻率階梯", ["run-frequency-step"]],
    ["waveform-sequence", "Waveform Sequence", "波形序列", ["run-waveform-sequence"]],
    ["software-sequence", "Software Sequence", "自訂軟體序列", ["run-software-sequence"]],
  ]],
].map(([id, label, translated, items]) => ({
  id, label, translated,
  entries: items.map(([key, title, titleZh, actions, editor, group, advanced]) => ({
    key, title, titleZh, actions,
    editor: editor ?? (id === "workflows" ? "workflow" : dualAndArbitraryKeys.has(key) ? "stage4" : SettingsEditor.isEditor({key, category: id}) ? "settings" : undefined),
    group, advanced, category: id,
  })),
}));
// Preserve the concrete entries for payloads, history and Software Sequence.
const commandEntries = editorCategories.flatMap(category => category.entries);
const modeCategories = ["waveform", "modulation", "burst", "sweep"];
const operatingEntry = {
  key: "operating-mode", title: "Waveform Setup", titleZh: "波形設定",
  category: "operating-mode", editor: "settings", actions: waveActions,
};
const categories = editorCategories.filter(category => !modeCategories.includes(category.id))
  .map(category => category.id === "channel-status"
    ? {...category, entries: category.entries.filter(entry => entry.key !== "readback-advanced")}
    : category.id === "trigger-sync" ? {...category, label: "Sync", translated: "同步",
      entries: category.entries.filter(entry => entry.key !== "trigger")} : category);
categories.push({id: "operating-mode", label: "Waveform Setup", translated: "波形設定", entries: [operatingEntry]});
const categoryOrder = ["output","operating-mode","channel-status","trigger-sync","dual-channel","arbitrary","system","workflows"];
categories.sort((a,b)=>categoryOrder.indexOf(a.id)-categoryOrder.indexOf(b.id));
const commandByKey = new Map(commandEntries.map(entry => [entry.key, entry]));
const editorConfigureActions = new Set(commandEntries.filter(SettingsEditor.isEditor)
  .flatMap(entry => entry.actions.filter(action => action.startsWith("configure-"))));
const $ = (id) => document.getElementById(id);
const sine = $("sine-form");
const terminal = new Set(["finished", "failed", "cancelled"]);
const eventNames = ["accepted", "started", "cancel_requested", ...terminal];
const drafts = new Map();
const draftLimit = 64;
const history = new Map();
const historyDetailPending = new Map();
let selectedCategory = "operating-mode";
let selectedCommand = "sine";
const operatingChoices = new Map();
const collapsedGroups = new Set();
let channelButtons = [];
let channelSwitches = [];
let workspaceSwitches = [];
const expandedStateMenus = new Map();
let latestRequest = 0;
let latestPending = null;

let language = readAppearancePreference("language", languages);
let context;
let initialized = false;
let hostId;
let hostInvalid = false;
let mutationUncertain = false;
let mutationEpoch = 0;
let uncertainEpoch = null;
let models = [];
let discovered = [];
let scanJobId = null;
let scanResourcesLoaded = false;
let supportBackend = "system";
let draftKey;
let editorDraft;
let editorCarrier;
const editorCarriers = new Map();
let editorControls = [];
let editorTriggerButton = null;
let editorListButtons = [];
let activeWorkspaceDraft = null;
let workspaceControls = [];
let workspaceButtons = [];
let previewGeometry = null;
let secondaryPreviewGeometry = null;
let active;
let pending = false;
let statusKey = "";
let errorKey = "";
let errorReasonKey = "";
let activeStream;
let shownJob = null;
let shownDetailSummary = null;
let copyStatusKey = "";
let detailRequest = 0;
let syncing = false;
let syncRequested = false;
let syncRevision = 0;
let contextUncertain = false;
const tabs = typeof BroadcastChannel === "function" ? new BroadcastChannel("wavegen-context") : null;
function workspaceContains(target) {
  return $("workspace-info").contains(target) || $("workspace-extra-actions").contains(target)
    || $("workspace-read-actions").contains(target) || $("latest-result").contains(target)
    || $("operating-fields").contains(target)
    || $("editor-fields").contains(target) || target === $("editor-carrier") || target === $("max-reads");
}
function focusVisible(id) {
  const target = $(id);
  if (!target || target.disabled || target.hidden || (target.getClientRects && !target.getClientRects().length)) return;
  target.focus?.({preventScroll:true});
  target.scrollIntoView?.({block:"nearest",inline:"nearest"});
  // Nearest scrolling can leave an otherwise visible target underneath the
  // sticky page header, especially after moving to an earlier sequence step.
  const header=$("page-header");
  if (header?.getBoundingClientRect && target.getBoundingClientRect && !header.contains(target)) {
    const top=header.getBoundingClientRect().bottom+8;
    const rect=target.getBoundingClientRect();
    if (rect.top<top) window.scrollBy?.({top:rect.top-top,behavior:"instant"});
  }
}
const workflowEditor = WorkflowEditor.create({
  headerActions:()=> $("workspace-extra-actions"), reviewPanel:()=> $("workflow-review-result"), fieldHelp:editorFieldHelp, actionLabel:historyLabel,
  engineeringValue,
  language:()=>language, channel:()=>Number($("channel").value||1),
  model:currentModel, context:()=>context, lock:lockReason, t, localized, confirmedOutputState,
  workflowRelationshipReason, operationPrecondition,
  reason:()=>entryReason(commandByKey.get(selectedCommand)), liveResourceReason,
  entries:()=>commandEntries, entry:key=>commandByKey.get(key),
  categoryLabel:id=>localized(editorCategories.find(item=>item.id===id)),
  scope:(entry,software)=>{const scope=draftScope(entry);if(software)scope[scope.length-2]=null;return scope;},
  drafts, rememberDraft, options:replaceOptions, api, perform, start:startJob,
  preventWheel:preventNumericWheel,
  observedWaveform:channel=>{
    const sources=context?.readback??{};
    const candidates=["waveform","basic"].map(kind=>{
      const key=channel+":"+kind, source=sources[key];
      return sourceCurrent(source,key)?waveformEntry(source.data):null;
    });
    if(sourceCurrent(sources.topology,"topology"))
      candidates.push(waveformEntry(sources.topology.data.channel_status?.[String(channel)]));
    const known=[...new Set(candidates.filter(Boolean))];
    return known.length===1?localized(commandByKey.get(known[0])):null;
  },
  redraw:focus=>{renderWorkspace();updateButtons();if(focus)focusVisible(focus);},
  workspaceFocused:()=> workspaceContains(document.activeElement),
  redrawRejected:wasFocused=>{
    if(hostInvalid)return;
    const focused=document.activeElement;
    // Disabling the initiating button may already have moved focus to body.
    // Do not steal focus from another control while an HTTP request is pending.
    const restore=workspaceContains(focused) || (wasFocused && focused===document.body);
    renderWorkspace();
    updateButtons();
    if(restore && document.activeElement===document.body)focusWorkspace();
  },
  redrawFile:(input,hadFocus,targetId=input.id)=>{
    if(hostInvalid)return;
    const focused=document.activeElement;
    const restoreTarget=focused===input || (hadFocus && focused===document.body);
    const focusId=restoreTarget?targetId:workspaceContains(focused)?focused.id:null;
    renderWorkspace();
    updateButtons();
    if(focusId && !lockReason() && (document.activeElement===focused || document.activeElement===document.body)){
      const target=document.getElementById(focusId);
      if(target && !target.disabled && workspaceContains(target))target.focus({preventScroll:true});
      else if(document.activeElement===document.body)focusWorkspace();
    }
  },
});

function t(key) {
  return translate(language, key);
}

function localText(enText, zhText) {
  return translatedText(language, enText, zhText);
}

function invalidateHost() {
  ++latestRequest;
  latestPending = null;
  $("latest-result").textContent = "—";
  hostInvalid = true;
  delete document.documentElement.dataset.wavegenReadyHost;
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
  historyDetailPending.clear();
  drafts.clear();
  draftKey = null;
  editorDraft = null;
  editorCarriers.clear();
  operatingChoices.clear();
  shownJob = null;
  shownDetailSummary = null;
  copyStatusKey = "";
  ++detailRequest;
  selectScan(null);
  $("resource").value = "";
  $("authorized").checked = false;
  $("detected-model").textContent = "—";
  $("result").textContent = "";
  renderDetailSummary();
  $("result-panel").hidden = true;
  statusKey = "unknown";
  errorKey = "stale_host";
  errorReasonKey = "";
  renderReadback();
  renderHistory();
  renderStatus();
  renderWorkbench();
  updateButtons();
}

function uncertainMutation(epoch) {
  const error = new Error("mutation_outcome_unknown");
  error.ambiguous = true;
  error.epoch = epoch;
  return error;
}

// Bound the complete local reply, including body decoding. Abandoning a
// POST reply does not prove that the server did not admit the operation.
async function boundedReply(path, request, timeoutMs) {
  const controller = new window.AbortController();
  let timeout;
  try {
    return await Promise.race([
      (async () => {
        const response = await fetch(path, {...request, signal: controller.signal});
        const payload = await response.json();
        return {response, payload};
      })(),
      new Promise((_, reject) => {
        timeout = window.setTimeout(() => {
          controller.abort();
          reject(new Error("requestFailed"));
        }, timeoutMs);
      }),
    ]);
  } finally {
    window.clearTimeout(timeout);
  }
}

async function api(path, body, epoch = mutationEpoch) {
  if (hostInvalid) throw new Error("stale_host");
  const mutation = body !== undefined;
  const headers = hostId ? { "X-Wavegen-Host": hostId } : {};
  const fileInput = path.startsWith("/api/arbitrary/files/");
  const request = mutation ? {
    method: "POST", headers: { ...headers, "Content-Type": fileInput ? "application/octet-stream" : "application/json",
      "X-Wavegen-Mutation-Epoch": String(epoch) },
    body: fileInput ? body : JSON.stringify(body),
  } : { headers };
  let response, payload;
  try {
    // Admission replies are short; CSV inspection and offline workflow
    // planning can legitimately take longer. Neither deadline cancels an
    // admitted job or authorizes replay. The existing epoch fence reconciles
    // an ambiguous POST before another action is allowed.
    const timeoutMs = !mutation ? 2000
      : fileInput || path === "/api/workflows/review" || path === "/api/workflows/import"
        ? 120000 : 15000;
    ({response, payload} = await boundedReply(path, request, timeoutMs));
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
    error.details = payload?.error?.details;
    error.reason = payload?.error?.reason;
    throw error;
  }
  if (mutation) {
    const contextReply = path === "/api/context" || path === "/api/authorization" || path === "/api/arbitrary/discard" || path.startsWith("/api/workflows/");
    const valid = fileInput
      ? (path.includes("/sequence/") ? payload?.document && typeof payload.document === "object"
        : typeof payload?.file_token === "string" && Number.isInteger(payload?.inspection?.sample_count))
      : path === "/api/reconcile"
      ? payload?.host_id === hostId && Number.isSafeInteger(payload.mutation_epoch)
        && payload.mutation_epoch > epoch
      : contextReply
        ? payload?.host_id === hostId && Number.isInteger(payload.revision)
          && Number.isSafeInteger(payload.mutation_epoch)
          && (path !== "/api/workflows/review" || typeof payload.review?.execution_units === "number")
          && (path !== "/api/workflows/import" || payload.document != null)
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

function historyLabel(value) {
  const job = typeof value === "string" ? {action:value} : value;
  const action = job?.action;
  if (typeof action !== "string") return "—";
  const labels = {
    "read-settings":["Read settings","讀取設定"], "readback-waveform":["Waveform readback","波形讀回"],
    "readback-output":["Output settings readback","輸出設定讀回"], "configure-sync":["Configure Sync","同步設定"],
    "readback-sync":["Sync readback","同步讀回"], "configure-output":["Configure output","輸出設定"],
    "wait":["Wait","等待"], "update-sine-amplitude":["Update sine amplitude","更新正弦波振幅"],
    "run-sine-list-sweep-once":["Run sine list sweep once","執行一次正弦波清單掃頻"]
  };
  if (action === "output" && (job.variant === "all" || job.channel === "all")) return localText("Group output","群組輸出");
  if (Object.hasOwn(labels,action)) return localText(...labels[action]);
  const variant = job.variant && commandByKey.get(job.variant);
  if (variant && action.startsWith("configure-")) {
    const carrier = commandByKey.get(action.slice(10));
    if (carrier && ["modulation","burst"].includes(variant.category)) return localized(carrier)+" · "+localized(variant);
  }
  if (Object.hasOwn(en, action)) return t(action);
  const exact = commandByKey.get(action);
  if (exact) return localized(exact);
  for (const suffix of ["-list-sweep", "-sweep"]) {
    if (action.startsWith("configure-") && action.endsWith(suffix)) {
      const carrier = commandByKey.get(action.slice(10, -suffix.length));
      const mode = commandByKey.get(suffix === "-sweep" ? "frequency-sweep" : "list-sweep");
      if (carrier) return localized(carrier) + " · " + localized(mode);
    }
  }
  const direct = commandByKey.get(action.replace(/^configure-/, "").replace(/^run-/, ""));
  if (direct) return action.startsWith("configure-") ? localText("Configure ","設定")+localized(direct) : localized(direct);
  const entry = commandEntries.find(item => item.actions[0] === action && item.actions.length === 1);
  return entry ? localized(entry) : action;
}
function jobChannelLabel(job) {
  const affected = (job.affected_channels ?? []).filter(ch=>Number.isInteger(ch)&&ch>0);
  const all = [...new Set(affected)].map(ch=>"CH"+ch).join(" / ");
  if (Number.isInteger(job.channel) && job.channel > 0) {
    const selected = "CH"+job.channel;
    return affected.some(ch=>ch!==job.channel) ? selected+" · "+localText("Affected: ","影響：")+all : selected;
  }
  return all || (job.variant==="all" || job.channel==="all" ? localText("All channels","全部通道") : null);
}

function operatorErrorSummary(error) {
  const key = typeof error?.reason === "string" ? "reason_" + error.reason : "";
  const message = Object.hasOwn(en, key) ? t(key)
    : Object.hasOwn(en, error?.code) ? t(error.code) : t("requestFailed");
  return [message, error?.cleanup_failed ? t("historyCleanupFailed") : ""].filter(Boolean).join(" · ");
}

function historySummary(job) {
  if (job.error || job.status === "failed") {
    return job.error ? operatorErrorSummary(job.error) : t("latestUnavailable");
  }
  if (job.status !== "finished") return t(job.status);
  if (job.result?.refresh?.ok === false) return t("refreshFailed");
  if (["read-status", "read-settings"].includes(job.action) && job.result?.ok === false) return t("readbackPartial");
  if (job.mode === "dry-run" || resultKind(job) === "planned") return t("planned");
  const result = job.result;
  if (!result) return t("latestUnavailable");
  if (job.action === "scan" && Number.isInteger(result.resource_count))
    return t("historyResources") + ": " + result.resource_count;
  if (job.action === "read-errors") {
    if (result.limit_reached) return t("historyQueueLimit");
    if (result.has_errors === true) return t("historyQueueErrors");
    if (result.empty_confirmed === true) return t("historyQueueEmpty");
  }
  if (["output","sync-output"].includes(job.action) && ["on","off"].includes(result.output_state))
    return t("output") + ": " + t(result.output_state);
  return t(resultKind(job) || "finished");
}

function readJobDetail(id) {
  if (historyDetailPending.has(id)) return historyDetailPending.get(id);
  const request = api("/api/jobs/" + id).finally(() => {
    if (historyDetailPending.get(id) === request) historyDetailPending.delete(id);
  });
  historyDetailPending.set(id, request);
  return request;
}

function hydrateHistoryDetails(jobs, skipId) {
  // Only bounded retained terminal records from this observation. Details are
  // read-only; an unavailable detail must not lock controls or replay a job.
  for (const snapshot of jobs) {
    const id = snapshot.job_id, job = history.get(id);
    if (!job || !terminal.has(job.status) || id === skipId || id === activeStream?.jobId
        || job.status === "cancelled" || job.result || job.error) continue;
    readJobDetail(id).then(detail => {
      if (hostInvalid || !history.has(id) || detail?.job_id !== id || !terminal.has(detail.status)) return;
      rememberJob(detail);
      renderHistory();
    }, () => { /* Keep the row and its unavailable summary; a later observation or click can retry. */ });
  }
}

function renderHistory() {
  const focused = document.activeElement?.id;
  let restoreFocus;
  $("history").replaceChildren(...Array.from(history.values(), (job) => {
    const row = document.createElement("tr");
    const button = document.createElement("button");
    button.id = "history-" + job.job_id;
    if (button.id === focused) restoreFocus = button;
    button.textContent = historyLabel(job);
    button.title = historyLabel(job);
    button.className = "history-command";
    button.addEventListener("click", () => showDetail(job.job_id).catch(showError));
    const command = document.createElement("td");
    command.append(button);
    row.append(command);
    const stateCell = document.createElement("td");
    const state = document.createElement("span");
    state.className = "history-badge";
    state.dataset.status = job.status;
    state.textContent = t(job.status);
    stateCell.append(state);
    row.append(stateCell);
    for (const value of [t(job.mode), displayModel(job.model_id), jobChannelLabel(job), displayTime(job.created_at)]) {
      const cell = document.createElement("td");
      cell.textContent = value ?? "—";
      row.append(cell);
    }
    const summary = document.createElement("td");
    summary.className = "history-summary";
    summary.textContent = historySummary(job);
    row.append(summary);
    return row;
  }));
  restoreFocus?.focus?.({preventScroll: true});
}

function stateIndicator(id, state, tone, label = t(state)) {
  const node = $(id);
  node.textContent = label;
  node.dataset.state = state;
  node.className = "state-indicator state-" + tone;
}
function renderStatus() {
  const state = statusKey || "idle";
  stateIndicator("job-status", state, state === "failed" ? "error"
    : ["queued","running","cancel_requested","reconnecting","unknown"].includes(state) ? "warning"
    : state === "finished" ? "ok" : "idle");
  renderDeviceSummary();
  renderResourceOptions();
  const message = en[errorKey] ? t(errorKey) : t("requestFailed");
  const reason = Object.hasOwn(en, errorReasonKey) && errorReasonKey.startsWith("reason_")
    ? " " + t(errorReasonKey) : "";
  $("error").textContent = errorKey
    ? (errorReasonKey === "reason_product_live_feature" ? reason.trim() : message + reason) : "";
  $("error").hidden = !errorKey;
  const workflowProgress = $("workflow-progress");
  const isWorkflow = active && WorkflowEditor.actions.has(active.action);
  workflowProgress.hidden = !isWorkflow;
  const bar = $("workflow-progress-bar");
  bar.hidden = !isWorkflow;
  if (isWorkflow) {
    const progress = active.progress;
    if (Number.isFinite(progress?.execution_units) && progress.execution_units > 0 && Number.isFinite(progress.completed_step_executions)) {
      bar.max = progress.execution_units;
      bar.value = Math.min(bar.max, Math.max(0, progress.completed_step_executions));
    } else bar.removeAttribute?.("value");
    const parts = [t(active.status)];
    if (progress) {
      const phase={preflight:localText("Preflight","前置檢查"),execution:localText("Execution","執行"),cleanup:localText("Cleanup","清理")}[progress.phase]??progress.phase;
      const checkpoint={started:localText("Started","開始"),completed:localText("Completed","完成")}[progress.checkpoint]??progress.checkpoint;
      parts.push(localText("Phase","階段")+": "+phase, checkpoint);
      if (progress.current_loop != null) parts.push(localText("Loop","循環")+" "+progress.current_loop);
      if (progress.current_step != null) parts.push(localText("Step","步驟")+" "+progress.current_step);
      if (progress.current_action != null) parts.push(historyLabel(progress.current_action));
      parts.push(progress.completed_step_executions+" / "+progress.execution_units+" "+localText("execution units","執行單位"));
    } else parts.push(localText("Waiting for Core checkpoint","等待 Core 檢查點"));
    workflowProgress.textContent = parts.join(" · ");
  } else workflowProgress.textContent="";
  $("workspace-progress").hidden = !isWorkflow;
  const workspaceBar = $("workspace-progress-bar");
  if (isWorkflow) {
    $("workspace-progress-label").textContent = historyLabel(active) + " · " + workflowProgress.textContent;
    if (Number.isFinite(active.progress?.execution_units) && active.progress.execution_units > 0 && Number.isFinite(active.progress.completed_step_executions)) {
      workspaceBar.max = bar.max; workspaceBar.value = bar.value;
    } else workspaceBar.removeAttribute?.("value");
  } else $("workspace-progress-label").textContent = "";
}

function showError(error) {
  errorKey = hostInvalid ? "stale_host" : error.message || "requestFailed";
  errorReasonKey = !hostInvalid && typeof error.reason === "string" ? "reason_" + error.reason : "";
  renderStatus();
}

function currentModel() {
  const modelId = context?.mode === "live" ? context.detected_model : context?.planning_model;
  return models.find(item => item.model_id === modelId);
}

function localized(entry) {
  return localizedEntry(language, entry);
}

function entryReason(entry) {
  if (!entry) return "notImplemented";
  if (entry.key === "operating-mode") return currentModel() ? "" : "identify_required";
  if (entry.editor === "offline") return "";
  const model = currentModel();
  if (entry.category === "workflows") {
    if (!model) return "identify_required";
    if (context.mode === "live" && model.product_live === false) return "notAdmitted";
    return "";
  }
  if (entry.category === "dual-channel" && model && model.capabilities.channel_count !== 2) return "unsupportedModel";
  if (entry.category === "arbitrary" && model?.capabilities.max_arbitrary_sample_rate_hz === null) return "unsupportedModel";
  if (!model) return entry.editor ? "identify_required" : "notImplemented";
  const metadata = model.settings_metadata;
  let actions = entry.actions;
  if (entry.advanced && metadata?.advanced_modes_by_waveform) {
    actions = actions.filter(action =>
      metadata.advanced_modes_by_waveform[action.replace("configure-", "")]?.includes(entry.advanced));
    if (!actions.length) return "unsupportedModel";
  }
  if (metadata?.operations && !actions.some(action => metadata.operations[action])) {
    return "unsupportedModel";
  }
  if (context.mode === "live" && (model.product_live === false
      || (metadata?.operations && !actions.some(action =>
        ["admitted", "parameter_restricted"].includes(metadata.operations[action]?.product_live))))) {
    return "notAdmitted";
  }
  if (context.mode === "dry-run" && ["read", "output", "trigger", "diagnostics"].includes(entry.editor)) {
    return "unsupportedMode";
  }
  return entry.editor ? "" : "notImplemented";
}

function lockReason() {
  if (hostInvalid) return "stale_host";
  if (mutationUncertain) return "mutation_outcome_unknown";
  if (active?.status === "cancel_requested" || context?.availability === "stopping") return "stopping";
  if (!initialized || syncing || contextUncertain || !context) return "checkingContext";
  if (active) return "busy";
  if (pending) return "requestPending";
  return "";
}

function liveResourceReason() {
  return !context?.resource || $("resource").value.trim() !== context.resource
    ? "live_resource_required" : "";
}

function actionReason(action, channel = null, enabled = false) {
  const lock = lockReason();
  if (lock) return lock;
  const live = context.mode === "live";
  const model = currentModel();
  if (action === "identify") {
    return !live ? "live_resource_required" : liveResourceReason();
  }
  if (!model) return "identify_required";
  if (action === "system-information-snapshot") {
    if (context.mode === "dry-run") return "unsupportedMode";
    return live ? liveResourceReason() : "";
  }
  const group = action === "output" && channel === "all";
  const dualOrArbitrary = group || dualAndArbitraryActions.has(action);
  if (dualOrArbitrary) {
    if (arbitraryActions.has(action)) {
      if (model.capabilities.max_arbitrary_sample_rate_hz == null) return "unsupportedModel";
    } else if (action !== "phase-sync" && model.capabilities.channel_count !== 2) return "unsupportedModel";
    if (model.settings_metadata?.operations && !model.settings_metadata.operations[action]) return "unsupportedModel";
  }
  if (!group && channel !== null && (!Number.isInteger(channel) || channel < 1
      || channel > model.capabilities.channel_count)) return "unsupported_channel";
  if (live) {
    const resourceReason = liveResourceReason();
    if (resourceReason) return resourceReason;
    if (!context.detected_model || model.product_live === false) return "notAdmitted";
    const scope = model.settings_metadata?.operations?.[action]?.product_live;
    if (scope === "not_admitted") return "notAdmitted";
    const write = editorConfigureActions.has(action) || action === "trigger"
      || (dualOrArbitrary && action !== "list-arbitrary-memory" && !(group && !enabled))
      || (["output", "sync-output"].includes(action) && enabled);
    if (write && !context.authorized) return "live_write_not_authorized";
  }
  if (context.mode === "dry-run" && !dualOrArbitrary && !editorConfigureActions.has(action) && action !== "dual-channel-status") return "unsupportedMode";
  if (action === "dual-channel-status" && model.capabilities.channel_count !== 2) return "unsupportedModel";
  return "";
}

// Static draft limits apply in planning too. Use published model metadata for
// frequency and the joint voltage plan's load-independent absolute envelope.
function coupledDraftReason(action, args) {
  const range = currentModel()?.settings_metadata?.limits?.frequency_hz;
  const maximum = range?.[1];
  if (action === "update-coupled-frequency" &&
      (!isFiniteNumber(args.frequency_hz) || args.frequency_hz < (range?.[0] ?? 1e-6)
       || (isFiniteNumber(maximum) && args.frequency_hz > maximum))) return "coupledFrequencyRange";
  if (action === "configure-frequency-coupling" && args.state === "on" && args.mode === "offset" &&
      (!isFiniteNumber(args.offset_hz) || (isFiniteNumber(maximum) && Math.abs(args.offset_hz) > maximum)))
    return "coupledFrequencyOffsetRange";
  if (action === "update-coupled-voltage" &&
      (!isFiniteNumber(args.amplitude_vpp) || args.amplitude_vpp < .001 || args.amplitude_vpp > 20
       || !isFiniteNumber(args.offset_v) || Math.abs(args.offset_v) + args.amplitude_vpp / 2 > 10))
    return "coupledVoltageRange";
  return "";
}

// Presentation-only guards use current observations, not draft settings.
// Core remains authoritative and checks every submitted operation.
// A complete pair derives one joint mode: the 33512B reports it only on the
// reference channel (follower "off"), while a shared mode on both channels
// stays readable without identifying a reference. Mixed modes return null;
// incomplete or unknown observations return undefined. Core decides which
// readbacks a model admits.
function trackingModeFromReadbacks(values) {
  const modes = values.map(value =>
    ["inv","invert","inverted"].includes(value) ? "inv" : value);
  if (modes.length !== 2 || modes.some(value => !["off","on","inv"].includes(value)))
    return undefined;
  if (modes.every(value => value === "off")) return "off";
  const active = modes.filter(value => value !== "off");
  if (active.length === 1) return active[0];
  return modes[0] === modes[1] ? modes[0] : null;
}
function currentTopologyFacts() {
  const count = currentModel().capabilities.channel_count;
  const sources = context.readback ?? {};
  const observed = key => sourceCurrent(sources[key], key) ? sources[key].data : undefined;
  const topology = observed("topology");
  const channels = count === 2 ? [1,2] : [1];
  const states = channels.map(ch => topology?.channel_status?.[String(ch)]);
  const tracking = states.map(state => state?.tracking);
  const trackingMode = trackingModeFromReadbacks(tracking);
  const tracked = ["on","inv"].includes(trackingMode)
    || tracking.some(value => ["on","inv","invert","inverted"].includes(value));
  const trackingOff = trackingMode === "off";
  const trackingConfirmed = ["on","inv"].includes(trackingMode);
  const frequency = topology?.frequency_coupling?.enabled;
  const voltage = topology?.voltage_coupling;
  const combined = states.map(state => state?.combine_source);
  const hasCombine = combined.some(value => ["ch1","ch2"].includes(value));
  const carriers = channels.map((ch,i) => String(observed(ch+":basic")?.function ?? states[i]?.function ?? "").toUpperCase());
  const otherSources = channels.map(ch => observed(ch+":advanced")?.settings?.source);
  const receivers = channels.filter(ch => /^ch[12]$/i.test(otherSources[ch-1] ?? ""));
  return {count, observed, channels, states, tracking, trackingMode, tracked, trackingOff, trackingConfirmed,
    frequency, voltage, combined, hasCombine, carriers, otherSources, receivers};
}

function independentRelationshipReason(facts, checkDependencies = true, recoveryReceiver = null) {
  const {frequency, voltage, tracked, hasCombine, receivers} = facts;
  if (frequency === true) return "reason_independent_frequency";
  if (voltage === true) return "reason_independent_voltage";
  if (tracked) return "reason_independent_tracking";
  if (checkDependencies) {
    if (hasCombine) return "reason_independent_combine";
    if (receivers.some(ch => ch !== recoveryReceiver)) return "reason_independent_modulation";
  }
  return "";
}

// Only reject an independent sequence's initial relationship. Joint plans may
// explicitly release topology before a later independent step; do not apply
// the initial snapshot to all of their steps. Core rechecks on execution.
function workflowRelationshipReason(steps) {
  if (context?.mode !== "simulate" || currentModel()?.capabilities.channel_count !== 2) return "";
  const joint = step => step.action === "output" && step.channel === "all"
    || (dualAndArbitraryActions.has(step.action) && !arbitraryActions.has(step.action))
    || SettingsEditor.modulation.some(key => /^ch[12]$/i.test(step[key]?.source ?? ""));
  if (steps.some(joint)) return "";
  const controlled = steps.filter(step => Number.isInteger(step.channel) &&
    (editorConfigureActions.has(step.action) || arbitraryActions.has(step.action) && step.action !== "list-arbitrary-memory"
     || ["output","update-sine-amplitude","run-sine-list-sweep-once"].includes(step.action)));
  if (!controlled.length) return "";
  return independentRelationshipReason(currentTopologyFacts(),
    controlled.some(step => !(step.action === "output" && step.enabled === false)));
}

function operationPrecondition(action, args = {}) {
  if (!currentModel()) return "";
  const draftReason = coupledDraftReason(action, args);
  if (draftReason || context?.mode !== "simulate") return draftReason;
  const facts = currentTopologyFacts();
  const {count, observed, channels, states, tracking, trackingMode, tracked, trackingOff, trackingConfirmed,
    frequency, voltage, combined, hasCombine, carriers, otherSources, receivers} = facts;
  const group = action === "output" && args.channel === "all";
  const joint = group || (dualAndArbitraryActions.has(action) && !arbitraryActions.has(action));
  if (joint) {
    if (group && !args.enabled) return "";
    if (channels.some((ch,i) => confirmedOutputState(ch) === "on" || states[i]?.output_state === "on"))
      return "reason_joint_outputs_off";
    if (action === "update-coupled-frequency" || action === "update-coupled-voltage") {
      const isFrequency = action === "update-coupled-frequency";
      const enabled = isFrequency ? frequency : voltage;
      if (enabled === false || tracked)
        return isFrequency ? "reason_frequency_coupling_required" : "reason_voltage_coupling_required";
      if (enabled !== true || !trackingOff) return "readTopologyRequired";
      if (!isFrequency && carriers.includes("DC")) return "reason_coupled_voltage_dc";
    }
    if (action === "configure-frequency-coupling" && args.state === "on" && (tracked || frequency === true))
      return "reason_frequency_coupling_conflict";
    if (action === "update-coupled-frequency" || action === "configure-frequency-coupling" && args.state === "on") {
      if (carriers.some(value => ["DC","NOIS","NOISE","PRBS","ARB","ARBITRARY"].includes(value)))
        return "coupledFrequencyWaveform";
      if (channels.some(ch => /sweep|list/i.test(observed(ch+":advanced")?.advanced_mode ?? "")))
        return "reason_coupled_frequency_cw";
    }
    if (action === "configure-voltage-coupling" && args.state === "on") {
      if (tracked) return "reason_tracking_conflict";
      if (carriers.every(Boolean) && carriers.filter(value => value === "DC").length === 1)
        return "reason_coupled_voltage_dc";
    }
    const trackingMemoryConflict = () => carriers.some(value => ["ARB","ARBITRARY"].includes(value))
      || channels.some(ch => {
        const catalog = observed(ch+":catalog");
        // Core's default built-in name is a full catalog path. Only current,
        // confirmed entries can establish a conflict, even in a truncated list.
        const names = catalog ? arbitraryCatalogNames(catalog) : [];
        return names.length > 1 || names.some(name => String(name).toLowerCase() !== "int:\\builtin\\exp_rise.arb");
      });
    if (action === "configure-tracking" && args.mode !== "off") {
      if (frequency === true || voltage === true || hasCombine) return "reason_topology_conflict";
      if (observed("sync")?.settings?.sync_state === "on") return "reason_tracking_sync_off";
      if (trackingMemoryConflict()) return "reason_tracking_memory";
      if (/^ch[12]$/i.test(otherSources[(args.reference_channel ?? 1)-1] ?? ""))
        return "reason_tracking_modulation_conflict";
    }
    if (action === "configure-tracked-waveform") {
      if (trackingOff || frequency === true || voltage === true || hasCombine) return "reason_tracking_required";
      if (!trackingConfirmed) return "readTopologyRequired";
      if (trackingMemoryConflict()) return "reason_tracking_memory";
    }
    if (action === "configure-combine" && args.source !== "none") {
      if (tracked || ["ch1","ch2"].includes(combined[2-args.channel])) return "reason_combine_conflict";
      if (carriers.includes("DC")) return "reason_combine_dc";
    }
    // The Core topology consistency gate does not apply to phase sync or
    // explicit release operations. Keep these recovery paths available.
    const releasing = (["configure-frequency-coupling","configure-voltage-coupling"].includes(action) && args.state === "off")
      || action === "configure-tracking" && args.mode === "off"
      || action === "configure-combine" && args.source === "none";
    if (count === 2 && action !== "phase-sync" && !releasing) {
      if (trackingMode === null || tracked && (frequency === true || voltage === true || hasCombine)
          || combined.every(value => ["ch1","ch2"].includes(value)) || receivers.length === 2
          || tracked && receivers.length) return "reason_topology_unknown";
      if (group && tracked && trackingMemoryConflict()) return "reason_tracking_memory";
    }
    return "";
  }
  if (action === "upload-arbitrary" && confirmedOutputState(args.channel) === "on")
    return "reason_arbitrary_output_off";
  // Independent OFF exempts cross-dependencies, not coupling or tracking.
  if (count === 2 && action === "output" && args.enabled === false && independentRelationshipReason(facts, false))
    return "individualOffRequiresGroup";
  const newName = action === "upload-arbitrary" ? args.name
    : action === "configure-arbitrary-sequence" ? args.document?.name : undefined;
  if (validArbitraryName(newName) && arbitraryCatalogNames(observed(args.channel+":catalog"))
      .some(name => arbitraryBaseName(name).toLowerCase() === newName.toLowerCase())) return "arbitraryNameExists";
  // Preserve legal OFF and receiver reconfiguration. Core
  // decides unobserved relationships, limits, and complex recovery conditions.
  if (count === 2 && (action === "output" && args.enabled || action === "sync-output" && args.state === "on"
          || editorConfigureActions.has(action) && action !== "configure-tracked-waveform"
          || arbitraryActions.has(action) && action !== "list-arbitrary-memory")) {
    const waveform = editorConfigureActions.has(action) && !["configure-output","configure-sync"].includes(action);
    const relationshipReason = independentRelationshipReason(facts, true, waveform ? args.channel : null);
    if (relationshipReason) return relationshipReason;
    const otherModulation = SettingsEditor.modulation.some(key => /^ch[12]$/i.test(args[key]?.source ?? ""));
    if (waveform && (receivers.length || otherModulation)
        && channels.some((ch,i) => confirmedOutputState(ch) === "on" || states[i]?.output_state === "on"))
      return "reason_joint_outputs_off";
  }
  return "";
}

function applyReason(button, reason) {
  button.disabled = Boolean(reason);
  button.title = reason ? t(reason) : "";
}

function submitCommand(action, args, onComplete = null) {
  if (actionReason(action, args?.channel ?? null, args?.enabled ?? (args?.state === "on"))
      || operationPrecondition(action, args)) return;
  return perform(() => startJob(action, args, onComplete));
}

function setOutput(channel, enabled) {
  return submitCommand("output", {channel, enabled, confirm_output: enabled});
}

// Preserve the original explicit ON/OFF actions and admission checks.
// A known state selects its opposite action; unknown/mixed never imply OFF.
function stateMenuScope(item) {
  return JSON.stringify([context?.revision,context?.mode,context?.planning_model,context?.detected_model,
    item.toggle.id,item.scope?.()??null]);
}
function updateStateSwitch(item) {
  const {toggle,on,off,label,read,visible=()=>true,onLabel,offLabel}=item;
  const state=read(),shown=visible();
  const known=state==="on"||state==="off";
  const preferred=state==="on"?off:on,alternate=preferred===on?off:on;
  // A locally invalid enable draft must not turn a confirmed OFF state
  // into an unexplained Disable action. Other admission/OFF paths are unchanged.
  const blockedOn=state==="off"&&on.disabled&&!off.disabled&&item.invalidOn?.();
  const direct=blockedOn ? on : state==="mixed"&&!off.disabled ? off
    : known?(!preferred.disabled||alternate.disabled?preferred:alternate)
    : on.disabled!==off.disabled?(on.disabled?off:on):null;
  const scope=stateMenuScope(item);
  const expanded=shown&&!direct&&!on.disabled&&!off.disabled&&expandedStateMenus.get(toggle.id)===scope;
  const stateText=state==="mixed"?localText("Mixed","混合"):t(known?state:"unknown");
  const prefix=label()+": "+stateText;
  on.textContent=onLabel();off.textContent=offLabel();
  if(blockedOn)on.textContent+=" · "+on.title;
  on.setAttribute("aria-label",prefix+" — "+on.textContent);
  off.setAttribute("aria-label",prefix+" — "+off.textContent);
  if(direct)direct.textContent=prefix+" — "+direct.textContent;
  for(const button of [on,off,toggle])button.dataset.outputState=known?state:state==="mixed"?"mixed":"unknown";
  toggle.disabled=on.disabled&&off.disabled;
  toggle.hidden=!shown||Boolean(direct);
  toggle.textContent=prefix+" — "+localText("Select action","選擇操作");
  toggle.title=toggle.disabled?(off.title||on.title):"";
  toggle.setAttribute("aria-expanded",String(expanded));
  toggle.setAttribute("aria-controls",on.id+" "+off.id);
  if(direct||!shown||expandedStateMenus.get(toggle.id)!==scope)expandedStateMenus.delete(toggle.id);
  on.hidden=!shown||(direct?direct!==on:!expanded);
  off.hidden=!shown||(direct?direct!==off:!expanded);
}
function stateMenuClick(item) {
  if(item.toggle.disabled||item.toggle.hidden)return;
  const scope=stateMenuScope(item);
  if(expandedStateMenus.get(item.toggle.id)===scope)expandedStateMenus.delete(item.toggle.id);
  else expandedStateMenus.set(item.toggle.id,scope);
  updateStateSwitch(item);
}
function newStateSwitch(parent,id,on,off,label,read,scope) {
  const toggle=makeButton("",()=>stateMenuClick(item),"secondary state-action-toggle");
  toggle.id=id;
  const onText=on.textContent,offText=off.textContent;
  const item={toggle,on,off,label,read,scope,onLabel:()=>onText,offLabel:()=>offText};
  // The disclosure precedes its revealed controls in both visual and Tab order.
  parent.replaceChildren(toggle,on,off);
  return item;
}
function workspaceOutputSwitch() {
  return {toggle:$("workspace-output-toggle"),on:$("workspace-on"),off:$("workspace-off"),
    label:()=>t("output"),read:()=>confirmedOutputState(Number($("channel").value||1)),
    onLabel:()=>t("turnOn"),offLabel:()=>t("turnOff"),
    invalidOn:()=>Boolean(operationPrecondition("output",{channel:Number($("channel").value||1),enabled:true})),
    scope:()=>Number($("channel").value||1),visible:()=>commandByKey.get(selectedCommand)?.editor==="output"};
}
function syncOutputSwitch() {
  return {toggle:$("sync-state-toggle"),on:$("sync-on"),off:$("sync-off"),
    label:()=>localText("Sync","同步"),read:()=>{
      const record=context?.readback?.sync;
      return !hostInvalid&&!mutationUncertain&&context?.mode!=="dry-run"&&sourceCurrent(record,"sync")
        ? record.data?.settings?.sync_state : "unknown";
    },onLabel:()=>t("syncTurnOn"),offLabel:()=>t("syncTurnOff"),
    invalidOn:()=>Boolean(operationPrecondition("sync-output",{state:"on"})),
    visible:()=>selectedCommand==="sync-output"};
}
function topologyState(key) {
  const record=context?.readback?.topology;
  if(hostInvalid||mutationUncertain||context?.mode==="dry-run"||!sourceCurrent(record,"topology"))return "unknown";
  const value=key==="frequency_coupling"?record.data?.frequency_coupling?.enabled:record.data?.voltage_coupling;
  return value===true?"on":value===false?"off":"unknown";
}
function groupOutputState() {
  const states=[1,2].map(confirmedOutputState);
  if(states.some(x=>x==="unknown"))return "unknown";
  return states[0]===states[1]?states[0]:"mixed";
}
function updateButtons() {
  const current = context;
  const locked = Boolean(lockReason());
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
  applyReason($("read-status"), actionReason("read-status"));
  updateSettingsButtons();
  updateWorkspaceButtons();
  workflowEditor.update();
  for (const {button, channel, enabled, navigation} of channelButtons) {
    applyReason(button, navigation ? lockReason() || (!currentModel() ? "identify_required" : "") : actionReason("output", channel, enabled) || operationPrecondition("output",{channel,enabled}));
  }
  for(const item of channelSwitches)updateStateSwitch(item);
  const entry = commandByKey.get(selectedCommand);
  if(entry?.category==="dual-channel"&&entryReason(entry))$("channel").disabled=true;
  const channel = Number($("channel").value);
  applyReason($("workspace-on"), actionReason("output", channel, true) || operationPrecondition("output",{channel,enabled:true}));
  applyReason($("workspace-off"), actionReason("output", channel, false) || operationPrecondition("output",{channel,enabled:false}));
  updateStateSwitch(workspaceOutputSwitch());
  $("workspace-output-control").hidden=entry?.editor!=="output";
  if(entry?.key!=="sync-output")expandedStateMenus.delete("sync-state-toggle");
  const executeAction = entry?.actions[0];
  const executeChannel = entry?.editor === "read" ? channel : null;
  const diagnosticLimit = Number($("max-reads").value);
  const invalidLimit = entry?.editor === "diagnostics"
    && (!Number.isInteger(diagnosticLimit) || diagnosticLimit < 1 || diagnosticLimit > 100);
  applyReason($("workspace-execute"), invalidLimit ? "invalid_request"
    : entry?.key === "information" ? actionReason("system-information-snapshot")
      : entryReason(entry) || actionReason(executeAction, executeChannel));
  $("max-reads").disabled = locked;
  const reason = entry ? entryReason(entry) : "";
  const writeReason = SettingsEditor.isEditor(entry) ? actionReason(SettingsEditor.action(entry, editorCarrier),
    entry.key === "sync-output" ? null : channel) || operationPrecondition(SettingsEditor.action(entry, editorCarrier), editorPayload()?.args)
      || (!editorPayload() && !["sync-output","output-setup"].includes(entry.key) ? "draftInvalid" : "")
    : entry?.editor === "output" ? actionReason("output", channel, true) || operationPrecondition("output",{channel,enabled:false}) || operationPrecondition("output",{channel,enabled:true})
      : ["read", "trigger", "diagnostics", "dual"].includes(entry?.editor) || entry?.key === "information"
        ? actionReason(executeAction, executeChannel) : "";
  $("workspace-reason").textContent = reason ? t(reason)
    : writeReason ? (entry?.editor === "output" && writeReason !== "individualOffRequiresGroup" ? t("turnOn") + ": " : "") + t(writeReason)
    : entry?.key === "output-setup" && editorDraft ? outputUpdateGuidance(editorDraft.values) : "";
  const toolState = hostInvalid ? "hostError" : !initialized || !context ? "checking"
    : context.availability === "stopping" ? "cancel_requested"
      : mutationUncertain || contextUncertain || syncing ? "unknown" : "ready";
  stateIndicator("tool-state", toolState, toolState === "hostError" ? "error"
    : toolState === "ready" ? "ok" : "warning");
  // Editor controls use the same foreground lock; preview remains local.
  $("cancel").textContent = active && WorkflowEditor.actions.has(active.action) ? localText("Stop","停止") : t("cancel");
  $("cancel").hidden = !active?.cancellable;
  $("cancel").disabled = !initialized || pending || syncing || contextUncertain || hostInvalid;
  $("workspace-stop").hidden = $("cancel").hidden;
  $("workspace-stop").disabled = $("cancel").disabled;
  $("workspace-stop").textContent = $("cancel").textContent;
  renderDeviceSummary();
}

function sourceAffected(key) {
  if (!active || active.mode === "dry-run") return false;
  if (active.action === "identify") return true;
  if (active.action === "read-status") return key === "topology" || /:(basic|advanced)$/.test(key);
  if (active.action === "dual-channel-status") return key === "topology";
  if (WorkflowEditor.actions.has(active.action)) return key === "topology" || key === "sync"
    || (active.affected_channels ?? []).some(ch => key.startsWith(ch+":"));
  const channel = active.channel;
  if (arbitraryActions.has(active.action)) {
    if (active.action === "list-arbitrary-memory" || active.action === "upload-arbitrary")
      return key === channel + ":catalog";
    return key === "topology" || key.startsWith(channel + ":");
  }
  if (active.action === "phase-sync") return key === "topology"
    || (active.affected_channels ?? []).some(ch => key.startsWith(ch + ":") && !key.endsWith(":catalog"));
  if (active.affected_channels?.length === 2 && (dualAndArbitraryActions.has(active.action) || active.variant === "all")) {
    return key === "topology" || (active.action === "configure-tracking" && key === "sync")
      || (active.variant === "all" ? /^[12]:(basic|waveform|output)$/.test(key)
        : /^[12]:(basic|waveform|advanced|output)$/.test(key));
  }
  if (active.action === "status") return key === channel + ":basic";
  if (active.action === "readback-advanced") return key === channel + ":advanced";
  if (active.action === "read-settings") return ["basic", "advanced", "waveform"].some(kind => key === channel + ":" + kind);
  if (active.action === "readback-waveform") return key === channel + ":waveform";
  if (active.action === "readback-output") return key === channel + ":output";
  if (["readback-sync", "configure-sync", "sync-output"].includes(active.action)) return key === "sync";
  if (active.action === "output") return ["basic", "output", "waveform"].some(kind => key === channel + ":" + kind) || key === "topology";
  if (active.action === "configure-output") return key === "topology"
    || ["basic", "waveform", "output"].some(kind => key === channel + ":" + kind);
  if (editorConfigureActions.has(active.action)) return key === "topology"
    || (active.affected_channels ?? [channel]).some(ch => ["basic", "advanced", "waveform", "output"]
      .some(kind => key === ch + ":" + kind));
  return false;
}

function sourceCurrent(entry, key) {
  return entry?.state === "available" && Boolean(entry.data) && !contextUncertain && !syncing
    && !(pending && !active) && !sourceAffected(key);
}

function sourceReading(key) {
  if (!active || terminal.has(active.status) || active.status === "cancel_requested") return false;
  if (active.action === "read-status") return key === "topology" || /:(basic|advanced)$/.test(key);
  if (active.action === "dual-channel-status") return key === "topology";
  if (active.action === "list-arbitrary-memory") return key === active.channel + ":catalog";
  if (active.action === "status") return key === active.channel + ":basic";
  if (active.action === "readback-advanced") return key === active.channel + ":advanced";
  if (active.action === "read-settings") return ["basic", "advanced", "waveform"].some(kind => key === active.channel + ":" + kind);
  if (active.action === "readback-waveform") return key === active.channel + ":waveform";
  if (active.action === "readback-output") return key === active.channel + ":output";
  if (active.action === "readback-sync") return key === "sync";
  return false;
}

function sourceLabel(entry, key) {
  if (context?.mode === "dry-run") return t("unavailable");
  if (sourceReading(key)) return t("reading") + (entry?.data ? " · " + t("stale") : "");
  if (sourceCurrent(entry, key)) return t("available");
  if (entry?.data) return t("stale");
  if (entry?.state === "error") return t("failed");
  return t("notRead");
}

const functionSymbols = {sine: "∿", square: "▔▁", ramp: "╱│", triangle: "△", pulse: "▁▔▁", dc: "—", noise: "≈", prbs: "▔▁▔", "arbitrary-waveform": "∿"};
function advancedEntry(data) {
  const mode = String(data?.advanced_mode ?? "").toUpperCase();
  if (mode === "BURST") return ["gated", "counted"].includes(data.settings?.burst_mode)
    ? data.settings.burst_mode : null;
  if (mode === "SWEEP") return "frequency-sweep";
  if (mode === "LIST") return "list-sweep";
  if (mode === "AM-DSSC") return "am";
  return ["am", "fm", "pm", "fsk", "bpsk", "pwm", "sum"].includes(mode.toLowerCase())
    ? mode.toLowerCase() : null;
}
function displayModel(id) {
  if (!id) return "—";
  return models.find(item => item.model_id === id)?.display_name ?? localText("Unknown model","未知型號");
}
function displayTime(stamp) {
  if (!stamp) return "—";
  const date = new Date(stamp);
  return Number.isFinite(date.getTime()) ? date.toLocaleString(language === "zh-TW" ? "zh-TW" : "en-GB", {hour12:false}) : "—";
}
function advancedLabel(value,settings) {
  if (String(value).toUpperCase() === "CW") return localText("Continuous","連續");
  if (String(value).toUpperCase() === "AM-DSSC") return "AM-DSSC";
  const key = advancedEntry({advanced_mode:value,settings});
  return key ? localized(commandByKey.get(key)) : value == null ? "—" : t("unknown");
}
function makeButton(label, handler, cls = "") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = cls;
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

function frequencyCouplingValue(settings) {
  if (!["ratio","offset"].includes(settings?.mode)) return t("unknown");
  const key = settings.mode === "ratio" ? "ratio" : "offset_hz";
  return operatorValue("coupling_mode",settings.mode) + " " + operatorValue(key,settings[key]);
}
function relationshipDescriptions(topology, advanced) {
  const relations = [];
  const data = topology?.data;
  if (data?.frequency_coupling?.enabled === true) {
    const f = data.frequency_coupling;
    relations.push(t("frequencyCoupling") + ": " + frequencyCouplingValue(f));
  }
  if (data?.voltage_coupling === true) relations.push(t("voltageCoupling"));
  for (const ch of [1, 2]) {
    const state = data?.channel_status?.[String(ch)];
    if (state?.tracking && state.tracking !== "off") relations.push("CH" + ch + " " + t("tracking") + ": " + operatorValue("tracking",state.tracking));
    if (state?.combine_source && state.combine_source !== "none") relations.push("CH" + ch + " " + t("combine") + ": " + operatorValue("combine_source",state.combine_source));
    const source = advanced[ch - 1]?.data?.settings?.source;
    if (typeof source === "string" && /^ch[12]$/i.test(source)) {
      relations.push(source.toUpperCase() + " → CH" + ch + " " + t("otherChannel"));
    }
  }
  return relations;
}

function confirmedRelationships() {
  if (currentModel()?.capabilities.channel_count !== 2) return [];
  const sources = context?.readback ?? {};
  const current = key => sourceCurrent(sources[key], key) ? sources[key] : undefined;
  return relationshipDescriptions(current("topology"),
    [1, 2].map(ch => current(ch + ":advanced")));
}

function renderWorkspaceRelationship() {
  const entry = commandByKey.get(selectedCommand);
  const relevant = entry && (["waveform", "modulation", "burst", "sweep"].includes(entry.category)
    || ["output", "output-setup", "arbitrary-waveform"].includes(entry.key));
  const relations = relevant ? confirmedRelationships() : [];
  $("workspace-relationship").hidden = !relations.length;
  $("workspace-relationship-status").textContent = relations.length
    ? [relations.join(" · ") + " — " + t("relationshipRestriction"),
       operationPrecondition("output",{channel:1,enabled:false}) && t("individualOffRequiresGroup")].filter(Boolean).join(" ") : "";
}

function renderRelationship(count) {
  $("relationship").hidden = count !== 2;
  $("basic-relationship").hidden = count !== 2;
  const guidance = $("relationship-guidance");
  guidance.hidden = !confirmedRelationships().length;
  const offReason = operationPrecondition("output",{channel:1,enabled:false});
  guidance.textContent = guidance.hidden ? "" : [t("relationshipRestriction"), offReason && t(offReason)].filter(Boolean).join(" ");
  if (count !== 2) return;
  const topology = context?.readback?.topology;
  const data = topology?.data;
  const advanced = [1, 2].map(ch => context?.readback?.[ch + ":advanced"]);
  const relations = relationshipDescriptions(topology, advanced);
  const complete = sourceCurrent(topology, "topology")
    && advanced.every((entry, index) => sourceCurrent(entry, (index + 1) + ":advanced"))
    && typeof data?.frequency_coupling?.enabled === "boolean"
    && typeof data?.voltage_coupling === "boolean"
    && [1, 2].every(ch => ["off", "on", "inv", "invert", "inverted"].includes(data?.channel_status?.[String(ch)]?.tracking)
      && ["none", "ch1", "ch2"].includes(data?.channel_status?.[String(ch)]?.combine_source));
  const relationshipSources = [["topology", topology], ...advanced.map((entry, i) => [(i + 1) + ":advanced", entry])];
  const hasCurrent = relationshipSources.some(([key, entry]) => sourceCurrent(entry, key));
  const hasStale = relationshipSources.some(([key, entry]) => entry?.data && !sourceCurrent(entry, key));
  const qualifiers = [];
  if (!complete) {
    // One coherent state, matching the overview: some current relationship
    // sources are Partial (plus Stale when retained data is also shown);
    // only no current and no retained source is Unavailable/Unknown.
    if (context?.mode === "dry-run") qualifiers.push(t("unavailable"));
    else if (hasCurrent) {
      qualifiers.push(t("partial"));
      if (hasStale) qualifiers.push(t("stale"));
    } else if (hasStale) qualifiers.push(t("stale"));
    else qualifiers.push(t(context?.mode === "live" ? "unavailable" : "unknown"));
  }
  const qualifier = qualifiers.join(" · ");
  $("relationship-status").textContent = relations.length
    ? [relations.join(" · "), qualifier].filter(Boolean).join(" · ")
    : complete ? t("independent") : qualifier;
}

function channelOutputEvidence(ch) {
  const count=currentModel()?.capabilities.channel_count??0;
  const sources=context?.readback??{};
  const basic=count&&ch<=count?sources[ch+":basic"]:undefined;
  const data=basic?.data;
  const outputEvidence = count ? sources[ch + ":output-evidence"] : undefined;
  const basicKnown = sourceCurrent(basic, ch + ":basic") && ["on", "off"].includes(data?.output_state);
  const evidenceState = outputEvidence?.data?.output_state;
  const conflictingSettings = ["waveform", "output"].some(kind => {
    const key = ch + ":" + kind, source = sources[key];
    const state = source?.data?.settings?.output_state;
    return sourceCurrent(source, key) && ["on", "off"].includes(state) && state !== evidenceState;
  });
  const evidenceSource = outputEvidence?.data?.source;
  const originKey = evidenceSource === "topology" ? "topology" :
    ["waveform", "output"].includes(evidenceSource) ? ch + ":" + evidenceSource : null;
  const originCurrent = evidenceSource === "workflow_cleanup" ||
    (originKey && sourceCurrent(sources[originKey], originKey));
  const evidenceKnown = !basicKnown && sourceCurrent(outputEvidence, ch + ":basic")
    && active?.action !== "dual-channel-status" && ["on", "off"].includes(evidenceState)
    && originCurrent && !conflictingSettings;
  const actualOutput = evidenceKnown ? outputEvidence.data.output_state : data?.output_state;
  const outputKnown = basicKnown || evidenceKnown;
  return {actualOutput,outputKnown,evidenceKnown};
}
function confirmedOutputState(ch) {
  if(context?.mode==="dry-run"||hostInvalid||mutationUncertain||ch>(currentModel()?.capabilities.channel_count??0))return "unknown";
  const evidence=channelOutputEvidence(ch);
  return evidence.outputKnown?evidence.actualOutput:"unknown";
}
function renderReadback() {
  const focused = document.activeElement?.id;
  const count = currentModel()?.capabilities.channel_count ?? 0;
  const sources = context?.readback ?? {};
  renderDetailReadbackSources();
  channelButtons = [];channelSwitches=[];
  $("unknown-channels").hidden = count > 0;
  const cards = [], controls = [];
  const expected = [];
  for (let ch = 1; ch <= (count || 2); ch++) {
    const basic = count ? sources[ch + ":basic"] : undefined, advanced = count ? sources[ch + ":advanced"] : undefined;
    if (count) expected.push([ch + ":basic", basic], [ch + ":advanced", advanced]);
    const data = basic?.data, mode = advanced?.data?.advanced_mode;
    const row = document.createElement("div");
    row.className = "channel-card ch" + ch;
    const waveform = waveformEntry(data);
    const outputEvidence = count ? sources[ch + ":output-evidence"] : undefined;
    const {actualOutput,outputKnown,evidenceKnown}=channelOutputEvidence(ch);
    const state = outputKnown ? t(actualOutput) : t("unknown");
    row.dataset.state = outputKnown ? actualOutput : "unknown";
    const summary = [
      "CH" + ch + "  " + (functionSymbols[waveform] ?? "") + "  " + t("output") + ": " + state,
      t("waveform") + ": " + waveformLabel(data?.function, language, commandByKey) + " · " + sourceLabel(basic, ch + ":basic"),
      t("advancedMode") + ": " + advancedLabel(mode,advanced?.data?.settings) + " · " + sourceLabel(advanced, ch + ":advanced"),
    ];
    if (sourceCurrent(advanced, ch + ":advanced") && advanced.data.settings?.trigger_source != null) {
      summary.push(operatorField(language, "trigger_source") + ": " + operatorValue("trigger_source", advanced.data.settings.trigger_source));
    }
    if (evidenceKnown) summary.push(t({
      workflow_cleanup: "workflowCleanupEvidence", topology: "topology",
      waveform: "waveform", output: "outputSetup",
    }[outputEvidence.data.source] ?? "available"));
    if (!outputKnown && ["on", "off"].includes(actualOutput)) summary.push(t("stale") + ": " + t(actualOutput));
    if (data) {
      if (waveform === "dc") summary.push("DC: " + engineeringValue(data.offset_v, "V"));
      else {
        if (waveform === "noise") summary.push(t("bandwidth") + ": " + engineeringValue(data.bandwidth_hz, "Hz"));
        else if (waveform === "prbs") summary.push(t("bitRate") + ": " + engineeringValue(data.bit_rate_bps, "bps"));
        else if (waveform === "arbitrary-waveform") summary.push(t("sampleRate") + ": " + engineeringValue(data.sample_rate_hz, "Sa/s"));
        else summary.push(t("frequency").replace(" (Hz)", "") + ": " + engineeringValue(data.frequency_hz, "Hz"));
        summary.push(t("amplitude").replace(" (Vpp)", "") + ": " + engineeringValue(data.amplitude, voltageUnit(data.amplitude_unit)));
        summary.push(operatorField(language, "offset_v") + ": " + engineeringValue(data.offset_v, "V"));
      }
      summary.push(t("load") + ": " + loadLabel(data.load, language));
    } else {
      summary.push(t("frequency").replace(" (Hz)", "") + ": —", t("amplitude").replace(" (Vpp)", "") + ": —",
        operatorField(language, "offset_v") + ": —", t("load") + ": —");
    }
    const heading = document.createElement("strong");
    heading.className = "channel-card-heading"; heading.textContent = summary[0]; row.append(heading);
    for (const value of summary.slice(1)) {
      const line = document.createElement("p"); line.className = "channel-value";
      const separator = value.indexOf(": ");
      if (separator < 0) { line.textContent = value; line.className += " muted"; }
      else {
        const label = document.createElement("span"); label.className = "muted"; label.textContent = value.slice(0, separator + 2);
        const content = document.createElement("span"); content.textContent = value.slice(separator + 2);
        line.append(label, content);
      }
      row.append(line);
    }
    const control = document.createElement("div");
    control.className = "basic-channel-card ch" + ch;
    const title = document.createElement("strong");
    title.className = "basic-channel-heading"; title.textContent = "CH" + ch;
    control.append(title);
    const actions = document.createElement("div");
    actions.className = "row";
    for (const [kind, key] of [
      ["waveformSetup", "operating-mode"],
      ["outputSetup", "output-setup"],
    ]) {
      const button = makeButton(t(kind), () => {
        if (!button.disabled) openCommand(kind === "waveformSetup" && waveform === "arbitrary-waveform"
          && sourceCurrent(basic,ch + ":basic") ? "arbitrary-waveform" : key,ch);
      }, "secondary");
      button.id = `channel-${ch}-${kind}`;
      applyReason(button, lockReason() || (!count ? "identify_required" : ""));
      channelButtons.push({button, channel: ch, navigation: true});
      actions.append(button);
    }
    const stateGroup=createNode("div",null,"state-action-group");
    const pair=[true,false].map(enabled=>{
      const button=makeButton(t(enabled?"turnOn":"turnOff"),()=>setOutput(ch,enabled),enabled?"primary":"danger");
      button.id=`channel-${ch}-output-${enabled?"on":"off"}`;
      applyReason(button,actionReason("output",ch,enabled) || operationPrecondition("output",{channel:ch,enabled}));
      channelButtons.push({button,channel:ch,enabled});
      return button;
    });
    const item=newStateSwitch(stateGroup,`channel-${ch}-output-toggle`,...pair,
      ()=>t("output"),()=>confirmedOutputState(ch));
    item.invalidOn=()=>Boolean(operationPrecondition("output",{channel:ch,enabled:true}));
    actions.append(stateGroup);
    channelSwitches.push(item);updateStateSwitch(item);
    control.append(actions);
    controls.push(control);
    cards.push(row);
  }
  $("readback").replaceChildren(...cards);
  $("basic-channels").replaceChildren(...controls);
  if (focused && /^channel-\d+-/.test(focused) && !$("basic-body").hidden) {
    const target = $(focused);
    if (target && !target.disabled && !target.hidden) target.focus?.({preventScroll: true});
  }
  if (count === 2 && context?.mode !== "dry-run") expected.push(["topology", sources.topology]);
  const available = expected.filter(([key, entry]) => sourceCurrent(entry, key)).length;
  const reading = expected.some(([key]) => sourceReading(key));
  const readError = expected.some(([,entry]) => entry?.state === "error");
  const retained = expected.some(([,entry]) => entry?.data);
  const liveState = context?.mode === "dry-run" ? "unavailable"
    : available && available === expected.length ? "available"
      : available ? "partial" : reading ? "reading" : readError ? "readback_failed" : retained ? "stale" : "unknown";
  const stateLabel = liveState === "readback_failed"
    ? localText("Read failed","讀取失敗") + (retained ? " · " + t("stale") : "") : t(liveState);
  const liveUnconfirmed = context?.mode === "live" && (!context?.resource || !context?.detected_model);
  const liveLabel = context?.mode === "simulate" ? t("simulate") + " · " + stateLabel
    : context?.mode === "dry-run" ? t("dry-run") : liveUnconfirmed
      ? t(context.resource ? "identityUnconfirmed" : "noResource") : stateLabel;
  stateIndicator("live-state", liveState, liveUnconfirmed ? "warning" : liveState === "available" ? "ok"
    : ["partial","stale","reading"].includes(liveState) ? "warning" : liveState === "readback_failed" ? "error" : "idle", liveLabel);
  const dates = Object.values(sources).map(entry => entry.last_success_at).filter(Boolean).sort();
  $("last-read").textContent = displayTime(dates.at(-1));
  renderDeviceSummary();
  renderRelationship(count);
  renderWorkspaceRelationship();
  refreshDualAndArbitraryReadback();
  if (SettingsEditor.isEditor(commandByKey.get(selectedCommand)) && editorDraft) drawEditorPreview();
  else if (dualAndArbitraryKeys.has(selectedCommand)) {
    updateSequencePreview(); drawDualAndArbitraryPreview(commandByKey.get(selectedCommand));
  }
  renderLatest();
}

function renderDeviceSummary() {
  const live = context?.mode === "live";
  const trusted = initialized && !hostInvalid && !contextUncertain && !mutationUncertain;
  const detected = trusted && context?.detected_model;
  const model = detected ? currentModel() : null;
  const dirty = live && $("resource").value.trim() !== context?.resource;
  const identity = t(detected ? "identityConfirmed" : "identityUnconfirmed");
  const transports = model?.product_live_connections?.[context?.backend] ?? [];
  const support = !live ? t("planningOnly") : !detected || !model ? t("identityUnconfirmed")
    : !model.product_live ? t("planningOnly") : transports.length
      ? t("liveSupported") + " · " + transports.map(x => ({usb:"USB",tcpip:"TCPIP (LAN)"}[x] ?? x)).join(" / ") + " · " + t("supportLimits")
      : localText("No live connection for selected backend","所選後端無支援的實機連線方式");
  const write = dirty ? localText("Locked: resource input not confirmed","已鎖定：資源輸入尚未確認")
    : trusted && live && context?.authorized ? t("writesAuthorized") : t("writesLocked");
  const scan = active?.action === "scan" && !terminal.has(active.status) ? "scanning" : scanResourcesLoaded
    ? discovered.length ? "scanReady" : "noResources" : scanJobId && history.get(scanJobId)?.status === "failed" ? "scanFailed" : "notScanned";
  $("device-mode-badge").dataset.mode = context?.mode ?? "";
  $("device-mode-badge").textContent = context ? t(context.mode) + (language === "zh-TW" && live ? " (Live)" : "") : "—";
  $("device-summary").textContent = context ? [
    t(context.mode),
    (dirty ? localText("Confirmed VISA resource","已確認的 VISA 資源") : t("resource")) + ": " + (live ? context.resource || t("noResource") : "—"),
    ...(dirty ? [localText("Edited resource not confirmed; press Enter to identify","編輯的資源尚未確認；按 Enter 辨識")] : []),
    t("scan") + ": " + t(scan),
    t("hardwareWrites") + ": " + write,
    ...(live ? [dirty ? localText("Previous selection: ","先前選取：")+identity : identity] : []),
    (dirty ? localText("Confirmed selection support","已確認選取的支援狀態") : t("supportStatus")) + ": " + support,
  ].join(" / ") : "—";
  $("write-state").textContent = write;
  $("detected-model-label").textContent = dirty ? localText("Detected model (previous selection)","偵測型號（先前選取）") : t("detectedModel");
  $("expected-field").hidden = !live;
  $("planning-field").hidden = live;
}

function toggleSection(buttonId, contentId, open = null) {
  const button = $(buttonId), content = $(contentId);
  const expanded = open ?? Boolean(content.hidden);
  content.hidden = !expanded;
  button.textContent = expanded ? "−" : "+";
  button.setAttribute("aria-expanded", String(expanded));
  if (contentId === "workbench") {
    $("workbench-section").hidden = !expanded;
    $("show-commands").textContent = t(expanded ? "hideCommands" : "showCommands");
    $("show-commands").setAttribute("aria-expanded", String(expanded));
    if (!expanded) { previewGeometry=null; secondaryPreviewGeometry=null; $("preview-tooltip").textContent=""; }
  }
}

function focusWorkspace() {
  const heading = $("workspace-title");
  heading.focus?.({preventScroll: true});
  heading.scrollIntoView?.({block: "start"});
}

function operatingScope() { return JSON.stringify(draftScope(operatingEntry)); }
function rememberOperatingChoice(key) {
  const scope = operatingScope();
  operatingChoices.delete(scope); operatingChoices.set(scope, key);
  if (operatingChoices.size > draftLimit) operatingChoices.delete(operatingChoices.keys().next().value);
}
function observedOperatingEntry(channel, records = context?.readback ?? {}, current = sourceCurrent) {
  const mainKey = channel + ":waveform";
  const advancedKey = channel + ":advanced";
  const basicKey = channel + ":basic";
  const main = current(records[mainKey], mainKey) ? records[mainKey]
    : current(records[basicKey], basicKey) ? records[basicKey] : null;
  const advanced = records[advancedKey];
  if (!main || !current(advanced, advancedKey)) return null;
  const carrier = waveformEntry(main.data);
  const key = advanced.data.advanced_mode === "CW" ? carrier : advancedEntry(advanced.data);
  const entry = commandByKey.get(key);
  return entry && SettingsEditor.isEditor(entry) && SettingsEditor.carriers(entry, currentModel()).includes(carrier)
    ? {key, carrier} : null;
}
function defaultOperatingChoice() {
  const saved = operatingChoices.get(operatingScope());
  if (saved && commandByKey.has(saved)) return saved;
  const observed = observedOperatingEntry($("channel").value || "1");
  return observed?.key ?? "sine";
}
function restoreOperatingChoice() {
  if (selectedCategory !== "operating-mode" || !selectedCommand) return;
  selectedCommand = defaultOperatingChoice(); rememberOperatingChoice(selectedCommand);
}
function railKey() { return selectedCategory === "operating-mode" && selectedCommand ? "operating-mode" : selectedCommand; }
function selectWorkspace(category, key, channel = null) {
  if (channel !== null && (lockReason() || !Number.isInteger(channel)
      || channel < 1 || channel > (currentModel()?.capabilities.channel_count ?? 0))) return;
  if(category!==selectedCategory||key!==railKey()||channel!==null){
    for(const id of [...expandedStateMenus.keys()])if(!id.startsWith("channel-"))expandedStateMenus.delete(id);
  }
  selectedCategory = category;
  if (channel !== null) $("channel").value = String(channel);
  selectedCommand = category === "operating-mode" && key === "operating-mode" ? defaultOperatingChoice() : key;
  if (category === "operating-mode" && selectedCommand) rememberOperatingChoice(selectedCommand);
  if (channel !== null) $("command-filter").value = "";
  if (channel !== null) {
    restoreDraft();
    const group = commandByKey.get(key)?.group;
    if (group) collapsedGroups.delete(category + ":" + group);
  }
  toggleSection("workbench-toggle", "workbench", true);
  renderWorkbench();
  updateButtons();
  if (channel !== null) focusWorkspace();
}

function openCommand(key, channel = null) {
  if (key === "operating-mode") return selectWorkspace("operating-mode", key, channel);
  const entry = commandByKey.get(key);
  if (entry) {
    if (modeCategories.includes(entry.category)) return selectWorkspace("operating-mode", key, channel);
    const category = categories.find(item => item.id === entry.category);
    if (!category?.entries.some(item => item.key === key)) return;
    if (!matchingCommands(category).some(item => item.key === key)) $("command-filter").value = "";
    selectWorkspace(entry.category, entry.key, channel);
  }
}

function matchingCommands(category) {
  const query = $("command-filter").value.trim().toLowerCase();
  return category.entries.filter(entry =>
    [entry.title, entry.titleZh, entry.key, ...(entry.key === "operating-mode"
      ? ["waveform", "波形", "operating mode", "運作模式", "continuous", "連續", "modulation", "調變", "burst", "突發", "sweep", "掃頻", "linear", "線性", "logarithmic", "對數", "AM-DSSC", "Bus Trigger", "軟體觸發",
        ...commandEntries.filter(e => modeCategories.includes(e.category)).flatMap(e => [e.title,e.titleZh,e.key])] : []),
      ...(["native-sequence","tracking"].includes(entry.key) ? ["Bus Trigger","軟體觸發"] : [])]
      .some(x => x.toLowerCase().includes(query)));
}
function selectCategory(category) {
  const matches = matchingCommands(category);
  const key = matches.some(entry => entry.key === railKey()) ? railKey() : matches[0]?.key ?? null;
  selectWorkspace(category.id, key);
}
function filterCommands() {
  const category = categories.find(item => item.id === selectedCategory);
  const matches = matchingCommands(category);
  if (matches.some(entry => entry.key === railKey())) renderBrowser();
  else selectWorkspace(category.id, matches[0]?.key ?? null);
}
function renderBrowser() {
  const focused = document.activeElement?.id;
  const category = categories.find(item => item.id === selectedCategory);
  $("categories").replaceChildren(...categories.map(item => {
    const button = makeButton(localized(item), () => selectCategory(item));
    button.id = "category-" + item.id;
    button.setAttribute("aria-pressed", String(item.id === selectedCategory));
    return button;
  }));
  const filter = $("command-filter").value.trim().toLowerCase();
  const matching = matchingCommands(category);
  const groups = new Map();
  for (const entry of matching) {
    const key = entry.group ?? "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(entry);
  }
  const items = [];
  for (const [group, entries] of groups) {
    const panel = document.createElement("div");
    if (group) {
      panel.className = "command-group";
      const groupKey = category.id + ":" + group;
      const expanded = Boolean(filter) || !collapsedGroups.has(groupKey);
      const label = groupLabels[group][language === "zh-TW" ? 1 : 0];
      const button = makeButton((expanded ? "− " : "+ ") + label, () => {
        if (filter) return;
        if (collapsedGroups.has(groupKey)) collapsedGroups.delete(groupKey);
        else collapsedGroups.add(groupKey);
        renderBrowser();
      });
      button.id = "group-" + groupKey;
      button.setAttribute("aria-expanded", String(expanded));
      button.disabled = Boolean(filter);
      panel.append(button);
      if (!expanded) { items.push(panel); continue; }
    }
    for (const entry of entries) {
      const button = makeButton(localized(entry), () => openCommand(entry.key));
      button.id = "command-" + entry.key;
      button.setAttribute("aria-pressed", String(entry.key === railKey()));
      const reason = entryReason(entry);
      if (reason) {
        const hint = document.createElement("span");
        hint.className = "command-reason";
        hint.textContent = t(reason);
        button.append(hint);
      }
      panel.append(button);
    }
    items.push(panel);
  }
  if (!items.length) {
    const note = document.createElement("p");
    note.textContent = t("noMatches");
    items.push(note);
  }
  $("command-list").replaceChildren(...items);
  if (focused && /^(category|command|group)-/.test(focused)) {
    const target = $(focused);
    if (target && (!target.getClientRects || target.getClientRects().length)) target.focus?.();
  }
}

function latestJobId() {
  const entry = commandByKey.get(selectedCommand);
  if (!entry?.editor) return undefined;
  if (dualAndArbitraryKeys.has(entry.key) && entry.key !== "dual-channel-status") {
    const results = context?.latest_results ?? {};
    const channel = $("channel").value;
    const ids = Object.entries(results).filter(([key]) => {
      const [action, ch, variant] = key.split(":");
      if (entry.category === "arbitrary" && action === "list-arbitrary-memory") return ch === channel;
      if (entry.category === "dual-channel") {
        if (action === "dual-channel-status") return !ch;
        if (action === "read-settings") return entry.key === "tracking" ? ch === channel : ["1","2"].includes(ch);
      }
      if (!entry.actions.includes(action)) return false;
      if (entry.key === "group-output") return ch === "all";
      if (entry.category === "arbitrary") return ch === channel;
      if (action === "configure-tracked-waveform") return ch === channel && variant === editorCarrier;
      if (action === "configure-combine") return ch === String(activeWorkspaceDraft?.receiver ?? 1);
      if (action === "update-coupled-frequency" || action === "update-coupled-voltage")
        return ch === String(activeWorkspaceDraft?.update_channel ?? 1);
      return !ch || ch === channel;
    }).map(([, id]) => id);
    return ids.sort((a,b) => (history.get(b)?.sequence ?? 0) - (history.get(a)?.sequence ?? 0))[0];
  }
  if (SettingsEditor.isEditor(entry)) {
    const action = SettingsEditor.action(entry, editorCarrier);
    if (!action) return undefined;
    const variant = ["modulation", "burst"].includes(entry.category) ? ":" + entry.key : "";
    if (entry.key === "sync-output") {
      const latest = context?.latest_results ?? {};
      // The observation includes retained job snapshots with authoritative
      // sequence numbers. Compare only the two context-scoped successful IDs.
      const ids = [latest["configure-sync"], latest["sync-output"], latest["readback-sync"]].filter(Boolean);
      return ids.sort((a, b) => (history.get(b)?.sequence ?? 0) - (history.get(a)?.sequence ?? 0))[0];
    }
    const latest = context?.latest_results ?? {}, ch = $("channel").value;
    const read = editorReadAction(entry);
    const ids = [latest[action + ":" + ch + variant], read && latest[read + ":" + ch]].filter(Boolean);
    return ids.sort((a,b) => (history.get(b)?.sequence ?? 0) - (history.get(a)?.sequence ?? 0))[0];
  }
  const action = entry.actions[0];
  const selected = ["read", "output"].includes(entry.editor) || (entry.editor === "workflow" && entry.key !== "software-sequence");
  return context?.latest_results?.[selected ? action + ":" + $("channel").value : action];
}

function resultKind(job) {
  return classifyResult(job, editorConfigureActions, dualAndArbitraryActions);
}

function latestContextReason() {
  if (hostInvalid) return "stale_host";
  if (!context || pending || syncing || contextUncertain || mutationUncertain
      || active?.action === "identify" || terminal.has(active?.status)) {
    return "latestContextUnconfirmed";
  }
  return "";
}

function operatorValue(key,value,owner = {}) {
  if (value == null) return "—";
  if (key === "function" || key === "waveform" || key === "carrier") return waveformLabel(value, language, commandByKey);
  if (key === "advanced_mode") return advancedLabel(value,owner.settings);
  if (key === "internal_function") {
    const shape = String(value).toUpperCase();
    if (["NRAMP","DOWNRAMP","UPRAMP"].includes(shape))
      return SettingsEditor.option(shape === "UPRAMP" ? "up-ramp" : "down-ramp",language === "zh-TW");
    return waveformLabel(value, language, commandByKey);
  }
  if (key === "amplitude_unit") return voltageUnit(value) || t("unknown");
  if (key === "phase_unit") return ({DEG:localText("Degrees","度"),RAD:localText("Radians","弧度")})[String(value).toUpperCase()] ?? t("unknown");
  if (key === "count" && value === "infinite") return localText("Infinite","無限");
  if (key === "sync_mode" && value === "marker") return localText("Marker","標記");
  if (key === "load" || key === "load_ohm") return loadLabel(value, language);
  if (key === "amplitude") return engineeringValue(value,voltageUnit(owner.amplitude_unit));
  if (key === "amplitude_vpp") return engineeringValue(value,"Vpp");
  if (key === "channel" || key.endsWith("_channel")) return Number.isInteger(value) ? "CH"+value : value === "all" ? localText("All channels","全部通道") : t("unknown");
  if (key === "output_state" || key === "sync_state" || key.endsWith("_output_state")) return ["on","off"].includes(value) ? t(value) : t("unknown");
  if (typeof value === "boolean") {
    if (key.endsWith("_enabled") || key === "enabled") return SettingsEditor.option(String(value),language === "zh-TW");
    return localText(value ? "Yes" : "No",value ? "是" : "否");
  }
  if (typeof value === "number") {
    return engineeringValue(value, numericUnit(key, owner));
  }
  if (typeof value !== "string") return "—";
  if (key === "code" || key === "error_code") return /^-?\d+$/.test(value) ? value : Object.hasOwn(en,value) ? t(value) : localText("See Result Detail","請查看結果明細");
  if (["name","waveform_name","sequence_name","segment","pattern"].includes(key)) return value;
  if (key === "action" || key === "current_action") {
    const label=historyLabel(value);
    return label === value && !Object.hasOwn(en,value) ? localText("See Result Detail","請查看結果明細") : label;
  }
  const normalized=value.toLowerCase();
  // Result enum labels must not reuse input captions such as Offset (V).
  if (normalized === "offset") return localText("Offset","偏移");
  if (Object.hasOwn(en,value)) return t(value);
  const option=SettingsEditor.option(normalized,language === "zh-TW");
  if (option !== normalized) return option;
  if (["ch1","ch2"].includes(normalized)) return normalized.toUpperCase();
  const known={on:["ON","開啟"],off:["OFF","關閉"],none:["None","無"],ratio:["Ratio","比例"],offset:["Offset","偏移"],
    inv:["Inverted","反相"],highz:["High Z","High Z"],vpp:["Vpp","Vpp"],vrms:["Vrms","Vrms"],dbm:["dBm","dBm"],invert:["Inverted","反相"],
    available:["Available","可用"],stale:["Stale","已過期"],error:["Error","錯誤"],completed:["Completed","已完成"],
    planned:["Planned","已規劃"],cw:["Continuous","連續"],counted:["Counted burst","計數突發"],gated:["Gated burst","閘控突發"]};
  return Object.hasOwn(known,normalized) ? localText(...known[normalized]) : localText("See Result Detail","請查看結果明細");
}
function resultLine(root,label,value) {
  const line=document.createElement("div"); line.className="result-value";
  const name=document.createElement("span"); name.className="muted"; name.textContent=label;
  const cell=document.createElement("span"); cell.textContent=value;
  line.append(name,cell); root.append(line);
}
function resultMessage(root,message,cls="result-summary-message") {
  const note=document.createElement("p"); note.className=cls; note.textContent=message; root.append(note);
}
// Only use explicit carrier evidence belonging to the displayed observation.
function resultCarrier(data, action) {
  const waveform = waveformEntry(data) ?? waveformEntry({function: data?.carrier});
  if (waveform) return waveform;
  const match = /^configure-(sine|square|ramp|triangle|pulse|dc|noise|prbs)$/.exec(action ?? "");
  return match?.[1];
}
function readbackCarrier(record, key) {
  if (!key?.endsWith(":advanced") || !sourceCurrent(record,key)) return undefined;
  const basicKey = key.replace(/:advanced$/, ":basic");
  const basic = context?.readback?.[basicKey];
  // The Host invalidates contradictory carrier/advanced observations. Never
  // borrow a stale companion, a different channel, a draft or later job data.
  return sourceCurrent(basic,basicKey) ? resultCarrier(basic.data) : undefined;
}
function resultValues(value,job = null,carrier = undefined) {
  const root=document.createElement("div"); root.className="result-values";
  if (job?.action === "trigger") {
    resultMessage(root,job.mode === "dry-run" || value.executed === false
      ? localText("Trigger plan prepared; no trigger was sent.","已建立觸發計畫，未送出觸發。")
      : localText("Bus trigger sent. This does not confirm playback completion.","匯流排觸發已送出；不代表波形播放已完成。"));
    return {root};
  }
  if (job?.action === "read-errors") {
    const errors=Array.isArray(value.errors)?value.errors:null;
    resultMessage(root,errors === null ? localText("Error queue read completed.","錯誤佇列讀取完成。")
      : errors.length ? localText("Instrument errors found.","偵測到儀器錯誤。")
      : value.empty_confirmed === true ? localText("No instrument errors found.","未偵測到儀器錯誤。")
      : localText("No errors returned; queue not confirmed empty.","未讀到錯誤，但尚未確認佇列清空。"));
    if(errors) resultLine(root,localText("Error count","錯誤數量"),String(errors.length));
    if(value.empty_confirmed != null) resultLine(root,localText("Error queue","錯誤佇列"),value.empty_confirmed ? localText("Confirmed empty","已確認清空") : localText("Not confirmed empty","尚未確認清空"));
    if(value.limit_reached === true) resultMessage(root,localText("Read limit reached. More errors may remain.","已達讀取上限，可能仍有其他錯誤。"),"error");
    for(const [index,error] of (errors??[]).slice(0,100).entries()) resultLine(root,localText("Error code ","錯誤代碼 ")+(index+1),typeof error?.code === "number"?String(error.code):localText("See Result Detail","請查看結果明細"));
    return {root};
  }
  if(job?.action === "identify") {
    resultMessage(root,localText("Instrument identification completed.","儀器辨識完成。"));
    if (value.refresh?.ok===false) resultMessage(root,t("refreshFailed"),"error");
    return {root};
  } else if(job && WorkflowEditor.actions.has(job.action)) {
    resultMessage(root,job.mode === "dry-run" || value.status === "planned"
      ? localText("Workflow plan prepared; no instrument operation was executed.","已建立工作流程計畫，未執行儀器操作。")
      : localText("Workflow result","工作流程結果"));
  } else if(job) {
    const kind=resultKind(job);
    resultMessage(root,historyLabel(job)+" · "+t(kind??"readback"));
  }
  if (value.ok===false || value.complete===false) resultMessage(root,t("readbackPartial"),"error");
  let omitted=false;
  function visit(data,depth=0,group="",inheritedCarrier=undefined,countedBurst=false) {
    if(!data || typeof data !== "object" || depth>8) return;
    const currentCarrier = resultCarrier(data,data.action ?? (depth === 0 ? job?.action : undefined)) ?? inheritedCarrier;
    for(const [key,val] of Object.entries(data)) {
      if(presentationHidden.has(key) && !(["empty_confirmed","limit_reached"].includes(key) && Object.hasOwn(data,"error_codes"))) continue;
      if(val == null && !["output_state","sync_state","confirmed_output_state","off_confirmed"].includes(key)) continue;
      const label=operatorField(language, key,data);
      if(key==="refresh" || key==="sources") {
        const sources=key==="refresh"?val?.sources:val;
        if(key==="refresh" && val?.ok===false) resultMessage(root,t("refreshFailed"),"error");
        if(sources && typeof sources==="object") for(const [source,record] of Object.entries(sources)) {
          const name=operatorField(language, source);
          if(!name) {omitted=true;continue;}
          if(record?.state) resultLine(root,name,operatorValue("state",record.state,record));
          if(record?.data && (!job || key==="sources")) {
            const basic = source.endsWith(":advanced") ? sources[source.replace(/:advanced$/, ":basic")] : undefined;
            const companion = record.state === "available" && basic?.state === "available" ? resultCarrier(basic.data) : undefined;
            visit(record.data,depth+1,name,companion);
          }
          if(record?.error) resultMessage(root,localText("Some status values could not be read.","部分狀態無法讀取。"),"error");
        }
        continue;
      }
      if(key==="error" && val && typeof val==="object") {
        resultMessage(root,typeof val.code==="string"&&Object.hasOwn(en,val.code)?t(val.code):localText("An operation error occurred. See Result Detail.","操作發生錯誤，請查看結果明細。"),"error");continue;
      }
      if(!label && !presentationGroups.has(key)) {omitted=true;continue;}
      let title=group ? group+" / "+(label??localText("Settings","設定")) : (label??localText("Settings","設定"));
      if(job?.mode==="dry-run" && ["output_state","sync_state","requested_output_state"].includes(key)) title=localText("Planned ","規劃")+title;
      const burstCount = key === "count" && (data.burst_mode === "counted" || countedBurst);
      const countUnit = currentCarrier === "prbs" ? "bits"
        : ["sine","square","ramp","triangle","pulse","arbitrary-waveform"].includes(currentCarrier) ? "cycles" : undefined;
      if(burstCount) title=(group?group+" / ":"")+(countUnit === "bits" ? localText("Bit count","位元數")
        : countUnit === "cycles" ? localText("Cycle count","週期數") : localText("Count","計數"));
      if(Array.isArray(val)) {
        if(!val.length) {if(key==="errors") resultLine(root,title,localText("None","無"));continue;}
        if(key==="frequencies_hz") {
          resultLine(root,title,val.length+" "+localText("points","點"));
          for(const [index,num] of val.slice(0,100).entries()) resultLine(root,String(index+1),engineeringValue(num,"Hz"));
        } else if(["channels","affected_channels","attempted_channels","confirmed_off_channels","off_confirmed_channels","failed_channels"].includes(key)) {
          resultLine(root,title,val.map(n=>Number.isInteger(n)?"CH"+n:t("unknown")).join(" / "));
        } else if(key==="names") resultLine(root,title,val.slice(0,100).filter(n=>typeof n==="string").join(", "));
        else if(key==="error_codes") resultLine(root,title,val.slice(0,100).map(n=>typeof n==="number"?String(n):t("unknown")).join(", "));
        else if(key==="errors") {
          resultMessage(root,localText("Errors occurred; review the affected channels and Result Detail.","發生錯誤；請確認受影響通道及結果明細。"),"error");
          for(const [index,item] of val.slice(0,100).entries()) if(item && typeof item==="object") visit(item,depth+1,title+" "+(index+1));
        }
        else if(key==="steps"||key==="segments"||key==="results") {
          resultLine(root,title,String(val.length));
          for(const [index,item] of val.slice(0,100).entries()) if(item && typeof item==="object") visit(item,depth+1,title+" "+(index+1));
        } else {omitted=true;}
        if(val.length>100) resultMessage(root,localText("Showing first 100 entries; see Result Detail for all.","顯示前 100 筆；完整資料請查看結果明細。"),"muted");
      } else if(val && typeof val==="object") {
        if(key==="output_states") for(const [channel,state] of Object.entries(val)) {if(/^\d+$/.test(channel))resultLine(root,"CH"+channel+" · "+localText("Output","輸出"),operatorValue("output_state",state,val));}
        else if(key==="channel_status" || key==="channel_results") for(const [channel,item] of Object.entries(val)) {if(/^\d+$/.test(channel))visit(item,depth+1,"CH"+channel);}
        else if(presentationGroups.has(key)) {
          const sameOperation = ["data","settings","parameters","arguments","result","burst"].includes(key);
          visit(val,depth+1,["data","settings","parameters","arguments","result"].includes(key)?group:title,
            sameOperation ? currentCarrier : undefined,key === "burst" && Object.hasOwn(val,"count"));
        } else omitted=true;
      } else if(label) resultLine(root,title,burstCount && val === "infinite"
        ? countUnit === "bits" ? localText("Infinite bits","無限位元") : countUnit === "cycles" ? localText("Infinite cycles","無限週期") : localText("Infinite","無限")
        : operatorValue(key,val,data));
    }
  }
  visit(value,0,"",carrier);
  if(omitted) resultMessage(root,t("operationDetails"),"muted");
  return {root};
}
// Readback can exist independently of a retained Job. Offer its exact safe
// snapshot in the same Result Detail panel, not as inline engineering JSON.
function detailReadbackLabel(source) {
  return source === "sync" ? localText("Sync settings","同步設定")
    : source === "topology" ? localText("Dual channel status","雙通道狀態") : valueLabel(source, language) ?? source;
}
function renderDetailReadbackSources() {
  const select = $("detail-readback-source");
  const choices = Object.entries(context?.readback ?? {}).filter(([, record]) => record.data || record.error)
    .map(([key, record]) => [key, detailReadbackLabel(key) + " · " + sourceLabel(record, key)]);
  replaceOptions(select, [["", t("chooseReadback")], ...choices], "");
  select.disabled = hostInvalid || !choices.length;
}
function showContextReadback(source) {
  const record = context?.readback?.[source];
  if (hostInvalid || !(record?.data || record?.error)) return;
  ++detailRequest;
  shownJob = null;
  shownDetailSummary = {readbackSource:source, mode:context.mode, modelId:currentModel()?.model_id,
    completedAt:record.last_success_at ?? record.attempted_at,
    readbackState:sourceCurrent(record,source)?"available":record.data?"stale":"failed"};
  $("result").textContent = JSON.stringify(record,null,2);
  copyStatusKey = "";
  renderDetailSummary();
  $("result-panel").hidden = false;
  $("result-panel").open = true;
}
function renderSystemInformation(container,model,job=null) {
  const grid=document.createElement("div"); grid.className="system-info-grid";
  const instrument=document.createElement("div"), connection=document.createElement("div");
  for(const [block,label] of [[instrument,localText("Instrument","儀器資訊")],[connection,localText("Connection","連線資訊")]]) {
    const heading=document.createElement("h4"); heading.textContent=label; block.append(heading);
  }
  const trusted = initialized && !hostInvalid && !contextUncertain && !mutationUncertain;
  const live = context?.mode === "live";
  const identified = live ? trusted && Boolean(context?.detected_model) : Boolean(model);
  resultLine(instrument,live?localText("Detected model","偵測型號"):job?localText("Simulated model","模擬型號"):localText("Planning model","規劃型號"),identified?model?.display_name??t("noIdentifiedDevice"):t("noIdentifiedDevice"));
  resultLine(instrument,localText("Channels","通道數量"),displayValue(job?.result?.channel_count ?? (identified?model?.capabilities.channel_count:null)));
  resultLine(instrument,localText("Identity","辨識狀態"),context?.mode==="live"
    ? context.detected_model && !contextUncertain && !mutationUncertain ? t("identityConfirmed") : t("identityUnconfirmed")
    : t(context?.mode??"unknown"));
  resultLine(connection,t("mode"),t(context?.mode??"unknown"));
  if(context?.mode==="live") {
    resultLine(connection,t("resource"),context.resource||t("noResource"));
    resultLine(connection,t("backend"),context.backend==="@py"?"PyVISA-py":"System VISA");
    const transport=job?.result?.transport;
    resultLine(connection,t("connection"),({usb:"USB",tcpip:"TCPIP (LAN)"})[transport]??"—");
    if($("resource").value.trim()!==context.resource) resultMessage(connection,localText("Unconfirmed resource edit; shown information belongs to the previous selection.","資源編輯尚未確認；此資訊屬於先前選取的儀器。"),"muted");
  }
  resultLine(connection,t("lastRead"),displayTime(job?.completed_at));
  grid.append(instrument,connection);container.append(grid);
}

function evidenceScope() {
  return JSON.stringify([hostId,context?.revision,context?.mode,context?.planning_model,context?.detected_model,
    selectedCategory,selectedCommand,$("channel").value]);
}
function sameData(left,right) {
  if (Object.is(left,right)) return true;
  if (!left || !right || typeof left!=="object" || typeof right!=="object" || Array.isArray(left)!==Array.isArray(right)) return false;
  const keys=Object.keys(left);
  return keys.length===Object.keys(right).length && keys.every(k=>Object.hasOwn(right,k)&&sameData(left[k],right[k]));
}
function observationTime(stamp) {
  // Preserve the sub-millisecond precision of Host ISO timestamps.
  const ms=Date.parse(stamp);
  const fraction=typeof stamp==="string" ? stamp.match(/\.(\d+)/)?.[1] ?? "" : "";
  return ms*1000+Number(fraction.padEnd(6,"0").slice(3,6));
}
// Readback and job evidence share the result container, not a data store.
function workspaceEvidence(entry) {
  if (!entry || context?.mode === "dry-run") return [];
  if (entry.category === "dual-channel" && currentModel()?.capabilities.channel_count !== 2) return [];
  const records = context?.readback ?? {};
  const ch = $("channel").value || "1";
  let keys = [];
  if (SettingsEditor.isEditor(entry)) {
    keys = editorSourceKeys(entry);
    if ((keys[0]?.endsWith(":waveform") || keys[0]?.endsWith(":output")) && !sourceCurrent(records[keys[0]], keys[0])) {
      keys = [ch + ":basic", ...keys];
    }
    if (entry.key === "tracking") keys.push("topology");
  } else if (entry.category === "dual-channel") {
    keys = ["topology"];
    if (entry.key !== "dual-channel-status") {
      for (const n of [1,2]) {
        const full = n + ":waveform";
        keys.push(sourceCurrent(records[full],full) ? full : n + ":basic", n + ":advanced");
      }
    }
  } else if (entry.category === "arbitrary") {
    keys = [ch + ":catalog"];
    if (entry.key !== "arbitrary-memory") keys.push(ch + ":basic", ch + ":advanced");
  } else {
    const key = workspaceSourceKey(entry);
    if (key) keys = [key];
  }
  return [...new Set(keys)].map(key => [key,records[key]]);
}
// Basic and Waveform are independent observations. Summarize matching fields
// only when both still belong to the same successful selected-channel read.
function readSettingsPresentation(job, evidence) {
  const ch = $("channel").value || "1";
  const basicKey = ch + ":basic", waveKey = ch + ":waveform";
  if (job.action !== "read-settings" || job.status !== "finished" || job.error
      || job.result?.ok !== true || job.result?.complete !== true
      || Number(job.channel) !== Number(ch) || latestJobId() !== job.job_id
      || !evidence.some(([key]) => key === waveKey)) return {evidence};
  const sources = job.result.sources ?? {};
  const basic = context?.readback?.[basicKey], wave = context?.readback?.[waveKey];
  if (basic && sources[basicKey] && !evidence.some(([key]) => key === basicKey))
    evidence = [[basicKey,basic], ...evidence];
  const matches = (key,record) => {
    const source = sources[key];
    const start = observationTime(job.created_at), end = observationTime(job.completed_at);
    const attempted = observationTime(record?.attempted_at), observed = observationTime(record?.last_success_at);
    return sourceCurrent(record,key) && !record.error && source?.state === "available" && !source.error
      && (record.context_revision === job.context_revision
        || (record.context_revision == null && job.context_revision === context?.revision))
      && Number.isFinite(attempted) && Number.isFinite(observed)
      && attempted >= start && observed >= attempted && observed <= end
      && source.attempted_at === record.attempted_at && source.last_success_at === record.last_success_at
      && sameData(source.data,record.data);
  };
  if (!matches(basicKey,basic) || !matches(waveKey,wave)) return {evidence};
  const left = basic.data, right = {...wave.data.settings, function:wave.data.function};
  if (Number(left.channel) !== Number(ch) || Number(wave.data.channel) !== Number(ch)
      || !left.function || left.function !== right.function) return {evidence};
  // Compare raw values, not rounded display strings. Never collapse a batch
  // with contradictory comparable settings, or equate amplitudes in different units.
  const comparable = ["function","frequency_hz","amplitude","amplitude_unit","offset_v",
    "output_state","load","bandwidth_hz","bit_rate_bps","sample_rate_hz"];
  const shared = comparable.filter(key => left[key] != null && right[key] != null);
  if (shared.some(key => !sameData(left[key],right[key]))) return {evidence};
  const fields = shared.filter(key => !["amplitude","amplitude_unit"].includes(key)
    || (left.amplitude != null && right.amplitude != null && left.amplitude_unit
      && left.amplitude_unit === right.amplitude_unit));
  return {evidence, sharedBasic:{key:basicKey,fields}};
}
function renderCurrentEvidence(panel, entry, evidence, sharedBasic = null) {
  if (evidence.length) panel.append(createNode("h4",t("currentReadback"),"workspace-evidence-heading"));
  for (const [key,record] of evidence) {
    const block = document.createElement("div"); block.className = "workspace-evidence";
    const heading = document.createElement("p"); heading.className = "muted";
    const availability = sourceLabel(record,key);
    heading.textContent = detailReadbackLabel(key) + " · " + t("readback") + " · " + availability
      + (record?.last_success_at ? " · " + t("lastRead") + ": " + displayTime(record.last_success_at) : "");
    block.append(heading);
    if (record?.error) resultMessage(block,t("readbackPartial"),"error");
    if (key.endsWith(":catalog") && entry?.category === "arbitrary") {
      if(entry.key!=="arbitrary-memory")renderArbitraryCatalog(block,Number(key.split(":")[0]),{summary:false});
    } else if (key === "topology" && entry?.key === "dual-channel-status") {
      renderDualChannelStatus(block);
    } else if (record?.data) {
      const {channel,...data} = record.data;
      if (sharedBasic?.key === key && sharedBasic.fields.length) {
        const labels = sharedBasic.fields.filter(field => field !== "amplitude_unit")
          .map(field => operatorField(language, field,data)).filter(Boolean);
        for (const field of sharedBasic.fields) delete data[field];
        resultMessage(block,localText("Matching fields shown once under Waveform: ","相符欄位統一顯示於波形讀回：")
          + labels.join(", "),"muted");
      }
      block.append(resultValues(data,null,readbackCarrier(record,key)).root);
    }
    panel.append(block);
  }
}
function latestDisplay(job, evidence) {
  const original = {...job.result,...(job.error?{error:job.error}:{})};
  const start = observationTime(job.created_at), end = observationTime(job.completed_at);
  const directKeys = {
    status: "basic", "readback-advanced": "advanced", "readback-waveform": "waveform",
    "readback-output": "output", "readback-sync": "sync", "list-arbitrary-memory": "catalog",
    "dual-channel-status": "topology",
  };
  const direct = directKeys[job.action];
  const directKey = ["sync","topology"].includes(direct) ? direct : direct && job.channel + ":" + direct;
  // The Host's latest-result reference already scopes the job to the current
  // selection and Live identification generation. Authorization alone advances
  // the context revision without replacing readback or the retained job.
  const sameScope = latestJobId() === job.job_id && job.status === "finished" && !job.error;
  const sameObservationScope = record => record?.context_revision === job.context_revision
    || (record?.context_revision == null && job.context_revision === context?.revision);
  const sameDirect = sameScope && evidence.some(([key,record]) => {
    const time=observationTime(record?.last_success_at);
    return key === directKey && sourceCurrent(record,key) && sameObservationScope(record) && Number.isFinite(time)
      && time>=start && time<=end && sameData(record.data,job.result);
  });
  if (sameDirect) return null;
  // Suppress only observations proven to be the same. Identical values from
  // a separate read (even within the same millisecond) remain separate.
  for (const parent of ["refresh","sources"]) {
    const batch = parent === "refresh" ? original.refresh : original;
    if (!batch?.sources || typeof batch.sources !== "object") continue;
    const sources = {...batch.sources};
    let changed = false;
    for (const [key,source] of Object.entries(sources)) {
      const record = evidence.find(([name]) => name === key)?.[1];
      if (!sameScope || !sourceCurrent(record,key) || !sameObservationScope(record) || !source?.last_success_at
          || source.last_success_at !== record.last_success_at || source.attempted_at !== record.attempted_at
          || source.state !== "available" || source.error || !sameData(source.data,record.data)) continue;
      delete sources[key]; changed = true;
    }
    if (changed) {
      if (parent === "refresh") original.refresh = {...batch,sources};
      else original.sources = sources;
    }
  }
  return original;
}
function latestTriggerId(entry) {
  if (entryReason(entry)) return undefined;
  const applicable = entry?.key === "native-sequence" || (SettingsEditor.isEditor(entry) && editorDraft
    && SettingsEditor.fields(entry,editorCarrier,editorDraft.values,currentModel(),context?.mode,Number($("channel").value || 1))
      .some(spec=>spec.key==="trigger_source" && spec.options.includes("bus")));
  return applicable ? context?.latest_results?.trigger : undefined;
}
function renderLatest() {
  const panel = $("latest-result"), entry = commandByKey.get(selectedCommand);
  $("latest-result-panel").hidden = !entry;
  const workflow=entry?.editor==="workflow";
  $("latest-result-title").textContent=workflow?localText("Latest Result","最新結果"):t("latestResult");
  const reason = latestContextReason();
  $("workflow-review-result").hidden=!workflow||Boolean(reason)||!currentModel();
  if (reason || !entry) {
    if (selectedCommand === "information") {
      $("workspace-info").replaceChildren();
      renderSystemInformation($("workspace-info"),currentModel());
    }
    ++latestRequest; latestPending = null;
    panel.textContent = reason ? t(reason) : "—";
    return;
  }
  const evidence = workspaceEvidence(entry);
  const settingsId = latestJobId(), triggerId = latestTriggerId(entry);
  panel.replaceChildren();
  if(workflow)panel.append(createNode("h4",t("latestResult"),"workspace-evidence-heading"));
  const present = settingsId && history.get(settingsId);
  const trigger = triggerId && history.get(triggerId);
  let presentation = {evidence};
  if (present?.result) {
    if (present.action === "system-information-snapshot") {
      $("workspace-info").replaceChildren();
      renderSystemInformation(panel,currentModel(),present);
      return;
    }
    const heading = document.createElement("p");
    heading.className = "muted";
    heading.textContent = t(resultKind(present)) + " · " + [t(present.mode), displayModel(present.model_id),
      jobChannelLabel(present), displayTime(present.completed_at)].filter(Boolean).join(" · ");
    panel.append(heading);
    presentation = readSettingsPresentation(present,evidence);
    const display = latestDisplay(present,presentation.evidence);
    if (display) panel.append(resultValues(display,present).root);
  }
  if (trigger?.result) {
    panel.append(createNode("h4",localText("Bus Trigger (instrument-wide)","軟體觸發（全儀器）"),"workspace-evidence-heading"));
    panel.append(createNode("p",[t(resultKind(trigger)),t(trigger.mode),displayModel(trigger.model_id),displayTime(trigger.completed_at)].join(" · "),"muted"));
    panel.append(createNode("p",localText("Instrument-wide operation; playback completion is not confirmed.","全儀器操作；未確認播放完成。"),"muted"));
    panel.append(resultValues({...trigger.result,...(trigger.error?{error:trigger.error}:{})},trigger).root);
  }
  const missing = [...new Set([settingsId && !present?.result ? settingsId : null,
    triggerId && !trigger?.result ? triggerId : null].filter(Boolean))];
  if (!settingsId && !triggerId && !evidence.some(([,record])=>record)) panel.append(createNode("p",t("noResult"),"muted"));
  if (settingsId || evidence.some(([,record])=>record) || entry.category === "arbitrary") {
    renderCurrentEvidence(panel,entry,presentation.evidence,presentation.sharedBasic);
  }
  if (!settingsId && entry.key === "information") {
    $("workspace-info").replaceChildren();
    renderSystemInformation($("workspace-info"),currentModel());
  }
  if (!missing.length) { ++latestRequest; latestPending = null; return; }
  // Independent lookups: one missing result must not hide its companion.
  // A normal later observation may retry; our own render must not loop.
  const key = JSON.stringify([settingsId,triggerId]);
  if (latestPending?.key !== key) {
    latestPending = {key, ticket: ++latestRequest, pending: new Set(), failed: new Set()};
  }
  const batch = latestPending;
  const current = id => batch.ticket === latestRequest && latestPending === batch
    && !latestContextReason()
    && [latestJobId(),latestTriggerId(commandByKey.get(selectedCommand))].includes(id);
  for (const id of missing) {
    const label = id === triggerId ? localText("Bus Trigger (instrument-wide)","軟體觸發（全儀器）")
      : triggerId ? localText("Settings result","設定結果") : "";
    panel.append(createNode("p",[label,batch.failed.has(id) ? t("latestUnavailable") : "—"].filter(Boolean).join(" · "),"muted"));
    if (batch.pending.has(id) || batch.failed.has(id)) continue;
    batch.pending.add(id);
    const finish = detail => {
      batch.pending.delete(id);
      if (current(id)) {
        if (detail?.job_id === id && terminal.has(detail.status) && detail.result) {
          rememberJob(detail);
          if (!history.get(id)?.result) batch.failed.add(id);
          renderHistory();
        } else batch.failed.add(id);
        renderLatest();
      }
      if (latestPending === batch && !batch.pending.size) latestPending = null;
    };
    readJobDetail(id).then(finish,() => finish(null));
  }
}

function workspaceSourceKey(entry) {
  const channel = $("channel").value;
  if (entry?.editor === "read") return channel + (entry.key === "status" ? ":basic" : ":advanced");
  if (entry?.editor === "dual") return "topology";
  if (entry?.category === "arbitrary") return channel + ":catalog";
  if (entry?.editor === "output") return channel + ":basic";
  return undefined;
}





/* Dual channel and arbitrary workspaces share the host's existing foreground
 * operation, observation, draft, and preview controls. No navigation I/O. */
function validArbitraryName(value) { return typeof value === "string" && /^[A-Za-z][A-Za-z0-9_]{0,11}$/.test(value); }
function isFiniteNumber(value) { return typeof value === "number" && Number.isFinite(value); }
function selectedChannelNumber() { return Number($("channel").value || 1); }
function arbitraryBaseName(value) { return String(value).split(/[:/\\\\]/).at(-1).replace(/\.(arb|barb|seq)$/i, ""); }
function arbitraryCatalog(channel = selectedChannelNumber()) {
  const key = channel + ":catalog", record = context?.readback?.[key];
  return sourceCurrent(record,key) ? record.data : null;
}
function arbitraryCatalogNames(catalog) {
  // Keep the bounded Core list honest; verified uploads outside a truncated
  // list are separately identified by the host's current sample provenance.
  const names = catalog?.names ?? [];
  const listed = new Set(names);
  // Preserve raw multiplicity: Core rejects even identical repeated entries.
  // Only suppress overlap between the list and supplemental upload evidence.
  return [...names, ...(catalog?.catalog_truncated
    ? Object.keys(catalog.known_segments ?? {}).filter(name => !listed.has(name)) : [])];
}
function matchArbitraryName(catalog, name, waveOnly = true) {
  if (!validArbitraryName(name)) return null;
  const matches = arbitraryCatalogNames(catalog).filter(value => arbitraryBaseName(value).toLowerCase() === name.toLowerCase()
    && (!waveOnly || !/\.seq$/i.test(value)));
  return matches.length === 1 ? matches[0] : null;
}
function arbitrarySegment(catalog, name) {
  const match = matchArbitraryName(catalog,name);
  return match ? catalog.known_segments?.[match] ?? null : null;
}
function reconcileLiveCsvUploads(next, jobs) {
  for (const draft of drafts.values()) {
    const upload = draft.uploaded;
    if (!upload) continue;
    const job = jobs.find(item => item.job_id === upload.jobId);
    // If the upload aged out, a newer Clear may also have aged out.
    if (next.mode !== "live" || next.revision !== upload.revision
        || !job || job.status === "failed" || job.status === "cancelled") {
      draft.uploaded = null;
      continue;
    }
    const invalidated = jobs.some(item => item.sequence > job.sequence && item.mode === "live"
      && item.context_revision === upload.revision && (item.status === "finished" || item.status === "failed")
      && (item.action === "identify" || (item.action === "clear-arbitrary-memory" && item.channel === upload.channel)));
    upload.confirmed = job.status === "finished";
    const record = next.readback?.[upload.channel + ":catalog"];
    const missing = upload.confirmed && record?.state === "available" && record.data
      && !record.data.catalog_truncated && !matchArbitraryName(record.data, upload.name);
    if (invalidated || missing) draft.uploaded = null;
  }
}
function arbitraryPlayback(name = "WAVE_A") {
  return {name, sample_rate_hz: 1e6, amplitude_vpp: .1, offset_v: 0, load: "50"};
}
function dualReadbackOnly(entry) {
  return ["dual-channel-status","group-output","phase-sync"].includes(entry.key);
}
function dualAndArbitraryDefaults(entry) {
  return {
    mode: "ratio", ratio: 1, offset_hz: 0, reference_channel: 1, update_channel: 1, frequency_hz: 1000,
    amplitude_vpp: .1, offset_v: 0, receiver: 1, combine: "none", tracking: "on",
    source: "csv", playback: arbitraryPlayback(), builtin: "EXP_RISE", memory: "",
    file:null,uploaded:null,confirmClear:false,clearExpanded:false,previewOperation:entry.key==="voltage-coupling"?"update":"enable",
    document: {version: 1, ...arbitraryPlayback("TEST_SEQ"), trigger_source: "bus",
      steps: [{waveform: "", play_control: "once"}]}, expanded: new Set(),
    preview: {source: dualReadbackOnly(entry) ? "readback" : "draft",
      view: entry.key === "arbitrary-waveform" ? "normalized" : "stacked", auto: true, range: null},
  };
}
// Keep the current workflow draft reachable while it owns staged CSV tokens.
function rememberDraft(key, value) {
  drafts.delete(key); drafts.set(key,value);
  if (drafts.size > draftLimit) {
    const evict = [...drafts].find(([candidate, draft]) => candidate !== key &&
      !(draft.action === "run-software-sequence" && draft.steps?.some(
        step => step.file?.token && step.file.revision === context?.revision)));
    if (evict) drafts.delete(evict[0]);
  }
}

function dualAndArbitraryDraft(entry) {
  const key = "stage4:" + JSON.stringify(draftScope(entry));
  let value = drafts.get(key);
  if (!value) value = dualAndArbitraryDefaults(entry);
  if (context) {
    rememberDraft(key,value);
  }
  return value;
}
function createNode(tag, text, cls = "") {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function workspaceSection(panel, title) {
  const part = createNode("div", null, "stage4-section");
  part.append(createNode("h3", title));
  const fields = createNode("div", null, "fields"); part.append(fields);
  panel.append(part); return {part, fields};
}
function workspaceNote(parent, enText, zhText) {
  const note = createNode("p", localText(enText,zhText), "muted"); parent.append(note); return note;
}
function workspaceField(parent, owner, key, title, options = {}) {
  const {choices, numeric, units, rebuild = false, dynamicChoices = false, id = "stage4-" + key, min, max, step} = options;
  const label = createNode("label");
  title = SettingsEditor.fixedLabel(title,units);
  label.append(createNode("span",title));
  const control = createNode(choices ? "select" : "input");
  control.id = id;
  const [,factor] = SettingsEditor.fixedUnit(units);
  if (choices) replaceOptions(control,choices.map(([v,label]) => [String(v),label]),String(owner[key] ?? ""));
  else {
    control.type = numeric ? "number" : "text";
    const updateConstraints = () => {
      if (!numeric) return;
      control.step = step == null || step === "any" ? "any" : String(SettingsEditor.scaleDecimal(step,factor,true));
      if (min != null) control.min = String(SettingsEditor.scaleDecimal(min,factor,true));
      if (max != null) control.max = String(SettingsEditor.scaleDecimal(max,factor,true));
    };
    updateConstraints();
    control.value = owner[key] === undefined || owner[key] === "" ? "" :
      numeric ? String(SettingsEditor.scaleDecimal(owner[key],factor,true)) : String(owner[key]);
    control.addEventListener("wheel", preventNumericWheel, {passive:false});
  }
  control.addEventListener(choices ? "change" : "input", () => {
    if (control.disabled||lockReason()||entryReason(commandByKey.get(selectedCommand))) return;
    if(selectedCommand==="tracking" && activeWorkspaceDraft?.preview.source==="draft" &&
        activeWorkspaceDraft.previewOperation==="enable" && ["reference_channel","tracking"].includes(key) &&
        ["on","inv"].includes(trackingModeFromReadbacks([1,2].map(ch =>
          context?.readback?.topology?.data?.channel_status?.[ch]?.tracking))))
      activeWorkspaceDraft.previewOperationExplicit=true;
    owner[key] = choices ? (dynamicChoices ? control.value
      : choices.find(([v]) => String(v) === control.value)?.[0])
      : numeric ? control.value === "" ? "" : SettingsEditor.scaleDecimal(control.value,factor) : control.value;
    if (rebuild) { renderWorkspace(); updateButtons(); focusVisible(id); }
    else { updateWorkspaceButtons(); updateSequencePreview(); drawDualAndArbitraryPreview(commandByKey.get(selectedCommand)); renderLatest(); }
  });
  label.append(control);
  const guidance = editorFieldHelp({key,units,type:numeric ? "number" : undefined,
    range:numeric && (min != null || max != null) ? [min ?? -Infinity,max ?? Infinity] : undefined});
  if (guidance.trim()) {
    const help = createNode("small",guidance.trim(),"field-help");
    help.id = "help-" + id; control.setAttribute("aria-label",title); control.setAttribute("aria-describedby",help.id); label.append(help);
  }
  workspaceControls.push(control); parent.append(label); return control;
}
function workspaceButton(parent, label, action, args, valid = () => true, cls = "secondary", handler = null) {
  const button = makeButton(label, () => {
    if (button.disabled || lockReason() || entryReason(commandByKey.get(selectedCommand)) || !valid()
        || (action && operationPrecondition(action,args?.()))) return;
    if (handler) return handler();
    return submitCommand(action, args());
  },cls);
  button.id = "stage4-button-" + (action ?? "local") + "-" + workspaceButtons.length;
  workspaceButtons.push({button,action,args,valid,label});
  parent.append(button); return button;
}
function updateWorkspaceButtons() {
  const entry = commandByKey.get(selectedCommand);
  if (!dualAndArbitraryKeys.has(entry?.key)) return;
  const lock = lockReason() || entryReason(entry);
  for (const control of workspaceControls) control.disabled = Boolean(lock);
  $("stage4-previewOperation").disabled = $("preview-operation-fields").hidden || Boolean(lock);
  const guidance = [];
  for (const {button,action,args,valid,label} of workspaceButtons) {
    const a = args?.();
    const base = lock || (action ? actionReason(action,a?.channel ?? null,a?.enabled) : "");
    const reason = (action ? operationPrecondition(action,a) : "") || (!valid() ? "draftInvalid" : "");
    applyReason(button, base || reason);
    if (!base && reason && action) guidance.push(label + ": " + t(reason));
  }
  for(const item of workspaceSwitches)updateStateSwitch(item);
  $("stage4-reason").textContent = guidance.join(" · ");
  $("stage4-reason").hidden = !guidance.length;
}
function workspaceStateSwitch(parent,entry,onLabel,offLabel,action,onArgs,offArgs,valid,handler=null) {
  const group=createNode("div",null,"state-action-group");
  const on=workspaceButton(group,onLabel,action,onArgs,valid,"primary",handler);
  const off=workspaceButton(group,offLabel,action,offArgs,()=>true,"danger");
  const read=()=>entryReason(entry)?"unknown":entry.key==="group-output"?groupOutputState():topologyState(entry.key.replace("-","_"));
  const item=newStateSwitch(group,"stage4-"+entry.key+"-toggle",on,off,()=>localized(entry),read);
  item.invalidOn=()=>!valid() || Boolean(operationPrecondition(action,onArgs()));
  workspaceSwitches.push(item);parent.append(group);
}
function workspaceActions(part) {
  const row = createNode("div",null,"row actions"); part.append(row); return row;
}
function workspaceHeaderActions() {
  const actions = $("workspace-extra-actions");
  actions.hidden = false;
  return actions;
}
function arbitraryFileInput(parent, labelText, kind, channel, complete, begin = null) {
  const label = createNode("label");label.append(createNode("span",labelText));
  if(kind==="sequence")label.className="native-json-picker";
  const input = createNode("input"); input.type = "file";
  if(kind==="sequence")input.className="sr-only";
  input.id = "stage4-file-" + kind;
  input.accept = kind === "csv" ? ".csv,text/csv" : ".json,application/json";
  const revision = context?.revision;
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    if (!file || context?.revision !== revision || channel !== selectedChannelNumber()
        || lockReason() || entryReason(commandByKey.get(selectedCommand))) return;
    const workspace = selectedCommand;
    const hadFocus = document.activeElement === input || document.activeElement === document.body;
    const sameWorkspace = () => context?.revision === revision && selectedCommand === workspace
      && channel === selectedChannelNumber();
    let redraw = false;
    // Allow choosing the same file again, including after a definite rejection.
    input.value = "";
    await perform(async () => {
      begin?.();
      redraw = Boolean(begin);
      updateWorkspaceButtons();
      const result = await api("/api/arbitrary/files/" + kind + "/" + channel + "?revision=" + revision,file);
      if (context.revision === revision) {
        complete(result,file.name,revision);
        redraw = true;
      }
    }, () => { /* A definite file rejection does not change the context. */ });
    if (!sameWorkspace() || hostInvalid) return;
    // Capture focus at response time, before replacing any DOM. A different
    // workspace must not be rebuilt just because this input has completed.
    const focused = document.activeElement;
    const pickerLostFocus = hadFocus && (focused === input || focused === document.body);
    const focusId = pickerLostFocus ? input.id : focused?.id;
    if (redraw) { renderWorkspace(); updateButtons(); }
    if (!lockReason() && (document.activeElement === focused || document.activeElement === document.body)) {
      const target = focusId ? document.getElementById(focusId) : null;
      if (target && !target.disabled && target !== document.activeElement) target.focus({preventScroll:true});
      else if (redraw && focusId && !target && document.activeElement === document.body) focusWorkspace();
    }
  });
  const help=createNode("small",kind==="csv"
    ? localText("Select a CSV of normalized waveform samples to inspect before upload.","選擇含正規化波形樣本的 CSV，上傳前先檢查。")
    : localText("Load sequence JSON into the local editor; no execution.","將序列 JSON 載入本地編輯器；不會執行。"),"field-help");
  help.id="help-"+input.id;input.setAttribute("aria-describedby",help.id);
  label.append(input,help); parent.append(label); workspaceControls.push(input);
}
function arbitraryPlaybackFields(fields, doc, prefix, name = true) {
  if (name) workspaceField(fields,doc,"name",localText("Name","名稱"),{id:prefix+"-name"});
  workspaceField(fields,doc,"sample_rate_hz",localText("Sample rate","取樣率"),{numeric:true,id:prefix+"-sample-rate",
    units:[["Sa/s",1],["kSa/s",1e3],["MSa/s",1e6],["µSa/s",1e-6]],min:1e-6,
    max:currentModel()?.capabilities.max_arbitrary_sample_rate_hz});
  workspaceField(fields,doc,"amplitude_vpp",localText("Amplitude (Vpp)","振幅 (Vpp)"),{numeric:true,id:prefix+"-amplitude"});
  workspaceField(fields,doc,"offset_v",localText("Offset (V)","偏移 (V)"),{numeric:true,id:prefix+"-offset"});
  workspaceField(fields,doc,"load",localText("Load","負載"),{choices:[["50","50 Ω"],["high-z","High Z"]],id:prefix+"-load"});
}
function arbitraryPlaybackArgs(d,channel) {
  return {...d.playback,channel,name:d.source==="builtin"?d.builtin:d.source==="memory"?d.memory:d.playback.name,
    ...(d.source==="builtin"?{load_builtin:true}:{})};
}
function validSampleRate(rate) {
  const maximum = currentModel()?.capabilities.max_arbitrary_sample_rate_hz;
  return isFiniteNumber(rate) && rate >= 1e-6 && (!isFiniteNumber(maximum) || rate <= maximum);
}
function validArbitraryPlayback(doc) {
  const envelope = currentModel()?.settings_metadata?.limits?.voltage_by_load?.[String(doc.load)];
  return validArbitraryName(doc.name) && validSampleRate(doc.sample_rate_hz)
    && isFiniteNumber(doc.amplitude_vpp) && doc.amplitude_vpp > 0 && isFiniteNumber(doc.offset_v)
    && ["50","high-z"].includes(doc.load)
    && (!envelope || (doc.amplitude_vpp >= envelope.amplitude_vpp[0]
      && doc.amplitude_vpp <= envelope.amplitude_vpp[1]
      && Math.abs(doc.offset_v)+doc.amplitude_vpp/2 <= envelope.peak_limit_v + 1e-12));
}
function knownSegmentNames(catalog) {
  const names = new Map();
  for (const item of arbitraryCatalogNames(catalog)) {
    if (/\.seq$/i.test(item)) continue;
    const name = arbitraryBaseName(item);
    if (!validArbitraryName(name)) continue;
    const key = name.toLowerCase();
    names.set(key,names.has(key) ? null : name);
  }
  return [...names.values()].filter(Boolean);
}
function arbitrarySegmentChoices(name, channel, names = knownSegmentNames(arbitraryCatalog(channel))) {
  const choices = [["",localText("Select segment","選擇波形")], ...names.map(n => [n,n])];
  // Preserve an edited/imported name even if its catalog is stale or it was
  // removed. An ambiguous name is not a confirmed waveform reference.
  if (name && !names.includes(name)) choices.push([name, name + (names.some(n=>n.toLowerCase()===name.toLowerCase())
    ? "" : " · " + localText("Not confirmed","未確認"))]);
  return choices;
}
function refreshSegmentControl(control, name, channel, names) {
  const choices = arbitrarySegmentChoices(name,channel,names);
  const options = Array.from(control.options ?? control.children);
  if (options.length !== choices.length || choices.some(([value,label],i) =>
    options[i]?.value !== value || options[i]?.label !== label)) {
    replaceOptions(control,choices,name);
  }
  if (control.value !== name) control.value = name;
}

let arbitraryMemoryControl = null;
let nativeSequenceControls = [];
let arbitraryCatalogPanel = null;
function refreshDualAndArbitraryReadback() {
  const entry = commandByKey.get(selectedCommand), d = activeWorkspaceDraft;
  if (!d || !entry || entryReason(entry)) return;
  if(entry.key==="arbitrary-memory"&&arbitraryCatalogPanel){
    arbitraryCatalogPanel.replaceChildren();renderArbitraryCatalog(arbitraryCatalogPanel,selectedChannelNumber());
  }
  if (arbitraryMemoryControl && entry.key === "arbitrary-waveform" && d.source === "memory") {
    refreshSegmentControl(arbitraryMemoryControl,d.memory,selectedChannelNumber());
  }
  if (entry.key === "phase-sync") renderPhaseReadback();
  if (entry.key === "native-sequence") {
    const channel = selectedChannelNumber(), catalog = arbitraryCatalog(channel);
    const openRecords = nativeSequenceControls.filter(record => record.card.open);
    if (openRecords.length) {
      const names = knownSegmentNames(catalog);
      for (const record of openRecords) nativeSequenceWaveControl(record,channel,catalog,names);
    }
  }
}

function renderArbitraryCatalog(panel, channel, {summary = true} = {}) {
  const record = context?.readback?.[channel+":catalog"];
  const catalog = arbitraryCatalog(channel);
  const line = createNode("p", "CH"+channel+" · "+t("readback")+" · "+sourceLabel(record,channel+":catalog")
    +(record?.last_success_at?" · "+t("lastRead")+": "+displayTime(record.last_success_at):""),"muted");
  if (summary) panel.append(line);
  if (context?.mode === "dry-run") workspaceNote(panel,"Memory references and capacity are not verified in Dry-run.",
    "僅規劃模式不會驗證記憶體參照及容量。");
  panel.append(createNode("p",localText("Free points: ","可用點數：")+(catalog?.free_points ?? t("unknown"))));
  const data = record?.data;
  if (!data) return;
  if (data.catalog_truncated) workspaceNote(panel,"Catalog is truncated; the list is incomplete.","目錄已截斷，清單不完整。");
  const list = createNode("div",null,"stage4-catalog");
  const table = createNode("table",null,"stage4-table");
  const head = createNode("tr");
  head.append(createNode("th",localText("Name","名稱")),createNode("th",localText("Type","類型"))); table.append(head);
  for (const name of arbitraryCatalogNames(data)) {
    const outside = !(data.names ?? []).includes(name);
    const kind = outside ? localText("Waveform · Verified upload (outside catalog)","波形 · 已驗證上傳（截斷目錄外）")
      : /\.seq$/i.test(name) ? localText("Sequence","序列")
      : data.known_segments?.[name] || /\.(arb|barb)$/i.test(name) ? localText("Waveform","波形") : t("unknown");
    const row = createNode("tr"); row.append(createNode("td",name),createNode("td",kind)); table.append(row);
  }
  list.append(table); panel.append(list);
}
function renderDualChannelStatus(panel,unavailable=false) {
  const record = unavailable?undefined:context?.readback?.topology;
  const data = record?.data;
  const table = createNode("table",null,"stage4-table");
  const head = createNode("tr");
  head.append(createNode("th",unavailable?t("unavailable"):sourceLabel(record,"topology")),createNode("th","CH1"),createNode("th","CH2")); table.append(head);
  for (const key of ["output_state","function","frequency_hz","amplitude_vpp","offset_v","phase_deg",
    "load","amplitude_unit","polarity","autorange_enabled","tracking","combine_source"]) {
    const row = createNode("tr"); row.append(createNode("th",operatorField(language, key)));
    for (const ch of [1,2]) {
      const state = data?.channel_status?.[ch];
      row.append(createNode("td",operatorValue(key,state?.[key],state)));
    }
    table.append(row);
  }
  panel.append(table);
  if (unavailable) {
    panel.append(createNode("p",t("frequencyCoupling")+": "+t("unavailable")));
    panel.append(createNode("p",t("voltageCoupling")+": "+t("unavailable")));
  } else if (data) {
    panel.append(createNode("p",t("frequencyCoupling")+": "+(data.frequency_coupling?.enabled
      ? frequencyCouplingValue(data.frequency_coupling)
      : data.frequency_coupling?.enabled === false ? t("off") : t("unknown"))+" · CH1 "+localText("basis","基準")));
    panel.append(createNode("p",t("voltageCoupling")+": "+(typeof data.voltage_coupling === "boolean"
      ? t(data.voltage_coupling ? "on":"off") : t("unknown"))));
  }
}
function renderPhaseReadback() {
  const target=$("phase-readback");
  if (!target || selectedCommand!=="phase-sync") return;
  const count=currentModel()?.capabilities.channel_count ?? 0;
  const lines=[];
  for (let ch=1;ch<=count;ch++) {
    const key=ch+":waveform", record=context?.readback?.[key];
    const phase=sourceCurrent(record,key) ? record.data.settings?.phase_deg : null;
    lines.push(createNode("p","CH"+ch+": "+(isFiniteNumber(phase)?operatorValue("phase_deg",phase):t("unknown"))));
  }
  target.replaceChildren(...lines);
}
function workspaceReadButtons(channel = null) {
  const row = $("workspace-read-actions");
  row.hidden = false;
  if (channel != null) {
    workspaceButton(row,localText("Read catalog","讀取目錄"),"list-arbitrary-memory",()=>({channel}));
  } else {
    for (const ch of [1,2]) workspaceButton(row,localText("Read CH"+ch+" settings","讀取 CH"+ch+" 設定"),
      "read-settings",()=>({channel:ch}));
    if (selectedCommand !== "dual-channel-status")
      workspaceButton(row,localText("Read dual-channel status","讀取雙通道狀態"),"dual-channel-status",()=>undefined);
  }
}
function nativeSequenceWaveControl(record, channel, catalog, names) {
  // Collapsed steps keep their document/summary but no catalog option list.
  // Materialize the selected step's field on expansion and release on close.
  if (!record.card.open) {
    if (record.control) {
      workspaceControls = workspaceControls.filter(control => control !== record.control);
      record.field.replaceChildren();
      record.control = null;
    }
    return;
  }
  // Preserve the existing manual input before the first confirmed catalog.
  // Once read, keep the same select during stale/empty transitions.
  const select = record.select || Boolean(catalog);
  if (record.control && record.select === select) {
    if (select) refreshSegmentControl(record.control,record.step.waveform,channel,names);
    return;
  }
  const focused = document.activeElement === record.control;
  if (record.control) {
    workspaceControls = workspaceControls.filter(control => control !== record.control);
    record.field.replaceChildren();
  }
  record.select = select;
  record.control = workspaceField(record.field,record.step,"waveform",
    select ? localText("Waveform","波形") : localText("Waveform name","波形名稱"),
    {id:record.id,...(select ? {choices:arbitrarySegmentChoices(record.step.waveform,channel,names),dynamicChoices:true} : {})});
  record.control.disabled = Boolean(lockReason());
  if (focused && !record.control.disabled) record.control.focus?.({preventScroll:true});
}
function renderNativeSequence(panel,d,channel) {
  const doc = d.document;
  const {part,fields} = workspaceSection(panel,localText("Sequence playback","序列播放設定"));
  arbitraryPlaybackFields(fields,doc,"stage4-sequence");
  workspaceField(fields,doc,"trigger_source",localText("Trigger source","觸發來源"),
    {choices:[["bus","Bus"],["external",localText("External","外部")]],rebuild:true});
  if (doc.trigger_source === "external") {
    doc.trigger_slope ??= "positive";
    workspaceField(fields,doc,"trigger_slope",localText("Trigger slope","觸發邊緣"),
      {choices:[["positive",localText("Positive","正緣")],["negative",localText("Negative","負緣")]]});
  } else {
    delete doc.trigger_slope;
    workspaceButton(workspaceActions(part),t("busTrigger"),"trigger",()=>undefined,()=>true,"primary");
    workspaceNote(part,en.busTriggerHelp,zh.busTriggerHelp);
  }
  workspaceNote(part,"Native sequence; marker lowAtStart. Apply creates and selects it, output remains OFF.",
    "儀器原生序列；Marker 固定 lowAtStart。套用建立並選擇序列，輸出保持 OFF。");
  const editing=createNode("div",null,"stage4-section sequence-editor");
  editing.append(createNode("h3",localText("Sequence editor","序列編輯器")));panel.append(editing);
  const files=workspaceActions(editing);
  arbitraryFileInput(files,localText("Load JSON","載入 JSON"),"sequence",channel,result=>{
    d.document = result.document; d.expanded = new Set();
  });
  const exportDoc = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)+"\n"],{type:"application/json"}));
    const a = document.createElement("a"); a.href=url; a.download=(validArbitraryName(doc.name)?doc.name:"sequence")+".json";
    a.click(); setTimeout(()=>URL.revokeObjectURL(url),0);
  };
  workspaceButton(files,localText("Save JSON","儲存 JSON"),null,null,()=>validNativeSequence(doc),"secondary",exportDoc);
  files.className += " editor-list-toolbar native-document-toolbar";
  const steps=createNode("div",null,"stage4-panel");editing.append(steps);
  const rebuild = () => { renderWorkspace(); updateButtons(); };
  const catalog = arbitraryCatalog(channel), names = d.expanded.size ? knownSegmentNames(catalog) : [];
  for (const [i,step] of doc.steps.entries()) {
    const wrapper=createNode("div",null,"stage4-step native-step-card");
    const header=createNode("div",null,"native-step-header");
    const card = createNode("details",null,"native-step-details"); card.id="stage4-step-"+i;
    card.open=d.expanded.has(i);
    const fields=createNode("div",null,"fields native-step-fields");
    fields.id="stage4-step-fields-"+i;fields.hidden=!card.open;
    let record=null;
    card.addEventListener("toggle",()=>{
      // Ignore a delayed native toggle from an already replaced workspace.
      if ($("stage4-step-"+i)!==card) return;
      if(card.open)d.expanded.add(i);else d.expanded.delete(i);
      fields.hidden=!card.open;
      if(record) {
        const current=arbitraryCatalog(channel);
        nativeSequenceWaveControl(record,channel,current,card.open?knownSegmentNames(current):[]);
        updateWorkspaceButtons();
      }
    });
    const summary = createNode("summary",nativeStepSummary(step,i));
    summary.id="stage4-step-summary-"+i;
    summary.setAttribute("aria-controls",fields.id);
    card.append(summary);header.append(card);
    if (context.mode === "simulate") {
      const field = createNode("div"); fields.append(field);
      record = {card,field,step,id:"stage4-step-wave-"+i,select:false};
      nativeSequenceControls.push(record);
      nativeSequenceWaveControl(record,channel,catalog,names);
    } else workspaceField(fields,step,"waveform",localText("Waveform name","波形名稱"),{id:"stage4-step-wave-"+i});
    workspaceField(fields,step,"play_control",localText("Play control","播放控制"),{choices:[
      ["once",localText("Once","一次")],["repeat",localText("Repeat","重複")],
      ["onceWaitTrig",localText("Once, wait trigger","一次後等待觸發")],
      ["repeatTilTrig",localText("Repeat until trigger","重複直到觸發")]],id:"stage4-step-mode-"+i,rebuild:true});
    if (step.play_control === "repeat") {
      step.repeat_count ??= 2;
      workspaceField(fields,step,"repeat_count",localText("Repeat count","重複次數"),
        {numeric:true,min:1,max:1000000,step:1,id:"stage4-step-repeat-"+i});
    } else delete step.repeat_count;
    const row=workspaceActions(header);row.className+=" native-step-actions";
    const move = delta=>{ const next=i+delta; if(next<0||next>=doc.steps.length)return;
      [doc.steps[i],doc.steps[next]]=[doc.steps[next],doc.steps[i]];
      d.expanded=new Set([...d.expanded].map(index=>index===i?next:index===next?i:index));rebuild();
      focusVisible("stage4-step-summary-"+next);
    };
    workspaceButton(row,t("moveUp"),null,null,()=>i>0,"secondary",()=>move(-1));
    workspaceButton(row,t("moveDown"),null,null,()=>i<doc.steps.length-1,"secondary",()=>move(1));
    workspaceButton(row,localText("Duplicate step","複製步驟"),null,null,()=>doc.steps.length<512,"secondary",()=>{
      doc.steps.splice(i+1,0,{...step});
      d.expanded=new Set([...d.expanded].map(index=>index>i?index+1:index));d.expanded.add(i+1);rebuild();
      focusVisible("stage4-step-summary-"+(i+1));
    });
    workspaceButton(row,localText("Remove step","刪除步驟"),null,null,()=>doc.steps.length>1,"danger",()=>{
      doc.steps.splice(i,1);
      d.expanded=new Set([...d.expanded].filter(index=>index!==i).map(index=>index>i?index-1:index));rebuild();
      focusVisible("stage4-step-summary-"+Math.min(i,doc.steps.length-1));
    });
    // Keep title and actions in DOM/visual order; the disclosure controls
    // a full-width field panel without hiding the step actions.
    wrapper.append(header,fields);steps.append(wrapper);
  }
  workspaceButton(files,localText("Add step","新增步驟"),null,null,()=>doc.steps.length<512,"secondary",()=>{
    doc.steps.push({waveform:"",play_control:"once"});d.expanded.add(doc.steps.length-1);rebuild();
    focusVisible("stage4-step-summary-"+(doc.steps.length-1));
  });
  files.append(createNode("span",doc.steps.length+" / 512","muted native-step-count"));
  const total=createNode("p",null,"muted"); total.id="stage4-sequence-total";
  editing.append(total);
  updateSequencePreview();
  workspaceButton(workspaceHeaderActions(),context.mode==="dry-run"?t("run"):t("apply"),"configure-arbitrary-sequence",
    ()=>({channel,document:doc}),()=>validNativeSequence(doc),"primary");
  workspaceNote(panel,"512 total steps per channel; remaining step capacity is not read back.",
    "每通道總容量 512 步，剩餘步數容量不提供讀回。");
}
function validNativeSequenceStep(step) {
  return validArbitraryName(step.waveform) && ["once","repeat","onceWaitTrig","repeatTilTrig"].includes(step.play_control)
    && (step.play_control!=="repeat" || Number.isInteger(step.repeat_count)&&step.repeat_count>=1&&step.repeat_count<=1000000);
}
function validNativeSequence(doc) {
  return validArbitraryPlayback(doc) && ["bus","external"].includes(doc.trigger_source)
    && Array.isArray(doc.steps) && doc.steps.length>=1 && doc.steps.length<=512
    && doc.steps.every(validNativeSequenceStep);
}
function playControlLabel(step) {
  const labels={once:["Once","一次"],repeat:["Repeat","重複"],onceWaitTrig:["Once, wait trigger","一次後等待觸發"],
    repeatTilTrig:["Repeat until trigger","重複直到觸發"]};
  return labels[step.play_control]?localText(...labels[step.play_control]):t("unknown");
}
function nativeStepSummary(step,i) {
  return localText("Step ","步驟 ")+(i+1)+" · "+(step.waveform||"—")+" · "+playControlLabel(step)
    +(step.play_control==="repeat"?" × "+(step.repeat_count??"—"):"");
}
function updateSequencePreview() {
  if (selectedCommand !== "native-sequence" || !activeWorkspaceDraft) return;
  const target=$("stage4-sequence-total"), doc=activeWorkspaceDraft.document;
  if (!target || entryReason(commandByKey.get(selectedCommand))) return;
  const valid=validNativeSequence(doc), catalog=arbitraryCatalog(), counts=new Map();
  // The entire draft must be valid for Apply and a total estimate, but an
  // incomplete sibling step must not erase an independently known duration.
  const timing=validSampleRate(doc.sample_rate_hz) ? WavegenPreview.sequenceTiming(doc,n=>{
    if (!validArbitraryName(n)) return undefined;
    const key=n.toLowerCase();
    if(!counts.has(key))counts.set(key,arbitrarySegment(catalog,n)?.sample_count);
    return counts.get(key);
  }) : null;
  for (const [i,step] of doc.steps.entries()) {
    const info=validNativeSequenceStep(step)?timing?.steps[i]:null, summary=$("stage4-step-summary-"+i);
    if (summary) summary.textContent=nativeStepSummary(step,i)+" · "+
      (info?.duration==null?t("unknown"):engineeringValue(info.duration,"s"))+
      (["onceWaitTrig","repeatTilTrig"].includes(step.play_control)
        ?" · "+localText("Wait for trigger (unknown)","等待觸發（未知）"):"");
  }
  target.textContent=localText("Estimated sequence duration: ","預估序列播放時間：")+
    (!valid?t("draftInvalid"):timing?.total==null?t("unknown"):engineeringValue(timing.total,"s"));
}
function renderDualAndArbitraryWorkspace(entry) {
  const panel=createNode("div",null,"stage4-panel");
  const d=activeWorkspaceDraft=dualAndArbitraryDraft(entry);
  const channel=selectedChannelNumber(), cap=currentModel()?.capabilities;
  $("workspace-info").append(panel);
  const unavailable=entryReason(entry);
  if(unavailable&&entry.category!=="dual-channel"){
    workspaceNote(panel,t(unavailable),t(unavailable));return;
  }
  if(unavailable)panel.className+=" unavailable-workspace";
  const chChoices=[[1,"CH1"],[2,"CH2"]];
  const num={numeric:true};
  const freqUnits=[["Hz",1],["kHz",1e3],["MHz",1e6],["µHz",1e-6]];
  const freq={numeric:true,units:freqUnits};
  const section=(a,b)=>workspaceSection(panel,localText(a,b));
  const addRead=()=>workspaceReadButtons();
  if (entry.category === "dual-channel" && entry.key !== "dual-channel-status") {
    if (entry.key !== "group-output") {
      workspaceNote(panel,"Joint configuration requires both main outputs OFF. Resolve conflicts explicitly; no automatic release.",
        "聯合設定要求兩個主輸出 OFF。請明確解除衝突，不會自動解除關係。");
    }
    const relations=unavailable?[]:confirmedRelationships();
    if (relations.length) panel.append(createNode("p",relations.join(" · "),"muted"));
  }
  if (entry.key === "frequency-coupling") {
    const {part,fields}=section("Frequency coupling configuration","頻率耦合設定");
    workspaceField(fields,d,"reference_channel",localText("Reference channel","參考通道"),{choices:chChoices});
    workspaceField(fields,d,"mode",localText("Mode","模式"),{choices:[["ratio",localText("Ratio","比例")],["offset",localText("Offset","差值")]],rebuild:true});
    if(d.mode==="ratio")workspaceField(fields,d,"ratio",localText("Ratio","比例"),{...num,min:.001,max:1000});
    else workspaceField(fields,d,"offset_hz",localText("Offset","差值"),freq);
    const row=workspaceHeaderActions();
    workspaceStateSwitch(row,entry,localText("Enable coupling","啟用耦合"),localText("Disable coupling","停用耦合"),"configure-frequency-coupling",
      ()=>({state:"on",mode:d.mode,reference_channel:d.reference_channel,
        ...(d.mode==="ratio"?{ratio:d.ratio}:{offset_hz:d.offset_hz})}),()=>({state:"off"}),
      ()=>d.mode==="ratio"?isFiniteNumber(d.ratio)&&d.ratio>=.001&&d.ratio<=1000:isFiniteNumber(d.offset_hz));
    const update=section("Update coupled frequency","更新耦合頻率");
    d.update_channel??=1;
    workspaceField(update.fields,d,"update_channel",t("channel"),{choices:chChoices});
    workspaceField(update.fields,d,"frequency_hz",t("frequency"),freq);
    workspaceButton(workspaceHeaderActions(),localText("Update frequency","更新頻率"),"update-coupled-frequency",
      ()=>({channel:d.update_channel,frequency_hz:d.frequency_hz}),()=>isFiniteNumber(d.frequency_hz)&&d.frequency_hz>0,"primary");
    workspaceNote(part,"Readback ratio or offset is normalized to CH1. The original reference is not read back.",
      "讀回比例或差值以 CH1 為基準，無法讀回原始參考通道。");
    addRead();
  } else if (entry.key === "voltage-coupling") {
    const {part}=section("Voltage coupling configuration","電壓耦合設定");
    const row=workspaceHeaderActions();
    workspaceStateSwitch(row,entry,localText("Enable coupling","啟用耦合"),localText("Disable coupling","停用耦合"),"configure-voltage-coupling",
      ()=>({state:"on"}),()=>({state:"off"}),()=>true);
    const update=section("Update coupled voltage","更新耦合電壓"); d.update_channel??=1;
    workspaceField(update.fields,d,"update_channel",t("channel"),{choices:chChoices});
    workspaceField(update.fields,d,"amplitude_vpp",t("amplitude"),num);
    workspaceField(update.fields,d,"offset_v",t("offset"),num);
    workspaceButton(workspaceHeaderActions(),localText("Update voltage","更新電壓"),"update-coupled-voltage",
      ()=>({channel:d.update_channel,amplitude_vpp:d.amplitude_vpp,offset_v:d.offset_v}),
      ()=>isFiniteNumber(d.amplitude_vpp)&&d.amplitude_vpp>0&&isFiniteNumber(d.offset_v),"primary");
    workspaceNote(part,"Enable has no explicit reference voltage; its resulting values require readback. Update preview needs confirmed active voltage coupling.",
      "啟用未指定參考電壓，結果須讀回確認。更新預覽須確認電壓耦合已啟用。");
    workspaceNote(part,"DC pair may couple offset; voltage update requires two non-DC waveforms. Load, units and limits are verified by Core.",
      "兩個 DC 可耦合偏移；電壓更新須兩個非 DC 波形。負載、單位及限制由 Core 驗證。");
    addRead();
  } else if (entry.key === "tracking") {
    const {part,fields}=section("Tracking configuration","追蹤設定");
    workspaceField(fields,d,"reference_channel",localText("Reference channel","參考通道"),{choices:chChoices});
    workspaceField(fields,d,"tracking",t("tracking"),{choices:[["off",t("off")],["on",t("on")],["invert",localText("Invert","反相")]]});
    workspaceButton(workspaceHeaderActions(),localText("Apply tracking","套用追蹤"),"configure-tracking",
      ()=>({mode:d.tracking,reference_channel:d.reference_channel}),()=>true,"primary");
    workspaceNote(part,"Enabling tracking overwrites the peer settings and changes the Sync source. Sync and both main outputs must be OFF. Active Arbitrary or incompatible memory is rejected.",
      "啟用追蹤會覆蓋另一通道設定及變更 Sync 來源。Sync 與兩主輸出須 OFF。不相容任意波形或記憶體會被拒絕。");
    addRead();
    panel.append(createNode("h3",localText("Configure tracked waveform","設定追蹤波形")));
  } else if (entry.key === "combine") {
    const {part,fields}=section("Combine configuration","合併設定");
    workspaceField(fields,d,"receiver",localText("Receiver channel","接收通道"),{choices:chChoices,rebuild:true});
    if(d.combine==="ch"+d.receiver)d.combine="none";
    workspaceField(fields,d,"combine",localText("Source channel","來源通道"),{choices:[["none",localText("None","無")],["ch"+(3-d.receiver),"CH"+(3-d.receiver)]]});
    workspaceButton(workspaceHeaderActions(),t("apply"),"configure-combine",()=>({channel:d.receiver,source:d.combine}),()=>true,"primary");
    workspaceNote(part,"Only the source AC component is added. DC, cyclic dependencies and invalid combined voltage are rejected by Core.",
      "僅加入來源 AC 成分。DC、循環依賴及不合法合成電壓由 Core 拒絕。"); addRead();
  } else if (entry.key === "group-output") {
    const row=workspaceHeaderActions();
    const onArgs=()=>({channel:"all",enabled:true,confirm_output:true});
    workspaceStateSwitch(row,entry,localText("Turn All ON","全部開啟"),localText("Turn All OFF","全部關閉"),"output",
      onArgs,()=>({channel:"all",enabled:false,confirm_output:false}),()=>true,()=>{
      const message = context.mode === "dry-run"
        ? localText("Plan turning ON both channels? No output will change.","確認規劃開啟兩個通道？不會變更輸出。")
        : context.mode === "live"
          ? localText("Turn ON both live instrument channel outputs?","確認開啟實機兩個通道的輸出？")
          : localText("Turn ON both simulated channel outputs?","確認開啟兩個模擬通道的輸出？");
      if (window.confirm(message)) return submitCommand("output",onArgs());
    });
    workspaceNote(panel,"Turn All ON requires both main outputs OFF and valid settings. Turn All OFF does not require outputs to be OFF first.",
      "全部開啟要求兩個主輸出 OFF 且設定有效。全部關閉不要求輸出事先為 OFF。");
    workspaceNote(panel,"Explicit group operation. Simultaneous switching is not guaranteed; partial ON failure requests Core OFF cleanup.",
      "明確群組操作。不保證同時切換；部分開啟失敗由 Core 嘗試關閉兩通道。"); addRead();
  } else if (entry.key === "phase-sync") {
    workspaceButton(workspaceHeaderActions(),localText("Synchronize phase","同步相位"),"phase-sync",()=>({}),()=>true,"primary");
    const reads=$("workspace-read-actions"); reads.hidden=false;
    for (let ch=1;ch<=(cap?.channel_count ?? 0);ch++)
      workspaceButton(reads,localText("Read CH"+ch+" settings","讀取 CH"+ch+" 設定"),"read-settings",()=>({channel:ch}));
    const phase=createNode("div",null,"fields"); phase.id="phase-readback";
    panel.append(createNode("h3",localText("Programmed phase (readback)","設定相位（讀回）")),phase);
    renderPhaseReadback();
    workspaceNote(panel,"With main outputs OFF, set the desired phase in Waveform Setup, then synchronize phase to establish a common reference. Enable output explicitly only if needed.",
      "關閉主輸出後，在波形設定中設定所需相位，再執行相位同步以建立共同參考點。僅在需要時明確開啟輸出。");
    if (cap?.channel_count===1) workspaceNote(panel,"On a single-channel model, phase sync can align the main waveform and the internal Sum signal to a common reference.",
      "單通道機型可用相位同步讓主波形與內部 Sum 訊號使用共同相位參考。");
    workspaceNote(panel,"Preserves programmed phase and leaves outputs OFF. Physical alignment is not measured.",
      "保留設定相位且輸出保持 OFF。並未量測實際相位對齊。");
  } else if (entry.key === "dual-channel-status") {
    addRead();
    if(unavailable)renderDualChannelStatus(panel,true);
  } else if (entry.category === "arbitrary") {
    workspaceReadButtons(channel);
    if (context?.mode === "dry-run") workspaceNote(panel,"Memory references and capacity are not verified in Dry-run.",
      "僅規劃模式不會驗證記憶體參照及容量。");
    if (entry.key === "arbitrary-memory") {
      const catalogSection=createNode("div",null,"stage4-section");
      catalogSection.append(createNode("h3",localText("Memory catalog","記憶體目錄")));
      arbitraryCatalogPanel=createNode("div");arbitraryCatalogPanel.id="stage4-memory-catalog";
      catalogSection.append(arbitraryCatalogPanel);panel.append(catalogSection);renderArbitraryCatalog(arbitraryCatalogPanel,channel);
      const clear=createNode("details",null,"stage4-section memory-clear");clear.id="stage4-clear-memory";clear.open=Boolean(d.clearExpanded);
      clear.append(createNode("summary",localText("Clear memory","清除記憶體")));
      const label=createNode("label");label.className="editor-check";
      const confirm=createNode("input");confirm.type="checkbox";confirm.checked=d.confirmClear;
      confirm.id="stage4-confirm-clear";confirm.addEventListener("change",()=>{
        if($("stage4-clear-memory")!==clear||confirm.disabled||!clear.open)return;
        d.confirmClear=confirm.checked;updateWorkspaceButtons();
      });
      clear.addEventListener("toggle",()=>{
        if($("stage4-clear-memory")!==clear)return;
        d.clearExpanded=clear.open;
        if(!clear.open){d.confirmClear=false;confirm.checked=false;updateWorkspaceButtons();}
      });
      workspaceControls.push(confirm);
      label.append(confirm,createNode("span",localText("Confirm clear ALL volatile segments and sequences on this channel",
        "確認清除本通道所有揮發性波形及序列")));
      const help=createNode("small",localText("This destructive operation requires explicit confirmation.","此破壞性操作須明確確認。"),"field-help");
      help.id="stage4-clear-help";confirm.setAttribute("aria-describedby",help.id);label.append(help);clear.append(label);
      const clearActions=workspaceActions(clear);
      workspaceButton(clearActions,localText("Clear all","全部清除"),"clear-arbitrary-memory",()=>({channel,confirm_clear:true}),
        ()=>$("stage4-clear-memory")===clear&&clear.open&&d.confirmClear,"danger",()=>{
          d.confirmClear=false;confirm.checked=false;
          return submitCommand("clear-arbitrary-memory",{channel,confirm_clear:true});
        });
      workspaceNote(clear,"Clear is explicit, leaves the selected output OFF and restores the default Arbitrary memory.",
        "清除須明確操作，所選輸出保持 OFF 並恢復預設任意波形記憶體。");
      panel.append(clear);
    } else if (entry.key === "native-sequence") renderNativeSequence(panel,d,channel);
    else {
      const {part,fields}=section("Arbitrary source","任意波形來源");
      workspaceField(fields,d,"source",localText("Source","來源"),{choices:[
        ["csv","CSV"],["builtin",localText("Built-in","內建")],["memory",localText("Memory","記憶體")]],rebuild:true});
      const fileCurrent=()=>d.file?.revision===context?.revision;
      if (d.source==="csv") {
        arbitraryFileInput(fields,localText("Select and inspect CSV","選擇並檢查 CSV"),"csv",channel,(result,name,revision)=>{
          d.file={...result,name,revision};
          d.uploaded=null;
        },()=>{
          // Selecting new bytes is never permission to upload the old file.
          // A rejected or ambiguous response must not restore its token.
          d.file=null;
          d.uploaded=null;
        });
        workspaceField(fields,d.playback,"name",localText("Segment name","波形名稱"),{id:"stage4-csv-name"});
        if (fileCurrent()) {
          const info=d.file.inspection;
          part.append(createNode("p",d.file.name+" · "+localText("Samples","樣本")+" "+info.sample_count+
            " · "+localText("Min","最小值")+" "+info.min_sample+" · "+localText("Max","最大值")+" "+info.max_sample+
            " · "+localText("Allocation","配置")+" "+info.allocation_points));
          workspaceNote(part,"Valid file does not establish sufficient instrument memory.","檔案有效不代表儀器記憶體容量足夠。");
          if(d.file.file_token) workspaceButton(part,localText("Discard staged file","捨棄暫存檔"),null,null,()=>Boolean(d.file?.file_token),
            "secondary",()=>perform(async()=>{
              const token=d.file.file_token;
              try {
                await api("/api/arbitrary/discard",{revision:context.revision,channel,file_token:token});
              } catch (error) {
                // Discard may have revoked the input even when deletion failed.
                if (error.ambiguous || ["invalid_file_token","file_cleanup_error","stale_host"].includes(error.message))
                  { d.file=null; d.uploaded=null; }
                throw error;
              }
              d.file=null; d.uploaded=null; renderWorkspace();
            }));
        }
        const uploadArgs=()=>({channel,name:d.playback.name,file_token:d.file?.file_token});
        workspaceButton(workspaceActions(part),localText("Upload CSV","上傳 CSV"),"upload-arbitrary",uploadArgs,
          ()=>fileCurrent()&&Boolean(d.file.file_token)&&validArbitraryName(d.playback.name),"primary",()=>perform(async()=>{
            const args=uploadArgs();
            const sourceId=d.file?.inspection?.source_id;
            const mode=context.mode, revision=context.revision;
            d.uploaded=null;
            d.file.file_token=null;
            try {
              const job = await startJob("upload-arbitrary",args);
              if (mode === "live" && sourceId) {
                // A later observation can confirm this exact admitted upload
                // even when the first observation after completion fails.
                d.uploaded = {jobId:job.job_id,name:args.name,channel,revision,sourceId,confirmed:false};
              }
            } catch (error) {
              // A definite invalid token is no longer usable (including a
              // replacement by another tab). Only retry a still-valid input
              // after a definite admission rejection; never replay ambiguity.
              if (error.message === "invalid_file_token" || error.message === "stale_host") {
                d.file=null; d.uploaded=null;
              }
              else if (!error.ambiguous && d.file?.revision===context?.revision)
                d.file.file_token=args.file_token;
              throw error;
            }
          }));
      } else if (d.source==="builtin") {
        workspaceField(fields,d,"builtin",localText("Built-in","內建"),{choices:builtinWaveformNames.map(n=>[n,n])});
        workspaceNote(part,"Load missing built-in or reuse verified origin; no original samples available.",
          "載入未存在的內建波形或重用已確認來源；未提供原始樣本。");
      } else {
        if (context.mode==="dry-run") workspaceField(fields,d,"memory",localText("Planned segment name","規劃波形名稱"));
        else arbitraryMemoryControl = workspaceField(fields,d,"memory",localText("Catalog segment","目錄波形"),
          {choices:arbitrarySegmentChoices(d.memory,channel),dynamicChoices:true,rebuild:true});
      }
      const playback=section("Playback settings","播放設定");
      arbitraryPlaybackFields(playback.fields,d.playback,"stage4-playback",false);
      const args=()=>arbitraryPlaybackArgs(d,channel);
      workspaceButton(workspaceHeaderActions(),localText("Apply playback","套用播放設定"),"configure-arbitrary",args,()=>{
        if(!validArbitraryPlayback(args()))return false;
        if(context.mode==="dry-run"||d.source==="builtin")return true;
        const catalog=arbitraryCatalog(channel);
        if(d.source==="csv"){
          // A matching catalog name or bounded history entry is not proof of
          // this exact staged input. Simulate reconciles simulator catalog
          // provenance; Live reconciles this context's explicit upload
          // completion (above) against the current live catalog, because
          // live known_segments never carries simulator provenance.
          const id=d.file?.inspection?.source_id;
          if (!fileCurrent() || !id) return false;
          if (context.mode==="live") {
            const up=d.uploaded;
            if (!catalog || !up?.confirmed || up.channel!==channel
                || up.revision!==context.revision || up.sourceId!==id
                || up.name!==args().name) return false;
            // A complete current catalog without the segment (cleared or
            // removed) withdraws eligibility; a truncated catalog cannot
            // disprove the confirmed upload, and Core rechecks existence.
            return Boolean(matchArbitraryName(catalog,args().name) || catalog.catalog_truncated);
          }
          if (arbitrarySegment(catalog,args().name)?.source_id!==id) return false;
        }
        return Boolean(matchArbitraryName(catalog,args().name));
      },"primary");
      workspaceNote(playback.part,"Upload and apply are separate. Playback configuration leaves output OFF. Sample rate is not waveform frequency.",
        "上傳與套用分開。播放設定使輸出保持 OFF。取樣率不是波形頻率。");
      const info=createNode("p",null,"muted"); info.id="stage4-arb-timing"; panel.append(info);
    }
  }
  $("editor-preview").hidden = !["frequency-coupling","voltage-coupling","tracking","combine","group-output",
    "dual-channel-status","arbitrary-waveform"].includes(entry.key);
  updateWorkspaceButtons();
}
function observedWaveformRequest(channel) {
  const sources=context?.readback??{}, w=sources[channel+":waveform"], a=sources[channel+":advanced"];
  if (!sourceCurrent(w,channel+":waveform") || !sourceCurrent(a,channel+":advanced"))return null;
  const kind=waveformEntry(w.data);
  if (!kind||kind==="arbitrary-waveform")return null;
  const key=a.data.advanced_mode==="CW"?kind:advancedEntry(a.data);
  if(!key)return null;
  const entry=commandByKey.get(key);
  if(!entry||!SettingsEditor.isEditor(entry))return null;
  const v=SettingsEditor.readbackValues(entry,kind,w.data,a.data,{observed:true});
  v.delay_enabled=Number.isFinite(a.data.settings?.trigger_delay_s)&&a.data.settings.trigger_delay_s>=0;
  if(v.delay_enabled)v.trigger_delay_s=a.data.settings.trigger_delay_s;
  const req=SettingsEditor.payload(entry,kind,v,currentModel(),"simulate",channel,{preview:true,observed:true});
  return req?{...req,kind,values:v,entry}:null;
}
function revalidateWaveformRequest(req, channel, changes) {
  const values={...req.values,...changes};
  const next=SettingsEditor.payload(req.entry,req.kind,values,currentModel(),"simulate",channel,
    {preview:true,observed:true});
  return next?{...req,...next,values}:null;
}
function buildSignalPreview(req,other) {
  if(!req)return null;
  const mod=Object.values(req.args).find(v=>v&&typeof v==="object"&&/^ch[12]$/.test(v.source??""));
  // The normalized other-channel model only describes a CW carrier. Do not
  // silently substitute that carrier for FSK/BPSK, burst or another mode.
  if(mod && other?.entry.category !== "waveform")return null;
  const model=WavegenPreview.build(req.action,req.args,"signal",mod?{...other.values,kind:other.kind}:null);
  if (model && req.args.am && req.args.am.am_type !== "dssc") {
    // The Trueform normal AM trace uses a half-carrier envelope. Joint
    // preflight uses a wider conservative envelope; compare separately
    // with known voltage limits without changing the theoretical trace.
    const offset = waveformOffset(req.args);
    if (isFiniteNumber(offset)) model.voltageComparisonBounds = [
      offset + 2 * (model.low - offset), offset + 2 * (model.high - offset),
    ];
  }
  if (model && req.args.burst) {
    const burst=req.args.burst;
    model.timingUnknown=burst.mode==="gated" || burst.trigger_source!=="immediate"
      || !isFiniteNumber(burst.trigger_delay_s);
  }
  return model;
}
function waveformOffset(args) {
  return args?.offset_v ?? args?.voltage_v ?? (isFiniteNumber(args?.high_level_v)&&isFiniteNumber(args?.low_level_v)
    ? (args.high_level_v+args.low_level_v)/2 : null);
}
function observedOutputSettings(channel) {
  const key=channel+":output", record=context?.readback?.[key];
  return sourceCurrent(record,key) ? record.data?.settings : null;
}
function outputPolarity(channel,topology) {
  const value=topology?.channel_status?.[channel]?.polarity ?? observedOutputSettings(channel)?.polarity;
  const normalized=String(value??"").toLowerCase();
  return ["norm","normal"].includes(normalized) ? "normal"
    : ["inv","inverted"].includes(normalized) ? "inverted" : null;
}
function voltageBounds(model) {
  return model.voltageComparisonBounds ?? [model.low,model.high];
}
function voltageEvidence(model,channel,load) {
  const [low,high]=voltageBounds(model);
  const peak=currentModel()?.settings_metadata?.limits?.voltage_by_load?.[String(load)]?.peak_limit_v;
  const limits=observedOutputSettings(channel);
  const programmed=limits?.voltage_limits_enabled===true
    && isFiniteNumber(limits.voltage_limit_low) && isFiniteNumber(limits.voltage_limit_high);
  // Display-only comparison against current evidence, not instrument admission.
  if ((isFiniteNumber(peak) && (low < -peak-1e-9 || high > peak+1e-9))
      || (programmed && (low < limits.voltage_limit_low || high > limits.voltage_limit_high))) {
    return "exceeded";
  }
  return isFiniteNumber(peak) && (programmed || limits?.voltage_limits_enabled===false) ? "known" : "unknown";
}
function draftVoltage(model,channel,load) {
  if (!model) return null;
  const evidence=voltageEvidence(model,channel,load);
  return evidence==="exceeded" ? null : {...model,voltageLimitsUncertain:evidence==="unknown"};
}
function dualChannelPreview(entry,d,view) {
  if (entryReason(entry)) return null;
  let requests=[observedWaveformRequest(1),observedWaveformRequest(2)];
  const topology=context?.readback?.topology;
  const confirmed=sourceCurrent(topology,"topology")?topology.data:null;
  const dual=currentModel()?.capabilities.channel_count===2;
  // Without current topology we cannot know whether a trace is combined or
  // inverted. A single-channel phase preview needs no joint topology.
  if (dual && !confirmed) return null;
  if (!dual && (entry.key!=="phase-sync" || !outputPolarity(1,null))) return null;
  let receiver=null, source=null;
  for(const ch of [1,2]) {
    const combine=confirmed?.channel_status?.[ch]?.combine_source;
    if (dual && !["none","ch"+(3-ch)].includes(combine)) return null;
    if (combine==="ch"+(3-ch)) {
      if (receiver!==null) return null;
      receiver=ch; source=3-ch;
    }
  }
  const draft=!dualReadbackOnly(entry) && d.preview.source==="draft";
  if (draft) {
    if(entry.key==="tracking") {
      const ref=d.previewOperation==="update"?selectedChannelNumber():d.reference_channel;
      const request=d.previewOperation==="update"?editorPayload(true):requests[ref-1];
      if(!request)return null;
      let m=buildSignalPreview(request,null);
      const polarity=outputPolarity(ref,confirmed);
      if (!polarity) return null;
      if (polarity==="inverted") m=WavegenPreview.inverted(m,waveformOffset(request.args));
      const tracking=d.previewOperation==="update"
        ? trackingModeFromReadbacks([1,2].map(ch=>confirmed?.channel_status?.[ch]?.tracking))
        : d.tracking;
      if(!["on","inv","invert"].includes(tracking))return null;
      if (confirmed?.frequency_coupling?.enabled || confirmed?.voltage_coupling || receiver!==null) return null;
      const peer=["inv","invert","inverted"].includes(tracking)?WavegenPreview.inverted(m,waveformOffset(request.args)):m;
      const traces=ref===1?[m,peer]:[peer,m];
      // Enable preserves the reference settings; only the copied peer is
      // subject to the new voltage comparison. Tracked Waveform updates both.
      return WavegenPreview.dual(traces.map((trace,i)=>
        d.previewOperation!=="update" && i+1===ref ? trace : draftVoltage(trace,i+1,request.args.load)));
    }
    if(entry.key==="frequency-coupling") {
      if (!requests.every(Boolean) || requests.some(req=>req.entry.category==="sweep"
          || !isFiniteNumber(req.args.frequency_hz))) return null;
      if ([1,2].some(ch=>confirmed?.channel_status?.[ch]?.tracking!=="off")) return null;
      if (d.previewOperation!=="update" && confirmed?.frequency_coupling?.enabled!==false) return null;
      const ref=d.previewOperation==="update"?d.update_channel:d.reference_channel;
      const first=requests[ref-1], peer=requests[2-ref];
      const c=d.previewOperation==="update"?confirmed?.frequency_coupling:null;
      const mode=c?.mode??d.mode;
      let relation=mode==="ratio"?(c?.ratio??d.ratio):(c?.offset_hz??d.offset_hz);
      if(c&&ref===2)relation=mode==="ratio"?1/relation:-relation;
      const f=d.previewOperation==="update"?d.frequency_hz:first.args.frequency_hz;
      if(d.previewOperation==="update"&&!c?.enabled)return null;
      const g=mode==="ratio"?f*relation:f+relation;
      if (!["ratio","offset"].includes(mode) || !isFiniteNumber(relation) ||
          (mode==="ratio" && (relation<.001 || relation>1000))) return null;
      if(!isFiniteNumber(f)||!isFiniteNumber(g)||f<=0||g<=0||!isFiniteNumber(peer.args.frequency_hz))return null;
      requests[ref-1]=revalidateWaveformRequest(first,ref,{frequency_hz:f});
      requests[2-ref]=revalidateWaveformRequest(peer,3-ref,{frequency_hz:g});
      if (!requests.every(Boolean)) return null;
    }
    if(entry.key==="voltage-coupling") {
      // Enable may copy existing settings from either channel. No chosen
      // reference or resulting voltage is in its Core contract.
      if (d.previewOperation!=="update" || confirmed?.voltage_coupling!==true
          || [1,2].some(ch=>confirmed?.channel_status?.[ch]?.tracking!=="off")
          || !requests.every(Boolean) || requests.some(req=>req.kind==="dc")
          || !isFiniteNumber(d.amplitude_vpp) || d.amplitude_vpp<=0 || !isFiniteNumber(d.offset_v)) return null;
      requests=requests.map((req,i)=>revalidateWaveformRequest(req,i+1,{
        voltage_form:"amplitude",amplitude_vpp:d.amplitude_vpp,offset_v:d.offset_v,
      }));
      if (!requests.every(Boolean)) return null;
    }
    if(entry.key==="combine") {
      if (d.combine==="none") {
        if (receiver===d.receiver) {receiver=null;source=null;}
      } else {
        if ((receiver!==null && receiver!==d.receiver)
            || [1,2].some(ch=>confirmed?.channel_status?.[ch]?.tracking!=="off")) return null;
        receiver=d.receiver;source=3-receiver;
      }
    }
  }
  let models=requests.map((req,i)=>{
    const model=buildSignalPreview(req,requests[1-i]);
    const polarity=outputPolarity(i+1,confirmed);
    return polarity==="inverted" ? WavegenPreview.inverted(model,waveformOffset(req?.args)) : model;
  });
  if (draft && entry.key==="voltage-coupling") {
    models=models.map((model,i)=>draftVoltage(model,i+1,requests[i]?.args.load));
    if (!models.every(Boolean)) return null;
  }
  if(receiver!=null) {
    // Individual components remain useful even when the combined result is
    // unavailable or exceeds the receiver's allowed envelope.
    if(view==="source")return models[source-1] ? {...models[source-1],channel:source} : null;
    if(view==="receiver")return models[receiver-1] ? {...models[receiver-1],channel:receiver} : null;
    if (requests.some(req=>!req||req.kind==="dc")) return null;
    const m=WavegenPreview.combine(models[receiver-1],models[source-1],waveformOffset(requests[source-1]?.args));
    if (!m) return null;
    const receiverLoad=String(requests[receiver-1].args.load ?? "");
    const sourceLoad=String(requests[source-1].args.load ?? "");
    const envelope=currentModel()?.settings_metadata?.limits?.voltage_by_load?.[receiverLoad];
    // A nominal same-load envelope can be compared with Core capability
    // metadata. Mixed loads do not establish physical scaling or admission.
    m.combineLoadUncertain=!receiverLoad || receiverLoad!==sourceLoad || !isFiniteNumber(envelope?.peak_limit_v);
    if (!m.combineLoadUncertain) {
      const [receiverLow,receiverHigh]=voltageBounds(models[receiver-1]);
      const [sourceLow,sourceHigh]=voltageBounds(models[source-1]);
      const offset=waveformOffset(requests[source-1].args);
      m.voltageComparisonBounds=[receiverLow+sourceLow-offset,receiverHigh+sourceHigh-offset];
      const evidence=voltageEvidence(m,receiver,receiverLoad);
      if (evidence==="exceeded") return null;
      m.voltageLimitsUncertain ||= evidence==="unknown";
    }
    if(view==="result")return {...m,channel:receiver};
    models[receiver-1]=m;
  } else if(["source","receiver","result"].includes(view))return null;
  if(currentModel()?.capabilities.channel_count===1)return models[0];
  const unsupportedSource = receiver === null && requests.some((req,i) => req &&
    Object.values(req.args).some(v=>v&&typeof v==="object"&&/^ch[12]$/.test(v.source??""))
    && requests[1-i] && requests[1-i].entry.category !== "waveform");
  return WavegenPreview.dual(models,{allowPartial:unsupportedSource});
}
function showDualPreviewLegend(dual = false, stacked = false) {
  $("preview-legend").hidden = !dual;
  $("preview-legend-ch2").hidden = stacked;
  $("preview-legend-secondary").hidden = !dual || !stacked;
}

// Preview intent is local and never issues an instrument action.
function previewOperations(entry,d) {
  const topology=context?.readback?.topology;
  const confirmed=sourceCurrent(topology,"topology")?topology.data:null;
  if(entry.key==="voltage-coupling")
    return [["update",localText("Update coupled voltage","更新耦合電壓")]];
  if(entry.key==="frequency-coupling") {
    const enable=["enable",localText("Enable frequency coupling","啟用頻率耦合")];
    const update=["update",localText("Update coupled frequency","更新耦合頻率")];
    const enabled=confirmed?.frequency_coupling?.enabled;
    return [enabled===true|| (enabled!==false&&d.previewOperation==="update")?update:enable];
  }
  if(entry.key==="tracking") {
    const enable=["enable",localText("Tracking configuration","追蹤設定")];
    const update=["update",localText("Tracked waveform","追蹤波形")];
    const tracking=trackingModeFromReadbacks(
      [1,2].map(ch=>confirmed?.channel_status?.[ch]?.tracking));
    if(["on","inv"].includes(tracking)){
      if(d.tracking==="off")return [update];
      // Choose symmetrically from complete previews, including peer limits.
      // Retain an explicitly selected unavailable operation for correction.
      const available=[enable,update].filter(([key])=>
        dualChannelPreview(entry,{...d,previewOperation:key},d.preview.view));
      if(available.length===1 && (!d.previewOperationExplicit ||
          available[0][0]===d.previewOperation))return available;
      return [enable,update];
    }
    // Do not reset an explicit choice during an unconfirmed observation.
    return [tracking!=="off"&&d.previewOperation==="update"?update:enable];
  }
  return [];
}
function renderPreviewOperation(entry,d) {
  const choices=d.preview.source==="draft"&&!entryReason(entry)?previewOperations(entry,d):[];
  if(choices.length&&!choices.some(([key])=>key===d.previewOperation)){
    d.previewOperation=choices[0][0];d.previewOperationExplicit=false;
    d.preview.auto=true;delete d.preview.rangeDraft;
  }
  $("preview-operation-fields").hidden=choices.length<=1;
  $("preview-operation-single").hidden=choices.length!==1;
  $("preview-operation-single").textContent=choices.length===1?choices[0][1]:"";
  const control=$("stage4-previewOperation");
  if(choices.length>1)replaceOptions(control,choices,d.previewOperation);
  control.disabled=choices.length<=1||Boolean(lockReason());
  $("preview-operation-label").textContent=localText("Preview content","預覽內容");
  $("preview-operation-help").textContent=localText("Select which local settings to preview.","選擇要預覽的本地設定。");
}
function voltagePreviewReason(d) {
  const topology=context?.readback?.topology;
  if(!sourceCurrent(topology,"topology") || typeof topology.data?.voltage_coupling!=="boolean")
    return localText("Read Dual Channel Status to confirm voltage coupling.","請讀取雙通道狀態以確認電壓耦合。");
  if(!topology.data.voltage_coupling)
    return localText("Enable voltage coupling and read back its state before previewing an update. Enabling alone has no specified reference voltage; its resulting values require readback.","預覽更新前須啟用電壓耦合並確認讀回狀態。啟用本身未指定參考電壓，結果須讀回確認。");
  const requests=[observedWaveformRequest(1),observedWaveformRequest(2)];
  const missing=[1,2].filter(ch=>!requests[ch-1]);
  if(missing.length)return localText("Current compatible waveform settings required: ","需要目前相容的波形設定：")+missing.map(ch=>"CH"+ch).join(" / ");
  if(requests.some(req=>req.kind==="dc"))
    return localText("Voltage update preview requires two non-DC waveforms.","電壓更新預覽須兩個非 DC 波形。");
  if(!isFiniteNumber(d.amplitude_vpp)||d.amplitude_vpp<=0||!isFiniteNumber(d.offset_v))return t("draftInvalid");
  const changes={voltage_form:"amplitude",amplitude_vpp:d.amplitude_vpp,offset_v:d.offset_v};
  // Use the same field metadata and payload validation as the preview itself.
  // Only voltage fields changed from the already compatible observations.
  const updated=[];
  for(const [i,req] of requests.entries()){
    const values={...req.values,...changes};
    const invalid=SettingsEditor.fields(req.entry,req.kind,values,currentModel(),"simulate",i+1)
      .filter(spec=>["amplitude_vpp","offset_v"].includes(spec.key)&&!SettingsEditor.valid(spec,values[spec.key]));
    if(invalid.length)return localText("Invalid voltage setting: ","無效的電壓設定：")+"CH"+(i+1)+" · "+
      invalid.map(spec=>SettingsEditor.label(spec.key,language==="zh-TW")).join(" / ");
    const next=revalidateWaveformRequest(req,i+1,changes);
    if(!next)return localText("Invalid amplitude / offset combination: ","無效的振幅／偏移組合：")+"CH"+(i+1);
    updated.push(next);
  }
  for(const [i,req] of updated.entries()){
    let model=buildSignalPreview(req,updated[1-i]);
    if(outputPolarity(i+1,topology.data)==="inverted")model=WavegenPreview.inverted(model,waveformOffset(req.args));
    if(model&&voltageEvidence(model,i+1,req.args.load)==="exceeded")
      return localText("Voltage limits exceeded: ","超出電壓限制：")+"CH"+(i+1);
  }
  return localText("Cannot preview both channels with the current channel relationships or waveform settings. Check the channel settings.","目前通道關係或波形設定無法產生雙通道預覽，請確認通道設定。");
}
function drawDualAndArbitraryPreview(entry) {
  if(!entry||!activeWorkspaceDraft||$("editor-preview").hidden)return;
  const d=activeWorkspaceDraft,state=d.preview,arb=entry.key==="arbitrary-waveform";
  const choices=arb?[["normalized",localText("Normalized samples","正規化樣本")],["voltage",localText("Voltage","電壓")]]
    : [["stacked",localText("Stacked","上下並列")],["overlay",localText("Overlay","疊圖")],
      ...(entry.key==="combine"?[["source",localText("Source","來源")],["receiver",localText("Receiver","接收")],["result",localText("Result","結果")]]:[])];
  if(!choices.some(([v])=>v===state.view))state.view=choices[0][0];
  renderPreviewSources(entry,state);
  renderPreviewOperation(entry,d);
  renderPreviewViews(choices,state.view);
  if(entryReason(entry)){
    $("preview-canvas-secondary").hidden=true;showDualPreviewLegend();
    previewGeometry=WavegenPreview.draw($("preview-canvas"),null,null,previewColors("1"));
    secondaryPreviewGeometry=null;
    $("preview-note").textContent=t("previewUnavailable");$("preview-tooltip").textContent="";
    for(const key of ["start","end","low","high"]){$("preview-"+key).value="";$("preview-"+key).disabled=true;}
    for(const id of ["preview-source-draft","preview-source-readback","preview-view","preview-fit","preview-in","preview-out","preview-left","preview-right","preview-set"])$(id).disabled=true;
    return;
  }
  let model=null,info=null,extra="";
  if(arb){
    const valid=validArbitraryPlayback(arbitraryPlaybackArgs(d,selectedChannelNumber()));
    if(state.source==="draft" && valid){
      if(d.source==="csv"&&d.file?.revision===context?.revision)info=d.file.inspection;
      if(d.source==="memory")info=arbitrarySegment(arbitraryCatalog(),d.memory);
      if(d.source==="builtin")model=WavegenPreview.builtin(d.builtin,d.playback,state.view);
      if(info)model=WavegenPreview.arbitrary(info,d.playback,state.view);
    } // full Arbitrary playback readback is not a supported Core source
    const timing=$("stage4-arb-timing");
    if(timing)timing.textContent=info&&valid
      ? localText("Duration: ","長度：")+engineeringValue(info.sample_count/d.playback.sample_rate_hz,"s")+" · "+
        localText("Sample interval: ","樣本間隔：")+engineeringValue(1/d.playback.sample_rate_hz,"s")+" · "+
        localText("Nominal repetition: ","名義重複率：")+engineeringValue(d.playback.sample_rate_hz/info.sample_count,"Hz")
      : state.source==="draft"&&!valid ? t("draftInvalid")
        : localText("Sample count and duration unknown.","樣本數與長度未知。");
    if(model?.decimated)extra=localText("Min/max retained points only; missing samples cannot be resolved by zoom.","僅保留極值點；放大不能還原缺少的樣本。");
    if(d.source==="builtin"&&model)extra=localText("Built-in schematic; no original samples or time scale.","內建波形示意；無原始樣本或時間尺度。");
  }else model=dualChannelPreview(entry,d,state.view);
  if (entry.key==="phase-sync" && currentModel()?.capabilities.channel_count===1 && !outputPolarity(1,null)) {
    extra+=localText(" Read Output Setup to confirm polarity."," 請讀取輸出設定以確認極性。");
  }
  if (model?.timingUnknown) extra+=localText(" Trigger/gate timing is unknown; the trace is schematic.",
    " 觸發／閘控時序未知；波形僅為示意。");
  if (model?.voltageLimitsUncertain) extra+=localText(" Voltage limits are not confirmed for all affected channels.",
    " 尚未確認所有受影響通道的電壓限制。");
  if (model?.combineLoadUncertain) extra+=localText(
    " Combine scaling and limits are not verified for differing or unknown loads.",
    " 負載不同或未知，合併比例及限制未經確認。");
  if (model?.missingChannels?.length) extra += " " + model.missingChannels.map(ch=>"CH"+ch).join(" / ") +
    " · " + localText("Unavailable: advanced other-channel source is not modeled.","無法預覽：未建立進階其他通道來源模型。");
  if (model?.discrete && !model.decimated) extra += " " +
    localText("Sample intervals are illustrative, not instrument interpolation.","樣本區間僅為示意，並非儀器內插。");
  const automatic=WavegenPreview.fit(model);
  reconcilePreviewAxes(model,state);
  if(state.auto||!state.range)state.range=automatic;
  const range=state.range, stacked=state.view==="stacked"&&model?.traces?.length===2;
  const traceChannel=arb?selectedChannelNumber():model?.channel??1;
  const colors={...previewColors(String(traceChannel)),secondary:previewColors("2").signal};
  const main=stacked?{...model.traces[0],tooltipTraces:model.traces}:model;
  $("preview-canvas-secondary").hidden=!stacked;
  showDualPreviewLegend(Boolean(model?.traces), stacked);
  previewGeometry=WavegenPreview.draw($("preview-canvas"),main,range,colors);
  secondaryPreviewGeometry=stacked ? WavegenPreview.draw($("preview-canvas-secondary"),
    {...model.traces[1],tooltipTraces:model.traces},range,previewColors("2")) : null;
  $("preview-note").textContent=model&&automatic&&(previewGeometry||secondaryPreviewGeometry||!$("preview-canvas").getContext)
    ? (model.traces?"CH1 / CH2 · ":"CH"+traceChannel+" · ")+t(model.quality)+" · "+t("previewDisclaimer")+" "+extra
    : (entry.key==="voltage-coupling" && state.source==="draft"
        ? voltagePreviewReason(d)
        : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="enable" && d.tracking==="off"
          ? localText("Disabling tracking does not copy waveform settings. Use Readback to view current waveforms.","停用追蹤不會複製波形設定。請使用讀回值查看目前波形。")
          : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="enable" &&
              d.previewOperationExplicit && !$("preview-operation-fields").hidden
            ? localText("Cannot preview tracking configuration with the current reference settings or channel limits. Check the settings or select Tracked waveform.","目前參考設定或通道限制無法預覽追蹤設定，請確認設定或選擇追蹤波形。")
            : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="update" &&
                d.previewOperationExplicit && !$("preview-operation-fields").hidden
              ? localText("Cannot preview tracked waveform with the current draft settings or channel limits. Check the settings or select Tracking configuration.","目前草稿設定或通道限制無法預覽追蹤波形，請確認設定或選擇追蹤設定。")
              : t("previewUnavailable"))+" "+extra;
  if(model?.conservativeBounds)$("preview-note").textContent+=" "+t("conservativeBounds");
  renderPreviewRangeFields(model,state);
  for(const id of ["preview-fit","preview-in","preview-out","preview-left","preview-right","preview-set"])$(id).disabled=!automatic;
  $("preview-tooltip").textContent="";
}

function modeFamily(entry) { return entry?.category === "waveform" ? "cw" : entry?.category; }
function modeOptions(family) {
  return editorCategories.find(item => item.id === (family === "cw" ? "waveform" : family))?.entries ?? [];
}
function operatingTypeKey(type) {
  return type === "am-dssc" ? "am" : ["linear","logarithmic"].includes(type) ? "frequency-sweep" : type;
}
function renderOperatingFields(entry) {
  const show = selectedCategory === "operating-mode" && SettingsEditor.isEditor(entry);
  $("operating-fields").hidden = !show;
  if (!show) return;
  const family = modeFamily(entry);
  replaceOptions($("operating-family"), [["cw",t("continuous")],["modulation",t("modeModulation")],
    ["burst",t("modeBurst")],["sweep",t("modeSweep")]], family);
  const choices = modeOptions(family).flatMap(option => option.key === "am"
    ? [["am","AM"],["am-dssc","AM-DSSC"]]
    : option.key === "frequency-sweep" ? [["linear",localText("Linear","線性")],["logarithmic",localText("Logarithmic","對數")]]
    : [[option.key,localized(option)]]);
  const subtype = entry.key === "am" && editorDraft?.values.am_type === "dssc" ? "am-dssc"
    : entry.key === "frequency-sweep" ? editorDraft?.values.spacing ?? "linear" : entry.key;
  $("operating-type-label").textContent = family === "cw" ? t("waveform") : t("modeType");
  $("operating-family-help").textContent = localText("Choose continuous generation, modulation, burst or sweep.","選擇連續波形、調變、突發或掃頻。");
  const typeHelp = {
    cw: ["Choose the waveform to generate.","選擇要產生的波形類型。"],
    modulation: ["Choose how the carrier is modulated.","選擇載波的調變方式。"],
    burst: ["Choose counted or gated burst.","選擇計數或閘控突發。"],
    sweep: ["Choose linear, logarithmic or list sweep.","選擇線性、對數或清單掃頻。"],
  };
  $("operating-type-help").textContent=localText(...typeHelp[family]);
  replaceOptions($("operating-type"), choices, subtype);
  for (const option of $("operating-type").children) {
    const reason = entryReason(commandByKey.get(operatingTypeKey(option.value)));
    option.disabled = Boolean(reason);
    if (reason) option.label += " — " + t(reason);
  }
}
function selectOperatingType(type, explicit = true) {
  if (lockReason() || selectedCategory !== "operating-mode") return;
  const key = operatingTypeKey(type);
  const entry = commandByKey.get(key);
  if (!entry || !modeCategories.includes(entry.category) || entryReason(entry)) return;
  selectedCommand = key; rememberOperatingChoice(key); restoreDraft();
  editorDraft.selectionDirty = true;
  if (explicit && key === "am") editorDraft.values.am_type = type === "am-dssc" ? "dssc" : "normal";
  if (explicit && key === "frequency-sweep") editorDraft.values.spacing = type;
  renderWorkspace(); updateButtons();
}
function renderWorkspace() {
  const entry = commandByKey.get(selectedCommand);
  renderStaticFieldHelp();
  $("operating-fields").hidden = true;
  editorTriggerButton = null;
  const scope=evidenceScope();
  const info=$("workspace-info");
  const focused=info.dataset.rawScope===scope && info.contains(document.activeElement) ? document.activeElement.id : null;
  info.dataset.rawScope=scope;
  workflowEditor.clear();
  $("workspace-read-actions").replaceChildren();
  $("workspace-read-actions").hidden = true;
  $("editor-sync-controls").hidden = true;
  $("workspace-output-control").hidden=true;
  if(activeWorkspaceDraft)activeWorkspaceDraft.confirmClear=false;
  activeWorkspaceDraft = null;workspaceControls=[];workspaceButtons=[];workspaceSwitches=[];
  $("stage4-reason").textContent = "";
  $("stage4-reason").hidden = true;
  arbitraryMemoryControl = null;nativeSequenceControls=[];arbitraryCatalogPanel=null;
  secondaryPreviewGeometry = null;
  $("preview-canvas-secondary").hidden = true;
  $("preview-operation-fields").hidden = true;
  $("preview-operation-single").hidden = true;
  showDualPreviewLegend();
  renderWorkspaceRelationship();
  if (!entry) {
    $("workspace-title").textContent = t("selectCommand");
    $("workspace-purpose").textContent = "";
    $("workspace-channel").hidden = true;
    sine.hidden = true;
    $("editor-preview").hidden = true;
    $("workspace-output").hidden = true;
    $("diagnostic-fields").hidden = true;
    $("workspace-execute").hidden = true;
    for (const id of ["editor-read", "apply", "workspace-on", "workspace-off"]) $(id).hidden = true;
    const note = document.createElement("p");
    note.textContent = t("noMatches");
    $("workspace-info").replaceChildren(note);
    renderLatest();
    return;
  }
  $("workspace-title").textContent = localized(selectedCategory === "operating-mode" ? operatingEntry : entry);
  $("workspace-purpose").textContent = selectedCategory === "operating-mode"
    ? localText("Configure the selected channel operating mode and waveform.", "設定所選通道的運作模式及波形。")
    : workspacePurposes[entry.key]?.[language === "zh-TW" ? 1 : 0] ?? "";
  const selectedChannel = ["sine", "read", "output"].includes(entry.editor)
    || ["waveform", "modulation", "burst", "sweep"].includes(entry.category)
    || entry.category === "arbitrary" || ["output-setup", "tracking"].includes(entry.key)
    || (entry.category === "workflows" && entry.key !== "software-sequence");
  $("workspace-channel").hidden = !selectedChannel;
  sine.hidden = !SettingsEditor.isEditor(entry);
  if (sine.hidden) $("editor-preview").hidden = true;
  $("workspace-output").hidden = entry.editor !== "output";
  $("diagnostic-fields").hidden = entry.editor !== "diagnostics";
  const executable = ["read", "trigger", "diagnostics", "dual"].includes(entry.editor) || entry.key === "information";
  $("workspace-execute").hidden = !executable;
  $("workspace-execute").className = ["diagnostics", "trigger"].includes(entry.editor) ? "primary" : "secondary";
  for (const id of ["editor-read", "apply"]) $(id).hidden = sine.hidden;
  $("workspace-output-control").hidden=$("workspace-output").hidden;
  $("workspace-execute").textContent = entry.editor === "dual" && context?.mode === "dry-run"
    ? localText("Plan read","規劃讀取") : t(entry.key === "information" ? "informationRead"
      : entry.editor === "trigger" ? "busTrigger" : entry.editor === "diagnostics" ? "drainErrors" : "read");
  $("workspace-info").replaceChildren();
  const model = currentModel();
  if (entry.key === "information") renderSystemInformation(info,model);
  if (dualAndArbitraryKeys.has(entry.key)) renderDualAndArbitraryWorkspace(entry);
  if (entry.editor === "workflow") workflowEditor.render(entry,$("workspace-info"));
  if (SettingsEditor.isEditor(entry)) renderSettingsEditor(entry);
  renderOperatingFields(entry);
  if (focused && document.activeElement===document.body && info.contains($(focused))) $(focused).focus?.({preventScroll:true});
  if (dualAndArbitraryKeys.has(entry.key)) drawDualAndArbitraryPreview(entry);
  renderLatest();
}

function renderWorkbench({preserveFocus = false, sameContext = true} = {}) {
  // Capture the current control immediately before an authoritative redraw,
  // not when an earlier request began or after its recovery has completed.
  const focused = document.activeElement;
  const restore = preserveFocus && workspaceContains(focused);
  const id = restore && sameContext ? focused.id : null;
  renderBrowser();
  renderWorkspace();
  if (restore && document.activeElement === document.body) {
    const target = id ? document.getElementById(id) : null;
    if (target && workspaceContains(target) && !target.disabled) target.focus({preventScroll:true});
    // Do not focus a disabled, removed or different-context operation.
    if (document.activeElement === document.body) $("workspace-title").focus({preventScroll:true});
  }
}

function renderModelOptions() {
  const choices = models.map((model) => [model.model_id, model.display_name]);
  replaceOptions($("planning-model"), choices, context?.planning_model);
  replaceOptions($("expected-model"), [["", t("auto")], ...choices], context?.expected_model ?? "");
  renderResourceOptions();
}

function renderResourceOptions() {
  const selected = $("resources").value;
  const placeholder = active?.action === "scan" && !terminal.has(active.status) ? "scanning" : scanResourcesLoaded
    ? discovered.length ? "selectResource" : "noResources" : scanJobId && history.get(scanJobId)?.status === "failed" ? "scanFailed" : "scanToLoad";
  $("resource").placeholder = t("waitingScan");
  replaceOptions($("resources"), [["", t(placeholder)], ...discovered.map((entry) => [
    entry.resource, [entry.resource, entry.manufacturer, entry.model].filter(Boolean).join(" - "),
  ])], selected);
}

function isCurrentScan(job, selection = context) {
  return selection?.mode === "live" && job?.action === "scan"
    && job.context_revision === selection.revision;
}

function clearScanResources() {
  scanResourcesLoaded = false;
  discovered = [];
  renderResourceOptions();
  updateButtons();
}

function selectScan(job) {
  const jobId = job?.job_id ?? null;
  if (scanJobId === jobId) return;
  scanJobId = jobId;
  clearScanResources();
}

function restoreScanResources(job) {
  if (!isCurrentScan(job) || job.job_id !== scanJobId || job.status !== "finished") return;
  if (!Array.isArray(job.scan_resources)) {
    // A newer Scan or context may have invalidated this detail since observation.
    clearScanResources();
    return;
  }
  scanResourcesLoaded = true;
  discovered = job.scan_resources;
  renderResourceOptions();
  updateButtons();
}

function renderPreferences() {
  document.documentElement.lang = language;
  document.documentElement.dataset.theme = $("theme").value;
  const theme = $("theme").value;
  $("theme-icon").textContent = {system:"◐", light:"☀", dark:"☾"}[theme] ?? "◐";
  $("theme-label").textContent = t(theme === "system" ? "systemTheme" : theme);
  $("theme").setAttribute("aria-label", t("theme") + ": " + $("theme-label").textContent);
  $("language-label").textContent = language === "zh-TW" ? "繁體中文" : "English";
  $("language").setAttribute("aria-label", t("language") + ": " + $("language-label").textContent);
  for (const item of document.querySelectorAll("[data-text]")) item.textContent = t(item.dataset.text);
  for (const item of document.querySelectorAll("[data-label]")) item.setAttribute("aria-label", t(item.dataset.label));
  $("command-filter").placeholder = t("filter");
  $("command-filter").setAttribute("aria-label", t("filter"));
  renderModelOptions();
  renderReadback();
  renderHistory();
  renderStatus();
  renderDetailSummary();
  renderWorkbench();
  updateButtons();
  $("show-commands").textContent = t($("workbench").hidden === false ? "hideCommands" : "showCommands");
  if ($("info").hidden === false) renderSupported();
}

function renderContext(next) {
  const previous = context, previousChannel = $("channel").value;
  context = next;
  mutationEpoch = Math.max(mutationEpoch, next.mutation_epoch ?? 0);
  if (previous && (previous.file_generation ?? 0) !== (next.file_generation ?? 0)) {
    let revoked = false;
    // Shutdown may revoke staged paths without changing the device context.
    // Preserve parameter drafts and non-file reviews across the transition.
    for (const [key, draft] of drafts) {
      if (key.startsWith("stage4:") && draft.file?.file_token) {
        draft.file = null;
        revoked = true;
      } else if (key.startsWith("workflow:")) {
        let changed = false;
        for (const step of draft.steps ?? []) {
          if (step.file) {
            step.file = null;
            changed = true;
          }
        }
        if (changed) {
          draft.review = null;
          draft.reviewError = null;
          revoked = true;
        }
      }
    }
    if (revoked) {
      errorKey = "invalid_file_token";
      errorReasonKey = "";
      renderStatus();
    }
  }
  if (previous && (previous.revision !== next.revision || previous.backend !== next.backend
    || previous.mode !== next.mode)) selectScan(null);
  $("mode").value = next.mode;
  $("backend").value = next.backend;
  $("resource").value = next.resource;
  $("detected-model").textContent = models.find((item) => item.model_id === next.detected_model)?.display_name ?? "—";
  $("authorized").checked = next.authorized;
  renderModelOptions();
  const modelId = next.mode === "live" ? next.detected_model : next.planning_model;
  const channels = models.find((item) => item.model_id === modelId)?.capabilities.channel_count ?? 0;
  replaceOptions($("channel"), Array.from({ length: channels }, (_, i) => [String(i + 1), "CH" + (i + 1)]), $("channel").value);
  restoreOperatingChoice(); restoreDraft();
  renderReadback();
  renderWorkbench({preserveFocus: Boolean(previous), sameContext:
    previous?.host_id === next.host_id && previous?.revision === next.revision
    && previous?.mode === next.mode && previous?.planning_model === next.planning_model
    && previous?.detected_model === next.detected_model && previousChannel === $("channel").value});
  updateButtons();
}

function draftScope(entry) {
  const {mode, backend, resource, expected_model, planning_model, detected_model} = context ?? {};
  const selection = mode === "live" ? [backend, resource, expected_model, detected_model] : [planning_model];
  return [mode, ...selection, entry.key === "sync-output" ? null : $("channel").value || "1", entry.key];
}

function freshDraft(entry, carrier) {
  const values = SettingsEditor.defaults(entry, carrier);
  return {values, cleanValues: JSON.stringify(values), selectionDirty: false, units: {},
    preview: {source: "draft", view: "signal", range: null, auto: true}};
}

function restoreDraft() {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry)) return;
  const scope = draftScope(entry);
  const scopeKey = JSON.stringify(scope);
  const available = SettingsEditor.carriers(entry, currentModel());
  const ch = $("channel").value || "1";
  const basic = context?.readback?.[ch + ":basic"];
  const wave = context?.readback?.[ch + ":waveform"];
  const observed = sourceCurrent(wave, ch + ":waveform") ? waveformEntry(wave.data)
    : sourceCurrent(basic, ch + ":basic") ? waveformEntry(basic.data) : null;
  const last = editorCarriers.get(scopeKey);
  editorCarrier = available.includes(last) ? last : available.includes(observed) ? observed : available[0] ?? null;
  if (context && available.length) {
    editorCarriers.delete(scopeKey); editorCarriers.set(scopeKey, editorCarrier);
    if (editorCarriers.size > draftLimit) editorCarriers.delete(editorCarriers.keys().next().value);
  }
  const key = JSON.stringify([...scope, editorCarrier]);
  if (key === draftKey && editorDraft) return;
  draftKey = key;
  editorDraft = drafts.get(key) ?? freshDraft(entry, editorCarrier);
  if (context) {
    rememberDraft(key,editorDraft);
  }
}

function editorPayload(preview = false, values = editorDraft?.values) {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry) || !values) return null;
  return SettingsEditor.payload(entry, editorCarrier, values, currentModel(), context?.mode,
    Number($("channel").value || 1), {preview});
}

function editorReadAction(entry) {
  if (!context || context.mode === "dry-run" || (entry.key === "tracking" && entryReason(entry))) return null;
  if (entry.key === "sync-output") return "readback-sync";
  if (entry.key === "output-setup") return "readback-output";
  // A waveform preview also needs fresh active-mode evidence. Read both
  // sources in the existing explicit selected-channel foreground job.
  return "read-settings";
}

function editorSourceKeys(entry) {
  const prefix = ($("channel").value || "1") + ":";
  if (entry.key === "sync-output") return ["sync"];
  if (entry.key === "output-setup") return [prefix + "output"];
  return [prefix + "waveform", prefix + "advanced"];
}

function editorDirty(draft) {
  return Boolean(draft?.selectionDirty || (draft && JSON.stringify(draft.values) !== draft.cleanValues));
}
function editorReadScope() {
  return JSON.stringify([evidenceScope(), context?.backend, context?.resource, draftKey, editorCarrier]);
}
function editorReadRecords(job, action, channel) {
  const current = context?.readback ?? {};
  const fresh = {};
  if (action === "read-settings") {
    for (const [key, source] of Object.entries(job.result?.sources ?? {})) {
      const record = current[key];
      if (!key.startsWith(channel + ":") || source?.state !== "available" || record?.state !== "available"
          || !source.last_success_at || source.last_success_at !== record.last_success_at
          || source.attempted_at !== record.attempted_at || !sameData(source.data,record.data)) continue;
      fresh[key] = record;
    }
  } else {
    const key = action === "readback-sync" ? "sync" : channel + (action === "readback-output" ? ":output" : ":basic");
    const record = current[key], time = observationTime(record?.last_success_at);
    if (record?.state === "available" && Number.isFinite(time)
        && time >= observationTime(job.created_at) && time <= observationTime(job.completed_at)
        && sameData(record.data,job.result)) fresh[key] = record;
  }
  return fresh;
}
function editorReadValues(entry, carrier, records, channel, omitted) {
  if (entry.key === "sync-output") return SettingsEditor.readbackValues(entry,carrier,records.sync?.data);
  if (entry.key === "output-setup") {
    const key = channel + ":output";
    return SettingsEditor.readbackValues(entry,carrier,records[key]?.data);
  }
  const main = records[channel + ":waveform"] ?? records[channel + ":basic"];
  if (!main?.data || waveformEntry(main.data) !== carrier) return {};
  const advanced = records[channel + ":advanced"]?.data;
  return SettingsEditor.readbackValues(entry,carrier,main.data,
    entry.key === "tracking" || advancedEntry(advanced) === entry.key ? advanced : undefined,{omitted});
}
function editorReadNotice(previous, next, incoming, omitted) {
  const unchanged = sameData(previous,next);
  let message = next === previous ? t("copyCombinationRejected") : unchanged && Object.keys(incoming).some(key => sameData(incoming[key],next[key])) ? localText("Settings already match.","設定已相符。") : t(unchanged ? "noCompatible" : "compatibleCopy");
  const retained = SettingsEditor.retainedReadbackFields(incoming,next,omitted);
  if (retained.length) {
    message += " " + t("retainedReadback") + ": " + retained.map(key => {
      const observed = omitted[key];
      if (observed === undefined) return editorLabel(key);
      const value = key === "tracked_mode" ? editorOption(next.tracked_mode)
        : key === "load" ? (next.load === "50" ? "50 Ω" : editorOption(next.load))
        : next.voltage_form === "levels" ? next.high_level_v + " / " + next.low_level_v + " V"
          : next.amplitude_vpp + " Vpp / " + next.offset_v + " V";
      return editorLabel(key) + " (" + observed + " → " + value + ")";
    }).join(", ");
  }
  return message;
}
function finishEditorRead(job, intent) {
  // A read initiated in another workspace, context or tab may update the
  // result display, but must never change this editor.
  if (hostInvalid || contextUncertain || syncing || mutationUncertain
      || intent.scope !== editorReadScope() || intent.draft !== editorDraft
      || job.context_revision !== intent.revision || job.action !== intent.action
      || job.status !== "finished" || job.error || !job.result) return;
  const channel = intent.channel;
  if (intent.action !== "readback-sync" && Number(job.channel) !== channel) return;
  if (context.active_job || active || (context.mode === "live" && liveResourceReason())) return;
  const records = editorReadRecords(job,intent.action,channel);
  let entry = commandByKey.get(selectedCommand), carrier = editorCarrier;
  let target = editorDraft;
  const observed = observedOperatingEntry(channel,records,record => record?.state === "available");
  if (selectedCategory === "operating-mode") {
    if (observed && !entryReason(commandByKey.get(observed.key))) {
      entry = commandByKey.get(observed.key); carrier = observed.carrier;
      const key = JSON.stringify([...draftScope(entry),carrier]);
      target = drafts.get(key) ?? freshDraft(entry,carrier);
    }
  }
  const omitted = {};
  const incoming = editorReadValues(entry,carrier,records,channel,omitted);
  if (!Object.keys(incoming).length) {
    $("editor-copy-note").textContent = t("noCompatible");
    return;
  }
  const previous = target.values;
  const next = SettingsEditor.mergeReadback(entry,carrier,previous,incoming,currentModel(),context.mode,channel);
  if (next === previous) {
    $("editor-copy-note").textContent = editorReadNotice(previous,next,incoming,omitted);
    return;
  }
  if ((editorDirty(editorDraft) || editorDirty(target)) && !window.confirm(t("confirmReadOverwrite"))) {
    $("editor-copy-note").textContent = t("readEditsRetained");
    return;
  }
  if (selectedCategory === "operating-mode") {
    selectedCommand = entry.key; rememberOperatingChoice(entry.key);
    const scope = draftScope(entry), scopeKey = JSON.stringify(scope);
    editorCarriers.delete(scopeKey); editorCarriers.set(scopeKey,carrier);
    if (editorCarriers.size > draftLimit) editorCarriers.delete(editorCarriers.keys().next().value);
    const key = JSON.stringify([...scope,carrier]);
    rememberDraft(key,target); draftKey = key; editorCarrier = carrier; editorDraft = target;
  }
  const baseline = JSON.parse(target.cleanValues);
  for (const key of Object.keys(next)) {
    if (!sameData(next[key],previous[key]) || (Object.hasOwn(incoming,key) && sameData(next[key],incoming[key])))
      baseline[key] = next[key];
  }
  target.values = next; target.cleanValues = JSON.stringify(baseline);
  // Copying fresh carrier fields is not confirmation of an unread operating
  // mode. Clear an explicit selection only if its own evidence was accepted.
  const selectionRead = entry.key === "tracking"
    ? waveformEntry((records[channel + ":waveform"] ?? records[channel + ":basic"])?.data) === carrier
    : observed?.key === entry.key && observed.carrier === carrier
      && (entry.key !== "am" || (Object.hasOwn(incoming,"am_type") && next.am_type === incoming.am_type))
      && (entry.key !== "frequency-sweep" || (Object.hasOwn(incoming,"spacing") && next.spacing === incoming.spacing));
  if (selectionRead) target.selectionDirty = false;
  renderWorkspace();
  $("editor-copy-note").textContent = editorReadNotice(previous,next,incoming,omitted);
  if (job.result.ok === false) $("editor-copy-note").textContent += " " + t("readbackPartial");
  if (["counted","frequency-sweep"].includes(entry.key)) $("editor-copy-note").textContent += " " + t("noAutomaticDelay");
  updateButtons();
}

function readbackPreviewPayload(entry) {
  const keys = editorSourceKeys(entry);
  const records = context?.readback ?? {};
  const main = records[keys[0]];
  if (!sourceCurrent(main, keys[0]) || waveformEntry(main.data) !== editorCarrier) return null;
  const ch = $("channel").value || "1";
  const advanced = records[ch + ":advanced"];
  if (!sourceCurrent(advanced, ch + ":advanced")) return null;
  if (SettingsEditor.isAdvanced(entry) ? advancedEntry(advanced.data) !== entry.key
    : advanced.data.advanced_mode !== "CW") return null;
  const values = SettingsEditor.readbackValues(entry, editorCarrier, main.data, advanced.data, {observed: true});
  values.delay_enabled = false;
  const delay = advanced.data.settings?.trigger_delay_s;
  if (Number.isFinite(delay) && delay >= 0) {
    values.delay_enabled = true;
    values.trigger_delay_s = delay;
  }
  return SettingsEditor.payload(entry, editorCarrier, values, currentModel(), "simulate", Number(ch), {preview: true, observed: true});
}


function editorOption(value) {
  return SettingsEditor.option(value, language === "zh-TW");
}
function editorLabel(key) {
  return SettingsEditor.label(key, language === "zh-TW");
}
function editorUnitKey(spec, index) { return spec.key + (index === undefined ? "" : ":" + index); }
function editorNumber(spec, value, index) {
  const wrap = document.createElement("div"); wrap.className = "editor-number";
  const input = document.createElement("input");
  input.type = "number"; input.step = spec.integer ? "1" : "any"; input.required = true;
  input.name = editorUnitKey(spec, index);
  input.id = "editor-" + input.name;
  input.setAttribute("aria-label", SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units) + (index === undefined ? "" : " " + (index + 1)));
  const [,factor] = SettingsEditor.fixedUnit(spec.units);
  input.value = typeof value === "number" ? String(SettingsEditor.scaleDecimal(value, factor, true)) : value ?? "";
  if (spec.range) input.title = spec.range.map(x => Number.isFinite(x) ? String(SettingsEditor.scaleDecimal(x,factor,true)) : "∞").join(" – ");
  wrap.append(input);
  editorControls.push({spec, input, factor, index});
  return wrap;
}

function moveListPoint(from, to) {
  const points = editorDraft.values.frequencies_hz;
  if (lockReason() || to < 0 || to >= points.length) return;
  const [value] = points.splice(from, 1); points.splice(to, 0, value);
  // Preserve physical values when reordering.
  renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
  focusVisible("editor-frequencies_hz:" + to);
}

function renderEditorList(spec) {
  const wrap = document.createElement("div"); wrap.className = "editor-full editor-list";
  const title = document.createElement("h4"); title.textContent = SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units);
  const values = editorDraft.values[spec.key];
  const toolbar = document.createElement("div"); toolbar.className = "row editor-list-toolbar";
  const count = document.createElement("span"); count.className = "muted"; count.textContent = values.length + " / " + spec.length[1];
  toolbar.append(title, count); wrap.append(toolbar);
  const help = document.createElement("p"); help.className = "field-help"; help.id = "editor-help-" + spec.key;
  help.textContent = editorFieldHelp(spec);
  const table = document.createElement("table"); table.className = "editor-list-table";
  const head = document.createElement("thead"); const header = document.createElement("tr");
  for (const value of ["#", SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units), localText("Actions","操作")]) { const cell = document.createElement("th"); cell.textContent = value; header.append(cell); }
  head.append(header); table.append(head);
  const body = document.createElement("tbody"); table.append(body);
  for (let i = 0; i < values.length; i++) {
    const row = document.createElement("tr"); row.className = "editor-point";
    const index = document.createElement("span"); index.textContent = String(i + 1);
    const up = makeButton(t("moveUp"), () => moveListPoint(i, i - 1), "secondary");
    const down = makeButton(t("moveDown"), () => moveListPoint(i, i + 1), "secondary");
    const remove = makeButton(t("removePoint"), () => {
      if (lockReason() || values.length <= spec.length[0]) return;
      values.splice(i, 1);
      renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
      focusVisible("editor-frequencies_hz:" + Math.min(i, values.length - 1));
    }, "secondary");
    const indexCell = document.createElement("td"); indexCell.append(index);
    const valueCell = document.createElement("td"); valueCell.append(editorNumber(spec, values[i], i));
    editorControls.at(-1).input.setAttribute("aria-describedby", help.id);
    const actionCell = document.createElement("td"); const actions = document.createElement("div"); actions.className = "row"; actions.append(up, down, remove); actionCell.append(actions);
    row.append(indexCell, valueCell, actionCell);
    editorListButtons.push([up, i === 0], [down, i === values.length - 1], [remove, values.length <= spec.length[0]]);
    body.append(row);
  }
  const add = makeButton(t("addPoint"), () => {
    if (lockReason() || values.length >= spec.length[1]) return;
    values.push(values.at(-1) || 1000);
    renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
    focusVisible("editor-frequencies_hz:" + (values.length - 1));
  }, "secondary");
  editorListButtons.push([add, values.length >= spec.length[1]]);
  toolbar.append(add);
  const scroll = document.createElement("div"); scroll.className = "table-scroll"; scroll.append(table); wrap.append(scroll, help);
  return wrap;
}

function renderStaticFieldHelp() {
  const help = {
    "planning-model": ["Choose a registered model for Simulate or Dry-run, not a physical identity.","選擇模擬或預演使用的已登錄機型，不代表實機身分。"],
    backend: ["Select the VISA backend for an explicit Live resource.","選擇明確實機資源使用的 VISA 後端。"],
    authorized: ["Permit supported Live writes; Core safety checks still apply.","允許已支援的實機寫入；仍須符合 Core 安全檢查。"],
    resources: ["Select an explicitly scanned resource to identify it.","選擇經明確掃描的資源進行辨識。"],
    "command-filter": ["Filter commands in the current category.","篩選目前分類內的指令。"],
    "detail-readback-source": ["Inspect retained current-context evidence without another instrument query.","檢視目前情境保留的讀回資料，不會再次查詢儀器。"],
    "preview-view": ["Choose the representation of the selected preview source.","選擇所選預覽來源的呈現方式。"],
    "preview-start": ["Start of the horizontal display range.","水平顯示範圍起點。"],
    "preview-end": ["End of the horizontal range; greater than the start.","水平顯示範圍終點，須大於起點。"],
    "preview-low": ["Lower bound of the vertical display range.","垂直顯示範圍下限。"],
    "preview-high": ["Upper bound of the vertical range; greater than the lower bound.","垂直顯示範圍上限，須大於下限。"],
  };
  for(const [id,words] of Object.entries(help)) $(id+"-help").textContent=localText(...words);
  $("workspace-channel-help").textContent=editorFieldHelp({key:"channel"});
  $("editor-carrier-help").textContent=editorFieldHelp({key:"carrier"});
  $("max-reads-help").textContent=editorFieldHelp({key:"max_reads",type:"number",range:[1,100]});
}
function editorFieldHelp(spec) {
  const descriptions = {
    frequency_hz: ["Carrier repetition frequency.","載波的重複頻率。"],
    amplitude_vpp: ["Peak-to-peak voltage at the selected load.","所選負載下的峰對峰電壓。"],
    offset_v: ["DC component of the waveform.","波形的直流分量。"],
    high_level_v: ["Programmed maximum voltage.","設定的最高電壓。"],
    low_level_v: ["Programmed minimum voltage.","設定的最低電壓。"],
    voltage_v: ["Constant output voltage.","固定輸出電壓。"],
    phase_deg: ["Waveform phase relative to its reference.","相對於參考的波形相位。"],
    duty_cycle_percent: ["Percentage of each period at the high level.","每個週期維持高電位的比例。"],
    pulse_width_s: ["Time between the 50% points of the rising and falling edges.","上升與下降緣 50% 點之間的時間。"],
    bandwidth_hz: ["Configured noise bandwidth.","設定的雜訊頻寬。"],
    bit_rate_bps: ["Number of bits per second.","每秒位元數。"],
    trigger_source: ["Select how the operation is triggered.","選擇操作的觸發方式。"],
    dwell_s: ["Time spent at each programmed point.","各設定點的停留時間。"],
    count: ["Number of waveform cycles in a counted burst.","計數突發的波形週期數。"],
    period_s: ["Start-to-start interval between bursts.","兩次突發開始之間的間隔。"],
    "voltage_form": ["Choose amplitude/offset or high/low representation.", "選擇振幅／偏移或高／低電位表示方式。"],
    "load": ["Expected output termination, configured together with the waveform; affects the programmed voltage. Use Output Setup to change only the load.", "隨波形一起設定預期外部負載，影響設定電壓；若只修改負載，請使用輸出設定。"],
    "load_mode": ["Independently set expected external resistance or high impedance without reconfiguring the waveform.", "獨立設定預期外部電阻或高阻抗，不必重新設定波形。"],
    "load_ohm": ["Expected resistive load in ohms.", "預期電阻負載，單位 Ω。"],
    "symmetry_percent": ["Fraction of the ramp occupied by the rising edge.", "斜坡波上升段占週期的比例。"],
    "edge_form": ["Choose shared or independent edge times.", "選擇共用或獨立邊緣時間。"],
    "edge_time_s": ["Shared rise and fall time.", "共用上升與下降時間。"],
    "leading_edge_s": ["Rise time of the pulse.", "脈衝上升時間。"],
    "trailing_edge_s": ["Fall time of the pulse.", "脈衝下降時間。"],
    "pattern": ["Choose the pseudo-random sequence pattern.", "選擇偽隨機序列樣式。"],
    "source": ["Choose the signal or waveform source.", "選擇訊號或波形來源。"],
    "shape": ["Choose the internal modulation waveform.", "選擇內部調變波形。"],
    "modulation_frequency_hz": ["Frequency of the internal modulating signal.", "內部調變訊號頻率。"],
    "depth_percent": ["Amplitude modulation depth.", "振幅調變深度。"],
    "am_type": ["Choose the AM carrier type.", "選擇 AM 載波類型。"],
    "deviation_hz": ["Frequency excursion from the carrier.", "相對載波的頻率偏移量。"],
    "deviation_deg": ["Phase excursion from the carrier.", "相對載波的相位偏移量。"],
    "deviation_s": ["Pulse-width excursion.", "脈衝寬度偏移量。"],
    "rate_hz": ["Rate of internal switching.", "內部切換速率。"],
    "hop_frequency_hz": ["Alternate frequency for FSK.", "FSK 的替代頻率。"],
    "phase_shift_deg": ["Alternate phase for BPSK.", "BPSK 的替代相位。"],
    "amplitude_percent": ["Added signal amplitude relative to the carrier.", "相加訊號相對於載波的振幅比例。"],
    "trigger_timer_s": ["Interval for timer-triggered events.", "計時器觸發事件的間隔。"],
    "trigger_slope": ["Select the active trigger edge.", "選擇有效觸發邊緣。"],
    "trigger_delay_s": ["Delay between trigger and execution.", "觸發至執行的延遲。"],
    "delay_enabled": ["Include an explicit trigger delay in the request.", "在請求中包含明確的觸發延遲。"],
    "start_phase_deg": ["Phase at the beginning of the burst.", "突發開始時的相位。"],
    "polarity": ["Choose normal or inverted polarity.", "選擇正常或反相極性。"],
    "start_frequency_hz": ["First sweep or frequency-step frequency.", "掃頻或頻率階梯的起始頻率。"],
    "stop_frequency_hz": ["Final sweep or frequency-step frequency.", "掃頻或頻率階梯的終止頻率。"],
    "spacing": ["Choose linear or logarithmic sweep spacing.", "選擇線性或對數掃頻間隔。"],
    "sweep_time_s": ["Duration of the frequency sweep.", "頻率掃頻持續時間。"],
    "hold_time_s": ["Time held at the stop frequency.", "終止頻率的保持時間。"],
    "return_time_s": ["Time returning to the start frequency.", "返回起始頻率的時間。"],
    "frequencies_hz": ["Ordered list of frequency points; duplicates retain their order.", "有序頻率點清單；重複點保留原有順序。"],
    "output_update_group": ["Selected settings are included; unchecked settings are not written. Voltage range changes both bounds. Enabling voltage limits requires the range; changing load with the range also requires an explicit limit state.", "只包含勾選的設定；未勾選的設定不會寫入。電壓範圍同時修改上下限；啟用電壓限制須勾選電壓範圍，同時修改負載與電壓範圍須明確指定限制狀態。"],
    "voltage_limit_low": ["Lowest allowed programmed voltage; set together with the upper limit. Allowed bounds depend on the model and output load.", "允許設定的最低電壓，須與上限成對設定。可用上下限取決於機型及輸出負載。"],
    "voltage_limit_high": ["Highest allowed programmed voltage; at least 0.001 V above the lower limit. Allowed bounds depend on the model and output load.", "允許設定的最高電壓，須至少比下限高 0.001 V。可用上下限取決於機型及輸出負載。"],
    "voltage_limits_enabled": ["Enable or disable the custom voltage setting limits; not a measurement or clamp.", "啟用或停用自訂電壓設定限制，不是即時量測或箝位。"],
    "autorange_enabled": ["Automatically select the internal amplitude range. Disabling may avoid range switching but affect accuracy.", "自動選擇內部振幅量程；停用可減少量程切換，但可能影響精度。"],
    "source_channel": ["Channel providing the source signal.", "提供來源訊號的通道。"],
    "tracked_mode": ["Choose the advanced mode of the tracked waveform.", "選擇追蹤波形的進階模式。"],
    "mode": ["Choose the operating mode for this operation.", "選擇此操作的運作模式。"],
    "verify_readback": ["Request verification of advanced settings.", "要求驗證進階設定讀回。"],
    "verify_waveform_readback": ["Request verification of waveform settings.", "要求驗證波形設定讀回。"],
    "sample_rate_hz": ["Number of waveform samples played per second.", "每秒播放的波形樣本數。"],
    "name": ["Name of the waveform or sequence.", "波形或序列名稱。"],
    "waveform": ["Select or enter the waveform used by this step.", "選擇或輸入此步驟使用的波形。"],
    "play_control": ["Choose how the sequence step is played.", "選擇序列步驟的播放方式。"],
    "repeat_count": ["Number of repetitions for this step.", "此步驟重複播放的次數。"],
    "reference_channel": ["Reference channel for this joint operation.", "此聯合操作的參考通道。"],
    "ratio": ["Frequency ratio relative to the reference channel.", "相對參考通道的頻率比例。"],
    "offset_hz": ["Frequency difference from the reference channel.", "相對參考通道的頻率差。"],
    "update_channel": ["Channel whose coupled value is updated.", "要更新耦合數值的通道。"],
    "tracking": ["Choose disabled, equal or inverted tracking.", "選擇停用、同相或反相追蹤。"],
    "receiver": ["Channel receiving the combined signal.", "接收合併訊號的通道。"],
    "combine": ["Select the additional source or disable combination.", "選擇附加來源或停用合併。"],
    "builtin": ["Select a built-in arbitrary waveform.", "選擇內建任意波形。"],
    "memory": ["Select a stored arbitrary waveform.", "選擇已儲存的任意波形。"],
    "channel": ["Channel targeted by this operation.", "此操作的目標通道。"],
    "carrier": ["Carrier waveform for this operation.", "此操作的載波波形。"],
    "category": ["Filter the available step types by category.", "依分類篩選可用步驟類型。"],
    "preset": ["Select the fixed waveform preset.", "選擇固定波形預設。"],
    "on_s": ["Duration of each ON interval.", "每次 ON 的持續時間。"],
    "off_s": ["Duration of each OFF interval.", "每次 OFF 的持續時間。"],
    "cycles": ["Number of ON/OFF cycles.", "ON／OFF 循環次數。"],
    "start_vpp": ["Starting peak-to-peak amplitude.", "起始峰對峰振幅。"],
    "stop_vpp": ["Ending peak-to-peak amplitude.", "結束峰對峰振幅。"],
    "step_vpp": ["Amplitude increment between points.", "相鄰點的振幅步進量。"],
    "frequency_step_hz": ["Frequency increment between points.", "相鄰點的頻率步進量。"],
    "duration_s": ["Duration of this step.", "此步驟的持續時間。"],
    "loop": ["Choose whether to repeat the sequence.", "選擇是否重複序列。"],
    "loopCount": ["Total sequence iterations.", "序列執行的總循環次數。"],
    "view": ["Select the local preview representation.", "選擇本地預覽的呈現方式。"],
    "state": ["Requested state for this operation.", "此操作要求的狀態。"],
    "enabled": ["Requested output state.", "要求的輸出狀態。"],
    "load_builtin": ["Load a built-in waveform if needed.", "需要時載入內建波形。"],
    "seconds": ["Time to wait before the next step.", "下一步驟前的等待時間。"],
    "max_reads": ["Maximum number of error-queue entries to read.", "錯誤佇列讀取筆數上限。"],
  };
  const desc = spec.type === "check" && typeof spec.key==="string" && spec.key.startsWith("update_")
    ? localText("Include this setting in Apply; unchecked settings are not written.","套用時包含此設定；未勾選的設定不會寫入。")
    : spec.key === "count" && spec.bits
    ? localText("Number of bits in a counted PRBS burst.","PRBS 計數突發的位元數。")
    : Object.hasOwn(descriptions,spec.key) ? descriptions[spec.key][language === "zh-TW" ? 1 : 0] : "";
  const [unit,factor] = SettingsEditor.fixedUnit(spec.units);
  const range = spec.range?.map(x => Number.isFinite(x) ? String(SettingsEditor.scaleDecimal(x,factor,true)) : x < 0 ? "−∞" : "∞").join(" – ");
  const dependentRanges = {
    amplitude_vpp: ["Allowed amplitude depends on model, load, offset and waveform settings.","可用振幅取決於機型、負載、偏移及波形設定。"],
    offset_v: ["Allowed offset depends on model, load and amplitude.","可用偏移取決於機型、負載及振幅。"],
    start_vpp: ["Positive amplitude; allowed endpoints depend on model and load.","振幅須為正值；可用端點取決於機型及負載。"],
    stop_vpp: ["Positive amplitude; allowed endpoints depend on model and load.","振幅須為正值；可用端點取決於機型及負載。"],
    step_vpp: ["Positive step; endpoints and point count constrain the allowed increment.","步進須為正值；可用增量受端點與點數限制。"],
    frequency_step_hz: ["Positive step; endpoints, frequency limits and point count constrain the increment.","步進須為正值；可用增量受端點、頻率限制及點數限制。"],
    offset_hz: ["Allowed difference depends on both channels' frequency limits and reference frequency.","可用差值取決於兩通道的頻率限制及參考頻率。"],
    frequency_hz: ["Allowed frequency depends on the model and waveform; coupling also constrains both channels.","可用頻率取決於機型及波形；耦合時還受兩通道限制。"],
    ratio: ["Range 0.001–1000.","範圍 0.001–1000。"],
    max_reads: ["Integer 1–100.","整數 1–100。"],
    dwell_s: ["Positive dwell; allowed duration depends on the operation and number of points.","停留時間須為正值；可用時間取決於操作及點數。"],
    duration_s: ["Positive duration within the host timer and workflow limits.","持續時間須為正值，並符合主機計時器及工作流程限制。"],
    on_s: ["Positive duration within the host timer and workflow limits.","持續時間須為正值，並符合主機計時器及工作流程限制。"],
    off_s: ["Positive duration within the host timer and workflow limits.","持續時間須為正值，並符合主機計時器及工作流程限制。"],
    seconds: ["Non-negative wait within the host timer range.","等待時間須為非負值，並符合主機計時器範圍。"],
    loopCount: ["Integer 1–10000; total execution units are also limited.","整數 1–10000；總執行單元數也有限制。"],
    cycles: ["Integer 1–10000; total execution units are also limited.","整數 1–10000；總執行單元數也有限制。"],
    repeat_count: ["Integer 1–1000000.","整數 1–1000000。"],
    voltage_limit_low: ["",""], voltage_limit_high: ["",""],
  };
  const fallback = spec.type === "number" && !range
    ? localText(...(dependentRanges[spec.key] ?? ["No standalone numeric range is available here; Core checks the submitted settings.","此處沒有可獨立列出的數值範圍；由 Core 驗證提交的設定。"])) : "";
  const rangeText = range ? localText("Nominal range: ","名義範圍：") + range + (unit ? " " + unit : "") : fallback;
  // For editors with a separate load control, show both nominal envelopes
  // instead of a stale load-specific limit. Joint voltage checks remain in Core.
  const voltageKey = spec.key === "amplitude_vpp" ? "amplitude_vpp" : spec.key === "offset_v" ? "offset_v" : null;
  const byLoad = currentModel()?.settings_metadata?.limits?.voltage_by_load;
  const voltageRanges = spec.type === "number" && !range && voltageKey ? ["50","high-z"].flatMap(load => {
    const bounds = byLoad?.[load]?.[voltageKey];
    return bounds?.length === 2 && bounds.every(Number.isFinite)
      ? [(load === "50" ? "50 Ω" : "High Z") + ": " + bounds.join(" – ") + (voltageKey === "amplitude_vpp" ? " Vpp" : " V")] : [];
  }) : [];
  const envelopeText = voltageRanges.length ? localText("Nominal ranges by load: ","各負載名義範圍：") + voltageRanges.join(" / ") : "";
  const count = spec.length ? localText("Points: ","點數：") + spec.length.join(" – ") : "";
  return [desc, rangeText, envelopeText, count].filter(Boolean).join(" ");
}

// The standalone output form presents all fields, while the existing shared
// fields/payload functions keep explicit partial writes (also used by workflows).
function outputUpdateGuidance(values) {
  // Validate only fields selected for this partial write, not the disabled
  // placeholders shown by the shared output editor. Use the shared editor rules.
  const entry = commandByKey.get("output-setup");
  const specs = SettingsEditor.fields(entry,null,values,currentModel(),context?.mode,selectedChannelNumber());
  const invalid = specs.find(spec => !SettingsEditor.valid(spec,values[spec.key]));
  if (invalid) {
    const label = SettingsEditor.fixedLabel(editorLabel(invalid.key),invalid.units);
    if (invalid.type === "number") {
      if (invalid.range?.every(Number.isFinite)) {
        const [,factor] = SettingsEditor.fixedUnit(invalid.units);
        const [min,max] = invalid.range.map(value => SettingsEditor.scaleDecimal(value,factor,true));
        return localText(`${label}: enter a value from ${min} to ${max}.`,`${label}：請輸入 ${min} 至 ${max} 的數值。`);
      }
      return localText(`${label}: enter a valid number.`,`${label}：請輸入有效數值。`);
    }
    return localText(`${label}: select a valid value.`,`${label}：請選擇有效設定值。`);
  }
  if (values.update_voltage_limits_enabled && values.voltage_limits_enabled && !values.update_voltage_limit_low)
    return localText("Select Voltage range when enabling voltage limits.","啟用電壓限制時，請一併勾選電壓範圍。");
  if (values.update_load && values.update_voltage_limit_low && !values.update_voltage_limits_enabled)
    return localText("Select Voltage limits and specify ON or OFF when changing both load and voltage range.","同時修改負載與電壓範圍時，請勾選電壓限制並指定 ON 或 OFF。");
  if (values.update_voltage_limit_low && Number.isFinite(values.voltage_limit_high) && Number.isFinite(values.voltage_limit_low)
      && values.voltage_limit_high-values.voltage_limit_low < .001-1e-12)
    return localText("Voltage high must be at least 0.001 V above low.","電壓上限必須至少比下限高 0.001 V。");
  return "";
}
function renderSettingsEditor(entry) {
  restoreDraft();
  if (!editorDraft) return;
  const focused = document.activeElement?.id;
  const available = SettingsEditor.carriers(entry, currentModel());
  $("editor-carrier-field").hidden = !SettingsEditor.isAdvanced(entry) && entry.key !== "tracking";
  replaceOptions($("editor-carrier"), available.map(carrier => [carrier, localized(commandByKey.get(carrier))]), editorCarrier);
  $("editor-warning").textContent = t(entry.key === "sync-output" ? "syncOffWarning"
    : entry.key === "output-setup" ? "outputOffWarning" : "waveformOffWarning");
  $("editor-sync-controls").hidden = entry.key !== "sync-output";
  $("editor-preview").hidden = !editorCarrier;
  $("editor-copy-note").textContent = "";
  const list = [];
  editorControls = []; editorListButtons = [];
  const values = editorDraft.values;
  editorTriggerButton = null;
  const output = entry.key === "output-setup";
  const specs = output ? SettingsEditor.outputEditorFields(entry, values, currentModel(), context?.mode, Number($("channel").value || 1)) : SettingsEditor.fields(entry, editorCarrier, values, currentModel(), context?.mode, Number($("channel").value || 1));
  const checks = document.createElement("div"); checks.className = "row output-update-choices";
  if (output) {
    const group = createNode("div",null,"editor-full output-update-group");
    const help=createNode("small",editorFieldHelp({key:"output_update_group"}),"field-help");
    help.id="editor-output-update-help";
    group.append(createNode("p",localText("Select settings to modify","選擇要修改的設定")),checks,help);
    list.push(group);
  }
  for (const spec of specs) {
    if (selectedCategory === "operating-mode" && ["am_type","spacing"].includes(spec.key)) continue;
    if (spec.type === "list") { list.push(renderEditorList(spec)); continue; }
    const label = document.createElement("label");
    const caption = document.createElement("span");
    caption.textContent = output && ["polarity","update_polarity"].includes(spec.key) ? localText("Output polarity","輸出極性")
      : spec.key === "update_voltage_limit_low" && output ? localText("Voltage range","電壓範圍")
      : spec.key.startsWith("update_") ? (output ? "" : t("updateField") + ": ") + editorLabel(spec.key.slice(7))
      : spec.bits ? (language === "zh-TW" ? "計數（位元）" : "Count (bits)") : SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units);
    if (output && spec.key === "voltage_limit_low") list.push(createNode("h4",localText("Voltage limits","電壓限制設定"),"editor-full"));
    if (spec.type === "number") {
      label.append(caption, editorNumber(spec, output && spec.key === "load_ohm" && values.load_mode === "high-z" ? "" : values[spec.key]));
      if (output && spec.key === "load_ohm" && values.load_mode === "high-z") editorControls.at(-1).input.placeholder = "—";
    }
    else {
      const input = document.createElement(spec.type === "select" ? "select" : "input");
      input.id = "editor-" + spec.key; input.name = spec.key;
      if (spec.type === "check") {
        input.type = "checkbox"; input.checked = Boolean(values[spec.key]);
        label.className = "editor-check"; label.append(input, caption);
      } else {
        replaceOptions(input, spec.options.map(value => [String(value), editorOption(value)]), String(values[spec.key]));
        label.append(caption, input);
      }
      editorControls.push({spec, input});
    }
    const guidance = output && spec.type === "check" ? "" : output && spec.key === "polarity"
      ? localText("Normal or inverted output waveform; distinct from trigger or gate polarity.","設定正常或反相輸出波形，與觸發或閘控極性不同。") : editorFieldHelp(spec);
    if (guidance) {
      const help = document.createElement("small"); help.className = "field-help"; help.id = "editor-help-" + spec.key; help.textContent = guidance;
      const input = editorControls.at(-1)?.input;
      if (input) { input.setAttribute("aria-label", caption.textContent); input.setAttribute("aria-describedby", help.id); }
      label.append(help);
    }
    if (output && spec.type === "check") {
      const input=editorControls.at(-1).input;
      input.setAttribute("aria-describedby","editor-output-update-help");
      checks.append(label);
    } else list.push(label);
    if (spec.key === "trigger_source" && spec.options.includes("bus") && values.trigger_source === "bus") {
      const row = createNode("div",null,"editor-full");
      const button = makeButton(t("busTrigger"), () => {
        if (editorTriggerButton === button && !button.disabled) return submitCommand("trigger");
      },"primary");
      editorTriggerButton = button;
      editorTriggerButton.id = "editor-bus-trigger";
      row.append(editorTriggerButton,createNode("p",t("busTriggerHelp"),"field-help"));
      list.push(row);
    }
  }
  if (editorCarrier === "pulse") {
    const duty = document.createElement("p"); duty.id = "editor-duty"; duty.className = "muted editor-full";
    list.push(duty);
  }
  $("editor-fields").replaceChildren(...list);
  $("editor-other-note").hidden = !SettingsEditor.modulation.includes(entry.key) || !/^ch[12]$/.test(values.source);
  $("editor-delay-note").hidden = !["counted", "frequency-sweep"].includes(entry.key);
  drawEditorPreview();
  renderDerivedDuty();
  if (focused?.startsWith("editor-")) focusVisible(focused);
}

function renderDerivedDuty() {
  if (editorCarrier !== "pulse" || !editorDraft) return;
  const element = $("editor-duty");
  if (element) element.textContent = t("dutyDerived") + ": " + SettingsEditor.pulseDuty(editorDraft.values);
}

function storeEditorFields(event) {
  const entry=commandByKey.get(selectedCommand);
  if (!editorDraft || !SettingsEditor.isEditor(entry) || (entry.key==="tracking"&&entryReason(entry))) return;
  const values = editorDraft.values;
  let rebuild = false;
  for (const control of editorControls) {
    const {spec, input, factor, index} = control;
    if (spec.inactive || (event?.target && event.target !== input)) continue;
    const old = values[spec.key];
    const value = spec.type === "check" ? Boolean(input.checked)
      : spec.type === "select" ? spec.options.find(x => String(x) === input.value)
        : input.value === "" ? "" : SettingsEditor.scaleDecimal(input.value, factor ?? 1);
    if (old !== value && selectedCommand==="tracking" && activeWorkspaceDraft?.preview.source==="draft" &&
        activeWorkspaceDraft.previewOperation==="update") activeWorkspaceDraft.previewOperationExplicit=true;
    if (index !== undefined) values[spec.key][index] = value;
    else {
      values[spec.key] = value;
      if (commandByKey.get(selectedCommand)?.key === "output-setup" && spec.key === "update_voltage_limit_low") values.update_voltage_limit_high = value;
      if (spec.conditional && old !== value) {
        SettingsEditor.convertForm(values, spec.key, old);
        rebuild = true;
      }
    }
  }
  $("editor-copy-note").textContent = "";
  if (rebuild) {
    renderSettingsEditor(commandByKey.get(selectedCommand));
    if (selectedCommand === "tracking") renderLatest();
  }
  else { renderDerivedDuty(); drawEditorPreview(); }
  updateButtons();
}

function updateSettingsButtons() {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry)) return;
  const channel = entry.key === "sync-output" ? null : Number($("channel").value || 1);
  const action = SettingsEditor.action(entry, editorCarrier);
  const reason = actionReason(action, channel) || operationPrecondition(action, editorPayload()?.args);
  applyReason($("apply"), (entry.key==="tracking"?entryReason(entry):"") || reason || (!editorPayload() ? "draftInvalid" : ""));
  const read = editorReadAction(entry);
  const unavailable = entry.key === "tracking" ? entryReason(entry) : "";
  applyReason($("editor-read"), lockReason() || unavailable || (read ? actionReason(read, channel) : "unsupportedMode"));
  const locked = Boolean(lockReason() || unavailable) || !currentModel();
  $("editor-carrier").disabled = locked;
  $("operating-family").disabled = locked;
  for (const option of $("operating-family").children) {
    option.disabled = !modeOptions(option.value).some(item => !entryReason(item) && SettingsEditor.carriers(item,currentModel()).length);
  }
  $("operating-type").disabled = locked;
  for (const {input, spec} of editorControls) input.disabled = locked || Boolean(spec.inactive);
  if (editorTriggerButton) applyReason(editorTriggerButton, unavailable || actionReason("trigger"));
  for (const [button, unavailable] of editorListButtons) button.disabled = locked || unavailable;
  applyReason($("sync-on"), actionReason("sync-output", null, true) || operationPrecondition("sync-output",{state:"on"}));
  applyReason($("sync-off"), actionReason("sync-output", null, false));
  updateStateSwitch(syncOutputSwitch());
}

function previewColors(channel) {
  const style = typeof getComputedStyle === "function" ? getComputedStyle(document.documentElement) : null;
  const value = (key, fallback) => style?.getPropertyValue(key).trim() || fallback;
  return {grid: value("--line", "#ccd5df"), text: value("--ink", "#1f2937"),
    signal: channel === "2" ? value("--channel-two", "#7954ad") : value("--accent", "#0b66c3")};
}

function previewSources(entry) {
  if(dualReadbackOnly(entry))return ["readback"];
  if(entry.key==="arbitrary-waveform"||context?.mode==="dry-run")return ["draft"];
  return ["draft","readback"];
}
function renderPreviewSources(entry,state) {
  const sources=previewSources(entry);
  if(!sources.includes(state.source)){state.source=sources[0];state.auto=true;delete state.rangeDraft;}
  const single=sources.length===1;
  $("preview-source-tabs").hidden=single;
  $("preview-source-single").hidden=!single;
  $("preview-source-single").textContent=single?t(sources[0]):"";
  for(const key of ["draft","readback"]){
    const button=$("preview-source-"+key);
    button.textContent=t(key);button.disabled=!sources.includes(key);
    button.setAttribute("aria-pressed",String(key===state.source));
  }
}
function renderPreviewViews(choices,view) {
  replaceOptions($("preview-view"),choices,view);
  $("preview-view").disabled=false;
  for(const key of ["start","end","low","high"])$("preview-"+key).disabled=false;
  $("preview-view-field").hidden=choices.length===1;
  $("preview-view-single").hidden=choices.length!==1;
  $("preview-view-single").textContent=choices.length===1?choices[0][1]:"";
}
function drawEditorPreview() {
  const entry = commandByKey.get(selectedCommand);
  if (dualAndArbitraryKeys.has(entry?.key)) return drawDualAndArbitraryPreview(entry);
  $("preview-canvas-secondary").hidden = true;
  showDualPreviewLegend();
  secondaryPreviewGeometry = null;
  if (!editorDraft || !editorCarrier || !SettingsEditor.isEditor(entry) || $("editor-preview").hidden) return;
  const state = editorDraft.preview;
  renderPreviewSources(entry,state);
  $("preview-operation-fields").hidden=true;
  $("preview-operation-single").hidden=true;
  const request = state.source === "readback" ? readbackPreviewPayload(entry) : editorPayload(true);
  let other = null;
  const m = request?.args?.[entry.key];
  const externalSource = /^ch[12]$/.test(m?.source ?? "");
  const views = entry.category === "modulation" ? (externalSource
    ? [["signal", t("signal")], ["source", t("previewSource")], ["carrier", t("carrier")], ["detail", t("modeDetail")]]
    : [["signal", t("signal")], ["detail", t("modeDetail")]])
    : entry.category === "burst" ? [["signal", t("signal")], ["timing", t("triggerTiming")]]
      : [["signal", entry.category === "sweep" ? t("frequencyTime") : t("signal")]];
  if (!views.some(([key]) => key === state.view)) state.view = views[0][0];
  renderPreviewViews(views,state.view);
  if (externalSource) {
    const ch = m.source.slice(2), keys = context?.readback ?? {};
    const w = keys[ch + ":waveform"], a = keys[ch + ":advanced"];
    if (sourceCurrent(w, ch + ":waveform") && sourceCurrent(a, ch + ":advanced") && a.data.advanced_mode === "CW") {
      const kind = waveformEntry(w.data);
      const v = SettingsEditor.readbackValues({category: "waveform", key: kind}, kind, w.data, undefined, {observed: true});
      other = {...v, kind};
    }
  }
  const model = request ? WavegenPreview.build(request.action, request.args, state.view, other) : null;
  const automatic = WavegenPreview.fit(model);
  reconcilePreviewAxes(model,state);
  if (state.auto || !state.range) state.range = automatic;
  const range = state.range;
  const previewChannel = externalSource && state.view === "source" ? m.source.slice(2) : $("channel").value || "1";
  previewGeometry = WavegenPreview.draw($("preview-canvas"), model, range, previewColors(previewChannel));
  $("preview-note").textContent = model && automatic && (previewGeometry || !$("preview-canvas").getContext)
    ? "CH" + previewChannel + " · " + t(model.quality) + " · " + t("previewDisclaimer")
    : t("previewUnavailable");
  if (model?.conservativeBounds) $("preview-note").textContent += " " + t("conservativeBounds");
  if (model && (editorCarrier === "prbs" || (state.view === "source" && other?.kind === "prbs"))) {
    $("preview-note").textContent += " " + t("prbsPreviewNote");
  }
  if (model && request?.args?.burst?.mode === "counted"
      && !Number.isFinite(request.args.burst.trigger_delay_s)) {
    $("preview-note").textContent += " " + t("burstDelayUnknown");
  }
  if (model?.timeOrigin === "sweep-start") {
    $("preview-note").textContent += " " + t("sweepTimeOrigin") + " "
      + (model.triggerDelay === null ? t("sweepDelayUnknown") : t("sweepDelayKnown") + " " + model.triggerDelay);
  }
  if (!model) previewGeometry = null;
  renderPreviewRangeFields(model,state);
  for (const id of ["preview-fit", "preview-in", "preview-out", "preview-left", "preview-right", "preview-set"]) {
    $(id).disabled = !automatic;
  }
  $("preview-tooltip").textContent = "";
}

function reconcilePreviewAxes(model,state) {
  if (!model) return;
  const axes = model.xUnit + ":" + model.yUnit;
  // A manual range is meaningful only in its original coordinate units.
  if (state.rangeAxes && axes !== state.rangeAxes) {
    delete state.rangeDraft;
    state.range = null;
    state.auto = true;
  }
  state.rangeAxes = axes;
}

function renderPreviewRangeFields(model, state) {
  // Unsubmitted numbers are local to this preview draft. Passive redraws
  // (including resize/readback) must not replace them with Auto Fit values.
  for (const [key,label,axis] of [["start","startAxis","xUnit"],["end","endAxis","xUnit"],
    ["low","lowAxis","yUnit"],["high","highAxis","yUnit"]]) {
    $("preview-"+key+"-label").textContent=t(label)+(model?.[axis]?" ("+model[axis]+")":"");
    $("preview-"+key).value=state.rangeDraft?.[key] ?? (state.range?.[key]===undefined?"":String(state.range[key]));
  }
}

function currentPreviewState() {
  return dualAndArbitraryKeys.has(selectedCommand) ? activeWorkspaceDraft?.preview : editorDraft?.preview;
}

function changePreviewRange(zoom = 1, shift = 0) {
  const state = currentPreviewState();
  if (!state?.range) return;
  const r = state.range;
  const width = r.end - r.start;
  const center = (r.start + r.end) / 2 + width * shift;
  const start = center - width * zoom / 2, end = center + width * zoom / 2;
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return;
  delete state.rangeDraft;
  state.range = {...r, start, end}; state.auto = false; drawEditorPreview();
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
  if (!initialized || !context) return;
  contextUncertain = true;
  renderReadback();
  updateButtons();
  if (!pending && !syncing) {
    syncRequested = false;
    refreshContext(null, mutationUncertain).catch(showError);
  }
}

// Use the same bounded, read-only poll for initial loading and idle Launcher
// transitions. After startup, only a changed epoch or lost observation needs
// a full authoritative snapshot.
let admissionPollInFlight = false;
async function pollAdmission() {
  // A local mutation has a bounded reply deadline. Do not race its owner.
  // A lost fence reply may be confirmed by the same Host's later epoch.
  if (hostInvalid || pending || syncing || admissionPollInFlight) return;
  admissionPollInFlight = true;
  try {
    const health = await api("/api/health");
    if (hostInvalid) return;
    if (hostId && health?.host_id !== hostId) {
      invalidateHost();
      return;
    }
    if (typeof health?.host_id !== "string" || !health.host_id) throw new Error("requestFailed");
    // Pin the first observed Host even if models or observation later fails.
    hostId = health.host_id;
    if (!Number.isSafeInteger(health.mutation_epoch)) throw new Error("requestFailed");
    // Never clear a fence while another local operation owns reconciliation.
    if (pending || syncing) return;
    if (uncertainEpoch !== null) {
      if (health.mutation_epoch <= uncertainEpoch) return;
      mutationEpoch = Math.max(mutationEpoch, health.mutation_epoch);
      uncertainEpoch = null;
    }
    if (!initialized) {
      mutationEpoch = Math.max(mutationEpoch, health.mutation_epoch);
      $("version").textContent = health.version;
      const nextModels = await api("/api/models");
      if (!Array.isArray(nextModels)) throw new Error("requestFailed");
      models = nextModels;
      errorKey = "";
      errorReasonKey = "";
      renderStatus();
      await refreshContext();
      if (hostInvalid || !context || contextUncertain) return;
      initialized = true;
      updateButtons();
      document.documentElement.dataset.wavegenReadyHost = hostId;
      if (syncRequested) requestSync();
      return;
    }
    if (health.mutation_epoch > (context?.mutation_epoch ?? 0) || contextUncertain) requestSync();
  } catch (error) {
    if (!hostInvalid) {
      contextUncertain = true;
      if (!initialized) showError(error);
      renderReadback();
      updateButtons();
    }
  } finally {
    admissionPollInFlight = false;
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
  errorReasonKey = "";
  renderStatus();
  return true;
}

async function refreshContext(skipDetailId = null, observeOnly = false) {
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
    const observation = await api("/api/observation");
    if (ticket !== syncRevision) return;
    const { context: next, jobs, scan_job_id: currentScanId } = observation;
    if (!next || !Array.isArray(jobs)
      || !(currentScanId === null || typeof currentScanId === "string")) {
      throw new Error("requestFailed");
    }
    if (next.host_id !== hostId) {
      invalidateHost();
      return;
    }
    for (const job of [...jobs].reverse()) {
      if (terminal.has(job.status)) rememberJob(job);
    }
    reconcileLiveCsvUploads(next, jobs);
    const resourceDraft = context?.revision === next.revision ? $("resource").value : next.resource;
    renderContext(next);
    $("resource").value = resourceDraft;
    const latestScan = jobs.find(job => job.job_id === currentScanId && isCurrentScan(job, next));
    selectScan(latestScan);
    if (next.active_job) watch(next.active_job, !observeOnly);
    const watched = activeStream;
    const observed = jobs.find(job => job.job_id === watched?.jobId);
    if (observed && terminal.has(observed.status)) {
      watched.receive(observed).catch(showError);
    } else if (watched && !next.active_job && !observed && !terminal.has(active?.status)) {
      // A previously watched job can expire from bounded history.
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
    // A peer or a reload may first observe a Scan that is already terminal.
    // Recover only its current detail, never a new discovery operation.
    if (latestScan?.status === "finished" && latestScan.job_id === scanJobId
      && !scanResourcesLoaded && activeStream?.jobId !== scanJobId) {
      if (scanJobId !== skipDetailId) {
        try {
          const detail = await api("/api/jobs/" + latestScan.job_id);
          if (ticket !== syncRevision) return;
          rememberJob(detail);
          restoreScanResources(detail);
        } catch (error) {
          if (ticket !== syncRevision) return;
          if (latestScan.job_id === scanJobId) {
            clearScanResources();
            showError(error);
          }
        }
      }
    }
    renderHistory();
    hydrateHistoryDetails(jobs, skipDetailId ?? (latestScan?.status === "finished" ? latestScan.job_id : null));
    contextUncertain = false;
    mutationUncertain = false;
  } finally {
    if (ticket === syncRevision) {
      syncing = false;
      renderReadback();
      renderWorkbench({preserveFocus: true});
      updateButtons();
      if (syncRequested && !pending) requestSync();
    }
  }
}

function renderDetailSummary() {
  const detail = shownDetailSummary;
  const summary = detail?.summary ? historySummary(detail.summary) : "";
  const kind = detail?.summary ? resultKind(detail.summary) : null;
  $("result-summary").textContent = detail?.readbackSource ? [t("readback"),detailReadbackLabel(detail.readbackSource),
    t(detail.mode),displayModel(detail.modelId),t(detail.readbackState),displayTime(detail.completedAt)].join(" · ") : detail ? [
    historyLabel(detail), t(detail.mode), displayModel(detail.modelId), jobChannelLabel(detail),
    t(detail.status), displayTime(detail.completedAt), kind && t(kind) !== summary ? t(kind) : null, summary,
  ].filter(Boolean).join(" · ") : "";
  $("copy-status").textContent = copyStatusKey ? t(copyStatusKey) : "";
  $("copy-result").disabled = !detail || !$("result").textContent;
}

async function showDetail(jobId, supplied = null, expand = true) {
  const request = ++detailRequest;
  let job;
  try {
    job = supplied ?? await readJobDetail(jobId);
  } catch (error) {
    if (request === detailRequest && jobId === scanJobId && error.status === 404) {
      clearScanResources();
    }
    throw error;
  }
  if (request !== detailRequest) return;
  shownJob = jobId;
  if (terminal.has(job.status)) {
    rememberJob(job);
    renderHistory();
    restoreScanResources(job);
  }
  const result = { ...job.result };
  if (job.created_at) {
    result.job = { job_id: job.job_id, action: job.action, mode: job.mode, model_id: job.model_id,
      channel: job.channel, context_revision: job.context_revision, status: job.status,
      created_at: job.created_at, completed_at: job.completed_at };
  }
  if (job.error) result.error = job.error;
  // Retain only safe presentation fields for the selected detail, independently
  // of bounded history and the current workspace/context.
  shownDetailSummary = {
    action: job.action, mode: job.mode, modelId: job.model_id, channel: job.channel,
    variant:job.variant, affected_channels:job.affected_channels,
    status: job.status, completedAt: job.completed_at,
    summary: {action:job.action, status:job.status, mode:job.mode,
      result: job.result && Object.fromEntries(["executed","status","ok","refresh","resource_count",
        "limit_reached","has_errors","empty_confirmed","output_state"].filter(key => Object.hasOwn(job.result,key))
        .map(key => [key,key === "refresh" ? {ok:job.result.refresh?.ok} : job.result[key]])),
      error: job.error && {code:job.error.code,reason:job.error.reason,cleanup_failed:job.error.cleanup_failed}},
  };
  $("result").textContent = JSON.stringify(result, null, 2);
  copyStatusKey = "";
  renderDetailSummary();
  $("result-panel").hidden = false;
  if (expand) $("result-panel").open = true;
}

function watch(job, showResult = true, onComplete = null) {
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
  const subscription = { jobId: job.job_id, source, showResult,
    onComplete: onComplete ?? (replacing ? activeStream?.onComplete : null) };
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
    let completedDetail = null;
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
      completedDetail = complete;
      if (showResult && !$("result-panel").open && shownJob === selectedDetail && detailRequest === selectedDetailRequest) {
        await showDetail(complete.job_id, complete, false);
      }
      restoreScanResources(complete);
      errorReasonKey = typeof complete.error?.reason === "string" ? "reason_" + complete.error.reason : "";
      if (complete.error) errorKey = complete.error.code;
      else if (complete.result?.refresh?.ok === false) errorKey = "refreshFailed";
      else if (["read-status","read-settings"].includes(complete.action) && complete.result?.ok === false) errorKey = "readbackPartial";
    } catch (error) {
      if (activeStream === subscription) showError(error);
    } finally {
      if (activeStream === subscription) {
        active = null;
        activeStream = null;
        renderStatus();
        // Do not immediately repeat an exhausted terminal detail retry.
        await refreshContext(next.job_id);
        if (completedDetail) subscription.onComplete?.(completedDetail);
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

// Focus bookkeeping is presentation-only. A changed selection must not
// restore a control for the old resource, channel or command.
function captureOperationFocus(target) {
  const id = target?.id;
  if (!id) return null;
  const deviceScope = () => JSON.stringify([hostId,context?.revision,context?.mode,
    context?.backend,context?.resource,context?.detected_model,context?.planning_model]);
  const workspaceAction = control => workspaceContains(control) ||
    ["editor-read","apply","sync-on","sync-off",
      "workspace-on","workspace-off","workspace-execute","workspace-stop"].includes(control?.id);
  let heading, visible, scope, belongs;
  if (!$("workbench").hidden && workspaceAction(target)) {
    heading = "workspace-title"; visible = () => !$("workbench").hidden;
    scope = evidenceScope; belongs = workspaceAction;
  } else if (["resource","resources","scan"].includes(id) && !$("device-content").hidden) {
    heading = "device-heading"; visible = () => !$("device-content").hidden;
    scope = deviceScope; belongs = control => control === target;
  } else if (/^channel-\d+-output-(on|off)$/.test(id) && $("basic-channels").contains(target)) {
    heading = "basic-heading"; visible = () => !$("basic-body").hidden;
    scope = deviceScope; belongs = control => control === target || $("basic-channels").contains(control);
  } else if (["read-status","cancel"].includes(id)) {
    heading = "channel-heading"; visible = () => true;
    scope = deviceScope; belongs = control => control === target;
  } else return null;
  return {id,heading,visible,scope,initialScope:scope(),belongs};
}

function restoreOperationFocus(saved) {
  if (!saved || !saved.visible()) return;
  const focused = document.activeElement, heading = $(saved.heading);
  if (focused !== document.body && focused !== heading) return;
  const control = document.getElementById(saved.id);
  if (!hostInvalid && saved.scope() === saved.initialScope && control && saved.belongs(control)
      && !control.disabled && !control.hidden && (!control.getClientRects || control.getClientRects().length)) {
    focusVisible(saved.id);
  } else if (focused === document.body) focusVisible(saved.heading);
}

async function perform(operation, onRejected = null) {
  if (!initialized || pending || syncing || contextUncertain || hostInvalid) return;
  const initiating = document.activeElement;
  const optionFocus = $("options").contains(initiating) ? initiating.id : null;
  const operationFocus = captureOperationFocus(initiating);
  pending = true;
  errorKey = "";
  errorReasonKey = "";
  renderStatus();
  renderReadback();
  updateButtons();
  // A focused native button can lose focus as soon as it is disabled.
  // Keep a stable, enabled workspace landmark while a foreground job runs.
  if (operationFocus && document.activeElement===document.body
      && operationFocus.visible()) focusVisible(operationFocus.heading);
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
    else if (onRejected) onRejected();
    else if (context) renderContext(context);
  } finally {
    pending = false;
    renderReadback();
    updateButtons();
    if (optionFocus && document.activeElement===document.body && !$("options").hidden) {
      const control=$(optionFocus);
      if (control && !control.disabled && (!control.getClientRects || control.getClientRects().length)) focusVisible(optionFocus);
      else $("device-options").focus();
    }
    restoreOperationFocus(operationFocus);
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
  if (next.warning?.code === "file_cleanup_error") showError(new Error(next.warning.code));
}

async function startJob(action, args, onComplete = null) {
  const data = { revision: context.revision, action, ...(args ? { arguments: args } : {}) };
  const job = await api("/api/jobs", data);
  watch(job, true, onComplete);
  notifyTabs();
  return job;
}

$("theme").value = readAppearancePreference("theme", themes);
$("language").value = language;
$("theme").addEventListener("click", () => {
  $("theme").value = themes[(themes.indexOf($("theme").value) + 1) % themes.length];
  saveAppearancePreference("theme", $("theme").value, themes);
  renderPreferences();
});
$("language").addEventListener("click", () => {
  language = language === "en" ? "zh-TW" : "en";
  $("language").value = language;
  saveAppearancePreference("language", language, languages);
  renderPreferences();
});
function setSupported(expanded) {
  $("info").hidden = !expanded;
  $("supported").setAttribute("aria-expanded", String(expanded));
  if (expanded) {
    setDeviceOptions(false);
    renderSupported();
    $(supportBackend==="@py"?"support-py":"support-system").focus();
  } else if ($("info").contains(document.activeElement)) $("supported").focus();
}
function setDeviceOptions(expanded) {
  if (expanded) setSupported(false);
  $("options").hidden = !expanded;
  $("device-options").setAttribute("aria-expanded", String(expanded));
  if (expanded) ($("mode").disabled ? $("options") : $("mode")).focus();
  else if ($("options").contains(document.activeElement)) $("device-options").focus();
}
$("device-options").addEventListener("click", () => {
  if ($("device-content").hidden) {
    toggleSection("device-collapse", "device-content", true);
    setDeviceOptions(true);
  } else {
    setDeviceOptions($("options").hidden);
  }
});
$("resource").addEventListener("input", updateButtons);
$("resource").addEventListener("change", updateButtons);
$("resource").addEventListener("keydown", event => {
  if (event.key === "Enter" && (event.isComposing || event.keyCode === 229)) event.preventDefault();
});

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
  if (context?.mode !== "live" || $("identify").disabled || event.isComposing) return;
  perform(async () => {
    await changeSelection($("resource").value);
    if (context.resource) await startJob("identify");
  });
});
$("resources").addEventListener("change", () => {
  const resource = $("resources").value;
  if (!resource) return;
  // Scan results are an action picker, not the committed resource.
  // Reset before admission so a rejected choice can be selected again.
  $("resources").value = "";
  perform(async () => {
    await changeSelection(resource);
    await startJob("identify");
  });
});
$("scan").addEventListener("click", () => perform(() => startJob("scan")));
$("read-status").addEventListener("click", () => submitCommand("read-status"));
sine.addEventListener("input", storeEditorFields);
$("editor-carrier").addEventListener("change", () => {
  if ($("editor-carrier").disabled||lockReason()) return;
  const entry = commandByKey.get(selectedCommand);
  const key = JSON.stringify(draftScope(entry));
  editorCarriers.delete(key); editorCarriers.set(key, $("editor-carrier").value);
  if (editorCarriers.size > draftLimit) editorCarriers.delete(editorCarriers.keys().next().value);
  draftKey = null;
  restoreDraft(); editorDraft.selectionDirty = true;
  renderSettingsEditor(entry); renderLatest(); updateButtons();
});
$("editor-read").addEventListener("click", () => {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry) || !editorDraft) return;
  const action = editorReadAction(entry);
  if (!action) return;
  const channel = Number($("channel").value || 1);
  const intent = {scope:editorReadScope(), draft:editorDraft, revision:context.revision, action, channel};
  return submitCommand(action, entry.key === "sync-output" ? {} : {channel}, job => finishEditorRead(job,intent));
});
$("sync-state-toggle").addEventListener("click",()=>stateMenuClick(syncOutputSwitch()));
$("workspace-output-toggle").addEventListener("click",()=>stateMenuClick(workspaceOutputSwitch()));
$("sync-on").addEventListener("click", () => submitCommand("sync-output", {state: "on", confirm_output: true}));
$("sync-off").addEventListener("click", () => submitCommand("sync-output", {state: "off"}));
function setPreviewChoice(key,value) {
  const state=currentPreviewState(),entry=commandByKey.get(selectedCommand);
  if(!state||$("editor-preview").hidden||entryReason(entry)||state[key]===value)return;
  state[key]=value;delete state.rangeDraft;state.auto=true;drawEditorPreview();
}
for(const key of ["draft","readback"]) $("preview-source-"+key).addEventListener("click",()=>{
  const entry=commandByKey.get(selectedCommand);
  if(entry&&previewSources(entry).includes(key))setPreviewChoice("source",key);
});
$("stage4-previewOperation").addEventListener("change",()=>{
  const entry=commandByKey.get(selectedCommand),d=activeWorkspaceDraft,control=$("stage4-previewOperation");
  if(!entry||!d||d.preview.source!=="draft"||entryReason(entry)||lockReason()||
      !previewOperations(entry,d).some(([key])=>key===control.value))return;
  d.previewOperation=control.value;d.previewOperationExplicit=true;
  d.preview.auto=true;delete d.preview.rangeDraft;
  drawDualAndArbitraryPreview(entry);
});
$("preview-view").addEventListener("change",()=>setPreviewChoice("view",$("preview-view").value));
$("preview-fit").addEventListener("click", () => {
  const state = currentPreviewState();
  if (state) { delete state.rangeDraft; state.auto = true; drawEditorPreview(); }
});
$("preview-in").addEventListener("click", () => changePreviewRange(.5));
$("preview-out").addEventListener("click", () => changePreviewRange(2));
$("preview-left").addEventListener("click", () => changePreviewRange(1, -.25));
$("preview-right").addEventListener("click", () => changePreviewRange(1, .25));
$("preview-set").addEventListener("click", () => {
  const state = currentPreviewState();
  if (!state) return;
  const range = {};
  for (const key of ["start", "end", "low", "high"]) {
    const value = $("preview-" + key).value;
    if (!value || !Number.isFinite(Number(value))) { $("preview-note").textContent = t("draftInvalid"); return; }
    range[key] = Number(value);
  }
  if (range.end <= range.start || range.high <= range.low) { $("preview-note").textContent = t("draftInvalid"); return; }
  delete state.rangeDraft;
  state.range = range; state.auto = false; drawEditorPreview();
});
$("editor-preview").addEventListener("toggle", () => { if ($("editor-preview").open) drawEditorPreview(); });
function bindPreviewCanvas(canvas, geometry) {
  let drag = null;
  canvas.addEventListener("wheel", event => {
    if (!geometry()) return;
    event.preventDefault(); changePreviewRange(event.deltaY < 0 ? .8 : 1.25);
  }, {passive: false});
  canvas.addEventListener("pointerdown", event => {
    if (!geometry()) return;
    drag = event.clientX; canvas.setPointerCapture?.(event.pointerId);
  });
  for (const name of ["pointerup", "pointercancel"]) canvas.addEventListener(name, () => { drag = null; });
  canvas.addEventListener("pointermove", event => {
    const g = geometry();
    if (!g) return;
    const rect = canvas.getBoundingClientRect();
    if (!rect.width) return;
    if (drag !== null) {
      const shift = (drag - event.clientX) * g.width / rect.width / (g.right - g.left);
      drag = event.clientX; changePreviewRange(1, shift); return;
    }
    const x = (event.clientX - rect.left) * g.width / rect.width;
    if (x < g.left || x > g.right) { $("preview-tooltip").textContent = ""; return; }
    const at = g.range.start + (g.range.end - g.range.start) * (x - g.left) / (g.right - g.left);
    const values = (g.model.tooltipTraces ?? g.model.traces ?? [g.model]).map(m => m.value(at));
    $("preview-tooltip").textContent = values.some(Number.isFinite)
      ? Number(at.toPrecision(6)) + " " + g.model.xUnit + " · "
        + values.map((v,i) => (values.length > 1 ? "CH" + (i+1) + " " : "")
          + (Number.isFinite(v) ? Number(v.toPrecision(6)) + " " + g.model.yUnit : "—")).join(" · ")
      : "";
  });
  canvas.addEventListener("pointerleave", () => { $("preview-tooltip").textContent = ""; });
}
bindPreviewCanvas($("preview-canvas"), () => previewGeometry);
bindPreviewCanvas($("preview-canvas-secondary"), () => secondaryPreviewGeometry);
window.addEventListener("resize", drawEditorPreview);
// A monitor change can alter DPR without altering the preview's CSS width.
function watchPreviewResolution() {
  const media=window.matchMedia?.("(resolution: "+(window.devicePixelRatio || 1)+"dppx)");
  media?.addEventListener("change", () => {
    drawEditorPreview();
    watchPreviewResolution();
  }, {once:true});
}
watchPreviewResolution();
$("operating-family").addEventListener("change", () => {
  const family = $("operating-family").value;
  const options = modeOptions(family);
  const entry = options.find(e => !entryReason(e) && SettingsEditor.carriers(e,currentModel()).length) ?? options[0];
  if (entry) selectOperatingType(entry.key === "frequency-sweep" ? "linear" : entry.key, false);
});
$("operating-type").addEventListener("change", () => selectOperatingType($("operating-type").value));
$("channel").addEventListener("change", () => {
  restoreOperatingChoice(); restoreDraft();
  renderWorkspace();
  updateButtons();
});
$("device-collapse").addEventListener("click", () => {
  toggleSection("device-collapse", "device-content");
  if ($("device-content").hidden) { setDeviceOptions(false); setSupported(false); }
});
$("show-commands").addEventListener("click", () => {
  const open = $("workbench").hidden !== false;
  toggleSection("workbench-toggle", "workbench", open);
  if (open) { focusWorkspace(); drawEditorPreview(); }
});
$("channel-toggle").addEventListener("click", () => toggleSection("channel-toggle", "channel-body"));
$("basic-toggle").addEventListener("click", () => toggleSection("basic-toggle", "basic-body"));
$("history-toggle").addEventListener("click", () => toggleSection("history-toggle", "history-scroll"));
for (const id of ["manage-relationship", "workspace-manage-relationship"]) {
  $(id).addEventListener("click", () => {
    openCommand("dual-channel-status");
    focusWorkspace();
  });
}
$("workspace-on").addEventListener("click", () => setOutput(Number($("channel").value), true));
$("workspace-off").addEventListener("click", () => setOutput(Number($("channel").value), false));
$("command-filter").addEventListener("input", filterCommands);
$("max-reads").addEventListener("input", updateButtons);
// Preserve keyboard/spinner input, but never let an incidental scroll edit a draft.
function preventNumericWheel(event) {
  if (event.target?.type === "number" && document.activeElement === event.target) {
    event.preventDefault();
  }
}
sine.addEventListener("wheel", preventNumericWheel, {passive: false});
$("max-reads").addEventListener("wheel", preventNumericWheel, {passive: false});
for (const key of ["start", "end", "low", "high"]) {
  $("preview-" + key).addEventListener("wheel", preventNumericWheel, {passive: false});
  $("preview-" + key).addEventListener("input", () => {
    const state = currentPreviewState();
    if (state) (state.rangeDraft ??= {})[key] = $("preview-" + key).value;
  });
}
$("workspace-execute").addEventListener("click", () => {
  const entry = commandByKey.get(selectedCommand);
  if (!entry) return;
  if (entry.key === "information") return submitCommand("system-information-snapshot");
  if (entryReason(entry)) return;
  if (entry.editor === "read") return submitCommand(entry.actions[0], {channel: Number($("channel").value)});
  if (entry.editor === "diagnostics") {
    const max_reads = Number($("max-reads").value);
    if (Number.isInteger(max_reads) && max_reads >= 1 && max_reads <= 100) {
      return submitCommand("read-errors", {max_reads});
    }
  }
  if (["trigger", "dual"].includes(entry.editor)) return submitCommand(entry.actions[0]);
});
$("detail-readback-source").addEventListener("change", () => {
  showContextReadback($("detail-readback-source").value);
  $("detail-readback-source").value = "";
});
$("copy-result").addEventListener("click", async () => {
  const detail = shownDetailSummary;
  if (!detail || !$("result").textContent) return;
  let status;
  try {
    await navigator.clipboard.writeText($("result").textContent);
    status = "copied";
  } catch (_) {
    status = "copyFailed";
  }
  if (hostInvalid || detail !== shownDetailSummary) return;
  copyStatusKey = status;
  renderDetailSummary();
});
sine.addEventListener("submit", (event) => {
  event.preventDefault();
  if(selectedCommand==="tracking"&&entryReason(commandByKey.get(selectedCommand)))return;
  const request = editorPayload();
  if (!request) {
    $("workspace-reason").textContent = (commandByKey.get(selectedCommand)?.key === "output-setup" && editorDraft
      ? outputUpdateGuidance(editorDraft.values) : "") || t("draftInvalid");
    return;
  }
  const draft = editorDraft, applied = JSON.stringify(draft.values);
  submitCommand(request.action, request.args, job => {
    if (job.status === "finished" && !job.error && job.result?.executed === true) {
      const values = JSON.parse(applied);
      if (request.action === "configure-output") {
        const baseline = JSON.parse(draft.cleanValues);
        for (const key of Object.keys(request.args)) {
          if (key === "load") {
            baseline.load_mode = values.load_mode; baseline.load_ohm = values.load_ohm;
          } else if (Object.hasOwn(values,key)) baseline[key] = values[key];
          if (Object.hasOwn(values,"update_"+key)) baseline["update_"+key] = values["update_"+key];
        }
        draft.cleanValues = JSON.stringify(baseline);
      } else draft.cleanValues = applied;
      draft.selectionDirty = false;
    }
  });
});
function cancelActive() {
  if (!active?.cancellable || $("cancel").disabled) return;
  return perform(async () => {
    const subscription = activeStream;
    const next = await api("/api/jobs/" + active.job_id + "/cancel", {});
    if (activeStream === subscription) await subscription?.receive(next);
    notifyTabs();
  });
}
for (const id of ["cancel", "workspace-stop"]) $(id).addEventListener("click", cancelActive);

function renderSupported() {
  $("support-system").setAttribute("aria-pressed", String(supportBackend === "system"));
  $("support-py").setAttribute("aria-pressed", String(supportBackend === "@py"));
  const table = document.createElement("table");
  table.className = "supported-devices-table";
  const head = document.createElement("thead");
  const header = document.createElement("tr");
  for (const key of ["modelHeading", "connection", "supportStatus"]) {
    const cell = document.createElement("th");
    cell.textContent = t(key);
    header.append(cell);
  }
  head.append(header); table.append(head);
  const body = document.createElement("tbody");
  for (const model of models) {
    const row = document.createElement("tr");
    const connections = model.product_live_connections?.[supportBackend] ?? [];
    for (const value of [model.display_name, connections.map(x => ({usb:"USB",tcpip:"TCPIP (LAN)"}[x] ?? x)).join(" / ") || "—",
      t(!model.product_live ? "planningOnly" : connections.length ? "liveSupported" : "supportUnavailableBackend")]) {
      const cell = document.createElement("td");
      cell.textContent = value; row.append(cell);
    }
    body.append(row);
  }
  table.append(body);
  const note = document.createElement("p");
  note.className = "muted"; note.textContent = t("supportLimits");
  $("info-content").replaceChildren(table, note);
}
$("supported").addEventListener("click", () => setSupported($("info").hidden !== false));
for (const [id, backend] of [["support-system","system"],["support-py","@py"]]) {
  $(id).addEventListener("click", () => { supportBackend = backend; renderSupported(); });
}
document.addEventListener?.("keydown", event => {
  if (event.key !== "Escape") return;
  if ($("options").hidden === false) { setDeviceOptions(false); $("device-options").focus(); }
  if ($("info").hidden === false) { setSupported(false); $("supported").focus(); }
});
document.addEventListener?.("focusin", event => {
  for (const [panel, trigger, close] of [["options","device-options",setDeviceOptions],["info","supported",setSupported]]) {
    if ($(panel).hidden === false && !$(panel).contains(event.target) && !$(trigger).contains(event.target)) close(false);
  }
});
document.addEventListener?.("pointerdown", event => {
  for (const [panel, trigger, close] of [["options","device-options",setDeviceOptions],["info","supported",setSupported]]) {
    if ($(panel).hidden === false && !$(panel).contains(event.target) && !$(trigger).contains(event.target)) close(false);
  }
});
if (typeof ResizeObserver === "function") {
  new ResizeObserver(() => {
    document.documentElement.style.setProperty("--header-height", $("page-header").getBoundingClientRect().height + 8 + "px");
  }).observe($("page-header"));
  let previewWidth = 0;
  new ResizeObserver(entries => {
    const width = entries[0]?.contentRect.width ?? 0;
    if (width !== previewWidth) {
      previewWidth = width;
      if (width > 0) drawEditorPreview();
    }
  }).observe($("editor-preview"));
}
$("help").addEventListener("click", () => {
  const page = language === "zh-TW" ? "webui.zh-TW.html" : "webui.html";
  window.open("/static/help/" + page + "?theme=" + encodeURIComponent($("theme").value), "_blank", "noopener");
});

renderPreferences();
updateButtons();
tabs?.addEventListener("message", requestSync);
window.addEventListener("focus", requestSync);
window.setInterval(pollAdmission, 1000);
pollAdmission();

import {SettingsEditor} from "./editor.js";
import {WavegenPreview} from "./preview.js";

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

Object.assign(en, {
  channelControls: "Channel Controls", toolState: "Tool State", commandState: "Command State",
  liveState: "Live State", unknownChannels: "No identified model.", relationship: "Channel Relationship",
  manage: "Manage", lastRead: "Last Read", showCommands: "Show more commands",
  workbench: "Command Workbench", categories: "Categories", filter: "Filter commands",
  results: "Result History", resultDetail: "Result Detail", latestResult: "Latest Successful Result",
  copyJson: "Copy JSON", copied: "Copied", copyFailed: "Copy failed", turnOn: "Turn on",
  turnOff: "Turn off", busTrigger: "Bus Trigger", ready: "Ready", idle: "Idle",
  available: "Available", partial: "Partial", unavailable: "Unavailable",
  notRead: "Not read", reading: "Reading", independent: "Independent",
  notImplemented: "Not implemented", unsupportedModel: "Not supported by this model",
  unsupportedMode: "Unavailable in this mode", notAdmitted: "Product Live not admitted",
  noMatches: "No matching commands", selectCommand: "Select a command",
  selectAdvancedMode: "Select advanced mode", selectWaveform: "Select waveform",
  chooseAdvanced: "Choose Modulation, Burst or Sweep, then a command. No mode is enabled by navigation.",
  chooseWaveform: "Choose Waveform or Arbitrary, then a command. No settings are changed by navigation.",
  checkingContext: "Checking current context.", requestPending: "Request in progress.",
  executed: "Executed", drainResult: "Drain result",
  waveform: "Waveform", advancedMode: "Advanced Mode", outputSetup: "Output Setup",
  voltage: "Voltage", bandwidth: "Bandwidth", bitRate: "Bit rate", sampleRate: "Sample rate",
  maxReads: "Maximum reads", drainWarning: "Reading drains the instrument error queue. Only error codes are retained.",
  drainErrors: "Read errors (drain)", read: "Read", run: "Run", planned: "Planned",
  applied: "Applied", readback: "Readback", draft: "Draft",
  sineOffWarning: "Applying Sine leaves the selected output OFF.", noResult: "No successful result for this selection.",
  frequencyCoupling: "Frequency coupling", voltageCoupling: "Voltage coupling",
  tracking: "Tracking", combine: "Combine", otherChannel: "Other-channel modulation",
  relationshipRestriction: "Reported channel relationships restrict independent waveform and output operations. Use Manage to review joint settings; no relationship is released automatically.",
  latestContextUnconfirmed: "Result context not confirmed.",
  latestUnavailable: "Result detail unavailable", output_confirmation_required: "Explicit output ON confirmation required.",
  unsupported_channel: "Channel is not supported.", operation_not_admitted: "Operation is not admitted.",
  "status": "Channel Status", "readback-advanced": "Advanced Mode Readback", "read-errors": "Read Errors",
  "trigger": "Bus Trigger", "dual-channel-status": "Dual Channel Status",
  helpText: "Select an explicit Live resource or a planning model. Read Status refreshes the channel summary. Use Command Workbench for commands; only implemented and supported operations can execute. Output ON is explicit. Sine configuration leaves the selected output OFF.",
});
Object.assign(zh, {
  channelControls: "通道控制", toolState: "工具狀態", commandState: "指令狀態",
  liveState: "裝置狀態", unknownChannels: "尚未辨識型號。", relationship: "通道關係",
  manage: "管理", lastRead: "最後讀取", showCommands: "顯示更多指令",
  workbench: "指令工作區", categories: "分類", filter: "篩選指令",
  results: "結果歷史", resultDetail: "結果明細", latestResult: "最近成功結果",
  copyJson: "複製 JSON", copied: "已複製", copyFailed: "複製失敗", turnOn: "開啟輸出",
  turnOff: "關閉輸出", busTrigger: "匯流排觸發", ready: "就緒", idle: "閒置",
  available: "可用", partial: "部分可用", unavailable: "不可用",
  notRead: "尚未讀取", reading: "讀取中", independent: "獨立",
  notImplemented: "尚未實作", unsupportedModel: "此型號不支援",
  unsupportedMode: "目前模式不支援", notAdmitted: "尚未開放實機",
  noMatches: "沒有符合的指令", selectCommand: "選擇指令",
  selectAdvancedMode: "選擇進階模式", selectWaveform: "選擇波形",
  chooseAdvanced: "請選擇調變、突發或掃頻，再選擇指令。導覽不會啟用模式。",
  chooseWaveform: "請選擇波形或任意波形，再選擇指令。導覽不會改變設定。",
  checkingContext: "正在核對目前狀態。", requestPending: "正在處理請求。",
  executed: "已執行", drainResult: "錯誤佇列讀取結果",
  waveform: "波形", advancedMode: "進階模式", outputSetup: "輸出設定",
  voltage: "電壓", bandwidth: "頻寬", bitRate: "位元率", sampleRate: "取樣率",
  maxReads: "最大讀取次數", drainWarning: "讀取會移除儀器錯誤佇列中的項目。結果僅保留錯誤代碼。",
  drainErrors: "讀取錯誤（移除）", read: "讀取", run: "執行", planned: "已規劃",
  applied: "已套用", readback: "讀回", draft: "草稿",
  sineOffWarning: "套用正弦波後，所選通道的輸出保持關閉。", noResult: "此選擇尚無成功結果。",
  frequencyCoupling: "頻率耦合", voltageCoupling: "電壓耦合",
  tracking: "追蹤", combine: "合併", otherChannel: "另一通道調變",
  relationshipRestriction: "讀回的通道關係會限制獨立波形設定及輸出操作。請使用「管理」檢視聯合設定；不會自動解除通道關係。",
  latestContextUnconfirmed: "結果所屬的裝置設定尚未確認。",
  latestUnavailable: "無法取得結果明細", output_confirmation_required: "需明確確認開啟輸出。",
  unsupported_channel: "不支援此通道。", operation_not_admitted: "尚未允許此操作。",
  "status": "通道狀態", "readback-advanced": "進階模式讀回", "read-errors": "讀取錯誤",
  "trigger": "匯流排觸發", "dual-channel-status": "雙通道狀態",
  helpText: "明確選取實機資源或規劃型號。讀取狀態會更新通道摘要。使用指令工作區選取功能；僅能執行已實作且支援的操作。開啟輸出須明確操作；設定正弦波後所選通道輸出維持關閉。",
});


Object.assign(en, {
  carrier: "Carrier", readSettings: "Read settings", useReadback: "Use readback values",
  unitLabel: "unit", retainedReadback: "Not copied (draft retained)",
  resetDraft: "Reset draft", updateField: "Change", compatibleCopy: "Only compatible, available values copied. Review the draft before applying.",
  copyCombinationRejected: "Readback could not be combined into a valid draft. Existing values retained.",
  prbsPreviewNote: "Illustrative bits only; pattern, edge time and inactive voltage are not reproduced.",
  burstDelayUnknown: "Stored delay is unknown; timing uses an illustrative zero-delay origin.",
  sweepTimeOrigin: "Time zero is the sweep start, not the trigger.",
  sweepDelayKnown: "Trigger delay (s):", sweepDelayUnknown: "Stored trigger delay is unknown.",
  noCompatible: "No compatible current readback values.", fullReadUnavailable: "Complete settings readback is unavailable in Product Live.",
  waveformOffWarning: "Applying changes may replace the active advanced mode and leaves the selected main output OFF.",
  outputOffWarning: "Only selected fields are written. Applying leaves the selected main output OFF.",
  syncOffWarning: "Sync configuration leaves Sync OFF and does not change the main outputs.",
  otherSourceWarning: "Configure the source channel first. Both main outputs must be OFF as required by Core.",
  delayNote: "An omitted delay preserves the stored delay. Explicit zero writes zero.",
  preview: "Waveform preview", previewSource: "Source", previewView: "View", signal: "Signal",
  modeDetail: "Mode detail", triggerTiming: "Trigger timing", frequencyTime: "Frequency vs time / step",
  analytic: "Theoretical", approximate: "Approximate", schematic: "Schematic", previewUnavailable: "Preview unavailable: insufficient or invalid settings.",
  autoFit: "Auto fit", zoomIn: "Zoom in", zoomOut: "Zoom out", panLeft: "Pan left", panRight: "Pan right",
  setRange: "Set range", startAxis: "Start", endAxis: "End", lowAxis: "Low", highAxis: "High",
  previewDisclaimer: "Programmed/theoretical values, not an instrument measurement.",
  conservativeBounds: "Displayed ranges may include conservative bounds rather than exact extrema.",
  addPoint: "Add point", removePoint: "Remove", moveUp: "Move up", moveDown: "Move down",
  dutyDerived: "Derived duty cycle (%)", partialReadback: "Readback may be partial or read-only.",
  invalid_arguments: "Invalid operation arguments. Check the selected settings.",
  waveform_parameter_error: "The instrument parameter combination is invalid.",
  draftInvalid: "Check the draft values and selected fields.", noAutomaticDelay: "Stored delay is not copied into the draft.",
  syncTurnOn: "Turn Sync on", syncTurnOff: "Turn Sync off",
  helpText: "Select an explicit Live resource or a planning model. Read Status refreshes the channel summary. Use Command Workbench to edit waveform, modulation, burst, sweep, output and Sync settings. Read settings does not overwrite drafts. Apply leaves the applicable output OFF; output ON is explicit. Preview is theoretical."
});
Object.assign(zh, {
  carrier: "載波", readSettings: "讀取設定", useReadback: "使用讀回值",
  unitLabel: "單位", retainedReadback: "未帶入（保留草稿）",
  resetDraft: "重設草稿", updateField: "修改", compatibleCopy: "僅帶入相容且有效的讀回值。套用前請檢查草稿。",
  copyCombinationRejected: "讀回值無法組成有效草稿，已保留原有數值。",
  prbsPreviewNote: "僅示意位元；不重現序列樣式、邊緣時間或非作用期間電壓。",
  burstDelayUnknown: "既有延遲未知；時序以示意零延遲為起點。",
  sweepTimeOrigin: "時間零點為掃頻開始，並非觸發時刻。",
  sweepDelayKnown: "觸發延遲（秒）：", sweepDelayUnknown: "既有觸發延遲未知。",
  noCompatible: "沒有相容的目前讀回值。", fullReadUnavailable: "Product Live 尚不支援完整設定讀回。",
  waveformOffWarning: "套用可能取代目前進階模式，並保持所選主輸出關閉。",
  outputOffWarning: "僅寫入選取的欄位。套用後所選主輸出保持關閉。",
  syncOffWarning: "設定 Sync 後 Sync 保持關閉，不變更主輸出。",
  otherSourceWarning: "請先設定來源通道，並依 Core 要求確認兩個主輸出皆關閉。",
  delayNote: "省略延遲會保留既有設定；明確輸入零會寫入零。",
  preview: "波形預覽", previewSource: "來源", previewView: "檢視", signal: "訊號",
  modeDetail: "模式細節", triggerTiming: "觸發時序", frequencyTime: "頻率對時間／步驟",
  analytic: "理論", approximate: "近似", schematic: "示意", previewUnavailable: "無法預覽：設定不足或無效。",
  autoFit: "自動調整", zoomIn: "放大", zoomOut: "縮小", panLeft: "向左平移", panRight: "向右平移",
  setRange: "設定範圍", startAxis: "起點", endAxis: "終點", lowAxis: "下限", highAxis: "上限",
  previewDisclaimer: "顯示程式設定／理論值，並非儀器量測。",
  conservativeBounds: "區間範圍可能包含保守界限，而非精確極值。",
  addPoint: "新增頻率點", removePoint: "刪除", moveUp: "上移", moveDown: "下移",
  dutyDerived: "衍生占空比 (%)", partialReadback: "讀回可能不完整，或包含僅可讀狀態。",
  invalid_arguments: "操作參數無效，請檢查所選設定。",
  waveform_parameter_error: "儀器參數組合無效。",
  draftInvalid: "請檢查草稿數值與已選欄位。", noAutomaticDelay: "已儲存的延遲不會自動帶入草稿。",
  syncTurnOn: "開啟 Sync", syncTurnOff: "關閉 Sync",
  helpText: "明確選取實機資源或規劃型號。讀取狀態會更新通道摘要。使用指令工作區編輯波形、調變、突發、掃頻、輸出與同步設定。讀取設定不會覆蓋草稿。套用後相關輸出保持關閉；開啟輸出須明確操作。預覽為理論值。"
});

// These are UI entry mappings, not a second model or policy registry.
const carrierActions = ["sine", "square", "ramp", "triangle"].map(x => "configure-" + x);
const waveActions = [...carrierActions, "configure-pulse", "configure-dc", "configure-noise", "configure-prbs"];
const categories = [
  ["system", "System", "系統", [
    ["information", "System Information", "系統資訊", ["identify"], "offline", "instrument"],
    ["capabilities", "Capabilities", "能力規格", [], "offline", "instrument"],
    ["status", "Channel Status", "通道狀態", ["status"], "read", "readback"],
    ["readback-advanced", "Advanced Mode Readback", "進階模式讀回", ["readback-advanced"], "read", "readback"],
    ["diagnostics", "Diagnostics", "診斷", ["read-errors"], "diagnostics"],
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
    ["am", "AM", "AM", waveActions, null, "modulation", "am"],
    ["fm", "FM", "FM", waveActions, null, "modulation", "fm"],
    ["pm", "PM", "PM", waveActions, null, "modulation", "pm"],
    ["fsk", "FSK", "FSK", waveActions, null, "modulation", "fsk"],
    ["bpsk", "BPSK", "BPSK", waveActions, null, "modulation", "bpsk"],
    ["pwm", "PWM", "PWM", waveActions, null, "modulation", "pwm"],
    ["sum", "Sum", "訊號相加", waveActions, null, "signalAddition", "sum"],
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
    ["trigger", "Bus Trigger", "匯流排觸發", ["trigger"], "trigger"],
    ["sync-output", "Sync Output", "同步輸出", ["configure-sync", "sync-output", "readback-sync"]],
    ["phase-sync", "Phase Sync", "相位同步", ["phase-sync"]],
  ]],
  ["arbitrary", "Arbitrary", "任意波形", [
    ["arbitrary-waveform", "Arbitrary Waveform", "任意波形", ["upload-arbitrary", "configure-arbitrary"]],
    ["arbitrary-memory", "Arbitrary Memory", "任意波形記憶體", ["list-arbitrary-memory", "clear-arbitrary-memory"]],
    ["native-sequence", "Native Arbitrary Sequence", "原生任意波形序列", ["configure-arbitrary-sequence"]],
  ]],
  ["dual-channel", "Dual Channel", "雙通道", [
    ["frequency-coupling", "Frequency Coupling", "頻率耦合", ["configure-frequency-coupling", "update-coupled-frequency"]],
    ["voltage-coupling", "Voltage Coupling", "電壓耦合", ["configure-voltage-coupling", "update-coupled-voltage"]],
    ["tracking", "Tracking", "追蹤", ["configure-tracking", "configure-tracked-waveform"]],
    ["combine", "Combine", "合併", ["configure-combine"]],
    ["group-output", "Group Output", "群組輸出", ["output"]],
    ["dual-channel-status", "Dual Channel Status", "雙通道狀態", ["dual-channel-status"], "dual"],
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
    editor: editor ?? (SettingsEditor.isEditor({key, category: id}) ? "settings" : undefined),
    group, advanced, category: id,
  })),
}));
const commandEntries = categories.flatMap(category => category.entries);
const commandByKey = new Map(commandEntries.map(entry => [entry.key, entry]));
const editorConfigureActions = new Set(commandEntries.filter(SettingsEditor.isEditor)
  .flatMap(entry => entry.actions.filter(action => action.startsWith("configure-"))));
const groupLabels = {
  instrument: ["Instrument", "儀器資訊"], readback: ["Readback", "讀回"],
  modulation: ["Modulation", "調變"], signalAddition: ["Signal Addition", "訊號相加"],
};
const $ = (id) => document.getElementById(id);
const sine = $("sine-form");
const terminal = new Set(["finished", "failed", "cancelled"]);
const eventNames = ["accepted", "started", "cancel_requested", ...terminal];
const drafts = new Map();
const draftLimit = 64;
const history = new Map();
let selectedCategory = "waveform";
let selectedCommand = "sine";
let choiceKind = null;
const collapsedGroups = new Set();
let channelButtons = [];
let latestRequest = 0;
let latestPending = null;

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
let editorDraft;
let editorCarrier;
const editorCarriers = new Map();
let editorControls = [];
let editorListButtons = [];
let previewGeometry = null;
let previewDrag = null;
let active;
let pending = false;
let statusKey = "";
let errorKey = "";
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

function t(key) {
  return (language === "zh-TW" ? zh : en)[key] ?? key;
}

function invalidateHost() {
  ++latestRequest;
  latestPending = null;
  $("latest-result").textContent = "—";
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
  editorDraft = null;
  editorCarriers.clear();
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
  const focused = document.activeElement?.id;
  let restoreFocus;
  $("history").replaceChildren(...Array.from(history.values(), (job) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.id = "history-" + job.job_id;
    if (button.id === focused) restoreFocus = button;
    button.textContent = [job.action, job.mode, job.status].map(t).concat([
      job.model_id, job.channel ? "CH" + job.channel : null, job.created_at,
    ].filter(Boolean)).join(" · ");
    button.addEventListener("click", () => showDetail(job.job_id).catch(showError));
    item.append(button);
    return item;
  }));
  restoreFocus?.focus?.({preventScroll: true});
}

function renderStatus() {
  $("job-status").textContent = statusKey ? t(statusKey) : t("idle");
  $("job-status").dataset.state = statusKey || "idle";
  const message = en[errorKey] ? t(errorKey) : t("requestFailed") + " (" + errorKey + ")";
  $("error").textContent = errorKey ? message : "";
  $("error").hidden = !errorKey;
}

function showError(error) {
  errorKey = hostInvalid ? "stale_host" : error.message || "requestFailed";
  renderStatus();
}

function currentModel() {
  const modelId = context?.mode === "live" ? context.detected_model : context?.planning_model;
  return models.find(item => item.model_id === modelId);
}

function localized(entry) {
  return language === "zh-TW" ? (entry.titleZh ?? entry.translated) : (entry.title ?? entry.label);
}

function entryReason(entry) {
  if (!entry) return "notImplemented";
  if (entry.editor === "offline") return "";
  // Workflow admission depends on the complete workflow, not static action metadata.
  if (entry.category === "workflows") return "notImplemented";
  const model = currentModel();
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
  if (context.mode === "live") {
    if (model.product_live === false || entry.category === "dual-channel"
        || (metadata?.operations && !actions.some(action =>
          ["admitted", "parameter_restricted"].includes(metadata.operations[action]?.product_live)))) {
      return "notAdmitted";
    }
  }
  if (context.mode === "dry-run" && ["read", "output", "trigger", "diagnostics"].includes(entry.editor)) {
    return "unsupportedMode";
  }
  return entry.editor ? "" : "notImplemented";
}

function lockReason() {
  if (hostInvalid) return "stale_host";
  if (mutationUncertain) return "mutation_outcome_unknown";
  if (active?.status === "cancel_requested") return "stopping";
  if (syncing || contextUncertain || !context) return "checkingContext";
  if (active) return "busy";
  if (pending) return "requestPending";
  return "";
}

function actionReason(action, channel = null, enabled = false) {
  const lock = lockReason();
  if (lock) return lock;
  const live = context.mode === "live";
  const model = currentModel();
  if (action === "identify") {
    return !live || !context.resource || $("resource").value.trim() !== context.resource
      ? "live_resource_required" : "";
  }
  if (!model) return "identify_required";
  if (channel !== null && (!Number.isInteger(channel) || channel < 1
      || channel > model.capabilities.channel_count)) return "unsupported_channel";
  if (live) {
    if (!context.resource || $("resource").value.trim() !== context.resource) return "live_resource_required";
    if (!context.detected_model || model.product_live === false) return "notAdmitted";
    const scope = model.settings_metadata?.operations?.[action]?.product_live;
    if (scope === "not_admitted" || ["dual-channel-status", "configure-sync", "readback-waveform",
      "readback-output", "readback-sync"].includes(action) || (action === "sync-output" && enabled)) return "notAdmitted";
    if (editorConfigureActions.has(action) || action === "trigger" || (["output", "sync-output"].includes(action) && enabled)) {
      if (!context.authorized) return "live_write_not_authorized";
    }
  }
  if (context.mode === "dry-run" && !editorConfigureActions.has(action) && action !== "dual-channel-status") return "unsupportedMode";
  if (action === "dual-channel-status" && model.capabilities.channel_count !== 2) return "unsupportedModel";
  return "";
}

function applyReason(button, reason) {
  button.disabled = Boolean(reason);
  button.title = reason ? t(reason) : "";
}

function submitCommand(action, args) {
  if (actionReason(action, args?.channel ?? null, args?.enabled ?? (args?.state === "on"))) return;
  return perform(() => startJob(action, args));
}

function setOutput(channel, enabled) {
  return submitCommand("output", {channel, enabled, confirm_output: enabled});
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
  applyReason($("main-trigger"), actionReason("trigger"));
  for (const {button, channel, enabled} of channelButtons) {
    applyReason(button, actionReason("output", channel, enabled));
  }
  const entry = commandByKey.get(selectedCommand);
  const channel = Number($("channel").value);
  applyReason($("workspace-on"), actionReason("output", channel, true));
  applyReason($("workspace-off"), actionReason("output", channel, false));
  const executeAction = entry?.actions[0];
  const executeChannel = entry?.editor === "read" ? channel : null;
  const diagnosticLimit = Number($("max-reads").value);
  const invalidLimit = entry?.editor === "diagnostics"
    && (!Number.isInteger(diagnosticLimit) || diagnosticLimit < 1 || diagnosticLimit > 100);
  applyReason($("workspace-execute"), invalidLimit ? "invalid_request"
    : entry?.key === "information" ? actionReason("identify")
      : entryReason(entry) || actionReason(executeAction, executeChannel));
  $("max-reads").disabled = locked;
  const reason = entry ? entryReason(entry) : "";
  const writeReason = SettingsEditor.isEditor(entry) ? actionReason(SettingsEditor.action(entry, editorCarrier),
    entry.key === "sync-output" ? null : channel)
    : entry?.editor === "output" ? actionReason("output", channel, true)
      : ["read", "trigger", "diagnostics", "dual"].includes(entry?.editor)
        ? actionReason(executeAction, executeChannel) : "";
  $("workspace-reason").textContent = reason ? t(reason)
    : writeReason ? (entry?.editor === "output" ? t("turnOn") + ": " : "") + t(writeReason) : "";
  const toolState = hostInvalid || mutationUncertain || !context ? "unknown"
    : active?.status === "cancel_requested" ? "cancel_requested"
      : contextUncertain || syncing ? "unknown" : locked ? "running" : "ready";
  $("tool-state").textContent = t(toolState);
  $("tool-state").dataset.state = toolState;
  // Editor controls use the same foreground lock; preview remains local.
  $("cancel").hidden = !active?.cancellable;
  $("cancel").disabled = pending || syncing || contextUncertain || hostInvalid;
}

function sourceAffected(key) {
  if (!active || active.mode === "dry-run") return false;
  if (active.action === "identify") return true;
  if (active.action === "read-status") return key === "topology" || /:(basic|advanced)$/.test(key);
  if (active.action === "dual-channel-status") return key === "topology";
  const channel = active.channel;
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

const functionKeys = {
  SIN: "sine", SINE: "sine", SINUSOID: "sine", SQU: "square", SQUARE: "square",
  RAMP: "ramp", TRI: "triangle", TRIANGLE: "triangle", PULS: "pulse", PULSE: "pulse",
  DC: "dc", NOIS: "noise", NOISE: "noise", PRBS: "prbs", ARB: "arbitrary-waveform",
};
const functionSymbols = {sine: "∿", square: "▔▁", ramp: "╱│", triangle: "△", pulse: "▁▔▁", dc: "—", noise: "≈", prbs: "▔▁▔", "arbitrary-waveform": "∿"};
function waveformEntry(data) { return functionKeys[String(data?.function ?? "").toUpperCase()]; }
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
function displayValue(value, unit = "") {
  return value === undefined || value === null ? "—" : String(value) + (unit ? " " + unit : "");
}
function makeButton(label, handler, cls = "") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = cls;
  button.textContent = label;
  button.addEventListener("click", handler);
  return button;
}

function relationshipDescriptions(topology, advanced) {
  const relations = [];
  const data = topology?.data;
  if (data?.frequency_coupling?.enabled === true) {
    const f = data.frequency_coupling;
    relations.push(t("frequencyCoupling") + ": " + f.mode + " " +
      displayValue(f.mode === "ratio" ? f.ratio : f.offset_hz, f.mode === "ratio" ? "" : "Hz"));
  }
  if (data?.voltage_coupling === true) relations.push(t("voltageCoupling"));
  for (const ch of [1, 2]) {
    const state = data?.channel_status?.[String(ch)];
    if (state?.tracking && state.tracking !== "off") relations.push("CH" + ch + " " + t("tracking") + ": " + state.tracking);
    if (state?.combine_source && state.combine_source !== "none") relations.push("CH" + ch + " " + t("combine") + ": " + state.combine_source);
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
    ? relations.join(" · ") + " — " + t("relationshipRestriction") : "";
}

function renderRelationship(count) {
  $("relationship").hidden = count !== 2;
  const guidance = $("relationship-guidance");
  guidance.hidden = !confirmedRelationships().length;
  guidance.textContent = guidance.hidden ? "" : t("relationshipRestriction");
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
    if (context?.mode !== "dry-run") {
      if (hasCurrent) qualifiers.push(t("partial"));
      if (hasStale) qualifiers.push(t("stale"));
      if (!hasCurrent && !hasStale && context?.mode !== "live") qualifiers.push(t("unknown"));
    }
    if (context?.mode === "live" || context?.mode === "dry-run") qualifiers.push(t("unavailable"));
  }
  const qualifier = qualifiers.join(" · ");
  $("relationship-status").textContent = relations.length
    ? [relations.join(" · "), qualifier].filter(Boolean).join(" · ")
    : complete ? t("independent") : qualifier;
}

function renderReadback() {
  const focused = document.activeElement?.id;
  const count = currentModel()?.capabilities.channel_count ?? 0;
  const sources = context?.readback ?? {};
  channelButtons = [];
  $("unknown-channels").hidden = count > 0;
  const cards = [];
  const expected = [];
  for (let ch = 1; ch <= count; ch++) {
    const basic = sources[ch + ":basic"], advanced = sources[ch + ":advanced"];
    expected.push([ch + ":basic", basic], [ch + ":advanced", advanced]);
    const data = basic?.data, mode = advanced?.data?.advanced_mode;
    const row = document.createElement("div");
    row.className = "channel-card ch" + ch;
    const waveform = waveformEntry(data);
    const actualOutput = data?.output_state;
    const outputKnown = sourceCurrent(basic, ch + ":basic") && ["on", "off"].includes(actualOutput);
    const state = outputKnown ? t(actualOutput) : t("unknown");
    row.dataset.state = outputKnown ? actualOutput : "unknown";
    const summary = [
      "CH" + ch + "  " + (functionSymbols[waveform] ?? "") + "  " + t("output") + ": " + state,
      t("waveform") + ": " + (data?.function ?? "—") + " · " + sourceLabel(basic, ch + ":basic"),
      t("advancedMode") + ": " + (mode ?? "—") + " · " + sourceLabel(advanced, ch + ":advanced"),
    ];
    if (!outputKnown && ["on", "off"].includes(actualOutput)) summary.push(t("stale") + ": " + t(actualOutput));
    if (data) {
      if (waveform === "dc") summary.push("DC: " + displayValue(data.offset_v, "V"));
      else {
        if (waveform === "noise") summary.push(t("bandwidth") + ": " + displayValue(data.bandwidth_hz, "Hz"));
        else if (waveform === "prbs") summary.push(t("bitRate") + ": " + displayValue(data.bit_rate_bps, "bps"));
        else if (waveform === "arbitrary-waveform") summary.push(t("sampleRate") + ": " + displayValue(data.sample_rate_hz, "Sa/s"));
        else summary.push(t("frequency").replace(" (Hz)", "") + ": " + displayValue(data.frequency_hz, "Hz"));
        summary.push(t("amplitude").replace(" (Vpp)", "") + ": " + displayValue(data.amplitude, data.amplitude_unit ?? "")
          + " · " + t("offset") + ": " + displayValue(data.offset_v, "V"));
      }
      summary.push(t("load") + ": " + displayValue(data.load));
    }
    row.textContent = summary.join("\n");
    const actions = document.createElement("div");
    actions.className = "row";
    for (const [kind, key] of [
      ["waveform", sourceCurrent(basic, ch + ":basic") ? waveform : null],
      ["advancedMode", sourceCurrent(advanced, ch + ":advanced") ? advancedEntry(advanced?.data) : null],
      ["outputSetup", "output-setup"],
    ]) {
      const button = makeButton(t(kind), () => key ? openCommand(key, ch) : openChoice(kind, ch), "secondary");
      button.id = `channel-${ch}-${kind}`;
      applyReason(button, lockReason());
      actions.append(button);
    }
    for (const enabled of [true, false]) {
      const button = makeButton(t(enabled ? "turnOn" : "turnOff"), () => setOutput(ch, enabled), enabled ? "primary" : "danger");
      button.id = `channel-${ch}-output-${enabled ? "on" : "off"}`;
      applyReason(button, actionReason("output", ch, enabled));
      channelButtons.push({button, channel: ch, enabled});
      actions.append(button);
    }
    row.append(actions);
    cards.push(row);
  }
  $("readback").replaceChildren(...cards);
  if (focused && /^channel-\d+-/.test(focused)) {
    const target = $(focused);
    if (target && !target.disabled) target.focus?.({preventScroll: true});
  }
  if (count === 2 && context?.mode === "simulate") expected.push(["topology", sources.topology]);
  const available = expected.filter(([key, entry]) => sourceCurrent(entry, key)).length;
  const liveState = context?.mode === "dry-run" ? "unavailable"
    : available && available === expected.length ? "available"
      : available ? "partial" : expected.some(([, entry]) => entry?.data) ? "stale" : "unknown";
  $("live-state").textContent = t(liveState);
  $("live-state").dataset.state = liveState;
  const dates = Object.values(sources).map(entry => entry.last_success_at).filter(Boolean).sort();
  $("last-read").textContent = dates.at(-1) ?? "—";
  $("device-summary").textContent = context
    ? [t(context.mode), currentModel()?.display_name ?? t("unknown")].join(" · ") : "—";
  renderRelationship(count);
  renderWorkspaceRelationship();
  renderWorkspaceReadbackState();
  if (SettingsEditor.isEditor(commandByKey.get(selectedCommand)) && editorDraft) renderEditorEvidence();
  renderLatest();
}

function toggleSection(buttonId, contentId, open = null) {
  const button = $(buttonId), content = $(contentId);
  const expanded = open ?? Boolean(content.hidden);
  content.hidden = !expanded;
  button.textContent = expanded ? "−" : "+";
  button.setAttribute("aria-expanded", String(expanded));
}

function focusWorkspace() {
  const heading = $("workspace-title");
  heading.focus?.({preventScroll: true});
  heading.scrollIntoView?.({block: "start"});
}

function selectWorkspace(category, key, channel = null, choice = null) {
  if (channel !== null && (lockReason() || !Number.isInteger(channel)
      || channel < 1 || channel > (currentModel()?.capabilities.channel_count ?? 0))) return;
  const changedCategory = selectedCategory !== category;
  selectedCategory = category;
  selectedCommand = key;
  choiceKind = choice;
  if (changedCategory || channel !== null || choice) $("command-filter").value = "";
  if (channel !== null) {
    $("channel").value = String(channel);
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
  const entry = commandByKey.get(key);
  if (entry) selectWorkspace(entry.category, entry.key, channel);
}

function openChoice(kind, channel) {
  const category = kind === "advancedMode" ? "modulation" : "waveform";
  selectWorkspace(category, null, channel, kind);
}

function renderBrowser() {
  const focused = document.activeElement?.id;
  const category = categories.find(item => item.id === selectedCategory);
  $("categories").replaceChildren(...categories.map(item => {
    const button = makeButton(localized(item) + " (" + item.entries.length + ")", () => openCommand(item.entries[0].key));
    button.id = "category-" + item.id;
    button.setAttribute("aria-pressed", String(item.id === selectedCategory));
    return button;
  }));
  const filter = $("command-filter").value.trim().toLowerCase();
  const matching = category.entries.filter(entry =>
    [entry.title, entry.titleZh, entry.key].some(x => x.toLowerCase().includes(filter)));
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
      button.setAttribute("aria-pressed", String(entry.key === selectedCommand));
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
    $(focused)?.focus?.();
  }
}

function latestJobId() {
  const entry = commandByKey.get(selectedCommand);
  if (!entry?.editor) return undefined;
  if (SettingsEditor.isEditor(entry)) {
    const action = SettingsEditor.action(entry, editorCarrier);
    if (!action) return undefined;
    const variant = ["modulation", "burst"].includes(entry.category) ? ":" + entry.key : "";
    if (entry.key === "sync-output") {
      const latest = context?.latest_results ?? {};
      // The observation includes retained job snapshots with authoritative
      // sequence numbers. Compare only the two context-scoped successful IDs.
      const ids = [latest["configure-sync"], latest["sync-output"]].filter(Boolean);
      return ids.sort((a, b) => (history.get(b)?.sequence ?? 0) - (history.get(a)?.sequence ?? 0))[0];
    }
    return context?.latest_results?.[action + ":" + $("channel").value + variant];
  }
  const action = entry.actions[0];
  const selected = ["read", "output"].includes(entry.editor);
  return context?.latest_results?.[selected ? action + ":" + $("channel").value : action];
}

function resultKind(job) {
  if (!job?.result) return null;
  if (job.result.executed === false) return "planned";
  if ((editorConfigureActions.has(job.action) || ["output", "sync-output"].includes(job.action))
      && job.result.executed === true) return "applied";
  if (job.action === "trigger") return "executed";
  if (job.action === "read-errors") return "drainResult";
  return "readback";
}

function latestContextReason() {
  if (hostInvalid) return "stale_host";
  if (!context || pending || syncing || contextUncertain || mutationUncertain
      || active?.action === "identify" || terminal.has(active?.status)) {
    return "latestContextUnconfirmed";
  }
  return "";
}

function renderLatest() {
  const panel = $("latest-result");
  const reason = latestContextReason();
  if (reason) {
    ++latestRequest;
    latestPending = null;
    panel.textContent = t(reason);
    return;
  }
  const id = latestJobId();
  if (!id) {
    ++latestRequest;
    latestPending = null;
    panel.textContent = t("noResult");
    return;
  }
  const present = history.get(id);
  if (present?.result) {
    const prefix = t(resultKind(present));
    panel.textContent = prefix + " · " + [t(present.mode), present.model_id,
      present.channel ? "CH" + present.channel : null, present.completed_at].filter(Boolean).join(" · ")
      + "\n" + JSON.stringify({...present.result, ...(present.error ? {error: present.error} : {})}, null, 2);
    return;
  }
  if (latestPending === id) return;
  latestPending = id;
  const ticket = ++latestRequest;
  panel.textContent = "—";
  api("/api/jobs/" + id).then(detail => {
    if (ticket !== latestRequest || id !== latestJobId() || latestContextReason()) return;
    if (detail.job_id === id && terminal.has(detail.status) && detail.result) {
      rememberJob(detail);
      renderLatest();
    } else panel.textContent = t("latestUnavailable");
  }).catch(() => {
    if (ticket === latestRequest && id === latestJobId() && !latestContextReason()) {
      panel.textContent = t("latestUnavailable");
    }
  }).finally(() => {
    if (ticket === latestRequest) latestPending = null;
  });
}

function workspaceSourceKey(entry) {
  const channel = $("channel").value;
  if (entry?.editor === "read") return channel + (entry.key === "status" ? ":basic" : ":advanced");
  if (entry?.editor === "dual") return "topology";
  if (entry?.editor === "output") return channel + ":basic";
  return undefined;
}

function workspaceSource(entry) {
  return context?.readback?.[workspaceSourceKey(entry)];
}

function renderWorkspaceReadbackState() {
  const entry = commandByKey.get(selectedCommand);
  const label = $("workspace-readback-state");
  label.hidden = !["read", "output", "dual"].includes(entry?.editor);
  label.textContent = t("readback") + " · " + (entry?.editor === "dual" && context?.mode === "live"
    ? t("unavailable") : sourceLabel(workspaceSource(entry), workspaceSourceKey(entry)));
}

function renderWorkspace() {
  const entry = commandByKey.get(selectedCommand);
  renderWorkspaceRelationship();
  if (!entry) {
    const advanced = choiceKind === "advancedMode";
    $("workspace-title").textContent = t(advanced ? "selectAdvancedMode" : "selectWaveform");
    $("workspace-channel").hidden = false;
    sine.hidden = true;
    $("editor-readback").hidden = true;
    $("editor-preview").hidden = true;
    $("workspace-output").hidden = true;
    $("diagnostic-fields").hidden = true;
    $("workspace-execute").hidden = true;
    $("workspace-readback-state").hidden = true;
    const note = document.createElement("p");
    note.textContent = t(advanced ? "chooseAdvanced" : "chooseWaveform");
    const choices = document.createElement("div");
    choices.className = "row";
    for (const id of advanced ? ["modulation", "burst", "sweep"] : ["waveform", "arbitrary"]) {
      const category = categories.find(item => item.id === id);
      choices.append(makeButton(localized(category), () => selectWorkspace(id, null, null, choiceKind), "secondary"));
    }
    $("workspace-info").replaceChildren(note, choices);
    renderLatest();
    return;
  }
  $("workspace-title").textContent = localized(entry);
  const selectedChannel = ["sine", "read", "output"].includes(entry.editor)
    || ["waveform", "modulation", "burst", "sweep"].includes(entry.category)
    || ["output-setup", "arbitrary-waveform"].includes(entry.key);
  $("workspace-channel").hidden = !selectedChannel;
  sine.hidden = !SettingsEditor.isEditor(entry);
  $("editor-readback").hidden = sine.hidden;
  if (sine.hidden) $("editor-preview").hidden = true;
  $("workspace-output").hidden = entry.editor !== "output";
  $("diagnostic-fields").hidden = entry.editor !== "diagnostics";
  const executable = ["read", "trigger", "diagnostics", "dual"].includes(entry.editor) || entry.key === "information";
  $("workspace-execute").hidden = !executable;
  $("workspace-execute").textContent = t(entry.key === "information" ? "identify"
    : entry.editor === "trigger" ? "busTrigger" : entry.editor === "diagnostics" ? "drainErrors"
      : entry.editor === "dual" && context?.mode === "dry-run" ? "run" : "read");
  $("workspace-info").replaceChildren();
  const model = currentModel();
  let data;
  if (entry.key === "information") data = {
    application: "wavegen-tool-webui", version: $("version").textContent,
    manifest: {
      tool_id: "wavegen", execution: "single_foreground_job",
      transport: ["HTTP/JSON", "SSE"], modes: ["live", "simulate", "dry-run"],
      registered_models: models.map(({model_id, display_name, capabilities, product_live, settings_metadata}) => ({
        model_id, display_name, channel_count: capabilities.channel_count,
        product_live: product_live ?? false,
        operations: settings_metadata?.operations ?? {},
      })),
    },
    mode: context?.mode, model: model?.display_name ?? null,
    detected_model: context?.detected_model ?? null,
  };
  else if (entry.key === "capabilities") data = model ?? models;
  else data = workspaceSource(entry);
  renderWorkspaceReadbackState();
  if (SettingsEditor.isEditor(entry)) renderSettingsEditor(entry);
  if (data) {
    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(data, null, 2);
    $("workspace-info").append(pre);
  }
  renderLatest();
}

function renderWorkbench() {
  renderBrowser();
  renderWorkspace();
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
  for (const item of document.querySelectorAll("[data-text]")) item.textContent = t(item.dataset.text);
  for (const item of document.querySelectorAll("[data-label]")) item.setAttribute("aria-label", t(item.dataset.label));
  renderModelOptions();
  renderReadback();
  renderHistory();
  renderStatus();
  renderDetailSummary();
  renderWorkbench();
  updateButtons();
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
  const channels = models.find((item) => item.model_id === modelId)?.capabilities.channel_count ?? 0;
  replaceOptions($("channel"), Array.from({ length: channels }, (_, i) => [String(i + 1), "CH" + (i + 1)]), $("channel").value);
  restoreDraft();
  renderReadback();
  renderWorkbench();
  updateButtons();
}

function draftScope(entry) {
  const {mode, backend, resource, expected_model, planning_model, detected_model} = context ?? {};
  const selection = mode === "live" ? [backend, resource, expected_model, detected_model] : [planning_model];
  return [mode, ...selection, entry.key === "sync-output" ? null : $("channel").value || "1", entry.key];
}

function freshDraft(entry, carrier) {
  return {values: SettingsEditor.defaults(entry, carrier), units: {},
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
  const observed = sourceCurrent(basic, ch + ":basic") ? waveformEntry(basic.data) : null;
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
    drafts.delete(key); drafts.set(key, editorDraft);
    if (drafts.size > draftLimit) drafts.delete(drafts.keys().next().value);
  }
}

function editorPayload(preview = false, values = editorDraft?.values) {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry) || !values) return null;
  return SettingsEditor.payload(entry, editorCarrier, values, currentModel(), context?.mode,
    Number($("channel").value || 1), {preview});
}

function editorReadAction(entry) {
  if (!context || context.mode === "dry-run") return null;
  if (entry.key === "sync-output") return context.mode === "simulate" ? "readback-sync" : null;
  if (entry.key === "output-setup") return context.mode === "simulate" ? "readback-output" : "status";
  // A waveform preview also needs fresh active-mode evidence. Read both
  // sources in the existing explicit selected-channel foreground job.
  return "read-settings";
}

function editorSourceKeys(entry) {
  const prefix = ($("channel").value || "1") + ":";
  if (entry.key === "sync-output") return ["sync"];
  if (entry.key === "output-setup") return [prefix + (context?.mode === "simulate" ? "output" : "basic")];
  return [prefix + (context?.mode === "simulate" ? "waveform" : "basic"),
    prefix + "advanced"];
}

function editorIncoming(entry, omitted) {
  const keys = editorSourceKeys(entry);
  const records = context?.readback ?? {};
  const record = records[keys[0]];
  if (!sourceCurrent(record, keys[0])) return {};
  const data = record.data;
  if (["output-setup", "sync-output"].includes(entry.key)) return SettingsEditor.readbackValues(entry, editorCarrier, data);
  if (waveformEntry(data) !== editorCarrier) return {};
  const advanced = records[keys[1]];
  return SettingsEditor.readbackValues(entry, editorCarrier, data,
    keys[1] && sourceCurrent(advanced, keys[1]) && advancedEntry(advanced.data) === entry.key ? advanced.data : undefined,
    {omitted});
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

function renderEditorEvidence() {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry) || !editorDraft) return;
  const panel = $("editor-readback");
  panel.replaceChildren();
  const title = document.createElement("h3");
  title.textContent = t("readback");
  panel.append(title);
  if (context?.mode === "live") {
    const note = document.createElement("p"); note.className = "muted";
    note.textContent = t("fullReadUnavailable"); panel.append(note);
  }
  for (const key of editorSourceKeys(entry)) {
    const record = context?.readback?.[key];
    const line = document.createElement("p");
    line.className = "muted";
    const name = key.endsWith(":advanced") ? t("advancedMode") : key.endsWith(":basic") ? t("status")
      : key.endsWith(":waveform") ? t("waveform") : key.endsWith(":output") ? t("outputSetup") : localized(entry);
    line.textContent = name + " · " + (key === "sync" && context?.mode === "live" ? t("unavailable") : sourceLabel(record, key))
      + (record?.last_success_at ? " · " + t("lastRead") + ": " + record.last_success_at : "");
    panel.append(line);
    if (record?.data) {
      const pre = document.createElement("pre"); pre.className = "result-json";
      pre.textContent = JSON.stringify(record.data, null, 2); panel.append(pre);
    }
  }
  drawEditorPreview();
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
  input.setAttribute("aria-label", editorLabel(spec.key) + (index === undefined ? "" : " " + (index + 1)));
  let unit = null;
  const unitKey = editorUnitKey(spec, index);
  let factor = 1;
  if (spec.units) {
    unit = document.createElement("select");
    unit.setAttribute("aria-label", editorLabel(spec.key) + " " + t("unitLabel"));
    const available = spec.units.map(([name, scale]) => [name, String(scale)]);
    const chosen = editorDraft.units[unitKey] ?? String(spec.units.find(([, scale]) => scale === 1)?.[1] ?? spec.units[0][1]);
    replaceOptions(unit, available.map(([name, scale]) => [scale, name]), chosen);
    factor = Number(unit.value || chosen);
    editorDraft.units[unitKey] = String(factor);
  }
  input.value = typeof value === "number" ? String(SettingsEditor.scaleDecimal(value, factor, true)) : value ?? "";
  if (spec.range) input.title = spec.range.map(x => Number.isFinite(x) ? String(x / factor) : "∞").join(" – ");
  wrap.append(input);
  if (unit) wrap.append(unit);
  editorControls.push({spec, input, unit, index});
  return wrap;
}

function moveListPoint(from, to) {
  const points = editorDraft.values.frequencies_hz;
  if (lockReason() || to < 0 || to >= points.length) return;
  const [value] = points.splice(from, 1); points.splice(to, 0, value);
  // Preserve physical values; display units are per row.
  renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
  $("editor-frequencies_hz:" + to)?.focus?.({preventScroll: true});
}

function renderEditorList(spec) {
  const wrap = document.createElement("div"); wrap.className = "editor-full editor-list";
  const title = document.createElement("h4"); title.textContent = editorLabel(spec.key); wrap.append(title);
  const values = editorDraft.values[spec.key];
  for (let i = 0; i < values.length; i++) {
    const row = document.createElement("div"); row.className = "row editor-point";
    const index = document.createElement("span"); index.textContent = String(i + 1);
    const up = makeButton(t("moveUp"), () => moveListPoint(i, i - 1), "secondary");
    const down = makeButton(t("moveDown"), () => moveListPoint(i, i + 1), "secondary");
    const remove = makeButton(t("removePoint"), () => {
      if (lockReason() || values.length <= spec.length[0]) return;
      values.splice(i, 1);
      renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
      $("editor-frequencies_hz:" + Math.min(i, values.length - 1))?.focus?.({preventScroll: true});
    }, "secondary");
    row.append(index, editorNumber(spec, values[i], i), up, down, remove);
    editorListButtons.push([up, i === 0], [down, i === values.length - 1], [remove, values.length <= spec.length[0]]);
    wrap.append(row);
  }
  const add = makeButton(t("addPoint"), () => {
    if (lockReason() || values.length >= spec.length[1]) return;
    values.push(values.at(-1) || 1000);
    renderSettingsEditor(commandByKey.get(selectedCommand)); updateButtons();
    $("editor-frequencies_hz:" + (values.length - 1))?.focus?.({preventScroll: true});
  }, "secondary");
  editorListButtons.push([add, values.length >= spec.length[1]]);
  wrap.append(add);
  return wrap;
}

function renderSettingsEditor(entry) {
  restoreDraft();
  if (!editorDraft) return;
  const focused = document.activeElement?.id;
  const available = SettingsEditor.carriers(entry, currentModel());
  $("editor-carrier-field").hidden = !SettingsEditor.isAdvanced(entry);
  replaceOptions($("editor-carrier"), available.map(carrier => [carrier, localized(commandByKey.get(carrier))]), editorCarrier);
  $("editor-warning").textContent = t(entry.key === "sync-output" ? "syncOffWarning"
    : entry.key === "output-setup" ? "outputOffWarning" : "waveformOffWarning");
  $("editor-sync-controls").hidden = entry.key !== "sync-output";
  $("editor-preview").hidden = !editorCarrier;
  $("editor-copy-note").textContent = "";
  const list = [];
  editorControls = []; editorListButtons = [];
  const values = editorDraft.values;
  for (const spec of SettingsEditor.fields(entry, editorCarrier, values, currentModel(), context?.mode, Number($("channel").value || 1))) {
    if (spec.type === "list") { list.push(renderEditorList(spec)); continue; }
    const label = document.createElement("label");
    const caption = document.createElement("span");
    caption.textContent = spec.key.startsWith("update_") ? t("updateField") + ": " + editorLabel(spec.key.slice(7))
      : spec.bits ? (language === "zh-TW" ? "計數（位元）" : "Count (bits)") : editorLabel(spec.key);
    if (spec.type === "number") label.append(caption, editorNumber(spec, values[spec.key]));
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
    list.push(label);
  }
  if (editorCarrier === "pulse") {
    const duty = document.createElement("p"); duty.id = "editor-duty"; duty.className = "muted editor-full";
    list.push(duty);
  }
  $("editor-fields").replaceChildren(...list);
  $("editor-other-note").hidden = !SettingsEditor.modulation.includes(entry.key) || !/^ch[12]$/.test(values.source);
  $("editor-delay-note").hidden = !["counted", "frequency-sweep"].includes(entry.key);
  replaceOptions($("preview-source"), [["draft", t("draft")], ["readback", t("readback")]], editorDraft.preview.source);
  renderEditorEvidence();
  renderDerivedDuty();
  if (focused?.startsWith("editor-")) $(focused)?.focus?.({preventScroll: true});
}

function renderDerivedDuty() {
  if (editorCarrier !== "pulse" || !editorDraft) return;
  const {frequency_hz, pulse_width_s} = editorDraft.values;
  const duty = typeof frequency_hz === "number" && typeof pulse_width_s === "number"
    ? frequency_hz * pulse_width_s * 100 : NaN;
  const element = $("editor-duty");
  if (element) element.textContent = t("dutyDerived") + ": " + (Number.isFinite(duty) ? String(duty) : "—");
}

function storeEditorFields(event) {
  if (!editorDraft || !SettingsEditor.isEditor(commandByKey.get(selectedCommand))) return;
  const values = editorDraft.values;
  let rebuild = false;
  for (const control of editorControls) {
    const {spec, input, unit, index} = control;
    if (event?.target && event.target !== input && event.target !== unit) continue;
    if (event?.target === unit && unit) {
      const value = index === undefined ? values[spec.key] : values[spec.key][index];
      editorDraft.units[editorUnitKey(spec, index)] = unit.value;
      input.value = typeof value === "number" ? String(SettingsEditor.scaleDecimal(value, unit.value, true)) : value ?? "";
      if (spec.range) input.title = spec.range.map(x => Number.isFinite(x) ? String(x / Number(unit.value)) : "∞").join(" – ");
      continue;
    }
    const old = values[spec.key];
    const value = spec.type === "check" ? Boolean(input.checked)
      : spec.type === "select" ? spec.options.find(x => String(x) === input.value)
        : input.value === "" ? "" : SettingsEditor.scaleDecimal(input.value, unit?.value || 1);
    if (index !== undefined) values[spec.key][index] = value;
    else {
      values[spec.key] = value;
      if (spec.conditional && old !== value) {
        SettingsEditor.convertForm(values, spec.key, old);
        rebuild = true;
      }
    }
  }
  $("editor-copy-note").textContent = "";
  if (rebuild) renderSettingsEditor(commandByKey.get(selectedCommand));
  else { renderDerivedDuty(); drawEditorPreview(); }
  updateButtons();
}

function updateSettingsButtons() {
  const entry = commandByKey.get(selectedCommand);
  if (!SettingsEditor.isEditor(entry)) return;
  const channel = entry.key === "sync-output" ? null : Number($("channel").value || 1);
  const action = SettingsEditor.action(entry, editorCarrier);
  const reason = actionReason(action, channel);
  applyReason($("apply"), reason || (!editorPayload() ? "draftInvalid" : ""));
  const read = editorReadAction(entry);
  applyReason($("editor-read"), read ? actionReason(read, channel) : lockReason() || "unsupportedMode");
  applyReason($("editor-use"), lockReason() || (!Object.keys(editorIncoming(entry)).length ? "noCompatible" : ""));
  applyReason($("editor-reset"), lockReason());
  const locked = Boolean(lockReason()) || !currentModel();
  $("editor-carrier").disabled = locked;
  for (const {input, unit} of editorControls) { input.disabled = locked; if (unit) unit.disabled = locked; }
  for (const [button, unavailable] of editorListButtons) button.disabled = locked || unavailable;
  applyReason($("sync-on"), actionReason("sync-output", null, true));
  applyReason($("sync-off"), actionReason("sync-output", null, false));
}

function previewColors(channel) {
  const style = typeof getComputedStyle === "function" ? getComputedStyle(document.documentElement) : null;
  const value = (key, fallback) => style?.getPropertyValue(key).trim() || fallback;
  return {grid: value("--line", "#ccd5df"), text: value("--ink", "#1f2937"),
    signal: channel === "2" ? value("--channel-two", "#7954ad") : value("--accent", "#0b66c3")};
}

function drawEditorPreview() {
  const entry = commandByKey.get(selectedCommand);
  if (!editorDraft || !editorCarrier || !SettingsEditor.isEditor(entry) || $("editor-preview").hidden) return;
  const state = editorDraft.preview;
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
  replaceOptions($("preview-view"), views, state.view);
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
  for (const [key, label, axis] of [["start", "startAxis", "xUnit"], ["end", "endAxis", "xUnit"],
    ["low", "lowAxis", "yUnit"], ["high", "highAxis", "yUnit"]]) {
    $("preview-" + key + "-label").textContent = t(label) + (model?.[axis] ? " (" + model[axis] + ")" : "");
    $("preview-" + key).value = range?.[key] !== undefined ? String(range[key]) : "";
  }
  for (const id of ["preview-fit", "preview-in", "preview-out", "preview-left", "preview-right", "preview-set"]) {
    $(id).disabled = !automatic;
  }
  $("preview-tooltip").textContent = "";
}

function changePreviewRange(zoom = 1, shift = 0) {
  const state = editorDraft?.preview;
  if (!state?.range) return;
  const r = state.range;
  const width = r.end - r.start;
  const center = (r.start + r.end) / 2 + width * shift;
  const start = center - width * zoom / 2, end = center + width * zoom / 2;
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return;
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
      if (scanJobId !== skipScanDetail) {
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
    contextUncertain = false;
    mutationUncertain = false;
  } finally {
    if (ticket === syncRevision) {
      syncing = false;
      renderReadback();
      renderWorkbench();
      updateButtons();
      if (syncRequested && !pending) requestSync();
    }
  }
}

function renderDetailSummary() {
  const detail = shownDetailSummary;
  $("result-summary").textContent = detail ? [
    t(detail.action), t(detail.mode), detail.modelId, detail.channel ? "CH" + detail.channel : null,
    t(detail.status), detail.completedAt, detail.kind ? t(detail.kind) : null,
    detail.refreshFailed ? t("refreshFailed") : null, detail.errorCode,
  ].filter(Boolean).join(" · ") : "";
  $("copy-status").textContent = copyStatusKey ? t(copyStatusKey) : "";
  $("copy-result").disabled = !detail || !$("result").textContent;
}

async function showDetail(jobId, supplied = null) {
  const request = ++detailRequest;
  let job;
  try {
    job = supplied ?? await api("/api/jobs/" + jobId);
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
    status: job.status, completedAt: job.completed_at, kind: resultKind(job),
    refreshFailed: job.result?.refresh?.ok === false, errorCode: job.error?.code,
  };
  $("result").textContent = JSON.stringify(result, null, 2);
  copyStatusKey = "";
  renderDetailSummary();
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
function setDeviceOptions(expanded) {
  $("options").hidden = !expanded;
  $("device-options").setAttribute("aria-expanded", String(expanded));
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
$("scan").addEventListener("click", () => perform(() => startJob("scan")));
$("read-status").addEventListener("click", () => submitCommand("read-status"));
sine.addEventListener("input", storeEditorFields);
$("editor-carrier").addEventListener("change", () => {
  if (lockReason()) return;
  const entry = commandByKey.get(selectedCommand);
  const key = JSON.stringify(draftScope(entry));
  editorCarriers.delete(key); editorCarriers.set(key, $("editor-carrier").value);
  if (editorCarriers.size > draftLimit) editorCarriers.delete(editorCarriers.keys().next().value);
  draftKey = null;
  renderSettingsEditor(entry); renderLatest(); updateButtons();
});
$("editor-read").addEventListener("click", () => {
  const entry = commandByKey.get(selectedCommand);
  const action = editorReadAction(entry);
  if (!action) return;
  return submitCommand(action, entry.key === "sync-output" ? {} : {channel: Number($("channel").value)});
});
$("editor-use").addEventListener("click", () => {
  if (lockReason() || !editorDraft) return;
  const omitted = {};
  const entry = commandByKey.get(selectedCommand), incoming = editorIncoming(entry, omitted);
  if (!Object.keys(incoming).length) return;
  const previous = editorDraft.values;
  const next = SettingsEditor.mergeReadback(entry, editorCarrier, previous, incoming,
    currentModel(), context?.mode, Number($("channel").value));
  editorDraft.values = next;
  renderSettingsEditor(entry);
  const unchanged = JSON.stringify(previous) === JSON.stringify(next);
  $("editor-copy-note").textContent = t(next === previous
    ? "copyCombinationRejected" : unchanged ? "noCompatible" : "compatibleCopy") + " " + t("noAutomaticDelay");
  const retained = SettingsEditor.retainedReadbackFields(incoming, next, omitted);
  if (retained.length) $("editor-copy-note").textContent += " " + t("retainedReadback")
    + ": " + retained.map(key => {
      const observed = omitted[key];
      if (observed === undefined) return editorLabel(key);
      const draft = key === "load" ? (next.load === "50" ? "50 Ω" : editorOption(next.load))
        : next.voltage_form === "levels" ? next.high_level_v + " / " + next.low_level_v + " V"
          : next.amplitude_vpp + " Vpp / " + next.offset_v + " V";
      return editorLabel(key) + " (" + observed + " → " + draft + ")";
    }).join(", ");
  updateButtons();
});
$("editor-reset").addEventListener("click", () => {
  if (lockReason() || !editorDraft) return;
  const entry = commandByKey.get(selectedCommand);
  editorDraft.values = SettingsEditor.defaults(entry, editorCarrier);
  editorDraft.units = {};
  editorDraft.preview.auto = true; editorDraft.preview.range = null;
  renderSettingsEditor(entry); updateButtons();
});
$("sync-on").addEventListener("click", () => submitCommand("sync-output", {state: "on", confirm_output: true}));
$("sync-off").addEventListener("click", () => submitCommand("sync-output", {state: "off"}));
for (const key of ["source", "view"]) $("preview-" + key).addEventListener("change", () => {
  if (!editorDraft) return;
  editorDraft.preview[key] = $("preview-" + key).value;
  editorDraft.preview.auto = true;
  drawEditorPreview();
});
$("preview-fit").addEventListener("click", () => {
  if (editorDraft) { editorDraft.preview.auto = true; drawEditorPreview(); }
});
$("preview-in").addEventListener("click", () => changePreviewRange(.5));
$("preview-out").addEventListener("click", () => changePreviewRange(2));
$("preview-left").addEventListener("click", () => changePreviewRange(1, -.25));
$("preview-right").addEventListener("click", () => changePreviewRange(1, .25));
$("preview-set").addEventListener("click", () => {
  if (!editorDraft) return;
  const range = {};
  for (const key of ["start", "end", "low", "high"]) {
    const value = $("preview-" + key).value;
    if (!value || !Number.isFinite(Number(value))) { $("preview-note").textContent = t("draftInvalid"); return; }
    range[key] = Number(value);
  }
  if (range.end <= range.start || range.high <= range.low) { $("preview-note").textContent = t("draftInvalid"); return; }
  editorDraft.preview.range = range; editorDraft.preview.auto = false; drawEditorPreview();
});
$("editor-preview").addEventListener("toggle", () => { if ($("editor-preview").open) drawEditorPreview(); });
const previewCanvas = $("preview-canvas");
previewCanvas.addEventListener("wheel", event => {
  if (!previewGeometry) return;
  event.preventDefault(); changePreviewRange(event.deltaY < 0 ? .8 : 1.25);
}, {passive: false});
previewCanvas.addEventListener("pointerdown", event => {
  if (!previewGeometry) return;
  previewDrag = event.clientX; previewCanvas.setPointerCapture?.(event.pointerId);
});
for (const name of ["pointerup", "pointercancel"]) previewCanvas.addEventListener(name, () => { previewDrag = null; });
previewCanvas.addEventListener("pointermove", event => {
  if (!previewGeometry) return;
  if (previewDrag !== null) {
    const shift = (previewDrag - event.clientX) / (previewGeometry.right - previewGeometry.left);
    previewDrag = event.clientX; changePreviewRange(1, shift); return;
  }
  const rect = previewCanvas.getBoundingClientRect();
  const x = (event.clientX - rect.left) * previewCanvas.width / rect.width;
  const g = previewGeometry;
  if (x < g.left || x > g.right) { $("preview-tooltip").textContent = ""; return; }
  const at = g.range.start + (g.range.end - g.range.start) * (x - g.left) / (g.right - g.left);
  const v = g.model.value(at);
  if (Number.isFinite(v)) $("preview-tooltip").textContent = Number(at.toPrecision(6)) + " " + g.model.xUnit
    + " · " + Number(v.toPrecision(6)) + " " + g.model.yUnit;
});
previewCanvas.addEventListener("pointerleave", () => { $("preview-tooltip").textContent = ""; });
window.addEventListener("resize", drawEditorPreview);
$("channel").addEventListener("change", () => {
  restoreDraft();
  renderWorkspace();
  updateButtons();
});
$("device-collapse").addEventListener("click", () => {
  toggleSection("device-collapse", "device-content");
  if ($("device-content").hidden) setDeviceOptions(false);
});
$("workbench-toggle").addEventListener("click", () => toggleSection("workbench-toggle", "workbench"));
$("show-commands").addEventListener("click", () => {
  toggleSection("workbench-toggle", "workbench", true);
  focusWorkspace();
});
$("history-toggle").addEventListener("click", () => toggleSection("history-toggle", "history"));
for (const id of ["manage-relationship", "workspace-manage-relationship"]) {
  $(id).addEventListener("click", () => {
    openCommand("dual-channel-status");
    focusWorkspace();
  });
}
$("main-trigger").addEventListener("click", () => submitCommand("trigger"));
$("workspace-on").addEventListener("click", () => setOutput(Number($("channel").value), true));
$("workspace-off").addEventListener("click", () => setOutput(Number($("channel").value), false));
$("command-filter").addEventListener("input", renderBrowser);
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
}
$("workspace-execute").addEventListener("click", () => {
  const entry = commandByKey.get(selectedCommand);
  if (!entry) return;
  if (entry.key === "information") return submitCommand("identify");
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
  const request = editorPayload();
  if (!request) { $("workspace-reason").textContent = t("draftInvalid"); return; }
  submitCommand(request.action, request.args);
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
      const scopes = model.settings_metadata?.operations ?? {};
      const supported = Object.entries(scopes).filter(([, value]) =>
        ["admitted", "parameter_restricted"].includes(value.product_live)).map(([action]) => action);
      item.textContent = model.display_name + " · " + model.capabilities.channel_count
        + " CH · " + t(model.product_live ? "liveSupported" : "planningOnly");
      if (supported.length) {
        const details = document.createElement("p");
        details.textContent = supported.join(", ");
        item.append(details);
      }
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

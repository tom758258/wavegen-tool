import {SettingsEditor} from "./editor.js";
import {WavegenPreview} from "./preview.js";
import {WorkflowEditor} from "./workflows.js";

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
  unsupportedMode: "Unavailable in this mode", notAdmitted: "Not supported for live operation",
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
  applied: "Applied", readback: "Readback", draft: "Settings",
  sineOffWarning: "Applying Sine leaves the selected output OFF.", noResult: "Run this command to show the latest successful result for the current execution context.",
  frequencyCoupling: "Frequency coupling", voltageCoupling: "Voltage coupling",
  tracking: "Tracking", combine: "Combine", otherChannel: "Other-channel modulation",
  relationshipRestriction: "Reported channel relationships restrict independent waveform and output operations. Use Manage to review joint settings; no relationship is released automatically.",
  latestContextUnconfirmed: "Result context not confirmed.",
  latestUnavailable: "Result detail unavailable", output_confirmation_required: "Explicit output ON confirmation required.",
  unsupported_channel: "Channel is not supported.", operation_not_admitted: "Operation is not supported for live operation.",
  "status": "Channel Status", "readback-advanced": "Advanced Mode Readback", "read-errors": "Read Errors",
  "trigger": "Bus Trigger", "dual-channel-status": "Dual Channel Status",
});
Object.assign(zh, {
  channelControls: "通道控制", toolState: "工具狀態", commandState: "指令狀態",
  liveState: "裝置狀態", unknownChannels: "尚未辨識型號。", relationship: "通道關係",
  manage: "管理", lastRead: "最後讀取", showCommands: "顯示更多指令",
  workbench: "指令工作區", categories: "分類", filter: "篩選指令",
  results: "結果歷史", resultDetail: "結果明細", latestResult: "最新成功結果",
  copyJson: "複製 JSON", copied: "已複製", copyFailed: "複製失敗", turnOn: "開啟輸出",
  turnOff: "關閉輸出", busTrigger: "匯流排觸發", ready: "就緒", idle: "閒置",
  available: "可用", partial: "部分可用", unavailable: "不可用",
  notRead: "尚未讀取", reading: "讀取中", independent: "獨立",
  notImplemented: "尚未實作", unsupportedModel: "此型號不支援",
  unsupportedMode: "目前模式不支援", notAdmitted: "實機操作不支援",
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
  applied: "已套用", readback: "讀回", draft: "設定值",
  sineOffWarning: "套用正弦波後，所選通道的輸出保持關閉。", noResult: "執行此命令後，此處會顯示目前執行環境最近一次成功結果。",
  frequencyCoupling: "頻率耦合", voltageCoupling: "電壓耦合",
  tracking: "追蹤", combine: "合併", otherChannel: "另一通道調變",
  relationshipRestriction: "讀回的通道關係會限制獨立波形設定及輸出操作。請使用「管理」檢視聯合設定；不會自動解除通道關係。",
  latestContextUnconfirmed: "結果所屬的裝置設定尚未確認。",
  latestUnavailable: "無法取得結果明細", output_confirmation_required: "需明確確認開啟輸出。",
  unsupported_channel: "不支援此通道。", operation_not_admitted: "實機操作不支援此操作。",
  "status": "通道狀態", "readback-advanced": "進階模式讀回", "read-errors": "讀取錯誤",
  "trigger": "匯流排觸發", "dual-channel-status": "雙通道狀態",
});


Object.assign(en, {
  carrier: "Carrier", readSettings: "Read settings",
  unitLabel: "unit", retainedReadback: "Not copied (settings retained)",
  updateField: "Change", compatibleCopy: "Only compatible, available values copied. Review the settings before applying.",
  copyCombinationRejected: "Readback could not be combined into a valid settings. Existing values retained.",
  prbsPreviewNote: "Illustrative bits only; pattern, edge time and inactive voltage are not reproduced.",
  burstDelayUnknown: "Stored delay is unknown; timing uses an illustrative zero-delay origin.",
  sweepTimeOrigin: "Time zero is the sweep start, not the trigger.",
  sweepDelayKnown: "Trigger delay (s):", sweepDelayUnknown: "Stored trigger delay is unknown.",
  noCompatible: "No compatible current readback values.",
  waveformOffWarning: "Applying changes may replace the active operating mode and leaves the selected main output OFF.",
  outputOffWarning: "Only selected settings are written; values shown are editable settings, not confirmed readback. Applying leaves the selected main output OFF.",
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
  draftInvalid: "Check the setting values and selected fields.", noAutomaticDelay: "Stored delay is not copied into the settings.",
  syncTurnOn: "Turn Sync on", syncTurnOff: "Turn Sync off",
});
Object.assign(zh, {
  carrier: "載波", readSettings: "讀取設定",
  unitLabel: "單位", retainedReadback: "未帶入（保留設定）",
  updateField: "修改", compatibleCopy: "僅帶入相容且有效的讀回值。套用前請檢查設定。",
  copyCombinationRejected: "讀回值無法組成有效設定，已保留原有數值。",
  prbsPreviewNote: "僅示意位元；不重現序列樣式、邊緣時間或非作用期間電壓。",
  burstDelayUnknown: "既有延遲未知；時序以示意零延遲為起點。",
  sweepTimeOrigin: "時間零點為掃頻開始，並非觸發時刻。",
  sweepDelayKnown: "觸發延遲（秒）：", sweepDelayUnknown: "既有觸發延遲未知。",
  noCompatible: "沒有相容的目前讀回值。",
  waveformOffWarning: "套用可能取代目前運作模式，並保持所選主輸出關閉。",
  outputOffWarning: "僅寫入勾選的設定；欄位顯示的是編輯值，不代表已確認的讀回。套用後所選主輸出保持關閉。",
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
  draftInvalid: "請檢查設定數值與已選欄位。", noAutomaticDelay: "已儲存的延遲不會自動帶入設定。",
  syncTurnOn: "開啟 Sync", syncTurnOff: "關閉 Sync",
});

Object.assign(en,{
  file_receive_busy:"Another file is being received.",file_too_large:"The file exceeds the supported size.",
  invalid_file_size:"The file is empty.",file_storage_error:"Could not store the selected file.",
  file_cleanup_error:"Temporary file cleanup failed.",invalid_file_token:"Select and inspect the file again.",
  "configure-frequency-coupling":"Configure frequency coupling","update-coupled-frequency":"Update coupled frequency",
  "configure-voltage-coupling":"Configure voltage coupling","update-coupled-voltage":"Update coupled voltage",
  "configure-tracking":"Configure tracking","configure-tracked-waveform":"Configure tracked waveform",
  "configure-combine":"Configure combine","phase-sync":"Phase sync","upload-arbitrary":"Upload arbitrary",
  "configure-arbitrary":"Configure arbitrary","list-arbitrary-memory":"List arbitrary memory",
  "clear-arbitrary-memory":"Clear arbitrary memory","configure-arbitrary-sequence":"Configure native sequence",
});
Object.assign(zh,{
  file_receive_busy:"正在接收另一個檔案。",file_too_large:"檔案超出支援大小。",
  invalid_file_size:"檔案為空。",file_storage_error:"無法儲存所選檔案。",
  file_cleanup_error:"暫存檔清理失敗。",invalid_file_token:"請重新選擇並檢查檔案。",
  "configure-frequency-coupling":"設定頻率耦合","update-coupled-frequency":"更新耦合頻率",
  "configure-voltage-coupling":"設定電壓耦合","update-coupled-voltage":"更新耦合電壓",
  "configure-tracking":"設定追蹤","configure-tracked-waveform":"設定追蹤波形",
  "configure-combine":"設定合併","phase-sync":"相位同步","upload-arbitrary":"上傳任意波形",
  "configure-arbitrary":"設定任意波形","list-arbitrary-memory":"讀取任意波形記憶體",
  "clear-arbitrary-memory":"清除任意波形記憶體","configure-arbitrary-sequence":"設定原生序列",
});
// Only localized, allowlisted reason identifiers are rendered, never raw Core errors.
Object.assign(en, {
  reason_csv_count: "CSV requires 8–16,000,000 samples.",
  reason_csv_row_length: "A CSV row exceeds 256 bytes.",
  reason_csv_number: "Each CSV row must contain one finite number, without a header.",
  reason_csv_range: "CSV samples must be within −1 to 1.",
  reason_csv_format: "The file could not be read as a valid UTF-8 CSV.",
  reason_arbitrary_duplicate: "That name already exists in the selected channel's memory. Choose another name or explicitly clear memory.",
  reason_arbitrary_origin: "The existing catalog entry has an unconfirmed built-in origin.",
  reason_arbitrary_ambiguous: "Multiple catalog entries match the name. Read the catalog before resolving the conflict.",
  reason_arbitrary_missing: "A referenced waveform is missing from the selected channel's memory.",
  reason_arbitrary_short_segment: "A referenced sequence waveform has too few samples.",
  reason_arbitrary_output_off: "The selected main output must be confirmed OFF. Check its state and turn it OFF explicitly before retrying.",
  reason_arbitrary_capacity: "Insufficient volatile memory for this upload. Read the catalog and review available points.",
  reason_arbitrary_rate_coupling: "Arbitrary sample rate coupling must be confirmed OFF before configuring playback.",
  reason_joint_outputs_off: "All affected main outputs must be confirmed OFF.",
  reason_workflow_output_off: "Every affected output must be confirmed OFF before running.",
  reason_product_live_feature: "This feature is not supported for live operation on this connection.",
  reason_workflow_channel: "The selected model does not support this step's channel.",
  reason_workflow_two_channel: "This operation requires a two-channel model.",
  reason_arbitrary_unsupported: "The selected model does not support Arbitrary operations.",
  reason_arbitrary_sample_rate_limit: "Arbitrary sample rate exceeds the selected model's maximum.",
  reason_sine_frequency_range: "Sine frequency is outside the selected model's supported range.",
  reason_carrier_frequency_range: "Carrier frequency is outside the selected model's supported range.",
  reason_ramp_triangle_frequency_range: "Ramp or Triangle frequency is outside its supported range.",
  reason_noise_bandwidth_range: "Noise bandwidth is outside the selected model's supported range.",
  reason_sweep_frequency_range: "Sweep frequency is outside the selected model's supported range.",
  reason_list_frequency_range: "List frequency is outside the selected model's supported range.",
  reason_modulation_frequency_range: "Internal modulation frequency is outside the range for the selected model and modulation shape.",
  reason_fsk_hop_frequency_range: "FSK hop frequency is outside the range for the selected model and carrier.",
  reason_fm_deviation_range: "FM deviation is outside the permitted range for the selected model and carrier frequency.",
  reason_workflow_ramp_dwell: "Amplitude Ramp total dwell must not exceed 600 seconds.",
  reason_workflow_ramp_points: "Amplitude Ramp allows at most 124 points.",
  reason_workflow_frequency_points: "Frequency Step allows at most 128 points.",
  reason_workflow_loops: "Loop count must be an integer from 1 to 10,000.",
  reason_workflow_units: "Total step executions must not exceed 1,000,000.",
  reason_workflow_creation_loop: "Arbitrary creation requires exactly one loop.",
  reason_workflow_duplicate_name: "Arbitrary creation names must be unique on each channel.",
  reason_workflow_steps: "Software Sequence requires 1 to 250 steps.",
  reason_workflow_step_action: "This step action is not supported.",
  reason_workflow_step_arguments: "Required step arguments are missing.",
  reason_workflow_waveforms: "Waveform Sequence requires 1 to 62 waveforms.",
  reason_workflow_waveform_entry: "Each entry requires waveform and duration_s.",
  reason_workflow_duration: "Duration must be a positive finite number.",
  reason_workflow_wait: "Wait must be non-negative and within the host timer range.",
  reason_workflow_step_size: "Step size is too small to produce distinct points.",
  workflowCleanupEvidence: "Confirmed by workflow cleanup",
  workflow_context_mismatch: "This document is not compatible with the current model or mode.",
  reason_frequency_coupling_conflict: "Explicitly disable tracking or existing frequency coupling first.",
  reason_frequency_coupling_required: "Frequency coupling must be active and tracking must be OFF.",
  reason_voltage_coupling_required: "Voltage coupling must be active and tracking must be OFF.",
  reason_tracking_conflict: "Explicitly disable tracking first.",
  reason_topology_conflict: "Explicitly disable conflicting coupling and combine before enabling tracking.",
  reason_combine_conflict: "Tracking and the other combine receiver must be OFF.",
  reason_tracking_required: "Tracking must be active without conflicting coupling or combine.",
  reason_tracking_modulation_conflict: "Tracking cannot copy or use other-channel modulation.",
  reason_tracking_sync_off: "Sync output must be OFF before tracking changes its source.",
  reason_tracking_memory: "Tracking requires compatible waveform memory and no active Arbitrary waveform.",
  reason_topology_unknown: "Channel relationships are conflicting or could not be verified. Read dual-channel status and resolve explicitly.",
  reason_independent_frequency: "Independent operation is blocked by frequency coupling.",
  reason_independent_voltage: "Independent operation is blocked by voltage coupling.",
  reason_independent_tracking: "Independent operation is blocked by channel tracking.",
  individualOffRequiresGroup: "Frequency or voltage coupling or tracking is active. Use Dual Channel > Group Output > Turn All OFF.",
  arbitraryNameExists: "This name already exists in the confirmed memory catalog. Choose another name or explicitly clear memory.",
  reason_independent_combine: "Independent operation is blocked by active or unknown Combine.",
  reason_independent_modulation: "Independent operation is blocked by active or unknown other-channel modulation.",
  reason_coupled_frequency_cw: "Coupled frequency updates require CW frequency mode.",
  reason_coupled_frequency_limit: "A resulting channel frequency exceeds its limits.",
  reason_joint_voltage_limit: "A resulting channel voltage exceeds its rating or programmed limits.",
  coupledFrequencyWaveform: "Choose a waveform that supports frequency coupling on both channels.",
  coupledFrequencyRange: "Enter a frequency within the supported model range.",
  coupledFrequencyOffsetRange: "Enter an offset within the positive or negative model frequency limit.",
  coupledVoltageRange: "Enter 0.001–20 Vpp with absolute offset plus half the amplitude at most 10 V.",
  historySummary: "Result summary", historyCleanupFailed: "Cleanup failed; verify the device state.",
  readTopologyRequired: "Read dual-channel status to confirm the required channel relationship first.",
  historyResources: "Resources found", historyQueueLimit: "Error queue read limit reached",
  historyQueueErrors: "Instrument errors found", historyQueueEmpty: "Error queue empty confirmed",
  reason_combine_dc: "DC cannot be combined.",
  reason_coupled_voltage_dc: "The selected DC/non-DC combination does not support this voltage coupling operation.",
});
Object.assign(zh, {
  reason_csv_count: "CSV 必須包含 8 至 16,000,000 個樣本。",
  reason_csv_row_length: "CSV 有資料列超過 256 bytes。",
  reason_csv_number: "CSV 每列必須是一個有限數值，不可有標題列。",
  reason_csv_range: "CSV 樣本必須介於 −1 至 1。",
  reason_csv_format: "無法將檔案讀取為有效的 UTF-8 CSV。",
  reason_arbitrary_duplicate: "名稱已存在於所選通道記憶體，請改用其他名稱或明確清除記憶體。",
  reason_arbitrary_origin: "目錄中的同名項目無法確認為內建波形。",
  reason_arbitrary_ambiguous: "目錄中有多個相符名稱，請讀取目錄後處理衝突。",
  reason_arbitrary_missing: "所選通道記憶體缺少被引用的波形。",
  reason_arbitrary_short_segment: "序列引用的波形樣本數不足。",
  reason_arbitrary_output_off: "必須確認所選通道的主輸出為 OFF。請檢查輸出狀態，明確關閉後再試。",
  reason_arbitrary_capacity: "揮發性記憶體容量不足，請讀取目錄並確認可用點數。",
  reason_arbitrary_rate_coupling: "設定播放前，須確認任意波形取樣率耦合已關閉。",
  reason_joint_outputs_off: "所有受影響的主輸出必須確認為 OFF。",
  reason_workflow_output_off: "執行前所有受影響的輸出必須確認為 OFF。",
  reason_product_live_feature: "此連線不支援此功能的實機操作。",
  reason_workflow_channel: "所選型號不支援此步驟的通道。",
  reason_workflow_two_channel: "此操作需要雙通道型號。",
  reason_arbitrary_unsupported: "所選型號不支援任意波形操作。",
  reason_arbitrary_sample_rate_limit: "任意波形取樣率超出所選型號的上限。",
  reason_sine_frequency_range: "正弦波頻率超出所選型號的支援範圍。",
  reason_carrier_frequency_range: "載波頻率超出所選型號的支援範圍。",
  reason_ramp_triangle_frequency_range: "斜波或三角波頻率超出其支援範圍。",
  reason_noise_bandwidth_range: "雜訊頻寬超出所選型號的支援範圍。",
  reason_sweep_frequency_range: "掃頻頻率超出所選型號的支援範圍。",
  reason_list_frequency_range: "頻率清單超出所選型號的支援範圍。",
  reason_modulation_frequency_range: "內部調變頻率超出所選型號與調變波形的支援範圍。",
  reason_fsk_hop_frequency_range: "FSK 跳頻頻率超出所選型號與載波的支援範圍。",
  reason_fm_deviation_range: "FM 頻率偏移超出所選型號與載波頻率允許的範圍。",
  reason_workflow_ramp_dwell: "振幅漸變的總停留時間不得超過 600 秒。",
  reason_workflow_ramp_points: "振幅漸變最多 124 點。",
  reason_workflow_frequency_points: "頻率階梯最多 128 點。",
  reason_workflow_loops: "循環次數須為 1 至 10,000 的整數。",
  reason_workflow_units: "總步驟執行次數不得超過 1,000,000。",
  reason_workflow_creation_loop: "建立任意波形或原生序列須為一次循環。",
  reason_workflow_duplicate_name: "同一通道的任意波形建立名稱不得重複。",
  reason_workflow_steps: "自訂軟體序列須包含 1 至 250 個步驟。",
  reason_workflow_step_action: "此步驟操作不受支援。",
  reason_workflow_step_arguments: "缺少必要的步驟參數。",
  reason_workflow_waveforms: "波形序列須包含 1 至 62 個波形。",
  reason_workflow_waveform_entry: "每個項目都須包含 waveform 與 duration_s。",
  reason_workflow_duration: "持續時間須為正的有限數值。",
  reason_workflow_wait: "等待時間須為非負值且在主機計時範圍內。",
  reason_workflow_step_size: "步進值太小，無法產生不同的點。",
  workflowCleanupEvidence: "工作流程清理已確認",
  workflow_context_mismatch: "此文件與目前型號或模式不相容。",
  reason_frequency_coupling_conflict: "請先明確停用追蹤或既有頻率耦合。",
  reason_frequency_coupling_required: "頻率耦合必須啟用且追蹤必須為 OFF。",
  reason_voltage_coupling_required: "電壓耦合必須啟用且追蹤必須為 OFF。",
  reason_tracking_conflict: "請先明確停用追蹤。",
  reason_topology_conflict: "啟用追蹤前，請先明確停用衝突的耦合及合併。",
  reason_combine_conflict: "追蹤及另一個合併接收通道必須為 OFF。",
  reason_tracking_required: "追蹤必須啟用且不得有衝突的耦合或合併。",
  reason_tracking_modulation_conflict: "追蹤不可複製或使用另一通道調變。",
  reason_tracking_sync_off: "追蹤變更 Sync 來源前，Sync 輸出必須為 OFF。",
  reason_tracking_memory: "追蹤需要相容的波形記憶體，且不可有作用中的任意波形。",
  reason_topology_unknown: "通道關係衝突或無法確認，請讀取雙通道狀態並明確處理。",
  reason_independent_frequency: "獨立操作受頻率耦合限制。",
  reason_independent_voltage: "獨立操作受電壓耦合限制。",
  reason_independent_tracking: "獨立操作受通道追蹤限制。",
  individualOffRequiresGroup: "目前已啟用頻率或電壓耦合或追蹤。請使用雙通道 > 群組輸出 > 全部關閉。",
  arbitraryNameExists: "已確認的記憶體目錄中已有此名稱。請改用其他名稱或明確清除記憶體。",
  reason_independent_combine: "獨立操作受啟用或未知的合併關係限制。",
  reason_independent_modulation: "獨立操作受啟用或未知的其他通道調變限制。",
  reason_coupled_frequency_cw: "耦合頻率更新需要 CW 頻率模式。",
  reason_coupled_frequency_limit: "推導出的通道頻率超出限制。",
  reason_joint_voltage_limit: "推導出的通道電壓超出額定或已設定限制。",
  coupledFrequencyWaveform: "請在兩個通道選擇支援頻率耦合的波形。",
  coupledFrequencyRange: "請輸入型號支援範圍內的頻率。",
  coupledFrequencyOffsetRange: "請輸入型號頻率上限正負範圍內的差值。",
  coupledVoltageRange: "請輸入 0.001–20 Vpp，偏移絕對值加上振幅的一半不可超過 10 V。",
  historySummary: "結果摘要", historyCleanupFailed: "清理失敗，請確認裝置狀態。",
  readTopologyRequired: "請先讀取雙通道狀態，確認必要的通道關係。",
  historyResources: "找到資源數", historyQueueLimit: "已達錯誤佇列讀取上限",
  historyQueueErrors: "發現儀器錯誤", historyQueueEmpty: "已確認錯誤佇列為空",
  reason_combine_dc: "DC 不可合併。",
  reason_coupled_voltage_dc: "所選 DC／非 DC 組合不支援此電壓耦合操作。",
});
// These are UI entry mappings, not a second model or policy registry.
const stage4Keys = new Set(["frequency-coupling", "voltage-coupling", "tracking", "combine",
  "group-output", "dual-channel-status", "phase-sync", "arbitrary-waveform", "arbitrary-memory", "native-sequence"]);
const stage4Actions = new Set(["configure-frequency-coupling", "update-coupled-frequency",
  "configure-voltage-coupling", "update-coupled-voltage", "configure-tracking", "configure-tracked-waveform",
  "configure-combine", "phase-sync", "upload-arbitrary", "configure-arbitrary",
  "list-arbitrary-memory", "clear-arbitrary-memory", "configure-arbitrary-sequence"]);
const arbitraryActions = new Set(["upload-arbitrary", "configure-arbitrary",
  "list-arbitrary-memory", "clear-arbitrary-memory", "configure-arbitrary-sequence"]);
const stage4BuiltinNames = ["CARDIAC", "EXP_RISE", "EXP_FALL", "GAUSSIAN", "HAVERSINE",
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
    editor: editor ?? (id === "workflows" ? "workflow" : stage4Keys.has(key) ? "stage4" : SettingsEditor.isEditor({key, category: id}) ? "settings" : undefined),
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
const groupLabels = {
  instrument: ["Instrument", "儀器資訊"], readback: ["Readback", "讀回"],
  modulation: ["Modulation", "調變"], signalAddition: ["Signal Addition", "訊號相加"],
};
Object.assign(en, {
  "theme": "Appearance",
  "unofficial": "Unofficial Tool",
  "supported": "Supported Devices",
  "liveResources": "Live Resource",
  "selectResource": "Select a resource",
  "waitingScan": "Waiting Scan",
  "scanToLoad": "Scan to load live resources",
  "noResources": "No resources found",
  "scanning": "Scanning…",
  "scanFailed": "Scan failed",
  "scanReady": "Scan complete",
  "notScanned": "Not scanned",
  "resourceHelp": "Press Enter to identify a typed resource; changing focus does not submit.",
  "modeHelp": "Choose Live, Simulate or Dry-run; only Live can access a physical instrument.",
  "expectedHelp": "The expected model does not establish physical identity.",
  "hardwareWrites": "Hardware writes",
  "writesLocked": "Locked",
  "writesAuthorized": "Authorized; Core policy applies",
  "identityUnconfirmed": "Identity unconfirmed",
  "identityConfirmed": "Identity confirmed; Core policy applies",
  "noResource": "Not selected",
  "supportStatus": "Support status",
  "supportedHelp": "Connection display only; this does not select a backend or authorize an operation.",
  "connection": "Connection",
  "operationScope": "Operation scope",
  "hideCommands": "Hide more commands",
  "results": "Job History",
  "command": "Command",
  "statusHeading": "Status",
  "modelHeading": "Model",
  "timeHeading": "Time",
  "toolState": "WebUI State",
  "workflowPurpose": "Review the selected workflow and run supported actions.",
  "settingsPurpose": "Edit and apply the selected settings; readback appears in the result below.",
  "readPurpose": "Read or inspect the selected instrument information.",
  "controlPurpose": "Explicitly execute the selected control when supported.",
  "supportLimits": "Live support depends on the model and connection shown.",
  "supportUnavailableBackend": "Not supported on this backend",
  "readbackValue": "Value"
});
Object.assign(zh, {
  "theme": "外觀",
  "unofficial": "非官方工具",
  "supported": "支援裝置",
  "liveResources": "即時資源",
  "selectResource": "選取資源",
  "waitingScan": "等待掃描",
  "scanToLoad": "掃描後載入即時資源",
  "noResources": "找不到資源",
  "scanning": "掃描中…",
  "scanFailed": "掃描失敗",
  "scanReady": "掃描完成",
  "notScanned": "尚未掃描",
  "resourceHelp": "輸入 VISA 資源後按 Enter 辨識；移開焦點不會送出。",
  "modeHelp": "選擇實機、模擬或預演；僅實機模式可存取儀器。",
  "expectedHelp": "預期型號不代表實機身分已確認。",
  "hardwareWrites": "硬體寫入",
  "writesLocked": "已鎖定",
  "writesAuthorized": "已授權；仍受 Core 政策限制",
  "identityUnconfirmed": "身分未確認",
  "identityConfirmed": "身分已確認；仍受 Core 政策限制",
  "noResource": "尚未選取",
  "supportStatus": "支援狀態",
  "supportedHelp": "僅顯示連線資訊；不會變更後端或授權操作。",
  "connection": "連線方式",
  "operationScope": "操作範圍",
  "hideCommands": "隱藏更多指令",
  "results": "工作紀錄",
  "command": "指令",
  "statusHeading": "狀態",
  "modelHeading": "型號",
  "timeHeading": "時間",
  "toolState": "WebUI 狀態",
  "workflowPurpose": "檢查所選工作流程，僅執行支援的操作。",
  "settingsPurpose": "編輯及套用所選設定；讀回結果呈現於工作區下方。",
  "readPurpose": "讀取或查看所選儀器資訊。",
  "controlPurpose": "在符合條件時明確執行所選控制。",
  "supportLimits": "實機支援依型號與所示連線方式而定。",
  "supportUnavailableBackend": "此後端不支援實機操作",
  "readbackValue": "數值"
});
Object.assign(en, {
  channelControls: "Live Data", "read-status": "Read live data", liveState: "Device State",
  commandsHeading: "Commands", selectCommand: "Select a command", checking: "Checking",
  hostError: "Connection error", currentReadback: "Current context readback", chooseReadback: "Select readback source",
  informationRead: "Read system information", noIdentifiedDevice: "No identified instrument",
  readbackUnavailable: "No confirmed readback", operationDetails: "Additional information is available in Result Detail."
});
Object.assign(zh, {
  channelControls: "即時資料", "read-status": "讀取即時資料", liveState: "裝置狀態",
  commandsHeading: "指令", selectCommand: "選取指令", checking: "檢查中",
  hostError: "連線異常", currentReadback: "目前執行環境讀回資料", chooseReadback: "選取讀回來源",
  informationRead: "讀取系統資訊", noIdentifiedDevice: "尚未辨識儀器",
  readbackUnavailable: "尚無已確認的讀回", operationDetails: "其他資訊請查看結果明細。"
});
Object.assign(en, {
  basicControls: "Basic Controls", waveformSetup: "Waveform Setup", operatingMode: "Operating Mode", advancedMode: "Operating Mode",
  modeType: "Type", continuous: "Continuous", modeModulation: "Modulation", modeBurst: "Burst",
  modeSweep: "Sweep", triggerControls: "Trigger control",
  busTriggerHelp: "Sends a software trigger to all channels waiting for BUS. Edited settings do not confirm the instrument trigger source or playback completion.",
  confirmReadOverwrite: "There are unapplied changes. Replace compatible fields with the settings just read?",
  readEditsRetained: "Read completed. Unapplied edits retained.",
});
Object.assign(zh, {
  basicControls: "基本控制", waveformSetup: "波形設定", operatingMode: "運作模式", advancedMode: "運作模式",
  modeType: "類型", continuous: "連續", modeModulation: "調變", modeBurst: "突發",
  modeSweep: "掃頻", triggerControls: "觸發控制", busTrigger: "軟體觸發（Bus）",
  busTriggerHelp: "向所有已準備好且使用 BUS 的通道發送軟體觸發。表單編輯值不代表儀器目前的觸發來源，也不代表播放完成。",
  confirmReadOverwrite: "目前有尚未套用的修改。是否以本次讀取的設定覆蓋相容欄位？",
  readEditsRetained: "讀取完成，已保留尚未套用的修改。",
});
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
let stage4Switches = [];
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
const workspacePurposes = {
  "information": [
    "Read system information for the selected simulated or identified live instrument.",
    "讀取所選模擬儀器或已辨識實機的系統資訊。"
  ],
  "status": [
    "Read waveform and output status for the selected channel.",
    "讀取所選通道的波形及輸出狀態。"
  ],
  "readback-advanced": [
    "Read active modulation, burst or sweep parameters.",
    "讀取目前調變、突發或掃頻參數。"
  ],
  "diagnostics": [
    "Explicitly drain a bounded number of instrument errors.",
    "明確讀取並消耗指定上限的儀器錯誤佇列。"
  ],
  "sine": [
    "Configure sinusoidal frequency, amplitude, offset and phase.",
    "設定正弦波的頻率、振幅、偏移及相位。"
  ],
  "square": [
    "Configure square-wave frequency and duty cycle.",
    "設定方波頻率及占空比。"
  ],
  "ramp": [
    "Configure ramp frequency and symmetry.",
    "設定斜坡波頻率及對稱性。"
  ],
  "triangle": [
    "Configure a triangular waveform.",
    "設定三角波。"
  ],
  "pulse": [
    "Configure pulse width, repetition and edge timing.",
    "設定脈衝寬度、重複頻率及邊緣時間。"
  ],
  "dc": [
    "Configure constant DC output voltage.",
    "設定固定直流輸出電壓。"
  ],
  "noise": [
    "Configure noise bandwidth and voltage.",
    "設定雜訊頻寬與電壓。"
  ],
  "prbs": [
    "Configure pseudo-random pattern and bit rate.",
    "設定偽隨機二元序列樣式及位元率。"
  ],
  "am": [
    "Vary carrier amplitude using amplitude modulation.",
    "使用振幅調變改變載波振幅。"
  ],
  "fm": [
    "Vary carrier frequency using frequency modulation.",
    "使用頻率調變改變載波頻率。"
  ],
  "pm": [
    "Vary carrier phase using phase modulation.",
    "使用相位調變改變載波相位。"
  ],
  "fsk": [
    "Switch between carrier and hop frequencies.",
    "在載波與跳頻頻率間切換。"
  ],
  "bpsk": [
    "Configure binary phase-shift keying.",
    "設定二元相位移鍵控。"
  ],
  "pwm": [
    "Vary pulse width using pulse-width modulation.",
    "使用脈寬調變改變脈衝寬度。"
  ],
  "sum": [
    "Add an applicable secondary signal to the carrier.",
    "將適用次要訊號與載波相加。"
  ],
  "counted": [
    "Configure a counted burst and its trigger timing.",
    "設定計數突發及觸發時序。"
  ],
  "gated": [
    "Configure a burst controlled by an external gate.",
    "設定由外部閘控訊號控制的突發。"
  ],
  "frequency-sweep": [
    "Sweep from start to stop frequency using the selected spacing and timing.",
    "依選取的間隔與時序從起始頻率掃至終止頻率。"
  ],
  "list-sweep": [
    "Configure an ordered frequency list and dwell.",
    "設定有序頻率清單及停留時間。"
  ],
  "output": [
    "Explicitly turn the selected channel output on or off.",
    "明確開啟或關閉所選通道輸出。"
  ],
  "output-setup": [
    "Adjust output conditions independently without reconfiguring the waveform.",
    "獨立調整通道的輸出條件與限制，不必重新設定波形。"
  ],
  "trigger": [
    "Send an explicit bus trigger; playback completion is not implied.",
    "明確發送匯流排觸發；不代表播放已完成。"
  ],
  "sync-output": [
    "Inspect or configure Sync settings and explicitly control its output.",
    "查看或設定同步訊號參數並明確控制輸出。"
  ],
  "phase-sync": [
    "Synchronize applicable phases without measuring physical alignment.",
    "同步適用相位，不代表實際相位已量測對齊。"
  ],
  "arbitrary-waveform": [
    "Inspect or upload a waveform file and configure playback separately.",
    "檢查或上傳波形檔，再獨立設定播放。"
  ],
  "arbitrary-memory": [
    "Read the memory catalog or explicitly clear arbitrary memory.",
    "讀取記憶體目錄或明確清除任意波形記憶體。"
  ],
  "native-sequence": [
    "Edit and apply an ordered native arbitrary sequence.",
    "編輯並套用有序的儀器原生任意波形序列。"
  ],
  "frequency-coupling": [
    "Configure the relationship between the two channel frequencies.",
    "設定兩通道頻率的耦合關係。"
  ],
  "voltage-coupling": [
    "Configure the relationship between the two channel voltages.",
    "設定兩通道電壓的耦合關係。"
  ],
  "tracking": [
    "Configure channel tracking or the tracked waveform.",
    "設定通道追蹤或受追蹤波形。"
  ],
  "combine": [
    "Configure applicable channel signal combination.",
    "設定適用的通道訊號合併。"
  ],
  "group-output": [
    "Explicitly control both outputs; simultaneous switching is not guaranteed.",
    "明確控制兩通道輸出；不保證同時切換。"
  ],
  "dual-channel-status": [
    "Read channel relationships and both channel states.",
    "讀取通道關係及兩通道狀態。"
  ],
  "quick-output-preset": [
    "Configure a fixed waveform preset while leaving output OFF.",
    "設定固定波形預設並保持輸出 OFF。"
  ],
  "timed-output": [
    "Review a waveform, enable it for a duration, then turn output OFF.",
    "檢查波形、啟用指定時間後關閉輸出。"
  ],
  "output-cycle": [
    "Cycle the current waveform output ON and OFF, including final OFF dwell.",
    "循環開啟及關閉目前波形輸出，包含最後 OFF 停留。"
  ],
  "amplitude-ramp": [
    "Step amplitude while output is ON, with OFF cleanup.",
    "輸出 ON 時逐步變更振幅，並在完成後關閉輸出。"
  ],
  "frequency-step": [
    "Review a single native frequency list, final dwell and OFF cleanup.",
    "檢查單次原生頻率清單、最後停留及 OFF 清理。"
  ],
  "waveform-sequence": [
    "Review ordered waveform-duration steps and output intent.",
    "檢查有序波形與持續時間步驟及輸出意圖。"
  ],
  "software-sequence": [
    "Review ordered software steps, loops, affected channels and cleanup.",
    "檢查有序軟體步驟、循環、受影響通道及清理。"
  ]
};
let draftKey;
let editorDraft;
let editorCarrier;
const editorCarriers = new Map();
let editorControls = [];
let editorTriggerButton = null;
let editorListButtons = [];
let stage4Draft = null;
let stage4Controls = [];
let stage4Buttons = [];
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
  return (language === "zh-TW" ? zh : en)[key] ?? key;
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
  if (action === "output" && (job.variant === "all" || job.channel === "all")) return s4("Group output","群組輸出");
  if (Object.hasOwn(labels,action)) return s4(...labels[action]);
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
  if (direct) return action.startsWith("configure-") ? s4("Configure ","設定")+localized(direct) : localized(direct);
  const entry = commandEntries.find(item => item.actions[0] === action && item.actions.length === 1);
  return entry ? localized(entry) : action;
}
function jobChannelLabel(job) {
  const affected = (job.affected_channels ?? []).filter(ch=>Number.isInteger(ch)&&ch>0);
  const all = [...new Set(affected)].map(ch=>"CH"+ch).join(" / ");
  if (Number.isInteger(job.channel) && job.channel > 0) {
    const selected = "CH"+job.channel;
    return affected.some(ch=>ch!==job.channel) ? selected+" · "+s4("Affected: ","影響：")+all : selected;
  }
  return all || (job.variant==="all" || job.channel==="all" ? s4("All channels","全部通道") : null);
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
      const phase={preflight:s4("Preflight","前置檢查"),execution:s4("Execution","執行"),cleanup:s4("Cleanup","清理")}[progress.phase]??progress.phase;
      const checkpoint={started:s4("Started","開始"),completed:s4("Completed","完成")}[progress.checkpoint]??progress.checkpoint;
      parts.push(s4("Phase","階段")+": "+phase, checkpoint);
      if (progress.current_loop != null) parts.push(s4("Loop","循環")+" "+progress.current_loop);
      if (progress.current_step != null) parts.push(s4("Step","步驟")+" "+progress.current_step);
      if (progress.current_action != null) parts.push(historyLabel(progress.current_action));
      parts.push(progress.completed_step_executions+" / "+progress.execution_units+" "+s4("execution units","執行單位"));
    } else parts.push(s4("Waiting for Core checkpoint","等待 Core 檢查點"));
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
  return language === "zh-TW" ? (entry.titleZh ?? entry.translated) : (entry.title ?? entry.label);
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
  const stage4 = group || stage4Actions.has(action);
  if (stage4) {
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
      || (stage4 && action !== "list-arbitrary-memory" && !(group && !enabled))
      || (["output", "sync-output"].includes(action) && enabled);
    if (write && !context.authorized) return "live_write_not_authorized";
  }
  if (context.mode === "dry-run" && !stage4 && !editorConfigureActions.has(action) && action !== "dual-channel-status") return "unsupportedMode";
  if (action === "dual-channel-status" && model.capabilities.channel_count !== 2) return "unsupportedModel";
  return "";
}

// Static draft limits apply in planning too. Use published model metadata for
// frequency and the joint voltage plan's load-independent absolute envelope.
function coupledDraftReason(action, args) {
  const range = currentModel()?.settings_metadata?.limits?.frequency_hz;
  const maximum = range?.[1];
  if (action === "update-coupled-frequency" &&
      (!s4Finite(args.frequency_hz) || args.frequency_hz < (range?.[0] ?? 1e-6)
       || (s4Finite(maximum) && args.frequency_hz > maximum))) return "coupledFrequencyRange";
  if (action === "configure-frequency-coupling" && args.state === "on" && args.mode === "offset" &&
      (!s4Finite(args.offset_hz) || (s4Finite(maximum) && Math.abs(args.offset_hz) > maximum)))
    return "coupledFrequencyOffsetRange";
  if (action === "update-coupled-voltage" &&
      (!s4Finite(args.amplitude_vpp) || args.amplitude_vpp < .001 || args.amplitude_vpp > 20
       || !s4Finite(args.offset_v) || Math.abs(args.offset_v) + args.amplitude_vpp / 2 > 10))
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
    || (stage4Actions.has(step.action) && !arbitraryActions.has(step.action))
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
  const joint = group || (stage4Actions.has(action) && !arbitraryActions.has(action));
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
        const names = catalog ? s4CatalogNames(catalog) : [];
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
  if (s4Name(newName) && s4CatalogNames(observed(args.channel+":catalog"))
      .some(name => s4BaseName(name).toLowerCase() === newName.toLowerCase())) return "arbitraryNameExists";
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
  const stateText=state==="mixed"?s4("Mixed","混合"):t(known?state:"unknown");
  const prefix=label()+": "+stateText;
  on.textContent=onLabel();off.textContent=offLabel();
  if(blockedOn)on.textContent+=" · "+on.title;
  on.setAttribute("aria-label",prefix+" — "+on.textContent);
  off.setAttribute("aria-label",prefix+" — "+off.textContent);
  if(direct)direct.textContent=prefix+" — "+direct.textContent;
  for(const button of [on,off,toggle])button.dataset.outputState=known?state:state==="mixed"?"mixed":"unknown";
  toggle.disabled=on.disabled&&off.disabled;
  toggle.hidden=!shown||Boolean(direct);
  toggle.textContent=prefix+" — "+s4("Select action","選擇操作");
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
    label:()=>s4("Sync","同步"),read:()=>{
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
  updateStage4Buttons();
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
  $("cancel").textContent = active && WorkflowEditor.actions.has(active.action) ? s4("Stop","停止") : t("cancel");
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
  if (active.affected_channels?.length === 2 && (stage4Actions.has(active.action) || active.variant === "all")) {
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
function displayModel(id) {
  if (!id) return "—";
  return models.find(item => item.model_id === id)?.display_name ?? s4("Unknown model","未知型號");
}
function displayTime(stamp) {
  if (!stamp) return "—";
  const date = new Date(stamp);
  return Number.isFinite(date.getTime()) ? date.toLocaleString(language === "zh-TW" ? "zh-TW" : "en-GB", {hour12:false}) : "—";
}
function engineeringValue(value, unit = "") {
  if (typeof value !== "number" || !Number.isFinite(value)) return displayValue(value,unit);
  const scales = {
    Hz:[[1e9,"GHz"],[1e6,"MHz"],[1e3,"kHz"],[1,"Hz"],[1e-3,"mHz"],[1e-6,"µHz"]],
    "Sa/s":[[1e9,"GSa/s"],[1e6,"MSa/s"],[1e3,"kSa/s"],[1,"Sa/s"]],
    bps:[[1e9,"Gbps"],[1e6,"Mbps"],[1e3,"kbps"],[1,"bps"]],
    s:[[1,"s"],[1e-3,"ms"],[1e-6,"µs"],[1e-9,"ns"]],
    V:[[1,"V"],[1e-3,"mV"],[1e-6,"µV"]],
    Vpp:[[1,"Vpp"],[1e-3,"mVpp"],[1e-6,"µVpp"]],
    Vrms:[[1,"Vrms"],[1e-3,"mVrms"],[1e-6,"µVrms"]]
  };
  const scale = value !== 0 && scales[unit]?.find(([factor]) => Math.abs(value) >= factor);
  return scale ? displayValue(SettingsEditor.scaleDecimal(value,scale[0],true),scale[1]) : displayValue(value,unit);
}
function waveformLabel(value) {
  const key = functionKeys[String(value ?? "").toUpperCase()];
  return key ? localized(commandByKey.get(key)) : value == null ? "—" : t("unknown");
}
function advancedLabel(value,settings) {
  if (String(value).toUpperCase() === "CW") return s4("Continuous","連續");
  if (String(value).toUpperCase() === "AM-DSSC") return "AM-DSSC";
  const key = advancedEntry({advanced_mode:value,settings});
  return key ? localized(commandByKey.get(key)) : value == null ? "—" : t("unknown");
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
      t("waveform") + ": " + waveformLabel(data?.function) + " · " + sourceLabel(basic, ch + ":basic"),
      t("advancedMode") + ": " + advancedLabel(mode,advanced?.data?.settings) + " · " + sourceLabel(advanced, ch + ":advanced"),
    ];
    if (sourceCurrent(advanced, ch + ":advanced") && advanced.data.settings?.trigger_source != null) {
      summary.push(operatorField("trigger_source") + ": " + operatorValue("trigger_source", advanced.data.settings.trigger_source));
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
        summary.push(operatorField("offset_v") + ": " + engineeringValue(data.offset_v, "V"));
      }
      summary.push(t("load") + ": " + loadLabel(data.load));
    } else {
      summary.push(t("frequency").replace(" (Hz)", "") + ": —", t("amplitude").replace(" (Vpp)", "") + ": —",
        operatorField("offset_v") + ": —", t("load") + ": —");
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
    const stateGroup=s4Node("div",null,"state-action-group");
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
    ? s4("Read failed","讀取失敗") + (retained ? " · " + t("stale") : "") : t(liveState);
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
  s4RefreshReadback();
  if (SettingsEditor.isEditor(commandByKey.get(selectedCommand)) && editorDraft) drawEditorPreview();
  else if (stage4Keys.has(selectedCommand)) {
    s4SequencePreview(); drawStage4Preview(commandByKey.get(selectedCommand));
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
      : s4("No live connection for selected backend","所選後端無支援的實機連線方式");
  const write = dirty ? s4("Locked: resource input not confirmed","已鎖定：資源輸入尚未確認")
    : trusted && live && context?.authorized ? t("writesAuthorized") : t("writesLocked");
  const scan = active?.action === "scan" && !terminal.has(active.status) ? "scanning" : scanResourcesLoaded
    ? discovered.length ? "scanReady" : "noResources" : scanJobId && history.get(scanJobId)?.status === "failed" ? "scanFailed" : "notScanned";
  $("device-mode-badge").dataset.mode = context?.mode ?? "";
  $("device-mode-badge").textContent = context ? t(context.mode) + (language === "zh-TW" && live ? " (Live)" : "") : "—";
  $("device-summary").textContent = context ? [
    t(context.mode),
    (dirty ? s4("Confirmed VISA resource","已確認的 VISA 資源") : t("resource")) + ": " + (live ? context.resource || t("noResource") : "—"),
    ...(dirty ? [s4("Edited resource not confirmed; press Enter to identify","編輯的資源尚未確認；按 Enter 辨識")] : []),
    t("scan") + ": " + t(scan),
    t("hardwareWrites") + ": " + write,
    ...(live ? [dirty ? s4("Previous selection: ","先前選取：")+identity : identity] : []),
    (dirty ? s4("Confirmed selection support","已確認選取的支援狀態") : t("supportStatus")) + ": " + support,
  ].join(" / ") : "—";
  $("write-state").textContent = write;
  $("detected-model-label").textContent = dirty ? s4("Detected model (previous selection)","偵測型號（先前選取）") : t("detectedModel");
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
  if (stage4Keys.has(entry.key) && entry.key !== "dual-channel-status") {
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
      if (action === "configure-combine") return ch === String(stage4Draft?.receiver ?? 1);
      if (action === "update-coupled-frequency" || action === "update-coupled-voltage")
        return ch === String(stage4Draft?.update_channel ?? 1);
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
  if (!job?.result) return null;
  if (WorkflowEditor.actions.has(job.action)) return job.result.status === "planned" ? "planned" : job.result.status === "completed" ? "executed" : null;
  if (job.result.executed === false) return "planned";
  if ((editorConfigureActions.has(job.action) || (stage4Actions.has(job.action)
      && !["list-arbitrary-memory", "phase-sync"].includes(job.action))
      || ["output", "sync-output"].includes(job.action))
      && job.result.executed === true) return "applied";
  if (job.action === "phase-sync" && job.result.executed === true) return "executed";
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

function valueLabel(key) {
  const sourceKey=key.match(/^([12]):(basic|advanced|waveform|output|catalog|output-evidence)$/);
  if (sourceKey) {
    const labels={basic:["Status","狀態"],advanced:["Operating mode","運作模式"],waveform:["Waveform","波形"],
      output:["Output settings","輸出設定"],catalog:["Memory catalog","記憶體目錄"],"output-evidence":["Output evidence","輸出證據"]};
    return "CH"+sourceKey[1]+" · "+s4(...labels[sourceKey[2]]);
  }
  const evidence = {output_state:["Output state","輸出狀態"],sync_state:["Sync state","同步狀態"],off_confirmed:["OFF confirmed","已確認 OFF"],cleanup:["Cleanup","清理"],required:["Required","必要"],attempted:["Attempted","已嘗試"],error:["Error","錯誤"],reason:["Reason","原因"],executed:["Executed","已執行"],model_id:["Model ID","型號 ID"],channel:["Channel","通道"],last_success_at:["Last successful read","最近成功讀取"],refresh:["Refresh","更新"]};
  const structured = {
    "state": ["State","狀態"], "data": ["Data","資料"], "source": ["Source","來源"],
    "mode": ["Mode","模式"], "count": ["Count","計數"], "sources": ["Sources","來源"],
    "attempted_at": ["Attempt time","嘗試時間"], "last_error": ["Last error","最近錯誤"],
    "error_code": ["Error code","錯誤代碼"], "has_errors": ["Has errors","存在錯誤"],
    "errors": ["Errors","錯誤"], "read_count": ["Read count","讀取筆數"],
    "max_reads": ["Maximum reads","讀取筆數上限"], "empty_confirmed": ["Empty confirmed","已確認清空"],
    "limit_reached": ["Limit reached","已達上限"], "error_queue": ["Error queue","錯誤佇列"],
    "action": ["Action","操作"], "arguments": ["Arguments","參數"], "variant": ["Variant","操作類型"],
    "complete": ["Complete","完整"], "cancelled": ["Cancelled","已取消"], "cleanup_failed": ["Cleanup failed","清理失敗"],
    "resource_count": ["Resources found","找到的資源數"], "step_count": ["Step count","步數"],
    "total_wait_seconds": ["Scheduled wait (s)","排程等待 (s)"], "channels": ["Channels","通道"],
    "writes": ["Writes","寫入"], "contains_trigger": ["Contains trigger","包含觸發"],
    "requested_output_state": ["Requested output state","要求的輸出狀態"],
    "confirmed_output_state": ["Confirmed output state","已確認輸出狀態"],
    "stage": ["Stage","階段"], "checkpoint": ["Checkpoint","檢查點"],
    "current_action": ["Current action","目前操作"], "current_loop": ["Current loop","目前循環"],
    "current_step": ["Current step","目前步驟"], "available_points": ["Available points","可用點數"],
    "free_points": ["Free points","剩餘點數"], "allocation_points": ["Allocated points","配置點數"],
    "catalog_truncated": ["Catalog truncated","目錄已截斷"], "known_segments": ["Known segments","已知波形片段"],
    "names": ["Names","名稱"], "settings": ["Settings","設定"], "verification": ["Verification","驗證"],
    "verified": ["Verified","已驗證"], "expected": ["Expected","預期"], "actual": ["Actual","實際"],
    "product_live_connections": ["Live connections", "實機支援連線"],
    "completed_step_executions": ["Completed executions", "已完成執行單位"],
    "execution_units": ["Execution units", "執行單位"],
    "registered_models": ["Registered models", "已註冊型號"],
    "channel_count": ["Channel count", "通道數"],
    "product_live": ["Live support", "實機支援"],
    "display_name": ["Display name", "顯示名稱"],
    "capabilities": ["Capabilities", "能力規格"],
    "settings_metadata": ["Settings metadata", "設定中繼資料"],
    "software_sequence_actions": ["Software sequence actions", "軟體序列操作"],
    "operations": ["Operations", "操作"],
    "limits": ["Limits", "限制"],
    "parameter_choices": ["Parameter choices", "參數選項"],
    "product_live_parameter_restrictions": ["Live parameter limits", "實機參數限制"],
    "modulation_sources": ["Modulation sources", "調變來源"],
    "configurable_by_channel": ["Configurable by channel", "依通道可設定"],
    "max_arbitrary_sample_rate_hz": ["Maximum arbitrary sample rate (Sa/s)", "任意波形最大取樣率 (Sa/s)"],
    "ramp_triangle_max_frequency_hz": ["Maximum ramp/triangle frequency (Hz)", "斜坡／三角波最高頻率 (Hz)"],
    "voltage_by_load": ["Voltage by load", "依負載的電壓"],
    "peak_limit_v": ["Peak limit (V)", "峰值限制 (V)"],
    "list_points": ["List points", "清單點數"],
    "application": ["Application", "應用程式"],
    "manifest": ["Manifest", "工具資訊"],
    "tool_id": ["Tool ID", "工具 ID"],
    "execution": ["Execution", "執行方式"],
    "transport": ["Transport", "連線方式"],
    "modes": ["Modes", "模式"],
    "detected_model": ["Detected model", "偵測型號"],
    "function": ["Function", "波形"],
    "advanced_mode": ["Operating mode", "運作模式"],
    "amplitude": ["Amplitude", "振幅"],
    "amplitude_unit": ["Amplitude unit", "振幅單位"],
    "channel_status": ["Channel status", "通道狀態"],
    "status": ["Status", "狀態"],
    "phase": ["Phase", "階段"],
    "steps": ["Steps", "步驟"],
    "step_index": ["Step index", "步驟索引"],
    "loop_count": ["Loop count", "循環次數"],
    "loop_index": ["Loop index", "循環索引"],
    "affected_channels": ["Affected channels", "受影響通道"],
    "enables_output": ["Enables output", "啟用輸出"],
    "confirm_output": ["Confirm output", "確認輸出"],
    "duration_s": ["Duration (s)", "持續時間 (s)"],
    "planned": ["Planned", "已規劃"],
    "commands": ["Commands", "指令"],
    "command": ["Command", "指令"],
    "warnings": ["Warnings", "警告"],
    "message": ["Message", "訊息"],
    "code": ["Code", "代碼"],
    "ok": ["Success", "成功"],
    "result": ["Result", "結果"],
    "results": ["Results", "結果"],
    "sample_count": ["Sample count", "樣本數"],
    "segments": ["Segments", "波形片段"],
    "name": ["Name", "名稱"],
    "frequency_coupling": ["Frequency coupling", "頻率耦合"],
    "voltage_coupling": ["Voltage coupling", "電壓耦合"],
    "tracking": ["Tracking", "追蹤"],
    "combine": ["Combine", "合併"],
  };
  const pair = Object.hasOwn(evidence,key) ? evidence[key] : Object.hasOwn(structured,key) ? structured[key] : null;
  if (pair) return pair[language === "zh-TW" ? 1 : 0];
  const label = SettingsEditor.label(key, language === "zh-TW");
  if (label !== key) {
    return label;
  }
  if (Object.hasOwn(en, key)) return t(key);
  return null;
}

// User-facing results describe the operation and relevant settings. Raw
// transport, plan commands and unrecognized metadata remain in Result Detail.
function voltageUnit(unit) {
  return ({VPP:"Vpp",VRMS:"Vrms",DBM:"dBm",V:"V"})[String(unit ?? "").toUpperCase()] ?? "";
}
function loadLabel(value) {
  if (typeof value === "number" || (typeof value === "string" && /^\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(value))) return displayValue(value,"Ω");
  if (["INF","INFINITY","HIGH-Z","HIGHZ","HIGH Z"].includes(String(value).toUpperCase())) return "High Z";
  return value == null ? "—" : t("unknown");
}
const presentationHidden = new Set(["backend","transport","resource","identity","job_id","context_revision",
  "model_id","application","manifest","registered_models","capabilities","settings_metadata","operations",
  "software_sequence_actions","product_live_connections","product_live","source_id","commands","command",
  "attempted_at","last_success_at","created_at","completed_at","amplitude_unit","executed","ok","complete",
  "required","attempted","read_count","max_reads","has_errors","empty_confirmed","limit_reached","canonical_model_id","vendor_id","model"]);
const presentationGroups = new Set(["settings","parameters","arguments","data","result","results","refresh","sources",
  "verification","expected","actual","cleanup","channel_status","frequency_coupling","voltage_coupling","tracking",
  "combine","modulation","am","fm","pm","fsk","bpsk","pwm","sum","burst","sweep","list_sweep","error","error_queue","steps","plan","known_segments","segments","failed_step","channel_results","output_states"]);
const presentationLabels = {
  enabled:["Enabled","啟用"], verified:["Verified","已驗證"], readback_verified:["Readback verified","已確認讀回"],
  am:["AM","AM"], fm:["FM","FM"], pm:["PM","PM"], fsk:["FSK","FSK"], bpsk:["BPSK","BPSK"], pwm:["PWM","PWM"], sum:["Sum","訊號相加"],
  modulation:["Modulation","調變"], burst:["Burst","突發"], sweep:["Sweep","掃頻"], list_sweep:["List sweep","清單掃頻"],
  sync_mode:["Sync mode","同步模式"], sequence_name:["Sequence name","序列名稱"], segment:["Segment","波形片段"],
  catalog_complete:["Catalog complete","目錄完整"], verified_output_state:["Verified output state","已確認輸出狀態"],
  verified_settings:["Verified settings","已驗證設定"], output_off_confirmed:["OFF confirmed","已確認 OFF"],
  output_state_confirmed:["Output state confirmed","已確認輸出狀態"], requested_state:["Requested state","要求狀態"],
  confirmed_state:["Confirmed state","已確認狀態"], result_count:["Results","結果數"], completed_steps:["Completed steps","完成步數"],
  points:["Points","點數"], samples:["Samples","樣本"], channel_results:["Channel results","通道結果"],
  loop:["Loop","循環"], step:["Step","步驟"], completed_loops:["Completed loops","已完成循環"],
  output_states:["Channel output states","通道輸出狀態"], error_codes:["Error codes","錯誤代碼"],
  phase_settings_preserved:["Phase settings preserved","已保留相位設定"], builtin_loaded:["Built-in waveform loaded","已載入內建波形"],
  empty_confirmed:["Queue confirmed empty","已確認佇列清空"], limit_reached:["Read limit reached","已達讀取上限"],
  results_truncated:["Results truncated","結果已截斷"],
  carrier:["Carrier","載波"], waveform:["Waveform","波形"], waveform_name:["Waveform name","波形名稱"],
  burst_mode:["Burst mode","突發模式"], gate_polarity:["Gate polarity","閘控極性"],
  internal_function:["Internal waveform","內部波形"], internal_frequency_hz:["Internal frequency","內部頻率"],
  phase_unit:["Instrument phase unit","儀器相位單位"], coupling_mode:["Coupling mode","耦合模式"],
  channel_count:["Channels","通道數"], ratio:["Ratio","比例"],
  offset_hz:["Frequency offset","頻率偏移"], reference_channel:["Reference channel","參考通道"],
  receiver:["Receiver channel","接收通道"], combine_source:["Combine source","合併來源"],
  free_points:["Free points","剩餘點數"], point_count:["Points","點數"], segment_count:["Segments","片段數"],
  attempted_channels:["OFF attempted","已嘗試關閉輸出"], confirmed_off_channels:["Confirmed OFF","已確認關閉輸出"],
  off_confirmed_channels:["Confirmed OFF","已確認關閉輸出"], failed_channels:["Unconfirmed channels","未確認通道"],
  failed_step:["Failed step","失敗步驟"], failures:["Failures","失敗項目"], repeat_count:["Repeat count","重複次數"],
  repeat:["Repeat","重複"], cycles:["Cycles","週期數"], count_bits:["Bits","位元數"],
  elapsed_seconds:["Elapsed time","經過時間"], seconds:["Duration","持續時間"], total_steps:["Total steps","總步數"],
  output_state:["Output state","輸出狀態"], state:["State","狀態"], name:["Name","名稱"],
  status:["Status","狀態"], warnings:["Warnings","警告"], code:["Error code","錯誤代碼"],
  refresh:["Readback refresh","更新讀回"], error:["Error","錯誤"], cleanup:["Output cleanup","輸出清理"],
  steps:["Steps","步驟"], names:["Waveforms","波形名稱"], channels:["Channels","通道"],
  voltage_coupling:["Voltage coupling","電壓耦合"], frequency_coupling:["Frequency coupling","頻率耦合"]
};
// Result labels do not carry a fixed unit: the formatted value owns its unit.
function operatorField(key, owner = {}) {
  if (key === "internal_frequency_hz" && String(owner.internal_function).toUpperCase() === "PRBS")
    return s4("Internal bit rate","內部位元率");
  const label = Object.hasOwn(presentationLabels,key) ? s4(...presentationLabels[key]) : valueLabel(key);
  return label?.replace(/\s*\((?:Hz|Sa\/s|bps|Vpp|Vrms|V|s|Ω|°|%)\)$/, "") ?? null;
}
function operatorValue(key,value,owner = {}) {
  if (value == null) return "—";
  if (key === "function" || key === "waveform" || key === "carrier") return waveformLabel(value);
  if (key === "advanced_mode") return advancedLabel(value,owner.settings);
  if (key === "internal_function") {
    const shape = String(value).toUpperCase();
    if (["NRAMP","DOWNRAMP","UPRAMP"].includes(shape))
      return SettingsEditor.option(shape === "UPRAMP" ? "up-ramp" : "down-ramp",language === "zh-TW");
    return waveformLabel(value);
  }
  if (key === "amplitude_unit") return voltageUnit(value) || t("unknown");
  if (key === "phase_unit") return ({DEG:s4("Degrees","度"),RAD:s4("Radians","弧度")})[String(value).toUpperCase()] ?? t("unknown");
  if (key === "count" && value === "infinite") return s4("Infinite","無限");
  if (key === "sync_mode" && value === "marker") return s4("Marker","標記");
  if (key === "load" || key === "load_ohm") return loadLabel(value);
  if (key === "amplitude") return engineeringValue(value,voltageUnit(owner.amplitude_unit));
  if (key === "amplitude_vpp") return engineeringValue(value,"Vpp");
  if (key === "channel" || key.endsWith("_channel")) return Number.isInteger(value) ? "CH"+value : value === "all" ? s4("All channels","全部通道") : t("unknown");
  if (key === "output_state" || key === "sync_state" || key.endsWith("_output_state")) return ["on","off"].includes(value) ? t(value) : t("unknown");
  if (typeof value === "boolean") {
    if (key.endsWith("_enabled") || key === "enabled") return SettingsEditor.option(String(value),language === "zh-TW");
    return s4(value ? "Yes" : "No",value ? "是" : "否");
  }
  if (typeof value === "number") {
    const unit = key === "internal_frequency_hz" && String(owner.internal_function).toUpperCase() === "PRBS" ? "bps"
      : key === "sample_rate_hz" ? "Sa/s" : key.endsWith("_hz") ? "Hz" : key.endsWith("_bps") ? "bps"
      : key.endsWith("_vpp") ? "Vpp" : key.endsWith("_v") || ["voltage_limit_low","voltage_limit_high"].includes(key) ? "V"
      : key.endsWith("_s") || key.endsWith("_seconds") || key === "seconds" ? "s" : key.endsWith("_deg") ? "°"
      : key.endsWith("_percent") ? "%" : "";
    return engineeringValue(value,unit);
  }
  if (typeof value !== "string") return "—";
  if (key === "code" || key === "error_code") return /^-?\d+$/.test(value) ? value : Object.hasOwn(en,value) ? t(value) : s4("See Result Detail","請查看結果明細");
  if (["name","waveform_name","sequence_name","segment","pattern"].includes(key)) return value;
  if (key === "action" || key === "current_action") {
    const label=historyLabel(value);
    return label === value && !Object.hasOwn(en,value) ? s4("See Result Detail","請查看結果明細") : label;
  }
  const normalized=value.toLowerCase();
  // Result enum labels must not reuse input captions such as Offset (V).
  if (normalized === "offset") return s4("Offset","偏移");
  if (Object.hasOwn(en,value)) return t(value);
  const option=SettingsEditor.option(normalized,language === "zh-TW");
  if (option !== normalized) return option;
  if (["ch1","ch2"].includes(normalized)) return normalized.toUpperCase();
  const known={on:["ON","開啟"],off:["OFF","關閉"],none:["None","無"],ratio:["Ratio","比例"],offset:["Offset","偏移"],
    inv:["Inverted","反相"],highz:["High Z","High Z"],vpp:["Vpp","Vpp"],vrms:["Vrms","Vrms"],dbm:["dBm","dBm"],invert:["Inverted","反相"],
    available:["Available","可用"],stale:["Stale","已過期"],error:["Error","錯誤"],completed:["Completed","已完成"],
    planned:["Planned","已規劃"],cw:["Continuous","連續"],counted:["Counted burst","計數突發"],gated:["Gated burst","閘控突發"]};
  return Object.hasOwn(known,normalized) ? s4(...known[normalized]) : s4("See Result Detail","請查看結果明細");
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
  const waveform = waveformEntry(data) ?? functionKeys[String(data?.carrier ?? "").toUpperCase()];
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
      ? s4("Trigger plan prepared; no trigger was sent.","已建立觸發計畫，未送出觸發。")
      : s4("Bus trigger sent. This does not confirm playback completion.","匯流排觸發已送出；不代表波形播放已完成。"));
    return {root};
  }
  if (job?.action === "read-errors") {
    const errors=Array.isArray(value.errors)?value.errors:null;
    resultMessage(root,errors === null ? s4("Error queue read completed.","錯誤佇列讀取完成。")
      : errors.length ? s4("Instrument errors found.","偵測到儀器錯誤。")
      : value.empty_confirmed === true ? s4("No instrument errors found.","未偵測到儀器錯誤。")
      : s4("No errors returned; queue not confirmed empty.","未讀到錯誤，但尚未確認佇列清空。"));
    if(errors) resultLine(root,s4("Error count","錯誤數量"),String(errors.length));
    if(value.empty_confirmed != null) resultLine(root,s4("Error queue","錯誤佇列"),value.empty_confirmed ? s4("Confirmed empty","已確認清空") : s4("Not confirmed empty","尚未確認清空"));
    if(value.limit_reached === true) resultMessage(root,s4("Read limit reached. More errors may remain.","已達讀取上限，可能仍有其他錯誤。"),"error");
    for(const [index,error] of (errors??[]).slice(0,100).entries()) resultLine(root,s4("Error code ","錯誤代碼 ")+(index+1),typeof error?.code === "number"?String(error.code):s4("See Result Detail","請查看結果明細"));
    return {root};
  }
  if(job?.action === "identify") {
    resultMessage(root,s4("Instrument identification completed.","儀器辨識完成。"));
    if (value.refresh?.ok===false) resultMessage(root,t("refreshFailed"),"error");
    return {root};
  } else if(job && WorkflowEditor.actions.has(job.action)) {
    resultMessage(root,job.mode === "dry-run" || value.status === "planned"
      ? s4("Workflow plan prepared; no instrument operation was executed.","已建立工作流程計畫，未執行儀器操作。")
      : s4("Workflow result","工作流程結果"));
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
      const label=operatorField(key,data);
      if(key==="refresh" || key==="sources") {
        const sources=key==="refresh"?val?.sources:val;
        if(key==="refresh" && val?.ok===false) resultMessage(root,t("refreshFailed"),"error");
        if(sources && typeof sources==="object") for(const [source,record] of Object.entries(sources)) {
          const name=operatorField(source);
          if(!name) {omitted=true;continue;}
          if(record?.state) resultLine(root,name,operatorValue("state",record.state,record));
          if(record?.data && (!job || key==="sources")) {
            const basic = source.endsWith(":advanced") ? sources[source.replace(/:advanced$/, ":basic")] : undefined;
            const companion = record.state === "available" && basic?.state === "available" ? resultCarrier(basic.data) : undefined;
            visit(record.data,depth+1,name,companion);
          }
          if(record?.error) resultMessage(root,s4("Some status values could not be read.","部分狀態無法讀取。"),"error");
        }
        continue;
      }
      if(key==="error" && val && typeof val==="object") {
        resultMessage(root,typeof val.code==="string"&&Object.hasOwn(en,val.code)?t(val.code):s4("An operation error occurred. See Result Detail.","操作發生錯誤，請查看結果明細。"),"error");continue;
      }
      if(!label && !presentationGroups.has(key)) {omitted=true;continue;}
      let title=group ? group+" / "+(label??s4("Settings","設定")) : (label??s4("Settings","設定"));
      if(job?.mode==="dry-run" && ["output_state","sync_state","requested_output_state"].includes(key)) title=s4("Planned ","規劃")+title;
      const burstCount = key === "count" && (data.burst_mode === "counted" || countedBurst);
      const countUnit = currentCarrier === "prbs" ? "bits"
        : ["sine","square","ramp","triangle","pulse","arbitrary-waveform"].includes(currentCarrier) ? "cycles" : undefined;
      if(burstCount) title=(group?group+" / ":"")+(countUnit === "bits" ? s4("Bit count","位元數")
        : countUnit === "cycles" ? s4("Cycle count","週期數") : s4("Count","計數"));
      if(Array.isArray(val)) {
        if(!val.length) {if(key==="errors") resultLine(root,title,s4("None","無"));continue;}
        if(key==="frequencies_hz") {
          resultLine(root,title,val.length+" "+s4("points","點"));
          for(const [index,num] of val.slice(0,100).entries()) resultLine(root,String(index+1),engineeringValue(num,"Hz"));
        } else if(["channels","affected_channels","attempted_channels","confirmed_off_channels","off_confirmed_channels","failed_channels"].includes(key)) {
          resultLine(root,title,val.map(n=>Number.isInteger(n)?"CH"+n:t("unknown")).join(" / "));
        } else if(key==="names") resultLine(root,title,val.slice(0,100).filter(n=>typeof n==="string").join(", "));
        else if(key==="error_codes") resultLine(root,title,val.slice(0,100).map(n=>typeof n==="number"?String(n):t("unknown")).join(", "));
        else if(key==="errors") {
          resultMessage(root,s4("Errors occurred; review the affected channels and Result Detail.","發生錯誤；請確認受影響通道及結果明細。"),"error");
          for(const [index,item] of val.slice(0,100).entries()) if(item && typeof item==="object") visit(item,depth+1,title+" "+(index+1));
        }
        else if(key==="steps"||key==="segments"||key==="results") {
          resultLine(root,title,String(val.length));
          for(const [index,item] of val.slice(0,100).entries()) if(item && typeof item==="object") visit(item,depth+1,title+" "+(index+1));
        } else {omitted=true;}
        if(val.length>100) resultMessage(root,s4("Showing first 100 entries; see Result Detail for all.","顯示前 100 筆；完整資料請查看結果明細。"),"muted");
      } else if(val && typeof val==="object") {
        if(key==="output_states") for(const [channel,state] of Object.entries(val)) {if(/^\d+$/.test(channel))resultLine(root,"CH"+channel+" · "+s4("Output","輸出"),operatorValue("output_state",state,val));}
        else if(key==="channel_status" || key==="channel_results") for(const [channel,item] of Object.entries(val)) {if(/^\d+$/.test(channel))visit(item,depth+1,"CH"+channel);}
        else if(presentationGroups.has(key)) {
          const sameOperation = ["data","settings","parameters","arguments","result","burst"].includes(key);
          visit(val,depth+1,["data","settings","parameters","arguments","result"].includes(key)?group:title,
            sameOperation ? currentCarrier : undefined,key === "burst" && Object.hasOwn(val,"count"));
        } else omitted=true;
      } else if(label) resultLine(root,title,burstCount && val === "infinite"
        ? countUnit === "bits" ? s4("Infinite bits","無限位元") : countUnit === "cycles" ? s4("Infinite cycles","無限週期") : s4("Infinite","無限")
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
  return source === "sync" ? s4("Sync settings","同步設定")
    : source === "topology" ? s4("Dual channel status","雙通道狀態") : valueLabel(source) ?? source;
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
  for(const [block,label] of [[instrument,s4("Instrument","儀器資訊")],[connection,s4("Connection","連線資訊")]]) {
    const heading=document.createElement("h4"); heading.textContent=label; block.append(heading);
  }
  const trusted = initialized && !hostInvalid && !contextUncertain && !mutationUncertain;
  const live = context?.mode === "live";
  const identified = live ? trusted && Boolean(context?.detected_model) : Boolean(model);
  resultLine(instrument,live?s4("Detected model","偵測型號"):job?s4("Simulated model","模擬型號"):s4("Planning model","規劃型號"),identified?model?.display_name??t("noIdentifiedDevice"):t("noIdentifiedDevice"));
  resultLine(instrument,s4("Channels","通道數量"),displayValue(job?.result?.channel_count ?? (identified?model?.capabilities.channel_count:null)));
  resultLine(instrument,s4("Identity","辨識狀態"),context?.mode==="live"
    ? context.detected_model && !contextUncertain && !mutationUncertain ? t("identityConfirmed") : t("identityUnconfirmed")
    : t(context?.mode??"unknown"));
  resultLine(connection,t("mode"),t(context?.mode??"unknown"));
  if(context?.mode==="live") {
    resultLine(connection,t("resource"),context.resource||t("noResource"));
    resultLine(connection,t("backend"),context.backend==="@py"?"PyVISA-py":"System VISA");
    const transport=job?.result?.transport;
    resultLine(connection,t("connection"),({usb:"USB",tcpip:"TCPIP (LAN)"})[transport]??"—");
    if($("resource").value.trim()!==context.resource) resultMessage(connection,s4("Unconfirmed resource edit; shown information belongs to the previous selection.","資源編輯尚未確認；此資訊屬於先前選取的儀器。"),"muted");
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
  if (evidence.length) panel.append(s4Node("h4",t("currentReadback"),"workspace-evidence-heading"));
  for (const [key,record] of evidence) {
    const block = document.createElement("div"); block.className = "workspace-evidence";
    const heading = document.createElement("p"); heading.className = "muted";
    const availability = sourceLabel(record,key);
    heading.textContent = detailReadbackLabel(key) + " · " + t("readback") + " · " + availability
      + (record?.last_success_at ? " · " + t("lastRead") + ": " + displayTime(record.last_success_at) : "");
    block.append(heading);
    if (record?.error) resultMessage(block,t("readbackPartial"),"error");
    if (key.endsWith(":catalog") && entry?.category === "arbitrary") {
      if(entry.key!=="arbitrary-memory")s4CatalogView(block,Number(key.split(":")[0]),{summary:false});
    } else if (key === "topology" && entry?.key === "dual-channel-status") {
      s4DualStatus(block);
    } else if (record?.data) {
      const {channel,...data} = record.data;
      if (sharedBasic?.key === key && sharedBasic.fields.length) {
        const labels = sharedBasic.fields.filter(field => field !== "amplitude_unit")
          .map(field => operatorField(field,data)).filter(Boolean);
        for (const field of sharedBasic.fields) delete data[field];
        resultMessage(block,s4("Matching fields shown once under Waveform: ","相符欄位統一顯示於波形讀回：")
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
  $("latest-result-title").textContent=workflow?s4("Latest Result","最新結果"):t("latestResult");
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
  if(workflow)panel.append(s4Node("h4",t("latestResult"),"workspace-evidence-heading"));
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
    panel.append(s4Node("h4",s4("Bus Trigger (instrument-wide)","軟體觸發（全儀器）"),"workspace-evidence-heading"));
    panel.append(s4Node("p",[t(resultKind(trigger)),t(trigger.mode),displayModel(trigger.model_id),displayTime(trigger.completed_at)].join(" · "),"muted"));
    panel.append(s4Node("p",s4("Instrument-wide operation; playback completion is not confirmed.","全儀器操作；未確認播放完成。"),"muted"));
    panel.append(resultValues({...trigger.result,...(trigger.error?{error:trigger.error}:{})},trigger).root);
  }
  const missing = [...new Set([settingsId && !present?.result ? settingsId : null,
    triggerId && !trigger?.result ? triggerId : null].filter(Boolean))];
  if (!settingsId && !triggerId && !evidence.some(([,record])=>record)) panel.append(s4Node("p",t("noResult"),"muted"));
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
    const label = id === triggerId ? s4("Bus Trigger (instrument-wide)","軟體觸發（全儀器）")
      : triggerId ? s4("Settings result","設定結果") : "";
    panel.append(s4Node("p",[label,batch.failed.has(id) ? t("latestUnavailable") : "—"].filter(Boolean).join(" · "),"muted"));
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
function s4(enText, zhText) { return language === "zh-TW" ? zhText : enText; }
function s4Name(value) { return typeof value === "string" && /^[A-Za-z][A-Za-z0-9_]{0,11}$/.test(value); }
function s4Finite(value) { return typeof value === "number" && Number.isFinite(value); }
function s4Channel() { return Number($("channel").value || 1); }
function s4BaseName(value) { return String(value).split(/[:/\\\\]/).at(-1).replace(/\.(arb|barb|seq)$/i, ""); }
function s4Catalog(channel = s4Channel()) {
  const key = channel + ":catalog", record = context?.readback?.[key];
  return sourceCurrent(record,key) ? record.data : null;
}
function s4CatalogNames(catalog) {
  // Keep the bounded Core list honest; verified uploads outside a truncated
  // list are separately identified by the host's current sample provenance.
  const names = catalog?.names ?? [];
  const listed = new Set(names);
  // Preserve raw multiplicity: Core rejects even identical repeated entries.
  // Only suppress overlap between the list and supplemental upload evidence.
  return [...names, ...(catalog?.catalog_truncated
    ? Object.keys(catalog.known_segments ?? {}).filter(name => !listed.has(name)) : [])];
}
function s4Match(catalog, name, waveOnly = true) {
  if (!s4Name(name)) return null;
  const matches = s4CatalogNames(catalog).filter(value => s4BaseName(value).toLowerCase() === name.toLowerCase()
    && (!waveOnly || !/\.seq$/i.test(value)));
  return matches.length === 1 ? matches[0] : null;
}
function s4Segment(catalog, name) {
  const match = s4Match(catalog,name);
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
      && !record.data.catalog_truncated && !s4Match(record.data, upload.name);
    if (invalidated || missing) draft.uploaded = null;
  }
}
function s4Playback(name = "WAVE_A") {
  return {name, sample_rate_hz: 1e6, amplitude_vpp: .1, offset_v: 0, load: "50"};
}
function s4ReadbackOnly(entry) {
  return ["dual-channel-status","group-output","phase-sync"].includes(entry.key);
}
function s4Defaults(entry) {
  return {
    mode: "ratio", ratio: 1, offset_hz: 0, reference_channel: 1, update_channel: 1, frequency_hz: 1000,
    amplitude_vpp: .1, offset_v: 0, receiver: 1, combine: "none", tracking: "on",
    source: "csv", playback: s4Playback(), builtin: "EXP_RISE", memory: "",
    file:null,uploaded:null,confirmClear:false,clearExpanded:false,previewOperation:entry.key==="voltage-coupling"?"update":"enable",
    document: {version: 1, ...s4Playback("TEST_SEQ"), trigger_source: "bus",
      steps: [{waveform: "", play_control: "once"}]}, expanded: new Set(),
    preview: {source: s4ReadbackOnly(entry) ? "readback" : "draft",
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

function s4Draft(entry) {
  const key = "stage4:" + JSON.stringify(draftScope(entry));
  let value = drafts.get(key);
  if (!value) value = s4Defaults(entry);
  if (context) {
    rememberDraft(key,value);
  }
  return value;
}
function s4Node(tag, text, cls = "") {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function s4Section(panel, title) {
  const part = s4Node("div", null, "stage4-section");
  part.append(s4Node("h3", title));
  const fields = s4Node("div", null, "fields"); part.append(fields);
  panel.append(part); return {part, fields};
}
function s4Note(parent, enText, zhText) {
  const note = s4Node("p", s4(enText,zhText), "muted"); parent.append(note); return note;
}
function s4Field(parent, owner, key, title, options = {}) {
  const {choices, numeric, units, rebuild = false, dynamicChoices = false, id = "stage4-" + key, min, max, step} = options;
  const label = s4Node("label");
  title = SettingsEditor.fixedLabel(title,units);
  label.append(s4Node("span",title));
  const control = s4Node(choices ? "select" : "input");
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
    if(selectedCommand==="tracking" && stage4Draft?.preview.source==="draft" &&
        stage4Draft.previewOperation==="enable" && ["reference_channel","tracking"].includes(key) &&
        ["on","inv"].includes(trackingModeFromReadbacks([1,2].map(ch =>
          context?.readback?.topology?.data?.channel_status?.[ch]?.tracking))))
      stage4Draft.previewOperationExplicit=true;
    owner[key] = choices ? (dynamicChoices ? control.value
      : choices.find(([v]) => String(v) === control.value)?.[0])
      : numeric ? control.value === "" ? "" : SettingsEditor.scaleDecimal(control.value,factor) : control.value;
    if (rebuild) { renderWorkspace(); updateButtons(); focusVisible(id); }
    else { updateStage4Buttons(); s4SequencePreview(); drawStage4Preview(commandByKey.get(selectedCommand)); renderLatest(); }
  });
  label.append(control);
  const guidance = editorFieldHelp({key,units,type:numeric ? "number" : undefined,
    range:numeric && (min != null || max != null) ? [min ?? -Infinity,max ?? Infinity] : undefined});
  if (guidance.trim()) {
    const help = s4Node("small",guidance.trim(),"field-help");
    help.id = "help-" + id; control.setAttribute("aria-label",title); control.setAttribute("aria-describedby",help.id); label.append(help);
  }
  stage4Controls.push(control); parent.append(label); return control;
}
function s4Button(parent, label, action, args, valid = () => true, cls = "secondary", handler = null) {
  const button = makeButton(label, () => {
    if (button.disabled || lockReason() || entryReason(commandByKey.get(selectedCommand)) || !valid()
        || (action && operationPrecondition(action,args?.()))) return;
    if (handler) return handler();
    return submitCommand(action, args());
  },cls);
  button.id = "stage4-button-" + (action ?? "local") + "-" + stage4Buttons.length;
  stage4Buttons.push({button,action,args,valid,label});
  parent.append(button); return button;
}
function updateStage4Buttons() {
  const entry = commandByKey.get(selectedCommand);
  if (!stage4Keys.has(entry?.key)) return;
  const lock = lockReason() || entryReason(entry);
  for (const control of stage4Controls) control.disabled = Boolean(lock);
  $("stage4-previewOperation").disabled = $("preview-operation-fields").hidden || Boolean(lock);
  const guidance = [];
  for (const {button,action,args,valid,label} of stage4Buttons) {
    const a = args?.();
    const base = lock || (action ? actionReason(action,a?.channel ?? null,a?.enabled) : "");
    const reason = (action ? operationPrecondition(action,a) : "") || (!valid() ? "draftInvalid" : "");
    applyReason(button, base || reason);
    if (!base && reason && action) guidance.push(label + ": " + t(reason));
  }
  for(const item of stage4Switches)updateStateSwitch(item);
  $("stage4-reason").textContent = guidance.join(" · ");
  $("stage4-reason").hidden = !guidance.length;
}
function s4StateSwitch(parent,entry,onLabel,offLabel,action,onArgs,offArgs,valid,handler=null) {
  const group=s4Node("div",null,"state-action-group");
  const on=s4Button(group,onLabel,action,onArgs,valid,"primary",handler);
  const off=s4Button(group,offLabel,action,offArgs,()=>true,"danger");
  const read=()=>entryReason(entry)?"unknown":entry.key==="group-output"?groupOutputState():topologyState(entry.key.replace("-","_"));
  const item=newStateSwitch(group,"stage4-"+entry.key+"-toggle",on,off,()=>localized(entry),read);
  item.invalidOn=()=>!valid() || Boolean(operationPrecondition(action,onArgs()));
  stage4Switches.push(item);parent.append(group);
}
function s4Actions(part) {
  const row = s4Node("div",null,"row actions"); part.append(row); return row;
}
function s4HeaderActions() {
  const actions = $("workspace-extra-actions");
  actions.hidden = false;
  return actions;
}
function s4File(parent, labelText, kind, channel, complete, begin = null) {
  const label = s4Node("label");label.append(s4Node("span",labelText));
  if(kind==="sequence")label.className="native-json-picker";
  const input = s4Node("input"); input.type = "file";
  if(kind==="sequence")input.className="sr-only";
  input.id = "stage4-file-" + kind;
  input.accept = kind === "csv" ? ".csv,text/csv" : ".json,application/json";
  const revision = context?.revision;
  input.addEventListener("change", async () => {
    const file = input.files?.[0];
    if (!file || context?.revision !== revision || channel !== s4Channel()
        || lockReason() || entryReason(commandByKey.get(selectedCommand))) return;
    const workspace = selectedCommand;
    const hadFocus = document.activeElement === input || document.activeElement === document.body;
    const sameWorkspace = () => context?.revision === revision && selectedCommand === workspace
      && channel === s4Channel();
    let redraw = false;
    // Allow choosing the same file again, including after a definite rejection.
    input.value = "";
    await perform(async () => {
      begin?.();
      redraw = Boolean(begin);
      updateStage4Buttons();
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
  const help=s4Node("small",kind==="csv"
    ? s4("Select a CSV of normalized waveform samples to inspect before upload.","選擇含正規化波形樣本的 CSV，上傳前先檢查。")
    : s4("Load sequence JSON into the local editor; no execution.","將序列 JSON 載入本地編輯器；不會執行。"),"field-help");
  help.id="help-"+input.id;input.setAttribute("aria-describedby",help.id);
  label.append(input,help); parent.append(label); stage4Controls.push(input);
}
function s4PlaybackFields(fields, doc, prefix, name = true) {
  if (name) s4Field(fields,doc,"name",s4("Name","名稱"),{id:prefix+"-name"});
  s4Field(fields,doc,"sample_rate_hz",s4("Sample rate","取樣率"),{numeric:true,id:prefix+"-sample-rate",
    units:[["Sa/s",1],["kSa/s",1e3],["MSa/s",1e6],["µSa/s",1e-6]],min:1e-6,
    max:currentModel()?.capabilities.max_arbitrary_sample_rate_hz});
  s4Field(fields,doc,"amplitude_vpp",s4("Amplitude (Vpp)","振幅 (Vpp)"),{numeric:true,id:prefix+"-amplitude"});
  s4Field(fields,doc,"offset_v",s4("Offset (V)","偏移 (V)"),{numeric:true,id:prefix+"-offset"});
  s4Field(fields,doc,"load",s4("Load","負載"),{choices:[["50","50 Ω"],["high-z","High Z"]],id:prefix+"-load"});
}
function s4PlaybackArgs(d,channel) {
  return {...d.playback,channel,name:d.source==="builtin"?d.builtin:d.source==="memory"?d.memory:d.playback.name,
    ...(d.source==="builtin"?{load_builtin:true}:{})};
}
function s4ValidSampleRate(rate) {
  const maximum = currentModel()?.capabilities.max_arbitrary_sample_rate_hz;
  return s4Finite(rate) && rate >= 1e-6 && (!s4Finite(maximum) || rate <= maximum);
}
function s4ValidPlayback(doc) {
  const envelope = currentModel()?.settings_metadata?.limits?.voltage_by_load?.[String(doc.load)];
  return s4Name(doc.name) && s4ValidSampleRate(doc.sample_rate_hz)
    && s4Finite(doc.amplitude_vpp) && doc.amplitude_vpp > 0 && s4Finite(doc.offset_v)
    && ["50","high-z"].includes(doc.load)
    && (!envelope || (doc.amplitude_vpp >= envelope.amplitude_vpp[0]
      && doc.amplitude_vpp <= envelope.amplitude_vpp[1]
      && Math.abs(doc.offset_v)+doc.amplitude_vpp/2 <= envelope.peak_limit_v + 1e-12));
}
function s4KnownSegmentNames(catalog) {
  const names = new Map();
  for (const item of s4CatalogNames(catalog)) {
    if (/\.seq$/i.test(item)) continue;
    const name = s4BaseName(item);
    if (!s4Name(name)) continue;
    const key = name.toLowerCase();
    names.set(key,names.has(key) ? null : name);
  }
  return [...names.values()].filter(Boolean);
}
function s4SegmentChoices(name, channel, names = s4KnownSegmentNames(s4Catalog(channel))) {
  const choices = [["",s4("Select segment","選擇波形")], ...names.map(n => [n,n])];
  // Preserve an edited/imported name even if its catalog is stale or it was
  // removed. An ambiguous name is not a confirmed waveform reference.
  if (name && !names.includes(name)) choices.push([name, name + (names.some(n=>n.toLowerCase()===name.toLowerCase())
    ? "" : " · " + s4("Not confirmed","未確認"))]);
  return choices;
}
function s4RefreshSegmentControl(control, name, channel, names) {
  const choices = s4SegmentChoices(name,channel,names);
  const options = Array.from(control.options ?? control.children);
  if (options.length !== choices.length || choices.some(([value,label],i) =>
    options[i]?.value !== value || options[i]?.label !== label)) {
    replaceOptions(control,choices,name);
  }
  if (control.value !== name) control.value = name;
}

let stage4MemoryControl = null;
let stage4SequenceControls = [];
let stage4CatalogPanel = null;
function s4RefreshReadback() {
  const entry = commandByKey.get(selectedCommand), d = stage4Draft;
  if (!d || !entry || entryReason(entry)) return;
  if(entry.key==="arbitrary-memory"&&stage4CatalogPanel){
    stage4CatalogPanel.replaceChildren();s4CatalogView(stage4CatalogPanel,s4Channel());
  }
  if (stage4MemoryControl && entry.key === "arbitrary-waveform" && d.source === "memory") {
    s4RefreshSegmentControl(stage4MemoryControl,d.memory,s4Channel());
  }
  if (entry.key === "phase-sync") s4PhaseReadback();
  if (entry.key === "native-sequence") {
    const channel = s4Channel(), catalog = s4Catalog(channel);
    const openRecords = stage4SequenceControls.filter(record => record.card.open);
    if (openRecords.length) {
      const names = s4KnownSegmentNames(catalog);
      for (const record of openRecords) s4NativeWaveControl(record,channel,catalog,names);
    }
  }
}

function s4CatalogView(panel, channel, {summary = true} = {}) {
  const record = context?.readback?.[channel+":catalog"];
  const catalog = s4Catalog(channel);
  const line = s4Node("p", "CH"+channel+" · "+t("readback")+" · "+sourceLabel(record,channel+":catalog")
    +(record?.last_success_at?" · "+t("lastRead")+": "+displayTime(record.last_success_at):""),"muted");
  if (summary) panel.append(line);
  if (context?.mode === "dry-run") s4Note(panel,"Memory references and capacity are not verified in Dry-run.",
    "僅規劃模式不會驗證記憶體參照及容量。");
  panel.append(s4Node("p",s4("Free points: ","可用點數：")+(catalog?.free_points ?? t("unknown"))));
  const data = record?.data;
  if (!data) return;
  if (data.catalog_truncated) s4Note(panel,"Catalog is truncated; the list is incomplete.","目錄已截斷，清單不完整。");
  const list = s4Node("div",null,"stage4-catalog");
  const table = s4Node("table",null,"stage4-table");
  const head = s4Node("tr");
  head.append(s4Node("th",s4("Name","名稱")),s4Node("th",s4("Type","類型"))); table.append(head);
  for (const name of s4CatalogNames(data)) {
    const outside = !(data.names ?? []).includes(name);
    const kind = outside ? s4("Waveform · Verified upload (outside catalog)","波形 · 已驗證上傳（截斷目錄外）")
      : /\.seq$/i.test(name) ? s4("Sequence","序列")
      : data.known_segments?.[name] || /\.(arb|barb)$/i.test(name) ? s4("Waveform","波形") : t("unknown");
    const row = s4Node("tr"); row.append(s4Node("td",name),s4Node("td",kind)); table.append(row);
  }
  list.append(table); panel.append(list);
}
function s4DualStatus(panel,unavailable=false) {
  const record = unavailable?undefined:context?.readback?.topology;
  const data = record?.data;
  const table = s4Node("table",null,"stage4-table");
  const head = s4Node("tr");
  head.append(s4Node("th",unavailable?t("unavailable"):sourceLabel(record,"topology")),s4Node("th","CH1"),s4Node("th","CH2")); table.append(head);
  for (const key of ["output_state","function","frequency_hz","amplitude_vpp","offset_v","phase_deg",
    "load","amplitude_unit","polarity","autorange_enabled","tracking","combine_source"]) {
    const row = s4Node("tr"); row.append(s4Node("th",operatorField(key)));
    for (const ch of [1,2]) {
      const state = data?.channel_status?.[ch];
      row.append(s4Node("td",operatorValue(key,state?.[key],state)));
    }
    table.append(row);
  }
  panel.append(table);
  if (unavailable) {
    panel.append(s4Node("p",t("frequencyCoupling")+": "+t("unavailable")));
    panel.append(s4Node("p",t("voltageCoupling")+": "+t("unavailable")));
  } else if (data) {
    panel.append(s4Node("p",t("frequencyCoupling")+": "+(data.frequency_coupling?.enabled
      ? frequencyCouplingValue(data.frequency_coupling)
      : data.frequency_coupling?.enabled === false ? t("off") : t("unknown"))+" · CH1 "+s4("basis","基準")));
    panel.append(s4Node("p",t("voltageCoupling")+": "+(typeof data.voltage_coupling === "boolean"
      ? t(data.voltage_coupling ? "on":"off") : t("unknown"))));
  }
}
function s4PhaseReadback() {
  const target=$("phase-readback");
  if (!target || selectedCommand!=="phase-sync") return;
  const count=currentModel()?.capabilities.channel_count ?? 0;
  const lines=[];
  for (let ch=1;ch<=count;ch++) {
    const key=ch+":waveform", record=context?.readback?.[key];
    const phase=sourceCurrent(record,key) ? record.data.settings?.phase_deg : null;
    lines.push(s4Node("p","CH"+ch+": "+(s4Finite(phase)?operatorValue("phase_deg",phase):t("unknown"))));
  }
  target.replaceChildren(...lines);
}
function s4ReadButtons(channel = null) {
  const row = $("workspace-read-actions");
  row.hidden = false;
  if (channel != null) {
    s4Button(row,s4("Read catalog","讀取目錄"),"list-arbitrary-memory",()=>({channel}));
  } else {
    for (const ch of [1,2]) s4Button(row,s4("Read CH"+ch+" settings","讀取 CH"+ch+" 設定"),
      "read-settings",()=>({channel:ch}));
    if (selectedCommand !== "dual-channel-status")
      s4Button(row,s4("Read dual-channel status","讀取雙通道狀態"),"dual-channel-status",()=>undefined);
  }
}
function s4NativeWaveControl(record, channel, catalog, names) {
  // Collapsed steps keep their document/summary but no catalog option list.
  // Materialize the selected step's field on expansion and release on close.
  if (!record.card.open) {
    if (record.control) {
      stage4Controls = stage4Controls.filter(control => control !== record.control);
      record.field.replaceChildren();
      record.control = null;
    }
    return;
  }
  // Preserve the existing manual input before the first confirmed catalog.
  // Once read, keep the same select during stale/empty transitions.
  const select = record.select || Boolean(catalog);
  if (record.control && record.select === select) {
    if (select) s4RefreshSegmentControl(record.control,record.step.waveform,channel,names);
    return;
  }
  const focused = document.activeElement === record.control;
  if (record.control) {
    stage4Controls = stage4Controls.filter(control => control !== record.control);
    record.field.replaceChildren();
  }
  record.select = select;
  record.control = s4Field(record.field,record.step,"waveform",
    select ? s4("Waveform","波形") : s4("Waveform name","波形名稱"),
    {id:record.id,...(select ? {choices:s4SegmentChoices(record.step.waveform,channel,names),dynamicChoices:true} : {})});
  record.control.disabled = Boolean(lockReason());
  if (focused && !record.control.disabled) record.control.focus?.({preventScroll:true});
}
function s4Native(panel,d,channel) {
  const doc = d.document;
  const {part,fields} = s4Section(panel,s4("Sequence playback","序列播放設定"));
  s4PlaybackFields(fields,doc,"stage4-sequence");
  s4Field(fields,doc,"trigger_source",s4("Trigger source","觸發來源"),
    {choices:[["bus","Bus"],["external",s4("External","外部")]],rebuild:true});
  if (doc.trigger_source === "external") {
    doc.trigger_slope ??= "positive";
    s4Field(fields,doc,"trigger_slope",s4("Trigger slope","觸發邊緣"),
      {choices:[["positive",s4("Positive","正緣")],["negative",s4("Negative","負緣")]]});
  } else {
    delete doc.trigger_slope;
    s4Button(s4Actions(part),t("busTrigger"),"trigger",()=>undefined,()=>true,"primary");
    s4Note(part,en.busTriggerHelp,zh.busTriggerHelp);
  }
  s4Note(part,"Native sequence; marker lowAtStart. Apply creates and selects it, output remains OFF.",
    "儀器原生序列；Marker 固定 lowAtStart。套用建立並選擇序列，輸出保持 OFF。");
  const editing=s4Node("div",null,"stage4-section sequence-editor");
  editing.append(s4Node("h3",s4("Sequence editor","序列編輯器")));panel.append(editing);
  const files=s4Actions(editing);
  s4File(files,s4("Load JSON","載入 JSON"),"sequence",channel,result=>{
    d.document = result.document; d.expanded = new Set();
  });
  const exportDoc = () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(doc,null,2)+"\n"],{type:"application/json"}));
    const a = document.createElement("a"); a.href=url; a.download=(s4Name(doc.name)?doc.name:"sequence")+".json";
    a.click(); setTimeout(()=>URL.revokeObjectURL(url),0);
  };
  s4Button(files,s4("Save JSON","儲存 JSON"),null,null,()=>s4ValidSequence(doc),"secondary",exportDoc);
  files.className += " editor-list-toolbar native-document-toolbar";
  const steps=s4Node("div",null,"stage4-panel");editing.append(steps);
  const rebuild = () => { renderWorkspace(); updateButtons(); };
  const catalog = s4Catalog(channel), names = d.expanded.size ? s4KnownSegmentNames(catalog) : [];
  for (const [i,step] of doc.steps.entries()) {
    const wrapper=s4Node("div",null,"stage4-step native-step-card");
    const header=s4Node("div",null,"native-step-header");
    const card = s4Node("details",null,"native-step-details"); card.id="stage4-step-"+i;
    card.open=d.expanded.has(i);
    const fields=s4Node("div",null,"fields native-step-fields");
    fields.id="stage4-step-fields-"+i;fields.hidden=!card.open;
    let record=null;
    card.addEventListener("toggle",()=>{
      // Ignore a delayed native toggle from an already replaced workspace.
      if ($("stage4-step-"+i)!==card) return;
      if(card.open)d.expanded.add(i);else d.expanded.delete(i);
      fields.hidden=!card.open;
      if(record) {
        const current=s4Catalog(channel);
        s4NativeWaveControl(record,channel,current,card.open?s4KnownSegmentNames(current):[]);
        updateStage4Buttons();
      }
    });
    const summary = s4Node("summary",s4NativeSummary(step,i));
    summary.id="stage4-step-summary-"+i;
    summary.setAttribute("aria-controls",fields.id);
    card.append(summary);header.append(card);
    if (context.mode === "simulate") {
      const field = s4Node("div"); fields.append(field);
      record = {card,field,step,id:"stage4-step-wave-"+i,select:false};
      stage4SequenceControls.push(record);
      s4NativeWaveControl(record,channel,catalog,names);
    } else s4Field(fields,step,"waveform",s4("Waveform name","波形名稱"),{id:"stage4-step-wave-"+i});
    s4Field(fields,step,"play_control",s4("Play control","播放控制"),{choices:[
      ["once",s4("Once","一次")],["repeat",s4("Repeat","重複")],
      ["onceWaitTrig",s4("Once, wait trigger","一次後等待觸發")],
      ["repeatTilTrig",s4("Repeat until trigger","重複直到觸發")]],id:"stage4-step-mode-"+i,rebuild:true});
    if (step.play_control === "repeat") {
      step.repeat_count ??= 2;
      s4Field(fields,step,"repeat_count",s4("Repeat count","重複次數"),
        {numeric:true,min:1,max:1000000,step:1,id:"stage4-step-repeat-"+i});
    } else delete step.repeat_count;
    const row=s4Actions(header);row.className+=" native-step-actions";
    const move = delta=>{ const next=i+delta; if(next<0||next>=doc.steps.length)return;
      [doc.steps[i],doc.steps[next]]=[doc.steps[next],doc.steps[i]];
      d.expanded=new Set([...d.expanded].map(index=>index===i?next:index===next?i:index));rebuild();
      focusVisible("stage4-step-summary-"+next);
    };
    s4Button(row,t("moveUp"),null,null,()=>i>0,"secondary",()=>move(-1));
    s4Button(row,t("moveDown"),null,null,()=>i<doc.steps.length-1,"secondary",()=>move(1));
    s4Button(row,s4("Duplicate step","複製步驟"),null,null,()=>doc.steps.length<512,"secondary",()=>{
      doc.steps.splice(i+1,0,{...step});
      d.expanded=new Set([...d.expanded].map(index=>index>i?index+1:index));d.expanded.add(i+1);rebuild();
      focusVisible("stage4-step-summary-"+(i+1));
    });
    s4Button(row,s4("Remove step","刪除步驟"),null,null,()=>doc.steps.length>1,"danger",()=>{
      doc.steps.splice(i,1);
      d.expanded=new Set([...d.expanded].filter(index=>index!==i).map(index=>index>i?index-1:index));rebuild();
      focusVisible("stage4-step-summary-"+Math.min(i,doc.steps.length-1));
    });
    // Keep title and actions in DOM/visual order; the disclosure controls
    // a full-width field panel without hiding the step actions.
    wrapper.append(header,fields);steps.append(wrapper);
  }
  s4Button(files,s4("Add step","新增步驟"),null,null,()=>doc.steps.length<512,"secondary",()=>{
    doc.steps.push({waveform:"",play_control:"once"});d.expanded.add(doc.steps.length-1);rebuild();
    focusVisible("stage4-step-summary-"+(doc.steps.length-1));
  });
  files.append(s4Node("span",doc.steps.length+" / 512","muted native-step-count"));
  const total=s4Node("p",null,"muted"); total.id="stage4-sequence-total";
  editing.append(total);
  s4SequencePreview();
  s4Button(s4HeaderActions(),context.mode==="dry-run"?t("run"):t("apply"),"configure-arbitrary-sequence",
    ()=>({channel,document:doc}),()=>s4ValidSequence(doc),"primary");
  s4Note(panel,"512 total steps per channel; remaining step capacity is not read back.",
    "每通道總容量 512 步，剩餘步數容量不提供讀回。");
}
function s4ValidSequenceStep(step) {
  return s4Name(step.waveform) && ["once","repeat","onceWaitTrig","repeatTilTrig"].includes(step.play_control)
    && (step.play_control!=="repeat" || Number.isInteger(step.repeat_count)&&step.repeat_count>=1&&step.repeat_count<=1000000);
}
function s4ValidSequence(doc) {
  return s4ValidPlayback(doc) && ["bus","external"].includes(doc.trigger_source)
    && Array.isArray(doc.steps) && doc.steps.length>=1 && doc.steps.length<=512
    && doc.steps.every(s4ValidSequenceStep);
}
function s4PlayControlLabel(step) {
  const labels={once:["Once","一次"],repeat:["Repeat","重複"],onceWaitTrig:["Once, wait trigger","一次後等待觸發"],
    repeatTilTrig:["Repeat until trigger","重複直到觸發"]};
  return labels[step.play_control]?s4(...labels[step.play_control]):t("unknown");
}
function s4NativeSummary(step,i) {
  return s4("Step ","步驟 ")+(i+1)+" · "+(step.waveform||"—")+" · "+s4PlayControlLabel(step)
    +(step.play_control==="repeat"?" × "+(step.repeat_count??"—"):"");
}
function s4SequencePreview() {
  if (selectedCommand !== "native-sequence" || !stage4Draft) return;
  const target=$("stage4-sequence-total"), doc=stage4Draft.document;
  if (!target || entryReason(commandByKey.get(selectedCommand))) return;
  const valid=s4ValidSequence(doc), catalog=s4Catalog(), counts=new Map();
  // The entire draft must be valid for Apply and a total estimate, but an
  // incomplete sibling step must not erase an independently known duration.
  const timing=s4ValidSampleRate(doc.sample_rate_hz) ? WavegenPreview.sequenceTiming(doc,n=>{
    if (!s4Name(n)) return undefined;
    const key=n.toLowerCase();
    if(!counts.has(key))counts.set(key,s4Segment(catalog,n)?.sample_count);
    return counts.get(key);
  }) : null;
  for (const [i,step] of doc.steps.entries()) {
    const info=s4ValidSequenceStep(step)?timing?.steps[i]:null, summary=$("stage4-step-summary-"+i);
    if (summary) summary.textContent=s4NativeSummary(step,i)+" · "+
      (info?.duration==null?t("unknown"):engineeringValue(info.duration,"s"))+
      (["onceWaitTrig","repeatTilTrig"].includes(step.play_control)
        ?" · "+s4("Wait for trigger (unknown)","等待觸發（未知）"):"");
  }
  target.textContent=s4("Estimated sequence duration: ","預估序列播放時間：")+
    (!valid?t("draftInvalid"):timing?.total==null?t("unknown"):engineeringValue(timing.total,"s"));
}
function renderStage4(entry) {
  const panel=s4Node("div",null,"stage4-panel");
  const d=stage4Draft=s4Draft(entry);
  const channel=s4Channel(), cap=currentModel()?.capabilities;
  $("workspace-info").append(panel);
  const unavailable=entryReason(entry);
  if(unavailable&&entry.category!=="dual-channel"){
    s4Note(panel,t(unavailable),t(unavailable));return;
  }
  if(unavailable)panel.className+=" unavailable-workspace";
  const chChoices=[[1,"CH1"],[2,"CH2"]];
  const num={numeric:true};
  const freqUnits=[["Hz",1],["kHz",1e3],["MHz",1e6],["µHz",1e-6]];
  const freq={numeric:true,units:freqUnits};
  const section=(a,b)=>s4Section(panel,s4(a,b));
  const addRead=()=>s4ReadButtons();
  if (entry.category === "dual-channel" && entry.key !== "dual-channel-status") {
    if (entry.key !== "group-output") {
      s4Note(panel,"Joint configuration requires both main outputs OFF. Resolve conflicts explicitly; no automatic release.",
        "聯合設定要求兩個主輸出 OFF。請明確解除衝突，不會自動解除關係。");
    }
    const relations=unavailable?[]:confirmedRelationships();
    if (relations.length) panel.append(s4Node("p",relations.join(" · "),"muted"));
  }
  if (entry.key === "frequency-coupling") {
    const {part,fields}=section("Frequency coupling configuration","頻率耦合設定");
    s4Field(fields,d,"reference_channel",s4("Reference channel","參考通道"),{choices:chChoices});
    s4Field(fields,d,"mode",s4("Mode","模式"),{choices:[["ratio",s4("Ratio","比例")],["offset",s4("Offset","差值")]],rebuild:true});
    if(d.mode==="ratio")s4Field(fields,d,"ratio",s4("Ratio","比例"),{...num,min:.001,max:1000});
    else s4Field(fields,d,"offset_hz",s4("Offset","差值"),freq);
    const row=s4HeaderActions();
    s4StateSwitch(row,entry,s4("Enable coupling","啟用耦合"),s4("Disable coupling","停用耦合"),"configure-frequency-coupling",
      ()=>({state:"on",mode:d.mode,reference_channel:d.reference_channel,
        ...(d.mode==="ratio"?{ratio:d.ratio}:{offset_hz:d.offset_hz})}),()=>({state:"off"}),
      ()=>d.mode==="ratio"?s4Finite(d.ratio)&&d.ratio>=.001&&d.ratio<=1000:s4Finite(d.offset_hz));
    const update=section("Update coupled frequency","更新耦合頻率");
    d.update_channel??=1;
    s4Field(update.fields,d,"update_channel",t("channel"),{choices:chChoices});
    s4Field(update.fields,d,"frequency_hz",t("frequency"),freq);
    s4Button(s4HeaderActions(),s4("Update frequency","更新頻率"),"update-coupled-frequency",
      ()=>({channel:d.update_channel,frequency_hz:d.frequency_hz}),()=>s4Finite(d.frequency_hz)&&d.frequency_hz>0,"primary");
    s4Note(part,"Readback ratio or offset is normalized to CH1. The original reference is not read back.",
      "讀回比例或差值以 CH1 為基準，無法讀回原始參考通道。");
    addRead();
  } else if (entry.key === "voltage-coupling") {
    const {part}=section("Voltage coupling configuration","電壓耦合設定");
    const row=s4HeaderActions();
    s4StateSwitch(row,entry,s4("Enable coupling","啟用耦合"),s4("Disable coupling","停用耦合"),"configure-voltage-coupling",
      ()=>({state:"on"}),()=>({state:"off"}),()=>true);
    const update=section("Update coupled voltage","更新耦合電壓"); d.update_channel??=1;
    s4Field(update.fields,d,"update_channel",t("channel"),{choices:chChoices});
    s4Field(update.fields,d,"amplitude_vpp",t("amplitude"),num);
    s4Field(update.fields,d,"offset_v",t("offset"),num);
    s4Button(s4HeaderActions(),s4("Update voltage","更新電壓"),"update-coupled-voltage",
      ()=>({channel:d.update_channel,amplitude_vpp:d.amplitude_vpp,offset_v:d.offset_v}),
      ()=>s4Finite(d.amplitude_vpp)&&d.amplitude_vpp>0&&s4Finite(d.offset_v),"primary");
    s4Note(part,"Enable has no explicit reference voltage; its resulting values require readback. Update preview needs confirmed active voltage coupling.",
      "啟用未指定參考電壓，結果須讀回確認。更新預覽須確認電壓耦合已啟用。");
    s4Note(part,"DC pair may couple offset; voltage update requires two non-DC waveforms. Load, units and limits are verified by Core.",
      "兩個 DC 可耦合偏移；電壓更新須兩個非 DC 波形。負載、單位及限制由 Core 驗證。");
    addRead();
  } else if (entry.key === "tracking") {
    const {part,fields}=section("Tracking configuration","追蹤設定");
    s4Field(fields,d,"reference_channel",s4("Reference channel","參考通道"),{choices:chChoices});
    s4Field(fields,d,"tracking",t("tracking"),{choices:[["off",t("off")],["on",t("on")],["invert",s4("Invert","反相")]]});
    s4Button(s4HeaderActions(),s4("Apply tracking","套用追蹤"),"configure-tracking",
      ()=>({mode:d.tracking,reference_channel:d.reference_channel}),()=>true,"primary");
    s4Note(part,"Enabling tracking overwrites the peer settings and changes the Sync source. Sync and both main outputs must be OFF. Active Arbitrary or incompatible memory is rejected.",
      "啟用追蹤會覆蓋另一通道設定及變更 Sync 來源。Sync 與兩主輸出須 OFF。不相容任意波形或記憶體會被拒絕。");
    addRead();
    panel.append(s4Node("h3",s4("Configure tracked waveform","設定追蹤波形")));
  } else if (entry.key === "combine") {
    const {part,fields}=section("Combine configuration","合併設定");
    s4Field(fields,d,"receiver",s4("Receiver channel","接收通道"),{choices:chChoices,rebuild:true});
    if(d.combine==="ch"+d.receiver)d.combine="none";
    s4Field(fields,d,"combine",s4("Source channel","來源通道"),{choices:[["none",s4("None","無")],["ch"+(3-d.receiver),"CH"+(3-d.receiver)]]});
    s4Button(s4HeaderActions(),t("apply"),"configure-combine",()=>({channel:d.receiver,source:d.combine}),()=>true,"primary");
    s4Note(part,"Only the source AC component is added. DC, cyclic dependencies and invalid combined voltage are rejected by Core.",
      "僅加入來源 AC 成分。DC、循環依賴及不合法合成電壓由 Core 拒絕。"); addRead();
  } else if (entry.key === "group-output") {
    const row=s4HeaderActions();
    const onArgs=()=>({channel:"all",enabled:true,confirm_output:true});
    s4StateSwitch(row,entry,s4("Turn All ON","全部開啟"),s4("Turn All OFF","全部關閉"),"output",
      onArgs,()=>({channel:"all",enabled:false,confirm_output:false}),()=>true,()=>{
      const message = context.mode === "dry-run"
        ? s4("Plan turning ON both channels? No output will change.","確認規劃開啟兩個通道？不會變更輸出。")
        : context.mode === "live"
          ? s4("Turn ON both live instrument channel outputs?","確認開啟實機兩個通道的輸出？")
          : s4("Turn ON both simulated channel outputs?","確認開啟兩個模擬通道的輸出？");
      if (window.confirm(message)) return submitCommand("output",onArgs());
    });
    s4Note(panel,"Turn All ON requires both main outputs OFF and valid settings. Turn All OFF does not require outputs to be OFF first.",
      "全部開啟要求兩個主輸出 OFF 且設定有效。全部關閉不要求輸出事先為 OFF。");
    s4Note(panel,"Explicit group operation. Simultaneous switching is not guaranteed; partial ON failure requests Core OFF cleanup.",
      "明確群組操作。不保證同時切換；部分開啟失敗由 Core 嘗試關閉兩通道。"); addRead();
  } else if (entry.key === "phase-sync") {
    s4Button(s4HeaderActions(),s4("Synchronize phase","同步相位"),"phase-sync",()=>({}),()=>true,"primary");
    const reads=$("workspace-read-actions"); reads.hidden=false;
    for (let ch=1;ch<=(cap?.channel_count ?? 0);ch++)
      s4Button(reads,s4("Read CH"+ch+" settings","讀取 CH"+ch+" 設定"),"read-settings",()=>({channel:ch}));
    const phase=s4Node("div",null,"fields"); phase.id="phase-readback";
    panel.append(s4Node("h3",s4("Programmed phase (readback)","設定相位（讀回）")),phase);
    s4PhaseReadback();
    s4Note(panel,"With main outputs OFF, set the desired phase in Waveform Setup, then synchronize phase to establish a common reference. Enable output explicitly only if needed.",
      "關閉主輸出後，在波形設定中設定所需相位，再執行相位同步以建立共同參考點。僅在需要時明確開啟輸出。");
    if (cap?.channel_count===1) s4Note(panel,"On a single-channel model, phase sync can align the main waveform and the internal Sum signal to a common reference.",
      "單通道機型可用相位同步讓主波形與內部 Sum 訊號使用共同相位參考。");
    s4Note(panel,"Preserves programmed phase and leaves outputs OFF. Physical alignment is not measured.",
      "保留設定相位且輸出保持 OFF。並未量測實際相位對齊。");
  } else if (entry.key === "dual-channel-status") {
    addRead();
    if(unavailable)s4DualStatus(panel,true);
  } else if (entry.category === "arbitrary") {
    s4ReadButtons(channel);
    if (context?.mode === "dry-run") s4Note(panel,"Memory references and capacity are not verified in Dry-run.",
      "僅規劃模式不會驗證記憶體參照及容量。");
    if (entry.key === "arbitrary-memory") {
      const catalogSection=s4Node("div",null,"stage4-section");
      catalogSection.append(s4Node("h3",s4("Memory catalog","記憶體目錄")));
      stage4CatalogPanel=s4Node("div");stage4CatalogPanel.id="stage4-memory-catalog";
      catalogSection.append(stage4CatalogPanel);panel.append(catalogSection);s4CatalogView(stage4CatalogPanel,channel);
      const clear=s4Node("details",null,"stage4-section memory-clear");clear.id="stage4-clear-memory";clear.open=Boolean(d.clearExpanded);
      clear.append(s4Node("summary",s4("Clear memory","清除記憶體")));
      const label=s4Node("label");label.className="editor-check";
      const confirm=s4Node("input");confirm.type="checkbox";confirm.checked=d.confirmClear;
      confirm.id="stage4-confirm-clear";confirm.addEventListener("change",()=>{
        if($("stage4-clear-memory")!==clear||confirm.disabled||!clear.open)return;
        d.confirmClear=confirm.checked;updateStage4Buttons();
      });
      clear.addEventListener("toggle",()=>{
        if($("stage4-clear-memory")!==clear)return;
        d.clearExpanded=clear.open;
        if(!clear.open){d.confirmClear=false;confirm.checked=false;updateStage4Buttons();}
      });
      stage4Controls.push(confirm);
      label.append(confirm,s4Node("span",s4("Confirm clear ALL volatile segments and sequences on this channel",
        "確認清除本通道所有揮發性波形及序列")));
      const help=s4Node("small",s4("This destructive operation requires explicit confirmation.","此破壞性操作須明確確認。"),"field-help");
      help.id="stage4-clear-help";confirm.setAttribute("aria-describedby",help.id);label.append(help);clear.append(label);
      const clearActions=s4Actions(clear);
      s4Button(clearActions,s4("Clear all","全部清除"),"clear-arbitrary-memory",()=>({channel,confirm_clear:true}),
        ()=>$("stage4-clear-memory")===clear&&clear.open&&d.confirmClear,"danger",()=>{
          d.confirmClear=false;confirm.checked=false;
          return submitCommand("clear-arbitrary-memory",{channel,confirm_clear:true});
        });
      s4Note(clear,"Clear is explicit, leaves the selected output OFF and restores the default Arbitrary memory.",
        "清除須明確操作，所選輸出保持 OFF 並恢復預設任意波形記憶體。");
      panel.append(clear);
    } else if (entry.key === "native-sequence") s4Native(panel,d,channel);
    else {
      const {part,fields}=section("Arbitrary source","任意波形來源");
      s4Field(fields,d,"source",s4("Source","來源"),{choices:[
        ["csv","CSV"],["builtin",s4("Built-in","內建")],["memory",s4("Memory","記憶體")]],rebuild:true});
      const fileCurrent=()=>d.file?.revision===context?.revision;
      if (d.source==="csv") {
        s4File(fields,s4("Select and inspect CSV","選擇並檢查 CSV"),"csv",channel,(result,name,revision)=>{
          d.file={...result,name,revision};
          d.uploaded=null;
        },()=>{
          // Selecting new bytes is never permission to upload the old file.
          // A rejected or ambiguous response must not restore its token.
          d.file=null;
          d.uploaded=null;
        });
        s4Field(fields,d.playback,"name",s4("Segment name","波形名稱"),{id:"stage4-csv-name"});
        if (fileCurrent()) {
          const info=d.file.inspection;
          part.append(s4Node("p",d.file.name+" · "+s4("Samples","樣本")+" "+info.sample_count+
            " · "+s4("Min","最小值")+" "+info.min_sample+" · "+s4("Max","最大值")+" "+info.max_sample+
            " · "+s4("Allocation","配置")+" "+info.allocation_points));
          s4Note(part,"Valid file does not establish sufficient instrument memory.","檔案有效不代表儀器記憶體容量足夠。");
          if(d.file.file_token) s4Button(part,s4("Discard staged file","捨棄暫存檔"),null,null,()=>Boolean(d.file?.file_token),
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
        s4Button(s4Actions(part),s4("Upload CSV","上傳 CSV"),"upload-arbitrary",uploadArgs,
          ()=>fileCurrent()&&Boolean(d.file.file_token)&&s4Name(d.playback.name),"primary",()=>perform(async()=>{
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
        s4Field(fields,d,"builtin",s4("Built-in","內建"),{choices:stage4BuiltinNames.map(n=>[n,n])});
        s4Note(part,"Load missing built-in or reuse verified origin; no original samples available.",
          "載入未存在的內建波形或重用已確認來源；未提供原始樣本。");
      } else {
        if (context.mode==="dry-run") s4Field(fields,d,"memory",s4("Planned segment name","規劃波形名稱"));
        else stage4MemoryControl = s4Field(fields,d,"memory",s4("Catalog segment","目錄波形"),
          {choices:s4SegmentChoices(d.memory,channel),dynamicChoices:true,rebuild:true});
      }
      const playback=section("Playback settings","播放設定");
      s4PlaybackFields(playback.fields,d.playback,"stage4-playback",false);
      const args=()=>s4PlaybackArgs(d,channel);
      s4Button(s4HeaderActions(),s4("Apply playback","套用播放設定"),"configure-arbitrary",args,()=>{
        if(!s4ValidPlayback(args()))return false;
        if(context.mode==="dry-run"||d.source==="builtin")return true;
        const catalog=s4Catalog(channel);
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
            return Boolean(s4Match(catalog,args().name) || catalog.catalog_truncated);
          }
          if (s4Segment(catalog,args().name)?.source_id!==id) return false;
        }
        return Boolean(s4Match(catalog,args().name));
      },"primary");
      s4Note(playback.part,"Upload and apply are separate. Playback configuration leaves output OFF. Sample rate is not waveform frequency.",
        "上傳與套用分開。播放設定使輸出保持 OFF。取樣率不是波形頻率。");
      const info=s4Node("p",null,"muted"); info.id="stage4-arb-timing"; panel.append(info);
    }
  }
  $("editor-preview").hidden = !["frequency-coupling","voltage-coupling","tracking","combine","group-output",
    "dual-channel-status","arbitrary-waveform"].includes(entry.key);
  updateStage4Buttons();
}
function s4ObservedRequest(channel) {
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
function s4Revalidate(req, channel, changes) {
  const values={...req.values,...changes};
  const next=SettingsEditor.payload(req.entry,req.kind,values,currentModel(),"simulate",channel,
    {preview:true,observed:true});
  return next?{...req,...next,values}:null;
}
function s4BuildRequest(req,other) {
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
    const offset = s4Offset(req.args);
    if (s4Finite(offset)) model.voltageComparisonBounds = [
      offset + 2 * (model.low - offset), offset + 2 * (model.high - offset),
    ];
  }
  if (model && req.args.burst) {
    const burst=req.args.burst;
    model.timingUnknown=burst.mode==="gated" || burst.trigger_source!=="immediate"
      || !s4Finite(burst.trigger_delay_s);
  }
  return model;
}
function s4Offset(args) {
  return args?.offset_v ?? args?.voltage_v ?? (s4Finite(args?.high_level_v)&&s4Finite(args?.low_level_v)
    ? (args.high_level_v+args.low_level_v)/2 : null);
}
function s4OutputSettings(channel) {
  const key=channel+":output", record=context?.readback?.[key];
  return sourceCurrent(record,key) ? record.data?.settings : null;
}
function s4Polarity(channel,topology) {
  const value=topology?.channel_status?.[channel]?.polarity ?? s4OutputSettings(channel)?.polarity;
  const normalized=String(value??"").toLowerCase();
  return ["norm","normal"].includes(normalized) ? "normal"
    : ["inv","inverted"].includes(normalized) ? "inverted" : null;
}
function s4VoltageBounds(model) {
  return model.voltageComparisonBounds ?? [model.low,model.high];
}
function s4VoltageEvidence(model,channel,load) {
  const [low,high]=s4VoltageBounds(model);
  const peak=currentModel()?.settings_metadata?.limits?.voltage_by_load?.[String(load)]?.peak_limit_v;
  const limits=s4OutputSettings(channel);
  const programmed=limits?.voltage_limits_enabled===true
    && s4Finite(limits.voltage_limit_low) && s4Finite(limits.voltage_limit_high);
  // Display-only comparison against current evidence, not instrument admission.
  if ((s4Finite(peak) && (low < -peak-1e-9 || high > peak+1e-9))
      || (programmed && (low < limits.voltage_limit_low || high > limits.voltage_limit_high))) {
    return "exceeded";
  }
  return s4Finite(peak) && (programmed || limits?.voltage_limits_enabled===false) ? "known" : "unknown";
}
function s4DraftVoltage(model,channel,load) {
  if (!model) return null;
  const evidence=s4VoltageEvidence(model,channel,load);
  return evidence==="exceeded" ? null : {...model,voltageLimitsUncertain:evidence==="unknown"};
}
function s4DualPreview(entry,d,view) {
  if (entryReason(entry)) return null;
  let requests=[s4ObservedRequest(1),s4ObservedRequest(2)];
  const topology=context?.readback?.topology;
  const confirmed=sourceCurrent(topology,"topology")?topology.data:null;
  const dual=currentModel()?.capabilities.channel_count===2;
  // Without current topology we cannot know whether a trace is combined or
  // inverted. A single-channel phase preview needs no joint topology.
  if (dual && !confirmed) return null;
  if (!dual && (entry.key!=="phase-sync" || !s4Polarity(1,null))) return null;
  let receiver=null, source=null;
  for(const ch of [1,2]) {
    const combine=confirmed?.channel_status?.[ch]?.combine_source;
    if (dual && !["none","ch"+(3-ch)].includes(combine)) return null;
    if (combine==="ch"+(3-ch)) {
      if (receiver!==null) return null;
      receiver=ch; source=3-ch;
    }
  }
  const draft=!s4ReadbackOnly(entry) && d.preview.source==="draft";
  if (draft) {
    if(entry.key==="tracking") {
      const ref=d.previewOperation==="update"?s4Channel():d.reference_channel;
      const request=d.previewOperation==="update"?editorPayload(true):requests[ref-1];
      if(!request)return null;
      let m=s4BuildRequest(request,null);
      const polarity=s4Polarity(ref,confirmed);
      if (!polarity) return null;
      if (polarity==="inverted") m=WavegenPreview.inverted(m,s4Offset(request.args));
      const tracking=d.previewOperation==="update"
        ? trackingModeFromReadbacks([1,2].map(ch=>confirmed?.channel_status?.[ch]?.tracking))
        : d.tracking;
      if(!["on","inv","invert"].includes(tracking))return null;
      if (confirmed?.frequency_coupling?.enabled || confirmed?.voltage_coupling || receiver!==null) return null;
      const peer=["inv","invert","inverted"].includes(tracking)?WavegenPreview.inverted(m,s4Offset(request.args)):m;
      const traces=ref===1?[m,peer]:[peer,m];
      // Enable preserves the reference settings; only the copied peer is
      // subject to the new voltage comparison. Tracked Waveform updates both.
      return WavegenPreview.dual(traces.map((trace,i)=>
        d.previewOperation!=="update" && i+1===ref ? trace : s4DraftVoltage(trace,i+1,request.args.load)));
    }
    if(entry.key==="frequency-coupling") {
      if (!requests.every(Boolean) || requests.some(req=>req.entry.category==="sweep"
          || !s4Finite(req.args.frequency_hz))) return null;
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
      if (!["ratio","offset"].includes(mode) || !s4Finite(relation) ||
          (mode==="ratio" && (relation<.001 || relation>1000))) return null;
      if(!s4Finite(f)||!s4Finite(g)||f<=0||g<=0||!s4Finite(peer.args.frequency_hz))return null;
      requests[ref-1]=s4Revalidate(first,ref,{frequency_hz:f});
      requests[2-ref]=s4Revalidate(peer,3-ref,{frequency_hz:g});
      if (!requests.every(Boolean)) return null;
    }
    if(entry.key==="voltage-coupling") {
      // Enable may copy existing settings from either channel. No chosen
      // reference or resulting voltage is in its Core contract.
      if (d.previewOperation!=="update" || confirmed?.voltage_coupling!==true
          || [1,2].some(ch=>confirmed?.channel_status?.[ch]?.tracking!=="off")
          || !requests.every(Boolean) || requests.some(req=>req.kind==="dc")
          || !s4Finite(d.amplitude_vpp) || d.amplitude_vpp<=0 || !s4Finite(d.offset_v)) return null;
      requests=requests.map((req,i)=>s4Revalidate(req,i+1,{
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
    const model=s4BuildRequest(req,requests[1-i]);
    const polarity=s4Polarity(i+1,confirmed);
    return polarity==="inverted" ? WavegenPreview.inverted(model,s4Offset(req?.args)) : model;
  });
  if (draft && entry.key==="voltage-coupling") {
    models=models.map((model,i)=>s4DraftVoltage(model,i+1,requests[i]?.args.load));
    if (!models.every(Boolean)) return null;
  }
  if(receiver!=null) {
    // Individual components remain useful even when the combined result is
    // unavailable or exceeds the receiver's allowed envelope.
    if(view==="source")return models[source-1] ? {...models[source-1],channel:source} : null;
    if(view==="receiver")return models[receiver-1] ? {...models[receiver-1],channel:receiver} : null;
    if (requests.some(req=>!req||req.kind==="dc")) return null;
    const m=WavegenPreview.combine(models[receiver-1],models[source-1],s4Offset(requests[source-1]?.args));
    if (!m) return null;
    const receiverLoad=String(requests[receiver-1].args.load ?? "");
    const sourceLoad=String(requests[source-1].args.load ?? "");
    const envelope=currentModel()?.settings_metadata?.limits?.voltage_by_load?.[receiverLoad];
    // A nominal same-load envelope can be compared with Core capability
    // metadata. Mixed loads do not establish physical scaling or admission.
    m.combineLoadUncertain=!receiverLoad || receiverLoad!==sourceLoad || !s4Finite(envelope?.peak_limit_v);
    if (!m.combineLoadUncertain) {
      const [receiverLow,receiverHigh]=s4VoltageBounds(models[receiver-1]);
      const [sourceLow,sourceHigh]=s4VoltageBounds(models[source-1]);
      const offset=s4Offset(requests[source-1].args);
      m.voltageComparisonBounds=[receiverLow+sourceLow-offset,receiverHigh+sourceHigh-offset];
      const evidence=s4VoltageEvidence(m,receiver,receiverLoad);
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
function s4PreviewOperations(entry,d) {
  const topology=context?.readback?.topology;
  const confirmed=sourceCurrent(topology,"topology")?topology.data:null;
  if(entry.key==="voltage-coupling")
    return [["update",s4("Update coupled voltage","更新耦合電壓")]];
  if(entry.key==="frequency-coupling") {
    const enable=["enable",s4("Enable frequency coupling","啟用頻率耦合")];
    const update=["update",s4("Update coupled frequency","更新耦合頻率")];
    const enabled=confirmed?.frequency_coupling?.enabled;
    return [enabled===true|| (enabled!==false&&d.previewOperation==="update")?update:enable];
  }
  if(entry.key==="tracking") {
    const enable=["enable",s4("Tracking configuration","追蹤設定")];
    const update=["update",s4("Tracked waveform","追蹤波形")];
    const tracking=trackingModeFromReadbacks(
      [1,2].map(ch=>confirmed?.channel_status?.[ch]?.tracking));
    if(["on","inv"].includes(tracking)){
      if(d.tracking==="off")return [update];
      // Choose symmetrically from complete previews, including peer limits.
      // Retain an explicitly selected unavailable operation for correction.
      const available=[enable,update].filter(([key])=>
        s4DualPreview(entry,{...d,previewOperation:key},d.preview.view));
      if(available.length===1 && (!d.previewOperationExplicit ||
          available[0][0]===d.previewOperation))return available;
      return [enable,update];
    }
    // Do not reset an explicit choice during an unconfirmed observation.
    return [tracking!=="off"&&d.previewOperation==="update"?update:enable];
  }
  return [];
}
function renderStage4PreviewOperation(entry,d) {
  const choices=d.preview.source==="draft"&&!entryReason(entry)?s4PreviewOperations(entry,d):[];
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
  $("preview-operation-label").textContent=s4("Preview content","預覽內容");
  $("preview-operation-help").textContent=s4("Select which local settings to preview.","選擇要預覽的本地設定。");
}
function s4VoltagePreviewReason(d) {
  const topology=context?.readback?.topology;
  if(!sourceCurrent(topology,"topology") || typeof topology.data?.voltage_coupling!=="boolean")
    return s4("Read Dual Channel Status to confirm voltage coupling.","請讀取雙通道狀態以確認電壓耦合。");
  if(!topology.data.voltage_coupling)
    return s4("Enable voltage coupling and read back its state before previewing an update. Enabling alone has no specified reference voltage; its resulting values require readback.","預覽更新前須啟用電壓耦合並確認讀回狀態。啟用本身未指定參考電壓，結果須讀回確認。");
  const requests=[s4ObservedRequest(1),s4ObservedRequest(2)];
  const missing=[1,2].filter(ch=>!requests[ch-1]);
  if(missing.length)return s4("Current compatible waveform settings required: ","需要目前相容的波形設定：")+missing.map(ch=>"CH"+ch).join(" / ");
  if(requests.some(req=>req.kind==="dc"))
    return s4("Voltage update preview requires two non-DC waveforms.","電壓更新預覽須兩個非 DC 波形。");
  if(!s4Finite(d.amplitude_vpp)||d.amplitude_vpp<=0||!s4Finite(d.offset_v))return t("draftInvalid");
  const changes={voltage_form:"amplitude",amplitude_vpp:d.amplitude_vpp,offset_v:d.offset_v};
  // Use the same field metadata and payload validation as the preview itself.
  // Only voltage fields changed from the already compatible observations.
  const updated=[];
  for(const [i,req] of requests.entries()){
    const values={...req.values,...changes};
    const invalid=SettingsEditor.fields(req.entry,req.kind,values,currentModel(),"simulate",i+1)
      .filter(spec=>["amplitude_vpp","offset_v"].includes(spec.key)&&!SettingsEditor.valid(spec,values[spec.key]));
    if(invalid.length)return s4("Invalid voltage setting: ","無效的電壓設定：")+"CH"+(i+1)+" · "+
      invalid.map(spec=>SettingsEditor.label(spec.key,language==="zh-TW")).join(" / ");
    const next=s4Revalidate(req,i+1,changes);
    if(!next)return s4("Invalid amplitude / offset combination: ","無效的振幅／偏移組合：")+"CH"+(i+1);
    updated.push(next);
  }
  for(const [i,req] of updated.entries()){
    let model=s4BuildRequest(req,updated[1-i]);
    if(s4Polarity(i+1,topology.data)==="inverted")model=WavegenPreview.inverted(model,s4Offset(req.args));
    if(model&&s4VoltageEvidence(model,i+1,req.args.load)==="exceeded")
      return s4("Voltage limits exceeded: ","超出電壓限制：")+"CH"+(i+1);
  }
  return s4("Cannot preview both channels with the current channel relationships or waveform settings. Check the channel settings.","目前通道關係或波形設定無法產生雙通道預覽，請確認通道設定。");
}
function drawStage4Preview(entry) {
  if(!entry||!stage4Draft||$("editor-preview").hidden)return;
  const d=stage4Draft,state=d.preview,arb=entry.key==="arbitrary-waveform";
  const choices=arb?[["normalized",s4("Normalized samples","正規化樣本")],["voltage",s4("Voltage","電壓")]]
    : [["stacked",s4("Stacked","上下並列")],["overlay",s4("Overlay","疊圖")],
      ...(entry.key==="combine"?[["source",s4("Source","來源")],["receiver",s4("Receiver","接收")],["result",s4("Result","結果")]]:[])];
  if(!choices.some(([v])=>v===state.view))state.view=choices[0][0];
  renderPreviewSources(entry,state);
  renderStage4PreviewOperation(entry,d);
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
    const valid=s4ValidPlayback(s4PlaybackArgs(d,s4Channel()));
    if(state.source==="draft" && valid){
      if(d.source==="csv"&&d.file?.revision===context?.revision)info=d.file.inspection;
      if(d.source==="memory")info=s4Segment(s4Catalog(),d.memory);
      if(d.source==="builtin")model=WavegenPreview.builtin(d.builtin,d.playback,state.view);
      if(info)model=WavegenPreview.arbitrary(info,d.playback,state.view);
    } // full Arbitrary playback readback is not a supported Core source
    const timing=$("stage4-arb-timing");
    if(timing)timing.textContent=info&&valid
      ? s4("Duration: ","長度：")+engineeringValue(info.sample_count/d.playback.sample_rate_hz,"s")+" · "+
        s4("Sample interval: ","樣本間隔：")+engineeringValue(1/d.playback.sample_rate_hz,"s")+" · "+
        s4("Nominal repetition: ","名義重複率：")+engineeringValue(d.playback.sample_rate_hz/info.sample_count,"Hz")
      : state.source==="draft"&&!valid ? t("draftInvalid")
        : s4("Sample count and duration unknown.","樣本數與長度未知。");
    if(model?.decimated)extra=s4("Min/max retained points only; missing samples cannot be resolved by zoom.","僅保留極值點；放大不能還原缺少的樣本。");
    if(d.source==="builtin"&&model)extra=s4("Built-in schematic; no original samples or time scale.","內建波形示意；無原始樣本或時間尺度。");
  }else model=s4DualPreview(entry,d,state.view);
  if (entry.key==="phase-sync" && currentModel()?.capabilities.channel_count===1 && !s4Polarity(1,null)) {
    extra+=s4(" Read Output Setup to confirm polarity."," 請讀取輸出設定以確認極性。");
  }
  if (model?.timingUnknown) extra+=s4(" Trigger/gate timing is unknown; the trace is schematic.",
    " 觸發／閘控時序未知；波形僅為示意。");
  if (model?.voltageLimitsUncertain) extra+=s4(" Voltage limits are not confirmed for all affected channels.",
    " 尚未確認所有受影響通道的電壓限制。");
  if (model?.combineLoadUncertain) extra+=s4(
    " Combine scaling and limits are not verified for differing or unknown loads.",
    " 負載不同或未知，合併比例及限制未經確認。");
  if (model?.missingChannels?.length) extra += " " + model.missingChannels.map(ch=>"CH"+ch).join(" / ") +
    " · " + s4("Unavailable: advanced other-channel source is not modeled.","無法預覽：未建立進階其他通道來源模型。");
  if (model?.discrete && !model.decimated) extra += " " +
    s4("Sample intervals are illustrative, not instrument interpolation.","樣本區間僅為示意，並非儀器內插。");
  const automatic=WavegenPreview.fit(model);
  reconcilePreviewAxes(model,state);
  if(state.auto||!state.range)state.range=automatic;
  const range=state.range, stacked=state.view==="stacked"&&model?.traces?.length===2;
  const traceChannel=arb?s4Channel():model?.channel??1;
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
        ? s4VoltagePreviewReason(d)
        : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="enable" && d.tracking==="off"
          ? s4("Disabling tracking does not copy waveform settings. Use Readback to view current waveforms.","停用追蹤不會複製波形設定。請使用讀回值查看目前波形。")
          : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="enable" &&
              d.previewOperationExplicit && !$("preview-operation-fields").hidden
            ? s4("Cannot preview tracking configuration with the current reference settings or channel limits. Check the settings or select Tracked waveform.","目前參考設定或通道限制無法預覽追蹤設定，請確認設定或選擇追蹤波形。")
            : entry.key==="tracking" && state.source==="draft" && d.previewOperation==="update" &&
                d.previewOperationExplicit && !$("preview-operation-fields").hidden
              ? s4("Cannot preview tracked waveform with the current draft settings or channel limits. Check the settings or select Tracking configuration.","目前草稿設定或通道限制無法預覽追蹤波形，請確認設定或選擇追蹤設定。")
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
    : option.key === "frequency-sweep" ? [["linear",s4("Linear","線性")],["logarithmic",s4("Logarithmic","對數")]]
    : [[option.key,localized(option)]]);
  const subtype = entry.key === "am" && editorDraft?.values.am_type === "dssc" ? "am-dssc"
    : entry.key === "frequency-sweep" ? editorDraft?.values.spacing ?? "linear" : entry.key;
  $("operating-type-label").textContent = family === "cw" ? t("waveform") : t("modeType");
  $("operating-family-help").textContent = s4("Choose continuous generation, modulation, burst or sweep.","選擇連續波形、調變、突發或掃頻。");
  const typeHelp = {
    cw: ["Choose the waveform to generate.","選擇要產生的波形類型。"],
    modulation: ["Choose how the carrier is modulated.","選擇載波的調變方式。"],
    burst: ["Choose counted or gated burst.","選擇計數或閘控突發。"],
    sweep: ["Choose linear, logarithmic or list sweep.","選擇線性、對數或清單掃頻。"],
  };
  $("operating-type-help").textContent=s4(...typeHelp[family]);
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
  if(stage4Draft)stage4Draft.confirmClear=false;
  stage4Draft = null;stage4Controls=[];stage4Buttons=[];stage4Switches=[];
  $("stage4-reason").textContent = "";
  $("stage4-reason").hidden = true;
  stage4MemoryControl = null;stage4SequenceControls=[];stage4CatalogPanel=null;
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
    ? s4("Configure the selected channel operating mode and waveform.", "設定所選通道的運作模式及波形。")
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
    ? s4("Plan read","規劃讀取") : t(entry.key === "information" ? "informationRead"
      : entry.editor === "trigger" ? "busTrigger" : entry.editor === "diagnostics" ? "drainErrors" : "read");
  $("workspace-info").replaceChildren();
  const model = currentModel();
  if (entry.key === "information") renderSystemInformation(info,model);
  if (stage4Keys.has(entry.key)) renderStage4(entry);
  if (entry.editor === "workflow") workflowEditor.render(entry,$("workspace-info"));
  if (SettingsEditor.isEditor(entry)) renderSettingsEditor(entry);
  renderOperatingFields(entry);
  if (focused && document.activeElement===document.body && info.contains($(focused))) $(focused).focus?.({preventScroll:true});
  if (stage4Keys.has(entry.key)) drawStage4Preview(entry);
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
  let message = next === previous ? t("copyCombinationRejected") : unchanged && Object.keys(incoming).some(key => sameData(incoming[key],next[key])) ? s4("Settings already match.","設定已相符。") : t(unchanged ? "noCompatible" : "compatibleCopy");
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
  for (const value of ["#", SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units), s4("Actions","操作")]) { const cell = document.createElement("th"); cell.textContent = value; header.append(cell); }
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
  for(const [id,words] of Object.entries(help)) $(id+"-help").textContent=s4(...words);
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
    ? s4("Include this setting in Apply; unchecked settings are not written.","套用時包含此設定；未勾選的設定不會寫入。")
    : spec.key === "count" && spec.bits
    ? s4("Number of bits in a counted PRBS burst.","PRBS 計數突發的位元數。")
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
    ? s4(...(dependentRanges[spec.key] ?? ["No standalone numeric range is available here; Core checks the submitted settings.","此處沒有可獨立列出的數值範圍；由 Core 驗證提交的設定。"])) : "";
  const rangeText = range ? s4("Nominal range: ","名義範圍：") + range + (unit ? " " + unit : "") : fallback;
  // For editors with a separate load control, show both nominal envelopes
  // instead of a stale load-specific limit. Joint voltage checks remain in Core.
  const voltageKey = spec.key === "amplitude_vpp" ? "amplitude_vpp" : spec.key === "offset_v" ? "offset_v" : null;
  const byLoad = currentModel()?.settings_metadata?.limits?.voltage_by_load;
  const voltageRanges = spec.type === "number" && !range && voltageKey ? ["50","high-z"].flatMap(load => {
    const bounds = byLoad?.[load]?.[voltageKey];
    return bounds?.length === 2 && bounds.every(Number.isFinite)
      ? [(load === "50" ? "50 Ω" : "High Z") + ": " + bounds.join(" – ") + (voltageKey === "amplitude_vpp" ? " Vpp" : " V")] : [];
  }) : [];
  const envelopeText = voltageRanges.length ? s4("Nominal ranges by load: ","各負載名義範圍：") + voltageRanges.join(" / ") : "";
  const count = spec.length ? s4("Points: ","點數：") + spec.length.join(" – ") : "";
  return [desc, rangeText, envelopeText, count].filter(Boolean).join(" ");
}

// The standalone output form presents all fields, while the existing shared
// fields/payload functions keep explicit partial writes (also used by workflows).
function outputUpdateGuidance(values) {
  // Validate only fields selected for this partial write, not the disabled
  // placeholders shown by the shared output editor. Use the shared editor rules.
  const entry = commandByKey.get("output-setup");
  const specs = SettingsEditor.fields(entry,null,values,currentModel(),context?.mode,s4Channel());
  const invalid = specs.find(spec => !SettingsEditor.valid(spec,values[spec.key]));
  if (invalid) {
    const label = SettingsEditor.fixedLabel(editorLabel(invalid.key),invalid.units);
    if (invalid.type === "number") {
      if (invalid.range?.every(Number.isFinite)) {
        const [,factor] = SettingsEditor.fixedUnit(invalid.units);
        const [min,max] = invalid.range.map(value => SettingsEditor.scaleDecimal(value,factor,true));
        return s4(`${label}: enter a value from ${min} to ${max}.`,`${label}：請輸入 ${min} 至 ${max} 的數值。`);
      }
      return s4(`${label}: enter a valid number.`,`${label}：請輸入有效數值。`);
    }
    return s4(`${label}: select a valid value.`,`${label}：請選擇有效設定值。`);
  }
  if (values.update_voltage_limits_enabled && values.voltage_limits_enabled && !values.update_voltage_limit_low)
    return s4("Select Voltage range when enabling voltage limits.","啟用電壓限制時，請一併勾選電壓範圍。");
  if (values.update_load && values.update_voltage_limit_low && !values.update_voltage_limits_enabled)
    return s4("Select Voltage limits and specify ON or OFF when changing both load and voltage range.","同時修改負載與電壓範圍時，請勾選電壓限制並指定 ON 或 OFF。");
  if (values.update_voltage_limit_low && Number.isFinite(values.voltage_limit_high) && Number.isFinite(values.voltage_limit_low)
      && values.voltage_limit_high-values.voltage_limit_low < .001-1e-12)
    return s4("Voltage high must be at least 0.001 V above low.","電壓上限必須至少比下限高 0.001 V。");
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
    const group = s4Node("div",null,"editor-full output-update-group");
    const help=s4Node("small",editorFieldHelp({key:"output_update_group"}),"field-help");
    help.id="editor-output-update-help";
    group.append(s4Node("p",s4("Select settings to modify","選擇要修改的設定")),checks,help);
    list.push(group);
  }
  for (const spec of specs) {
    if (selectedCategory === "operating-mode" && ["am_type","spacing"].includes(spec.key)) continue;
    if (spec.type === "list") { list.push(renderEditorList(spec)); continue; }
    const label = document.createElement("label");
    const caption = document.createElement("span");
    caption.textContent = output && ["polarity","update_polarity"].includes(spec.key) ? s4("Output polarity","輸出極性")
      : spec.key === "update_voltage_limit_low" && output ? s4("Voltage range","電壓範圍")
      : spec.key.startsWith("update_") ? (output ? "" : t("updateField") + ": ") + editorLabel(spec.key.slice(7))
      : spec.bits ? (language === "zh-TW" ? "計數（位元）" : "Count (bits)") : SettingsEditor.fixedLabel(editorLabel(spec.key),spec.units);
    if (output && spec.key === "voltage_limit_low") list.push(s4Node("h4",s4("Voltage limits","電壓限制設定"),"editor-full"));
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
      ? s4("Normal or inverted output waveform; distinct from trigger or gate polarity.","設定正常或反相輸出波形，與觸發或閘控極性不同。") : editorFieldHelp(spec);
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
      const row = s4Node("div",null,"editor-full");
      const button = makeButton(t("busTrigger"), () => {
        if (editorTriggerButton === button && !button.disabled) return submitCommand("trigger");
      },"primary");
      editorTriggerButton = button;
      editorTriggerButton.id = "editor-bus-trigger";
      row.append(editorTriggerButton,s4Node("p",t("busTriggerHelp"),"field-help"));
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
    if (old !== value && selectedCommand==="tracking" && stage4Draft?.preview.source==="draft" &&
        stage4Draft.previewOperation==="update") stage4Draft.previewOperationExplicit=true;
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
  if(s4ReadbackOnly(entry))return ["readback"];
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
  if (stage4Keys.has(entry?.key)) return drawStage4Preview(entry);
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
  return stage4Keys.has(selectedCommand) ? stage4Draft?.preview : editorDraft?.preview;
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
  const entry=commandByKey.get(selectedCommand),d=stage4Draft,control=$("stage4-previewOperation");
  if(!entry||!d||d.preview.source!=="draft"||entryReason(entry)||lockReason()||
      !s4PreviewOperations(entry,d).some(([key])=>key===control.value))return;
  d.previewOperation=control.value;d.previewOperationExplicit=true;
  d.preview.auto=true;delete d.preview.rangeDraft;
  drawStage4Preview(entry);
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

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
  reason_output_limits_pair: "Provide both voltage bounds when enabling voltage limits.",
  reason_output_load_limits: "To change the load, disable voltage limits or enable them with both bounds.",
  reason_output_limits_unconfirmed: "Voltage limits may be OFF. Read back the load, both bounds and limit state before enabling output.",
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
  reason_output_limits_pair: "啟用電壓限制時，請一併提供電壓上下限。",
  reason_output_load_limits: "變更負載時，請明確停用電壓限制，或同時提供上下限並啟用限制。",
  reason_output_limits_unconfirmed: "電壓限制可能已停用。開啟輸出前，請重新讀回並確認負載、電壓上下限與限制狀態。",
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

function localizedEntry(language, entry) {
  return language === "zh-TW" ? (entry.titleZh ?? entry.translated) : (entry.title ?? entry.label);
}

function translate(language, key) {
  return (language === "zh-TW" ? zh : en)[key] ?? key;
}

function translatedText(language, enText, zhText) {
  return language === "zh-TW" ? zhText : enText;
}

export {en, zh, groupLabels, workspacePurposes, localizedEntry, translate, translatedText};

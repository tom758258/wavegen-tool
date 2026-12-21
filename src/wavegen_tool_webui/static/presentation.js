import {SettingsEditor} from "./editor.js";
import {WorkflowEditor} from "./workflows.js";
import {en, localizedEntry, translate, translatedText} from "./i18n.js";

const functionKeys = {
  SIN: "sine", SINE: "sine", SINUSOID: "sine", SQU: "square", SQUARE: "square",
  RAMP: "ramp", TRI: "triangle", TRIANGLE: "triangle", PULS: "pulse", PULSE: "pulse",
  DC: "dc", NOIS: "noise", NOISE: "noise", PRBS: "prbs", ARB: "arbitrary-waveform",
};

function waveformEntry(data) { return functionKeys[String(data?.function ?? "").toUpperCase()]; }

function waveformLabel(value, language, commandByKey) {
  const key = waveformEntry({function: value});
  return key ? localizedEntry(language, commandByKey.get(key)) : value == null ? "—" : translate(language, "unknown");
}

function displayValue(value, unit = "") {
  return value === undefined || value === null ? "—" : String(value) + (unit ? " " + unit : "");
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

function classifyResult(job, editorConfigureActions, dualAndArbitraryActions) {
  if (!job?.result) return null;
  if (WorkflowEditor.actions.has(job.action)) return job.result.status === "planned" ? "planned" : job.result.status === "completed" ? "executed" : null;
  if (job.result.executed === false) return "planned";
  if ((editorConfigureActions.has(job.action) || (dualAndArbitraryActions.has(job.action)
      && !["list-arbitrary-memory", "phase-sync"].includes(job.action))
      || ["output", "sync-output"].includes(job.action))
      && job.result.executed === true) return "applied";
  if (job.action === "phase-sync" && job.result.executed === true) return "executed";
  if (job.action === "trigger") return "executed";
  if (job.action === "read-errors") return "drainResult";
  return "readback";
}

function valueLabel(key, language) {
  const sourceKey=key.match(/^([12]):(basic|advanced|waveform|output|catalog|output-evidence)$/);
  if (sourceKey) {
    const labels={basic:["Status","狀態"],advanced:["Operating mode","運作模式"],waveform:["Waveform","波形"],
      output:["Output settings","輸出設定"],catalog:["Memory catalog","記憶體目錄"],"output-evidence":["Output evidence","輸出證據"]};
    return "CH"+sourceKey[1]+" · "+translatedText(language, ...labels[sourceKey[2]]);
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
  if (Object.hasOwn(en, key)) return translate(language, key);
  return null;
}

// User-facing results describe the operation and relevant settings. Raw
// transport, plan commands and unrecognized metadata remain in Result Detail.
function voltageUnit(unit) {
  return ({VPP:"Vpp",VRMS:"Vrms",DBM:"dBm",V:"V"})[String(unit ?? "").toUpperCase()] ?? "";
}
function loadLabel(value, language) {
  if (typeof value === "number" || (typeof value === "string" && /^\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i.test(value))) return displayValue(value,"Ω");
  if (["INF","INFINITY","HIGH-Z","HIGHZ","HIGH Z"].includes(String(value).toUpperCase())) return "High Z";
  return value == null ? "—" : translate(language, "unknown");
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
function operatorField(language, key, owner = {}) {
  if (key === "internal_frequency_hz" && String(owner.internal_function).toUpperCase() === "PRBS")
    return translatedText(language, "Internal bit rate","內部位元率");
  const label = Object.hasOwn(presentationLabels,key) ? translatedText(language, ...presentationLabels[key]) : valueLabel(key, language);
  return label?.replace(/\s*\((?:Hz|Sa\/s|bps|Vpp|Vrms|V|s|Ω|°|%)\)$/, "") ?? null;
}

function numericUnit(key, owner) {
  return key === "internal_frequency_hz" && String(owner.internal_function).toUpperCase() === "PRBS" ? "bps"
    : key === "sample_rate_hz" ? "Sa/s" : key.endsWith("_hz") ? "Hz" : key.endsWith("_bps") ? "bps"
    : key.endsWith("_vpp") ? "Vpp" : key.endsWith("_v") || ["voltage_limit_low","voltage_limit_high"].includes(key) ? "V"
    : key.endsWith("_s") || key.endsWith("_seconds") || key === "seconds" ? "s" : key.endsWith("_deg") ? "°"
    : key.endsWith("_percent") ? "%" : "";
}

export {classifyResult, displayValue, engineeringValue, loadLabel, numericUnit, voltageUnit};
export {operatorField, presentationGroups, presentationHidden, valueLabel, waveformEntry, waveformLabel};

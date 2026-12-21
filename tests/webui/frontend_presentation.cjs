const assert = require("node:assert/strict");
const test = require("node:test");
const {
  browser, chooseBus, chooseMode, openWorkspace, settled, running, completed,
} = require("./frontend_helpers.cjs");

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

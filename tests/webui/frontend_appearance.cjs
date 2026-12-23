const assert = require("node:assert/strict");
const test = require("node:test");
const {browser, settled} = require("./frontend_helpers.cjs");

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
  const content = ui.get("info-content");
  assert.equal(content.textContent.match(/Keysight/g)?.length, 1);
  assert.match(content.textContent, /33512BUSB, LAN \/ TCPIP/);
  ui.get("support-py").listeners.get("click")();
  assert.match(content.textContent, /33521BLAN \/ TCPIP/);
  assert.doesNotMatch(content.textContent, /33512B|USB/);
  assert.equal(ui.requests.length, initialRequests);
  assert.equal(ui.sources.length, 0);
  assert.equal(ui.context.backend, "system");
  ui.document.listeners.get("keydown")({key:"Escape"});
  assert.equal(ui.get("info").hidden,true);
  assert.equal(ui.document.activeElement,ui.get("supported"));
  let prevented = false;
  ui.get("resource").listeners.get("keydown")({key:"Enter",isComposing:true,preventDefault(){prevented=true;}});
  assert.equal(prevented,true);
  assert.equal(ui.requests.length, initialRequests);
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

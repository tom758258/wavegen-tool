/* Ordered workflow drafts and local presentation. The Core plan is authoritative. */
import {SettingsEditor} from "./editor.js";

const WorkflowEditor = (() => {
  const maxDocumentBytes = 16 * 1024 * 1024;
  const software = "run-software-sequence";
  const timed = "run-timed-output";
  const waveSequence = "run-waveform-sequence";
  const quick = "apply-quick-output-preset";
  const staticWave = new Set(["sine", "square", "ramp", "triangle", "pulse", "dc", "noise", "prbs"].map(x => "configure-" + x));
  const actions = new Set([quick, timed, "run-output-cycle", "run-amplitude-ramp", "run-frequency-step", waveSequence, software]);
  const channelActions = new Set(["status","readback-advanced","list-arbitrary-memory","output","upload-arbitrary",
    "configure-arbitrary","configure-arbitrary-sequence","update-coupled-frequency","update-coupled-voltage","configure-combine"]);
  const finite = n => typeof n === "number" && Number.isFinite(n);
  const clone = value => JSON.parse(JSON.stringify(value));
  const hz = [["µHz", 1e-6], ["mHz", 1e-3], ["Hz", 1], ["kHz", 1e3], ["MHz", 1e6]];
  const seconds = [["s", 1], ["ms", 1e-3], ["µs", 1e-6], ["ns", 1e-9]];
  const sampleRates = [["Sa/s",1],["kSa/s",1e3],["MSa/s",1e6],["µSa/s",1e-6]];
  const volts = [["V", 1], ["mV", .001]];
  const vpp = [["Vpp", 1], ["mVpp", .001]];
  function defaults(action) {
    return {preset: "sine", duration_s: 1, on_s: 1, off_s: 1, cycles: 2,
      start_vpp: .1, stop_vpp: .5, step_vpp: .1, frequency_hz: 1000,
      start_frequency_hz: 1000, stop_frequency_hz: 5000, frequency_step_hz: 1000,
      dwell_s: .1, amplitude_vpp: .1, offset_v: 0, load: "50",
      loop: false, loopCount: 2, steps: [], nextId: 1, review: null,
      units: {}, previewOpen: true, category: "waveform", action};
  }

  function create(h) {
    let draft = null, panel = null, controls = [], buttons = [], reviewPanel = null, previewPanel = null;
    const inactiveControls = new WeakSet();
    let action = null, revision = null, runButton = null, runMessage = null, cycleWaveform = null;
    const tr = (en, zh) => h.language() === "zh-TW" ? zh : en;
    const label = key => SettingsEditor.label(key, h.language() === "zh-TW");
    const option = val => SettingsEditor.option(val, h.language() === "zh-TW");
    const ch = () => h.channel();
    const model = () => h.model();
    const ctx = () => h.context();
    const availableChannels = () => Array.from({length:model()?.capabilities?.channel_count ?? 0}, (_, i) => i + 1);
    const mode = () => ctx()?.mode ?? "dry-run";
    const node = (tag, text, cls) => {
      const n = document.createElement(tag);
      if (text != null) n.textContent = text;
      if (cls) n.className = cls;
      return n;
    };
    function section(parent, text) {
      const div = node("div", null, "stage4-section");
      div.append(node("h3", text));
      parent.append(div); return div;
    }
    function note(parent, text) { parent.append(node("p", text, parent.className==="fields"?"muted editor-full":"muted")); }
    function button(parent, id, text, handler, unavailable = () => false, cls = "secondary") {
      const el = node("button", text, cls);
      el.id = id; el.type = "button";
      el.addEventListener("click", () => {
        if (!el.disabled && !h.lock()) return handler();
      });
      buttons.push({el, unavailable}); parent.append(el); return el;
    }
    function change(focus) {
      draft.review = null;
      draft.reviewError = null;
      if (focus) h.redraw(focus);
      else { renderReview(); renderPreview(); update(); }
    }
    function field(parent, id, text, owner, key, spec = {}, changed = change) {
      // Present existing Core capability limits without a second validator.
      // Frequency step size is not a carrier frequency.
      if (spec.type === "number" && !spec.range) {
        const limits = model()?.settings_metadata?.limits;
        const carrierFrequency = (action === "run-amplitude-ramp" && key === "frequency_hz")
          || (action === "run-frequency-step" && ["start_frequency_hz","stop_frequency_hz"].includes(key));
        const range = carrierFrequency ? limits?.frequency_hz
          : action === "run-frequency-step" && key === "dwell_s" ? limits?.list_dwell_s
          : action === "run-amplitude-ramp" && ["start_vpp","stop_vpp"].includes(key)
            ? limits?.voltage_by_load?.["50"]?.amplitude_vpp : undefined;
        if (range) spec = {...spec,range};
      }
      const wrap = node("label");
      text = SettingsEditor.fixedLabel(text,spec.units);
      const title = node("span", text);
      const el = node(spec.options ? "select" : "input");
      el.id = id;
      const [,factor] = SettingsEditor.fixedUnit(spec.units);
      const value = () => {
        const raw = owner[key] ?? spec.defaultValue;
        return spec.displayValue ? spec.displayValue(raw) : raw;
      };
      const display = () => { el.value = value() === "" || value() == null ? "" :
        spec.type === "number" ? String(SettingsEditor.scaleDecimal(value(), factor, true)) : String(value()); };
      const markInvalid = () => {
        if(!spec.options && spec.type!=="check")
          el.setAttribute("aria-invalid",String(!spec.inactive && !validNumbers(value())));
      };
      if (spec.options) {
        // Keep a context-incompatible imported choice visible; Core decides its admission.
        const choices = spec.options.map(v => [String(v), spec.labels?.[String(v)] ?? option(v)]);
        if (!choices.some(([v]) => v === String(value())) && value() !== undefined)
          choices.push([String(value()), String(value()) + " · " + tr("Unavailable", "不支援")]);
        h.options(el, choices, String(value()));
      } else if (spec.type === "check") {
        el.type = "checkbox"; el.checked = owner[key] === true;
      } else {
        el.type = spec.type === "number" ? "number" : "text";
        if (spec.type === "number") {
          el.step = spec.integer ? "1" : "any";
          el.addEventListener("wheel", h.preventWheel, {passive:false});
        }
        display();
      }
      el.addEventListener(spec.options || spec.type === "check" ? "change" : "input", () => {
        if (el.disabled || spec.inactive || h.lock()) return;
        const old = value();
        owner[key] = spec.options ? spec.options.find(v => String(v) === el.value) ?? el.value :
          spec.type === "check" ? Boolean(el.checked) :
          spec.type === "number" ? (el.value === "" ? "" : SettingsEditor.scaleDecimal(el.value, factor)) : el.value;
        markInvalid();
        changed(spec.conditional ? id : null, key, old);
      });
      markInvalid();
      if (spec.type === "check") { wrap.className = "editor-check"; wrap.append(el, title); }
      else wrap.append(title, el);
      if (spec.range) el.title = spec.range.map(x=>Number.isFinite(x)?SettingsEditor.scaleDecimal(x,factor,true):"∞").join(" – ");
      const guidance=spec.sharedHelpId ? "" : h.fieldHelp({...spec,key});
      if (spec.sharedHelpId) {
        el.setAttribute("aria-label",text);
        el.setAttribute("aria-describedby",spec.sharedHelpId);
      } else if (guidance) {
        const help=node("small",guidance,"field-help");
        help.id="help-"+id; el.setAttribute("aria-label",text); el.setAttribute("aria-describedby",help.id); wrap.append(help);
      }
      if (spec.inactive) inactiveControls.add(el);
      controls.push(el); parent.append(wrap); return el;
    }
    function num(parent, id, text, owner, key, units, integer = false, changed = change) {
      return field(parent, id, text, owner, key, {type:"number", units, integer}, changed);
    }
    function channelField(parent, id, owner, all = false, changed = change) {
      return field(parent,id,h.t("channel"),owner,"channel",{defaultValue:1,options:[...availableChannels(), ...(all ? ["all"] : [])],
        labels:Object.fromEntries([...availableChannels().map(n=>[n,"CH"+n]),["all",tr("All","全部")]]),conditional:true},changed);
    }

    function lookup(record) {
      const args = record.arguments;
      if (record.action === "configure-tracked-waveform") return {entry:h.entry("tracking"), carrier:args.waveform, raw:args.arguments};
      if (record.action === "configure-output") return {entry:h.entry("output-setup"), carrier:null, raw:args};
      const match = /^configure-(sine|square|ramp|triangle|pulse|dc|noise|prbs)(-list-sweep|-sweep)?$/.exec(record.action);
      if (!match) return null;
      const carrier = match[1];
      const key = match[2] === "-list-sweep" ? "list-sweep" : match[2] ? "frequency-sweep" :
        SettingsEditor.modulation.find(k => args[k] != null) ?? args.burst?.mode ?? carrier;
      return {entry:h.entry(key),carrier,raw:args};
    }
    function makeForm(record) {
      const descriptor = lookup(record);
      if (!descriptor?.entry) return null;
      const {entry, carrier, raw} = descriptor;
      const values = SettingsEditor.defaults(entry,carrier);
      Object.assign(values,clone(raw));
      if (raw.load != null) values.load = workflowChoiceToken(String(raw.load));
      if (raw.high_level_v !== undefined) values.voltage_form = "levels";
      if (raw.leading_edge_s !== undefined) values.edge_form = "independent";
      if (entry.category === "modulation") Object.assign(values, raw[entry.key]);
      if (entry.category === "burst") Object.assign(values, raw.burst);
      if (entry.key === "tracking") {
        const nested = SettingsEditor.modulation.find(k => raw[k] != null) ?? raw.burst?.mode ?? "cw";
        values.tracked_mode = nested;
        Object.assign(values, raw[nested] ?? raw.burst ?? {});
      }
      // Project Core-accepted spellings into the editor's canonical choices.
      // Opening a card must not rewrite the portable document or invalidate Review.
      for (const key of ["trigger_source", "trigger_slope", "spacing", "polarity", "am_type"])
        if (typeof values[key] === "string") values[key] = workflowChoiceToken(values[key]);
      if (typeof values.pattern === "string") values.pattern = workflowChoiceToken(values.pattern).toUpperCase();
      if (raw.trigger_delay_s !== undefined || raw.burst?.trigger_delay_s !== undefined) values.delay_enabled = true;
      if (entry.key === "output-setup") {
        for (const key of SettingsEditor.outputFields) values["update_" + key] = raw[key] !== undefined;
        if (raw.load != null) {
          values.load_mode = values.load === "high-z" ? "high-z" : "resistance";
          if (values.load_mode === "resistance") values.load_ohm = workflowResistance(raw.load);
        }
      }
      values.verify_waveform_readback = false;
      return {entry,carrier,values, channel:raw.channel ?? 1};
    }
    function makeStep(entry, chosen, channel, duration = 1) {
      let a = {};
      if (chosen === "wait") a = {seconds:1};
      else if (chosen === "output") a = {channel:entry.key === "group-output" ? "all" : channel,enabled:false};
      else if (chosen === "read-errors") a = {max_reads:20};
      else if (["status","readback-advanced","list-arbitrary-memory"].includes(chosen)) a = {channel};
      else if (chosen === "configure-frequency-coupling") a = {state:"on",mode:"ratio",reference_channel:1,ratio:1};
      else if (chosen === "configure-voltage-coupling") a = {state:"on"};
      else if (chosen === "update-coupled-frequency") a = {channel,frequency_hz:1000};
      else if (chosen === "update-coupled-voltage") a = {channel,amplitude_vpp:.1,offset_v:0};
      else if (chosen === "configure-tracking") a = {mode:"on",reference_channel:1};
      else if (chosen === "configure-combine") a = {channel,source:"none"};
      else if (chosen === "upload-arbitrary") a = {channel,name:"WAVE_A",path:""};
      else if (chosen === "configure-arbitrary") a = {channel,name:"EXP_RISE",sample_rate_hz:1e6,amplitude_vpp:.1,offset_v:0,load:"50",load_builtin:true};
      else if (chosen === "configure-arbitrary-sequence") a = {channel,document:{version:1,name:"TEST_SEQ",
        sample_rate_hz:1e6,amplitude_vpp:.1,offset_v:0,load:"50",trigger_source:"bus",steps:[{waveform:"WAVE_A",play_control:"once"}]}};
      const record = {id:draft.nextId++, action:chosen, arguments:a, duration_s:duration, expanded:false, valid:true, file:null};
      if (entry && SettingsEditor.isEditor(entry) && (staticWave.has(chosen) || chosen.endsWith("-sweep") ||
          chosen === "configure-output" || chosen === "configure-tracked-waveform")) {
        const carrier = SettingsEditor.carriers(entry,model())[0] ??
          chosen.match(/^configure-(sine|square|ramp|triangle|pulse|dc|noise|prbs)/)?.[1] ?? "sine";
        const values = SettingsEditor.defaults(entry,carrier);
        if (entry.key === "output-setup") values.update_load = true;
        record.form = {entry,carrier,values,channel};
        commitForm(record);
      }
      return record;
    }
    function commitForm(record) {
      const form = record.form;
      const request = SettingsEditor.payload(form.entry,form.carrier,form.values,model(),mode(),action === software ? form.channel : ch());
      record.valid = Boolean(request);
      if (!request) return;
      const args = clone(request.args);
      delete args.verify_waveform_readback;
      // Dry-run hides execution-only verification controls. Keep an explicitly
      // imported Core option when editing an unrelated advanced parameter.
      if (mode() === "dry-run" && SettingsEditor.isAdvanced(form.entry)
          && Object.hasOwn(record.arguments,"verify_readback"))
        args.verify_readback = form.values.verify_readback;
      // Live hides the normal delay editor, not an imported explicit delay.
      if (mode() === "live" && form.values.delay_enabled) {
        if (Object.hasOwn(record.arguments, "trigger_delay_s"))
          args.trigger_delay_s = form.values.trigger_delay_s;
        if (args.burst && Object.hasOwn(record.arguments.burst ?? {}, "trigger_delay_s"))
          args.burst.trigger_delay_s = form.values.trigger_delay_s;
      }
      if (action !== software) delete args.channel;
      record.action = request.action;
      record.arguments = args;
    }
    function importStep(entry, duration, owner=draft) {
      return {id:owner.nextId++, action:entry.action, arguments:clone(entry.arguments ?? {}),
        duration_s:duration ?? 1,expanded:false,valid:true,file:null};
    }
    function stepTitle(record, includeDuration = true) {
      const desc = lookup(record);
      const item = desc?.entry;
      const a = record.arguments;
      const carrier = desc?.carrier && h.entry(desc.carrier);
      const title = item ? h.localized(item) + (item.category !== "waveform" && desc.carrier ? " · " + (carrier?h.localized(carrier):desc.carrier) : "")
        : record.action === "wait" ? tr("Wait","等待")
          : record.action === "output" ? (a.enabled ? h.t("turnOn") : h.t("turnOff"))
            : h.actionLabel(record.action);
      const channel = a.channel ?? a.arguments?.channel ?? (channelActions.has(record.action) || item ? 1 : null);
      return title + (action === software && channel != null ? " · " + (channel === "all" ? tr("All","全部") : "CH"+channel) : "")
        + (action !== software ? (includeDuration ? " · " + record.duration_s + " s" : "") : record.action === "wait" ? " · " + a.seconds + " s" : "");
    }
    function editorFields(parent, record, prefix) {
      record.form ??= makeForm(record);
      const f = record.form;
      if (!f) return;
      let duty = null;
      const updateDuty = () => { if (duty) duty.textContent = h.t("dutyDerived") + ": " + SettingsEditor.pulseDuty(f.values); };
      const changed = (focus, key, old) => {
        // Match the top-level Voltage range selection without changing the
        // shared payload's paired-bound validation or the portable document.
        if (f.entry.key==="output-setup" && key==="update_voltage_limit_low")
          f.values.update_voltage_limit_high=f.values.update_voltage_limit_low;
        if (key) SettingsEditor.convertForm(f.values,key,old);
        commitForm(record); updateDuty(); change(focus);
        const summary = document.getElementById(prefix+"-summary");
        if (summary) summary.textContent = (draft.steps.indexOf(record)+1)+" · "+stepTitle(record);
      };
      if (action === software) channelField(parent,prefix+"-channel",f,false,(focus)=>{commitForm(record);change(focus);});
      if (SettingsEditor.isAdvanced(f.entry) || f.entry.key === "tracking") {
        field(parent,prefix+"-carrier",h.t("carrier"),f,"carrier",
          {options:SettingsEditor.carriers(f.entry,model()),conditional:true},(focus)=>{commitForm(record);change(focus);});
      }
      const channel=action === software ? f.channel : ch();
      const specs=f.entry.key==="output-setup"
        ? SettingsEditor.outputEditorFields(f.entry,f.values,model(),mode(),channel)
        : SettingsEditor.fields(f.entry,f.carrier,f.values,model(),mode(),channel);
      let choices=null, sharedHelpId=null;
      if (f.entry.key==="output-setup") {
        const group=node("div",null,"editor-full output-update-group");
        choices=node("div",null,"row output-update-choices");
        const help=node("small",h.fieldHelp({key:"output_update_group"}),"field-help");
        sharedHelpId=prefix+"-output-update-help"; help.id=sharedHelpId;
        group.append(node("p",tr("Select settings to modify","選擇要修改的設定")),choices,help);
        parent.append(group);
      }
      for (const spec of specs) {
        if (spec.key === "verify_waveform_readback") continue;
        if (spec.type === "list") {
          const list = f.values[spec.key], part = node("div",null,"editor-full editor-list");
          const toolbar = node("div",null,"row editor-list-toolbar");
          const listLabel=SettingsEditor.fixedLabel(label(spec.key),spec.units);
          toolbar.append(node("h4",listLabel),node("span",list.length+" / "+spec.length[1],"muted"));
          const table = node("table",null,"editor-list-table");
          const head = node("thead"), header = node("tr"), body = node("tbody");
          for (const title of ["#",listLabel,tr("Actions","操作")]) header.append(node("th",title));
          head.append(header); table.append(head,body);
          const scroll = node("div",null,"table-scroll"); scroll.append(table);
          const help = node("p",h.fieldHelp(spec),"field-help");
          help.id = prefix+"-"+spec.key+"-help";
          for (const [i] of list.entries()) {
            const row = node("tr",null,"editor-point");
            const cell = node("td"), actionCell = node("td"), actions = node("div",null,"row");
            const title = listLabel+" "+(i+1);
            field(cell,prefix+"-"+spec.key+"-"+i,title,list,i,
              {type:"number",units:spec.units,sharedHelpId:help.id},changed);
            button(actions,prefix+"-list-up-"+i,h.t("moveUp"),()=>{[list[i-1],list[i]]=[list[i],list[i-1]];commitForm(record);change(prefix+"-"+spec.key+"-"+(i-1));},()=>i===0);
            button(actions,prefix+"-list-down-"+i,h.t("moveDown"),()=>{[list[i+1],list[i]]=[list[i],list[i+1]];commitForm(record);change(prefix+"-"+spec.key+"-"+(i+1));},()=>i===list.length-1);
            button(actions,prefix+"-list-remove-"+i,h.t("removePoint"),()=>{list.splice(i,1);commitForm(record);change(prefix+"-list-add");},()=>list.length<=spec.length[0]);
            actionCell.append(actions); row.append(node("td",String(i+1)),cell,actionCell); body.append(row);
          }
          button(toolbar,prefix+"-list-add",h.t("addPoint"),()=>{list.push(list.at(-1)??1000);commitForm(record);change(prefix+"-"+spec.key+"-"+(list.length-1));},()=>list.length>=spec.length[1]);
          part.append(toolbar,scroll,help); parent.append(part); continue;
        }
        if (choices && spec.key==="update_voltage_limit_high") continue;
        const name=choices && spec.key==="update_voltage_limit_low" ? tr("Voltage range","電壓範圍")
          : choices && spec.key==="update_polarity" ? tr("Output polarity","輸出極性")
          : spec.key.startsWith("update_") ? (choices?"":h.t("updateField")+": ")+label(spec.key.slice(7))
          : spec.bits ? tr("Count (bits)","計數（位元）") : label(spec.key);
        if (choices && spec.type==="check" && spec.key.startsWith("update_"))
          field(choices,prefix+"-"+spec.key,name,f.values,spec.key,{...spec,sharedHelpId},changed);
        else field(parent,prefix+"-"+spec.key,name,f.values,spec.key,spec,changed);
      }
      if (mode() === "live" && f.values.delay_enabled &&
          (Object.hasOwn(record.arguments, "trigger_delay_s") ||
           Object.hasOwn(record.arguments.burst ?? {}, "trigger_delay_s"))) {
        note(parent, tr("Imported explicit trigger delay is not admitted in Live: ",
          "Live 不允許匯入的明確觸發延遲：") + f.values.trigger_delay_s + " s");
        field(parent,prefix+"-delay_enabled",label("delay_enabled"),f.values,"delay_enabled",
          {type:"check",conditional:true},changed);
      }
      if (f.carrier === "pulse") {
        duty = node("p",null,"muted editor-full"); duty.id=prefix+"-duty"; parent.append(duty); updateDuty();
      }
    }
    function directFields(parent, record, prefix) {
      const a=record.arguments, op=record.action;
      const refresh = (focus) => { change(focus); const title=document.getElementById(prefix+"-summary"); if(title) title.textContent=(draft.steps.indexOf(record)+1)+" · "+stepTitle(record); };
      const text=(key,name)=>field(parent,prefix+"-"+key,name,a,key,{},refresh);
      const number=(key,name,units,integer=false,defaultValue)=>field(parent,prefix+"-"+key,name,a,key,
        {type:"number",units,integer,defaultValue},refresh);
      const select=(key,name,options,conditional=false,defaultValue)=>field(parent,prefix+"-"+key,name,a,key,{options,conditional,defaultValue},refresh);
      if (channelActions.has(op)) {
        const groupAllowed=op==="output" && availableChannels().length===2 && mode()!=="live";
        channelField(parent,prefix+"-channel",a,groupAllowed,(focus)=>{
          if(op==="upload-arbitrary" && record.file) {
            // A staged input is scoped to its original channel. The old
            // reference is discarded explicitly; it cannot authorize a new one.
            return retireAndRedraw(record,focus,focus);
          }
          if(op==="configure-combine" && a.source==="ch"+a.channel) a.source="none";
          refresh(focus);
        });
      }
      if(op==="wait") number("seconds",tr("Wait seconds","等待秒數"),seconds);
      else if(op==="read-errors") {
        number("max_reads",tr("Maximum reads","最多讀取次數"),null,true,20);
        note(parent,tr("Executing this step drains error queue entries (Dry-run only plans).","執行此步驟會消耗錯誤佇列項目（Dry-run 僅規劃）。"));
      }
      else if(op==="output") select("enabled",tr("Output state","輸出狀態"),[true,false]);
      else if(op==="configure-frequency-coupling" || op==="configure-voltage-coupling") {
        field(parent,prefix+"-state",tr("State","狀態"),a,"state",{options:["on","off"],conditional:true},focus=>{
          if(a.state==="off"){delete a.mode;delete a.reference_channel;delete a.ratio;delete a.offset_hz;}
          else if(op==="configure-frequency-coupling"){a.mode="ratio";a.reference_channel=1;a.ratio=1;}
          refresh(focus);
        });
        if(op==="configure-frequency-coupling" && a.state==="on"){
          select("reference_channel",tr("Reference channel","參考通道"),availableChannels(),false,1);
          field(parent,prefix+"-mode",tr("Mode","模式"),a,"mode",{options:["ratio","offset"],conditional:true},focus=>{
            if(a.mode==="ratio"){delete a.offset_hz;a.ratio=1;}else{delete a.ratio;a.offset_hz=0;}refresh(focus);
          });
          if(a.mode==="ratio") number("ratio",tr("Ratio","比例")); else number("offset_hz",tr("Offset","差值"),hz);
        }
      } else if(op==="update-coupled-frequency") number("frequency_hz",label("frequency_hz"),hz);
      else if(op==="update-coupled-voltage") {number("amplitude_vpp",label("amplitude_vpp"),vpp);number("offset_v",label("offset_v"),volts);}
      else if(op==="configure-tracking") {select("mode",tr("Tracking","追蹤"),["off","on","invert"]);select("reference_channel",tr("Reference channel","參考通道"),availableChannels(),false,1);}
      else if(op==="configure-combine") select("source",tr("Source channel","來源通道"),["none",...availableChannels().filter(n=>n!==a.channel).map(n=>"ch"+n)]);
      else if(op==="upload-arbitrary") {
        text("name",tr("Segment name","波形名稱"));
        note(parent,tr("CSV reference: ","CSV 參照：")+(a.path||"—"));
        fileInput(parent,prefix+"-csv",tr("Select and inspect CSV","選擇並檢查 CSV"),".csv,text/csv",async (file,source)=>{
          const channel=a.channel??1;
          // Selection revokes the previous binding even if inspection fails.
          // Release before receipt so replacement also works at the staging cap.
          source.draft.review=null;
          source.draft.reviewError=null;
          a.path=file.name;
          await retireFile(record);
          // Keep a discard-only handle before sending bytes. Reconciliation
          // fences late receipt after a lost response; never replay the upload.
          const receipt="receipt-"+crypto.randomUUID().replaceAll("-","");
          record.file={token:receipt,revision:source.revision,channel,name:file.name,retired:true};
          try {
            const received=await h.api("/api/arbitrary/files/workflow-csv/"+channel+
              "?revision="+source.revision+"&receipt="+receipt,file);
            record.file={token:received.file_token,revision:source.revision,channel,name:file.name,inspection:received.inspection};
          } catch(error) {
            if(!error.ambiguous)record.file=null;
            throw error;
          }
        });
        if(record.file?.revision===revision) {
          if(record.file.retired)note(parent,tr("Previous CSV is not authorized. Retry discard or reselect.","先前的 CSV 已失去授權；請重試捨棄或重新選取。"));
          else note(parent,record.file.name+" · "+tr("Samples","樣本")+" "+record.file.inspection.sample_count);
          button(parent,prefix+"-discard",tr("Discard staged file","捨棄暫存檔"),()=>
            retireAndRedraw(record,prefix+"-discard",prefix+"-csv"));
        } else note(parent,tr("Re-select the CSV before Run; imported paths are never opened.","執行前請重新選取 CSV；不會開啟匯入的路徑。"));
      } else if(op==="configure-arbitrary") {
        text("name",tr("Segment or built-in name","波形或內建名稱"));
        field(parent,prefix+"-builtin",tr("Load built-in","載入內建"),a,"load_builtin",{type:"check"},refresh);
        playback(parent,a,prefix,refresh);
      } else if(op==="configure-arbitrary-sequence") native(parent,record,prefix,refresh);
    }
    function playback(parent,a,prefix,refresh,loadId=prefix+"-load") {
      const maxRate=model()?.capabilities?.max_arbitrary_sample_rate_hz;
      field(parent,prefix+"-sample_rate_hz",label("sample_rate_hz"),a,"sample_rate_hz",
        {type:"number",units:sampleRates,range:maxRate == null ? undefined : [1e-6,maxRate]},refresh);
      num(parent,prefix+"-amplitude_vpp",label("amplitude_vpp"),a,"amplitude_vpp",vpp,false,refresh);
      field(parent,prefix+"-offset_v",label("offset_v"),a,"offset_v",{type:"number",units:volts,defaultValue:0},refresh);
      field(parent,loadId,label("load"),a,"load",{defaultValue:"50",displayValue:value=>workflowChoiceToken(String(value)),
        options:["50","high-z"],labels:{"50":"50 Ω","high-z":"High Z"}},refresh);
    }
    function native(parent,record,prefix,refresh) {
      const a=record.arguments, doc=a.document;
      const part=section(parent,tr("Native sequence playback","原生序列播放"));
      part.className += " editor-full";
      const fields=node("div",null,"fields"); part.append(fields);
      field(fields,prefix+"-native-name",tr("Name","名稱"),doc,"name",{},refresh);
      playback(fields,doc,prefix+"-native",refresh,prefix+"-native-load-value");
      field(fields,prefix+"-native-trigger",tr("Trigger source","觸發來源"),doc,"trigger_source",{options:["bus","external"],conditional:true},focus=>{
        if(doc.trigger_source==="external")doc.trigger_slope??="positive";else delete doc.trigger_slope;refresh(focus);
      });
      if(doc.trigger_source==="external")field(fields,prefix+"-native-slope",tr("Trigger slope","觸發邊緣"),doc,"trigger_slope",{defaultValue:"positive",options:["positive","negative"]},refresh);
      const toolbar=node("div",null,"row editor-list-toolbar"); part.append(toolbar);
      fileInput(toolbar,prefix+"-native-load",tr("Load native JSON","載入原生 JSON"),".json,application/json",async (file,source)=>{
        const result=await h.api("/api/arbitrary/files/sequence/"+(a.channel??1)+"?revision="+source.revision,file);
        if(ctx()?.revision!==source.revision)return false;
        if(!window.confirm(tr("Replace the current native sequence draft with this document?",
          "以此文件取代目前原生序列草稿？")))return false;
        a.document=result.document;
      });
      toolbar.append(node("span",doc.steps.length+" / 512","muted"));
      for(const [i,step] of doc.steps.entries()){
        const row=node("div",null,"stage4-step"), stepFields=node("div",null,"fields"); row.append(stepFields);
        field(stepFields,prefix+"-native-wave-"+i,tr("Waveform name","波形名稱")+" "+(i+1),step,"waveform",{},refresh);
        field(stepFields,prefix+"-native-control-"+i,tr("Play control","播放控制"),step,"play_control",
          {options:["once","repeat","onceWaitTrig","repeatTilTrig"],conditional:true},focus=>{
            if(step.play_control==="repeat")step.repeat_count??=2;else delete step.repeat_count;refresh(focus);
          });
        if(step.play_control==="repeat")num(stepFields,prefix+"-native-repeat-"+i,tr("Repeat count","重複次數"),step,"repeat_count",null,true,refresh);
        const buttonsRow=node("div",null,"row");
        button(buttonsRow,prefix+"-native-up-"+i,h.t("moveUp"),()=>{[doc.steps[i-1],doc.steps[i]]=[doc.steps[i],doc.steps[i-1]];refresh(prefix+"-native-wave-"+(i-1));},()=>i===0);
        button(buttonsRow,prefix+"-native-down-"+i,h.t("moveDown"),()=>{[doc.steps[i+1],doc.steps[i]]=[doc.steps[i],doc.steps[i+1]];refresh(prefix+"-native-wave-"+(i+1));},()=>i===doc.steps.length-1);
        button(buttonsRow,prefix+"-native-remove-"+i,h.t("removePoint"),()=>{doc.steps.splice(i,1);refresh(prefix+"-native-add");},()=>doc.steps.length<=1);
        row.append(buttonsRow);part.append(row);
      }
      button(toolbar,prefix+"-native-add",tr("Add native step","新增原生步驟"),()=>{doc.steps.push({waveform:"",play_control:"once"});refresh(prefix+"-native-wave-"+(doc.steps.length-1));},()=>doc.steps.length>=512);
      note(part,tr("Native sequence creation requires one software loop; names may refer to an earlier upload step.","建立原生序列須使用一次軟體循環；名稱可參照前面的上傳步驟。"));
    }

    async function retireFile(record) {
      const file=record.file;
      if(!file)return;
      // Keep a cleanup reference after a refused/uncertain discard, but never
      // use it to review or submit. A later explicit discard can retry.
      file.retired=true;
      try {
        if(file.revision===ctx()?.revision && file.token)
          await h.api("/api/arbitrary/discard",{revision:file.revision,channel:file.channel,file_token:file.token});
      } catch(error) {
        if(error.message==="invalid_file_token"){
          record.file=null;
          return;
        }
        if(["file_cleanup_error","stale_host"].includes(error.message))record.file=null;
        throw error;
      }
      record.file=null;
    }
    async function retireAndRedraw(record,originId,targetId) {
      const current=draft, currentRevision=revision;
      const origin=document.getElementById(originId);
      const hadFocus=document.activeElement===origin || document.activeElement===document.body;
      change();
      await h.perform(()=>retireFile(record),()=>{});
      // perform releases its pending lock in finally. Restore focus only
      // afterwards, and only in the same draft/context, without stealing it.
      if(draft===current && ctx()?.revision===currentRevision)
        h.redrawFile(origin,hadFocus,targetId);
    }
    function fileInput(parent,id,text,accept,handler) {
      const label=node("label"),input=node("input");
      input.id=id;input.type="file";input.accept=accept;
      const help=node("small",accept.startsWith(".csv")
        ? tr("Select a CSV to inspect before explicit upload.","選擇 CSV，明確上傳前先檢查。")
        : tr("Load portable JSON into the local editor; no execution.","將可攜式 JSON 載入本地編輯器；不會執行。"),"field-help");
      help.id="help-"+id;input.setAttribute("aria-describedby",help.id);
      if(!accept.startsWith(".csv")){label.className="native-json-picker";input.className="sr-only";}
      label.append(node("span",text),input,help);parent.append(label);controls.push(input);
      const currentDraft=draft, currentRevision=revision;
      const source={draft:currentDraft,revision:currentRevision,action,channel:ch()};
      input.addEventListener("change",async()=>{
        const file=input.files?.[0];input.value="";
        if(!file||h.lock()||ctx()?.revision!==currentRevision)return;
        const hadFocus=document.activeElement===input || document.activeElement===document.body;
        await h.perform(async()=>{
          const changed=await handler(file,source);
          if(changed!==false){currentDraft.review=null;currentDraft.reviewError=null;}
        },()=>{});
        if(draft===currentDraft && ctx()?.revision===currentRevision) h.redrawFile(input,hadFocus);
      });
    }

    function choiceList() {
      const allowed=new Set(model()?.software_sequence_actions??[]);
      const result=[];
      for(const entry of h.entries()){
        if(entry.category==="workflows")continue;
        if(action!==software && !["waveform","modulation","burst"].includes(entry.category))continue;
        let candidates=entry.actions.filter(op=>allowed.has(op) && (action===software||staticWave.has(op)));
        if(!candidates.length)continue;
        if(["waveform","modulation","burst","sweep"].includes(entry.category)){
          const carriers=SettingsEditor.carriers(entry,model());
          const op=SettingsEditor.action(entry,carriers[0]);
          result.push({entry,op:op??candidates[0],id:entry.key,title:h.localized(entry),category:entry.category});
        } else {
          for(const op of candidates) result.push({entry,op,id:entry.key+":"+op,
            title:candidates.length===1?h.localized(entry):h.localized(entry)+" · "+op,category:entry.category});
        }
      }
      if(action===software && allowed.has("wait"))result.push({entry:null,op:"wait",id:"wait",title:tr("Wait","等待"),category:"wait"});
      return result;
    }
    function choiceReason(item) {
      if(item.entry?.key==="group-output" && availableChannels().length!==2)return h.t("unsupportedModel");
      if(item.entry?.category==="dual-channel" && item.op!=="phase-sync" && availableChannels().length!==2)return h.t("unsupportedModel");
      const metadata=model()?.settings_metadata?.operations;
      if(mode()==="live" && (["arbitrary","dual-channel"].includes(item.category) || item.op==="phase-sync" ||
          metadata?.[item.op]?.product_live==="not_admitted"))return h.t("notAdmitted");
      if(item.entry && SettingsEditor.isEditor(item.entry) && SettingsEditor.isAdvanced(item.entry)
        && !SettingsEditor.carriers(item.entry,model()).length)return h.t("unsupportedModel");
      if(item.op!=="wait" && metadata && !metadata[item.op])return h.t("unsupportedModel");
      return "";
    }
    function chooser(parent,single=false){
      const part=node("div",null,"workflow-step-chooser");
      part.append(node("h3",tr(single?"Choose waveform":"Add step",single?"選擇波形":"新增步驟")));
      parent.append(part);
      const options=choiceList();
      const cats=[...new Set(options.map(item=>item.category))];
      if(!cats.includes(draft.category))draft.category=cats[0]??"waveform";
      const fields=node("div",null,"fields");
      field(fields,"workflow-action-category",tr("Category","分類"),draft,"category",{options:cats,
        labels:Object.fromEntries(cats.map(id=>[id,id==="wait"?tr("Wait","等待"):h.categoryLabel(id)])),conditional:true},focus=>h.redraw(focus));
      part.append(fields);
      const list=node("div",null,"workflow-action-list");part.append(list);
      for(const item of options.filter(x=>x.category===draft.category)){
        const reason=choiceReason(item);
        const el=button(list,"workflow-add-"+item.id,item.title+(reason?" · "+reason:""),()=>{
          const next=makeStep(item.entry,item.op,ch());
          if(single){next.duration_s=draft.steps[0]?.duration_s??1;next.expanded=true;draft.steps=[next];}else draft.steps.push(next);
          change("workflow-step-"+next.id+"-summary");
        },()=>Boolean(reason)||(!single&&draft.steps.length>=limit()));
        el.title=reason;
      }
    }
    function limit(){return action===software?250:action===waveSequence?62:1;}
    function loopCount(){return action===software?(draft.loop?draft.loopCount:1):1;}
    function move(index,delta){
      const next=index+delta;
      [draft.steps[index],draft.steps[next]]=[draft.steps[next],draft.steps[index]];
      change("workflow-step-"+draft.steps[next].id+"-summary");
    }
    function renderSteps(parent) {
      for(const [index,record] of draft.steps.entries()){
        const prefix="workflow-step-"+record.id;
        const wrapper=node("div",null,"workflow-step-wrap");
        const card=node("details",null,"stage4-step workflow-step");card.id=prefix;card.open=record.expanded;
        const title=node("summary",(index+1)+" · "+stepTitle(record));title.id=prefix+"-summary";card.append(title);
        const content=node("div",null,"fields");
        const build=()=>{
          content.replaceChildren();
          if(action!==software)num(content,prefix+"-duration",tr("Duration","持續時間"),record,"duration_s",seconds,false,()=>{change();title.textContent=(index+1)+" · "+stepTitle(record);});
          if(lookup(record))editorFields(content,record,prefix);
          else directFields(content,record,prefix);
          update();
        };
        card.addEventListener("toggle",()=>{
          if(document.getElementById(prefix)!==card)return;
          record.expanded=card.open;
          if(card.open && !content.children.length)build();
        });
        card.append(content);
        if(card.open)build();
        if(action!==timed){
          const row=node("div",null,"row");
          button(row,prefix+"-up",h.t("moveUp"),()=>move(index,-1),()=>index===0);
          button(row,prefix+"-down",h.t("moveDown"),()=>move(index,1),()=>index===draft.steps.length-1);
          button(row,prefix+"-remove",tr("Remove step","刪除步驟"),async()=>{
            const current=draft, currentRevision=revision;
            const next=current.steps[index+1]??current.steps[index-1];
            const target=next?"workflow-step-"+next.id+"-summary":"workflow-action-category";
            if(!record.file){
              current.steps.splice(index,1);
              change(target);
              return;
            }
            const origin=document.getElementById(prefix+"-remove");
            const hadFocus=document.activeElement===origin || document.activeElement===document.body;
            let removed=false;
            change();
            await h.perform(async()=>{
              await retireFile(record);
              current.steps.splice(index,1);
              removed=true;
            },()=>{});
            if(draft===current && ctx()?.revision===currentRevision)
              h.redrawFile(origin,hadFocus,removed?target:prefix+"-summary");
          });
          wrapper.append(card,row);
        }else wrapper.append(card);
        parent.append(wrapper);
      }
    }

    function documentErrorText(error) {
      const index = error.details?.failed_step?.step;
      // Display descriptive Core capability metadata, not a second validator.
      const range = model()?.settings_metadata?.limits?.frequency_hz;
      const rate = model()?.capabilities?.max_arbitrary_sample_rate_hz;
      const rampMax = model()?.settings_metadata?.limits?.ramp_triangle_max_frequency_hz;
      // Only show the shared model range for operations using that range.
      // Modulation shape, FSK carrier and FM deviation have additional Core limits.
      const sharedRange=["sine_frequency_range","carrier_frequency_range","sweep_frequency_range",
        "list_frequency_range","noise_bandwidth_range"].includes(error.reason);
      const minimum=error.reason==="noise_bandwidth_range" ? 0.001 : range?.[0];
      const limit = sharedRange && range?.length===2 && range.every(finite)
        ? minimum+" Hz – "+range[1]/1e6+" MHz"
        : error.reason==="ramp_triangle_frequency_range" && finite(range?.[0]) && finite(rampMax)
          ? range[0]+" Hz – "+rampMax/1e3+" kHz"
          : error.reason==="arbitrary_sample_rate_limit" && finite(rate) ? rate/1e6+" MSa/s" : "";
      return [error.reason==="product_live_feature"?"":h.t(error.message),
        error.reason?h.t("reason_"+error.reason)+(limit?" ("+limit+")":""):"",
        Number.isInteger(index)&&index>0?tr("Step ","步驟 ")+index:""].filter(Boolean).join(" · ");
    }
    function documentForSave() {
      if(!draft.steps.length || draft.steps.some(s=>!s.valid))return null;
      const wave = s => ({action:s.action,arguments:clone(s.arguments)});
      if(action===timed)return wave(draft.steps[0]);
      if(action===waveSequence)return draft.steps.map(s=>({waveform:wave(s),duration_s:s.duration_s}));
      if(action===software)return {version:1,loop_count:loopCount(),steps:draft.steps.map(wave)};
      return null;
    }
    function payload(){
      if(!draft)return null;
      const channel=ch();
      if(action===quick)return {channel,preset:draft.preset};
      if(action==="run-output-cycle")return {channel,on_s:draft.on_s,off_s:draft.off_s,cycles:draft.cycles};
      if(action==="run-amplitude-ramp")return {channel,start_vpp:draft.start_vpp,stop_vpp:draft.stop_vpp,step_vpp:draft.step_vpp,dwell_s:draft.dwell_s,frequency_hz:draft.frequency_hz};
      if(action==="run-frequency-step")return {channel,start_frequency_hz:draft.start_frequency_hz,stop_frequency_hz:draft.stop_frequency_hz,frequency_step_hz:draft.frequency_step_hz,dwell_s:draft.dwell_s,
        amplitude_vpp:draft.amplitude_vpp,offset_v:draft.offset_v,load:draft.load};
      const document=documentForSave();
      if(!document)return null;
      if(action===timed)return {channel,waveform:document,duration_s:draft.steps[0].duration_s};
      if(action===waveSequence)return {channel,waveforms:document};
      if(!Number.isInteger(document.loop_count)||document.loop_count<1||document.loop_count>10000||document.steps.length*document.loop_count>1000000)return null;
      const bindings={};
      for(const [i,s] of draft.steps.entries())if(s.action==="upload-arbitrary"){
        if(s.file?.revision!==revision||!s.file?.token||s.file.retired||s.file.channel!==(s.arguments.channel??1))return null;
        bindings[String(i+1)]=s.file.token;
      }
      return {document,file_bindings:bindings};
    }
    function validNumbers(value){
      if(typeof value==="number")return finite(value);
      if(Array.isArray(value))return value.every(validNumbers);
      if(value&&typeof value==="object")return Object.values(value).every(validNumbers);
      return value!=="";
    }
    // Locate the first locally incomplete value, even in a collapsed card.
    // This is presentation only; Core still validates all parameter ranges.
    function invalidField(value){
      if(value && typeof value==="object"){
        for(const [key,item] of Object.entries(value)){
          if(!validNumbers(item))return [key,...invalidField(item)];
        }
      }
      return [];
    }
    function fieldName(key,op){
      const names={
        duration_s:tr("Duration","持續時間"),on_s:tr("ON duration","ON 時間"),
        off_s:tr("OFF duration","OFF 時間"),cycles:tr("Cycles","循環次數"),
        start_vpp:tr("Start amplitude","起始振幅"),stop_vpp:tr("Stop amplitude","結束振幅"),
        step_vpp:tr("Amplitude step","振幅步進"),frequency_step_hz:tr("Frequency step","頻率步進"),
        seconds:tr("Wait seconds","等待秒數"),max_reads:tr("Maximum reads","最多讀取次數"),
        ratio:tr("Ratio","比例"),offset_hz:tr("Offset","差值"),
        name:op==="upload-arbitrary"?tr("Segment name","波形名稱"):
          op==="configure-arbitrary"?tr("Segment or built-in name","波形或內建名稱"):tr("Name","名稱"),
        waveform:tr("Waveform name","波形名稱"),repeat_count:tr("Repeat count","重複次數"),
        path:tr("CSV reference","CSV 參照"),
      };
      return names[key]??label(key);
    }
    function incompleteReason(value,op){
      const path=invalidField(value);
      const key=path.at(-1);
      const field=key===undefined?"":fieldName(key,op);
      const nativeIndex=path[0]==="document" && path[1]==="steps" ? Number(path[2])+1:null;
      return tr("Correct invalid or missing fields: ","請修正無效或缺漏的欄位：")+
        (nativeIndex?tr("Native step ","原生步驟 ")+nativeIndex+" · ":"")+field;
    }
    function inputState(){
      const value=payload();
      if(value && validNumbers(value))return {value,reason:""};
      const problem=reason=>({value:null,reason});
      if(!draft)return problem("");
      const stepReason=(index,reason)=>problem(tr("Step ","步驟 ")+(index+1)+" · "+reason);
      if([timed,waveSequence,software].includes(action) && !draft.steps.length)
        return problem(tr("Add at least one step before Review.","檢查前請至少新增一個步驟。"));
      for(const [index,step] of draft.steps.entries()){
        if(!step.valid){
          const f=step.form;
          const invalid=f ? SettingsEditor.fields(f.entry,f.carrier,f.values,model(),mode(),
            action===software?f.channel:ch()).filter(spec=>!SettingsEditor.valid(spec,f.values[spec.key]))
            .map(spec=>label(spec.key)) : [];
          return stepReason(index,invalid.length
            ? tr("Correct invalid or missing fields: ","請修正無效或缺漏的欄位：")+invalid.join(", ")
            : tr("Correct incompatible waveform or output settings.","請修正不相容的波形或輸出設定。"));
        }
        if(action===software && step.action==="upload-arbitrary" &&
            (step.file?.revision!==revision||!step.file?.token||step.file.retired||step.file.channel!==(step.arguments.channel??1)))
          return stepReason(index,tr("Select a valid CSV before Review.","檢查前請選取有效的 CSV。"));
        if(!validNumbers(step.arguments))
          return stepReason(index,incompleteReason(step.arguments,step.action));
        if(action!==software && !validNumbers(step.duration_s))
          return stepReason(index,incompleteReason({duration_s:step.duration_s},step.action));
      }
      if(action===software && (!Number.isInteger(loopCount())||loopCount()<1||loopCount()>10000))
        return problem(h.t("reason_workflow_loops"));
      if(action===software && draft.steps.length*loopCount()>1000000)
        return problem(h.t("reason_workflow_units"));
      if(value && !validNumbers(value))return problem(incompleteReason(value,action));
      return problem(tr("Complete the required parameters before Review.","檢查前請填妥必要參數。"));
    }
    function inputPayload(){return inputState().value;}
    function reviewCurrent(){
      const value=inputPayload();
      return value && draft.review?.revision===revision && draft.review?.key===JSON.stringify(value)?draft.review.result:null;
    }
    function executionReason(){
      const reason=h.reason();
      if(reason)return h.t(reason);
      if(mode()==="live"){
        const resourceReason=h.liveResourceReason();
        if(resourceReason)return h.t(resourceReason)+" "+tr("Submit and identify the resource before running.","執行前請提交並識別資源。");
      }
      const input=inputState();
      if(!input.value)return input.reason;
      const result=reviewCurrent();
      if(!result)return tr("Review the current draft before running.","執行前請先檢查目前草稿。");
      if(mode()==="live" && result.writes && !ctx()?.authorized)return h.t("live_write_not_authorized");
      if(mode()!=="dry-run" && result.writes){
        const relationshipReason=h.workflowRelationshipReason(result.steps??[]);
        if(relationshipReason)return h.t(relationshipReason);
        if(action===software && mode()==="simulate"){
          // Review binds this exact document, including nested creation arguments.
          // Only the first state-changing step can use the initial observation;
          // earlier reads and waits do not change topology, output or memory.
          const steps=input.value.document.steps;
          const index=steps.findIndex(step=>!["wait","status","readback-advanced",
            "dual-channel-status","list-arbitrary-memory","read-errors"].includes(step.action));
          if(index!==-1){
            const step=steps[index];
            const blocked=h.operationPrecondition(step.action,step.arguments);
            if(blocked)return tr("Step ","步驟 ")+(index+1)+" · "+h.t(blocked);
          }
        }
        // The reviewed plan already identifies controlled channels. Read-only
        // steps do not add an output prerequisite; Core checks unknown states.
        const guarded=new Set();
        for(const step of result.steps??[]){
          const op=step.action;
          if(op==="trigger" || op==="phase-sync" || op==="output" && step.channel==="all"
              || op?.startsWith("configure-") && Array.isArray(step.channels)
              || op?.startsWith("update-coupled-")
              || SettingsEditor.modulation.some(key=>/^ch[12]$/i.test(step[key]?.source??""))){
            availableChannels().forEach(c=>guarded.add(c));
          }else if(Number.isInteger(step.channel) && (op?.startsWith("configure-")
              || ["output","upload-arbitrary","update-sine-amplitude","run-sine-list-sweep-once"].includes(op))){
            guarded.add(step.channel);
          }
        }
        if(action!==software)guarded.add(ch());
        if(result.contains_trigger)availableChannels().forEach(c=>guarded.add(c));
        const on=[...guarded].filter(c=>h.confirmedOutputState(c)==="on");
        if(on.length)return tr("Turn off these outputs before running: ","執行前請先關閉以下輸出：")+on.map(c=>"CH"+c).join(", ");
      }
      return "";
    }
    function reviewedWaveformSettings(step){
      // These are the explicit settings of the accepted document, not readback
      // or inferred defaults. Use the existing labels and engineering units.
      const a=step.arguments;
      const fields=[["frequency_hz","Hz"],["bandwidth_hz","Hz"],["bit_rate_bps","bps"],
        ["amplitude_vpp","Vpp"],["offset_v","V"],["high_level_v","V"],["low_level_v","V"],["voltage_v","V"],
        ["phase_deg","°"],["duty_cycle_percent","%"],["symmetry_percent","%"],["pulse_width_s","s"],
        ["edge_time_s","s"],["leading_edge_s","s"],["trailing_edge_s","s"],["pattern",""]];
      const values=fields.filter(([key])=>a[key]!=null).map(([key,unit])=>
        label(key)+": "+(key==="pattern"?workflowChoiceToken(a[key]).toUpperCase():h.engineeringValue(a[key],unit)));
      if(a.load!=null){
        const load=workflowChoiceToken(String(a.load));
        values.push(label("load")+": "+(load==="high-z"?"High Z":load+" Ω"));
      }
      return values.join(" · ");
    }
    function reviewedAdvancedSettings(step){
      const a=step.arguments;
      const advanced=SettingsEditor.modulation.map(key=>a[key]).find(Boolean)??a.burst;
      if(!advanced)return "";
      const fields=[["source",null],["shape",null],["modulation_frequency_hz","Hz"],
        ["am_type",null],["depth_percent","%"],["deviation_hz","Hz"],["deviation_deg","°"],
        ["hop_frequency_hz","Hz"],["rate_hz","Hz"],["phase_shift_deg","°"],
        ["deviation_s","s"],["amplitude_percent","%"],["start_phase_deg","°"],["count",""],
        ["polarity",null],["trigger_source",null],["period_s","s"],["trigger_timer_s","s"],
        ["trigger_slope",null],["trigger_delay_s","s"]];
      return fields.filter(([key])=>advanced[key]!=null).map(([key,unit])=>{
        const name=key==="count" && step.action==="configure-prbs"
          ? tr("Count (bits)","計數（位元）"):label(key);
        return name+": "+(unit===null?option(workflowChoiceToken(String(advanced[key]))):
          h.engineeringValue(advanced[key],unit));
      }).join(" · ");
    }
    function renderReview(){
      if(!reviewPanel)return;
      const review=reviewCurrent();
      reviewPanel.replaceChildren();
      reviewPanel.append(node("h4",review?tr("Review passed — plan only","檢查通過 — 執行計畫"):
        draft.reviewError?tr("Review failed","檢查失敗"):tr("Review required for current settings","目前設定須先檢查"),"workspace-evidence-heading"));
      if(review) {
        const result=review;
        const fields=node("div",null,"workflow-review-grid");
        const pairs=[
          [tr("Mode","模式"),h.t(mode())],[tr("Model","型號"),model()?.display_name??"—"],
          [tr("Affected channels","受影響通道"),(result.channels??[]).map(n=>"CH"+n).join(", ")||"—"],
        ];
        const add=(en,zh,value)=>pairs.push([tr(en,zh),value]);
        const eng=(n,u)=>h.engineeringValue(n,u);
        if(action===quick) {
          add("Waveform","波形",option(draft.preset));
          add("Preset settings","預設設定","1 kHz · 0.1 Vpp · 0 V · High Z · 0°"+(draft.preset==="square"?" · 50%":""));
          add("Planned output","預計輸出","OFF");
        } else {
          if(action===timed) {
            add("Waveform","波形",stepTitle(draft.steps[0],false));
            const settings=reviewedWaveformSettings(draft.steps[0]);
            if(settings)add("Waveform settings","波形設定",settings);
            const advanced=reviewedAdvancedSettings(draft.steps[0]);
            if(advanced)add("Advanced settings","進階設定",advanced);
            add("Output duration","輸出時間",eng(draft.steps[0].duration_s,"s"));
          } else if(action==="run-output-cycle") {
            add("ON / OFF duration","ON／OFF 時間",eng(draft.on_s,"s")+" / "+eng(draft.off_s,"s"));
            add("Cycles","循環次數",draft.cycles);
          } else if(action==="run-amplitude-ramp") {
            add("Waveform settings","波形設定",option("sine")+" · "+label("frequency_hz")+": "+eng(draft.frequency_hz,"Hz")+" · 0 V · 50 Ω");
            add("Amplitude range","振幅範圍",eng(draft.start_vpp,"Vpp")+" → "+eng(draft.stop_vpp,"Vpp"));
            add("Step / dwell","步進／停留",eng(draft.step_vpp,"Vpp")+" / "+eng(draft.dwell_s,"s"));
          } else if(action==="run-frequency-step") {
            add("Waveform settings","波形設定",option("sine")+" · "+label("amplitude_vpp")+": "+eng(draft.amplitude_vpp,"Vpp")+" · "+
              label("offset_v")+": "+eng(draft.offset_v,"V")+" · "+label("load")+": "+option(draft.load));
            add("Frequency range","頻率範圍",eng(draft.start_frequency_hz,"Hz")+" → "+eng(draft.stop_frequency_hz,"Hz"));
            add("Step / dwell","步進／停留",eng(draft.frequency_step_hz,"Hz")+" / "+eng(draft.dwell_s,"s"));
          } else if(action===waveSequence) {
            add("Waveform steps","波形步驟",draft.steps.length);
          } else {
            add("Steps / Loops","步驟／循環",result.step_count+" / "+result.loop_count);
            add("Execution units","執行單位",result.execution_units);
          }
          // Timed Output already shows the same duration; retain any distinct Core wait.
          if(action!==timed || result.total_wait_seconds!==draft.steps[0].duration_s)
            add("Scheduled wait","排程等待",eng(result.total_wait_seconds,"s"));
          add("Output ON","開啟輸出",result.enables_output?tr("Yes","是"):tr("No","否"));
          if(result.contains_trigger)add("Bus trigger","匯流排觸發",tr("Yes","是"));
        }
        for(const [name,value] of pairs){const p=node("div");p.append(node("span",name,"muted"),node("strong",String(value)));fields.append(p);}
        reviewPanel.append(fields);
        if(action===waveSequence)note(reviewPanel,tr("Reviewed steps: ","已檢查步驟：")+
          draft.steps.map((step,index)=>(index+1)+". "+stepTitle(step,false)+" · "+eng(step.duration_s,"s")).join(" / "));
      }
      if(review?.writes)note(reviewPanel,tr("Controlled outputs must already be OFF. Run may change waveform, output, topology or memory; no automatic restore.","受控輸出必須事先 OFF。執行可能變更波形、輸出、通道關係或記憶體；不自動還原。"));
      if(review?.enables_output)note(reviewPanel,tr("Output ON requires explicit confirmation at Run.","執行時須明確確認 Output ON。"));
      if(review && draft.steps.length){
        // This draft is exactly the one accepted by the current Core review.
        for(const [i,step] of draft.steps.entries()){
          const a=step.arguments, op=step.action;
          let effect=null;
          if(op==="read-errors")effect=tr("Drain error queue entries","消耗錯誤佇列項目");
          else if(op==="upload-arbitrary")effect=tr("Upload CSV segment: ","上傳 CSV 波形：")+a.name;
          else if(op==="configure-arbitrary-sequence")effect=tr("Create native sequence: ","建立原生序列：")+a.document.name;
          else if(op==="configure-arbitrary")effect=(a.load_builtin?
            tr("Load built-in waveform if needed, then select: ","必要時載入內建波形，再選取："):
            tr("Select existing waveform: ","選取既有波形："))+a.name;
          else if(["configure-frequency-coupling","configure-voltage-coupling","configure-tracking","configure-combine",
            "configure-tracked-waveform","update-coupled-frequency","update-coupled-voltage"].includes(op))
            effect=tr("Change channel relationship or coupled settings: ","變更通道關係或耦合設定：")+stepTitle(step);
          else {
            const source=SettingsEditor.modulation.map(key=>a[key]?.source).find(s=>["ch1","ch2"].includes(s));
            if(source)effect=tr("Configure other-channel modulation: ","設定其他通道調變：")+
              source.toUpperCase()+" → "+stepTitle(step);
          }
          const affected=action===software?a.channel:ch();
          if(effect)note(reviewPanel,tr("Step ","步驟 ")+(i+1)+" · "+(Number.isInteger(affected)?"CH"+affected+" · ":"")+effect);
        }
      }
      if(draft.reviewError)note(reviewPanel,documentErrorText(draft.reviewError));
      if(action===software && draft.steps.some(s=>s.action==="upload-arbitrary" && (!s.file?.token||s.file.retired)))
        note(reviewPanel,tr("Select a CSV for every upload step before reviewing.","檢查前請為每個上傳步驟選取 CSV。"));
      if(action===software && loopCount()>1 && draft.steps.some(s=>["upload-arbitrary","configure-arbitrary-sequence"].includes(s.action)))
        note(reviewPanel,tr("Creation steps require one loop.","建立波形或序列須為一次循環。"));
      if(review && draft.steps.some(s=>["configure-arbitrary","configure-arbitrary-sequence"].includes(s.action)))
        note(reviewPanel,tr("Arbitrary waveform references and available memory are not verified by Review.","Review 尚未驗證任意波形參照及可用記憶體容量。"));
      else if(review && draft.steps.some(s=>s.action==="upload-arbitrary"))
        note(reviewPanel,tr("Available Arbitrary memory is not verified by Review.","Review 尚未驗證任意波形可用記憶體容量。"));
      if(mode()==="dry-run")note(reviewPanel,tr("Plan only. No output or simulator state changes.","僅規劃，不變更輸出或模擬器狀態。"));
    }
    function plannedWaits(steps, readValue){
      let value;
      const segments=[];
      for(const step of steps){
        value=readValue(step)??value;
        if(step.action==="wait" && step.seconds>0 && value!=null)
          segments.push({value,duration:step.seconds});
      }
      return segments;
    }
    function workflowChoiceToken(value){
      // Project the workflow's Core-normalized ASCII enum choices into the UI.
      // Match strip/casefold for these choices (including long s and sharp s),
      // not arbitrary strings. Preserve portable requests until edited.
      return typeof value==="string"?value.replace(/^[\p{White_Space}\u001c-\u001f]+|[\p{White_Space}\u001c-\u001f]+$/gu,"")
        .toLowerCase().replace(/ſ/g,"s").replace(/ß/g,"ss"):null;
    }
    function workflowResistance(value){
      // Import already validated the document in Core. Project Python decimal
      // spellings into the numeric field without rewriting the imported JSON.
      const token=workflowChoiceToken(String(value));
      const decimal=token.replace(/\p{Decimal_Number}/gu,digit=>{
        const code=digit.codePointAt(0);
        if(code>=48 && code<=57)return digit;
        // Unicode decimal digits occur in ordered groups of ten, including
        // adjacent groups. Find the beginning of the run to obtain the value.
        let first=code;
        while(/\p{Decimal_Number}/u.test(String.fromCodePoint(first-1)))first--;
        return String((code-first)%10);
      }).replace(/(\d)_(?=\d)/g,"$1");
      return SettingsEditor.scaleDecimal(decimal,1);
    }
    function plannedTriggerLabel(source){
      source=workflowChoiceToken(source);
      if(source==="bus")return tr("BUS trigger required","須由 BUS 觸發");
      if(source==="external")return tr("External trigger required","須由外部觸發");
      if(source==="timer")return tr("Timer trigger","計時器觸發");
      if(source==="immediate")return tr("Immediate trigger","立即觸發");
      return null;
    }
    function plannedWaveLabel(value,step={},includeCarrier=true){
      const carrier=value.replace(/-(list-)?sweep$/, "");
      const entry=h.entry(carrier);
      if(!entry)return "—";
      const parts=includeCarrier?[h.localized(entry)]:[];
      if(value.endsWith("-sweep")){
        if(includeCarrier)parts.push(value.endsWith("-list-sweep")?tr("List sweep","清單掃頻"):tr("Sweep","掃頻"));
        parts.push(plannedTriggerLabel(step.trigger_source));
      }else if(step.burst){
        // A Core plan omits mode; the reviewed tracked-waveform request retains it.
        if(step.burst.mode==="counted" || step.burst.count!=null){
          parts.push(tr("Counted burst","計數突發"),plannedTriggerLabel(step.burst.trigger_source??"immediate"));
        }else{
          parts.push(tr("Gated burst","閘控突發"),tr("External gate required","須有外部閘控訊號"));
        }
      }else{
        const modulation=SettingsEditor.modulation.find(key=>step[key]!=null);
        if(modulation)parts.push(modulation==="am" && workflowChoiceToken(step.am.am_type)==="dssc"?"AM-DSSC":
          modulation==="sum"?tr("Sum modulation","訊號相加調變"):modulation.toUpperCase());
      }
      return parts.filter(Boolean).join(" · ");
    }
    function scheduledTime(value){
      return h.engineeringValue(Number(value.toPrecision(12)),"s");
    }
    function schedulePlot(segments, title, total, describe, levels){
      const figure=node("figure",null,"workflow-plot");
      figure.append(node("figcaption",title));
      const chart=node("div",null,"workflow-plot-chart");
      const scale=node("div",null,"workflow-plot-scale");
      const plot=node("div",null,"workflow-plot-track");
      chart.append(scale,plot);
      if(levels){
        const {min,max,labelValue}=levels;
        scale.append(node("span",labelValue(max)));
        if(max!==min)scale.append(node("span",labelValue(min)));
        plot.className+=" workflow-plot-steps";
      }
      let start=0;
      const values=segments.map(({value,duration},index)=>{
        const segment=node("span",null,"workflow-plot-segment");
        const end=start+duration;
        const description=describe(value,duration,index);
        const time=scheduledTime(start)+" → "+scheduledTime(end);
        segment.title=description+" · "+time;
        segment.style.setProperty("--duration",100*duration/total);
        if(levels){
          const {min,max}=levels;
          const position=n=>max===min?50:100*(max-n)/(max-min);
          const y=position(value), next=position(segments[index+1]?.value??value);
          segment.style.setProperty("--level",y+"%");
          segment.style.setProperty("--next-level",Math.min(y,next)+"%");
          segment.style.setProperty("--rise",Math.abs(next-y)+"%");
        }
        plot.append(segment);
        start=end;
        return description+" ("+time+")";
      });
      plot.setAttribute("role","img");
      plot.setAttribute("aria-label",levels?title+". "+values.join("; "):title);
      const axis=node("div",null,"muted workflow-plot-axis");
      axis.append(node("span",scheduledTime(0)),node("span",scheduledTime(total)));
      chart.append(axis);figure.append(chart);
      previewPanel.append(figure);
      return figure;
    }

    function renderPreview(){
      if(!previewPanel)return;
      const review=reviewCurrent();
      previewPanel.replaceChildren();
      if(!review){
        note(previewPanel,tr("Review the current settings to see the schedule.","檢查目前設定後即可查看排程。"));
        return;
      }
      const steps=review.steps??[];
      const total=review.total_wait_seconds;
      note(previewPanel,tr("Scheduled time excludes communication and unknown trigger waits.",
        "排程時間不包含通訊耗時與未知的觸發等待。"));
      if(action===software){
        if(review.loop_count>1)
          note(previewPanel,tr("First loop shown. Total loops: ","顯示第一次循環。總循環次數：")+review.loop_count);
        note(previewPanel,tr("Trigger conditions describe the planned configuration. A scheduled trigger does not establish playback start or completion.",
          "觸發條件描述計畫中的設定；排程中的觸發操作不代表波形已開始或完成播放。"));
        renderSoftwareTimeline(review,steps);
      }else if(action===waveSequence){
        const segments=plannedWaits(steps,step=>staticWave.has(step.action)?plannedWaveLabel(step.action.slice(10),step):null);
        if(!segments.length)return;
        note(previewPanel,tr("These are output-enable windows, not guaranteed waveform playback durations.",
          "這些區段是開啟輸出的時間窗口，不保證波形實際播放的時長。"));
        if(steps.some(step=>step.burst?.trigger_source==="bus") && !steps.some(step=>step.action==="trigger"))
          note(previewPanel,tr("No BUS trigger is scheduled in this plan.","此計畫未安排 BUS 觸發操作。"));
        const figure=schedulePlot(segments,tr("Waveform schedule","波形排程"),total,
          (value,duration,index)=>(index+1)+". "+value+" · "+scheduledTime(duration));
        const order=node("ol",null,"workflow-waveform-order");
        for(const {value,duration} of segments)
          order.append(node("li",value+" · "+scheduledTime(duration)));
        figure.append(order);
      }else if(action==="run-output-cycle"){
        const cycle=plannedWaits(steps,step=>step.action==="output"?step.enabled:null);
        if(!cycle.length)return;
        const shown=Math.min(3,review.loop_count);
        const segments=Array.from({length:shown},()=>cycle).flat();
        const output=value=>value?"ON":"OFF";
        const end=segments.reduce((sum,segment)=>sum+segment.duration,0);
        schedulePlot(segments,tr("Output schedule","輸出排程"),end,
          (value,duration)=>output(value)+" · "+scheduledTime(duration),
          {min:0,max:1,labelValue:output});
        if(shown<review.loop_count)
          note(previewPanel,tr("First ","前 ")+shown+tr(" cycles shown out of "," 次循環，共 ")+review.loop_count+
            tr(" · Total scheduled time: "," 次 · 總排程時間：")+scheduledTime(total));
      }else{
        const amplitude=action==="run-amplitude-ramp";
        const list=steps.find(step=>step.action==="run-sine-list-sweep-once");
        const segments=amplitude?plannedWaits(steps,step=>step.amplitude_vpp):
          list?.frequencies_hz?.map(value=>({value,duration:list.dwell_s}))??[];
        if(!segments.length)return;
        const values=segments.map(segment=>segment.value);
        const unit=amplitude?"Vpp":"Hz";
        const format=value=>h.engineeringValue(value,unit);
        schedulePlot(segments,amplitude?tr("Amplitude by scheduled time","振幅與排程時間"):
          tr("Frequency by scheduled time","頻率與排程時間"),total,
          (value,duration)=>format(value)+" · "+scheduledTime(duration),
          {min:Math.min(...values),max:Math.max(...values),labelValue:format});
        note(previewPanel,segments.length+tr(" points · Dwell per point: "," 點 · 每點停留：")+scheduledTime(segments[0].duration));
      }
    }

    function renderSoftwareTimeline(review,steps){
      const channels=review.channels??[];
      const state=new Map(channels.map(c=>[c,{output:tr("Unknown","未知"),wave:"—"}]));
      // A combined signal has unknown composite geometry, not an unknown carrier.
      // Keep the underlying carrier so explicit release restores its display.
      const combined=new Set();
      // reviewCurrent() has already matched the complete payload and context revision.
      // Joint Core plans omit nested waveform settings; match the reviewed request
      // by its one-based step number rather than parsing SCPI text.
      const reviewedSteps=inputPayload()?.document?.steps??[];
      let start=0;
      for(const step of steps){
        const selected=step.channel==="all"?channels:[step.channel];
        const ordinary=staticWave.has(step.action)||step.action.startsWith("configure-")&&step.action.endsWith("-sweep");
        let configurationLabel=null;
        if(ordinary){
          configurationLabel=plannedWaveLabel(step.action.slice(10),step);
        }else if(step.action==="configure-tracked-waveform" && step.waveform){
          const request=reviewedSteps[step.step-1];
          const args=request?.arguments;
          const settings=request?.action===step.action && args?.waveform===step.waveform &&
            (args.arguments?.channel??1)===step.channel ? args.arguments : {};
          configurationLabel=plannedWaveLabel(step.waveform,settings);
        }else if(["configure-arbitrary","configure-arbitrary-sequence"].includes(step.action)){
          configurationLabel=[step.name??"—",plannedTriggerLabel(step.trigger_source)].filter(Boolean).join(" · ");
        }
        if(step.action==="output"){
          const output = step.channel==="all" ? step.requested_output_state :
            typeof step.enabled==="boolean" ? (step.enabled?"on":"off") : null;
          for(const c of selected)if(state.has(c))
            state.get(c).output=["on","off"].includes(output)?output.toUpperCase():tr("Unknown","未知");
        } else if(ordinary){
          for(const c of selected)if(state.has(c))state.set(c,{output:"OFF",wave:configurationLabel});
        } else if(step.action==="configure-output" || step.action==="upload-arbitrary"){
          // Output settings and memory upload do not select another waveform.
          // Successful upload requires the selected output to be OFF.
          for(const c of selected)if(state.has(c))state.get(c).output="OFF";
        } else if(["configure-arbitrary","configure-arbitrary-sequence"].includes(step.action)){
          for(const c of selected)if(state.has(c))state.set(c,{output:"OFF",wave:configurationLabel});
        } else if(step.output_state==="off" && Array.isArray(step.channels)){
          // Joint Core plans require OFF on their declared channels. Tracking
          // can copy a carrier; coupling changes settings, not its function.
          for(const c of step.channels)if(state.has(c)){
            const info=state.get(c);
            info.output="OFF";
            if(step.action==="configure-tracked-waveform")info.wave=configurationLabel??"—";
            else if(step.action==="configure-combine" && c===step.channel){
              if(step.source==="none")combined.delete(c);
              else combined.add(c);
            }
          }
          // Tracking copies the reference carrier, including when inverted.
          // Unknown reference evidence stays unknown; disabling tracking
          // does not select another waveform.
          if(step.action==="configure-tracking" && ["on","invert"].includes(step.tracking)){
            const wave=state.get(step.reference_channel)?.wave??"—";
            for(const c of step.channels)if(state.has(c) && c!==step.reference_channel)state.get(c).wave=wave;
          }
        }
        if(step.action==="wait"){
          const duration=step.seconds;
          const row=node("div",null,"workflow-timeline-row");
          row.append(node("span",scheduledTime(start)+" → "+scheduledTime(start+duration),"muted"));
          for(const c of channels){
            const info=state.get(c);
            row.append(node("span","CH"+c+" · "+info.output+" · "+(combined.has(c)?"—":info.wave)));
          }
          previewPanel.append(row);start+=duration;
        }else{
          const operation=h.actionLabel({action:step.action,channel:step.channel});
          const affected=step.channels??(step.channel==="all"?channels:Number.isInteger(step.channel)?[step.channel]:[]);
          const scope=affected.map(c=>"CH"+c).join(" / ");
          const output=step.action==="output"?state.get(affected[0])?.output:null;
          const timing=step.action==="trigger"?tr("Trigger timing unknown","觸發時間未知"):
            tr("Operation duration unknown","操作時間未知");
          // Ordinary configuration actions already name their carrier and sweep mode.
          const settings=ordinary?plannedWaveLabel(step.action.slice(10),step,false):configurationLabel;
          previewPanel.append(node("div",[operation,scope,output,settings,timing].filter(Boolean).join(" · "),
            "muted workflow-preview-step"));
        }
      }
      if(!steps.some(step=>step.action==="wait" && step.seconds>0))
        note(previewPanel,tr("No scheduled waits.","沒有排程等待。"));
    }
    function update(){
      if(!panel)return;
      const lock=h.lock(), locked=Boolean(lock);
      const reason=h.reason();
      if(cycleWaveform){
        const observed=h.observedWaveform(ch());
        const description=tr("Current waveform: ","目前波形：")+(observed??tr("Unknown","未知"));
        if(cycleWaveform.textContent!==description)cycleWaveform.textContent=description;
      }
      for(const control of controls)control.disabled=locked||Boolean(reason)||inactiveControls.has(control);
      for(const {el,unavailable} of buttons)el.disabled=locked||Boolean(reason)||Boolean(unavailable());
      if(runMessage){
        const why=lock?h.t(lock):executionReason();
        runMessage.hidden=!why;
        if(runMessage.textContent!==why)runMessage.textContent=why;
        runButton.title=why;
      }
    }
    function render(entry,parent){
      action=entry.actions[0];
      const key="workflow:"+JSON.stringify(h.scope(entry,action===software));
      let found=h.drafts.get(key);
      if(!found){found=defaults(action);}
      draft=found;
      if(ctx())h.rememberDraft(key,draft);
      revision=ctx()?.revision;
      if(draft.revision!==revision){
        draft.review=null;draft.reviewError=null;draft.revision=revision;
        for(const step of draft.steps)if(step.file?.revision!==revision)step.file=null;
      }
      controls=[];buttons=[];reviewPanel=null;previewPanel=null;runButton=null;runMessage=null;cycleWaveform=null;
      panel=node("div",null,"stage4-panel workflow-panel");parent.append(panel);
      if(!model()) {note(panel,h.t("identify_required"));return;}
      const operationRow=h.headerActions();
      operationRow.hidden=false;
      if(action===quick){
        const part=section(panel,tr("Fixed waveform preset","固定波形預設"));
        const fields=node("div",null,"fields");part.append(fields);
        field(fields,"workflow-preset",tr("Preset","預設"),draft,"preset",{options:["sine","square","triangle"],conditional:true},change);
        note(part,"1 kHz · 0.1 Vpp · 0 V · High Z · 0°"+(draft.preset==="square"?" · 50%":""));
        note(part,tr("Apply requires initial OFF and leaves output OFF. No instrument preset or reset.","套用要求初始 OFF，並保持輸出 OFF；不執行儀器預設或重設。"));
      }else if(action==="run-output-cycle"){
        const part=section(panel,tr("Output cycle","輸出循環")), fields=node("div",null,"fields");part.append(fields);
        num(fields,"workflow-on_s",tr("ON duration","ON 時間"),draft,"on_s",seconds);
        num(fields,"workflow-off_s",tr("OFF duration","OFF 時間"),draft,"off_s",seconds);
        num(fields,"workflow-cycles",tr("Cycles","循環次數"),draft,"cycles",null,true);
        cycleWaveform=node("p",null,"muted");part.append(cycleWaveform);
        note(part,tr("Uses the current waveform. The final OFF wait is included.","沿用目前波形，包含最後一次 OFF 等待。"));
      }else if(action==="run-amplitude-ramp"||action==="run-frequency-step"){
        const part=section(panel,tr("Parameters","參數")), fields=node("div",null,"fields");part.append(fields);
        if(action==="run-amplitude-ramp"){
          for(const [key,name,units] of [["start_vpp",tr("Start amplitude","起始振幅"),vpp],["stop_vpp",tr("Stop amplitude","結束振幅"),vpp],["step_vpp",tr("Amplitude step","振幅步進"),vpp],["frequency_hz",label("frequency_hz"),hz]])
            num(fields,"workflow-"+key,name,draft,key,units);
          note(part,tr("Sine · 0 V · 50 Ω · up to 124 points / 600 s dwell. Autorange changes may produce transients. Simulate / Dry-run only.","正弦波 · 0 V · 50 Ω · 最多 124 點／600 秒停留。自動量程變化可能產生暫態。僅模擬／規劃。"));
        }else{
          for(const [key,name,units] of [["start_frequency_hz",label("start_frequency_hz"),hz],["stop_frequency_hz",label("stop_frequency_hz"),hz],["frequency_step_hz",tr("Frequency step","頻率步進"),hz],["amplitude_vpp",label("amplitude_vpp"),vpp],["offset_v",label("offset_v"),volts]])
            num(fields,"workflow-"+key,name,draft,key,units);
          field(fields,"workflow-load",label("load"),draft,"load",{options:["50","high-z"],labels:{"50":"50 Ω","high-z":"High Z"}});
          note(part,tr("Sine · up to 128 points · native immediate list, one pass, final dwell, OFF then CW.","正弦波 · 最多 128 點 · 原生 Immediate List 單次執行、最後停留、OFF 後 CW。"));
        }
        num(fields,"workflow-dwell_s",label("dwell_s"),draft,"dwell_s",seconds);
      }else{
        if(!draft.steps.length && action===timed){const step=makeStep(h.entry("sine"),"configure-sine",ch());step.expanded=true;draft.steps.push(step);}
        const files=section(panel,tr("JSON document","JSON 文件"));
        files.className += " workflow-document-toolbar";
        const documentError=node("p",null,"muted");
        documentError.id="workflow-document-error";documentError.setAttribute("role","alert");
        const showDocumentError=current=>{
          documentError.hidden=!current.importError;
          documentError.textContent=current.importError?documentErrorText(current.importError):"";
        };
        fileInput(files,"workflow-load",tr("Load JSON","載入 JSON"),".json,application/json",async (file,source)=>{
          const current=source.draft, op=source.action;
          let reply;
          current.importError=null;
          try {
            if(file.size>maxDocumentBytes)throw new Error("file_too_large");
            reply=await h.api("/api/workflows/import",{revision:source.revision,action:op,channel:source.channel,text:await file.text()});
          } catch(error) {
            current.importError=error;
            throw error;
          }
          if(ctx()?.revision!==source.revision)return false;
          if(!window.confirm(tr("Replace the current draft with this document? Review compatibility before running.","以此文件取代目前草稿？執行前請檢查相容性。")+(reply.warning?"\n"+h.t(reply.warning):"")))return false;
          for(const step of current.steps)if(step.file){current.review=null;await retireFile(step);}
          const doc=reply.document;
          current.steps=op===timed?[importStep(doc,current.steps[0]?.duration_s,current)]:
            op===waveSequence?doc.map(s=>importStep(s.waveform,s.duration_s,current)):doc.steps.map(s=>importStep(s,undefined,current));
          if(op===timed)current.steps[0].expanded=true;
          if(op===software){current.loop=(doc.loop_count??1)>1;current.loopCount=current.loop?doc.loop_count:2;}
          current.review=null;
        });
        button(files,"workflow-save",tr("Save JSON","儲存 JSON"),()=>h.perform(async()=>{
          const doc=documentForSave(), rev=revision, op=action, channel=ch(), current=draft;
          current.importError=null;
          try {
            let text=JSON.stringify(doc,null,2)+"\n", blob=new Blob([text],{type:"application/json"});
            if(blob.size>maxDocumentBytes){
              text=JSON.stringify(doc);
              blob=new Blob([text],{type:"application/json"});
            }
            if(blob.size>maxDocumentBytes)throw new Error("file_too_large");
            // Validate the exact bytes that will be downloaded and reloaded.
            await h.api("/api/workflows/import",{revision:rev,action:op,channel,text});
            const url=URL.createObjectURL(blob);
            const a=node("a");a.href=url;a.download=entry.key+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),0);
          } catch(error) {
            current.importError=error;
            throw error;
          } finally {
            if(draft===current)showDocumentError(current);
          }
        },()=>{}),()=>!documentForSave());
        showDocumentError(draft);files.append(node("p",draft.steps.length+" / "+limit()+" "+tr("steps","步驟"),"muted"),documentError);
        chooser(files,action===timed);
        if(action===software){
          const loops=section(panel,tr("Loop","循環"));
          const fields=node("div",null,"fields");loops.append(fields);
          field(fields,"workflow-loop",tr("Enable loop","啟用循環"),draft,"loop",{type:"check",conditional:true});
          const countFields=node("div",null,"fields");loops.append(countFields);
          field(countFields,"workflow-loop-count",tr("Loop count","循環次數"),draft,"loopCount",
            {type:"number",integer:true,inactive:!draft.loop});
          note(loops,tr("1–250 steps, 1–10,000 loops, maximum 1,000,000 execution units. Creation steps require one loop.","1–250 步、1–10,000 次循環、最多 1,000,000 執行單位。建立波形或序列須為一次循環。"));
        }
        renderSteps(panel);
      }
      reviewPanel=h.reviewPanel();
      if(action!==quick && action!==timed){
        const preview=node("details",null,"stage4-section workflow-preview");
        preview.id="workflow-preview"; preview.open=draft.previewOpen!==false;
        const previewDraft=draft;
        preview.append(node("summary",tr("Preview","預覽"))); panel.append(preview);
        preview.addEventListener("toggle",()=>{
          if(draft===previewDraft && document.getElementById(preview.id)===preview)previewDraft.previewOpen=preview.open;
        });
        previewPanel=node("div");preview.append(previewPanel);
      }
      const row=operationRow;
      const reviewButton=button(row,"workflow-review",tr("Review","檢查"),()=>{
        const wasFocused=h.workspaceFocused();
        return h.perform(async()=>{
          const value=inputPayload(), current=draft, rev=revision, op=action;
          current.review=null;current.reviewError=null;
          try{
            const reply=await h.api("/api/workflows/review",{revision:rev,action:op,arguments:value});
            if(ctx()?.revision===rev)current.review={revision:rev,key:JSON.stringify(value),result:reply.review};
          }catch(error){
            current.reviewError=error;
            if(error.message==="invalid_file_token"){
              // The host does not identify which binding failed. Retain every
              // cleanup handle, but do not review or run with uncertain tokens.
              for(const step of current.steps)if(step.file)step.file.retired=true;
              if(draft===current)h.redrawRejected(wasFocused);
            }
            throw error;
          }
          finally{if(draft===current){renderReview();renderPreview();}}
        },()=>{});
      },()=>!inputPayload());
      runButton=button(row,"workflow-run",action===quick?tr("Apply preset","套用預設"):h.t("run"),()=>{
        const wasFocused=h.workspaceFocused();
        return h.perform(async()=>{
          const result=reviewCurrent(),value=inputPayload(),current=draft,op=action;
          if(!result||!value||executionReason())return;
          if(result.enables_output&&!window.confirm(tr("Confirm Output ON in this workflow?","確認此工作流程允許開啟輸出？")))return;
          value.confirm_output=Boolean(result.enables_output);
          const staged=current.steps.filter(s=>s.file);
          try {
            await h.start(op,value);
            for(const s of staged)s.file=null;
            current.review=null;
          }catch(error){
            if(error.ambiguous||error.message==="invalid_file_token"){
              // Admission may not have transferred ownership, or only one
              // binding may be invalid. Keep every cleanup handle, but never
              // authorize another Review/Run with these uncertain bindings.
              for(const s of staged)if(s.file)s.file.retired=true;
              current.review=null;
              if(draft===current && staged.length)h.redrawRejected(wasFocused);
            }else if(error.message==="stale_host"){
              for(const s of staged)s.file=null;
              current.review=null;
            }
            throw error;
          }
        },()=>{});
      },()=>Boolean(executionReason()),"primary");
      runMessage=node("p","","muted");
      runMessage.id="workflow-run-reason";runMessage.setAttribute("role","status");
      reviewButton.setAttribute("aria-describedby",runMessage.id);
      runButton.setAttribute("aria-describedby",runMessage.id);
      operationRow.append(runMessage);
      if(action!==quick)note(panel,tr("Stop is cooperative; wait for cleanup. It is not an emergency stop.","停止為合作式取消，須等候清理；不是緊急停止。"));
      renderReview();renderPreview();update();
    }
    function clear(){const header=h.headerActions();header.replaceChildren();header.hidden=true;h.reviewPanel().replaceChildren();h.reviewPanel().hidden=true;panel=null;reviewPanel=null;previewPanel=null;runButton=null;runMessage=null;cycleWaveform=null;controls=[];buttons=[];draft=null;action=null;}
    return {render,update,clear,actions};
  }
  return {create,actions};
})();
export {WorkflowEditor};

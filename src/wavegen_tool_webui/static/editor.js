/* Shared waveform, advanced and output form definitions. Core owns admission. */
const SettingsEditor = (() => {
  const modulation = ["am", "fm", "pm", "fsk", "bpsk", "pwm", "sum"];
  const outputFields = ["load", "polarity", "voltage_limit_low", "voltage_limit_high",
    "voltage_limits_enabled", "autorange_enabled"];
  const verification = new Set(["configure-square", "configure-ramp", "configure-triangle",
    "configure-prbs", "configure-square-sweep", "configure-ramp-sweep"]);
  const finite = v => typeof v === "number" && Number.isFinite(v);
  // All editor unit factors are powers of ten. Shift the decimal exponent
  // before converting to Number; never round an input onto a valid grid.
  function scaleDecimal(value, factor, inverse = false) {
    const match = String(value).match(/^([+-]?(?:\d+(?:\.\d*)?|\.\d+))(?:e([+-]?\d+))?$/i);
    const power = Math.log10(Number(factor));
    if (!match || !Number.isInteger(power)) return NaN;
    const exponent = Number(match[2] ?? 0) + (inverse ? -power : power);
    return Number(match[1] + "e" + exponent);
  }
  // Decimal arithmetic for equivalent voltage forms, without rounding a
  // genuinely invalid value onto the instrument's allowed boundary.
  function decimalAdd(a, b) {
    const parts = value => {
      const [mantissa, exponent = "0"] = String(value).split("e");
      const [whole, fraction = ""] = mantissa.split(".");
      return [BigInt(whole + fraction), Number(exponent) - fraction.length];
    };
    const [x, xp] = parts(a), [y, yp] = parts(b);
    const power = Math.min(xp, yp);
    return Number(String(x * 10n ** BigInt(xp - power) + y * 10n ** BigInt(yp - power)) + "e" + power);
  }
  const unitSets = {
    frequency: [["µHz", 1e-6], ["mHz", 1e-3], ["Hz", 1], ["kHz", 1e3], ["MHz", 1e6]],
    bandwidth: [["mHz", 1e-3], ["Hz", 1], ["kHz", 1e3], ["MHz", 1e6]],
    time: [["ns", 1e-9], ["µs", 1e-6], ["ms", 1e-3], ["s", 1]],
    edge: [["ns", 1e-9], ["µs", 1e-6]],
    voltage: [["mV", .001], ["V", 1]],
    vpp: [["mVpp", .001], ["Vpp", 1]],
    bits: [["bps", 1], ["kbps", 1e3], ["Mbps", 1e6]],
  };
  // Fixed presentation units; values and payloads remain in Core units.
  function fixedUnit(units) {
    return units?.find(([, factor]) => factor === 1) ?? units?.[0] ?? ["", 1];
  }
  function fixedLabel(label, units) {
    const [unit] = fixedUnit(units);
    return unit && !label.includes("(" + unit + ")") ? label + " (" + unit + ")" : label;
  }
  const text = {
    sample_rate_hz: ["Sample rate", "取樣率"],
    frequency_hz: ["Frequency", "頻率"], amplitude_vpp: ["Amplitude", "振幅"],
    offset_v: ["Offset", "偏移"], phase_deg: ["Phase (°)", "相位 (°)"],
    voltage_form: ["Voltage form", "電壓表示"], high_level_v: ["High level", "高電位"],
    low_level_v: ["Low level", "低電位"], voltage_v: ["DC voltage", "直流電壓"],
    load: ["Load", "負載"], load_ohm: ["Resistance (Ω)", "電阻 (Ω)"],
    load_mode: ["Load type", "負載類型"], duty_cycle_percent: ["Duty cycle (%)", "占空比 (%)"],
    symmetry_percent: ["Symmetry (%)", "對稱性 (%)"], pulse_width_s: ["Pulse width", "脈衝寬度"],
    edge_form: ["Edge setting", "邊緣設定"], edge_time_s: ["Edge time", "邊緣時間"],
    leading_edge_s: ["Leading edge", "上升緣"], trailing_edge_s: ["Trailing edge", "下降緣"],
    bandwidth_hz: ["Bandwidth", "頻寬"], bit_rate_bps: ["Bit rate", "位元率"],
    pattern: ["Pattern", "序列樣式"], source: ["Modulation source", "調變來源"],
    shape: ["Internal shape", "內部波形"], modulation_frequency_hz: ["Modulation frequency", "調變頻率"],
    depth_percent: ["Depth (%)", "深度 (%)"], am_type: ["AM type", "AM 類型"],
    deviation_hz: ["Frequency deviation", "頻率偏移"], deviation_deg: ["Phase deviation (°)", "相位偏移 (°)"],
    rate_hz: ["Rate", "速率"], hop_frequency_hz: ["Hop frequency", "跳頻頻率"],
    phase_shift_deg: ["Phase shift (°)", "相位移 (°)"], deviation_s: ["Width deviation", "寬度偏移"],
    amplitude_percent: ["Sum amplitude (%)", "相加振幅 (%)"], count: ["Count (cycles)", "計數（週期）"],
    period_s: ["Burst period", "突發週期"], trigger_source: ["Trigger source", "觸發來源"],
    trigger_timer_s: ["Trigger timer", "觸發計時器"], trigger_slope: ["Trigger slope", "觸發斜率"],
    delay_enabled: ["Set trigger delay explicitly", "明確設定觸發延遲"],
    trigger_delay_s: ["Trigger delay", "觸發延遲"], start_phase_deg: ["Burst start phase (°)", "突發起始相位 (°)"],
    polarity: ["Polarity", "極性"], start_frequency_hz: ["Start frequency", "起始頻率"],
    stop_frequency_hz: ["Stop frequency", "終止頻率"], spacing: ["Spacing", "間隔方式"],
    sweep_time_s: ["Sweep time", "掃頻時間"], hold_time_s: ["Hold time", "保持時間"],
    return_time_s: ["Return time", "返回時間"], frequencies_hz: ["Ordered frequencies", "有序頻率清單"],
    dwell_s: ["Dwell time", "停留時間"], voltage_limit_low: ["Voltage limit low", "電壓下限"],
    voltage_limit_high: ["Voltage limit high", "電壓上限"], voltage_limits_enabled: ["Voltage limits", "電壓限制"],
    autorange_enabled: ["Autorange", "自動量程"], source_channel: ["Source channel", "來源通道"],
    tracked_mode: ["Tracked waveform mode", "追蹤波形模式"],
    mode: ["Sync mode", "同步模式"], verify_readback: ["Verify advanced readback", "驗證進階讀回"],
    verify_waveform_readback: ["Verify waveform readback", "驗證波形讀回"],
  };
  const choicesText = {
    "amplitude": ["Amplitude / Offset", "振幅／偏移"], "levels": ["High / Low", "高／低電位"],
    "shared": ["Shared edge", "共用邊緣"], "independent": ["Independent edges", "獨立邊緣"],
    "50": ["50 Ω", "50 Ω"], "high-z": ["High Z", "High Z"], resistance: ["Resistance", "電阻"],
    normal: ["Normal", "正常"], inverted: ["Inverted", "反相"], dssc: ["DSSC", "DSSC"],
    internal: ["Internal", "內部"], ch1: ["CH1", "CH1"], ch2: ["CH2", "CH2"],
    sine: ["Sine", "正弦波"], square: ["Square", "方波"], "up-ramp": ["Up-ramp", "上升斜坡"],
    "down-ramp": ["Down-ramp", "下降斜坡"], triangle: ["Triangle", "三角波"],
    immediate: ["Immediate", "立即"], bus: ["Bus", "匯流排"], timer: ["Timer", "計時器"], external: ["External", "外部"],
    positive: ["Positive", "正緣"], negative: ["Negative", "負緣"],
    linear: ["Linear", "線性"], logarithmic: ["Logarithmic", "對數"],
    true: ["Enabled", "啟用"], false: ["Disabled", "停用"], carrier: ["Carrier", "載波"],
    cw: ["Continuous", "連續"], counted: ["Counted burst", "計數突發"], gated: ["Gated burst", "閘控突發"],
    am: ["AM","AM"], fm: ["FM","FM"], pm: ["PM","PM"], fsk: ["FSK","FSK"],
    bpsk: ["BPSK","BPSK"], pwm: ["PWM","PWM"], sum: ["Sum","訊號相加"],
  };
  function label(key, zh) { return text[key]?.[zh ? 1 : 0] ?? key; }
  function option(value, zh) { return choicesText[String(value)]?.[zh ? 1 : 0] ?? String(value); }

  function isEditor(entry) {
    return entry && (["waveform", "modulation", "burst", "sweep"].includes(entry.category)
      || ["output-setup", "sync-output", "tracking"].includes(entry.key));
  }
  function isAdvanced(entry) { return entry && ["modulation", "burst", "sweep"].includes(entry.category); }
  function carriers(entry, model) {
    if (!entry) return [];
    if (entry.category === "waveform") return [entry.key];
    if (entry.key === "tracking") return model?.settings_metadata?.waveforms
      ?? ["sine", "square", "ramp", "triangle", "pulse", "dc", "noise", "prbs"];
    if (!isAdvanced(entry)) return [];
    const names = entry.actions.map(action => action.replace(/^configure-/, "").replace(/-(?:list-)?sweep$/, ""));
    const meta = model?.settings_metadata?.advanced_modes_by_waveform;
    const mode = entry.category === "sweep" ? (entry.key === "list-sweep" ? "list-sweep" : "sweep") : entry.advanced;
    return meta ? names.filter(name => meta[name]?.includes(mode)) : names;
  }
  function action(entry, carrier) {
    if (!entry) return null;
    if (entry.key === "output-setup") return "configure-output";
    if (entry.key === "sync-output") return "configure-sync";
    if (entry.key === "tracking") return carrier ? "configure-tracked-waveform" : null;
    if (!carrier) return null;
    if (entry.category === "sweep") return "configure-" + carrier + (entry.key === "list-sweep" ? "-list-sweep" : "-sweep");
    return "configure-" + carrier;
  }
  function defaults(entry, carrier) {
    const values = {
      frequency_hz: 1000, amplitude_vpp: .1, offset_v: 0, phase_deg: 0, load: "50",
      voltage_form: "amplitude", high_level_v: .05, low_level_v: -.05, voltage_v: .1,
      duty_cycle_percent: 50, symmetry_percent: 100, pulse_width_s: 100e-6,
      edge_form: "shared", edge_time_s: carrier === "prbs" ? 8.4e-9 : 10e-9,
      leading_edge_s: 10e-9, trailing_edge_s: 10e-9,
      bandwidth_hz: 1000, bit_rate_bps: 1e6, pattern: "PN7",
      source: "internal", shape: "sine", modulation_frequency_hz: 10,
      depth_percent: 50, am_type: "normal", deviation_hz: 100, deviation_deg: 45,
      hop_frequency_hz: 2000, rate_hz: 10, phase_shift_deg: 180,
      deviation_s: 10e-6, amplitude_percent: 10, count: 5, period_s: .02,
      trigger_source: "immediate", trigger_timer_s: .02, trigger_slope: "positive",
      delay_enabled: false, trigger_delay_s: 0, start_phase_deg: 0, polarity: "normal",
      start_frequency_hz: 1000, stop_frequency_hz: 2000, spacing: "linear",
      sweep_time_s: 1, hold_time_s: 0, return_time_s: 0, frequencies_hz: [1000, 2000, 3000],
      dwell_s: .001, load_mode: "resistance", load_ohm: 50,
      voltage_limit_low: -1, voltage_limit_high: 1, voltage_limits_enabled: false,
      autorange_enabled: true, source_channel: 1, mode: "normal",
      verify_readback: false, verify_waveform_readback: false,
    };
    if (entry?.key === "tracking") values.tracked_mode = "cw";
    if (entry?.category === "sweep") values.trigger_timer_s = 2;
    if (entry?.key === "output-setup") for (const field of outputFields) values["update_" + field] = false;
    return values;
  }

  function carrierFrequencyRange(carrier, limits) {
    return ["ramp", "triangle"].includes(carrier) && limits.ramp_triangle_max_frequency_hz
      ? [limits.frequency_hz?.[0] ?? 1e-6, limits.ramp_triangle_max_frequency_hz] : limits.frequency_hz;
  }

  function trackedModes(carrier, model) {
    const modes = model?.settings_metadata?.advanced_modes_by_waveform?.[carrier] ?? [];
    return ["cw", ...modulation.filter(m => modes.includes(m)),
      ...(modes.includes("burst") ? ["counted", "gated"] : [])];
  }

  function trackedEntry(carrier, values) {
    const key = values.tracked_mode ?? "cw";
    return key === "cw" ? {key:carrier, category:"waveform"}
      : modulation.includes(key) ? {key, category:"modulation", advanced:key}
      : {key, category:"burst", advanced:"burst"};
  }

  function fields(entry, carrier, values, model, mode, channel) {
    if (entry.key === "tracking") {
      const options = trackedModes(carrier,model);
      const chosen = options.includes(values.tracked_mode) ? values.tracked_mode : "cw";
      const specs = fields(trackedEntry(carrier,{...values,tracked_mode:chosen}),
        carrier, values, model, mode, channel).filter(spec => !spec.key.startsWith("verify_"));
      for (const spec of specs) if (spec.key === "source") spec.options = ["internal"];
      return [{key:"tracked_mode",type:"select",options,conditional:true}, ...specs];
    }
    const meta = model?.settings_metadata ?? {};
    const limits = meta.limits ?? {};
    const live = mode === "live";
    const list = [];
    const number = (key, units, range, extra = {}) => list.push({key, type: "number", units: unitSets[units], range, ...extra});
    const select = (key, options, conditional = false, extra = {}) =>
      list.push({key, type: "select", options, conditional, ...extra});
    const check = (key, conditional = false) => list.push({key, type: "check", conditional});
    const carrierRange = carrierFrequencyRange(carrier, limits);
    const countedMax = entry.category === "burst" && entry.key === "counted"
      && ["sine", "square"].includes(carrier) ? limits.counted_burst_max_sine_square_frequency_hz : undefined;
    const freqRange = finite(countedMax) && carrierRange
      ? [carrierRange[0], Math.min(carrierRange[1], countedMax)] : carrierRange;
    const phaseRange = limits.phase_deg;
    if (entry.key === "output-setup") {
      for (const key of outputFields) {
        check("update_" + key, true);
        if (!values["update_" + key]) continue;
        if (key === "load") {
          select("load_mode", ["resistance", "high-z"], true);
          if (values.load_mode === "resistance") number("load_ohm", null, [1, 10000]);
        } else if (key === "polarity") select(key, meta.parameter_choices?.polarity ?? ["normal", "inverted"]);
        else if (key.endsWith("_enabled")) select(key, [true, false]);
        else number(key, "voltage");
      }
      return list;
    }
    if (entry.key === "sync-output") {
      select("source_channel", meta.parameter_choices?.source_channel
        ?? Array.from({length: model?.capabilities.channel_count ?? 1}, (_, i) => i + 1));
      select("mode", meta.parameter_choices?.sync_mode ?? ["normal", "carrier"]);
      select("polarity", meta.parameter_choices?.polarity ?? ["normal", "inverted"]);
      return list;
    }
    if (!carrier) return list;
    const sweeping = entry.category === "sweep";
    const listSweep = sweeping && entry.key === "list-sweep";
    if (listSweep) list.push({key: "frequencies_hz", type: "list", units: unitSets.frequency, range: freqRange,
      length: limits.list_points ?? [1, 128]});
    else if (sweeping) {
      number("start_frequency_hz", "frequency", freqRange);
      number("stop_frequency_hz", "frequency", freqRange);
      select("spacing", ["linear", "logarithmic"], true);
      number("sweep_time_s", "time", limits.sweep_time_s_by_spacing?.[values.spacing]);
      number("hold_time_s", "time", limits.hold_time_s);
      number("return_time_s", "time", limits.return_time_s);
    } else if (carrier === "noise") number("bandwidth_hz", "bandwidth", limits.frequency_hz
      ? [.001, limits.frequency_hz[1]] : undefined);
    else if (carrier === "prbs") {
      number("bit_rate_bps", "bits", limits.prbs_bit_rate_bps);
      select("pattern", meta.parameter_choices?.prbs_pattern ?? ["PN7"]);
      number("edge_time_s", "edge", limits.edge_time_s);
    } else if (carrier !== "dc") number("frequency_hz", "frequency", freqRange);

    select("load", meta.parameter_choices?.waveform_load ?? ["50", "high-z"], true);
    const voltageLimits = limits.voltage_by_load?.[String(values.load)];
    if (carrier === "dc") number("voltage_v", "voltage", voltageLimits?.voltage_v);
    else {
      select("voltage_form", ["amplitude", "levels"], true);
      if (values.voltage_form === "levels") {
        number("high_level_v", "voltage", voltageLimits?.offset_v);
        number("low_level_v", "voltage", voltageLimits?.offset_v);
      } else {
        number("amplitude_vpp", "vpp", voltageLimits?.amplitude_vpp);
        number("offset_v", "voltage", voltageLimits?.offset_v);
      }
    }
    if (["sine", "square", "ramp", "triangle", "pulse"].includes(carrier) && entry.category !== "burst") {
      number("phase_deg", null, phaseRange);
    }
    if (carrier === "square") number("duty_cycle_percent", null, limits.duty_cycle_percent);
    if (carrier === "ramp") number("symmetry_percent", null, limits.symmetry_percent);
    if (carrier === "pulse") {
      number("pulse_width_s", "time", limits.pulse_min_width_s ? [limits.pulse_min_width_s, Infinity] : undefined);
      select("edge_form", ["shared", "independent"], true);
      if (values.edge_form === "independent") {
        number("leading_edge_s", "edge", limits.edge_time_s);
        number("trailing_edge_s", "edge", limits.edge_time_s);
      } else number("edge_time_s", "edge", limits.edge_time_s);
    }
    if (entry.category === "modulation") {
      const m = entry.key;
      if (!["fsk", "bpsk"].includes(m)) {
        const sources = live ? ["internal"] : meta.modulation_sources?.configurable_by_channel?.[String(channel)] ?? ["internal"];
        select("source", sources, true);
        if (values.source === "internal") {
          const shapes = live ? meta.product_live_parameter_restrictions?.modulation_shape ?? ["sine"]
            : meta.modulation_shapes ?? ["sine", "square", "up-ramp", "triangle", "down-ramp"];
          select("shape", shapes, true);
          number("modulation_frequency_hz", "frequency", limits.modulation_frequency_hz_by_shape?.[values.shape]);
        }
      }
      if (m === "am") {
        number("depth_percent", null, limits.am_depth_percent); select("am_type", ["normal", "dssc"]);
      } else if (m === "fm") number("deviation_hz", "frequency", limits.fm_deviation_hz);
      else if (m === "pm") number("deviation_deg", null, limits.pm_deviation_deg);
      else if (m === "fsk") {
        const hop = limits.fsk_hop_frequency_hz;
        number("hop_frequency_hz", "frequency", hop && carrierRange
          ? [hop[0], Math.min(hop[1], carrierRange[1])] : hop);
        number("rate_hz", "frequency", limits.fsk_rate_hz);
      } else if (m === "bpsk") {
        number("phase_shift_deg", null, limits.bpsk_phase_shift_deg);
        number("rate_hz", "frequency", limits.bpsk_rate_hz);
      } else if (m === "pwm") number("deviation_s", "time", limits.pwm_deviation_s);
      else if (m === "sum") number("amplitude_percent", null, limits.sum_amplitude_percent);
    }
    if (entry.category === "burst") {
      number("start_phase_deg", null, live ? [0, 0] : phaseRange ?? [-360, 360],
        {grid: [10, 1]});
      if (entry.key === "gated") select("polarity", ["normal", "inverted"]);
      else {
        number("count", null, limits.burst_count, {integer: true, bits: carrier === "prbs"});
        select("trigger_source", meta.trigger_sources?.counted_burst ?? ["immediate", "bus", "timer", "external"], true);
        if (values.trigger_source === "immediate") number("period_s", "time", limits.burst_period_s);
        if (values.trigger_source === "timer") number("trigger_timer_s", "time", limits.trigger_timer_s);
        if (values.trigger_source === "external") select("trigger_slope", ["positive", "negative"]);
      }
    }
    if (sweeping) {
      const triggers = listSweep ? meta.trigger_sources?.list_sweep ?? ["immediate", "bus"]
        : live ? meta.product_live_parameter_restrictions?.sweep_trigger_sources ?? ["immediate", "bus", "timer"]
          : meta.trigger_sources?.sweep ?? ["immediate", "bus", "timer", "external"];
      select("trigger_source", triggers, true);
      if (listSweep && values.trigger_source === "immediate") number("dwell_s", "time", limits.list_dwell_s);
      if (!listSweep && values.trigger_source === "timer") number("trigger_timer_s", "time", limits.trigger_timer_s);
      if (!listSweep && values.trigger_source === "external") select("trigger_slope", ["positive", "negative"]);
    }
    if (!live && ((entry.key === "counted" && entry.category === "burst") || (sweeping && !listSweep))) {
      check("delay_enabled", true);
      if (values.delay_enabled) number("trigger_delay_s", "time", limits.trigger_delay_s,
        {grid: [1e9, scaleDecimal(limits.trigger_delay_step_s ?? 4e-9, 1e9)]});
    }
    if (mode !== "dry-run" && isAdvanced(entry)) check("verify_readback");
    if (mode !== "dry-run" && verification.has(action(entry, carrier))) check("verify_waveform_readback");
    return list;
  }
  function valid(spec, value) {
    if (spec.type === "select") return spec.options.some(x => x === value);
    if (spec.type === "check") return typeof value === "boolean";
    const range = spec.range;
    const validNumber = x => finite(x) && (!spec.integer || Number.isInteger(x))
      && (!range || (x >= range[0] && x <= range[1]))
      && (!spec.grid || scaleDecimal(x, spec.grid[0]) % spec.grid[1] === 0);
    if (spec.type === "list") return Array.isArray(value) && value.length >= spec.length[0]
      && value.length <= spec.length[1] && value.every(validNumber);
    return validNumber(value);
  }
  // Reject impossible preview geometry using the nominal minimum width and
  // the same physical relationships for all displayed carriers. Core remains
  // authoritative for actual configuration and every other limit.
  function geometryValid(carrier, a, limits) {
    const minimum = limits.pulse_min_width_s;
    if (carrier === "square" && finite(minimum)) {
      // FM and FSK can shorten the pulse at their highest frequency.
      const f = a.fm ? a.frequency_hz + a.fm.deviation_hz
        : a.fsk ? Math.max(a.frequency_hz, a.fsk.hop_frequency_hz)
          : a.frequency_hz ?? Math.max(...(a.frequencies_hz ?? [a.start_frequency_hz, a.stop_frequency_hz]));
      const duty = a.duty_cycle_percent;
      const minimumDuty = 100 * minimum * f;
      if (finite(f) && f > 0
          && (duty < minimumDuty - 1e-12 || duty > 100 * (1 - minimum * f) + 1e-12)) return false;
    }
    if (carrier === "prbs") return a.edge_time_s <= 1 / a.bit_rate_bps;
    if (carrier !== "pulse") return true;
    const period = 1 / a.frequency_hz;
    const lead = a.leading_edge_s ?? a.edge_time_s, trail = a.trailing_edge_s ?? a.edge_time_s;
    const margin = Math.max(minimum ?? 0, .625 * (lead + trail));
    const width = a.pulse_width_s;
    const maximumWidth = period - margin;
    // Match Core's independent valid-window check before testing either edge.
    if (margin - maximumWidth > 1e-12
        || margin - width > 1e-12 || width - maximumWidth > 1e-12) return false;
    if (a.pwm) {
      const allowance = Math.max(minimum ?? 0, .8 * (lead + trail));
      if (a.pwm.deviation_s >= Math.min(width, period - width) - allowance) return false;
    }
    return true;
  }

  // Check the timing relationships needed for a meaningful local preview.
  // Core remains authoritative for actual instrument configuration.
  function timingValid(entry, carrier, a, limits) {
    if (a.burst?.mode === "counted") {
      const b = a.burst;
      const rate = carrier === "prbs" ? a.bit_rate_bps : a.frequency_hz;
      const period = b.trigger_source === "immediate" ? b.period_s
        : b.trigger_source === "timer" ? b.trigger_timer_s : null;
      // Complete burst plus the documented 1 µs inter-burst margin.
      if (period !== null && (!finite(rate) || rate <= 0 || period < b.count / rate + 1e-6
          || (finite(limits.counted_burst_min_timed_carrier_rate_hz)
            && rate < limits.counted_burst_min_timed_carrier_rate_hz))) return false;
    }
    if (entry.category === "sweep" && entry.key !== "list-sweep") {
      if (a.start_frequency_hz === a.stop_frequency_hz) return false;
      const total = a.sweep_time_s + a.hold_time_s + a.return_time_s;
      const maximum = limits.sweep_time_s_by_spacing?.[a.spacing]?.[1];
      if (finite(maximum) && total > maximum) return false;
      if (a.trigger_source === "timer" && a.trigger_timer_s < total) return false;
    }
    return true;
  }

  // Presentation only: keep unselected settings visible but inactive. Payload
  // validation still uses fields() with the actual selection.
  function outputEditorFields(entry, values, model, mode, channel) {
    const all = {...values, load_mode:"resistance",
      ...Object.fromEntries(outputFields.map(k => ["update_" + k,true]))};
    const specs = fields(entry,null,all,model,mode,channel);
    const byKey = key => specs.find(spec => spec.key === key);
    const choices = ["load","polarity","voltage_limit_low","voltage_limits_enabled","autorange_enabled"];
    const fieldGroups = [
      ["load_mode","load"],["load_ohm","load"],["polarity","polarity"],
      ["autorange_enabled","autorange_enabled"],["voltage_limit_low","voltage_limit_low"],
      ["voltage_limit_high","voltage_limit_high"],["voltage_limits_enabled","voltage_limits_enabled"],
    ];
    return [...choices.map(key => byKey("update_" + key)),
      ...fieldGroups.map(([key,group]) => ({...byKey(key), inactive:!values["update_" + group]
        || (key === "load_ohm" && values.load_mode === "high-z")}))];
  }

  function payload(entry, carrier, values, model, mode, channel, {preview = false, observed = false} = {}) {
    const op = action(entry, carrier);
    if (!op) return null;
    if (entry.key === "tracking") {
      if (!trackedModes(carrier,model).includes(values.tracked_mode ?? "cw") || values.source && values.source !== "internal") return null;
      const request = payload(trackedEntry(carrier,values), carrier, {
        ...values, verify_readback: false, verify_waveform_readback: false,
      }, model, mode, channel, {preview, observed});
      if (!request) return null;
      return preview ? request : {action: op, args: {waveform: carrier, arguments: request.args}};
    }
    const visible = fields(entry, carrier, values, model, mode, channel);
    // Readback-only previews may use a measured/configured resistance that
    // is not a writable waveform load option. Never extend Apply choices.
    if (preview && observed && finite(values.load) && values.load >= 1 && values.load <= 10000) {
      const load = visible.find(spec => spec.key === "load");
      if (load) load.options = [...load.options, values.load];
    }
    if (visible.some(spec => !(preview && spec.key.startsWith("verify_")) && !valid(spec, values[spec.key]))) return null;
    const a = entry.key === "sync-output" ? {} : {channel};
    if (entry.key === "sync-output") {
      for (const key of ["source_channel", "mode", "polarity"]) a[key] = values[key];
      return {action: op, args: a};
    }
    if (entry.key === "output-setup") {
      for (const key of outputFields) if (values["update_" + key]) {
        a[key] = key === "load" ? (values.load_mode === "high-z" ? "high-z" : values.load_ohm) : values[key];
      }
      if (Object.keys(a).length === 1) return null;
      const hasLow = finite(a.voltage_limit_low), hasHigh = finite(a.voltage_limit_high);
      if (hasLow !== hasHigh || (a.voltage_limits_enabled === true && !hasLow)) return null;
      // A load-only change still depends on Core's current-state guard.
      // When changing the pair and load together, require an explicit state.
      if (a.load !== undefined && hasLow && a.voltage_limits_enabled === undefined) return null;
      if (hasLow && a.voltage_limit_high - a.voltage_limit_low < .001 - 1e-12) return null;
      return {action: op, args: a};
    }
    const adv = {};
    const advancedNames = new Set(["source", "shape", "modulation_frequency_hz", "depth_percent",
      "am_type", "deviation_hz", "deviation_deg", "rate_hz", "hop_frequency_hz", "phase_shift_deg",
      "deviation_s", "amplitude_percent", "start_phase_deg", "count", "period_s", "polarity"]);
    const triggerNames = new Set(["trigger_source", "trigger_timer_s", "trigger_slope", "trigger_delay_s"]);
    const uiOnly = new Set(["voltage_form", "edge_form", "delay_enabled"]);
    for (const spec of visible) {
      const key = spec.key;
      if (uiOnly.has(key) || (key.startsWith("verify_") && (preview || values[key] !== true))) continue;
      if ((entry.category === "modulation" || entry.category === "burst") &&
          (advancedNames.has(key) || (entry.category === "burst" && triggerNames.has(key)))) adv[key] = values[key];
      else a[key] = values[key];
    }
    if (a.load === "50") a.load = 50;
    if (entry.category === "modulation") a[entry.key] = adv;
    if (entry.category === "burst") {
      a.burst = {...adv, mode: entry.key};
      if (["sine", "square", "ramp", "triangle", "pulse"].includes(carrier)) a.phase_deg = 0;
    }
    // Known PM geometry must be valid for a draft or theoretical preview.
    // Core still owns admission, including the actual other-channel source.
    if (a.pm && a.pm.source === "internal"
        && a.frequency_hz <= 20 * a.pm.modulation_frequency_hz) return null;
    const limits = model?.settings_metadata?.limits ?? {};
    // FM excursion depends on the actual carrier; use Core's descriptive
    // bounds and margin rather than a second instrument validator.
    if (a.fm) {
      const maximum = carrierFrequencyRange(carrier, limits)?.[1];
      if (a.fm.deviation_hz > a.frequency_hz
          || (finite(maximum) && finite(limits.fm_upper_frequency_margin_hz)
            && a.fm.deviation_hz > maximum + limits.fm_upper_frequency_margin_hz - a.frequency_hz)) return null;
    }
    if (!geometryValid(carrier, a, limits) || !timingValid(entry, carrier, a, limits)) return null;
    if (a.high_level_v !== undefined && a.low_level_v >= a.high_level_v) return null;
    const envelope = model?.settings_metadata?.limits?.voltage_by_load?.[String(a.load)];
    if (envelope && carrier !== "dc") {
      const amplitude = a.amplitude_vpp ?? decimalAdd(a.high_level_v, -a.low_level_v);
      const offset = a.offset_v ?? decimalAdd(a.high_level_v, a.low_level_v) / 2;
      const effectiveAmplitude = a.sum ? amplitude * (1 + a.sum.amplitude_percent / 100) : amplitude;
      if (!finite(amplitude) || amplitude < envelope.amplitude_vpp[0]
          || effectiveAmplitude > envelope.amplitude_vpp[1]
          || Math.abs(offset) + effectiveAmplitude / 2 > envelope.peak_limit_v + 1e-12) return null;
    }
    return {action: op, args: a};
  }
  function convertForm(values, key, before) {
    if (key === "voltage_form" && values.voltage_form !== before) {
      if (values.voltage_form === "levels" && finite(values.amplitude_vpp) && finite(values.offset_v)) {
        values.high_level_v = decimalAdd(values.offset_v, values.amplitude_vpp / 2);
        values.low_level_v = decimalAdd(values.offset_v, -values.amplitude_vpp / 2);
      } else if (values.voltage_form === "amplitude" && finite(values.high_level_v) && finite(values.low_level_v)) {
        values.amplitude_vpp = decimalAdd(values.high_level_v, -values.low_level_v);
        values.offset_v = decimalAdd(values.high_level_v, values.low_level_v) / 2;
      } else if (values.voltage_form === "levels") {
        values.high_level_v = ""; values.low_level_v = "";
      } else {
        values.amplitude_vpp = ""; values.offset_v = "";
      }
    }
    if (key === "edge_form" && values.edge_form !== before && values.edge_form === "independent") {
      values.leading_edge_s = values.edge_time_s;
      values.trailing_edge_s = values.edge_time_s;
    } else if (key === "edge_form" && values.edge_form !== before && values.edge_form === "shared") {
      values.edge_time_s = finite(values.leading_edge_s) && values.leading_edge_s === values.trailing_edge_s
        ? values.leading_edge_s : "";
    }
  }

  function readbackValues(entry, carrier, data, advanced, {observed = false, omitted} = {}) {
    if (!data) return {};
    const d = data.settings ?? data;
    if (entry.key === "sync-output") return {source_channel: data.source_channel, mode: d.sync_mode, polarity: d.polarity};
    if (entry.key === "output-setup") {
      // Core returns a canonical resistance string (or "high-z"). Do not
      // coerce missing, empty or nonnumeric values into a writable load.
      const resistance = finite(d.load) ? d.load
        : typeof d.load === "string" ? scaleDecimal(d.load, 1) : NaN;
      return {
        ...Object.fromEntries(outputFields.filter(k => k !== "load" && d[k] !== undefined).map(k => [k, d[k]])),
        ...(d.load === "high-z" ? {load_mode: "high-z"}
          : resistance >= 1 && resistance <= 10000 ? {load_mode: "resistance", load_ohm: resistance} : {}),
      };
    }
    const values = {};
    for (const k of ["frequency_hz", "offset_v", "voltage_v", "phase_deg", "duty_cycle_percent",
      "symmetry_percent", "pulse_width_s", "leading_edge_s", "trailing_edge_s", "edge_time_s",
      "bandwidth_hz", "bit_rate_bps"]) if (finite(d[k])) values[k] = d[k];
    if (carrier === "dc" && finite(d.offset_v)) values.voltage_v = d.voltage_v ?? d.offset_v;
    if (d.load === "high-z" || d.load === 50 || d.load === "50") values.load = String(d.load);
    else {
      const resistance = typeof d.load === "string" ? scaleDecimal(d.load, 1) : d.load;
      if (finite(resistance) && resistance >= 1 && resistance <= 10000) {
        if (observed) values.load = resistance;
        else if (omitted) omitted.load = resistance + " Ω";
      }
    }
    if (d.amplitude_unit === "VPP" && finite(d.amplitude) && finite(d.offset_v)) {
      values.voltage_form = "amplitude"; values.amplitude_vpp = d.amplitude;
    } else if (finite(d.high_level_v) && finite(d.low_level_v) && d.high_level_v > d.low_level_v) {
      values.voltage_form = "levels"; values.high_level_v = d.high_level_v; values.low_level_v = d.low_level_v;
    } else if (carrier !== "dc" && omitted && finite(d.amplitude)
        && ["VPP", "VRMS", "DBM"].includes(d.amplitude_unit)) {
      omitted.voltage_form = d.amplitude + " " + d.amplitude_unit;
    }
    if (typeof d.pattern === "string") values.pattern = d.pattern.toUpperCase();
    if (carrier === "pulse" && finite(d.leading_edge_s) && finite(d.trailing_edge_s)) {
      values.edge_form = d.leading_edge_s === d.trailing_edge_s ? "shared" : "independent";
      if (values.edge_form === "shared") values.edge_time_s = d.leading_edge_s;
    }
    if (entry.key === "tracking" && advanced) {
      const rawMode = String(advanced.advanced_mode).toUpperCase();
      const mode = rawMode === "CW" ? "cw" : rawMode === "AM-DSSC" ? "am"
        : rawMode === "BURST" ? advanced.settings?.burst_mode : rawMode.toLowerCase();
      if (["cw",...modulation,"counted","gated"].includes(mode)) {
        return {...readbackValues(trackedEntry(carrier,{tracked_mode:mode}),carrier,data,advanced,{observed,omitted}),
          tracked_mode:mode};
      }
      if (omitted && advanced.advanced_mode != null) omitted.tracked_mode = rawMode;
    }
    if (!isAdvanced(entry) || !advanced) return values;
    const s = advanced.settings ?? {};
    const raw = String(advanced.advanced_mode).toUpperCase();
    if (entry.category === "modulation") {
      if (!["INTERNAL", "CH1", "CH2"].includes(String(s.source).toUpperCase())
          || (["fsk", "bpsk"].includes(entry.key) && s.source !== "internal")) {
        if (s.source !== undefined) values.source = s.source;
        return values;
      }
      if (s.source === "internal" && !["fsk", "bpsk"].includes(entry.key) && !s.shape) {
        values.shape = s.internal_function ?? "unknown";
        return values;
      }
      if (!["fsk", "bpsk"].includes(entry.key)) values.source = s.source;
      if (s.source === "internal" && !["fsk", "bpsk"].includes(entry.key)) {
        values.shape = s.shape;
        if (finite(s.internal_frequency_hz)) values.modulation_frequency_hz = s.internal_frequency_hz;
      }
      const keys = {am: ["depth_percent"], fm: ["deviation_hz"], pm: ["deviation_deg"],
        fsk: ["hop_frequency_hz", "rate_hz"], bpsk: ["phase_shift_deg", "rate_hz"],
        pwm: ["deviation_s"], sum: ["amplitude_percent"]};
      for (const k of keys[entry.key] ?? []) if (finite(s[k])) values[k] = s[k];
      if (entry.key === "am") values.am_type = raw === "AM-DSSC" ? "dssc" : "normal";
    } else if (entry.category === "burst") {
      if (finite(s.phase_deg)) values.start_phase_deg = s.phase_deg;
      if (entry.key === "gated") values.polarity = s.gate_polarity;
      else {
        for (const k of ["count", "period_s", "trigger_timer_s"]) if (finite(s[k])) values[k] = s[k];
        if (s.count === "infinite") values.count = s.count;
        for (const k of ["trigger_source", "trigger_slope"]) if (s[k] !== undefined) values[k] = s[k];
      }
    } else if (entry.category === "sweep") {
      for (const k of ["start_frequency_hz", "stop_frequency_hz", "sweep_time_s", "hold_time_s",
        "return_time_s", "dwell_s", "trigger_timer_s"]) if (finite(s[k])) values[k] = s[k];
      for (const k of ["spacing", "trigger_source", "trigger_slope"]) if (s[k] !== undefined) values[k] = s[k];
      if (Array.isArray(s.frequencies_hz) && s.frequencies_hz.every(finite)) values.frequencies_hz = s.frequencies_hz.slice();
    }
    return values;
  }

  function mergeReadback(entry, carrier, draft, incoming, model, mode, channel) {
    const next = {...draft};
    const specs = v => fields(entry, carrier, v, model, mode, channel);
    const compatible = (key, candidate, state = next) => {
      const spec = specs(state).find(s => s.key === key);
      return spec && valid(spec, candidate);
    };
    if (entry.key === "output-setup") {
      // Populate draft values without selecting any additional fields to write.
      const all = {...next, ...Object.fromEntries(outputFields.map(k => ["update_" + k, true]))};
      if (compatible("load_mode", incoming.load_mode, all)) all.load_mode = incoming.load_mode;
      for (const spec of specs(all)) {
        if (!spec.key.startsWith("update_") && valid(spec, incoming[spec.key])) next[spec.key] = incoming[spec.key];
      }
      if (next.voltage_limit_high - next.voltage_limit_low < .001 - 1e-12) {
        next.voltage_limit_high = draft.voltage_limit_high;
        next.voltage_limit_low = draft.voltage_limit_low;
      }
      // A copy never selects fields to write. If a previously valid partial
      // update would become invalid, keep the original selection and values.
      if (payload(entry, carrier, draft, model, mode, channel)
          && !payload(entry, carrier, next, model, mode, channel)) return draft;
      return next;
    }
    // Choose the observed tracked mode before building its conditional
    // fields, so legal modulation/burst values are copied in the same pass.
    if (entry.key === "tracking" && compatible("tracked_mode", incoming.tracked_mode)) {
      next.tracked_mode = incoming.tracked_mode;
    }
    if (compatible("load", incoming.load, {...next, load: incoming.load})) next.load = incoming.load;
    if (["amplitude", "levels"].includes(incoming.voltage_form)) {
      const state = {...next, voltage_form: incoming.voltage_form};
      const pair = incoming.voltage_form === "levels" ? ["high_level_v", "low_level_v"] : ["amplitude_vpp", "offset_v"];
      if (pair.every(key => compatible(key, incoming[key], state))) {
        next.voltage_form = incoming.voltage_form;
        for (const key of pair) next[key] = incoming[key];
      }
    }
    if (["shared", "independent"].includes(incoming.edge_form)) {
      const state = {...next, edge_form: incoming.edge_form};
      const pair = incoming.edge_form === "shared" ? ["edge_time_s"] : ["leading_edge_s", "trailing_edge_s"];
      if (pair.every(key => compatible(key, incoming[key], state))) {
        next.edge_form = incoming.edge_form;
        for (const key of pair) next[key] = incoming[key];
      }
    }
    const advancedKeys = new Set(["source", "shape", "modulation_frequency_hz", "depth_percent",
      "am_type", "deviation_hz", "deviation_deg", "rate_hz", "hop_frequency_hz",
      "phase_shift_deg", "deviation_s", "amplitude_percent", "start_phase_deg", "count",
      "period_s", "trigger_source", "trigger_timer_s", "trigger_slope", "polarity",
      "spacing", "start_frequency_hz", "stop_frequency_hz", "sweep_time_s", "hold_time_s",
      "return_time_s", "frequencies_hz", "dwell_s"]);
    const proposed = {...next, ...incoming};
    const incompatibleMode = ["source", "shape", "trigger_source", "spacing"].some(key =>
      incoming[key] !== undefined && !compatible(key, incoming[key], proposed));
    if (!incompatibleMode) {
      for (const key of ["source", "shape", "trigger_source", "spacing"]) {
        if (compatible(key, incoming[key], proposed)) next[key] = incoming[key];
      }
    }
    const pairKeys = new Set(["voltage_form", "amplitude_vpp", "high_level_v", "low_level_v",
      "offset_v", "edge_form", "leading_edge_s", "trailing_edge_s"]);
    if (carrier === "pulse") pairKeys.add("edge_time_s");
    for (const spec of specs(next)) {
      if (pairKeys.has(spec.key) || spec.key.startsWith("verify_") || spec.key === "delay_enabled"
          || spec.key === "trigger_delay_s" || spec.key.startsWith("update_")
          || (incompatibleMode && advancedKeys.has(spec.key))) continue;
      if (valid(spec, incoming[spec.key])) next[spec.key] = incoming[spec.key];
    }
    // Do not publish a combined draft that fails the editor's cross-field
    // checks. Keep the user's original draft rather than clamp or synthesize
    // values; the caller reports that the combination could not be copied.
    if (!payload(entry, carrier, next, model, mode, channel)) return draft;
    return next;
  }
  function retainedReadbackFields(incoming, next, omitted = {}) {
    return [...new Set([...Object.keys(incoming).filter(key =>
      JSON.stringify(incoming[key]) !== JSON.stringify(next[key])), ...Object.keys(omitted)])];
  }
  function pulseDuty(values) {
    const {frequency_hz, pulse_width_s} = values;
    const duty = Number.isFinite(frequency_hz) && Number.isFinite(pulse_width_s)
      ? frequency_hz * pulse_width_s * 100 : NaN;
    return Number.isFinite(duty) ? String(duty) : "—";
  }
  return {isEditor, isAdvanced, carriers, action, defaults, fields, outputEditorFields, valid, payload, retainedReadbackFields, pulseDuty,
    convertForm, readbackValues, mergeReadback, scaleDecimal, fixedUnit, fixedLabel, label, option, modulation, outputFields};
})();
export {SettingsEditor};

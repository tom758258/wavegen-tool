/* Theoretical, bounded previews. No device access or asynchronous work. */
const WavegenPreview = (() => {
  const TAU = 2 * Math.PI;
  const mod = x => x - Math.floor(x);
  const finite = x => typeof x === "number" && Number.isFinite(x);
  const positive = x => finite(x) && x > 0;
  const clamp = (x, lo, hi) => Math.max(lo, Math.min(hi, x));

  function shape(kind, cycles, a = {}) {
    const p = mod(cycles);
    if (kind === "sine") return Math.sin(TAU * p);
    if (kind === "square") return p < (a.duty_cycle_percent ?? 50) / 100 ? 1 : -1;
    if (kind === "ramp" || kind === "triangle" || kind === "up-ramp" || kind === "down-ramp") {
      const s = kind === "triangle" ? .5 : kind === "up-ramp" ? 1
        : kind === "down-ramp" ? 0 : (a.symmetry_percent ?? 100) / 100;
      return p < s ? -1 + 2 * p / s : 1 - 2 * (p - s) / (1 - s);
    }
    if (kind === "pulse") {
      const width = (a.pulse_width_s ?? 0) * a.frequency_hz;
      const lead = (a.leading_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz;
      const trail = (a.trailing_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz;
      // Ideal linear transitions centered at half-height crossings.
      const q = mod(p + lead / 2);
      if (lead > 0 && q < lead) return -1 + 2 * q / lead;
      const fall = width + lead / 2 - trail / 2;
      if (q < fall) return 1;
      if (trail > 0 && q < fall + trail) return 1 - 2 * (q - fall) / trail;
      return -1;
    }
    return NaN;
  }

  function primitive(kind, cycles, a = {}) {
    // Integral in cycles, including the mean of asymmetric source waveforms.
    const p = mod(cycles);
    if (kind === "sine") return (1 - Math.cos(TAU * p)) / TAU;
    if (kind === "square") {
      const duty = (a.duty_cycle_percent ?? 50) / 100;
      if (!(duty > 0 && duty < 1)) return NaN;
      return Math.floor(cycles) * (2 * duty - 1) + 2 * Math.min(p, duty) - p;
    }
    if (["ramp", "triangle", "up-ramp", "down-ramp"].includes(kind)) {
      const s = kind === "triangle" ? .5 : kind === "up-ramp" ? 1
        : kind === "down-ramp" ? 0 : (a.symmetry_percent ?? 100) / 100;
      if (s < 0 || s > 1) return NaN;
      return p < s ? p * p / s - p : (p - s) - (p - s) ** 2 / (1 - s);
    }
    // A CW pulse has piecewise linear edges; integrate the same shape as
    // the source preview, with a half-height crossing at cycle zero.
    if (kind === "pulse") {
      const width = a.pulse_width_s * a.frequency_hz;
      const lead = (a.leading_edge_s ?? a.edge_time_s) * a.frequency_hz;
      const trail = (a.trailing_edge_s ?? a.edge_time_s) * a.frequency_hz;
      const fall = width + lead / 2 - trail / 2;
      if (![width, lead, trail].every(positive) || fall < lead || fall + trail > 1) return NaN;
      const integrate = x => {
        const q = mod(x), rise = Math.min(q, lead);
        const flat = clamp(q - lead, 0, fall - lead);
        const drop = clamp(q - fall, 0, trail);
        return Math.floor(x) * (2 * width - 1) - rise + rise * rise / lead
          + flat + drop - drop * drop / trail - Math.max(0, q - fall - trail);
      };
      return integrate(cycles + lead / 2) - integrate(lead / 2);
    }
    return NaN;
  }

  function voltage(a) {
    if (finite(a.voltage_v)) return {amp: 0, offset: a.voltage_v};
    if (finite(a.high_level_v) && finite(a.low_level_v) && a.high_level_v > a.low_level_v) {
      return {amp: (a.high_level_v - a.low_level_v) / 2, offset: (a.high_level_v + a.low_level_v) / 2};
    }
    if (positive(a.amplitude_vpp) && finite(a.offset_v)) return {amp: a.amplitude_vpp / 2, offset: a.offset_v};
    return null;
  }

  function periodicBounds(kind, x0, x1, a) {
    if (!finite(x0) || !finite(x1)) return null;
    if (x1 - x0 >= 1) return [-1, 1];
    // Compare phase boundaries in a local cycle, not at large absolute
    // cycle counts. Use exact one-sided limits at discontinuities instead
    // of an epsilon which may round back to the boundary.
    const symmetry = kind === "triangle" ? .5 : kind === "up-ramp" ? 1
      : kind === "down-ramp" ? 0 : (a.symmetry_percent ?? 100) / 100;
    // Entries: phase, value at the boundary, optional left-hand limit.
    const extrema = kind === "sine" ? [[.25, 1], [.75, -1]]
      : kind === "square" ? [[0, 1, -1], [(a.duty_cycle_percent ?? 50) / 100, -1, 1]]
        : ["ramp", "triangle", "up-ramp", "down-ramp"].includes(kind)
          ? symmetry === 1 ? [[0, -1, 1]] : symmetry === 0 ? [[0, 1, -1]]
            : [[0, -1], [symmetry, 1]]
          : kind === "pulse" ? [
            [-(a.leading_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz / 2, -1],
            [(a.leading_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz / 2, 1],
            [a.pulse_width_s * a.frequency_hz - (a.trailing_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz / 2, 1],
            [a.pulse_width_s * a.frequency_hz + (a.trailing_edge_s ?? a.edge_time_s ?? 0) * a.frequency_hz / 2, -1],
          ] : [];
    const values = [shape(kind, x0, a), shape(kind, x1, a)];
    const first = mod(x0), last = mod(x1);
    const wraps = Math.floor(x1) > Math.floor(x0);
    for (const [position, at, before = at] of extrema) {
      const p = mod(position);
      const inFirst = p >= first && (wraps || p <= last);
      const inNext = wraps && p <= last;
      if (inFirst || inNext) {
        values.push(at);
        // A window starting on a jump cannot contain the previous side.
        if (inNext || p > first) values.push(before);
      }
    }
    return [Math.min(...values), Math.max(...values)];
  }

  function sweep(a, list) {
    if (list) {
      if (!Array.isArray(a.frequencies_hz) || !a.frequencies_hz.length
          || a.frequencies_hz.length > 128 || !a.frequencies_hz.every(positive)) return null;
      const timed = a.trigger_source === "immediate" && positive(a.dwell_s);
      if (!timed && a.trigger_source !== "bus") return null;
      const step = timed ? a.dwell_s : 1;
      const values = a.frequencies_hz;
      return {
        duration: values.length * step, xUnit: timed ? "s" : "step", yUnit: "Hz",
        quality: timed ? "analytic" : "schematic",
        low: Math.min(...values), high: Math.max(...values),
        value: t => values[clamp(Math.floor(t / step), 0, values.length - 1)],
        bounds: (lo, hi) => {
          const start = clamp(Math.floor(lo / step), 0, values.length - 1);
          const end = clamp(Math.floor(hi / step), 0, values.length - 1);
          const window = values.slice(start, end + 1);
          return [Math.min(...window), Math.max(...window)];
        },
      };
    }
    const {start_frequency_hz: start, stop_frequency_hz: stop, sweep_time_s: time} = a;
    const hold = a.hold_time_s ?? 0, back = a.return_time_s ?? 0;
    if (![start, stop, time].every(positive) || !finite(hold) || hold < 0 || !finite(back) || back < 0) return null;
    if (!["linear", "logarithmic"].includes(a.spacing)) return null;
    const duration = time + hold + back;
    const interp = fraction => a.spacing === "logarithmic"
      ? Math.exp(Math.log(start) + (Math.log(stop) - Math.log(start)) * fraction)
      : start + (stop - start) * fraction;
    const value = t => t <= time ? interp(clamp(t / time, 0, 1))
      : t <= time + hold || !back ? stop : stop + (start - stop) * clamp((t - time - hold) / back, 0, 1);
    // Plot the sweep itself, not an assumed frequency before the event.
    // Explicit zero and an omitted (unknown) trigger delay stay distinct.
    return {duration, xUnit: "s", yUnit: "Hz", timeOrigin: "sweep-start",
      triggerDelay: finite(a.trigger_delay_s) && a.trigger_delay_s >= 0 ? a.trigger_delay_s : null,
      quality: a.trigger_source === "immediate" ? "analytic" : "schematic",
      low: Math.min(start, stop), high: Math.max(start, stop), value,
      bounds: (lo, hi) => {
        const values = [value(lo), value(hi)];
        if (lo <= time && hi >= time) values.push(stop);
        if (lo <= time + hold && hi >= time + hold) values.push(stop);
        return [Math.min(...values), Math.max(...values)];
      }};
  }

  function countedWindow(b, rate) {
    if (!positive(b.count) || !positive(rate)) return null;
    const length = b.count / rate;
    const period = b.trigger_source === "immediate" ? b.period_s
      : b.trigger_source === "timer" ? b.trigger_timer_s : null;
    if (period != null && (!positive(period) || period < length)) return null;
    const start = finite(b.trigger_delay_s) && b.trigger_delay_s >= 0 ? b.trigger_delay_s : 0;
    const duration = Math.max(period ?? length * 1.25, start + length * 1.1);
    const active = t => t >= start && t < start + length;
    return {length, start, duration, active};
  }

  function timingWindow({duration, start, length, active}) {
    return {duration, xUnit: "s", yUnit: "", quality: "schematic",
      low: 0, high: 1, value: t => active(t) ? 1 : 0,
      bounds: (lo, hi) => [active(lo) && active(hi) ? 1 : 0,
        hi >= start && lo < start + length ? 1 : 0]};
  }

  function build(action, a, view = "signal", other = null) {
    if (!a || typeof action !== "string") return null;
    if (action.endsWith("-sweep")) return sweep(a, action.endsWith("-list-sweep"));
    const kind = action.replace("configure-", "");
    if (!["sine", "square", "ramp", "triangle", "pulse", "dc", "noise", "prbs"].includes(kind)) return null;
    const v = voltage(a);
    if (!v) return null;
    const {amp, offset} = v;
    const f = kind === "prbs" ? a.bit_rate_bps : kind === "noise" ? a.bandwidth_hz : a.frequency_hz;
    if (kind !== "dc" && !positive(f)) return null;
    const phase = (a.phase_deg ?? 0) / 360;
    if (!finite(phase)) return null;
    if (kind === "square" && (!finite(a.duty_cycle_percent) || a.duty_cycle_percent <= 0 || a.duty_cycle_percent >= 100)) return null;
    if (kind === "ramp" && (!finite(a.symmetry_percent) || a.symmetry_percent < 0 || a.symmetry_percent > 100)) return null;
    if (kind === "pulse" && (!positive(a.pulse_width_s) || a.pulse_width_s * f >= 1
      || ![a.leading_edge_s ?? a.edge_time_s, a.trailing_edge_s ?? a.edge_time_s].every(positive))) return null;
    const carrier = t => shape(kind, t * f + phase, a);
    if (kind === "dc") return {duration: .002, xUnit: "s", yUnit: "V",
      quality: "analytic", low: offset, high: offset, value: () => offset};
    if (kind === "noise" || kind === "prbs") {
      // Illustrative, repeatable samples, not the instrument's PRBS or noise stream.
      const value = t => {
        const p = Math.sin((Math.floor(t * f * (kind === "noise" ? 4 : 1)) + 1) * 78.233) * 43758.5453;
        return offset + amp * (kind === "prbs" ? (mod(p) < .5 ? -1 : 1) : 2 * mod(p) - 1);
      };
      if (a.burst && kind === "prbs") {
        const b = a.burst;
        if (b.mode === "gated") return view === "timing" ? null : {
          duration: 16 / f, xUnit: "s", yUnit: "V", quality: "schematic",
          low: offset - amp, high: offset + amp, value,
          bounds: (lo, hi) => (hi - lo) * f >= 1 ? [offset - amp, offset + amp] : null,
        };
        if (b.mode !== "counted") return null;
        const window = countedWindow(b, f);
        if (!window) return null;
        if (view === "timing") return timingWindow(window);
        // The bit stream and inactive level are illustrative, not a measured
        // PRBS pattern or an assertion about the instrument's idle voltage.
        const {duration, start, active} = window;
        return {duration, xUnit: "s", yUnit: "V", quality: "schematic",
          low: offset - amp, high: offset + amp,
          value: t => active(t) ? value(t - start) : offset,
          bounds: (lo, hi) => hi < start || lo >= start + window.length
            ? [offset, offset] : (hi - lo) * f >= 1 ? [offset - amp, offset + amp] : null};
      }
      return {duration: 16 / f, xUnit: "s", yUnit: "V",
        quality: "approximate", low: offset - amp, high: offset + amp, value,
        bounds: (lo, hi) => (hi - lo) * f > 1 ? [offset - amp, offset + amp] : null};
    }

    let duration = 2 / f, low = offset - amp, high = offset + amp;
    let quality = kind === "pulse" ? "approximate" : "analytic";
    let conservativeBounds = false;
    let value = t => offset + amp * carrier(t);
    let bounds = (lo, hi) => periodicBounds(kind, lo * f + phase, hi * f + phase, a)
      ?.map(x => offset + amp * x);
    if (a.burst) {
      const b = a.burst;
      if (!finite(b.start_phase_deg)) return null;
      const burstPhase = b.start_phase_deg / 360;
      if (b.mode === "gated") {
        // Unknown external gate: show the carrier during an illustrative active gate.
        if (view === "timing") return null;
        return {duration, xUnit: "s", yUnit: "V", quality: "schematic", low, high,
          value: t => offset + amp * shape(kind, t * f + burstPhase, a),
          bounds: (lo, hi) => periodicBounds(kind, lo * f + burstPhase, hi * f + burstPhase, a)
            ?.map(x => offset + amp * x)};
      }
      const window = countedWindow(b, f);
      if (!window) return null;
      const {length, start, active} = window;
      duration = window.duration;
      if (view === "timing") return timingWindow(window);
      value = t => offset + amp * shape(kind, active(t) ? (t - start) * f + burstPhase : burstPhase, a);
      bounds = (lo, hi) => {
        if (hi < start || lo >= start + length) return [value(lo), value(lo)];
        const range = periodicBounds(kind, Math.max(0, lo - start) * f + burstPhase,
          Math.min(length, hi - start) * f + burstPhase, a);
        if (!range) return null;
        return [Math.min(offset + amp * range[0], value(lo), value(hi)),
          Math.max(offset + amp * range[1], value(lo), value(hi))];
      };
      quality = "schematic";
    }

    const mode = ["am", "fm", "pm", "fsk", "bpsk", "pwm", "sum"].find(key => a[key]);
    if (mode) {
      const m = a[mode];
      const external = m.source && m.source !== "internal";
      if (external && view === "carrier") {
        const standalone = {...a}; delete standalone[mode];
        return build(action, standalone);
      }
      if (external && view === "source") return other?.kind ? build("configure-" + other.kind, other) : null;
      if (external && (!other || !positive(other.frequency_hz) || !other.kind)) return null;
      // Other-channel modulation is a normalized schematic, not a claim
      // about analog scaling, source output state or relative phase.
      const rate = external ? other.frequency_hz : m.modulation_frequency_hz ?? m.rate_hz;
      const internalShape = external ? other.kind : m.shape ?? "sine";
      if (!positive(rate)) return null;
      const sourceArgs = external ? other : {};
      const modulating = t => shape(internalShape, t * rate, sourceArgs);
      if (!finite(modulating(0))) return null;
      const modBounds = (lo, hi) => periodicBounds(internalShape, lo * rate, hi * rate, sourceArgs);
      let signalBounds;
      let detailBounds;
      const voltageBounds = (lo, hi, args = a) => periodicBounds(kind, lo, hi, args)
        ?.map(x => offset + amp * x);
      const sourceBounds = (lo, hi, transform) => {
        const range = modBounds(lo, hi);
        if (!range) return null;
        const values = range.map(transform);
        return [Math.min(...values), Math.max(...values)];
      };
      const switchBounds = (lo, hi, first, second) => {
        const range = periodicBounds("square", lo * rate, hi * rate, {});
        if (!range) return null;
        const values = range.map(x => x === 1 ? first : second);
        return [Math.min(...values), Math.max(...values)];
      };
      duration = 2 / rate;
      const switchHigh = t => mod(t * rate) >= .5;
      let detail, detailLow, detailHigh, detailUnit;
      if (mode === "am") {
        const depth = m.depth_percent / 100;
        if (!finite(depth) || depth < 0 || depth > 1.2) return null;
        const dssc = m.am_type === "dssc";
        // Trueform normal AM: 0% is half the programmed carrier amplitude.
        const factor = t => dssc ? depth * modulating(t) : (1 + depth * modulating(t)) / 2;
        value = t => offset + amp * factor(t) * carrier(t);
        const maximum = amp * (dssc ? depth : (1 + depth) / 2);
        low = offset - maximum; high = offset + maximum;
        detail = t => factor(t) * amp; detailLow = dssc ? -maximum : 0; detailHigh = maximum; detailUnit = "V";
        detailBounds = (lo, hi) => sourceBounds(lo, hi, x => amp * (dssc ? depth * x : (1 + depth * x) / 2));
        conservativeBounds = true;
        signalBounds = (lo, hi) => {
          const range = modBounds(lo, hi);
          if (!range) return null;
          const factors = range.map(m => dssc ? depth * m : (1 + depth * m) / 2);
          const carrierRange = periodicBounds(kind, lo * f + phase, hi * f + phase, a);
          const products = factors.flatMap(factor => carrierRange.map(c => offset + amp * factor * c));
          return [Math.min(...products), Math.max(...products)];
        };
      } else if (mode === "fm") {
        const d = m.deviation_hz;
        if (!positive(d) || f - d < 0) return null;
        if (!finite(primitive(internalShape, .25, sourceArgs))) return null;
        const cycles = t => t * f + phase + d / rate * primitive(internalShape, t * rate, sourceArgs);
        value = t => offset + amp * shape(kind, cycles(t), a);
        // FM instantaneous frequency is nonnegative; integrated phase is monotone.
        signalBounds = (lo, hi) => voltageBounds(cycles(lo), cycles(hi));
        detail = t => f + d * modulating(t); detailLow = f - d; detailHigh = f + d; detailUnit = "Hz";
        detailBounds = (lo, hi) => sourceBounds(lo, hi, x => f + d * x);
      } else if (mode === "pm") {
        const d = m.deviation_deg;
        if (!finite(d) || d < 0 || f <= 20 * rate) return null;
        value = t => offset + amp * shape(kind, t * f + phase + d / 360 * modulating(t), a);
        detail = t => d * modulating(t); detailLow = -d; detailHigh = d; detailUnit = "°";
        detailBounds = (lo, hi) => sourceBounds(lo, hi, x => d * x);
        // Local phase enclosure also covers discontinuous modulation shapes.
        signalBounds = (lo, hi) => {
          const range = modBounds(lo, hi);
          return range ? voltageBounds(lo * f + phase + d / 360 * range[0],
            hi * f + phase + d / 360 * range[1]) : null;
        };
        conservativeBounds = true;
      } else if (mode === "fsk") {
        const hop = m.hop_frequency_hz;
        if (!positive(hop)) return null;
        const cycles = t => {
          const elapsed = t * rate, highTime = (Math.floor(elapsed) / 2 + Math.max(0, mod(elapsed) - .5)) / rate;
          return phase + f * (t - highTime) + hop * highTime;
        };
        value = t => offset + amp * shape(kind, cycles(t), a);
        signalBounds = (lo, hi) => voltageBounds(cycles(lo), cycles(hi));
        detail = t => switchHigh(t) ? hop : f; detailLow = Math.min(f, hop); detailHigh = Math.max(f, hop); detailUnit = "Hz";
        detailBounds = (lo, hi) => switchBounds(lo, hi, f, hop);
      } else if (mode === "bpsk") {
        const d = m.phase_shift_deg;
        if (!finite(d) || d < 0) return null;
        value = t => offset + amp * shape(kind, t * f + phase + (switchHigh(t) ? d / 360 : 0), a);
        detail = t => switchHigh(t) ? d : 0; detailLow = 0; detailHigh = d; detailUnit = "°";
        detailBounds = (lo, hi) => switchBounds(lo, hi, 0, d);
        signalBounds = (lo, hi) => {
          // Split at half-cycle phase jumps, never loop over an unbounded number.
          const first = Math.floor(lo * rate * 2) + 1;
          const last = Math.floor(hi * rate * 2);
          if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last) || last - first >= 8) {
            const range = voltageBounds(lo * f + phase, hi * f + phase + d / 360);
            return range;
          }
          const values = [value(lo), value(hi)];
          let start = lo;
          const crossings = Math.max(0, last - first + 1);
          for (let i = 0; i <= crossings; i++) {
            const end = i < crossings ? (first + i) / (2 * rate) : hi;
            const shift = switchHigh((start + end) / 2) ? d / 360 : 0;
            const range = voltageBounds(start * f + phase + shift, end * f + phase + shift);
            if (!range) return null;
            values.push(...range);
            start = end;
          }
          return [Math.min(...values), Math.max(...values)];
        };
        conservativeBounds = true;
      } else if (mode === "pwm") {
        const d = m.deviation_s;
        if (!finite(d) || d < 0 || a.pulse_width_s - d <= 0 || (a.pulse_width_s + d) * f >= 1) return null;
        detail = t => a.pulse_width_s + d * modulating(t);
        value = t => offset + amp * shape(kind, t * f + phase, {...a, pulse_width_s: detail(t)});
        detailLow = a.pulse_width_s - d; detailHigh = a.pulse_width_s + d; detailUnit = "s";
        detailBounds = (lo, hi) => sourceBounds(lo, hi, x => a.pulse_width_s + d * x);
        // For valid pulse geometry the normalized signal is nondecreasing
        // with width at fixed phase. Enclose using the local width extrema.
        signalBounds = (lo, hi) => {
          const widths = detailBounds(lo, hi);
          if (!widths) return null;
          const left = voltageBounds(lo * f + phase, hi * f + phase, {...a, pulse_width_s: widths[0]});
          const right = voltageBounds(lo * f + phase, hi * f + phase, {...a, pulse_width_s: widths[1]});
          return left && right ? [left[0], right[1]] : null;
        };
        conservativeBounds = true;
      } else if (mode === "sum") {
        const percent = m.amplitude_percent / 100;
        if (!finite(percent) || percent < 0) return null;
        value = t => offset + amp * (carrier(t) + percent * modulating(t));
        low = offset - amp * (1 + percent); high = offset + amp * (1 + percent);
        detail = t => amp * percent * modulating(t); detailLow = -amp * percent; detailHigh = amp * percent; detailUnit = "V";
        detailBounds = (lo, hi) => sourceBounds(lo, hi, x => amp * percent * x);
        conservativeBounds = true;
        signalBounds = (lo, hi) => {
          const range = modBounds(lo, hi);
          if (!range) return null;
          const carrierRange = periodicBounds(kind, lo * f + phase, hi * f + phase, a);
          return [offset + amp * (carrierRange[0] + percent * range[0]),
            offset + amp * (carrierRange[1] + percent * range[1])];
        };
      }
      quality = external ? "schematic" : "approximate";
      if (view === "detail") return {duration, xUnit: "s", yUnit: detailUnit, quality,
        low: detailLow, high: detailHigh, value: detail,
        bounds: detailBounds};
      // Use local phase/edge bounds for every interval, including short
      // intervals containing narrow pulses or phase discontinuities.
      bounds = signalBounds;
    }
    return {duration, xUnit: "s", yUnit: "V", quality, low, high, value, bounds, conservativeBounds};
  }

  function arbitrary(inspection, playback, view) {
    if (!inspection || !positive(playback?.sample_rate_hz)
        || !Number.isInteger(inspection.sample_count) || inspection.sample_count < 8
        || !Array.isArray(inspection.preview) || !inspection.preview.length
        || inspection.preview.length > 10000) return null;
    const rate = playback.sample_rate_hz;
    const normalized = view === "normalized";
    const amp = normalized ? 1 : playback.amplitude_vpp / 2;
    const offset = normalized ? 0 : playback.offset_v;
    if (!positive(amp) || !finite(offset)) return null;
    const points = [];
    let previous = -1;
    for (const [index, sample] of inspection.preview) {
      if (!Number.isInteger(index) || index <= previous || index >= inspection.sample_count
          || !finite(sample) || Math.abs(sample) > 1) return null;
      points.push([index, offset + sample * amp]);
      previous = index;
    }
    if (!finite(inspection.min_sample) || !finite(inspection.max_sample)
        || inspection.min_sample > inspection.max_sample) return null;
    const retained = new Map(points);
    const duration = inspection.sample_count / rate;
    return {
      duration, xUnit: "s", yUnit: normalized ? "normalized" : "V",
      low: offset + inspection.min_sample * amp, high: offset + inspection.max_sample * amp,
      quality: "analytic", discrete: points, rate,
      decimated: inspection.preview_representation !== "samples",
      // Half-open sample intervals; no values outside the recorded duration.
      // Correct floating-point rounding at exact sample-time boundaries.
      value: at => {
        if (!finite(at) || at < 0 || at >= duration) return NaN;
        let index = Math.min(inspection.sample_count - 1, Math.floor(at * rate));
        if (index + 1 < inspection.sample_count && at >= (index + 1) / rate) index++;
        if (at < index / rate) index--;
        return retained.get(index) ?? NaN;
      },
    };
  }

  function builtin(name, playback, view) {
    // Recognizable ideal shapes only; no claimed instrument samples or duration.
    const shapes = {
      CARDIAC: x => Math.exp(-1*((x-.36)/.04)**2) - .28*Math.exp(-1*((x-.43)/.035)**2)
        + .22*Math.exp(-1*((x-.7)/.11)**2),
      EXP_RISE: x => (Math.exp(4*x)-1)/(Math.exp(4)-1),
      EXP_FALL: x => Math.exp(-4*x),
      GAUSSIAN: x => Math.exp(-1*((x-.5)/.16)**2),
      HAVERSINE: x => (1-Math.cos(TAU*x))/2,
      LORENTZ: x => 1/(1+((x-.5)/.1)**2),
      D_LORENTZ: x => (x-.5)/.1/(1+((x-.5)/.1)**2)**2,
      NEG_RAMP: x => 1-2*x,
      SINC: x => { const v = (x-.5)*8*Math.PI; return v === 0 ? 1 : Math.sin(v)/v; },
    };
    const shape = shapes[name];
    if (!shape) return null;
    const amp = view === "normalized" ? 1 : playback.amplitude_vpp / 2;
    const offset = view === "normalized" ? 0 : playback.offset_v;
    if (!positive(amp) || !finite(offset)) return null;
    return {duration: 1, xUnit: "normalized", yUnit: view === "normalized" ? "normalized" : "V",
      quality: "schematic", low: offset-amp, high: offset+amp,
      value: x => offset + amp*shape(clamp(x,0,1))};
  }

  function intervalBounds(model, lo, hi) {
    const exact = model.bounds?.(lo, hi);
    if (exact) return exact;
    // Nonperiodic/schematic models without interval extrema use a conservative
    // enclosure, not an under-sampled claim about the physical signal.
    return [model.low, model.high];
  }

  function combinedQuality(models, approximate = false) {
    if (models.some(m => m.quality === "schematic")) return "schematic";
    return approximate || models.some(m => m.quality !== "analytic") ? "approximate" : "analytic";
  }

  function combinedEvidence(models) {
    return {
      conservativeBounds: models.some(m => m.conservativeBounds),
      combineLoadUncertain: models.some(m => m.combineLoadUncertain),
      voltageLimitsUncertain: models.some(m => m.voltageLimitsUncertain),
      timingUnknown: models.some(m => m.timingUnknown),
    };
  }

  function dual(models, {allowPartial = false} = {}) {
    if (models.length !== 2 || models.some(m => m && (m.yUnit !== "V" || m.xUnit !== "s"))) return null;
    const available = models.filter(Boolean);
    if (!available.length || (!allowPartial && available.length !== 2)) return null;
    const missingChannels = models.flatMap((m,i) => m ? [] : [i+1]);
    // An unavailable trace has no samples or tooltip values. Its peer
    // retains the common axes and original channel position/color.
    const traces = models.map(m => m ?? {xUnit:"s",yUnit:"V",value:()=>NaN});
    return {duration: Math.max(...available.map(m => m.duration)), xUnit: "s", yUnit: "V",
      low: Math.min(...available.map(m => m.low)), high: Math.max(...available.map(m => m.high)),
      quality: combinedQuality(available, missingChannels.length > 0),
      ...combinedEvidence(available),
      value: traces[0].value, traces, missingChannels};
  }

  function combine(receiver, source, sourceOffset) {
    if (!receiver || !source || !finite(sourceOffset)
        || receiver.xUnit !== "s" || source.xUnit !== "s"
        || receiver.yUnit !== "V" || source.yUnit !== "V") return null;
    return {duration: Math.max(receiver.duration, source.duration), xUnit: "s", yUnit: "V",
      low: receiver.low + source.low - sourceOffset, high: receiver.high + source.high - sourceOffset,
      quality: combinedQuality([receiver,source],true),
      ...combinedEvidence([receiver,source]), conservativeBounds: true,
      value: t => receiver.value(t) + source.value(t) - sourceOffset,
      bounds: (lo,hi) => {
        const a = intervalBounds(receiver,lo,hi), b = intervalBounds(source,lo,hi);
        return [a[0]+b[0]-sourceOffset, a[1]+b[1]-sourceOffset];
      }};
  }

  function inverted(model, offset) {
    if (!model || !finite(offset) || model.yUnit !== "V") return null;
    return {...model, low: 2*offset-model.high, high: 2*offset-model.low,
      value: t => 2*offset-model.value(t), bounds: (lo,hi) => {
        // Preserve the original local-sampling fallback when no interval bound exists.
        const b = model.bounds?.(lo,hi);
        return b ? [2*offset-b[1],2*offset-b[0]] : null;
      }};
  }

  function sequenceTiming(document, countFor) {
    if (!positive(document?.sample_rate_hz) || !Array.isArray(document.steps)
        || !document.steps.length || document.steps.length > 512) return null;
    let total = 0, known = true;
    const steps = document.steps.map(step => {
      const count = countFor(step.waveform);
      const repeats = step.play_control === "repeat" ? step.repeat_count : 1;
      const waiting = ["onceWaitTrig", "repeatTilTrig"].includes(step.play_control);
      const duration = Number.isInteger(count) && count >= 8 && Number.isInteger(repeats)
        && repeats >= 1 && repeats <= 1000000 && step.play_control !== "repeatTilTrig"
        ? count / document.sample_rate_hz * repeats : null;
      if (duration === null || waiting) known = false;
      if (duration !== null) total += duration;
      return {duration, waiting};
    });
    return {steps, total: known && finite(total) ? total : null};
  }

  function samples(model, start, end, width) {
    if (!model || !finite(start) || !finite(end) || end <= start) return [];
    const count = clamp(Math.floor(width) || 1, 1, 2048);
    const points = [];
    for (let i = 0; i < count; i++) {
      const lo = start + (end - start) * i / count;
      const hi = start + (end - start) * (i + 1) / count;
      let range = model.bounds?.(lo, hi);
      if (!range) {
        const values = Array.from({length: 5}, (_, j) => model.value(lo + (hi - lo) * j / 4));
        range = [Math.min(...values), Math.max(...values)];
      }
      const mid = model.value((lo + hi) / 2);
      if (![...range, mid].every(finite)) return [];
      points.push({x: (lo + hi) / 2, low: range[0], high: range[1], value: mid});
    }
    return points;
  }

  function fit(model) {
    if (!model || !positive(model.duration) || !finite(model.low) || !finite(model.high)) return null;
    const pad = Math.max((model.high - model.low) * .08, Math.abs(model.high) * .02, 1e-12);
    return {start: 0, end: model.duration, low: model.low - pad, high: model.high + pad};
  }

  function units(unit, span) {
    const size = Math.abs(span);
    if (unit === "s") return size < 1e-6 ? [1e9, "ns"] : size < 1e-3 ? [1e6, "µs"] : size < 1 ? [1e3, "ms"] : [1, "s"];
    if (unit === "V") return size < 1 ? [1e3, "mV"] : [1, "V"];
    if (unit === "Hz") return size >= 1e6 ? [1e-6, "MHz"] : size >= 1e3 ? [1e-3, "kHz"] : [1, "Hz"];
    return [1, unit];
  }

  function draw(canvas, model, range, colors) {
    if (canvas.getClientRects && !canvas.getClientRects().length) return null;
    const ctx = canvas.getContext?.("2d");
    if (!ctx) return null;
    const width = Math.max(100, canvas.clientWidth || 500);
    const height = 240;
    // Keep drawing and hit-testing in logical CSS pixels. Scale only the
    // backing store, including fractional OS/browser scaling.
    const ratio=canvas.ownerDocument?.defaultView?.devicePixelRatio ?? 1;
    const dpr=finite(ratio) && ratio>0 ? ratio : 1;
    canvas.width=Math.max(1,Math.round(width*dpr));
    canvas.height=Math.max(1,Math.round(height*dpr));
    ctx.setTransform(canvas.width/width,0,0,canvas.height/height,0,0);
    ctx.clearRect(0, 0, width, height);
    if (!model || !range || !finite(range.start) || !finite(range.end) || range.end <= range.start
        || !finite(range.low) || !finite(range.high) || range.high <= range.low) return null;
    const left = 70, right = width - 15, top = 16, bottom = height - 35;
    const x = n => left + (n - range.start) / (range.end - range.start) * (right - left);
    const y = n => bottom - (n - range.low) / (range.high - range.low) * (bottom - top);
    const xu = units(model.xUnit, range.end - range.start);
    const yu = units(model.yUnit, Math.max(Math.abs(range.low), Math.abs(range.high)));
    const format = n => Number(n.toPrecision(4)).toString();
    ctx.font = '11px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
    ctx.strokeStyle = colors.grid; ctx.fillStyle = colors.text;
    ctx.lineWidth = 1;
    for (let i = 0; i <= 5; i++) {
      const at = left + (right - left) * i / 5;
      ctx.beginPath(); ctx.moveTo(at, top); ctx.lineTo(at, bottom); ctx.stroke();
      ctx.textAlign = "center";
      ctx.fillText(format((range.start + (range.end - range.start) * i / 5) * xu[0]), at, bottom + 14);
    }
    for (let i = 0; i <= 4; i++) {
      const at = top + (bottom - top) * i / 4;
      ctx.beginPath(); ctx.moveTo(left, at); ctx.lineTo(right, at); ctx.stroke();
      ctx.textAlign = "right";
      ctx.fillText(format((range.high - (range.high - range.low) * i / 4) * yu[0]), left - 4, at + 4);
    }
    ctx.textAlign = "center"; ctx.fillText(xu[1], (left + right) / 2, height - 4);
    ctx.textAlign = "left"; ctx.fillText(yu[1], 4, 12);
    ctx.save(); ctx.beginPath(); ctx.rect(left, top, right - left, bottom - top); ctx.clip();
    let drawn = false;
    for (const [index, trace] of (model.traces ?? [model]).entries()) {
      ctx.strokeStyle = index ? colors.secondary ?? colors.signal : colors.signal;
      if (trace.discrete) {
        if (!trace.decimated) {
          // Full samples have known half-open sample intervals. Clip each
          // independent illustrative hold to the viewport, including zoom
          // windows wholly inside the first or last sample. No interpolation.
          ctx.beginPath();
          for (const [sample,value] of trace.discrete) {
            const lo = Math.max(range.start,sample/trace.rate);
            const hi = Math.min(range.end,(sample+1)/trace.rate);
            if (hi <= lo) continue;
            ctx.moveTo(x(lo),y(value)); ctx.lineTo(x(hi),y(value));
            drawn = true;
          }
          ctx.stroke();
          continue;
        }
        // Only retained points, with actual indices. Never interpolate missing
        // samples in a min/max preview or invent data when zooming.
        const bins = new Map();
        for (const [sample, value] of trace.discrete) {
          const time = sample / trace.rate;
          if (time < range.start || time > range.end) continue;
          const pixel = Math.floor(x(time));
          const bin = bins.get(pixel);
          bins.set(pixel, bin ? [Math.min(bin[0],value),Math.max(bin[1],value)] : [value,value]);
        }
        ctx.beginPath();
        for (const [pixel, [lo,hi]] of bins) {
          ctx.moveTo(pixel, y(lo)+.5); ctx.lineTo(pixel, y(hi)-.5);
        }
        ctx.stroke();
        drawn = drawn || bins.size > 0;
        continue;
      }
      const points = samples(trace, range.start, range.end, right-left);
      if (!points.length) continue;
      drawn = true;
      ctx.beginPath();
      for (const p of points) { ctx.moveTo(x(p.x), y(p.low)); ctx.lineTo(x(p.x), y(p.high)); }
      ctx.stroke();
      ctx.beginPath();
      points.forEach((p, i) => i ? ctx.lineTo(x(p.x), y(p.value)) : ctx.moveTo(x(p.x), y(p.value)));
      ctx.stroke();
    }
    ctx.restore();
    if (!drawn) return null;
    return {width, left, right, top, bottom, range, model};
  }

  return {build, samples, fit, draw, shape, periodicBounds, arbitrary, builtin, dual, combine, inverted, sequenceTiming};
})();

export {WavegenPreview};

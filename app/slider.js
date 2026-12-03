/* The job box on the technician's 24 h bar: drag it, tap the bar, or use the keyboard to pick the start time.
     JobSlider.snap(t, o)          -> a start time in 10-min steps, clamped so the whole job fits in the bar
     JobSlider.fromX(x, w, o, c)   -> the start for a pointer at x px on a bar w px wide (c: the box's centre goes there)
     JobSlider.key(key, t, o)      -> the start after a key press (arrows ±10 min, PageUp/PageDown ±1 h, Home/End)
     JobSlider.runs / .ticks       -> the bar's colour phases and a time label at each phase boundary
   o = { d0, d1, dur, min, step }: the bar's day (ms, d0 midnight, d1 next midnight), the job's length (ms), the earliest
   allowed start (now, rounded down to a step; may be before d0) and the step (default 10 min). Pure: no DOM. */
(function (root) {
  const STEP = 10 * 60000, H = 3600000;
  const J = {
    bounds(o) {
      const step = o.step || STEP, lo = Math.max(o.d0, Math.ceil((o.min ?? o.d0) / step) * step);
      const hi = Math.max(lo, Math.floor((o.d1 - o.dur - o.d0) / step) * step + o.d0);   // the job ends by d1
      return [lo, hi];
    },
    snap(t, o) {
      const step = o.step || STEP, [lo, hi] = J.bounds(o);
      const s = o.d0 + Math.round((t - o.d0) / step) * step;
      return Math.min(hi, Math.max(lo, s));
    },
    fromX(x, w, o, centre) {
      const t = o.d0 + (Math.max(0, Math.min(w, x)) / w) * (o.d1 - o.d0);
      return J.snap(centre ? t - o.dur / 2 : t, o);
    },
    key(k, t, o) {
      const step = o.step || STEP, [lo, hi] = J.bounds(o);
      const d = { ArrowLeft: -step, ArrowDown: -step, ArrowRight: step, ArrowUp: step, PageDown: -H, PageUp: H }[k];
      if (k === "Home") return lo;
      if (k === "End") return hi;
      return d === undefined ? null : J.snap(t + d, o);
    },
    // the bar's phases: 10-min cells [start ms, class] -> runs [{a, b, cls}] (b = the next run's start, last one d1)
    runs(cells, d1) {
      const out = [];
      for (const [a, cls] of cells) {
        const last = out[out.length - 1];
        if (last && last.cls === cls) continue;
        if (last) last.b = a;
        out.push({ a, b: d1, cls });
      }
      return out;
    },
    // a label at every phase boundary (the exact time), staggered on two rows when two are closer than gap % of the
    // bar; a third one that close is left out (its tick mark stays). No boundary: the bar's two ends.
    ticks(runs, d0, d1, gap = 14) {
      const pct = (x) => ((x - d0) / (d1 - d0)) * 100;
      let ts = runs.slice(1).map((r) => r.a);
      if (!ts.length) ts = [d0, d1];
      const lastIn = [-1e9, -1e9];
      return ts.map((t) => {
        const p = pct(t), row = p - lastIn[0] >= gap ? 0 : p - lastIn[1] >= gap ? 1 : -1;
        if (row >= 0) lastIn[row] = p;
        return { t, pct: p, row };
      });
    },
  };
  root.JobSlider = J;
  if (typeof module !== "undefined") module.exports = J;
})(typeof window !== "undefined" ? window : globalThis);

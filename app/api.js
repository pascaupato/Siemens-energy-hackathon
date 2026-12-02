/* Client for the server checker (docs/SERVER_API.md, /api/checker).
 * The server owns the solver and the checker. The phone keeps the last can-start matrix it received:
 *   - with signal: the full matrix is refreshed every `refreshMin` minutes, and a job's row is refreshed before answering;
 *   - without signal: answers come from the stored row, with its age.
 * A row is a string with one character per 10-minute step from step k0: "1" = the job can start, "0" = it cannot,
 * "-" = no data. Verdicts follow INTERFACES §6 (GO / DELAY / NO_GO / NO_DATA).
 * Works in the browser (window.Api) and in node (require) for the tests.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Api = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const STEP_MS = 600000;
  const stepIndex = (ms) => Math.floor(ms / STEP_MS);
  const stepTime = (k) => k * STEP_MS;

  /** Verdict for `job` planned at `startMs` from a stored row.
   * row: {k0, can_start, min_hours}; horizonH: 24 (technician) or 120 (manager).
   * Returns {status, earliest_start?, next_start?} with times in ms. */
  function verdict(row, startMs, horizonH = 24) {
    const t = stepIndex(startMs) - row.k0, s = row.can_start, n = Math.round((row.min_hours || 0) * 6), H = Math.round(horizonH * 6);
    let nData = s.indexOf("-"); if (nData < 0) nData = s.length;
    if (t < 0 || t + n > nData) return { status: "NO_DATA" };
    if (s[t] === "1") return { status: "GO" };
    const hi = Math.min(t + H - n, nData - 1);
    for (let k = t + 1; k <= hi; k++) if (s[k] === "1") return { status: "DELAY", earliest_start: stepTime(row.k0 + k) };
    return { status: "NO_GO" };
  }

  /** Stretches of consecutive "1" in [fromMs, toMs): [{from, until}] in ms (until = last possible start + 10 min). */
  function startWindows(row, fromMs, toMs) {
    const out = [], s = row.can_start, a = Math.max(0, stepIndex(fromMs) - row.k0), b = Math.min(s.length, stepIndex(toMs) - row.k0);
    let i = a;
    while (i < b) {
      if (s[i] !== "1") { i++; continue; }
      let j = i; while (j < b && s[j] === "1") j++;
      out.push({ from: stepTime(row.k0 + i), until: stepTime(row.k0 + j) });
      i = j;
    }
    return out;
  }

  /** Client with a key/value store ({get(k,d), set(k,v)}), a fetch function and a clock. */
  function create(opts) {
    const store = opts.store, fetchFn = opts.fetch, clock = opts.clock || (() => Date.now());
    const headers = () => Object.assign({ "content-type": "application/json" }, opts.key && opts.key() ? { "X-FSA-Key": opts.key() } : {});
    const online = opts.online || (() => true);
    const refreshMin = () => (opts.refreshMin ? opts.refreshMin() : 15);
    const qs = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&");

    const matrix = () => store.get("checker", null);
    function ageMin() { const m = matrix(); return m ? Math.max(0, Math.round((clock() - m.received_at) / 60000)) : null; }

    async function getJson(path) {
      const r = await fetchFn(path, { headers: headers() });
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }

    /** Full matrix refresh. Skipped when offline or when the stored one is younger than refreshMin (unless force). */
    async function refresh(q = {}, force = false) {
      const m = matrix();
      if (!online()) return { ok: false, reason: "offline", matrix: m };
      if (!force && m && ageMin() < refreshMin() && sameQuery(m.query, q)) return { ok: true, cached: true, matrix: m };
      try {
        const x = await getJson("api/checker?" + qs(q));
        const stored = { ...x, query: q, received_at: clock() };
        store.set("checker", stored);
        return { ok: true, matrix: stored };
      } catch (e) { return { ok: false, reason: String(e.message || e), matrix: m }; }
    }
    const sameQuery = (a, b) => JSON.stringify(a || {}) === JSON.stringify(b || {});

    /** The row for a job: refreshed from the server when there is signal, otherwise the stored one.
     * Returns {row, fresh, age_min} or {row: null} when nothing is stored. */
    async function row(job, startMs, q = {}) {
      if (online()) {
        try {
          const x = await getJson("api/checker/row?" + qs({ ...q, job, start: new Date(startMs).toISOString() }));
          const m = matrix() || { jobs: [], can_start: {}, min_hours: {}, query: q };
          if (m.k0 === undefined || m.k0 === x.k0) {           // same grid: replace the row in place
            m.k0 = x.k0; m.can_start = { ...m.can_start, [job]: x.can_start };
            if (x.min_hours !== undefined) m.min_hours = { ...m.min_hours, [job]: x.min_hours };
            if (!m.jobs.includes(job)) m.jobs = m.jobs.concat(job);
            m.received_at = clock(); store.set("checker", m);
          }
          return { row: { k0: x.k0, can_start: x.can_start, min_hours: x.min_hours !== undefined ? x.min_hours : (m.min_hours || {})[job] }, go: x.go, fresh: true, age_min: 0 };
        } catch (e) { /* fall through to the stored row */ }
      }
      const m = matrix();
      if (!m || !m.can_start || !m.can_start[job]) return { row: null, fresh: false, age_min: null };
      return { row: { k0: m.k0, can_start: m.can_start[job], min_hours: m.min_hours[job] }, fresh: false, age_min: ageMin() };
    }

    /** Verdict for a job: server row when possible, stored row otherwise, always with the data age. */
    async function check(job, startMs, horizonH = 24, q = {}) {
      const r = await row(job, startMs, q);
      if (!r.row) return { status: "NO_DATA", source: "none", age_min: null };
      return { ...verdict(r.row, startMs, horizonH), source: r.fresh ? "server" : "stored", age_min: r.age_min, row: r.row };
    }

    /** Chat with the server agent: the whole conversation goes every time (stateless server). */
    async function chat(messages, extra = {}) {
      const r = await fetchFn("api/chat", { method: "POST", headers: headers(), body: JSON.stringify({ messages, ...extra }) });
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }

    return { refresh, row, check, chat, matrix, ageMin };
  }

  return { create, verdict, startWindows, stepIndex, stepTime, STEP_MS };
});

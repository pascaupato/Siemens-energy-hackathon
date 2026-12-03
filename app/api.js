/* Client for the server checker (contract 2.1, docs/SERVER_API.md: GET /api/checker, POST /api/chat).
 * The server owns the solver and the checker. The phone keeps the last rows it received, one per job:
 *   - with signal: every row is refreshed every `refreshMin` minutes, and a job's row is refreshed
 *     (`job=…&refresh=1`) before answering about it;
 *   - without signal: answers come from the stored row, with its age.
 * ROW = {job, kind:"can_start", t0, step_min:10, n, starts:"0101…", need_steps, min_hours, data_until, updated, data_age_s, go}
 * Verdicts follow core/checker.verdict: GO / DELAY / NO_GO / NO_DATA.
 * Works in the browser (window.Api) and in node (require) for the tests.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Api = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const STEP_MS = 600000;
  const ms = (x) => (typeof x === "number" ? (x < 1e11 ? x * 1000 : x) : Date.parse(x));   // ISO, unix s or unix ms
  const stepMs = (row) => (row.step_min || 10) * 60000;
  const col = (row, tMs) => Math.floor((tMs - ms(row.t0)) / stepMs(row));
  const colTime = (row, c) => ms(row.t0) + c * stepMs(row);
  const dataCols = (row) => (row.data_until == null ? row.starts.length : Math.min(row.starts.length, Math.ceil((ms(row.data_until) - ms(row.t0)) / stepMs(row))));
  const HOURS = { tech: 48, manager: 144 };          // a row must cover start + horizon (24 h / 120 h)
  const HORIZON = { tech: 24, manager: 120 };

  /** Verdict for the row's job planned at `startMs` (= core/checker.verdict).
   * Returns {status, earliest_start?} with times in ms. */
  function verdict(row, startMs, horizonH = 24) {
    const c = col(row, startMs), n = row.need_steps, s = row.starts, nd = dataCols(row);
    if (c < 0 || c + n > nd) return { status: "NO_DATA" };
    if (s[c] === "1") return { status: "GO" };
    const hi = Math.min(c + Math.round(horizonH * 6) - n, s.length - 1);
    for (let k = c + 1; k <= hi; k++) if (s[k] === "1") return { status: "DELAY", earliest_start: colTime(row, k) };
    return { status: "NO_GO" };
  }

  /** Stretches of consecutive "1" in [fromMs, toMs): [{from, until}] in ms (until = last possible start + 10 min). */
  function startWindows(row, fromMs, toMs) {
    const out = [], s = row.starts, a = Math.max(0, col(row, fromMs)), b = Math.min(s.length, col(row, toMs));
    let i = a;
    while (i < b) {
      if (s[i] !== "1") { i++; continue; }
      let j = i; while (j < b && s[j] === "1") j++;
      out.push({ from: colTime(row, i), until: colTime(row, j) });
      i = j;
    }
    return out;
  }

  /** Client. opts: store {get(k,d), set(k,v)}, fetch, clock() ms, online(), refreshMin(), key(), query() → {site, now, role}. */
  function create(opts) {
    const store = opts.store, fetchFn = opts.fetch, clock = opts.clock || (() => Date.now());
    const headers = () => Object.assign({ "content-type": "application/json" }, opts.key && opts.key() ? { "X-FSA-Key": opts.key() } : {});
    const online = opts.online || (() => true);
    const refreshMin = () => (opts.refreshMin ? opts.refreshMin() : 15);
    const query = () => (opts.query ? opts.query() : {});
    const qs = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&");
    const params = (extra = {}) => { const q = query(); return { site: q.site, now: q.now, hours: HOURS[q.role] || HOURS.tech, ...extra }; };
    const scope = () => { const q = query(); return [q.site || "", q.now || "", q.role || ""].join("|"); };   // rows of another site / scenario / role are not reused

    const saved = () => { const x = store.get("checker", null); return x && x.scope === scope() ? x : null; };
    const rows = () => (saved() || { rows: {} }).rows;
    function ageMin(job) {
      const x = saved(); if (!x) return null;
      const at = job ? (x.received[job] || null) : Math.min(...Object.values(x.received));
      return at == null || !isFinite(at) ? null : Math.max(0, Math.round((clock() - at) / 60000));
    }
    function keep(list) {
      const x = saved() || { scope: scope(), rows: {}, received: {} };
      for (const r of list) { x.rows[r.job] = r; x.received[r.job] = clock(); }
      store.set("checker", x);
    }
    async function get(p) {
      const r = await fetchFn("api/checker?" + qs(p), { headers: headers() });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const body = await r.json();
      if (!body || !Array.isArray(body.rows)) throw new Error("bad checker response");
      return body.rows;
    }

    /** Every row. Skipped when offline or when the stored rows are younger than refreshMin (unless force). */
    async function refresh(force = false) {
      if (!online()) return { ok: false, reason: "offline" };
      const a = ageMin();
      if (!force && a !== null && a < refreshMin()) return { ok: true, cached: true };
      try { keep(await get(params())); return { ok: true }; } catch (e) { return { ok: false, reason: String(e.message || e) }; }
    }

    /** A job's row: recomputed on the server when there is signal, otherwise the stored one. */
    async function row(job) {
      if (online()) {
        try { const [r] = await get(params({ job, refresh: 1 })); if (r) { keep([r]); return { row: r, fresh: true, age_min: 0 }; } } catch (e) { /* stored row */ }
      }
      const r = rows()[job];
      return r ? { row: r, fresh: false, age_min: ageMin(job) } : { row: null, fresh: false, age_min: null };
    }

    /** Verdict for a job planned at startMs, with where it came from and how old the data is. */
    async function check(job, startMs) {
      const r = await row(job), H = HORIZON[query().role] || HORIZON.tech;
      if (!r.row) return { status: "NO_DATA", source: "none", age_min: null };
      return { ...verdict(r.row, startMs, H), source: r.fresh ? "server" : "stored", age_min: r.age_min, row: r.row };
    }

    /** Reason cache (GET /api/reasons): why each step fails, per job, and the raw weather, from now for the role's
     * horizon. Refreshed with the rows; kept for offline wording ("why", "what's the weather"). Never a verdict. */
    async function refreshReasons(force = false) {
      if (!online()) return { ok: false, reason: "offline" };
      const x = store.get("reasons", null);
      if (!force && x && x.scope === scope() && (clock() - x.received_at) / 60000 < refreshMin()) return { ok: true, cached: true };
      try {
        const p = params(), r = await fetchFn("api/reasons?" + qs({ site: p.site, now: p.now, hours: p.hours }), { headers: headers() });
        if (!r.ok) throw new Error("HTTP " + r.status);
        const body = await r.json();
        if (!body || !body.jobs) throw new Error("bad reasons response");
        store.set("reasons", { ...body, scope: scope(), received_at: clock() });
        return { ok: true };
      } catch (e) { return { ok: false, reason: String(e.message || e) }; }
    }
    const savedReasons = () => { const x = store.get("reasons", null); return x && x.scope === scope() ? x : null; };
    function reasons(job) {
      const x = savedReasons(), j = x && x.jobs[job];
      return j ? { t0: x.t0, step_min: x.step_min, fail: j.fail, conditions: j.conditions, min_hours: j.min_hours, vars: j.vars || null } : null;
    }
    function weather(t) {
      const x = savedReasons(); if (!x || !x.weather) return {};
      const i = Math.floor((t - ms(x.t0)) / ((x.step_min || 10) * 60000)), o = {};
      for (const [v, w] of Object.entries(x.weather)) { const vs = w.values || []; o[v] = i >= 0 && i < vs.length ? vs[i] : null; }
      return o;
    }
    function weatherSeries(variable) {
      const x = savedReasons(), w = x && x.weather && x.weather[variable];
      return w ? { t0: ms(x.t0), step: (x.step_min || 10) * 60000, values: w.values || [] } : null;
    }

    /** Server agent: the whole conversation goes every time (stateless server). */
    async function chat(messages, extra = {}) {
      const q = query();
      const r = await fetchFn("api/chat", { method: "POST", headers: headers(), body: JSON.stringify({ messages, site: q.site, now: q.now, ...extra }) });
      if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
      return r.json();
    }

    /** Server agent explains one verdict (POST /api/explain). Cached on the phone per (site, now, job, start, lang),
        like on the server; at most 60 kept. Throws with .status (503 = no model on the server) so the caller can show
        its own rules text instead. */
    async function explain(job, startMs, lang) {
      const q = query(), start = new Date(startMs).toISOString(), k = [q.site, q.now, job, start, lang, q.role].join("|");
      const box = store.get("explain", {}) || {};
      if (box[k]) return { ...box[k], cached: true };
      const r = await fetchFn("api/explain", { method: "POST", headers: headers(), body: JSON.stringify({ site: q.site, now: q.now, job, start, lang }) });
      if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
      const j = await r.json(), keys = Object.keys(box);
      if (keys.length >= 60) delete box[keys[0]];
      box[k] = { text: j.text, guard: j.guard, lang: j.lang };
      store.set("explain", box);
      return j;
    }

    /** POST as server-sent events (fetch + ReadableStream; EventSource is GET-only). onEvent(name, data) for
        "cards" (at once), "delta" (one guarded sentence) and "done". Resolves {cards, text, guard, path}. Throws on an
        HTTP error, an "error" event or a stream that ends before "done": the caller then uses chat()/explain(). */
    async function sse(path, body, onEvent, timeoutMs) {
      const ac = timeoutMs && typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = ac ? setTimeout(() => ac.abort(), timeoutMs) : null;   // too slow: the caller keeps what it has
      try { return await sseRun(path, body, onEvent, ac); } finally { if (timer) clearTimeout(timer); }
    }
    async function sseRun(path, body, onEvent, ac) {
      const r = await fetchFn(path, { method: "POST", headers: headers(), body: JSON.stringify(body), ...(ac ? { signal: ac.signal } : {}) });
      const type = (r.headers && r.headers.get && r.headers.get("Content-Type")) || "";
      if (!r.ok || !r.body || !/event-stream/.test(type)) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
      const rd = r.body.getReader(), dec = new TextDecoder(), out = { cards: [], text: "" };
      let buf = "", done = false;
      for (;;) {
        const { value, done: end } = await rd.read();
        if (end) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const block = buf.slice(0, i); buf = buf.slice(i + 2);
          let ev = "message", data = "";
          for (const l of block.split("\n")) { if (l.startsWith("event: ")) ev = l.slice(7); else if (l.startsWith("data: ")) data += l.slice(6); }
          const d = data ? JSON.parse(data) : null;
          if (ev === "error") throw new Error((d && d.error) || "stream error");
          if (ev === "cards") out.cards = d || [];
          if (ev === "delta") out.text += (out.text ? " " : "") + d;
          if (ev === "done") { Object.assign(out, d); done = true; }
          if (onEvent) onEvent(ev, d);
        }
      }
      if (!done) throw new Error("stream ended before done");
      return out;
    }
    function chatStream(messages, extra, onEvent) {
      const q = query();
      return sse("api/chat/stream", { messages, site: q.site, now: q.now, ...(extra || {}) }, onEvent);
    }
    function explainStream(job, startMs, lang, onEvent) {
      const q = query();
      return sse("api/explain/stream", { site: q.site, now: q.now, job, start: new Date(startMs).toISOString(), lang }, onEvent);
    }

    /** Rules -> AI: the phone's rules answer (text + the card request + its cards) for the server model to make fuller.
        Events as sse(); "cards" carries {cards, mismatch} (the server's cards win). 20 s, then it throws. */
    function refineStream(question, rulesText, card, cards, extra, onEvent, timeoutMs = 20000) {
      const q = query();
      return sse("api/refine/stream", { site: q.site, now: q.now, question, rules_text: rulesText, card, cards, ...(extra || {}) }, onEvent, timeoutMs);
    }

    return { refresh, refreshReasons, reasonsRaw: () => savedReasons(), row, check, chat, chatStream, explain, explainStream, refineStream, rows, ageMin, reasons, weather, weatherSeries };
  }

  return { create, verdict, startWindows, STEP_MS, HOURS, HORIZON };
});

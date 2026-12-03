/* On-device safety agent.
 *
 *   understand  →  the technician's words (typed or spoken, EN/ES/DE) become ONE tool call:
 *                  on-device LLM (WebLLM, JSON-schema constrained)  →  cloud LLM via our server (if signal)  →  keyword rules.
 *   act         →  the tool runs the deterministic engine (engine.js). The engine decides GO / DELAY / NO-GO.
 *   answer      →  a fixed template (EN/ES/DE) fills in the engine's numbers: no number reaches the technician
 *                  that the engine did not compute. (verifyNumbers() is the check for any future LLM-worded reply.)
 *   watch       →  while a job is running: tiered alerts, "Got it", "I'm down", escalation to ground.
 *
 * Pattern from field deployments (Crane AI EaseHealth, Kakao Mobility, Apple Foundation Models tool calling):
 * the model never produces the safety-critical output; it only routes the question and words the answer.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./engine.js"), require("./rules.js"));
  else root.Agent = factory(root.Engine, root.Rules);
})(typeof self !== "undefined" ? self : this, function (E, R) {
  "use strict";
  const H = 3600000, MIN = 60000;
  const HIGH_RISK = new Set(["lightning", "ice", "wind"]);   // reported hazards that are always too much for someone on the tower
  const TOOLS = ["check_task", "find_window", "conditions_now", "week_overview", "report_hazard", "confirm_down", "acknowledge", "help"];
  // Team tools: only offered to the model when the app knows who is talking (tctx = {role, me, crew: [names]}).
  const TEAM_TOOLS = ["worker_plan", "who_can", "team_status"];
  const HAZ = ["lightning", "wind", "rain", "ice", "fog", "other"];
  const DAYS = ["today", "tomorrow", "day_after", "mon", "tue", "wed", "thu", "fri", "sat", "sun"];
  const MODELS = {
    small: { id: "Qwen3.5-0.8B-q4f16_1-MLC", gb: 1.6, label: "Qwen3.5 0.8B" },
    phone: { id: "Qwen3.5-2B-q4f16_1-MLC", gb: 2.2, label: "Qwen3.5 2B" },
    laptop: { id: "Qwen3.5-4B-q4f16_1-MLC", gb: 3.4, label: "Qwen3.5 4B" },
  };

  // ------------------------------------------------------------------ words
  const W = {
    en: {
      GO: "GO", DELAY: "DELAY", NO_GO: "NO-GO", NO_DATA: "NO DATA",
      go: "{task} {day} {a}–{b}: all limits met for the whole window. Latest start {latest}.",
      goOpen: "{task} {day} {a}–{b}: all limits met for the whole window, and conditions stay good for the rest of the working day.",
      goCaution: "Close to the limit: {list}.",
      delay: "Not at {a}: {why}. Next safe window {day2} {c}–{d} (start by {latest}).", delayNext: "Next safe window: {day2} {c}–{d} (start by {latest}).", nogoBare: "No continuous {h} h window in the next {hz} h.",
      nogo: "No continuous {h} h window in the next {hz} h. Main issue: {why}.",
      nogoNext: "Next possible window: {day} {a}–{b}.",
      nogoNone: "Nothing suitable in the forecast. Talk to your site manager.",
      safest: "Safest slot: {day} {a}–{b} (furthest from the limits).",
      human: "Final authorisation stays with your supervisor.",
      noData: "no data: {v} {t} UTC", staleGo: "⚠︎ Forecast is {age} old. Update it before you start: this GO may be out of date.",
      nodata: "No forecast for that time. Update the forecast when you have signal.",
      topicNow: "{v} now {x} {u}; next 3 h between {lo} and {hi} {u}.", topicOk: "Within the {task} limit ({lim}).", topicBad: "It breaks the {task} limit ({lim}) in the next 3 h — check the task.", topicNoLimit: "{task} has no limit on it.",
      now: "Now ({t}): wind {ws} m/s, gusts {wg} m/s, {temp} °C, rain {tp} mm, lightning {lpi} %.",
      nowNext: "Next change for {task}: {why}.",
      week: "Next 7 days: {list}.",
      weekNone: "none",
      reported: "Logged: {haz}. Treat it as NO-GO for the next 2 h. Ground has been told{queued}.",
      reportedGround: "Sent to ground control: {haz}. They decide what to do — wait for their answer{queued}.",
      queued: " (queued — will send when there is signal)",
      down: "Thanks — you are down. Job closed and ground informed{queued}.",
      downNoJob: "Noted: you are on the ground{queued}.",
      ack: "Got it — alert acknowledged.",
      cancelled: "OK, forgotten. What do you need?",
      help: "Try: “Can I do the inspection at 10?”, “When can we repair the blade?”, “I'm down”, “I see lightning”.",
      whichTask: "Which task? Inspection, blade repair, blade swap, crane, major repair or site access.",
      hz: { lightning: "lightning", wind: "strong wind", rain: "rain", ice: "ice", fog: "low visibility", other: "a hazard" },
      v: { wind_speed: "wind", wind_gust: "gusts", lightning: "lightning risk", precipitation: "rain", blade_ice: "blade ice",
        temperature: "temperature", humidity: "humidity", visibility: "visibility" },
      why: "{v} {worst} {u} (limit {op} {lim}) from {t}", upTo: ", up to {w} {u}",
      alert: {
        info: "Heads-up: {why}. Plan to be down by {down}.",
        warn: "Start coming down now — be down by {down}. Reason: {why}.",
        crit: "STOP AND COME DOWN NOW. {why}.",
        end: "Your planned window ends at {t}. Finish and come down.",
        esc: "No “I'm down” from you after {m} min. Ground has been alerted{queued}.",
        rep: "You reported {haz}. Stop and come down.",
        repGround: "You reported {haz}. Ground control decides — stay safe and wait for their answer.",
      },
      day: { today: "today", tomorrow: "tomorrow" },
      by: { llm: "on-device AI", cloud: "cloud AI", rules: "on-device rules" },
    },
    es: {
      GO: "GO", DELAY: "ESPERAR", NO_GO: "NO-GO", NO_DATA: "SIN DATOS",
      go: "{task} {day} {a}–{b}: se cumplen todos los límites durante toda la ventana. Último inicio posible: {latest}.",
      goOpen: "{task} {day} {a}–{b}: se cumplen todos los límites durante toda la ventana, y sigue bien el resto de la jornada.",
      goCaution: "Cerca del límite: {list}.",
      delay: "A las {a} no: {why}. Próxima ventana segura {day2} {c}–{d} (último inicio: {latest}).", delayNext: "Próxima ventana segura: {day2} {c}–{d} (último inicio: {latest}).", nogoBare: "No hay ventana continua de {h} h en las próximas {hz} h.",
      nogo: "No hay ventana continua de {h} h en las próximas {hz} h. Motivo principal: {why}.",
      nogoNext: "Próxima ventana posible: {day} {a}–{b}.",
      nogoNone: "Nada adecuado en la previsión. Habla con tu jefe de parque.",
      safest: "Hueco más seguro: {day} {a}–{b} (lo más lejos de los límites).",
      human: "La autorización final la da tu supervisor.",
      noData: "sin dato: {v} {t} UTC", staleGo: "⚠︎ La previsión tiene {age}. Actualízala antes de empezar: este GO puede estar desfasado.",
      nodata: "No hay previsión para esa hora. Actualiza cuando tengas cobertura.",
      topicNow: "{v} ahora: {x} {u}; próximas 3 h entre {lo} y {hi} {u}.", topicOk: "Dentro del límite para {task} ({lim}).", topicBad: "Supera el límite para {task} ({lim}) en las próximas 3 h — comprueba la tarea.", topicNoLimit: "{task} no tiene límite de eso.",
      now: "Ahora ({t}): viento {ws} m/s, rachas {wg} m/s, {temp} °C, lluvia {tp} mm, rayos {lpi} %.",
      nowNext: "Próximo cambio para {task}: {why}.",
      week: "Próximos 7 días: {list}.",
      weekNone: "ninguna",
      reported: "Registrado: {haz}. Considéralo NO-GO las próximas 2 h. Avisado a tierra{queued}.",
      reportedGround: "Enviado a control de tierra: {haz}. Ellos deciden qué hacer; espera su respuesta{queued}.",
      queued: " (en cola — se enviará cuando haya cobertura)",
      down: "Perfecto, estás abajo. Trabajo cerrado y tierra avisada{queued}.",
      downNoJob: "Anotado: estás en el suelo{queued}.",
      ack: "Entendido — aviso confirmado.",
      cancelled: "Vale, lo dejamos. ¿Qué necesitas?",
      help: "Prueba: «¿Puedo hacer la inspección a las 10?», «¿Cuándo podemos reparar la pala?», «Estoy abajo», «Veo rayos».",
      whichTask: "¿Qué tarea? Inspección, reparación de pala, cambio de pala, grúa, correctivo o acceso.",
      hz: { lightning: "rayos", wind: "viento fuerte", rain: "lluvia", ice: "hielo", fog: "poca visibilidad", other: "un peligro" },
      v: { wind_speed: "viento", wind_gust: "rachas", lightning: "riesgo de rayos", precipitation: "lluvia", blade_ice: "hielo en pala",
        temperature: "temperatura", humidity: "humedad", visibility: "visibilidad" },
      why: "{v} {worst} {u} (límite {op} {lim}) desde las {t}", upTo: ", hasta {w} {u}",
      alert: {
        info: "Atención: {why}. Planifica estar abajo antes de las {down}.",
        warn: "Empieza a bajar ya — abajo antes de las {down}. Motivo: {why}.",
        crit: "PARA Y BAJA YA. {why}.",
        end: "Tu ventana termina a las {t}. Acaba y baja.",
        esc: "Sin «Estoy abajo» tras {m} min. Se ha avisado a tierra{queued}.",
        rep: "Has avisado de {haz}. Para y baja.",
        repGround: "Has avisado de {haz}. Decide control de tierra; quédate en lugar seguro y espera su respuesta.",
      },
      day: { today: "hoy", tomorrow: "mañana" },
      by: { llm: "IA en el móvil", cloud: "IA en la nube", rules: "reglas en el móvil" },
    },
    de: {
      GO: "GO", DELAY: "WARTEN", NO_GO: "NO-GO", NO_DATA: "KEINE DATEN",
      go: "{task} {day} {a}–{b}: alle Grenzwerte im ganzen Fenster eingehalten. Spätester Beginn {latest}.",
      goOpen: "{task} {day} {a}–{b}: alle Grenzwerte im ganzen Fenster eingehalten, und es bleibt den restlichen Arbeitstag gut.",
      goCaution: "Nahe am Grenzwert: {list}.",
      delay: "Nicht um {a}: {why}. Nächstes sicheres Fenster {day2} {c}–{d} (Beginn bis {latest}).", delayNext: "Nächstes sicheres Fenster: {day2} {c}–{d} (Beginn bis {latest}).", nogoBare: "Kein durchgehendes {h}-h-Fenster in den nächsten {hz} h.",
      nogo: "Kein durchgehendes {h}-h-Fenster in den nächsten {hz} h. Hauptgrund: {why}.",
      nogoNext: "Nächstes mögliches Fenster: {day} {a}–{b}.",
      nogoNone: "Nichts Passendes in der Prognose. Sprich mit der Parkleitung.",
      safest: "Sicherstes Fenster: {day} {a}–{b} (am weitesten von den Grenzwerten).",
      human: "Die endgültige Freigabe gibt dein Vorgesetzter.",
      noData: "keine Daten: {v} {t} UTC", staleGo: "⚠︎ Die Prognose ist {age} alt. Vor dem Start aktualisieren: dieses GO kann veraltet sein.",
      nodata: "Keine Prognose für diese Zeit. Bei Netz aktualisieren.",
      topicNow: "{v} jetzt {x} {u}; nächste 3 h zwischen {lo} und {hi} {u}.", topicOk: "Innerhalb des Grenzwerts für {task} ({lim}).", topicBad: "Überschreitet den Grenzwert für {task} ({lim}) in den nächsten 3 h — Aufgabe prüfen.", topicNoLimit: "{task} hat dafür keinen Grenzwert.",
      now: "Jetzt ({t}): Wind {ws} m/s, Böen {wg} m/s, {temp} °C, Regen {tp} mm, Blitz {lpi} %.",
      nowNext: "Nächste Änderung für {task}: {why}.",
      week: "Nächste 7 Tage: {list}.",
      weekNone: "keine",
      reported: "Erfasst: {haz}. Die nächsten 2 h gilt NO-GO. Boden informiert{queued}.",
      reportedGround: "An die Bodenkontrolle gesendet: {haz}. Sie entscheidet — warte auf die Antwort{queued}.",
      queued: " (in Warteschlange — wird bei Netz gesendet)",
      down: "Danke — du bist unten. Auftrag geschlossen, Boden informiert{queued}.",
      downNoJob: "Notiert: du bist am Boden{queued}.",
      ack: "Verstanden — Warnung bestätigt.",
      cancelled: "Okay, vergessen. Was brauchst du?",
      help: "Versuch: „Kann ich die Inspektion um 10 machen?“, „Wann können wir das Blatt reparieren?“, „Ich bin unten“, „Ich sehe Blitze“.",
      whichTask: "Welche Aufgabe? Inspektion, Blattreparatur, Blatttausch, Kran, Instandsetzung oder Zugang.",
      hz: { lightning: "Blitze", wind: "starken Wind", rain: "Regen", ice: "Eis", fog: "schlechte Sicht", other: "eine Gefahr" },
      v: { wind_speed: "Wind", wind_gust: "Böen", lightning: "Blitzrisiko", precipitation: "Regen", blade_ice: "Blatteis",
        temperature: "Temperatur", humidity: "Feuchte", visibility: "Sicht" },
      why: "{v} {worst} {u} (Grenze {op} {lim}) ab {t}", upTo: ", bis {w} {u}",
      alert: {
        info: "Hinweis: {why}. Plane, bis {down} unten zu sein.",
        warn: "Jetzt absteigen — unten bis {down}. Grund: {why}.",
        crit: "STOPP, SOFORT ABSTEIGEN. {why}.",
        end: "Dein Fenster endet um {t}. Abschließen und absteigen.",
        esc: "Kein „Ich bin unten“ nach {m} min. Boden wurde alarmiert{queued}.",
        rep: "Du hast {haz} gemeldet. Stopp und absteigen.",
        repGround: "Du hast {haz} gemeldet. Die Bodenkontrolle entscheidet — bleib sicher und warte auf die Antwort.",
      },
      day: { today: "heute", tomorrow: "morgen" },
      by: { llm: "KI auf dem Handy", cloud: "Cloud-KI", rules: "Regeln auf dem Handy" },
    },
  };
  const fill = (s, o) => s.replace(/\{(\w+)\}/g, (_, k) => (o[k] === undefined || o[k] === null ? "" : o[k]));

  // ------------------------------------------------------------------ keyword understanding → rules.js
  const WD = R.WD;
  const parseKeywords = (text, uiLang) => { const p = R.parse(text, uiLang); delete p.norm; return p; };
  const detectLang = (text, fb) => R.detectLang(R.normalise(text).t, fb);

  // ------------------------------------------------------------------ on-device LLM (WebLLM) — optional
  const llm = { engine: null, state: "off", progress: 0, model: null, error: null };
  const hasWebGPU = () => typeof navigator !== "undefined" && !!navigator.gpu;
  function pickModel() {
    const mobile = typeof navigator !== "undefined" && /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent || "");
    const mem = (typeof navigator !== "undefined" && navigator.deviceMemory) || 8;
    if (mobile) return mem >= 8 ? "phone" : "small";
    return "laptop";
  }
  async function loadLLM(which, onProgress) {
    if (llm.engine && llm.model === (MODELS[which] || {}).id) return true;
    if (!hasWebGPU()) { llm.state = "unsupported"; onProgress && onProgress(llm); return false; }
    const m = MODELS[which] || MODELS[pickModel()];
    llm.state = "loading"; llm.progress = 0; llm.model = m.id; onProgress && onProgress(llm);
    try {
      const webllm = await import("./vendor/web-llm.js");
      if (llm.engine) { try { await llm.engine.unload(); } catch (e) { /* */ } }
      llm.engine = await webllm.CreateMLCEngine(m.id, {
        initProgressCallback: (p) => { llm.progress = p.progress || 0; llm.text = p.text; onProgress && onProgress(llm); },
      });
      llm.state = "ready"; onProgress && onProgress(llm);
      return true;
    } catch (e) {
      llm.state = "error"; llm.error = String((e && e.message) || e); llm.engine = null; onProgress && onProgress(llm);
      return false;
    }
  }

  // grammar-friendly schema: every field required, "none" instead of null (no union types for the JSON grammar engine)
  function intentSchema(taskIds, tctx) {
    const sch = {
      type: "object",
      properties: {
        tool: { type: "string", enum: tctx ? [...TOOLS, ...TEAM_TOOLS] : TOOLS },
        task: { type: "string", enum: [...taskIds, "none"] },
        day: { type: "string", enum: [...DAYS, "none"] },
        time: { type: "string", pattern: "^(none|([01][0-9]|2[0-3]):[0-5][0-9])$" },
        hours: { type: "number" },
        hazard: { type: "string", enum: [...HAZ, "none"] },
        lang: { type: "string", enum: ["en", "es", "de"] },
      },
      required: ["tool", "task", "day", "time", "hours", "hazard", "lang"],
    };
    if (tctx) { sch.properties.person = { type: "string", maxLength: 24 }; sch.required.push("person"); }
    return sch;
  }
  function systemPrompt(taskIds, tctx) {
    const base = [
      "You route questions from wind-turbine technicians to ONE tool. Reply with JSON only.",
      "Tools: check_task (can I do task X at time/day?), find_window (when can I do X?), conditions_now (weather now),",
      "week_overview (7-day plan for all tasks), report_hazard (technician SEES/HEARS a hazard on site),",
      "confirm_down (technician says they are down/on the ground), acknowledge (ok/got it), help (anything else).",
      "Tasks: " + taskIds.join(", ") + ". Use \"none\" (or hours 0) when not said. time is 24h HH:MM. lang = language of the message.",
      "Task hints: blade_delamination = blade repair/resin/leading edge; blade_replacement = swap/change a blade; major_corrective = gearbox/generator/big repair; site_access = drive/get into the site.",
      "check_task = a specific start ('at 10', 'now', 'on Friday at 8', 'go or no-go'); find_window = asks WHEN / best time / next slot / window.",
      "Repair/fix/patch a blade = blade_delamination; swap/change/replace a blade = blade_replacement.",
      "day: hoy/heute=today, mañana/morgen=tomorrow, pasado mañana/übermorgen/day after tomorrow=day_after, weekdays mon..sun (lunes/Montag=mon, viernes/Freitag=fri, sábado/Samstag=sat).",
      "A hazard described as happening now ('gusts getting strong up here', 'ice on the blade') = report_hazard.",
      "Safety: 'going down', 'not down yet', 'voy bajando', 'noch nicht unten' are acknowledge, NOT confirm_down.",
      "Examples:",
      '"¿Puedo hacer la inspección a las 10?" -> {"tool":"check_task","task":"inspection","day":"none","time":"10:00","hours":0,"hazard":"none","lang":"es"}',
      '"When can we swap the blade tomorrow?" -> {"tool":"find_window","task":"blade_replacement","day":"tomorrow","time":"none","hours":0,"hazard":"none","lang":"en"}',
      '"Ich bin unten" -> {"tool":"confirm_down","task":"none","day":"none","time":"none","hours":0,"hazard":"none","lang":"de"}',
      '"Veo rayos al oeste" -> {"tool":"report_hazard","task":"none","day":"none","time":"none","hours":0,"hazard":"lightning","lang":"es"}',
      '"Kran morgen um 8 für 6 Stunden?" -> {"tool":"check_task","task":"crane","day":"tomorrow","time":"08:00","hours":6,"hazard":"none","lang":"de"}',
      '"how windy is it now" -> {"tool":"conditions_now","task":"none","day":"none","time":"none","hours":0,"hazard":"wind","lang":"en"}',
      '"voy bajando" -> {"tool":"acknowledge","task":"none","day":"none","time":"none","hours":0,"hazard":"none","lang":"es"}',
    ];
    if (!tctx) return base.join("\n");
    const N = '"task":"none","day":"none","time":"none","hours":0,"hazard":"none"';
    return base.concat([
      "",
      "TEAM. The person writing is " + (tctx.role === "manager" ? "the SITE MANAGER" : "technician " + tctx.me) + ". Crew: " + tctx.crew.join(", ") + ".",
      "Extra tools: worker_plan (what a person does / their jobs / where they are; person = that name as written, or \"me\" for the writer's own jobs),",
      "who_can (who in the crew can do / is free for task X), team_status (how is the whole crew / everyone / who is on a tower).",
      "Field person: a person's name exactly as written in the message (even if not in the crew), \"me\" for the writer, or \"none\". Never invent a name.",
      "Examples:",
      '"¿en qué anda Benja esta tarde?" -> {"tool":"worker_plan",' + N.replace('"day":"none"', '"day":"today"') + ',"lang":"es","person":"Benja"}',
      '"is anyone free for the crane on Thursday?" -> {"tool":"who_can","task":"crane","day":"thu","time":"none","hours":0,"hazard":"none","lang":"en","person":"none"}',
      '"wie läuft es bei den Jungs da draußen?" -> {"tool":"team_status",' + N + ',"lang":"de","person":"none"}',
      '"qué me toca mañana" -> {"tool":"worker_plan",' + N.replace('"day":"none"', '"day":"tomorrow"') + ',"lang":"es","person":"me"}',
      '"¿Puedo hacer la inspección a las 10?" -> {"tool":"check_task","task":"inspection","day":"none","time":"10:00","hours":0,"hazard":"none","lang":"es","person":"none"}',
    ]).join("\n");
  }
  function validIntent(o, taskIds, tctx) {
    if (!o || typeof o !== "object" || !(TOOLS.includes(o.tool) || (tctx && TEAM_TOOLS.includes(o.tool)))) return null;
    const out = { tool: o.tool, task: taskIds.includes(o.task) ? o.task : null, day: DAYS.includes(o.day) ? o.day : null,
      time: /^([01]\d|2[0-3]):[0-5]\d$/.test(o.time || "") ? o.time : null,
      hours: typeof o.hours === "number" && o.hours > 0 && o.hours <= 24 ? o.hours : null,
      hazard: HAZ.includes(o.hazard) ? o.hazard : null, lang: ["en", "es", "de"].includes(o.lang) ? o.lang : null };
    if (tctx && typeof o.person === "string" && o.person.trim() && !/^(none|null|nobody|-)$/i.test(o.person.trim())) out.person = o.person.trim().slice(0, 24);
    if ((out.tool === "check_task" || out.tool === "find_window") && !out.task) return { ...out, tool: out.tool };
    return out;
  }
  // WebLLM options differ between model builds: try the strictest request first, remember what works.
  let llmMode = 0;
  async function llmRaw(messages, taskIds, tctx) {
    const schema = JSON.stringify(intentSchema(taskIds, tctx));
    const modes = [
      { response_format: { type: "json_object", schema }, extra_body: { enable_thinking: false } },
      { response_format: { type: "json_object", schema } },
      { response_format: { type: "json_object" } },
    ];
    let err;
    for (let m = llmMode; m < modes.length; m++) {
      try {
        const r = await llm.engine.chat.completions.create({ messages, temperature: 0, max_tokens: 120, ...modes[m] });
        llmMode = m;
        return r.choices[0].message.content;
      } catch (e) { err = e; }
    }
    throw err;
  }
  async function llmIntent(text, taskIds, history, tctx) {
    if (!llm.engine) return null;
    const msgs = [{ role: "system", content: systemPrompt(taskIds, tctx) }];
    for (const h of (history || []).slice(-2)) msgs.push({ role: "user", content: h });
    msgs.push({ role: "user", content: text });
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        const raw = await llmRaw(msgs, taskIds, tctx);
        const v = validIntent(JSON.parse(raw.replace(/^[^{]*/, "").replace(/[^}]*$/, "")), taskIds, tctx);
        if (v) return v;
      } catch (e) { /* retry once, then fall back to rules */ }
    }
    return null;
  }

  // ------------------------------------------------------------------ cloud LLM through our server (no key on the phone)
  async function cloudIntent(text, taskIds, lang, url, key) {
    try {
      const ctl = new AbortController(); const to = setTimeout(() => ctl.abort(), 6000);
      const headers = { "content-type": "application/json" }; if (key) headers["X-FSA-Key"] = key;
      const r = await fetch(url || "/api/intent", { method: "POST", headers, signal: ctl.signal,
        body: JSON.stringify({ text, tasks: taskIds, lang, system: systemPrompt(taskIds), schema: intentSchema(taskIds) }) });
      clearTimeout(to);
      if (!r.ok) return null;
      return validIntent(await r.json(), taskIds);
    } catch (e) { return null; }
  }

  // ------------------------------------------------------------------ words for "who am I talking to" and team questions
  const TW = {
    en: { hi: "Hi {n}. ", hiMgr: "Hi. ", helpMgr: "Ask me about the team: “Who can do the crane lift tomorrow?”, “What is Ben doing today?”, “How is the crew?” — or any task and time, as a technician would.",
      helpTech: "Also: “What do I have today?”", notCert: "Careful, {n}: you are not certified for {task}. This is only the forecast — talk to the site manager.",
      noOrders: "No work orders loaded yet.", planNone: "{n}: nothing planned {day}.", planHead: "{n} · {day}: ", planNext: "{n}: nothing {day}; next: ",
      whoHead: "{task} {day} — certified: ", nobody: "Nobody in the crew is certified for {task}.", free: "free", busyAt: "busy {a}–{b}",
      weather: "Weather: ", teamHead: "Crew now: ", onTower: "on tower ({task}, until {b})", alert: "ALERT ({task})", down: "down", idle: "on the ground", nextJob: "next {when}", noJob: "no job this week",
      techOnly: "That is for the site manager. I can tell you your own jobs: “What do I have today?”",
      emergency: "🚨 EMERGENCY sent to ground control. Call 112 now and tell your site manager. If you can: say where you are (turbine, height) and what happened. If you are hurt, do not move.",
      emQueued: "No signal: the alert goes out as soon as there is one — 112 works on any network, call now.",
      emInfo: "If it happens: call 112 and your site manager, then write “emergency” here so ground control is alerted. Follow the site rescue plan.",
      badTime: "I did not understand the time “{x}”. Say it like “at 14:30” or “at 3 pm”.", badDate: "I did not understand the date “{x}”.",
      farDate: "I have no forecast for {x}: only the next 7 days. Say today, tomorrow or a weekday.",
      askDown: "Are you down? Confirm with the button — then ground control stops watching you.",
      askHaz: "Is that a warning ({h}) or a question? If you are seeing it up there, tap “It's a warning”.",
      noReport: "OK, no {h} warning logged. ", help112: "In an emergency, call 112.", dayRisk: "{d} ({a}–{b}{tz}) for {task}: {verdict}. ", rkBad: "Risks: {list}. ", rkNear: "Close to the limit: {list}. ", rkFine: "No problem: {list}.", rkNone: "Nothing close to the limits.",
      wkHead: "Next {n} days · {site}. ", wkAlerts: "⚠ Early warnings: {list}. ", wkNoAlerts: "No site-wide weather alerts. ", wkTask: "{task}: {list}. ", wkBest: "Best day for {task}: {d} ({w}).", wkNoBest: "No safe window for {task} in these {n} days.", wkOthers: " Other tasks: {list}.", none: "none", offHours: "outside working hours ({a}–{b}{tz}) from {t}", stillUp: "OK, you are still up: I keep watching. When you are down, say “I'm down”.",
      dateIs: "{x} is {d}. ", outHours: "{t} is outside the working day ({a}:00–{b}:00). Work outside it needs a special permit — ask me for a time within the working day.",
      valOk: "With {what} of {raw}{conv}: within the {task} limit ({op} {lim} m/s). The real forecast decides the rest.", valBad: "With {what} of {raw}{conv}: NO-GO for {task} (limit {op} {lim} m/s).",
      valNoLimit: "{task} has no {what} limit.", valLogged: "{raw}{conv} is above the {task} limit ({op} {lim} m/s): logged as a warning. ", valWithin: "{raw}{conv}: within the {task} limit ({op} {lim} m/s), no warning logged. Tell me if it goes above {lim} m/s.",
      wind: "wind", gust: "gusts", dayWx: "{d} (working day): wind up to {w} m/s, gusts up to {g} m/s, rain {r} mm, lightning risk up to {l} %.", unknown: "There is nobody called {x} in the crew. The crew: {list}." },
    es: { hi: "Hola {n}. ", hiMgr: "Hola. ", helpMgr: "Pregúntame por el equipo: «¿Quién puede hacer la grúa mañana?», «¿Qué hace Ben hoy?», «¿Cómo está el equipo?» — o por cualquier tarea y hora, como un técnico.",
      helpTech: "También: «¿Qué tengo hoy?»", notCert: "Ojo, {n}: no tienes la certificación de {task}. Esto es solo la previsión — habla con el jefe de parque.",
      noOrders: "Todavía no hay órdenes de trabajo cargadas.", planNone: "{n}: nada previsto {day}.", planHead: "{n} · {day}: ", planNext: "{n}: nada {day}; lo siguiente: ",
      whoHead: "{task} {day} — certificados: ", nobody: "Nadie del equipo tiene la certificación de {task}.", free: "libre", busyAt: "ocupado {a}–{b}",
      weather: "Tiempo: ", teamHead: "Equipo ahora: ", onTower: "en torre ({task}, hasta las {b})", alert: "AVISO ({task})", down: "abajo", idle: "en tierra", nextJob: "siguiente {when}", noJob: "sin trabajos esta semana",
      techOnly: "Eso es para el jefe de parque. Te puedo decir tus trabajos: «¿Qué tengo hoy?»",
      emergency: "🚨 EMERGENCIA enviada a tierra. Llama al 112 ahora y avisa a tu jefe de parque. Si puedes: di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.",
      emQueued: "Sin cobertura: el aviso saldrá en cuanto haya señal — el 112 funciona con cualquier red, llama ya.",
      emInfo: "Si pasa: llama al 112 y a tu jefe de parque, y escribe «emergencia» aquí para avisar a tierra. Sigue el plan de rescate del parque.",
      badTime: "No he entendido la hora «{x}». Dímela así: «a las 14:30» o «a las 3 de la tarde».", badDate: "No he entendido la fecha «{x}».",
      farDate: "Para {x} no tengo previsión: solo los próximos 7 días. Dime hoy, mañana o un día de la semana.",
      askDown: "¿Estás abajo? Confírmalo con el botón — así tierra deja de vigilarte.",
      askHaz: "¿Es un aviso ({h}) o una pregunta? Si lo estás viendo ahí arriba, pulsa «Es un aviso».",
      noReport: "Vale, no registro aviso de {h}. ", help112: "En una emergencia, llama al 112.", dayRisk: "{d} ({a}–{b}{tz}) para {task}: {verdict}. ", rkBad: "Riesgos: {list}. ", rkNear: "Cerca del límite: {list}. ", rkFine: "Sin problema: {list}.", rkNone: "Nada cerca de los límites.",
      wkHead: "Próximos {n} días · {site}. ", wkAlerts: "⚠ Avisos tempranos: {list}. ", wkNoAlerts: "Sin avisos meteorológicos para el parque. ", wkTask: "{task}: {list}. ", wkBest: "Mejor día para {task}: {d} ({w}).", wkNoBest: "Ninguna ventana segura para {task} en estos {n} días.", wkOthers: " Otras tareas: {list}.", none: "ninguna", offHours: "fuera de jornada ({a}–{b}{tz}) desde las {t}", stillUp: "Vale, sigues arriba: te sigo vigilando. Cuando bajes, di «estoy abajo».",
      dateIs: "El {x} es {d}. ", outHours: "Las {t} están fuera de la jornada ({a}:00–{b}:00). Trabajar fuera de jornada necesita autorización especial — pregúntame por una hora dentro de la jornada.",
      valOk: "Con {what} de {raw}{conv}: dentro del límite de {task} ({op} {lim} m/s). El resto lo decide la previsión real.", valBad: "Con {what} de {raw}{conv}: NO-GO para {task} (límite {op} {lim} m/s).",
      valNoLimit: "{task} no tiene límite de {what}.", valLogged: "{raw}{conv} supera el límite de {task} ({op} {lim} m/s): registrado como aviso. ", valWithin: "{raw}{conv}: dentro del límite de {task} ({op} {lim} m/s), no registro aviso. Avísame si pasa de {lim} m/s.",
      wind: "viento", gust: "rachas", dayWx: "{d} (jornada): viento hasta {w} m/s, rachas hasta {g} m/s, lluvia {r} mm, riesgo de rayos hasta {l} %.", unknown: "No hay nadie llamado {x} en el equipo. El equipo: {list}." },
    de: { hi: "Hallo {n}. ", hiMgr: "Hallo. ", helpMgr: "Frag mich zum Team: „Wer kann morgen den Kranhub machen?“, „Was macht Ben heute?“, „Wie steht das Team?“ — oder wie ein Techniker nach Aufgabe und Uhrzeit.",
      helpTech: "Auch: „Was habe ich heute?“", notCert: "Achtung, {n}: Du bist für {task} nicht zertifiziert. Das ist nur die Prognose — sprich mit der Parkleitung.",
      noOrders: "Noch keine Arbeitsaufträge geladen.", planNone: "{n}: {day} nichts geplant.", planHead: "{n} · {day}: ", planNext: "{n}: {day} nichts; als Nächstes: ",
      whoHead: "{task} {day} — zertifiziert: ", nobody: "Niemand im Team ist für {task} zertifiziert.", free: "frei", busyAt: "belegt {a}–{b}",
      weather: "Wetter: ", teamHead: "Team jetzt: ", onTower: "auf der Anlage ({task}, bis {b})", alert: "WARNUNG ({task})", down: "unten", idle: "am Boden", nextJob: "nächster {when}", noJob: "diese Woche keine Arbeit",
      techOnly: "Das ist für die Parkleitung. Ich kann dir deine Arbeiten sagen: „Was habe ich heute?“",
      emergency: "🚨 NOTFALL an die Leitstelle gesendet. Ruf jetzt 112 an und informiere die Parkleitung. Wenn möglich: sag, wo du bist (Anlage, Höhe) und was passiert ist. Bist du verletzt, beweg dich nicht.",
      emQueued: "Kein Netz: Die Meldung geht raus, sobald Netz da ist — 112 geht in jedem Netz, ruf jetzt an.",
      emInfo: "Wenn es passiert: 112 und die Parkleitung anrufen, dann hier „Notfall“ schreiben, damit die Leitstelle alarmiert wird. Folge dem Rettungsplan des Parks.",
      badTime: "Die Uhrzeit „{x}“ habe ich nicht verstanden. Sag es so: „um 14:30“ oder „um 3 Uhr nachmittags“.", badDate: "Das Datum „{x}“ habe ich nicht verstanden.",
      farDate: "Für {x} habe ich keine Prognose: nur die nächsten 7 Tage. Sag heute, morgen oder einen Wochentag.",
      askDown: "Bist du unten? Bestätige mit dem Knopf — dann überwacht dich die Leitstelle nicht mehr.",
      askHaz: "Ist das eine Warnung ({h}) oder eine Frage? Wenn du es oben siehst, tipp auf „Ist eine Warnung“.",
      noReport: "OK, keine Warnung ({h}) eingetragen. ", help112: "Im Notfall 112 anrufen.", dayRisk: "{d} ({a}–{b}{tz}) für {task}: {verdict}. ", rkBad: "Risiken: {list}. ", rkNear: "Nahe am Limit: {list}. ", rkFine: "Kein Problem: {list}.", rkNone: "Nichts nahe an den Limits.",
      wkHead: "Nächste {n} Tage · {site}. ", wkAlerts: "⚠ Frühwarnungen: {list}. ", wkNoAlerts: "Keine Wetterwarnungen für den Park. ", wkTask: "{task}: {list}. ", wkBest: "Bester Tag für {task}: {d} ({w}).", wkNoBest: "Kein sicheres Fenster für {task} in diesen {n} Tagen.", wkOthers: " Andere Aufgaben: {list}.", none: "keine", offHours: "außerhalb der Arbeitszeit ({a}–{b}{tz}) ab {t}", stillUp: "OK, du bist noch oben: ich überwache weiter. Wenn du unten bist, sag „Ich bin unten“.",
      dateIs: "Der {x} ist {d}. ", outHours: "{t} liegt außerhalb der Arbeitszeit ({a}:00–{b}:00). Dafür braucht es eine Sondergenehmigung — frag mich nach einer Uhrzeit innerhalb der Arbeitszeit.",
      valOk: "Bei {what} von {raw}{conv}: innerhalb des Limits für {task} ({op} {lim} m/s). Den Rest entscheidet die echte Prognose.", valBad: "Bei {what} von {raw}{conv}: NO-GO für {task} (Limit {op} {lim} m/s).",
      valNoLimit: "{task} hat kein Limit für {what}.", valLogged: "{raw}{conv} liegt über dem Limit für {task} ({op} {lim} m/s): als Warnung eingetragen. ", valWithin: "{raw}{conv}: innerhalb des Limits für {task} ({op} {lim} m/s), keine Warnung. Sag Bescheid, wenn es über {lim} m/s geht.",
      wind: "Wind", gust: "Böen", dayWx: "{d} (Arbeitszeit): Wind bis {w} m/s, Böen bis {g} m/s, Regen {r} mm, Blitzrisiko bis {l} %.", unknown: "Im Team gibt es niemanden namens {x}. Das Team: {list}." },
  };

  // ------------------------------------------------------------------ guardrail for LLM-worded answers
  function numbersIn(s) { return (s.match(/\d{1,2}:\d{2}|\d+(?:[.,]\d+)?/g) || []).map((x) => x.replace(",", ".")); }
  function verifyNumbers(text, facts) {
    const allowed = new Set(numbersIn(facts));
    return numbersIn(text).every((n) => allowed.has(n) || allowed.has(String(parseFloat(n))));
  }

  // ------------------------------------------------------------------ the agent
  function create(pack, opts = {}) {
    const st = { lang: opts.lang || "en", frame: null, lastTask: null, history: [], job: null, alerts: [], reports: [],
      settings: Object.assign({ descentMin: 30, infoMin: 90, escalateMin: 15, frameTtlMin: 15, caution: pack.settings.caution }, opts.settings || {}) };
    const tz = pack.site.tz;
    const taskIds = Object.keys(pack.tasks);
    const unit = (v) => (pack.units[v] || "").replace("kg/m²", "kg/m²");

    const L = () => W[st.lang] || W.en;
    const TL = () => TW[st.lang] || TW.en;
    const hmRaw = (ms) => new Intl.DateTimeFormat(st.lang === "en" ? "en-GB" : st.lang, { timeZone: tz, hour: "2-digit", minute: "2-digit" }).format(new Date(ms));   // "08:00", for parsing
    const hm = (ms) => hmRaw(ms) + (tz === "UTC" ? " UTC" : "");   // shown to people: the official site is in UTC, say so

    function dayName(ms, now) {
      const [y, m, d] = E.localParts(now, tz), m0 = E.localMidnight(y, m, d, tz);
      const k = Math.floor((ms - m0) / (24 * H));
      if (k === 0) return L().day.today;
      if (k === 1) return L().day.tomorrow;
      return new Intl.DateTimeFormat(st.lang === "en" ? "en-GB" : st.lang, { timeZone: tz, weekday: "long" }).format(new Date(ms));
    }
    const when = (ms, now) => { const d = dayName(ms, now); return (d === L().day.today ? "" : d + " ") + hm(ms); };
    function inWorkday(ms, hours) {
      const h = +new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", hourCycle: "h23" }).format(new Date(ms));
      return h >= E.workday(pack)[0] && h + hours <= E.workday(pack)[1];
    }
    const taskName = (id) => (pack.tasks[id].name || {})[st.lang] || id;
    const shortName = (id) => (pack.tasks[id].short || {})[st.lang] || id;
    const fmtNum = (x) => (Math.abs(x) >= 100 ? Math.round(x) : Math.round(x * 10) / 10);
    function why(h, lang) {   // lang: the screen's language (Check / manager views); default: the chat's language
      const L = () => W[lang || st.lang] || W.en, TL = () => TW[lang || st.lang] || TW.en;
      if (h.variable === "work_hours") { const [a, b] = E.workday(pack);   // the working-hours condition, said in words
        return fill(TL().offHours, { a: String(a).padStart(2, "0") + ":00", b: String(b).padStart(2, "0") + ":00", tz: pack.site.tz === "UTC" ? " UTC" : "", t: hm(Date.parse(h.from)) }); }
      if (h.worst === null || h.worst === undefined) return fill(L().noData, { v: L().v[h.variable] || h.variable, t: String(h.from).slice(11, 16) });   // no value to show: never "null"/"0"
      // the value AT the time named ("from 09:40"); the worst value later in the plan is said apart ("up to 96 %")
      const xs = pack.series[h.variable] || [], at = xs[Math.ceil((Date.parse(h.from) - Date.parse(pack.t0)) / (pack.step_min * MIN))];
      const first = at === null || at === undefined || h.worst === null || h.worst === undefined ? h.worst : at;
      const more = first !== h.worst && h.worst !== null && h.worst !== undefined ? fill(L().upTo || ", up to {w} {u}", { w: fmtNum(h.worst), u: unit(h.variable) }).replace(/ +,/g, ",").replace(/ +$/, "") : "";
      return fill(L().why, { v: L().v[h.variable] || h.variable, worst: first === null || first === undefined ? "–" : fmtNum(first), u: unit(h.variable), op: h.op, lim: h.limit, t: hm(Date.parse(h.from)) }) + more;
    }

    // resolve day/time words → planned start (ms)
    function resolveStart(it, now) {
      const [y, m, d] = E.localParts(now, tz);
      let off = 0;
      if (it.day === "tomorrow") off = 1; else if (it.day === "day_after") off = 2;
      else if (it.day && WD[it.day]) {
        const wd = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"].indexOf(it.day);
        const cur = new Date(Date.UTC(y, m - 1, d)).getUTCDay(); off = (wd - cur + 7) % 7;
      }
      let t;
      if (it.time) { const [hh, mm] = it.time.split(":").map(Number); t = E.localMidnight(y, m, d + off, tz) + hh * H + mm * MIN; }
      else if (off === 0) t = now;
      else t = E.localMidnight(y, m, d + off, tz) + E.workday(pack)[0] * H;
      const step = pack.step_min * MIN;
      t = Math.ceil(t / step) * step;
      return Math.max(t, Math.floor(now / step) * step);
    }

    // reports from the technician override the forecast for 2 h (NO-GO)
    function activeReport(now) { return st.reports.find((r) => now - r.at < 2 * H) || null; }

    // ---------------- tools
    const tools = {
      check_task(it, now) {
        if (!it.task) return { text: L().whichTask };
        const task = pack.tasks[it.task], start = resolveStart(it, now);
        const r = E.assess(pack, task, start, { planHours: it.hours, horizonH: pack.settings.tech_horizon_h, caution: st.settings.caution });
        return Object.assign(describe(r, task, now, start), { card: { kind: "job", task: it.task, start } });   // standard cards (app/cards.js)
      },
      find_window(it, now) {
        if (!it.task) return { text: L().whichTask };
        const task = pack.tasks[it.task], start = resolveStart(it, now);
        const r = E.assess(pack, task, start, { planHours: it.hours, horizonH: pack.settings.tech_horizon_h, caution: st.settings.caution });
        return Object.assign(describe(r, task, now, start, true), { card: { kind: "job", task: it.task, start } });
      },
      conditions_now(it, now) {
        const v = E.valuesAt(pack, now);
        const f = (x) => (x === null || x === undefined ? "–" : fmtNum(x));
        const tid = it.task || st.lastTask;
        const VAR = { temperature: "temperature", wind: "wind_gust", rain: "precipitation", lightning: "lightning", humidity: "humidity" }[it.topic];
        let text;
        if (VAR) {                                   // answer what was asked: that variable, its limit for the task, the next 3 h
          const xs = pack.series[VAR] || [], T0 = Date.parse(pack.t0), i0 = Math.floor((now - T0) / (pack.step_min * MIN));
          const nxt = xs.slice(i0, i0 + 18).filter((x) => x !== null && x !== undefined);
          const hi = nxt.length ? Math.max(...nxt) : null, lo = nxt.length ? Math.min(...nxt) : null;
          text = fill(L().topicNow, { v: L().v[VAR], x: f(v[VAR]), u: unit(VAR), lo: f(lo), hi: f(hi) });
          const rules = tid ? pack.tasks[tid].rules.filter((r) => r.variable === VAR) : [];
          if (rules.length) {
            const okAll = rules.every((r) => nxt.every((x) => ({ "<": x < r.limit, "<=": x <= r.limit, ">": x > r.limit, ">=": x >= r.limit }[r.op])));
            text += " " + fill(okAll ? L().topicOk : L().topicBad, { task: shortName(tid), lim: rules.map((r) => `${r.op} ${r.limit} ${unit(VAR)}`).join(", ") });
          } else if (tid) text += " " + fill(L().topicNoLimit, { task: shortName(tid) });
        } else text = fill(L().now, { t: hm(now), ws: f(v.wind_speed), wg: f(v.wind_gust), temp: f(v.temperature), tp: f(v.precipitation), lpi: f(v.lightning) });
        if (tid) {
          const r = E.assess(pack, pack.tasks[tid], now, { horizonH: 12 });
          const all = E.assess(pack, pack.tasks[tid], now, { planHours: 12, horizonH: 12 });
          if (!VAR && all.hazards_in_plan && all.hazards_in_plan[0]) text += " " + fill(L().nowNext, { task: shortName(tid), why: why(all.hazards_in_plan[0]) });
          return { text, result: r };
        }
        return { text };
      },
      week_overview(it, now) {
        const wk = E.week(pack, pack.tasks, now, pack.settings.manager_days, tz);
        if (pack.series && pack.series.work_hours) { const b = weekBrief(now, it.task); return { text: b.text, week: wk, brief: b }; }   // official setup: warnings + best day
        const parts = taskIds.map((tid) => {
          const ok = wk.tasks[tid].map((c, i) => (c.status === "OK" ? i : -1)).filter((i) => i >= 0);
          return shortName(tid) + ": " + (ok.length ? ok.map((i) => dayShort(Date.parse(wk.days[i] + "T12:00:00Z"))).join(" ") : L().weekNone);
        });
        return { text: fill(L().week, { list: parts.join(" · ") }), week: wk };
      },
      report_hazard(it, now) {
        const haz = it.hazard || "other";
        // risk "high": too much for the technician → come down now (lightning, ice, strong wind, or it.risk from the photo check).
        // Otherwise the report goes to ground control, which decides; the technician stays safe and waits for the answer.
        const high = it.risk ? it.risk === "high" : HIGH_RISK.has(haz);
        st.reports.unshift({ at: now, hazard: haz, risk: high ? "high" : "ground" });
        const q = opts.send ? opts.send(Object.assign({ type: "report", hazard: haz, risk: high ? "high" : "ground", at: now, job: st.job && st.job.task }, it.event || {})) : false;   // it.event: extra fields, e.g. a photo → type "conditions"
        if (st.job) raise(high ? "crit" : "warn", fill(high ? L().alert.rep : L().alert.repGround, { haz: L().hz[haz] }), now, "report");
        return { text: fill(high ? L().reported : L().reportedGround, { haz: L().hz[haz], queued: q === "queued" ? L().queued : "" }), status: high ? "NO_GO" : "DELAY", risk: high ? "high" : "ground" };
      },
      confirm_down(it, now) {
        const job = st.job;
        const q = opts.send ? opts.send({ type: "down", at: now, job: job && job.task }) : false;
        if (job) { job.down = now; st.job = null; st.alerts.forEach((a) => (a.closed = true)); }
        return { text: fill(job ? L().down : L().downNoJob, { queued: q === "queued" ? L().queued : "" }) };
      },
      acknowledge(it, now) {
        const a = st.alerts.find((x) => !x.acked && !x.closed);
        if (a) { a.acked = now; opts.send && opts.send({ type: "ack", at: now, level: a.level, job: st.job && st.job.task }); }
        return { text: L().ack };
      },
      help() { return { text: L().help }; },
      still_up(it, now) { tools.acknowledge(it, now); return { text: TL().stillUp }; },   // also stops the alert escalating, as before
      // #1 not weather, but someone hurt / a fire / a plea for help: critical alert to ground + "call 112"
      emergency(it, now) {
        if (it.emergency === "info") return { text: TL().emInfo };
        const q = opts.send ? opts.send({ type: "emergency", at: now, text: String(it.raw || it.norm || "").slice(0, 140), job: st.job && st.job.task }) : false;
        raise("crit", TL().emergency, now, "emergency");
        return { text: TL().emergency + (q === "queued" ? " " + TL().emQueued : ""), status: "NO_GO", emergency: true };
      },
    };
    // conditions_now also says which weather card to show (app/cards.js): the variable asked about, or all of them
    { const cn = tools.conditions_now; tools.conditions_now = (it, now) => {
      const o = cn(it, now), VAR = { temperature: "temperature", wind: "wind_gust", rain: "precipitation", lightning: "lightning", humidity: "humidity" }[it.topic];
      // rows: "today" asked outside working hours (the eve at 17:00) = the next working block; otherwise the next 12 h
      const [wa, wb] = E.workday(pack), [y, m, d] = E.localParts(now, tz), mid = E.localMidnight(y, m, d, tz);
      const today = it.day === "today" || /\b(today|hoy|heute)\b/.test(String(it.norm || it.raw || "").toLowerCase());
      let from = now, hours = 12;
      if (today && wb - wa < 24 && (now < mid + wa * H || now >= mid + wb * H)) { from = now < mid + wa * H ? mid + wa * H : mid + 24 * H + wa * H; hours = wb - wa; }
      return Object.assign(o, { card: { kind: "weather", from, hours, variables: VAR === "wind_gust" ? ["wind_speed", "wind_gust"] : VAR ? [VAR] : null } });
    }; }
    const dayShort = (ms) => new Intl.DateTimeFormat(st.lang === "en" ? "en-GB" : st.lang, { timeZone: tz, weekday: "short" }).format(new Date(ms));

    // NO_DATA: which variable is missing and from when (engine's r.missing), in the interface language
    /* A GO shown from a forecast older than STALE_H hours carries a visible warning (null otherwise). */
    const STALE_H = 6;
    function staleGoNote(status, ageH) {
      if (status !== "GO" || !isFinite(ageH) || !(ageH > STALE_H)) return null;   // unknown age (no server data yet): no note
      return fill(L().staleGo, { age: Math.round(ageH) + " h" });
    }
    function noDataText(r) {
      const m = (r.missing || []).filter((x) => x && x.variable);
      if (!m.length) return L().nodata;
      return m.map((x) => fill(L().noData, { v: L().v[x.variable] || x.variable, t: String(x.from).slice(11, 16) })).join("; ");
    }
    function describe(r, task, now, start, wantWindow) {
      const l = L(), out = { result: r, status: r.status };
      if (r.status === "NO_DATA") return { ...out, text: noDataText(r) };
      const rep = activeReport(now);
      if (rep && start - rep.at < 2 * H) {
        out.status = "NO_GO";
        return { ...out, text: `${l.NO_GO} — ${fill(l.reported, { haz: l.hz[rep.hazard], queued: "" })}` };
      }
      const lines = [];
      const a = Date.parse(r.plan_start), b = Date.parse(r.plan_end);
      if (r.status === "GO") {
        const lt = Date.parse(r.latest_start), dayEnd = E.localMidnight(...E.localParts(a, tz), tz) + E.workday(pack)[1] * H;
        lines.push(fill(lt + (b - a) >= dayEnd ? l.goOpen : l.go, { task: taskName(task.id), day: dayName(a, now), a: hm(a), b: hm(b), latest: when(lt, now) }));
        if (r.caution && r.caution.length) {
          const names = r.caution.map((k) => l.v[k.split(" ")[0]] || k);
          lines.push(fill(l.goCaution, { list: [...new Set(names)].join(", ") }));
          out.caution = true;
        }
      } else if (r.status === "DELAY") {
        const c = Date.parse(r.earliest_start), d = Date.parse(r.window[1]);
        const wx = r.hazards_in_plan.find((h) => h.variable !== "work_hours");   // working hours are never a cause
        lines.push(fill(wx ? l.delay : l.delayNext, { a: hm(a), why: wx ? why(wx) : "", day2: dayName(c, now), c: hm(c), d: when(d, c), latest: when(Date.parse(r.latest_start), now) }));
      } else {
        let main = r.hazards_in_plan.find((h) => h.variable !== "work_hours") || r.hazards_in_plan[0];
        if (!main || main.variable === "work_hours") {   // asked after hours: the real reason is what blocks the next working day
          const [wa, wb] = E.workday(pack), [y, mo, d] = E.localParts(Date.parse(r.plan_start), tz);
          let ws = E.localMidnight(y, mo, d, tz) + wa * H; if (ws <= Date.parse(r.plan_start)) ws += 24 * H;
          const nx = E.assess(pack, task, ws, { planHours: wb - wa, horizonH: wb - wa, caution: st.settings.caution });
          main = (nx.hazards_in_plan || []).find((h) => h.variable !== "work_hours") || main;
        }
        lines.push(fill(main && main.variable !== "work_hours" ? l.nogo : l.nogoBare, { h: task.min_hours, hz: r.horizon_h, why: main ? why(main) : "–" }));
        const later = E.assess(pack, task, start, { horizonH: 24 * pack.settings.manager_days });
        if (later.status !== "NO_GO" && later.status !== "NO_DATA") {
          const x = Date.parse(later.status === "GO" ? later.plan_start : later.earliest_start);
          lines.push(fill(l.nogoNext, { day: dayName(x, now), a: hm(x), b: when(Date.parse(later.window[1]), x) }));
          out.next = later;
        } else lines.push(l.nogoNone);
      }
      if (r.safest && (wantWindow || r.status !== "GO")) {
        const s = Date.parse(r.safest.start);
        if (s !== a && inWorkday(s, task.min_hours)) lines.push(fill(l.safest, { day: dayName(s, now), a: hm(s), b: hm(Date.parse(r.safest.end)) }));
      }
      lines.push(l.human);
      return { ...out, text: `${l[r.status]} — ${lines.join(" ")}` };
    }

    // ---------------- who is talking, and the team (crew + crew plan) for manager questions
    // opts.user = {id, name, role: "tech"|"manager", skills}; opts.team() = {crew, plan} (plan from Orders.scheduleCrew, may be null)
    let user = opts.user || null;
    const team = () => (opts.team ? opts.team() : null) || null;
    const isMgr = () => !!(user && user.role === "manager");
    const nameRx = (n) => new RegExp("\\b" + R.normalise(n).t.trim() + "\\b");
    function dayRange(it, now) {
      const s = resolveStart({ day: it.day || null }, now), [y, m, d] = E.localParts(s, tz);
      const a = E.localMidnight(y, m, d, tz); return [a, E.localMidnight(y, m, d + 1, tz)];
    }
    const dayWord = (a, now) => { const w = dayName(a + 12 * H, now); return w === L().day.today || w === L().day.tomorrow ? w.toLowerCase() : w; };
    const jobLine = (x) => `${hm(x.start)}–${hm(x.end)} ${shortName(x.order.task)} · ${x.order.location || x.order.id}`;
    // understand team questions (only words that the task rules do not use, so nothing else changes)
    function teamIntent(kw, nt, text) {
      const tm = team(), crew = (tm && tm.crew) || [];
      const named = crew.find((w) => nameRx(w.name).test(nt) && (!user || w.id !== user.id || isMgr()));
      const who = /\b(quien|quienes|who|wer|alguien|anyone|anybody|someone|somebody|jemand)\b/.test(nt);
      const mine = /\b(que tengo|que me toca|mis (tareas|ordenes|trabajos)|my (jobs|orders|tasks|day)|what do i have|whats on|was habe ich|meine (auftrage|aufgaben|arbeit))\b/.test(nt);
      const crewQ = /\b(el equipo|la plantilla|la cuadrilla|the team|the crew|my team|das team|die mannschaft|todos|everyone|alle|los chicos|la gente|the guys|the boys|the lads|(?:die|den) (?:jungs|leute|kollegen))\b/.test(nt) || /\b(donde (estan|esta)|where is|where are|wo ist|wo sind)\b/.test(nt) && !kw.task;
      if (who && kw.task) return { tool: "who_can", task: kw.task, day: kw.day, hours: kw.hours };
      if (named) return { tool: "worker_plan", worker: named.id, day: kw.day };
      // "¿qué va a hacer Pedro hoy?" with nobody called Pedro: say so, never answer about a task instead
      if (!kw.task && !kw.topic && !kw.hazard) {
        const m = nt.match(/\b(?:que|what|was)\s+(?:va a hacer|van a hacer|hace|hara|tiene|le toca|is|does|will|has|macht|hat|tut)\s+([a-z]{3,})\b/)
          || nt.match(/\b(?:donde esta|donde anda|where is|where's|wheres|wo ist|quien es|who is|wer ist)\s+([a-z]{3,})\b/)
          || nt.match(/\b(?:a|de|for|fur|von|mit|con|para)\s+([a-z]{3,})\s+(?:hoy|manana|today|tomorrow|heute|morgen)\b/);
        const STOP = /^(the|you|your|this|that|it|its|there|here|que|quien|hoy|manana|today|tomorrow|heute|morgen|alles|nada|mas|los|las|una|uno|der|die|das|den|dem|ein|eine|mein|meine|dein|ich|wir|sie|ella|ellos|usted|nosotros|todo|todos|algo|happening|going|wrong|new|next|plan|going|weather|tiempo|wetter|hacer|tun|machen|doing|gonna|happen)$/;
        if (m && !STOP.test(m[1])) {
          const orig = (String(text).match(/\p{L}+/gu) || []).find((w) => R.normalise(w).t.trim() === m[1]) || m[1];   // keep "Lucía", not "lucia"
          return { tool: "unknown_person", person: orig };
        }
      }
      if (crewQ) return { tool: "team_status" };
      if (mine) return isMgr() ? { tool: "team_status" } : { tool: "worker_plan", worker: user ? user.id : null, day: kw.day };
      return null;
    }
    // ---- the working day of one day, compared with a task's limits: "is tomorrow safe, and what are the main risks?"
    const OPW = { "<=": "≤", ">=": "≥", "<": "<", ">": ">" };
    function dayInfo(tid, day0) {   // day0 = local midnight of that day
      const [wa, wb] = E.workday(pack), task = pack.tasks[tid], a = day0 + wa * H, b = day0 + wb * H;
      const r = E.assess(pack, task, a, { planHours: task.min_hours, horizonH: wb - wa, caution: st.settings.caution });
      const rows = [];
      for (const rule of task.rules) {
        if (rule.variable === "work_hours") continue;
        let worst = null;
        for (let t = a; t < b; t += 10 * MIN) { const x = E.valuesAt(pack, t)[rule.variable]; if (x == null) continue;
          if (worst == null || (/</.test(rule.op) ? x > worst : x < worst)) worst = x; }
        if (worst == null) continue;
        const ok = { "<": worst < rule.limit, "<=": worst <= rule.limit, ">": worst > rule.limit, ">=": worst >= rule.limit }[rule.op];
        const margin = (/</.test(rule.op) ? rule.limit - worst : worst - rule.limit) / Math.max(Math.abs(rule.limit), 1);
        const near = ok && rule.limit !== 0 && margin < st.settings.caution;
        rows.push({ v: rule.variable, worst, rule, ok, near, txt: `${L().v[rule.variable] || rule.variable} ${fmtNum(worst)}${unit(rule.variable) ? " " + unit(rule.variable) : ""} (${OPW[rule.op]} ${fmtNum(rule.limit)})` });
      }
      return { r, rows, a, b };
    }
    function riskText(tid, day0, now) {
      const { r, rows } = dayInfo(tid, day0), [wa, wb] = E.workday(pack), tl = TL();
      const vword = L()[r.status] || r.status;   // GO / ESPERAR / NO-GO in the user's language
      const win = r.status === "GO" || r.status === "DELAY" ? ` (${hm(Date.parse(r.status === "GO" ? r.plan_start : r.earliest_start))}${r.window ? "–" + hm(Date.parse(r.window[1])) : ""})` : "";
      const d = dayWord(day0, now), bad = rows.filter((x) => !x.ok), near = rows.filter((x) => x.near), fine = rows.filter((x) => x.ok && !x.near);
      const uniq = (xs) => [...new Set(xs.map((x) => L().v[x.v] || x.v))];
      return { status: r.status, result: r, text: fill(tl.dayRisk, { d: d.charAt(0).toUpperCase() + d.slice(1), a: String(wa).padStart(2, "0") + ":00", b: String(wb).padStart(2, "0") + ":00", tz: pack.site.tz === "UTC" ? " UTC" : "", task: shortName(tid), verdict: vword + win })
        + (bad.length ? fill(tl.rkBad, { list: bad.map((x) => "✗ " + x.txt).join(" · ") }) : "")
        + (near.length ? fill(tl.rkNear, { list: near.map((x) => "⚠ " + x.txt).join(" · ") }) : "")
        + (bad.length || near.length ? (fine.length ? fill(tl.rkFine, { list: uniq(fine).join(", ") }) : "") : tl.rkNone) };
    }
    function dayWeather(it, now) {   // "¿qué tiempo hará mañana?" / "main risks tomorrow": the working day of that day vs the task's limits
      const [a0] = dayRange(it, now), tid = it.task || (st.job && st.job.task) || it.ctxTaskId || (pack.scenario && pack.scenario.task) || st.lastTask;
      if (tid && pack.tasks[tid] && pack.series.work_hours) return riskText(tid, a0, now);
      const [a, b] = E.workday(pack), mx = { w: -1, g: -1, r: 0, l: -1 };
      for (let t = a0 + a * H; t < a0 + b * H; t += 10 * MIN) { const v = E.valuesAt(pack, t);
        mx.w = Math.max(mx.w, v.wind_speed ?? -1); mx.g = Math.max(mx.g, v.wind_gust ?? -1); mx.r += (v.precipitation || 0) / 6; mx.l = Math.max(mx.l, v.lightning ?? -1); }
      const d = dayWord(a0, now);
      return { text: fill(TL().dayWx, { d: d.charAt(0).toUpperCase() + d.slice(1), w: fmtNum(mx.w), g: fmtNum(mx.g), r: fmtNum(mx.r), l: fmtNum(mx.l) }) };
    }
    // ---- site manager: early weather-risk warnings for the days ahead, the day-by-day picture of a task, and the best day
    function weekBrief(now, focus) {
      const tl = TL(), n = pack.settings.manager_days || 5, [y, mo, d] = E.localParts(now, tz), m0 = E.localMidnight(y, mo, d, tz);
      const general = pack.tasks.site_access ? "site_access" : Object.keys(pack.tasks)[0];
      const fid = focus && pack.tasks[focus] ? focus : (pack.scenario && pack.scenario.task) || general;
      const alerts = [], days = [], firstGo = {};
      for (let i = 0; i < n; i++) {
        const day0 = E.localMidnight(y, mo, d + i, tz), lab = dayShort(day0 + 12 * H) + " " + new Date(day0 + 12 * H).getUTCDate();
        const g = dayInfo(general, day0), bad = g.rows.filter((x) => !x.ok);
        if (bad.length && i < n) alerts.push(lab + " " + [...new Set(bad.map((x) => x.txt))].slice(0, 2).join(", "));
        const f = i === 0 && general === fid ? g : dayInfo(fid, day0);
        const st_ = f.r.status, w = f.r.window ? hm(Date.parse(f.r.status === "GO" ? f.r.plan_start : f.r.earliest_start)) + "–" + hm(Date.parse(f.r.window[1])) : "";
        const why = f.rows.find((x) => !x.ok);
        days.push(st_ === "GO" || st_ === "DELAY" ? `${lab} ✓ ${w}` : `${lab} ✗ ${why ? L().v[why.v] || why.v : ""}`);
        if ((st_ === "GO" || st_ === "DELAY") && !firstGo[fid]) firstGo[fid] = { lab, w };
      }
      const others = Object.keys(pack.tasks).filter((t) => t !== fid).map((t) => {
        const ok = []; for (let i = 0; i < n; i++) { const day0 = E.localMidnight(y, mo, d + i, tz), s_ = dayInfo(t, day0).r.status; if (s_ === "GO" || s_ === "DELAY") ok.push(dayShort(day0 + 12 * H)); }
        return shortName(t) + ": " + (ok.length ? ok.join(" ") : tl.none);
      });
      const best = firstGo[fid];
      const parts = { head: fill(tl.wkHead, { n, site: pack.site.name }).trim(), alertsLabel: tl.wkAlerts.split(":")[0].replace("⚠ ", ""), noAlerts: tl.wkNoAlerts.trim(),
        task: fill(tl.wkTask, { task: shortName(fid), list: days.join(" · ") }).trim(),
        best: best ? fill(tl.wkBest, { task: shortName(fid), d: best.lab, w: best.w }) : fill(tl.wkNoBest, { task: shortName(fid), n }),
        others: fill(tl.wkOthers, { list: others.join(" · ") }).trim() };
      return { parts, text: fill(tl.wkHead, { n, site: pack.site.name }) + (alerts.length ? fill(tl.wkAlerts, { list: alerts.join(" · ") }) : tl.wkNoAlerts)
        + fill(tl.wkTask, { task: shortName(fid), list: days.join(" · ") })
        + (best ? fill(tl.wkBest, { task: shortName(fid), d: best.lab, w: best.w }) : fill(tl.wkNoBest, { task: shortName(fid), n }))
        + fill(tl.wkOthers, { list: others.join(" · ") }), alerts, days };
    }
    function modelTeamIntent(it, text) {
      const crew = (team() || {}).crew || [];
      if (it.tool === "who_can") return it.task ? { tool: "who_can", task: it.task, day: it.day, hours: it.hours } : null;
      if (it.tool === "team_status") return isMgr() ? { tool: "team_status" } : { tool: "worker_plan", worker: user.id, day: it.day };
      // worker_plan
      const p = it.person ? R.normalise(it.person).t.trim() : "";
      if (!p || /^(me|yo|ich|mi|mich|myself)$/.test(p)) return isMgr() ? { tool: "team_status" } : { tool: "worker_plan", worker: user.id, day: it.day };
      const words = (String(text).match(/\p{L}+/gu) || []).map((w) => [w, R.normalise(w).t.trim()]);
      const seen = words.find(([, n]) => n.length >= 3 && (n.startsWith(p) || p.startsWith(n)));
      if (!seen) return null;                                         // the model named someone who is not in the message
      const w = crew.find((c) => { const n = R.normalise(c.name).t.trim(); return seen[1] === n || seen[1].startsWith(n) || n.startsWith(seen[1]); });
      if (w) return { tool: "worker_plan", worker: w.id, day: it.day };
      return { tool: "unknown_person", person: seen[0] };
    }
    const teamTools = {
      unknown_person(it) {
        const crew = (team() || {}).crew || [], n = it.person.charAt(0).toUpperCase() + it.person.slice(1);
        return { text: fill(TL().unknown, { x: n, list: crew.map((w) => w.name).join(", ") }) };
      },
      worker_plan(it, now) {
        const tm = team(), tl = TL();
        if (!tm || !tm.plan) return { text: tl.noOrders };
        if (!isMgr() && user && it.worker !== user.id) return { text: tl.techOnly };
        const w = tm.crew.find((x) => x.id === it.worker) || user; if (!w) return { text: tl.noOrders };
        const [a, b] = dayRange(it, now), mine = tm.plan.filter((x) => x.worker.id === w.id).sort((p, q) => p.start - q.start);
        const day = mine.filter((x) => x.end > Math.max(a, it.day ? a : now - 12 * H) && x.start < b);
        if (day.length) return { text: fill(tl.planHead, { n: w.name, day: dayWord(a, now) }) + day.map(jobLine).join(" · ") };
        const next = mine.find((x) => x.start >= b);
        return { text: next ? fill(tl.planNext, { n: w.name, day: dayWord(a, now) }) + dayName(next.start, now) + " " + jobLine(next) : fill(tl.planNone, { n: w.name, day: dayWord(a, now) }) };
      },
      who_can(it, now) {
        const tm = team(), tl = TL(), task = pack.tasks[it.task];
        const crew = (tm && tm.crew) || [], cert = crew.filter((w) => (w.skills || []).includes(it.task));
        if (!cert.length) return { text: fill(tl.nobody, { task: shortName(it.task) }) };
        const start = resolveStart({ day: it.day, time: null }, now), hours = Math.max(it.hours || 0, task.min_hours);
        const r = E.assess(pack, task, start, { planHours: hours, horizonH: pack.settings.tech_horizon_h, caution: st.settings.caution });
        const ws = r.status === "GO" ? Date.parse(r.plan_start) : r.earliest_start ? Date.parse(r.earliest_start) : null, we = ws && ws + hours * H;
        const names = cert.map((w) => {
          const clash = ws && tm && tm.plan ? tm.plan.find((x) => x.worker.id === w.id && x.start < we && x.end > ws) : null;
          return w.name + " (" + (clash ? fill(tl.busyAt, { a: hm(clash.start), b: hm(clash.end) }) : tl.free) + ")";
        });
        const weather = describe(r, task, now, start, true);
        return { result: r, status: weather.status, text: fill(tl.whoHead, { task: shortName(it.task), day: dayWord(dayRange(it, now)[0], now) }) + names.join(" · ") + ". " + tl.weather + weather.text };
      },
      team_status(it, now) {
        const tm = team(), tl = TL();
        if (!isMgr()) return teamTools.worker_plan({ worker: user.id, day: it.day }, now);   // a technician gets their own jobs
        if (!tm || !tm.plan) return { text: tl.noOrders };
        const parts = tm.crew.map((w) => {
          const mine = tm.plan.filter((x) => x.worker.id === w.id).sort((p, q) => p.start - q.start);
          const cur = mine.find((x) => x.start <= now && x.end > now), f = cur && cur.order.field && cur.order.field.state;
          let s;
          if (f === "alert") s = fill(tl.alert, { task: shortName(cur.order.task) });
          else if (cur && f !== "down") s = fill(tl.onTower, { task: shortName(cur.order.task), b: hm(cur.end) });
          else { const nx = mine.find((x) => x.start > now); s = tl.idle + " · " + (nx ? fill(tl.nextJob, { when: when(nx.start, now) + " " + shortName(nx.order.task) }) : tl.noJob); }
          return w.name + ": " + s;
        });
        return { text: tl.teamHead + parts.join(" · ") };
      },
    };

    // ---------------- ask: understand → act → answer
    const MAX_INPUT = 300;   // nobody types more on a phone with gloves; longer input only slows the model and the history
    async function ask(text, ctx = {}) {
      const now = ctx.now;
      text = String(text == null ? "" : text).slice(0, MAX_INPUT);
      // The conversation "card" (frame/pending) expires after a while with no messages, measured in real time
      // (ctx.wallNow, else the device clock), not in demo time, so a fast demo clock does not wipe it mid-sentence.
      const wall = ctx.wallNow != null ? ctx.wallNow : Date.now();
      if (st.lastMsgAt != null && wall - st.lastMsgAt > st.settings.frameTtlMin * 60000) {
        st.frame = null; st.pending = null; st.lastTask = null;
      }
      st.lastMsgAt = wall;
      let it = null, by = "rules";
      const kw = parseKeywords(text, st.lang);
      const said = { tool: kw.tool, time: kw.time };   // what this message itself asked, before carrying the frame
      // ---- dialogue management (frame-based): follow-ups, corrections, cancel. Safety intents always preempt.
      const nt = " " + R.normalise(text).t.trim() + " ";
      if (/\b(cancel\w*|olvida\w*|da igual|dejalo|forget it|never ?mind|vergiss\w*|egal|lass es)\b/.test(nt) && !kw.task) {
        st.frame = null; st.pending = null; st.lastTask = null;
        return { intent: { ...kw, tool: "help" }, by: "rules", byLabel: L().by.rules, text: L().cancelled };
      }
      const SAFE = ["confirm_down", "report_hazard", "acknowledge", "emergency"];
      const done = (intent, res) => { st.history.push(text); st.history = st.history.slice(-4); return Object.assign({ intent, by: "rules", byLabel: L().by.rules }, res); };
      if (kw.lang && ctx.followLang !== false && kw.tool === "emergency") st.lang = kw.lang;
      if (kw.tool === "emergency") return done(kw, tools.emergency({ ...kw, raw: text }, now));   // ground reads the technician's own words
      // #3 an hour or a date we cannot read is said out loud, never turned into "GO now"
      if (!SAFE.includes(kw.tool) && kw.badTime) return done({ ...kw, tool: "help" }, { text: fill(TL().badTime, { x: kw.badTime }) });
      if (!SAFE.includes(kw.tool) && kw.date) {
        if (!kw.date.ok) return done({ ...kw, tool: "help" }, { text: fill(TL().badDate, { x: kw.date.raw }) });
        const [y, mo, d] = E.localParts(now, tz), today = E.localMidnight(y, mo, d, tz);
        let target = E.localMidnight(y, kw.date.m, kw.date.d, tz); if (target < today - 31 * 24 * H) target = E.localMidnight(y + 1, kw.date.m, kw.date.d, tz);
        const off = Math.round((target - today) / (24 * H));
        if (off < 0 || off > 6) return done({ ...kw, tool: "help" }, { text: fill(TL().farDate, { x: kw.date.raw }) });
        kw.day = off === 0 ? "today" : off === 1 ? "tomorrow" : off === 2 ? "day_after" : ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][new Date(target + 12 * H).getUTCDay()];
        kw.dateEcho = fill(TL().dateIs, { x: kw.date.raw, d: dayWord(target, now) });   // say which day we understood
      }
      if (!SAFE.includes(kw.tool) && kw.relDays) {   // "dentro de 3 semanas", "in 2 days", "next week"
        if (kw.relDays.days > 6) return done({ ...kw, tool: "help" }, { text: fill(TL().farDate, { x: kw.relDays.raw }) });
        const at = now + kw.relDays.days * 24 * H, off = kw.relDays.days;
        kw.day = off === 0 ? "today" : off === 1 ? "tomorrow" : off === 2 ? "day_after" : ["sun", "mon", "tue", "wed", "thu", "fri", "sat"][new Date(at).getUTCDay()];
        if (kw.tool === "week_overview" || kw.tool === "help") kw.tool = "check_task";
      }
      // a wind value in the message: compare it with the task limit (what-if), or judge a reported value before logging it
      if (kw.value && kw.tool !== "emergency" && kw.tool !== "confirm_down") {
        const tid = kw.task || ctx.task || (st.job && st.job.task) || st.lastTask, task = tid && pack.tasks[tid];
        if (task) {
          const rule = task.rules.find((r) => r.variable === kw.value.variable) || (kw.value.variable === "wind_speed" && task.rules.find((r) => r.variable === "wind_gust"));
          const what = (rule || {}).variable === "wind_gust" ? TL().gust : TL().wind;
          const conv = /m ?\/? ?s|ms/.test(kw.value.raw) ? "" : ` (${fmtNum(kw.value.ms)} m/s)`;
          const P = { what, raw: kw.value.raw, conv, task: shortName(tid) };
          if (!rule) return done({ ...kw, tool: "help" }, { text: fill(TL().valNoLimit, P) });
          const ok = rule.op === "<" ? kw.value.ms < rule.limit : rule.op === "<=" ? kw.value.ms <= rule.limit : rule.op === ">" ? kw.value.ms > rule.limit : kw.value.ms >= rule.limit;
          Object.assign(P, { op: rule.op, lim: fmtNum(rule.limit) });
          if (kw.tool === "report_hazard" && kw.statement) {
            if (ok) return done({ ...kw, tool: "help" }, { text: fill(TL().valWithin, P) });
            const rr = tools.report_hazard({ ...kw, hazard: "wind" }, now);
            return done({ ...kw, hazard: "wind" }, { ...rr, text: fill(TL().valLogged, P) + rr.text });
          }
          if (kw.tool !== "report_hazard") return done({ ...kw, tool: "what_if", task: tid }, { text: fill(ok ? TL().valOk : TL().valBad, P), status: ok ? null : "NO_GO" });
        }
      }
      // two tasks in one message ("la inspección y la grúa a las 10"): answer each one
      if (!SAFE.includes(kw.tool) && kw.tasks && kw.tasks.length > 1 && ["check_task", "find_window", "help"].includes(kw.tool)) {
        const parts = String(text).split(/\s+(?:y|e|and|und|plus)\s+|[,;]\s*/i).map((x) => parseKeywords(x, st.lang)).filter((x) => x.task);
        const seen = new Set(), jobs = parts.filter((x) => !seen.has(x.task) && seen.add(x.task));
        if (jobs.length > 1) {
          const tool = kw.tool === "find_window" ? "find_window" : "check_task", rs = jobs.map((x) => tools[tool]({ ...x, tool, time: x.time || kw.time, day: x.day || kw.day, hours: x.hours || null }, now));
          const rank = { NO_GO: 3, NO_DATA: 2, DELAY: 1, GO: 0 }, worst = rs.map((x) => x.status).sort((a, b) => (rank[b] || 0) - (rank[a] || 0))[0];
          st.frame = null; st.lastTask = jobs[jobs.length - 1].task;
          return done({ ...kw, tool, task: jobs[0].task }, { text: rs.map((x, i) => shortName(jobs[i].task) + ": " + x.text).join("\n"), status: worst });
        }
      }
      if (kw.relMin) {   // "en 30 min", "in 2 hours" → a clock time, rounded up to 10 min
        const at = Math.ceil((now + kw.relMin * MIN) / (10 * MIN)) * 10 * MIN, [y, mo, d] = E.localParts(now, tz), [y2, mo2, d2] = E.localParts(at, tz);
        kw.time = hmRaw(at); kw.day = y === y2 && mo === mo2 && d === d2 ? "today" : "tomorrow";
      }
      // team questions ("¿qué hace Ben hoy?", "¿quién puede hacer la grúa?", "¿qué tengo hoy?"); safety always wins
      if (opts.team && !SAFE.includes(kw.tool)) {
        let ti = teamIntent(kw, nt, text);
        const fu = /^ (y|e|and|und|what about|how about|y si|entonces|then|dann)\b/.test(nt);
        if (!ti && st.teamFrame && fu && (kw.day || kw.task) && !kw.time) ti = { ...st.teamFrame, day: kw.day || st.teamFrame.day, task: st.teamFrame.task && kw.task ? kw.task : st.teamFrame.task };
        if (ti && (ti.tool !== "who_can" || ti.task)) {
          st.teamFrame = ti; st.frame = null; st.pending = null;
          if (kw.lang && ctx.followLang !== false) st.lang = kw.lang;
          st.history.push(text); st.history = st.history.slice(-4);
          const res = teamTools[ti.tool](ti, now);
          return Object.assign({ intent: { ...kw, ...ti }, by: "rules", byLabel: L().by.rules }, res);
        }
      }
      st.teamFrame = null;
      const followUp = /^ (y|e|and|und|what about|how about|que tal|y si|and if|und wenn|entonces|then|dann|no,?|nein,?|mejor|better|lieber)\b/.test(nt);
      const hasSlot = kw.task || kw.day || kw.time || kw.hours;
      const fr = st.frame;
      if (!SAFE.includes(kw.tool) && hasSlot) {
        if (st.pending && kw.task && (kw.tool === "help" || kw.tool === st.pending.tool)) {
          // we had asked "which task?": resume the waiting request with the answer
          Object.assign(kw, { ...st.pending, task: kw.task, day: kw.now ? "today" : kw.day || st.pending.day, time: kw.now ? null : kw.time || st.pending.time, hours: kw.hours || st.pending.hours });
          kw.carried = true;
        } else if (fr && (kw.tool === "help" || (followUp && ["check_task", "find_window", "conditions_now"].includes(kw.tool)))) {
          // "¿y mañana?", "and at 3?", "no, la grúa": keep what was said before, replace only what is new
          const newDay = kw.day && kw.day !== fr.day;
          Object.assign(kw, { tool: kw.tool === "help" ? fr.tool : kw.tool, task: kw.task || fr.task,
            day: kw.now ? "today" : kw.day || fr.day, time: kw.now ? null : kw.time || fr.time, hours: kw.hours || fr.hours });
          // After "¿cuándo puedo…?", "¿y a las 14?" is a new question about that hour: check it instead of dropping it.
          if (kw.tool === "find_window") { if (said.time && said.tool !== "find_window") kw.tool = "check_task"; else kw.time = null; }
          kw.carried = true;
        }
      }
      // "¿cuándo entonces?": a question without a task continues the current topic
      if (!kw.carried && fr && fr.task && (kw.tool === "check_task" || kw.tool === "find_window") && !kw.task) {
        Object.assign(kw, { task: fr.task, day: kw.now ? "today" : kw.day || fr.day, time: kw.tool === "find_window" || kw.now ? null : (kw.time || fr.time), hours: kw.hours || fr.hours });
        kw.carried = true;
      }
      // "¿puedo empezar a las 9?" with nothing before: it is a check, we just need the task
      if (!kw.carried && !fr && kw.tool === "help" && (kw.time || kw.day || kw.hours) && !kw.clarify) kw.tool = "check_task";
      st.pending = null;

      // Measured on the M3 Pro (eval.html): LLM-first lost accuracy and produced false "I'm down"; rules-first was best.
      // So: the rules answer whenever they are sure; the model is asked only when they are not.
      if (kw.ctxTask && !kw.task) kw.task = ctx.task || (st.job && st.job.task) || st.lastTask || null;   // "my job", "la tarea de hoy"
      const unsure = !kw.carried && ((kw.tool === "help" && !kw.greeting && !kw.clarify) || ((kw.tool === "check_task" || kw.tool === "find_window") && !kw.task));
      const tctx = opts.team && user && team() ? { role: user.role, me: user.name, crew: team().crew.map((w) => w.name) } : null;
      // on-device model (optional, WebLLM): only when the server agent cannot be reached (no signal or no server)
      if (unsure && llm.engine && !(ctx.online && ctx.chat)) { it = await llmIntent(text, taskIds, st.history, tctx); if (it) by = "llm"; }
      // Rules first, always. Only what rules cannot classify goes to the server agent (/api/chat, whole conversation),
      // and only with signal. Safety phrases never get here (emergency/down/hazard are handled above or by rules).
      if (unsure && !it && ctx.online && ctx.chat) {
        let rep = null; try { rep = await ctx.chat(text); } catch (e) { rep = null; }
        if (rep && rep.message && rep.message.content) {
          st.history.push(text); st.history = st.history.slice(-4);
          return { intent: { ...kw, tool: "server_chat" }, by: "cloud", byLabel: L().by.cloud, text: rep.message.content, server: rep };
        }
      }
      if (unsure && !it && ctx.online && ctx.cloud && !ctx.chat) { it = await cloudIntent(text, taskIds, st.lang, ctx.cloudUrl, ctx.cloudKey); if (it) by = "cloud"; }
      // A model can never close the safety watch on its own: its "I'm down" becomes a question with buttons.
      if (it && it.tool === "confirm_down") it = { ...kw, tool: "help", clarify: "down" };
      // Measured (eval.html, 2B): the model's "ok"/"help" answers only replaced correct "help" replies to greetings.
      // Keep a model answer only when it adds something actionable.
      if (it && by !== "rules" && (["acknowledge", "help"].includes(it.tool) && !it.clarify || (["check_task", "find_window"].includes(it.tool) && !it.task))) { it = null; by = "rules"; }
      // A team answer from the model: the name must really be in the message (no invented people), then the same team tools answer.
      if (it && by !== "rules" && TEAM_TOOLS.includes(it.tool)) {
        const ti = modelTeamIntent(it, text);
        if (ti) {
          st.teamFrame = ti.tool === "unknown_person" ? null : ti; st.frame = null; st.pending = null;
          if (it.lang && ctx.followLang !== false) st.lang = it.lang;
          st.history.push(text); st.history = st.history.slice(-4);
          return Object.assign({ intent: { ...kw, ...ti }, by, byLabel: L().by[by] }, teamTools[ti.tool](ti, now));
        }
        it = null; by = "rules";
      }
      if (!it) it = kw;
      if (!it.task && (it.tool === "check_task" || it.tool === "find_window" || it.tool === "conditions_now")) it.task = kw.task || st.lastTask || ctx.task || null;
      if (!it.time && kw.time) it.time = kw.time;
      if (!it.topic && kw.topic) it.topic = kw.topic;
      if (!it.day && kw.day) it.day = kw.day;
      if (it.lang && ctx.followLang !== false) st.lang = it.lang;
      if (it.task) st.lastTask = it.task;
      if (["check_task", "find_window", "conditions_now"].includes(it.tool)) {
        if (it.task || it.tool === "conditions_now") st.frame = { tool: it.tool, task: it.task, day: it.day, time: it.time, hours: it.hours };
        else st.pending = { tool: it.tool, day: it.day, time: it.time, hours: it.hours };   // we will ask "which task?"
      }
      st.history.push(text); st.history = st.history.slice(-4);
      // a start time outside the working day is not checked as if it were normal
      if (it.tool === "check_task" && it.time) {
        const [a, b] = E.workday(pack), h = +it.time.split(":")[0] + (+it.time.split(":")[1]) / 60;
        if (h < a || h >= b) return Object.assign({ intent: { ...it, tool: "help" }, by, byLabel: L().by[by] }, { text: fill(TL().outHours, { t: it.time, a: String(a).padStart(2, "0"), b: b }) });
      }
      if (it.tool === "conditions_now" && (!it.day || it.day === "today") && /\b(riesgo|riesgos|risk|risks|risiken|risiko|peligros)\b/.test(R.normalise(text).t)) it.day = "tomorrow";   // "main risks?" = the next working day
      // with signal, the server recomputes this job's row before we answer (ctx.prefetch); offline the stored row answers
      if (ctx.prefetch && it.task && ["check_task", "find_window", "conditions_now"].includes(it.tool)) { try { await ctx.prefetch(it.task); } catch (e) { /* stored row */ } }
      const res = it.tool === "conditions_now" && it.day && it.day !== "today" ? dayWeather({ ...it, ctxTaskId: ctx.task }, now) : tools[it.tool](it, now);
      const official = !!(pack.series && pack.series.work_hours);   // official challenge packs (working-hours rule)
      if (official && it.tool === "check_task" && it.task && pack.tasks[it.task] && it.day && it.day !== "today" && !it.time) {   // "¿es seguro trabajar mañana?": verdict + the main risks of that day
        const [d0] = dayRange(it, now); res.text += "\n" + riskText(it.task, d0, now).text;
      }
      if (kw.dateEcho) res.text = kw.dateEcho + res.text;
      if (it.tool === "report_hazard" && it.clarify === "down") res.text += " " + TL().askDown;
      if (it.tool === "help" && it.clarify === "down") res.text = TL().askDown;
      else if (it.tool === "help" && it.clarify === "hazard") res.text = fill(TL().askHaz, { h: L().hz[it.hazard] || it.hazard });
      else if (it.tool === "help" && !it.greeting && !it.clarify && res.text === L().help) res.text += " " + TL().help112;
      if (kw.denied && it.tool === "conditions_now") res.text = fill(TL().noReport, { h: L().hz[kw.denied] || kw.denied }) + res.text;
      if (user) {
        if (it.tool === "help" && (it.greeting || !it.clarify)) {
          const base = isMgr() ? TL().helpMgr : L().help + " " + TL().helpTech;
          res.text = (it.greeting ? (isMgr() ? TL().hiMgr : fill(TL().hi, { n: user.name })) : "") + (it.greeting ? base : res.text.startsWith(L().help) ? base + " " + TL().help112 : res.text);
        }
        if (!isMgr() && it.task && user.skills && !user.skills.includes(it.task) && ["check_task", "find_window"].includes(it.tool))
          res.text = fill(TL().notCert, { n: user.name, task: shortName(it.task) }) + " " + res.text;
      }
      return Object.assign({ intent: it, by, byLabel: L().by[by] }, res);
    }

    // ---------------- watch: alerts while a job runs
    function startJob(taskId, start, hours, now) {
      const task = pack.tasks[taskId];
      const h = Math.max(hours || task.min_hours, task.min_hours);
      st.job = { task: taskId, start, end: start + h * H, startedAt: now, fired: {} };
      st.alerts = [];
      opts.send && opts.send({ type: "job_start", task: taskId, start, end: st.job.end, at: now });
      return st.job;
    }
    function raise(level, text, now, key) {
      const a = { id: `${level}:${key}:${now}`, level, text, at: now, acked: null, closed: false };
      st.alerts.unshift(a);
      const q = opts.send ? opts.send({ type: "alert", level, text, at: now, job: st.job && st.job.task }) : false;
      opts.onAlert && opts.onAlert(a, q);
      return a;
    }
    function tick(now) {
      const job = st.job;
      if (!job) return null;
      const l = L(), task = pack.tasks[job.task], f = job.fired;
      // first breach between now and the end of the job (+30 min to see what comes)
      const r = E.assess(pack, task, Math.max(now, job.start), { planHours: Math.max(0.17, (job.end - Math.max(now, job.start)) / H + 0.5), horizonH: 24 });
      const hz = (r.hazards_in_plan || []).filter((h) => Date.parse(h.to) > now);
      const first = hz[0];
      const live = new Set(hz.map((h) => h.rule));
      for (const k of Object.keys(f.lvl || {})) if (!live.has(k)) delete f.lvl[k];     // rule cleared → a new episode may alert again
      f.lvl = f.lvl || {};
      if (first) {
        const t = Date.parse(first.from), lead = (t - now) / MIN, key = first.rule, rank = { info: 1, warn: 2, crit: 3 };
        const down = hm(Math.max(now, t - st.settings.descentMin * MIN));
        const level = lead <= 0 ? "crit" : lead <= st.settings.descentMin + 15 ? "warn" : lead <= st.settings.infoMin ? "info" : null;
        if (level && (rank[f.lvl[key]] || 0) < rank[level]) {
          f.lvl[key] = level;
          raise(level, fill(l.alert[level], { why: why(first), down }), now, key);
        }
      }
      if (now >= job.end - 15 * MIN && !f.end) { f.end = now; raise("info", fill(l.alert.end, { t: hm(job.end) }), now, "end"); }
      // escalation: a critical alert without "I'm down"
      const crit = st.alerts.find((a) => a.level === "crit" && !a.closed);
      if (crit && !f.esc && now - crit.at >= st.settings.escalateMin * MIN) {
        f.esc = now;
        const q = opts.send ? opts.send({ type: "escalate", at: now, job: job.task, text: crit.text }) : false;
        const a = { id: "esc:" + now, level: "esc", text: fill(l.alert.esc, { m: st.settings.escalateMin, queued: q === "queued" ? l.queued : "" }), at: now, acked: null, closed: false };
        st.alerts.unshift(a); opts.onAlert && opts.onAlert(a, q);
      }
      return { job, hazards: hz };
    }

    return { ask, tools, tick, startJob, state: st, describe, setLang: (l) => (st.lang = l), setUser: (u) => { user = u || null; st.frame = null; st.pending = null; st.teamFrame = null; st.lastTask = null; }, user: () => user,
      weekBrief: (now, task) => weekBrief(now, task), dayRisks: (task, day0, now) => riskText(task, day0, now),
      greet: () => (user ? (isMgr() ? TL().hiMgr + TL().helpMgr : fill(TL().hi, { n: user.name }) + L().help + " " + TL().helpTech) : L().help), words: () => L(), teamWords: () => TL(), hm, dayName, taskName, shortName, why, noDataText, staleGoNote };
  }

  return { create, llmRaw, llmMode: () => llmMode, parseKeywords, detectLang, llm, loadLLM, hasWebGPU, pickModel, MODELS, verifyNumbers, intentSchema, systemPrompt, validIntent, W };
});

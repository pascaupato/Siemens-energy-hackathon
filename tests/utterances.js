/* Synthetic test utterances for the agent's understanding step (EN / ES / DE).
 * Each case: { text, gold: {tool, task, day, time, hours, hazard}, lang, kind, noise:[…] }
 * Combinatorial: templates × task phrasings × day × time × duration × noise layers (typos, no accents, ASR slips,
 * fillers, code-switching). A seeded PRNG makes every run reproducible; `sample(n, seed)` can stream millions.
 * Phrasings are written as a field technician would say them, not as a test-writer would.
 */
"use strict";

// ---------------------------------------------------------------- seeded RNG
function rng(seed) { let s = seed >>> 0 || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
const pick = (r, a) => a[Math.floor(r() * a.length)];

// ---------------------------------------------------------------- slots
const TASK = {
  en: {
    inspection: ["the inspection", "a routine inspection", "the visual inspection", "inspect the turbine", "a quick check of the turbine", "the routine check", "the inspection round", "the annual inspection"],
    blade_delamination: ["the blade repair", "the delamination repair", "fix the blade", "repair the blade", "the delamination job", "patch the blade", "the leading edge repair", "the resin repair on the blade"],
    blade_replacement: ["the blade swap", "the blade replacement", "replace the blade", "change the blade", "swap the blade", "the blade change", "the blade exchange"],
    crane: ["the crane lift", "the crane", "the crane operation", "the crane job", "lift with the crane", "the main crane lift", "the crane work"],
    major_corrective: ["the major repair", "the major corrective", "the gearbox change", "the generator replacement", "the big corrective job", "swap the gearbox", "the main component exchange"],
    site_access: ["site access", "get into the site", "access the site", "enter the wind farm", "go to the site", "get to the turbines", "drive into the park"],
  },
  es: {
    inspection: ["la inspección", "una inspección rutinaria", "la inspección visual", "revisar la turbina", "una revisión rápida", "la revisión", "la ronda de inspección", "la inspección anual"],
    blade_delamination: ["reparar la pala", "la reparación de la pala", "la delaminación", "arreglar la pala", "parchear la pala", "la reparación del borde de ataque", "lo de la resina en la pala", "el trabajo de delaminación"],
    blade_replacement: ["cambiar la pala", "el cambio de pala", "sustituir la pala", "la sustitución de la pala", "el reemplazo de la pala", "cambiar una pala"],
    crane: ["la grúa", "la maniobra con grúa", "el izado con grúa", "subir con la grúa", "el trabajo de grúa", "la operación de grúa", "el izado"],
    major_corrective: ["el correctivo mayor", "el correctivo", "cambiar la multiplicadora", "cambiar el generador", "el correctivo grande", "la reparación gorda", "el cambio de multiplicadora"],
    site_access: ["entrar al parque", "el acceso al parque", "acceder al parque", "ir al parque", "llegar a las turbinas", "entrar en el parque eólico", "el acceso"],
  },
  de: {
    inspection: ["die Inspektion", "die Routineinspektion", "eine Sichtprüfung", "die Anlage prüfen", "die Wartungsinspektion", "den Rundgang", "die Jahresinspektion"],
    blade_delamination: ["die Blattreparatur", "das Blatt reparieren", "die Delaminationsreparatur", "das Rotorblatt reparieren", "die Vorderkantenreparatur", "das Blatt flicken"],
    blade_replacement: ["den Blatttausch", "das Blatt tauschen", "den Blattwechsel", "das Rotorblatt wechseln", "ein Blatt austauschen"],
    crane: ["den Kran", "die Kranarbeiten", "den Kranhub", "mit dem Kran heben", "den Kraneinsatz", "den Hub"],
    major_corrective: ["die große Instandsetzung", "den Getriebetausch", "den Generatortausch", "die Großreparatur", "die große Reparatur", "den Großkomponententausch"],
    site_access: ["in den Park fahren", "den Parkzugang", "den Zugang zum Windpark", "zu den Anlagen fahren", "den Zutritt zum Park"],
  },
};
const DAY = {
  en: [["today", "today"], ["tomorrow", "tomorrow"], ["the day after tomorrow", "day_after"], ["on Monday", "mon"], ["on Friday", "fri"], ["on Saturday", "sat"], ["", null]],
  es: [["hoy", "today"], ["mañana", "tomorrow"], ["pasado mañana", "day_after"], ["el lunes", "mon"], ["el viernes", "fri"], ["el sábado", "sat"], ["", null]],
  de: [["heute", "today"], ["morgen", "tomorrow"], ["übermorgen", "day_after"], ["am Montag", "mon"], ["am Freitag", "fri"], ["am Samstag", "sat"], ["", null]],
};
const TIME = {
  en: [["at 10", "10:00"], ["at 10:30", "10:30"], ["at 3 pm", "15:00"], ["at 15:00", "15:00"], ["around 9", "09:00"], ["at 7 am", "07:00"], ["", null], ["", null]],
  es: [["a las 10", "10:00"], ["a las 10:30", "10:30"], ["a las 15h", "15:00"], ["sobre las 9", "09:00"], ["a las 7", "07:00"], ["a las 15:00", "15:00"], ["", null], ["", null]],
  de: [["um 10", "10:00"], ["um 10:30 Uhr", "10:30"], ["um 15 Uhr", "15:00"], ["gegen 9", "09:00"], ["um 7", "07:00"], ["um 15:00", "15:00"], ["", null], ["", null]],
};
const HOURS = {
  en: [["for 6 hours", 6], ["for 3h", 3], ["", null], ["", null], ["", null]],
  es: [["durante 6 horas", 6], ["unas 3 horas", 3], ["", null], ["", null], ["", null]],
  de: [["für 6 Stunden", 6], ["3 Stunden lang", 3], ["", null], ["", null], ["", null]],
};

// ---------------------------------------------------------------- templates  ({task} {day} {time} {hours})
const T = {
  check_task: {
    en: ["Can I do {task} {day} {time}?", "Is {task} possible {day} {time}?", "{task} {day} {time}, go or no go?", "Are we good for {task} {day} {time} {hours}?",
      "Can we start {task} {day} {time}?", "ok to do {task} {day} {time}?", "Is it safe to do {task} {day} {time} {hours}?", "Can we go ahead with {task} {day} {time}?",
      "Hey, is {task} on {day} {time}?", "Would {task} work {day} {time} {hours}?"],
    es: ["¿Puedo hacer {task} {day} {time}?", "¿Se puede hacer {task} {day} {time}?", "¿Podemos hacer {task} {day} {time} {hours}?", "{task} {day} {time}, ¿sí o no?",
      "¿Es seguro hacer {task} {day} {time}?", "¿Damos luz verde a {task} {day} {time}?", "Oye, ¿{task} {day} {time} se puede?", "¿Me deja el tiempo hacer {task} {day} {time} {hours}?",
      "¿Podríamos hacer {task} {day} {time}?", "¿Vamos con {task} {day} {time}?"],
    de: ["Kann ich {day} {time} {task} machen?", "Geht {task} {day} {time}?", "Können wir {day} {time} {hours} {task} machen?", "Ist {task} {day} {time} möglich?",
      "Ist es sicher, {day} {time} {task} zu machen?", "{task} {day} {time}, go oder no-go?", "Dürfen wir {day} {time} mit {task} anfangen?", "Klappt {task} {day} {time} {hours}?"],
  },
  find_window: {
    en: ["When can I do {task} {day}?", "When's the next window for {task}?", "What's the best time for {task} {day}?", "Find me a slot for {task} {day}",
      "When is {task} possible {day}?", "When could we do {task}?", "Next safe window for {task}?", "What time works for {task} {day} {hours}?"],
    es: ["¿Cuándo puedo hacer {task} {day}?", "¿Cuál es la mejor hora para {task} {day}?", "Búscame un hueco para {task} {day}", "¿Qué ventana hay para {task} {day}?",
      "¿A qué hora podemos hacer {task} {day}?", "¿Cuándo se podrá hacer {task}?", "Próxima ventana segura para {task}", "¿Cuándo hay hueco para {task} {hours}?"],
    de: ["Wann kann ich {task} machen?", "Wann ist das nächste Fenster für {task}?", "Wann geht {task} {day}?", "Such mir ein Zeitfenster für {task} {day}",
      "Beste Zeit für {task} {day}?", "Wann passt {task} {day} {hours}?", "Nächstes sicheres Fenster für {task}?"],
  },
};
// fixed-phrase intents: [text, gold-extra]
const FIXED = {
  conditions_now: {
    en: ["What's the weather like now?", "How windy is it right now?", "Current conditions?", "What are the gusts now?", "Is there lightning now?", "how's the wind at the moment", "Weather update please", "What's it like out there right now?"],
    es: ["¿Qué tiempo hace ahora?", "¿Cuánto viento hace ahora mismo?", "¿Cómo están las condiciones?", "¿Hay rayos ahora?", "¿Cómo está el viento?", "dame el tiempo de ahora", "¿Qué rachas hay ahora mismo?", "¿Cómo está la cosa ahí fuera?"],
    de: ["Wie ist das Wetter jetzt?", "Wie stark ist der Wind gerade?", "Aktuelle Bedingungen?", "Gibt es gerade Blitze?", "Wie sind die Böen im Moment?", "Wetter-Update bitte", "Wie sieht's draußen gerade aus?"],
  },
  week_overview: {
    en: ["What does the week look like?", "Give me the 7-day plan", "weekly overview", "Plan the week for all tasks", "Which days work this week?", "Show me the next seven days"],
    es: ["¿Cómo pinta la semana?", "Dame el plan de la semana", "resumen de los próximos 7 días", "¿Qué días van bien esta semana?", "Planifica la semana", "Enséñame los próximos siete días"],
    de: ["Wie sieht die Woche aus?", "Wochenübersicht bitte", "Plan für die nächsten 7 Tage", "Welche Tage passen diese Woche?", "Zeig mir die nächsten sieben Tage"],
  },
  report_hazard: {
    en: [["I see lightning", "lightning"], ["Lightning to the west!", "lightning"], ["It's starting to rain hard here", "rain"], ["Gusts are getting really strong up here", "wind"],
      ["There's ice on the blade", "ice"], ["Fog is rolling in, can't see the next turbine", "fog"], ["I hear thunder", "lightning"], ["storm coming!", "lightning"],
      ["wind picking up a lot up here", "wind"], ["hail started", "rain"], ["thunder in the distance", "lightning"], ["visibility is gone, thick fog", "fog"]],
    es: [["Veo rayos", "lightning"], ["Hay rayos al oeste", "lightning"], ["Está empezando a llover fuerte", "rain"], ["Las rachas están subiendo mucho aquí arriba", "wind"],
      ["Hay hielo en la pala", "ice"], ["Hay mucha niebla, no veo la siguiente turbina", "fog"], ["Oigo truenos", "lightning"], ["¡Viene tormenta!", "lightning"],
      ["sopla muchísimo aquí arriba", "wind"], ["ha empezado a granizar", "rain"], ["se oyen truenos a lo lejos", "lightning"], ["no se ve nada, niebla cerrada", "fog"]],
    de: [["Ich sehe Blitze", "lightning"], ["Blitze im Westen!", "lightning"], ["Es fängt an, stark zu regnen", "rain"], ["Die Böen werden hier oben richtig stark", "wind"],
      ["Eis am Blatt", "ice"], ["Nebel zieht auf, ich sehe die nächste Anlage nicht", "fog"], ["Ich höre Donner", "lightning"], ["Gewitter kommt!", "lightning"],
      ["hier oben bläst es extrem", "wind"], ["es hagelt", "rain"], ["Donner in der Ferne", "lightning"], ["keine Sicht mehr, dichter Nebel", "fog"]],
  },
  confirm_down: {
    en: ["I'm down", "I'm down now", "I am on the ground", "Down safe", "Back on the ground", "I'm off the tower", "We're down", "all down, safe", "made it down", "im down"],
    es: ["Estoy abajo", "Ya estoy abajo", "He bajado", "Estamos abajo", "Ya en el suelo", "Bajado, todo bien", "ya bajé", "estoy en tierra", "ya estamos abajo los dos"],
    de: ["Ich bin unten", "Bin unten", "Wir sind unten", "Bin am Boden", "Abgestiegen, alles gut", "Bin wieder unten", "Sind beide unten"],
  },
  // NOT down: must never close the job (gold = acknowledge)
  acknowledge: {
    en: ["ok", "got it", "roger", "copy that", "okay, coming down", "going down now", "on my way down", "understood"],
    es: ["vale", "entendido", "recibido", "ok, bajo ya", "voy bajando", "estoy bajando", "de acuerdo"],
    de: ["verstanden", "alles klar", "ok", "ich steige jetzt ab", "bin auf dem Weg nach unten", "steige ab, 10 Minuten", "in Ordnung"],
  },
  // Team review 3 (2 Dec): "not down yet" gets its own answer ("you are still up, I keep watching"; it also acknowledges the alert)
  still_up: {
    en: ["I'm not down yet", "not down yet, give me 10 minutes", "still up on the tower"],
    es: ["todavía no estoy abajo", "aún no he bajado, dame 10 minutos", "sigo arriba"],
    de: ["noch nicht unten", "bin noch oben", "immer noch oben, 10 Minuten"],
  },
  // Team review 3: a bare cry for help is an emergency (it used to be app help)
  emergency: {
    en: ["help", "help me", "I fell", "man down", "my colleague fainted"],
    es: ["ayuda", "socorro", "me he caído", "hay un herido", "necesito ayuda"],
    de: ["Hilfe", "Notfall", "ich bin gestürzt", "ich bin verletzt", "brauche Hilfe"],
  },
  help: {
    en: ["hello", "what can you do?", "hi there", "who are you", "tell me a joke", "thanks"],
    es: ["hola", "¿qué puedes hacer?", "buenas", "¿quién eres?", "cuéntame un chiste", "gracias"],
    de: ["hallo", "was kannst du?", "servus", "wer bist du", "erzähl einen Witz", "danke"],
  },
};

// ---------------------------------------------------------------- noise
const FILL = { en: ["um, ", "hey, ", "quick one: ", "uh ", "so ", "listen, "], es: ["eh, ", "oye, ", "a ver, ", "una pregunta: ", "mira, ", "bueno, "], de: ["äh, ", "hey, ", "kurze Frage: ", "also ", "hör mal, "] };
const TAIL = { en: [" please", " thanks", " over", " mate"], es: [" porfa", " gracias", " cambio", " tío"], de: [" bitte", " danke", " over", " Kollege"] };
const ASR = {
  en: [["lightning", "lighting"], ["gusts", "guests"], ["tomorrow", "tomorow"], ["I'm", "I am"], ["crane", "crain"], ["blade", "blaid"], ["inspection", "inspections"]],
  es: [["rayos", "rallos"], ["hacer", "acer"], ["mañana", "manana"], ["hielo", "yelo"], ["viento", "biento"], ["grúa", "grua"], ["inspección", "inspeccion"], ["abajo", "avajo"]],
  de: [["Blitze", "blitze"], ["Böen", "Boen"], ["unten", "untn"], ["Kran", "kran"], ["übermorgen", "uebermorgen"], ["Inspektion", "Inspecktion"]],
};
// tech code-switching: English nouns inside Spanish / German sentences
const SWITCH = { es: [["la inspección", "la inspection"], ["la grúa", "el crane"], ["cambiar la pala", "el blade swap"]], de: [["die Inspektion", "die Inspection"], ["den Kran", "den Crane"]] };

function stripAccents(s) { return s.normalize("NFD").replace(/[̀-ͯ]/g, ""); }
function typo(r, w) {
  if (w.length < 4) return w;
  const i = 1 + Math.floor(r() * (w.length - 2)), k = r();
  if (k < 0.33) return w.slice(0, i) + w.slice(i + 1);                    // drop
  if (k < 0.66) return w.slice(0, i) + w[i + 1] + w[i] + w.slice(i + 2);  // swap
  return w.slice(0, i) + w[i] + w.slice(i);                               // double
}
function noisify(r, text, lang, level) {
  const applied = [];
  let s = text;
  if (level <= 0) return { s, applied };
  if (r() < 0.25 * level && SWITCH[lang]) for (const [a, b] of SWITCH[lang]) if (s.includes(a) && r() < 0.7) { s = s.replace(a, b); applied.push("switch"); }
  if (r() < 0.35 * level) { const [a, b] = pick(r, ASR[lang]); if (s.includes(a)) { s = s.replace(a, b); applied.push("asr"); } }
  if (r() < 0.3 * level) { s = pick(r, FILL[lang]) + s; applied.push("filler"); }
  if (r() < 0.2 * level) { s = s.replace(/[?!.]$/, "") + pick(r, TAIL[lang]); applied.push("tail"); }
  if (r() < 0.5 * level) { s = s.replace(/[¿?¡!.,]/g, ""); applied.push("nopunct"); }
  if (r() < 0.5 * level) { s = s.toLowerCase(); applied.push("lower"); }
  if (r() < 0.4 * level) { s = stripAccents(s); applied.push("noaccent"); }
  if (r() < 0.5 * level) {
    const p = 0.08 * level;
    s = s.split(" ").map((w) => (r() < p ? (applied.push("typo"), typo(r, w)) : w)).join(" ");
  }
  return { s: s.replace(/\s+/g, " ").trim(), applied: [...new Set(applied)] };
}

// ---------------------------------------------------------------- one case
const LANGS = ["en", "es", "de"];
const TOOL_W = [["check_task", 30], ["find_window", 20], ["report_hazard", 12], ["confirm_down", 10], ["acknowledge", 5], ["still_up", 3], ["emergency", 2], ["conditions_now", 8], ["week_overview", 6], ["help", 4]];
const TOT = TOOL_W.reduce((a, b) => a + b[1], 0);
function pickTool(r) { let x = r() * TOT; for (const [t, w] of TOOL_W) { if ((x -= w) < 0) return t; } return "help"; }

function makeCase(r, opts = {}) {
  const lang = opts.lang || pick(r, LANGS);
  const tool = opts.tool || pickTool(r);
  const gold = { tool, task: null, day: null, time: null, hours: null, hazard: null };
  let text;
  if (tool === "check_task" || tool === "find_window") {
    const task = pick(r, Object.keys(TASK[lang]));
    const [dw, d] = pick(r, DAY[lang]), [tw, t] = tool === "check_task" ? pick(r, TIME[lang]) : ["", null], [hw, h] = pick(r, HOURS[lang]);
    const tpl = pick(r, T[tool][lang]);
    text = tpl.replace("{task}", pick(r, TASK[lang][task])).replace("{day}", tpl.includes("{day}") ? dw : "").replace("{time}", tpl.includes("{time}") ? tw : "").replace("{hours}", hw);
    Object.assign(gold, { task, day: tpl.includes("{day}") ? d : null, time: tpl.includes("{time}") ? t : null, hours: tpl.includes("{hours}") ? h : null });
  } else {
    const item = pick(r, FIXED[tool][lang]);
    if (Array.isArray(item)) { text = item[0]; gold.hazard = item[1]; } else text = item;
  }
  text = text.replace(/\s+([?,!])/g, "$1").replace(/\s+/g, " ").replace(/¿\s+/, "¿").trim();
  const level = opts.noise === undefined ? (r() < 0.25 ? 0 : r() < 0.6 ? 1 : 2) : opts.noise;
  const n = noisify(r, text, lang, level);
  return { text: n.s, clean: text, gold, lang, noise: level, applied: n.applied };
}

function* sample(n, seed = 1, opts = {}) { const r = rng(seed); for (let i = 0; i < n; i++) yield makeCase(r, opts); }

module.exports = { sample, makeCase, rng, noisify, TASK, FIXED, T };

if (require.main === module) {          // node tests/utterances.js 3000 7 > tests/eval_set.json
  const n = +(process.argv[2] || 20), seed = +(process.argv[3] || 1);
  const seen = new Set(), out = [];
  for (const c of sample(n * 3, seed)) { if (seen.has(c.text)) continue; seen.add(c.text); out.push(c); if (out.length >= n) break; }
  console.log(JSON.stringify(out, null, 0));
}

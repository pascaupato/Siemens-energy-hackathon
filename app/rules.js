/* Keyword understanding (EN / ES / DE) — the layer that always works: no model, no signal, ~0.01 ms per message.
 * It also runs BEFORE the LLM for safety words ("I'm down", "I see lightning"), so those never wait for a model.
 * Tuned in rounds against tests/eval_rules.js (synthetic, 1M+ cases) and reported on tests/holdout.js (hand-written,
 * never used for tuning). See eval/ for each round's numbers.
 */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Rules = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  // ------------------------------------------------------------ normalisation + spelling repair
  const VOCAB = (
    // listed first: on a tie, the reading that keeps the technician WATCHED wins ("bajadno" → bajando, not bajado)
    "bajando bajamos subiendo steige heading going coming " +
    "entendido verstanden understood recibido ordnung abgestiegen wieder seven sieben siete nachsten proximos ensename minuten " +
    "minutos rolling thick dense starting turbines turbinas llegar reparatur reparieren grosse jahresinspektion inspektion blast extrem " +
    "inspection inspect visual routine annual blade blades repair delamination leading resin patch swap replace replacement change " +
    "exchange crane lift lifting gearbox generator corrective major component access enter lightning thunder thunderstorm storm " +
    "strike raining pouring rain hail wind windy gusts shaking ice icing fog visibility tomorrow today monday tuesday wednesday thursday " +
    "friday saturday sunday ground bottom tower turbine weather conditions temperature week weekly overview window earliest " +
    "inspeccion revision revisar pala palas reparar reparacion arreglar delaminacion parchear cambiar cambio sustituir sustitucion " +
    "reemplazo grua izado izar multiplicadora generador correctivo acceso acceder entrar parque rayo rayos trueno truenos tormenta " +
    "lluvia llover lloviendo diluviando granizo granizar granizando viento rachas hielo niebla visibilidad manana pasado lunes martes " +
    "miercoles jueves viernes sabado domingo abajo bajado suelo tierra tiempo condiciones semana ventana hueco cuando momento llueve " +
    "temperatura estoy estamos empezando subiendo bajando bajamos heading leading reading " +
    "inspektion sichtprufung prufen rundgang blatt blattreparatur reparieren delamination blatttausch blattwechsel wechseln tauschen " +
    "austauschen kran kranhub kranarbeiten getriebe getriebetausch generatortausch instandsetzung grossreparatur zugang windpark " +
    "blitz blitze gewitter donner regen regnet hagel hagelt nebel morgen heute ubermorgen montag dienstag mittwoch donnerstag freitag " +
    "samstag sonntag unten boden wetter woche fenster zeitfenster wann bedingungen inspection"
  ).split(/\s+/).filter((w) => w.length >= 5);
  const SHORT = "nube cloud check down dawn abajo unten safe sind klar alles vale kran grua heute roger copy".split(" ");
  // real words that look like typos of vocabulary words: never "repair" them
  const KEEP = ("viendo vendo viene vienen siendo tiendo fea feo nubes rayas lleva llevo lluvioso regel site para sind moment momento turbinas could would should cosa casa going doing being made back bakc wird werden plan zeig mejor mayor hacer puede puedo podemos tiempo ahora donde quiero nuestro trabajo hacia antes despues " +
    "where there their about after before right check today later please maybe start begin finish ready again " +
    "machen konnen heute moglich danach vorher spater bitte schon immer gegen anfangen fahren").split(" ");
  const VSET = new Set([...VOCAB, ...SHORT, ...KEEP]);
  const SOUND = { rallos: "rayos", rallo: "rayo", yelo: "hielo", biento: "viento", acer: "hacer", avajo: "abajo", untn: "unten",
    lighting: "lightning", guests: "gusts", crain: "crane", blaid: "blade", uebermorgen: "ubermorgen", boeen: "boen", grua: "grua",
    inspecktion: "inspektion", inspections: "inspection", tomorow: "tomorrow", manyana: "manana", lightnin: "lightning" };

  function lev(a, b, max) {                       // optimal string alignment distance, early exit above max
    if (Math.abs(a.length - b.length) > max) return max + 1;
    let p2 = null, p1 = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const c = [i]; let best = i;
      for (let j = 1; j <= b.length; j++) {
        let v = Math.min(p1[j] + 1, c[j - 1] + 1, p1[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
        if (p2 && i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) v = Math.min(v, p2[j - 2] + 1);
        c[j] = v; if (v < best) best = v;
      }
      if (best > max) return max + 1;
      p2 = p1; p1 = c;
    }
    return p1[b.length];
  }
  const cache = new Map();
  function repair(w) {
    if (w.length < 4 || VSET.has(w) || /\d/.test(w)) return w;
    if (cache.has(w)) return cache.get(w);
    const max = w.length >= 8 ? 2 : 1;
    let best = w, bd = max + 1;
    for (const v of w.length === 4 ? SHORT : w.length === 5 ? SHORT.concat(VOCAB) : VOCAB) {
      if (v[0] !== w[0]) continue;                           // typos and speech slips almost never change the first letter
      const d = lev(w, v, max);
      if (d < bd) { best = v; bd = d; }
    }
    if (cache.size > 50000) cache.clear();
    cache.set(w, best);
    return best;
  }

  const FILLERS = /^ (um+|uh+|hey|so|listen|quick one|ok so|eh+|oye|a ver|una pregunta|mira|bueno|pues|ah+|ahm|ahm|also|hor mal|kurze frage|sag mal|hallo kollege)\b:? ?/;
  const TAILS = / (please|thanks|thank you|over|mate|porfa|por favor|gracias|cambio|tio|bitte|danke|kollege)( over| cambio)? $/;
  function normalise(text) {
    let t = String(text).toLowerCase().replace(/ß/g, "ss").normalize("NFD").replace(/[̀-ͯ]/g, "");
    const question = /\?/.test(t);
    t = t.replace(/[’`´]/g, "'").replace(/[¿¡!,;"“”„«»()]/g, " ").replace(/\.(?!\d)/g, " ").replace(/-/g, " ");
    t = t.split(/\s+/).filter(Boolean).map((w) => { const c = w.replace(/\?/g, ""); return SOUND[c] || repair(c); }).join(" ");
    t = " " + t + " ";
    for (let k = 0; k < 3; k++) t = t.replace(FILLERS, " ");          // spoken padding: "eh, oye, a ver…", "…please, over"
    t = t.replace(TAILS, " ").replace(/\s+/g, " ");
    return { t, question };
  }

  // ------------------------------------------------------------ patterns (on normalised text: lower case, no accents, ß→ss)
  const TASKS = [
    ["blade_replacement", /(swap\w*|replac\w*|chang\w*|exchang\w*)( the| a| one)? blades?|blades? (swap|replacement|change|exchange)|(cambi\w*|sustitu\w*|reemplaz\w*)( de)?( la| una)? palas?|blatt ?(tausch|wechsel)|(blatt|rotorblatt|ein blatt) (tauschen|wechseln|austauschen)|blade swap/],
    ["blade_delamination", /delam\w*|leading edge|\bresin|resina|patch\w*|parche\w*|(repair\w*|fix\w*|reparar|arreglar|reparacion)( de| del| on| the| la)* (blade|pala|borde)|blade repair|borde de ataque|blattrepar\w*|(blatt|rotorblatt)\w* (reparieren|flicken)|vorderkant\w*|harz|laminat/],
    ["crane", /\bcran(e|es|ing)\b|crane|\b(main|heavy) lift\b|\bgrua\b|\biza(do|r)\b|\bkran\w*/],
    ["major_corrective", /major (repair|corrective|component)|corrective|gearbox|\bgenerator\w*|main component|correctivo|multiplicadora|\bgenerador\b|reparacion gorda|instandsetz\w*|getriebe\w*|generatortausch|gross ?(reparatur|komponent\w*)|grosse (reparatur|instandsetzung)/],
    ["inspection", /inspect\w*|(visual|routine|quick|annual) check|check (of|on) the turbine|inspeccion\w*|revision|revisar|ronda|inspektion\w*|sichtprufung|anlage prufen|rundgang|wartungsinsp\w*/],
    ["site_access", /site access|access( to)?( the)? (site|park|wind farm)|(get|go|drive|come)( in| into| to| in to)? (the )?(site|wind farm|turbines|park)\b|drive in|enter the (wind farm|site|park)|acceso|acceder|entrar (al|en el|en al) parque|entrar al parque|ir al parque|llegar a las turbinas|zugang|zutritt|in den (wind)?park|zu den anlagen|windpark rein|parkzugang|(onto|on to|up to|to the) site\b|gelande|baustelle/],
  ];
  const HAZ = [
    ["lightning", /lightning|thunder\w*|\bstorm|strike|\brayos?\b|trueno\w*|tormenta|relampag\w*|\bblitz\w*|gewitter|donner/],
    ["ice", /\bice\b|icing|hielo|\beis\w*|vereis\w*/],
    ["fog", /\bfog\b|\bmist\b|visibility|can'?t see|cannot see|niebla|visibilidad|no (veo|se ve) nada|nebel|keine sicht|sieht nichts/],
    ["rain", /\brain\w*|pouring|\bhail\w*|downpour|lluv\w*|llov\w*|llueve|llover|diluvi\w*|graniz\w*|\bregen\w*|regnet|schuttet|hagel\w*/],
    ["wind", /\bwind\w*|gusts?|shaking|viento|rachas?|sopla\w*|se mueve|\bboen\b|wackelt|\bblast\b|sturm/],
  ];
  const RX = {
    notDown: /\b(not|n't|no|nicht|noch nicht|aun no|todavia no|never)\b.{0,25}\b(down|ground|bottom|abajo|bajad\w*|suelo|tierra|unten|boden)\b|\b(still|seguimos|sigo|aun|todavia|noch)\b.{0,15}\b(up|in|on|arriba|en|oben|in der)\b|\b(going|heading|coming|climbing|getting|gonna|will|starting|start|about to)\b.{0,12}\b(down|descent|descend\w*)|\bhalfway\b|down the ladder|\b(nearly|almost|casi|fast)\b.{0,12}\b(bottom|down|abajo|unten)|on (my|our) way|be down in|down in \d+|\bdown after\b|descend\w*|\b(voy|estoy|vamos|estamos|empiezo|empezamos|ya)\b.{0,6}\bbajando\b|\bbajando\b|\bempiez\w* a bajar|\bahorita\b|\bya casi\b|\ba mitad\b|\ben \w+ (bajo|bajamos)\b|ahora (bajo|bajamos)|\bbajo (ya|en|ahora)\b|\b(estoy|voy|vamos|estamos) bajado\b|steige\w*( jetzt| weiter| gerade)? ab|komme? (gleich )?runter|\brunter\b|\bgleich unten\b|fast unten|halbe hohe|weg nach unten|\bdescent\b/,
    down: /\b(i'?m|i am|im|we'?re|we are|all|both( of us)?( are)?|ok i'?m)( now)? (safely )?(down|at the bottom|on the ground|off the tower|out of the (turbine|tower|nacelle))\b(?! to| for| with)|made it down|down safe|safe and sound|reached the bottom|back on the ground|feet on the ground|out of the nacelle|down the tower all clear|(estoy|estamos)( ya)? (abajo|en (el suelo|tierra)|fuera de la torre)|abajo ya|ya (estoy |estamos )?abajo|abajo y a salvo|^ en tierra|(he|hemos) (bajado|llegado abajo)|\bya baje\b|^ bajado|\b(he|hemos) bajado|ya en (el suelo|tierra)|toque suelo|tocamos (el )?suelo|(salimos|fuera) del? (aerogenerador|la torre|la turbina)|bajamos( los dos)? sin|\b(bin|sind)( jetzt| wieder| beide)?( sicher)? (unten|am boden)|\bam boden\b|\bbeide (sicher )?unten|abgestiegen|raus aus der anlage|\b(drunten|herunten)\b|festen boden|^ t ?\d+ (down|unten|abajo)\b|\b(zwei|beide|both|two|dos|all) ?(mann|men|guys|of us|de nosotros)? (unten|down|abajo)\b|\bsan unten\b|\bbin heil unten\b|\bbaje\b.{0,10}\b(todo|bien|tranqui)|aus der anlage( raus)?|ya bajamos,? todo bien/,
    ack: /^ (ok|okay|okey|ok dale|dale|jo passt|jo|passt scho|vale|entendido|recibido|roger|copy( that)?|understood|got it|de acuerdo|comprendido|verstanden|alles klar|in ordnung|passt|perfecto|claro|jawohl|alright)\b/,
    statement: /\b(i see|i hear|heard|saw|just|vi|acabo|gesehen|gehort|a mares|there'?s|there is|it'?s|it is|is coming|coming|started|starting|picking up|getting|nearby|up here|everywhere|falling|strike|pouring|veo|oigo|acabo de ver|se acerca|viene|empez\w*|esta (lloviendo|diluviando|granizando)|aqui arriba|cerca|caen|se mueve|no veo|no se ve|sopla\w*|ich sehe|ich hore|zieht|kommt|hier oben|schuttet|regnet|hagelt|eingeschlagen|wackelt|sieht nichts|keine sicht|in der ferne|a lo lejos|in the distance|abwurf|fangt an|werden|subiendo|se oyen|cerrada|dichter|extrem|gone|rolling in|on the blade|en la pala|am blatt|al oeste|im westen|to the west|stronger than|mas viento)\b/,
    qword: /^ (can(?!'?t)|could|is|are|will|when|what|whats|how|hows|do|does|should|any|puedo|podemos|se puede|cuando|que|como|cuanto|llueve|hay \w+ (ahora|hoy)|kann|konnen|wann|wie|gibt es|ist|regnet es)\b/,
    week: /\bweek\w*|\b7 ?days?\b|seven days?|\bplan for the|plan de la semana|wochenplan|semana|woche\w*|7 days|seven days|7 dias|siete dias|7 tage|sieben tage|next days|proximos dias|planifica\w*|plan the|wochenubersicht|ubersicht|overview|resumen|which days|que dias|welche tage/,
    when: /\bwhen\w*|\bwen\b|earliest|best (time|slot|window|moment)|\bwindow|\bslot\b|what time|which day|what day|calm down|cuando|mejor (momento|hora)|ventana|hueco|a que hora|a partir de que|que dia|\bwann\b|ab wann|fruhestens|fenster|beste zeit|welche\w* tag/,
    now: /weather|conditions|gusts?|\bwind|temperature|how'?s it (look\w*|out)|out there|update|(?<!da )\btiempo\b|viento|rachas|condiciones|llueve|lluvia|temperatura|calor|frio|heat|cold|hitze|kalt|la cosa|wetter|\bboen\b|bedingungen|draussen|right now|ahora mismo|\bgerade\b|im moment|at the moment/,
  };
  RX.future = /\b(va a (haber|llover|hacer)|habra|going to (storm|rain|be)|will (it|there)|is there going|gibt'?s gleich|wird es)\b/;
  RX.easing = /\b(ha bajado el viento|baja el viento|se ha calmado|calmado|dropped|died down|eased|nachgelassen|abgeflaut)\b/;
  RX.topic = [["temperature", /\b(calor|caliente|frio|helad[oa]|temperatur\w*|heat|hot|cold|freezing|warm\w*|hitze|heiss|kalt)\b/],
    ["wind", /\b(viento|rachas?|sopla\w*|wind\w*|gusts?|boen|sturm)\b/], ["rain", /\b(lluv\w*|llueve|llov\w*|rain\w*|regen\w*|regnet)\b/],
    ["lightning", /\b(rayos?|tormenta|lightning|thunder\w*|storm|blitz\w*|gewitter)\b/], ["humidity", /\b(humedad|humid\w*|feucht\w*)\b/]];
  RX.ctxTask = /\b(la tarea|mi tarea|el trabajo|mi trabajo|lo de hoy|lo de antes|la faena|my job|the job|my task|the task|this job|meine aufgabe|die aufgabe|den auftrag|meinen auftrag|die arbeit)\b/;
  RX.haveTime = /\b((me|nos|te) da tiempo|da tiempo a|do i have time|have we got time|enough time|time to (finish|do|get)|schaff\w* ich|schaffen wir|reicht die zeit|zeit genug)\b/;
  RX.nowq = /\b(now|ahora|jetzt|gerade|im moment|at the moment|update|current|actual\w*|aktuell\w*)\b/;
  const WD = { mon: /\b(monday|lunes|montag)\b/, tue: /\b(tuesday|martes|dienstag)\b/, wed: /\b(wednesday|miercoles|mittwoch)\b/,
    thu: /\b(thursday|jueves|donnerstag)\b/, fri: /\b(friday|viernes|freitag)\b/, sat: /\b(saturday|sabado|samstag)\b/, sun: /\b(sunday|domingo|sonntag)\b/ };
  const LANG = {
    es: /\b(el|la|los|las|de|del|al|en|y|por|veo|oigo|ya|abajo|rayos?|puedo|podemos|hoy|manana|cuando|estoy|estamos|hay|tiempo|viento|pala|que|para|con|una?|semana|se|me|lo|esta|todavia|aun|mucho|aqui|arriba|hacer|parque|grua|dame|dime|vale|hola|bajado|bajo|llueve)\b/g,
    de: /\b(ich|der|die|das|den|dem|kann|heute|morgen|wann|bin|sind|unten|und|mit|nicht|ist|um|wir|es|geht|noch|hier|oben|bitte|danke|fur|uhr|wie|was|zum|blatt|kran|nach|auf|gerade|hallo|alles|keine|man|ein|eine|im)\b/g,
    en: /\b(i|im|i'm|the|can|today|tomorrow|when|is|what|whats|my|and|with|do|at|down|now|we|it|it's|there|up|here|please|ok|for|of|to|a|you|me|how|get|got|copy|hello|thanks)\b/g,
  };

  function detectLang(t, fallback) {
    let best = fallback, score = 0;
    for (const [l, re] of Object.entries(LANG)) { const n = (t.match(re) || []).length; if (n > score) { best = l; score = n; } }
    return score ? best : fallback;
  }
  const pad = (n) => String(n).padStart(2, "0");

  function parseHours(t) {
    const m = t.match(/(?:\b(?:for|durante|unas|about|around|fur|approx)\s+)?(\d+(?:[.,]\d)?)\s*(hours?|hrs?|horas?|stunden?|h)\b(?!\s*\d)/g);
    if (!m) return null;
    for (const x of m) {
      const before = t.slice(0, t.indexOf(x));
      if (/(at|a las|a la|um|sobre las|gegen|around|hacia las|desde las|ab|by)\s*$/.test(before) && /h\b/.test(x) && !/(hours|horas|stunden|hrs)/.test(x)) continue;
      const v = parseFloat(x.match(/\d+(?:[.,]\d)?/)[0].replace(",", "."));
      if (v > 0 && v <= 24 && (/(hours?|hrs?|horas?|stunden?)/.test(x) || /\b(for|durante|unas|fur)\s/.test(x))) return v;
    }
    return null;
  }
  function parseTime(t) {
    const tt = t.replace(/(\d+(?:[.,]\d)?)\s*(hours?|hrs|horas?|stunden?)\b/g, " ").replace(/(for|durante|unas|fur)\s+\d+\s*h\b/g, " ");
    let m = tt.match(/\b(\d{1,2})[:.h](\d{2})\b/);
    let h = null, mm = "00";
    if (m) { h = +m[1]; mm = m[2]; }
    else {
      m = tt.match(/\b(?:at|a las|a la|um|sobre las|hacia las|around|about|gegen|desde las|from|by|ab)\s+(\d{1,2})\b(?!\s*(?:min|minutos|minuten|minutes|hours|horas|stunden))/) || tt.match(/\b(\d{1,2})\s*(?:am|pm|uhr)\b/) || tt.match(/\b(\d{1,2})h\b/);
      if (m) h = +m[1];
    }
    if (h !== null) {
      const after = m[0].replace(/^[^\d]*\d{1,2}([:.h]\d{2})?/, "") + tt.slice(tt.indexOf(m[0]) + m[0].length, tt.indexOf(m[0]) + m[0].length + 18);
      if (/^\s*(pm|de la tarde|de la noche|nachmittags|abends)/.test(after) && h < 12) h += 12;
      if (/^\s*am/.test(after) && h === 12) h = 0;
      // "¿y a las 3?" with no am/pm: nobody climbs a turbine at 03:00, so 1–5 means afternoon (15:00).
      // Only when nothing says morning/night and the hour was not written as "03".
      else if (h >= 1 && h <= 5 && !/^0/.test(m[1]) && !/^\s*(am|pm|de la manana|de la madrugada|de la noche|morgens|nachts|in the morning|at night)/.test(after)
               && !/madrugada|esta manana|por la manana|de la manana|morning|morgens|fruh|nachts|tonight|esta noche/.test(tt)) h += 12;
      if (h < 24 && +mm < 60) return pad(h) + ":" + mm;
    }
    if (/por la tarde|esta tarde|this afternoon|in the afternoon|nachmittag/.test(tt)) return "14:00";
    if (/esta manana|por la manana|de la manana|this morning|in the morning|tomorrow morning|morning|vormittag|morgens|morgen fruh|\bfruh\b/.test(tt)) return "08:00";
    return null;
  }
  function parseDay(t) {
    if (/pasado manana|day after tomorrow|ubermorgen/.test(t)) return "day_after";
    if (/\btomorrow\b|\bmorgen\b(?!s)/.test(t)) return "tomorrow";
    if (/\bmanana\b/.test(t) && !/(esta|por la|de la) manana/.test(t.replace(/manana por la manana/, "manana"))) return "tomorrow";
    if (/manana por la manana/.test(t)) return "tomorrow";
    for (const [k, re] of Object.entries(WD)) if (re.test(t)) return k;
    if (/\b(today|hoy|heute|now|right now|ahora|jetzt|sofort|this (morning|afternoon)|esta (manana|tarde))\b/.test(t)) return "today";
    return null;
  }

  function parse(text, uiLang = "en") {
    const { t, question } = normalise(text);
    const lang = detectLang(t, uiLang);
    const task = (TASKS.find(([, re]) => re.test(t)) || [null])[0];
    const hazard = (HAZ.find(([, re]) => re.test(t)) || [null])[0];
    const day = parseDay(t), hours = parseHours(t), time = parseTime(t);
    const isQuestion = question || RX.qword.test(t);
    let tool;
    if (RX.notDown.test(t)) tool = "acknowledge";
    else if (RX.down.test(t)) tool = "confirm_down";
    // a hazard said as a statement is a REPORT. When unsure we log it: a false report costs a 2-h NO-GO, a missed one could cost a life.
    else if (hazard && !task && !isQuestion && !RX.future.test(t) && !RX.easing.test(t) && (RX.statement.test(t) || !RX.nowq.test(t))) tool = "report_hazard";
    else if ((RX.ack.test(t) && t.length <= 30 || /\b(understood|roger|copy that|verstanden|entendido|recibido)\b/.test(t) && t.split(" ").length <= 6) && !task) tool = "acknowledge";
    else if (task && RX.week.test(t) && !RX.when.test(t) && /(what can|que trabajos|was konnen)/.test(t)) tool = "week_overview";
    else if (task && (RX.when.test(t) || RX.week.test(t)) && !time) tool = "find_window";
    else if (task) tool = "check_task";
    else if (RX.haveTime.test(t) || RX.ctxTask.test(t) && /\b(puedo|podemos|can i|can we|kann ich|konnen wir|da tiempo|go|ok)\b/.test(t)) tool = "check_task";
    else if (RX.week.test(t)) tool = "week_overview";
    else if (RX.now.test(t) || hazard) tool = "conditions_now";
    else if (RX.when.test(t) && !/calm down/.test(t)) tool = "find_window";
    else tool = "help";
    if (tool === "help" && /^ (hi|hello|hey|hola|buenas|buenos dias|hallo|servus|moin|gruezi|good (morning|afternoon|evening)|guten (morgen|tag)|que tal|thanks|thank you|gracias|danke|what can you do|que puedes hacer|was kannst du|who are you|quien eres|wer bist du)\b/.test(t)) return { tool, task: null, day, time, hours, hazard: null, lang, clarify: null, greeting: true, norm: t.trim() };
    // safety net: not understood, but it smells like "I'm down" or a hazard → the app asks with one-tap buttons
    let clarify = null;
    if (tool === "help" && !RX.notDown.test(t) && /\b(down|unten|abajo|bajad?o|baje|bajamos|boden|ground|suelo|tierra|bottom)\b/.test(t)) clarify = "down";
    else if (tool === "help" && hazard) clarify = "hazard";
    // signs of a coming storm are not a limit, but worth asking about
    else if (tool === "help" && /\b(nube\w*|nublad\w*|cloud\w*|wolke\w*|bewolk\w*|cumulonimbus|cielo (negro|oscuro|feo)|se (esta )?(poniendo|pone) (feo|negro|oscuro)|dark (sky|clouds)|getting (ugly|nasty|dark)|dunkel\w*|zieht zu|schwarz)\b/.test(t)) clarify = "signs";
    const topic = (RX.topic.find(([, re]) => re.test(t)) || [null])[0];
    const ctx = !task && (RX.ctxTask.test(t) || RX.haveTime.test(t));
    return { tool, task, day, time, hours, topic, ctxTask: ctx, hazard: tool === "report_hazard" || tool === "conditions_now" || clarify === "hazard" ? hazard : null, lang, clarify, norm: t.trim() };
  }

  return { parse, normalise, detectLang, WD };
});

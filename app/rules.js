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
    "bajando bajamos subiendo arriba oben still sigo todavia noch immer socorro auxilio steige heading going coming " +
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
  const KEEP = ("nichts ayudar ayudas ayudo ayudarte helping helper think thinking guess maybe glaube denke creo viendo vendo viene vienen siendo tiendo fea feo nubes rayas lleva llevo lluvioso regel site para sind moment momento turbinas could would should cosa casa going doing being made back bakc wird werden plan zeig mejor mayor hacer puede puedo podemos tiempo ahora donde quiero nuestro trabajo hacia antes despues " +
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
    t = t.replace(/(\d),(\d)(?=\s*(?:m\/s|km\/h|kmh|km h|kph|mph|nudos|knots?|kn|kts?)\b)/g, "$1.$2");   // "39,7 km/h" (decimal comma) must survive the comma strip below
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
    statement: /\b(i see|i hear|heard|saw|just|vi|acabo|gesehen|gehort|a mares|there'?s|there is|it'?s|it is|is coming|coming|started|starting|picking up|getting|nearby|up here|everywhere|falling|strike|pouring|veo|oigo|acabo de ver|se acerca|viene|empez\w*|esta (lloviendo|diluviando|granizando)|aqui arriba|cerca|caen|se mueve|no veo|no se ve|sopla\w*|ich sehe|ich hore|zieht|kommt|hier oben|schuttet|regnet|es blitz|hagelt|eingeschlagen|wackelt|sieht nichts|keine sicht|in der ferne|a lo lejos|in the distance|abwurf|fangt an|werden|subiendo|se oyen|cerrada|dichter|extrem|gone|rolling in|on the blade|en la pala|am blatt|al oeste|im westen|to the west|stronger than|mas viento)\b/,
    qword: /^ (can(?!'?t)|could|is|are|will|when|what|whats|how|hows|do|does|should|any|puedo|podemos|se puede|cuando|que|como|cuanto|llueve|hay \w+ (ahora|hoy)|kann|konnen|wann|wie|gibt es|ist|regnet es)\b/,
    week: /\bweek\w*|\b7 ?days?\b|seven days?|\bplan for the|plan de la semana|wochenplan|semana|woche\w*|7 days|seven days|7 dias|siete dias|7 tage|sieben tage|next days|proximos dias|planifica\w*|plan the|wochenubersicht|ubersicht|overview|resumen|which days|que dias|welche tage/,
    when: /\bwhen\w*|\bwen\b|earliest|best (time|slot|window|moment)|\bwindow|\bslot\b|what time|which day|what day|calm down|cuando|mejor (momento|hora)|ventana|hueco|a que hora|a partir de que|que dia|\bwann\b|ab wann|fruhestens|fenster|beste zeit|welche\w* tag/,
    now: /weather|conditions|gusts?|\bwind|temperature|how'?s it (look\w*|out)|out there|update|(?<!da )\btiempo\b|viento|rachas|condiciones|llueve|lluvia|temperatura|calor|frio|heat|cold|hitze|kalt|la cosa|wetter|\bboen\b|bedingungen|draussen|right now|ahora mismo|\bgerade\b|im moment|at the moment/,
  };
  // #1 emergencies that are not weather: a fall, an injury, a fire, a plea for help. Highest priority of all.
  RX.emergency = /\b(me he caido|me cai|me caigo|(se|ha) (ha )?caido (un|una|mi|el|la) (companer\w*|compi|tecnico)|(companer\w*|compi|tecnico) se ha caido|se (ha )?cayo|una caida|caida (de altura|desde)|necesit\w* ayuda|pido ayuda|ayuda urgente|ayudame(?! a (ver|saber|mirar|comprobar|decidir|planificar|calcular|consultar))|ayudadme|socorro|auxilio|emergencia|herid[oa]s?|accidentad[oa]|accidente|fuego|incendio|humo|sangr\w*|inconsciente|desmay\w*|no (puedo|puede) mover\w*|atrapad[oa]s?|me (he )?(roto|lesionado|cortado|golpeado|quemado)|infarto|electrocut\w*|i fell|i'?ve fallen|has fallen|fell (down|off)|(colleague|co ?worker|workmate|mate|partner|buddy|someone|somebody|he|she|technician|worker|guy|man) (just |has |have )?(fell|fallen|collapsed)|help me|need help|send help|emergency|mayday|sos|injur\w*|hurt|accident|fire|smoke|burning|bleeding|unconscious|passed out|trapped|stuck (up|in|on)|can'?t move|man down|heart attack|brauch\w* hilfe|hilfe bitte|zu hilfe|notfall|gesturzt|sturz|verletzt\w*|unfall|feuer|brand|rauch|brennt|blutet|bewusstlos|ohnmacht\w*|eingeklemmt|kann mich nicht bewegen|notarzt|me encuentro mal|me siento mal|me mareo|maread[oa]|desmayad[oa]|no respira|ambulancia|(pegado|dado|metido) (una )?(hostia|ostia|leche|golpe)|hostiazo|no me (puedo|puede) mover|fainted|faint|collapsed|not breathing|send (someone|somebody|help|an ambulance)|ambulance|feel (sick|dizzy|faint)|dizzy|ich bin (hin|runter)?gefallen|hingefallen|runtergefallen|ohnmachtig|atmet nicht|krankenwagen|mir ist schlecht|schwindlig)\b/;
  // a bare cry for help ("¡ayuda!", "AYUDAAAA", "help", "Hilfe") — or a message that ends with it — is an emergency
  RX.helpCry = /^\s*(ayu+da+|help+|hilfe+|sos)(\s+(ya|por favor|porfa|urgente|please|now|bitte|schnell))*\s*$|\b(ayu+da+|help+|hilfe+)\s*$/;
  RX.helpNot = /\b(can you|could you|would you|puedes|podrias|me puedes|kannst du|konnen sie|para que|for what|wofur|como|how)\b(\s+\w+){0,2}\s+(ayu+da+|help+|hilfe+)\s*$/;
  // #2 doubt about being down ("creo que ya bajé", "i think im down") is not a confirmation
  RX.hedge = /\b(creo que|creo|me parece|igual|quizas?|tal vez|supongo|i think|i guess|maybe|probably|perhaps|not sure|ich glaube|ich denke|vielleicht|wahrscheinlich|glaub)\b/;
  RX.stillUp = /\b(no estoy abajo|aun no estoy abajo|todavia no (estoy abajo|he bajado|bajo)|no he bajado|sigo arriba|aun estoy arriba|todavia estoy arriba|estoy arriba todavia|not down yet|i'?m not down|im not down|still up|still on (the )?(tower|turbine|nacelle)|noch nicht unten|bin noch oben|immer noch oben)\b/;
  // a wind value in the message ("14 m/s", "50 km/h", "25 nudos") → what-if against the task limit
  RX.val = /\b(viento|wind|rachas?|gusts?|boen|windboen|vent)\b\D{0,28}?(\d{1,3}(?:[.,]\d)?)\s*(m\/s|ms|m s|km\/h|kmh|km h|kph|nudos|knots?|kn|kts?|mph)\b/;
  RX.valBare = /(?:^|[^\d.])(\d{1,3}(?:\.\d)?)\s*(m\/s|km\/h|kmh|km h|kph|nudos|knots?|kn|kts?|mph)\b/;   // unit alone is enough: km/h, knots, mph can only be speeds
  RX.valAny = /(?:^|[^\d.])\d{1,3}(?:[.,]\d)?\s*(?:m\/s|km\/h|kmh|km h|kph|nudos|knots?|kn|kts?|mph)\b/;   // the whole "39.7 km/h", cut out before dates and hours are read
  RX.valKw = /\b(rachas?|gusts?|boen|windboen)\b/;
  RX.relDays = /\b(?:en|dentro de|in|within|innerhalb(?: von)?)\s+(\d{1,2}|una|un|a|one|two|dos|tres|three|einer|einem|zwei|drei)\s*(dias?|semanas?|days?|weeks?|tagen?|wochen?|meses?|months?|monaten?)\b|\b(la semana que viene|la proxima semana|next week|nachste woche|el mes que viene|next month)\b/;
  RX.emNeg = /\b(no|nadie|ningun\w*|sin|not|no one|nobody|without|kein\w*|niemand|ohne)\b(\s+\w+){0,2}\s*$/;
  RX.hypo = /\b(que hago si|que hacer si|y si hay|si hay|si alguien|what if|what do i do if|what should i do if|in case of|en caso de|was tun wenn|was mache ich wenn|im fall)\b/;
  // #2 a hazard that is denied or over ("ya no veo rayos", "no lightning", "kein Regen mehr") is not a report
  RX.hazNeg = /\b(no|ya no|not|don'?t|doesn'?t|didn'?t|can'?t|cannot|isn'?t|aren'?t|haven'?t|no more|any more|anymore|kein\w*|nicht( mehr)?|sin|without|never|ni|nada de)\b(\s+\w+){0,2}\s*$/;
  RX.over = /\b(stopped|has stopped|ha parado|paro de|ya paro|se ha ido|se fue|ya paso|ha pasado|ya no|no more|any ?more|aufgehort|vorbei|ist weg|cleared|nicht mehr)\b/;
  // #3 "now" overrides an hour remembered from earlier in the conversation
  RX.goUp = /\b(puedo|podemos|se puede|can i|can we|ok to|kann ich|konnen wir|darf ich|durfen wir)\b.{0,12}\b(subir|subo|subimos|go up|climb|head up|hoch|hinauf|rauf|aufsteigen|hochgehen)\b/;
  RX.nowWord = /\b(now|right now|ahora|ahora mismo|ya mismo|jetzt|sofort|gleich jetzt)\b/;
  RX.rel = /\b(?:en|in|dentro de|within|innerhalb(?: von)?)\s+(?:unos?\s+|unas\s+|about\s+|etwa\s+)?(\d{1,3}|media|una|an|a|half an|einer(?: halben)?|1)\s*(min\w*|h|horas?|hours?|hrs?|stunden?|hora)\b/;
  const MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre|january february march april may june july august september october november december|januar februar marz april mai juni juli august september oktober november dezember".split("|").map((x) => x.split(" "));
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
  function parseRel(t) {
    const m = t.match(RX.rel); if (!m) return null;
    const n = /^\d/.test(m[1]) ? +m[1] : /media|half|halben/.test(m[1]) ? 0.5 : 1, unit = m[2];
    const min = /^(min)/.test(unit) ? n : (n === 0.5 ? 30 : n * 60);
    return min > 0 && min <= 24 * 60 ? Math.round(min) : null;
  }
  function parseDate(t) {   // "el 5 de junio", "June 5", "5. Juni", "5/6"
    let m = t.match(/\b(\d{1,2})(?:st|nd|rd|th)?\.?\s+(?:de\s+|of\s+)?([a-z]+)\b/), d, mo;
    const month = (w) => { for (const L of MONTHS) { const i = L.indexOf(w); if (i >= 0) return i + 1; } return 0; };
    if (m && month(m[2])) { d = +m[1]; mo = month(m[2]); }
    else if ((m = t.match(/\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\b/)) && month(m[1])) { d = +m[2]; mo = month(m[1]); }
    else if ((m = t.match(/\b(\d{1,2})[\/.](\d{1,2})(?:[\/.]\d{2,4})?\b/)) && !/\b\d{1,2}[:.h]\d{2}\b/.test(m[0].replace("/", "x"))) { d = +m[1]; mo = +m[2]; }
    else return null;
    return { d, m: mo, raw: m[0].trim(), ok: d >= 1 && d <= 31 && mo >= 1 && mo <= 12 };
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

  // only the hazard noun, maybe with filler ("rachas", "hay lluvia", "mucho viento", "heavy rain"): could be a report or a question
  const FILL = /\b(hay|mucho|mucha|muchos|muchas|fuerte|fuertes|algo de|un poco de|there|some|strong|heavy|lots of|a lot of|bit of|viel|starker|starke|starken|etwas)\b/g;
  const NOUN = /^(rachas?|viento|lluvia|granizo|hielo|niebla|gusts?|wind|rain|hail|ice|fog|mist|boen|regen|hagel|eis|nebel)$/;
  function bareHazard(t) { const rest = t.replace(FILL, " ").trim().split(/\s+/).filter(Boolean); return rest.length === 1 && NOUN.test(rest[0]); }
  function parse(text, uiLang = "en") {
    const n0 = normalise(text), question = n0.question;
    // the wind value goes first and is cut out of the text: "39.7 km/h" must not be read as the date 39.7 or the time 7 h
    const wv = n0.t.match(RX.valAny), nt = wv ? n0.t.replace(wv[0], " ") : n0.t;
    const relMin = parseRel(nt), date = parseDate(nt);
    // what is left once relative times and dates are out of the way (so "in 2 hours" is not a 2-hour job, "5/6" not 05:06)
    let t = relMin ? nt.replace(RX.rel, " ") : nt;
    if (date) t = t.replace(date.raw, " ");
    const lang = detectLang(t, uiLang);
    const task = (TASKS.find(([, re]) => re.test(t)) || [null])[0];
    const hazard = (HAZ.find(([, re]) => re.test(t)) || [null])[0];
    const day = parseDay(t), hours = parseHours(t), time = parseTime(t);
    const isQuestion = question || RX.qword.test(t);
    const tasks = TASKS.filter(([, re]) => re.test(t)).map(([k]) => k);
    // a wind value: keyword before the number ("viento 14 m/s"), after it ("39.7 km/h de viento") or none at all ("puedo subir con 39.7 km/h")
    let value = null; { const v = n0.t.match(RX.val), b = v ? null : n0.t.match(RX.valBare);
      const num = v ? v[2] : b && b[1], u = v ? v[3] : b && b[2];
      if (num) { const x = +num.replace(",", "."), kw_ = v ? v[1] : (n0.t.match(RX.valKw) || [""])[0];
        const ms = /km/.test(u) || u === "kph" ? x / 3.6 : /nud|kn|kt/.test(u) ? x * 0.5144 : u === "mph" ? x * 0.447 : x;
        value = { variable: /rach|gust|boen/.test(kw_) ? "wind_gust" : "wind_speed", ms: Math.round(ms * 10) / 10, raw: (num + " " + u).replace(/\s+/g, " ") }; } }
    let relDays = null; { const d = n0.t.match(RX.relDays); if (d) { if (d[3]) relDays = { days: /mes|month/.test(d[3]) ? 30 : 7, raw: d[3] };
      else { const NUM = { una: 1, un: 1, a: 1, one: 1, einer: 1, einem: 1, two: 2, dos: 2, zwei: 2, three: 3, tres: 3, drei: 3 }, n = /^\d/.test(d[1]) ? +d[1] : NUM[d[1]] || 1;
        relDays = { days: n * (/sem|week|woch/.test(d[2]) ? 7 : /mes|month|monat/.test(d[2]) ? 30 : 1), raw: d[0].trim() }; } } }
    // #3 an hour or date we could not read must never silently become "now"
    let badTime = null;
    if (!time) { const bt = t.match(/\b(?:a las|a la|at|um|sobre las|hacia las|around|gegen|desde las)\s+\d{1,3}(?:[:.h]\d{1,2})?\b|\b\d{1,2}[:.]\d{2}\b/); if (bt) badTime = bt[0].trim(); }
    // #1 emergency: before anything else (unless it is denied: "no hay heridos", "nobody hurt")
    const em = t.match(RX.emergency);
    const cry = RX.helpCry.test(t) && !RX.helpNot.test(t) && !/\b(to|with|for|con|para|bei|mit) (help|ayuda|hilfe)\b/.test(t) && !RX.emNeg.test(t.replace(/(ayu+da+|help+|hilfe+)\s*$/, ""));
    const emergency = (em && !RX.emNeg.test(t.slice(0, em.index))) || cry ? (RX.hypo.test(t) ? "info" : "alert") : null;
    // #2 a hazard that is denied or already over is not a report
    const hm_ = hazard ? t.match((HAZ.find(([k]) => k === hazard) || [])[1]) : null;
    const hazNeg = !!hm_ && ((!/^ ?(no |can|cannot|keine)/.test(hm_[0]) && RX.hazNeg.test(t.slice(0, hm_.index))) || (hazard !== "fog" && RX.over.test(t)));   // "ya no veo nada" IS fog
    let tool, clarify = null;
    if (emergency) tool = "emergency";
    else if (RX.stillUp.test(t)) tool = "still_up";
    else if (RX.notDown.test(t)) tool = "acknowledge";
    // #2 "ya estoy abajo?" / "creo que ya bajé" are not a confirmation: ask with the button.
    // "estoy abajo pero veo rayos": log the lightning and ask about being down — never close the watch with a hazard in the same breath.
    else if (RX.down.test(t)) {
      if (hazard && !hazNeg) { tool = "report_hazard"; clarify = "down"; }
      else if (question || RX.hedge.test(t)) { tool = "help"; clarify = "down"; }
      else tool = "confirm_down";
    }
    else if (hazard && hazNeg && !task) tool = "conditions_now";
    // #4 a bare hazard word ("rachas", "hay lluvia") could be a report or a question: ask (lightning is always logged)
    else if (hazard && !task && !isQuestion && hazard !== "lightning" && bareHazard(t)) { tool = "help"; clarify = "hazard"; }
    // a hazard said as a statement is a REPORT. When unsure we log it: a false report costs a 2-h NO-GO, a missed one could cost a life.
    else if (hazard && !task && !isQuestion && !RX.future.test(t) && !RX.easing.test(t) && (RX.statement.test(t) || !RX.nowq.test(t))) tool = "report_hazard";
    else if ((RX.ack.test(t) && t.length <= 30 || /\b(understood|roger|copy that|verstanden|entendido|recibido)\b/.test(t) && t.split(" ").length <= 6) && !task) tool = "acknowledge";
    else if (task && RX.week.test(t) && !RX.when.test(t) && /(what can|que trabajos|was konnen)/.test(t)) tool = "week_overview";
    else if (task && (RX.when.test(t) || RX.week.test(t)) && !time) tool = "find_window";
    else if (task) tool = "check_task";
    else if (RX.goUp.test(t) || RX.haveTime.test(t) || RX.ctxTask.test(t) && /\b(puedo|podemos|can i|can we|kann ich|konnen wir|da tiempo|go|ok)\b/.test(t)) tool = "check_task";
    else if (RX.week.test(t)) tool = "week_overview";
    else if (RX.now.test(t) || hazard) tool = "conditions_now";
    else if (RX.when.test(t) && !/calm down/.test(t)) tool = "find_window";
    else tool = "help";
    const extra = { emergency, badTime, relMin, date, now: !time && !relMin && RX.nowWord.test(t), denied: hazNeg && !task ? hazard : null,
      tasks, value, relDays, statement: !isQuestion && !RX.hypo.test(t) && !/\b(y si|what if|und wenn|was wenn|si sube|if)\b/.test(t) };
    if (tool === "emergency") return { tool, task: null, day, time, hours, topic: null, ctxTask: false, hazard: null, lang, clarify: null, norm: t.trim(), ...extra };
    if (tool === "help" && /^ (hi|hello|hey|hola|buenas|buenos dias|hallo|servus|moin|gruezi|good (morning|afternoon|evening)|guten (morgen|tag)|que tal|thanks|thank you|gracias|danke|what can you do|que puedes hacer|was kannst du|who are you|quien eres|wer bist du)\b/.test(t)) return { tool, task: null, day, time, hours, hazard: null, lang, clarify: null, greeting: true, norm: t.trim(), ...extra };
    // safety net: not understood, but it smells like "I'm down" or a hazard → the app asks with one-tap buttons
    if (tool === "help" && !clarify && !RX.notDown.test(t) && /\b(down|unten|abajo|bajad?o|baje|bajamos|boden|ground|suelo|tierra|bottom)\b/.test(t)) clarify = "down";
    else if (tool === "help" && hazard) clarify = "hazard";
    // signs of a coming storm are not a limit, but worth asking about
    else if (tool === "help" && /\b(nube\w*|nublad\w*|cloud\w*|wolke\w*|bewolk\w*|cumulonimbus|cielo (negro|oscuro|feo)|se (esta )?(poniendo|pone) (feo|negro|oscuro)|dark (sky|clouds)|getting (ugly|nasty|dark)|dunkel\w*|zieht zu|schwarz)\b/.test(t)) clarify = "signs";
    const topic = (RX.topic.find(([, re]) => re.test(t)) || [null])[0];
    const ctx = !task && (RX.ctxTask.test(t) || RX.haveTime.test(t) || RX.goUp.test(t));
    return { tool, task, day, time, hours, topic, ctxTask: ctx, hazard: tool === "report_hazard" || (tool === "conditions_now" && !hazNeg) || clarify === "hazard" ? hazard : null, lang, clarify, norm: t.trim(), ...extra };
  }

  return { parse, normalise, detectLang, WD };
});

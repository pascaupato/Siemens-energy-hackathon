"""Working hours are never a cause (a worker assumes them). On the 12 official packs, every start from the scenario's now
in 10-min steps over 30 h:
  - hours-only cases (DELAY, nothing but the working hours stops it now): the verdict card has no reason, no
    work-hours row, and the card, the verdict text (agent.js describe), the template and the cards HTML in EN/ES/DE
    contain no "working hours" / "jornada" / "horario laboral" / "Arbeitszeit", but do contain the next safe window
  - mixed cases (a weather limit breaks AND the window leaves working hours): only the weather cause is named
  - the cause guard drops a model sentence that names working hours
Run: python3 tests/test_no_hours_cause.py"""
import json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
from ai import agent, cards as C, cause, tools as T
from core.sites import Sites

ok = 0
HOURS = re.compile(r"working hours|work hours|jornada|horario laboral|arbeitszeit|work_hours", re.I)
NEXT = {"en": "Next safe window", "es": "Próxima ventana segura", "de": "Nächstes sicheres Fenster"}
NEXT_T = {"en": "next safe window", "es": "próxima ventana segura", "de": "nächstes sicheres Fenster"}


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


idx = json.load(open(os.path.join(ROOT, "app", "packs", "index.json")))["scenarios"]
sites = Sites()
cases, only, mixed = [], 0, 0
for sc in idx:
    role = "manager" if sc["role"] == "manager" else "tech"
    ctx = T.Context(sites, sc["site"].lower(), sites.now(sc["now"]), role)
    k0 = T.step_index(sc["now"])
    for k in range(k0, k0 + 30 * 6, 2):
        start = T.step_time(k).isoformat()
        cards = C.job_cards(sc["task"], start, ctx)
        v = cards[0]
        if v["status"] not in ("DELAY", "NO_GO"):
            continue
        rows = next((c["rows"] for c in cards if c["type"] == "window"), [])
        check(not any(r["variable"] == "work_hours" and not r["ok"] for r in rows), "no failing work-hours row")
        check(not v["reason"] or v["reason"]["variable"] != "work_hours", "the reason is never working hours")
        check("work_hours" not in (v["blocking"] or []), "working hours never block")
        hours_out = any(r["variable"] == "work_hours" for r in rows) is False   # the row was dropped: the window leaves the hours
        kind = None
        if v["status"] == "DELAY" and not v["reason"]:
            kind, only = "only", only + 1
        elif v["reason"] and hours_out:
            kind, mixed = "mixed", mixed + 1
        if not kind:
            continue
        for lang in ("en", "es", "de"):
            t = cause.template(cards, lang)
            check(not HOURS.search(t), f"template names working hours: {t}")
            if kind == "only":
                check(NEXT_T[lang].lower() in t.lower(), f"template gives the next window: {t}")
            else:
                check(cause.NAMES[lang][v["reason"]["variable"]] in t, f"template names the weather cause: {t}")
        if len(cases) < 400 or kind == "mixed":
            cases.append({"pack": sc["id"], "task": sc["task"], "start": start, "now": sc["now"], "kind": kind,
                          "cards": cards, "status": v["status"], "cause": v["reason"] and v["reason"]["variable"]})
check(only > 0 and mixed > 0, f"both kinds occur: {only} hours-only, {mixed} mixed")

# the guard: a sentence naming working hours is dropped, whatever the language
some = next(c["cards"] for c in cases if c["kind"] == "only")
for s in ("DELAY: outside working hours.", "ESPERAR: fuera de la jornada laboral.", "WARTEN: außerhalb der Arbeitszeit.",
          "Wait: work_hours fails."):
    check("work_hours" in cause.named(s) and "work_hours" not in cause.allowed(some), f"guard catches: {s}")
    text, g = agent.card_guard(s, some, [], "en")
    check(not HOURS.search(text) and g, f"guarded out: {s} -> {text} ({g})")
check("working hours" not in cause.hint(some).replace("never mention working hours", ""), "the prompt never asks to name them")

JS = r"""
const fs = require('fs'), C = require('./app/cards.js'), A = require('./app/agent.js'), E = require('./app/engine.js');
const cases = JSON.parse(fs.readFileSync(0, 'utf8')), HOURS = /working hours|work hours|jornada|horario laboral|arbeitszeit|work_hours/i;
const NEXT = { en: "Next safe window", es: "Próxima ventana segura", de: "Nächstes sicheres Fenster" };
const packs = {}, bad = []; let n = 0;
for (const c of cases) {
  const pk = packs[c.pack] || (packs[c.pack] = JSON.parse(fs.readFileSync('app/packs/' + c.pack + '.json', 'utf8')));
  for (const lang of ["en", "es", "de"]) {
    const h = C.html(c.cards, lang).replace(/<[^>]+>/g, "");
    if (HOURS.test(h)) bad.push(["html", c.pack, c.start, lang, h.slice(0, 160)]);
    if (c.kind === "only" && !h.includes(NEXT[lang])) bad.push(["html-next", c.pack, c.start, lang, h.slice(0, 160)]);
    const ag = A.create(pk, { lang }), task = pk.tasks[c.task], st = Date.parse(c.start);
    const r = E.assess(pk, task, st, { planHours: task.min_hours, horizonH: c.status === "NO_GO" || pk.scenario.role !== "manager" ? 24 : 120 });
    const d = ag.describe(r, task, Date.parse(c.now), st, true);
    if (HOURS.test(d.text)) bad.push(["describe", c.pack, c.start, lang, d.text.slice(0, 200)]);
    n += 2;
  }
}
console.log(JSON.stringify({ n, bad: bad.slice(0, 6), nbad: bad.length }));
"""
r = subprocess.run(["node", "-e", JS], input=json.dumps(cases), capture_output=True, text=True, cwd=ROOT)
out = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {"err": r.stderr[-800:]}
check(out.get("nbad") == 0, f"phone: cards HTML + verdict text without working hours: {out}")
print(f"no work-hours cause: {ok} checks · {only} hours-only + {mixed} mixed cases on 12 packs · cards, template, guard, "
      f"cards HTML and verdict text EN/ES/DE ({out.get('n')})")

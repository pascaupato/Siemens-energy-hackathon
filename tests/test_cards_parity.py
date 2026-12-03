"""Server cards (ai/cards.py, from the checker) == phone cards (app/cards.js, from the pack) on the 12 official packs,
and the server's cards are byte-identical when built twice. Run: python3 tests/test_cards_parity.py

This is what makes the answer look the same online (server model) and offline (rules on the phone)."""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["FSA_OFFLINE"] = "1"
from ai import cards as C, tools as T
from core.sites import Sites

idx = json.load(open(os.path.join(ROOT, "app", "packs", "index.json")))
scen = idx.get("scenarios", idx) if isinstance(idx, dict) else idx
sites = Sites()
cases, ok = [], 0


def check(cond, what):
    global ok
    assert cond, what
    ok += 1


def same(a, b, path=""):
    """Equal as JSON values (11 == 11.0), with the path of the first difference."""
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return f"{path}: keys {sorted(set(a) ^ set(b))}"
        for k in a:
            d = same(a[k], b[k], f"{path}.{k}")
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{path}: len {len(a)} != {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = same(x, y, f"{path}[{i}]")
            if d:
                return d
        return None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return None if abs(a - b) < 1e-6 else f"{path}: {a} != {b}"
    return None if a == b else f"{path}: {a!r} != {b!r}"


py = {}
for sc in scen:
    role = "manager" if sc["role"] == "manager" else "tech"
    ctx = T.Context(sites, sc["site"].lower(), sites.now(sc["now"]), role)
    now_ms = None
    for h in (-2, 0, 1, 2.5, 4, 15, 26, 200):         # starts: before now, now, later today, tomorrow, past the data
        k = T.step_index(sc["now"]) + int(h * 6)
        start = T.step_time(k).isoformat()
        cards = C.job_cards(sc["task"], start, ctx)
        again = C.job_cards(sc["task"], start, ctx)
        check(json.dumps(cards, sort_keys=True) == json.dumps(again, sort_keys=True), "server cards byte-identical on repeat")
        key = f"{sc['id']}@{h}"
        py[key] = cards
        cases.append({"key": key, "pack": sc["id"], "task": sc["task"], "start": start, "now": sc["now"],
                      "horizonH": ctx.horizon_h})

wcases = []
for sc in scen:
    ctx = T.Context(sites, sc["site"].lower(), sites.now(sc["now"]), "tech")
    for h, step in ((0, "1h"), (3, "10m"), (-3, "1h"), (40, "1h")):
        frm = T.step_time(T.step_index(sc["now"]) + int(h * 6)).isoformat()
        out = T.weather({"from": frm, "step": step}, ctx)
        tr = [{"name": "weather", "input": {}, "output": out}]
        a1, a2 = C.build(tr, ctx), C.build(tr, ctx)
        check(json.dumps(a1, sort_keys=True) == json.dumps(a2, sort_keys=True), "weather cards byte-identical")
        key = f"W{sc['id']}@{h}{step}"
        py[key] = a1
        wcases.append({"key": key, "pack": sc["id"], "from": frm, "now": sc["now"], "step": step})

js = json.loads(subprocess.run(["node", "-e", """
const C = require('./app/cards.js'); const cases = JSON.parse(require('fs').readFileSync(0, 'utf8')); const out = {};
for (const c of cases) { const p = require('./app/packs/' + c.pack + '.json');
  out[c.key] = c.task ? C.job(p, c.task, Date.parse(c.start), { now: Date.parse(c.now), horizonH: c.horizonH })
                      : [C.weather(p, Date.parse(c.from), { now: Date.parse(c.now), step: c.step })]; }
process.stdout.write(JSON.stringify(out));"""], input=json.dumps(cases + wcases), capture_output=True, text=True, cwd=ROOT, check=True).stdout)

kinds = {}
for key, cards in py.items():
    d = same(cards, js[key])
    check(d is None, f"{key}: server and phone cards differ at {d}")
    for c in cards:
        kinds[c["type"]] = kinds.get(c["type"], 0) + 1
        if c["type"] == "verdict":
            kinds[c["status"]] = kinds.get(c["status"], 0) + 1
check(all(kinds.get(k) for k in ("GO", "DELAY", "NO_GO", "options", "no_data")), f"cases cover GO, DELAY, NO-GO and options: {kinds}")
print(f"cards parity: {len(py)} cases on 12 packs, server == phone, repeat byte-identical ({ok} checks) · "
      + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())))

"""
Cause guard and fixed sentences for the text that goes with the cards (3 Dec: a 7B model said "wind" when the card
said rain). The model may name a weather variable only if the cards name it as the cause:

  allowed(cards)       the verdict card's reason / blocking variables and the window rows with ok: false, for DELAY
                       and NO-GO verdicts; every variable of a weather or limits card (the user asked about them).
                       A GO or NO_DATA verdict allows none: nothing may be named as a problem.
  named(text)          the variables a sentence names, from EN/ES/DE words (accents ignored; "wind gusts",
                       "rachas de viento" and "Windböen" are gusts, not wind)
  template(cards, lang)   one fixed sentence per verdict and language from the card fields, when every model sentence
                       was dropped ("DELAY: gusts over the limit. Earliest start 08:30 UTC.")

Variables with no data in this app (visibility, fog...) are never allowed.
"""
from __future__ import annotations

import re
import unicodedata

WORDS = {   # normalised (lower case, no accents); phrases first where they contain another variable's word
    "wind_gust": ["wind gust", "wind gusts", "gust", "gusts", "gusty", "gusting", "racha", "rachas", "rachas de viento",
                  "rafaga", "rafagas", "rafagas de viento", "boe", "boen", "windboe", "windboen", "windstoss", "windstosse"],
    "wind_speed": ["wind", "winds", "windy", "wind speed", "viento", "vientos", "velocidad del viento",
                   "windgeschwindigkeit", "windstarke"],
    "lightning": ["lightning", "thunder", "thunderstorm", "thunderstorms", "storm", "storms", "rayo", "rayos", "tormenta",
                  "tormentas", "relampago", "relampagos", "blitz", "blitze", "blitzrisiko", "gewitter"],
    "precipitation": ["rain", "rains", "raining", "rainfall", "precipitation", "showers", "lluvia", "lluvias", "llueve",
                      "llover", "precipitacion", "precipitaciones", "regen", "niederschlag", "niederschlage"],
    "blade_ice": ["ice", "icing", "iced", "hielo", "engelamiento", "eis", "vereisung", "blatteis"],
    "temperature": ["temperature", "temperatures", "cold", "heat", "frost", "freezing", "temperatura", "temperaturas",
                    "frio", "calor", "helada", "temperatur", "kalte", "hitze"],
    "humidity": ["humidity", "humid", "humedad", "feuchte", "feuchtigkeit", "luftfeuchtigkeit", "luftfeuchte"],
    # working hours are never a cause (a worker assumes them): a sentence that names them is dropped
    "work_hours": ["work_hours", "working hours", "work hours", "working day", "workday", "jornada", "jornada laboral", "horario laboral",
                   "fuera de jornada", "fuera del horario", "arbeitszeit", "arbeitszeiten", "dienstzeit", "feierabend"],
    "_other": ["visibility", "fog", "mist", "snow", "visibilidad", "niebla", "nieve", "sicht", "nebel", "schnee"],
}
NAMES = {
    "en": {"wind_speed": "wind", "wind_gust": "gusts", "lightning": "lightning risk", "precipitation": "rain",
           "blade_ice": "blade ice", "temperature": "temperature", "humidity": "humidity", "work_hours": "working hours"},
    "es": {"wind_speed": "el viento", "wind_gust": "las rachas", "lightning": "el riesgo de rayos", "precipitation": "la lluvia",
           "blade_ice": "el hielo en pala", "temperature": "la temperatura", "humidity": "la humedad", "work_hours": "el horario laboral"},
    "de": {"wind_speed": "Wind", "wind_gust": "Böen", "lightning": "Blitzrisiko", "precipitation": "Regen",
           "blade_ice": "Blatteis", "temperature": "Temperatur", "humidity": "Feuchte", "work_hours": "Arbeitszeit"},
}
TEMPLATES = {
    "en": {"GO": "GO: all limits hold for the whole window, {start}–{end} UTC.",
           "DELAY": "DELAY: {cause} over the limit. Earliest start {earliest} UTC.",
           "DELAY_next": "DELAY: next safe window {day} {start}–{end} UTC (start by {by} UTC).",
           "NO_GO_none": "NO-GO: no safe window in the horizon.",
           "NO_GO": "NO-GO: {cause} over the limit in every window of the horizon.",
           "NO_DATA": "NO DATA: there is no forecast for that time."},
    "es": {"GO": "GO: se cumplen todos los límites en toda la ventana, {start}–{end} UTC.",
           "DELAY": "ESPERAR: {cause} por encima del límite. Primer inicio a las {earliest} UTC.",
           "DELAY_next": "ESPERAR: próxima ventana segura {day} {start}–{end} UTC (empezar antes de las {by} UTC).",
           "NO_GO_none": "NO-GO: ninguna ventana segura en el horizonte.",
           "NO_GO": "NO-GO: {cause} por encima del límite en todas las ventanas del horizonte.",
           "NO_DATA": "SIN DATOS: no hay previsión para ese momento."},
    "de": {"GO": "GO: alle Grenzwerte gelten im ganzen Fenster, {start}–{end} UTC.",
           "DELAY": "WARTEN: {cause} über dem Grenzwert. Frühester Beginn {earliest} UTC.",
           "DELAY_next": "WARTEN: nächstes sicheres Fenster {day} {start}–{end} UTC (Beginn spätestens {by} UTC).",
           "NO_GO_none": "NO-GO: kein sicheres Fenster im Horizont.",
           "NO_GO": "NO-GO: {cause} über dem Grenzwert in jedem Fenster des Horizonts.",
           "NO_DATA": "KEINE DATEN: für diese Zeit gibt es keine Vorhersage."},
}

_PAT = {v: re.compile(r"(?<![a-z])(" + "|".join(re.escape(w) for w in sorted(ws, key=len, reverse=True)) + r")(?![a-z])")
        for v, ws in WORDS.items()}


def norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c)).replace("ß", "ss")


def named(text: str) -> set[str]:
    """Weather variables a sentence names. Gust phrases are taken out first, so "wind gusts" is not also "wind"."""
    t = norm(text)
    out = set()
    for v in WORDS:                                   # dict order: wind_gust before wind_speed
        if _PAT[v].search(t):
            out.add(v)
            t = _PAT[v].sub(" ", t)
    return out


def cause_of(card: dict) -> str | None:
    """The one variable a verdict card gives as the cause: its reason, else the first blocking variable."""
    if card.get("reason"):
        return card["reason"]["variable"]
    return (card.get("blocking") or [None])[0]


def allowed(cards: list) -> set[str]:
    out = set()
    for c in cards:
        if c["type"] == "verdict" and c["status"] in ("DELAY", "NO_GO"):
            if cause_of(c):
                out.add(cause_of(c))
            out |= set(c.get("blocking") or [])
        elif c["type"] == "window":
            v = next((x for x in cards if x["type"] == "verdict" and x["job"] == c["job"]), None)
            if v and v["status"] in ("DELAY", "NO_GO"):
                out |= {r["variable"] for r in c["rows"] if not r["ok"]}
        elif c["type"] == "weather":
            out |= {x["variable"] for x in c["variables"]}
        elif c["type"] == "limits":
            out |= {x["variable"] for x in c["conditions"]}
    return out - {"work_hours"}


def hint(cards: list) -> str:
    """For the prompt: what the text may name as the cause. Working hours are never one."""
    out = []
    for c in cards:
        if c["type"] == "verdict":
            if c["status"] == "DELAY" and not cause_of(c):
                out.append(f"{c['job']}: DELAY. Give the next safe window from the options card. Name no cause and "
                           "never mention working hours.")
            elif c["status"] in ("DELAY", "NO_GO") and cause_of(c):
                out.append(f"{c['job']}: {c['status']}, the cause is {cause_of(c)}. Name no other weather variable.")
            elif c["status"] == "GO":
                out.append(f"{c['job']}: GO. Do not name any weather variable as a problem.")
            else:
                out.append(f"{c['job']}: {c['status']}. Do not name any weather variable.")
    return " ".join(out)


def template(cards: list, lang: str | None) -> str | None:
    """One fixed sentence for the first verdict card (or a no_data card), built only from card fields."""
    T, N = TEMPLATES.get(lang or "en", TEMPLATES["en"]), NAMES.get(lang or "en", NAMES["en"])
    hm = lambda s: s[11:16] if s else "?"
    for c in cards:
        if c["type"] == "verdict":
            st, cause = c["status"], cause_of(c)
            if st == "DELAY" and not cause:            # only working hours stop it now: the next safe window, no cause
                o = next((x["options"][0] for x in cards if x["type"] == "options" and x["job"] == c["job"] and x["options"]), None)
                if o:
                    by = _shift(o["until"], -(_ms(o["end"]) - _ms(o["start"])))
                    return T["DELAY_next"].format(day=o["start"][8:10] + "/" + o["start"][5:7], start=hm(o["start"]),
                                                  end=hm(o["until"]), by=hm(by))
            if st == "NO_GO" and not cause:
                return T["NO_GO_none"]
            s = T.get(st, T["NO_DATA"]).format(cause=N.get(cause or "", "–"), earliest=hm(c.get("earliest_start")),
                                               start=hm(c.get("start")), end=hm(c.get("end")))
            return s[0].upper() + s[1:]
        if c["type"] == "no_data":
            return T["NO_DATA"]
    return None


def _ms(s: str) -> int:
    import datetime as dt
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


def _shift(s: str, d_ms: int) -> str:
    import datetime as dt
    return dt.datetime.fromtimestamp((_ms(s) + d_ms) / 1000, dt.timezone.utc).isoformat()


BAD_WORDS = re.compile(r"(?<![a-z])(vereda|veredas)(?![a-z])")   # known mistranslations: the sentence is dropped
_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}[T ](\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?(\s*UTC)?")
VERDICT_WORDS = {"NO_GO": "NO-GO", "NO_DATA": "NO DATA"}


def tidy(sentence: str, cards: list, lang: str | None) -> str:
    """Fixed formats in the model's words: ISO times -> "HH:MM UTC", internal ids (work_hours, job ids, NO_GO) ->
    plain words in the answer's language. Changes wording only, never a number."""
    N = NAMES.get(lang or "en", NAMES["en"])
    s = _ISO.sub(lambda m: m.group(1) + " UTC", sentence)
    for v in ("wind_speed", "wind_gust", "precipitation", "blade_ice", "lightning", "temperature", "humidity"):
        s = re.sub(r"\b" + v + r"\b", N[v], s)
    for c in cards:
        if "_" in (c.get("job") or "") and isinstance(c.get("name"), dict):   # snake_case ids only, not "crane"
            s = re.sub(r"\b" + re.escape(c["job"]) + r"\b", c["name"].get(lang or "en") or c["name"]["en"], s)
    for k, v in VERDICT_WORDS.items():
        s = s.replace(k, v)
    return re.sub(r"UTC\s+UTC", "UTC", s)


# ---- limit claims: "gusts are over the limit" must match the data (a 7B model said so when gusts were 5.5 of 12)
EXCEED = re.compile(r"(supera|superan|superar|superaran|superara|sobrepasa|sobrepasan|por encima del limite|fuera del limite|exceed|exceeds|"
                    r"exceeding|above the limit|over the limit|beyond the limit|too high|too strong|demasiado alt|demasiado fuert|"
                    r"uber dem grenzwert|uber der grenze|uberschreit|zu hoch|zu stark)")
WITHIN = re.compile(r"(dentro del limite|dentro de los limites|por debajo del limite|lejos del limite|within the limit|"
                    r"within limits|below the limit|under the limit|far from the limit|innerhalb des grenzwert|innerhalb der grenze|"
                    r"unter dem grenzwert|unter der grenze|weit unter)")


def limit_facts(cards: list, conds: list | None = None) -> dict:
    """{variable: True (within every limit) | False (breaks one)}: from the window rows of a job card, and for a
    weather card from the values against `conds` (the job the worker asked about)."""
    from ai.report import OPS
    out = {}
    for c in cards:
        if c["type"] == "window":
            for r in c["rows"]:
                if r["variable"] != "work_hours":
                    out[r["variable"]] = out.get(r["variable"], True) and bool(r["ok"])
        elif c["type"] == "weather" and conds:
            for i, v in enumerate(c["variables"]):
                rules = [x for x in conds if x["variable"] == v["variable"]]
                vals = [row["values"][i] for row in c["rows"] if row["values"][i] is not None]
                if rules and vals:
                    out[v["variable"]] = all(OPS[r["op"]](x, r["limit"]) for r in rules for x in vals)
    return out


CLAUSE = re.compile(r",|;|:|\bpero\b|\bbut\b|\baber\b|\bsin embargo\b|\bhowever\b|\bjedoch\b|\by\b|\band\b|\bund\b")
FUTURE = re.compile(r"(proxim|later|next hours|luego|despues|mas tarde|spater|nachste)")


def claim_wrong(sentence: str, facts: dict) -> bool:
    """A sentence that says a variable breaks (or keeps) its limit when the data says the opposite, clause by
    clause ("gusts are within the limit, but the next hours will exceed it" is wrong when every row is within)."""
    if not facts:
        return False
    return any(_clause_wrong(c, facts) for c in CLAUSE.split(norm(sentence)) if c.strip())


def _clause_wrong(t: str, facts: dict) -> bool:
    over = bool(EXCEED.search(t) or re.search(r"(umbral|threshold|schwelle)", t) and re.search(r"(super|exceed|pass|uber)", t))
    under = bool(WITHIN.search(t))
    if not over and not under:
        return False
    vs = [v for v in named(t) if v in facts] or list(facts)
    if over and not under and all(facts[v] for v in vs):
        return True
    if under and not over and not all(facts[v] for v in vs):
        return True
    return False


WAIT = re.compile(r"(esperar|espera hasta|espere|no puedes trabajar|no trabajes|no deberias trabajar|wait until|you should wait|"
                  r"can ?not work|can't work|don't work|do not work|stay home|quedate en casa|warten|nicht arbeiten)")
GO_ON = re.compile(r"(puedes trabajar|puedes ir a trabajar|puedes empezar|you can work|you can go|you can start|"
                   r"kannst arbeiten|kannst beginnen|kannst los)")


def advice_wrong(sentence: str, facts: dict, has_verdict: bool) -> bool:
    """Without a verdict card (a weather answer) the advice must follow the data: no "wait" when every value is
    within its limit, no "you can work" when one breaks it. With a verdict card the verdict guard decides."""
    if has_verdict or not facts:
        return False
    t = norm(sentence)
    ok = all(facts.values())
    return bool((ok and WAIT.search(t)) or (not ok and GO_ON.search(t)))

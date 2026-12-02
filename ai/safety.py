"""
Safety phrases that never reach a model. Checked on the last user message before the agent loop runs.

  emergency  a fall, an injury, a fire, a plea for help        -> fixed text: call 112, press EMERGENCY in the app
  down       anything about being down / still up / going down -> fixed text: only the "I'm down" button closes a job

The patterns are NOT copied: they are read from app/rules.js (the phone's rule-based parser), so the phone and the
server always recognise the same phrases. Text is normalised like rules.js does (lower case, no accents, ß→ss,
punctuation removed); rules.js's spelling repair and filler removal are not ported, so the server can only be
stricter in what reaches the model when the phrase is written cleanly. Pure functions, no I/O after import.
"""
from __future__ import annotations

import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_JS = os.path.join(ROOT, "app", "rules.js")
NAMES = ("emergency", "helpCry", "helpNot", "emNeg", "hypo", "down", "notDown", "stillUp")


def _load(path: str = RULES_JS) -> dict[str, re.Pattern]:
    """Read `RX.name = /.../;` and `name: /.../,` regex literals from rules.js."""
    src = open(path, encoding="utf-8").read()
    out = {}
    for n in NAMES:
        m = re.search(r"^\s*(?:RX\.)?" + n + r"\s*[:=]\s*/(.+)/[a-z]*\s*[,;]\s*$", src, re.M)
        if not m:
            raise RuntimeError(f"safety: pattern {n!r} not found in {path}")
        out[n] = re.compile(m.group(1))
    return out


RX = _load()

TEXT = {
    "emergency": {
        "en": "🚨 If this is an emergency: call 112 now and tell your site manager. Press EMERGENCY in the app so ground "
              "control is alerted. Say where you are (turbine, height) and what happened. If you are hurt, do not move.",
        "es": "🚨 Si es una emergencia: llama al 112 ahora y avisa a tu jefe de parque. Pulsa EMERGENCIA en la app para "
              "avisar a tierra. Di dónde estás (aerogenerador, altura) y qué ha pasado. Si estás herido, no te muevas.",
        "de": "🚨 Bei einem Notfall: Ruf jetzt 112 an und informiere die Parkleitung. Drück NOTFALL in der App, damit die "
              "Leitstelle alarmiert wird. Sag, wo du bist (Anlage, Höhe) und was passiert ist. Bist du verletzt, beweg dich nicht.",
    },
    "down": {
        "en": "Only you can confirm that: press “I'm down” in the app when you are on the ground. The assistant cannot close a job.",
        "es": "Eso solo lo confirmas tú: pulsa «Estoy abajo» en la app cuando estés en el suelo. El asistente no puede cerrar un trabajo.",
        "de": "Das bestätigst nur du: Drück „Ich bin unten“ in der App, wenn du am Boden bist. Der Assistent kann keinen Auftrag schließen.",
    },
}
LANG_HINTS = {"es": re.compile(r"\b(estoy|estamos|ayuda|me|he|que|el|la|los|abajo|bajando|todavia|aun|caido|herid\w*|socorro|emergencia)\b"),
              "de": re.compile(r"\b(ich|bin|wir|sind|noch|unten|hilfe|nicht|der|die|das|notfall|verletzt\w*)\b")}


def normalise(text: str) -> str:
    t = str(text).lower().replace("ß", "ss")
    t = "".join(c for c in unicodedata.normalize("NFD", t) if not unicodedata.combining(c))
    t = re.sub(r"[’`´]", "'", t)
    t = re.sub(r"[¿¡!,;\"“”„«»()?]", " ", t)
    t = re.sub(r"\.(?!\d)", " ", t).replace("-", " ")
    return " " + " ".join(t.split()) + " "


def lang_of(t: str) -> str:
    scores = {k: len(rx.findall(t)) for k, rx in LANG_HINTS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "en"


def classify(text: str) -> str | None:
    """'emergency' | 'down' | None, for one user message. Same order as rules.js: emergency first."""
    t = normalise(text)
    em = RX["emergency"].search(t)
    body = re.sub(r"(ayu+da+|help+|hilfe+)\s*$", "", t)
    cry = (RX["helpCry"].search(t) and not RX["helpNot"].search(t)
           and not re.search(r"\b(to|with|for|con|para|bei|mit) (help|ayuda|hilfe)\b", t) and not RX["emNeg"].search(body))
    if (em and not RX["emNeg"].search(t[:em.start()])) or cry:      # "what if someone falls?" too: same fixed text
        return "emergency"
    if RX["down"].search(t) or RX["notDown"].search(t) or RX["stillUp"].search(t):
        return "down"
    return None


def route(text: str) -> dict | None:
    """None = let the model answer. Otherwise {'guard': kind, 'text': fixed answer, 'lang': ...}."""
    kind = classify(text)
    if not kind:
        return None
    lang = lang_of(normalise(text))
    return {"guard": kind, "text": TEXT[kind][lang], "lang": lang}

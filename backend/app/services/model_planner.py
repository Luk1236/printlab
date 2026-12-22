"""Aus einer Beschreibung wird ein Bauplan für die Modell-Werkstatt.

Klare Wünsche („M8 Schraube 30 mm“) erkennen feste Regeln, sofort und ohne KI. Für alles andere schreibt das lokale
Sprachmodell eine Bauliste als JSON. Sie enthält nur Daten und wird von ``model_maker`` geprüft; Code vom Modell wird
nie ausgeführt.
"""

from __future__ import annotations

import json
import re
from typing import Any

from backend.app.services import model_maker

_NUMBER = r"\d+(?:[.,]\d+)?"
_METRIC = re.compile(r"\bm\s?(\d{1,2})(?!\d)")
_TIMES = re.compile(
    rf"({_NUMBER})\s*(?:mm|cm)?\s*(?:x|×|\*|mal|by)\s*({_NUMBER})(?:\s*(?:mm|cm)?\s*(?:x|×|\*|mal|by)\s*({_NUMBER}))?"
)
_LENGTH = re.compile(rf"({_NUMBER})\s*(mm|cm)?\b")
_QUOTED = re.compile(r"[\"„“”»«']([^\"„“”»«']{1,40})[\"„“”»«']")

# Reihenfolge zählt: „Unterlegscheibe“ und „Mutter“ vor „Schraube“ („Mutter für eine M8 Schraube“).
_KINDS: list[tuple[str, str]] = [
    ("washer", r"unterleg\w*|beilagscheiben?|washers?"),
    ("nut", r"(?:sechskant)?muttern?|(?:hex )?nuts?"),
    ("bolt", r"(?:sechskant)?schrauben?|(?:hex )?bolts?|screws?"),
    ("spacer", r"abstandshalter|distanzh[üu]lsen?|abstandsh[üu]lsen?|spacers?|standoffs?"),
    ("sign", r"\w*schild(?:er)?|schl[üu]sselanh[äa]nger|name ?tags?|signs?|key ?(?:chain|ring)s?"),
    ("bracket", r"winkel(?:halter)?|l-winkel|(?:angle |l-)?brackets?"),
    ("hook", r"(?:wand)?haken|(?:wall )?hooks?"),
    ("box", r"box(?:en)?|kisten?|schachteln?|dosen?|boxes"),
]
# Wörter ohne eigene Aussage. Bleibt danach etwas übrig, war mehr gewünscht, als die Regeln können.
_FILLER = re.compile(
    r"\b(?:ein|eine|einen|einer|eines|der|die|das|den|mit|ohne|und|für|fuer|von|bitte|mach|mache|erstelle|baue|bau|mir"
    r"|ich|brauche|will|möchte|hätte|gerne?|lang|lange|länge|langer|hoch|hohe|höhe|breit|breite|tief|tiefe|innen"
    r"|außen|gro(?:ß|ss)|große|deckel|loch|text|aufschrift|namen?|steht|drauf|mm|cm|x|mal"
    r"|a|an|the|with|without|and|for|of|please|make|create|build|me|i|need|want|long|length|high|height|wide|width|deep"
    r"|depth|inside|inner|outer|lid|hole|that|says|saying|by|gewinde|metrisch|metric|thread|passend|matching)\b"
)
_NO_LID = re.compile(r"\b(?:ohne|without|no)\s+(?:deckel|lid)\b")
_NO_HOLE = re.compile(r"\b(?:ohne|without|no)\s+(?:loch|hole)\b")


def _value(raw: str, unit: str | None = None) -> float:
    return float(raw.replace(",", ".")) * (10 if unit == "cm" else 1)


def plan_by_rules(text: str) -> tuple[dict[str, Any], bool] | None:
    """``(Plan, vollständig)`` oder ``None``. Unvollständig heißt: Die Regeln haben nicht alles verstanden."""
    quoted = _QUOTED.search(text)
    rest = _QUOTED.sub(" ", text).lower()
    kind = next(((g, m) for g, rx in _KINDS if (m := re.search(rf"\b(?:{rx})\b", rest))), None)
    if kind is None:
        return None
    generator, match = kind
    rest = rest[: match.start()] + " " + rest[match.end() :]
    params: dict[str, Any] = {}

    if generator in ("bolt", "nut", "washer"):
        size = _METRIC.search(rest)
        if size:
            if f"M{int(size[1])}" not in model_maker.METRIC:
                return None
            params["size"] = f"M{int(size[1])}"
            rest = _METRIC.sub(" ", rest, count=1)
        else:
            return None
        # „Mutter für M8 Schraube“: das zweite Bauteil nennt nur, wozu es passt.
        rest = re.sub(r"\b(?:schrauben?|muttern?|bolts?|screws?|nuts?)\b", " ", rest)
        length = _LENGTH.search(rest)
        if generator == "bolt" and length:
            params["length"] = _value(length[1], length[2])
            rest = rest[: length.start()] + " " + rest[length.end() :]
    elif generator == "sign":
        if not quoted:
            return None
        params["text"] = " ".join(quoted[1].split())
        params["hole"] = not _NO_HOLE.search(rest)
    elif generator == "box":
        size = _TIMES.search(rest)
        if not size or not size[3]:
            return None
        scale = "cm" if re.search(r"\d\s*cm\b", rest) else None
        params = {k: _value(size[i], scale) for i, k in enumerate(("width", "depth", "height"), 1)}
        params["lid"] = bool(re.search(r"\b(?:deckel|lid)\b", rest)) and not _NO_LID.search(rest)
        rest = _TIMES.sub(" ", rest, count=1)
    elif quoted:
        return None

    try:
        clean = model_maker.clean_params(generator, params)
    except model_maker.ModelMakerError:
        return None
    left = re.sub(r"[^\w]+", " ", _FILLER.sub(" ", rest)).strip()
    return {"generator": generator, "params": clean}, not left


_PROMPT = """Du bist CAD-Konstrukteur für den 3D-Druck. Antworte NUR mit einem JSON-Objekt, ohne Erklärung.
Alle Maße in Millimeter. Z zeigt nach oben, die Druckplatte ist z=0.
Format: {"name": "kurzer Name", "parts": [ ... ]}
Jedes Teil: {"op": "add" oder "cut", "shape": ..., Maße, "pos": [x, y, z], "rot": [x, y, z]}
Formen und Maße:
- "box": "x", "y", "z" (Breite, Tiefe, Höhe)
- "cylinder": "d", "h"
- "cone": "d" (unten), "d_top" (oben), "h"
- "sphere": "d"
- "hex": "s" (Schlüsselweite), "h"
- "text": "text", "size" (Buchstabenhöhe), "h" (Dicke)
pos ist die Mitte in x und y und die UNTERKANTE in z. rot dreht in Grad um den Punkt [0,0,0] der Form, bevor verschoben wird.
Regeln:
- "add" gibt Material dazu, "cut" nimmt es weg (Löcher, Aussparungen).
- Teile, die zusammengehören, müssen sich mindestens 0.5 mm überlappen.
- Durchgangslöcher: "cut" 1 mm tiefer anfangen und oben 1 mm überstehen lassen.
- Wände mindestens 1.6 mm dick. Eine flache Seite liegt auf z=0. Höchstens 25 Teile."""

_EXAMPLE_ASK = "Becher für Stifte, 80 mm breit und 100 hoch"
_EXAMPLE = {
    "name": "Stiftebecher",
    "parts": [
        {"op": "add", "shape": "cylinder", "d": 80, "h": 100, "pos": [0, 0, 0]},
        {"op": "cut", "shape": "cylinder", "d": 75, "h": 98, "pos": [0, 0, 3]},
    ],
}
_EXAMPLE_ASK_2 = "Platte 60x40x5 mit zwei Löchern 5 mm links und rechts"
_EXAMPLE_2 = {
    "name": "Lochplatte",
    "parts": [
        {"op": "add", "shape": "box", "x": 60, "y": 40, "z": 5, "pos": [0, 0, 0]},
        {"op": "cut", "shape": "cylinder", "d": 5, "h": 7, "pos": [-22, 0, -1]},
        {"op": "cut", "shape": "cylinder", "d": 5, "h": 7, "pos": [22, 0, -1]},
    ],
}


def messages(text: str, previous: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Anfrage ans Modell; mit ``previous`` wird ein vorhandenes Teil geändert statt neu entworfen."""
    ask = text
    if previous:
        ask = f"Ändere dieses Teil: {json.dumps(previous, ensure_ascii=False)}\nÄnderung: {text}\nGib das ganze Teil zurück."
    return [
        {"role": "system", "content": _PROMPT},
        {"role": "user", "content": _EXAMPLE_ASK},
        {"role": "assistant", "content": json.dumps(_EXAMPLE, ensure_ascii=False)},
        {"role": "user", "content": _EXAMPLE_ASK_2},
        {"role": "assistant", "content": json.dumps(_EXAMPLE_2, ensure_ascii=False)},
        {"role": "user", "content": ask},
    ]


def parse_reply(reply: str) -> dict[str, Any]:
    """Bauliste aus der Antwort holen und prüfen (wirft ``ModelMakerError``)."""
    start, end = reply.find("{"), reply.rfind("}")
    try:
        data = json.loads(reply[start : end + 1]) if 0 <= start < end else None
    except ValueError as exc:
        raise model_maker.ModelMakerError("reply") from exc
    if not isinstance(data, dict):
        raise model_maker.ModelMakerError("reply")
    name = " ".join(str(data.get("name") or "").split())[:60]
    return {"name": name, "parts": model_maker.clean_parts(data.get("parts"))}

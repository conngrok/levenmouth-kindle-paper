"""Classify public Fife headlines for the Levenmouth Kindle paper.

Only uses title/summary text from public RSS or official notices.
Does not scrape login-only pages and does not try to identify children.
"""
from __future__ import annotations

import re

# Places around Methil/Leven and the Levenmouth area.
LOCAL_PLACES = [
    "Methil", "Methilhill", "Methilhaven", "Levenmouth", "Leven",
    "Buckhaven", "Kennoway", "Windygates", "East Wemyss", "West Wemyss",
    "Coaltown of Wemyss", "Lundin Links", "Lower Largo", "Upper Largo",
    "Levenmouth Academy", "Aberhill", "Parkhill Primary", "Parkhill",
    "Mountfleurie", "St Agatha", "St Agatha's", "Viewforth",
    "Paxton Nursery", "Balcurvie", "Kirkland", "Wellesley",
]

# Towns/areas elsewhere in Fife (or Edinburgh in the BBC East & Fife feed)
# so a story only about those places is not treated as local.
# Other towns in Fife. These count as Fife news (not Levenmouth-local).
FIFE_TOWNS = [
    "Dunfermline", "Kirkcaldy", "Glenrothes", "Cowdenbeath", "Rosyth",
    "Inverkeithing", "Dalgety Bay", "St Andrews", "Cupar", "Anstruther",
    "Pittenweem", "Crail", "St Monans", "Burntisland", "Kinghorn",
    "Lochgelly", "Kelty", "Cardenden", "Lochore", "Ballingry",
    "Tayport", "Newport-on-Tay", "Newburgh", "Auchtermuchty", "Ladybank",
    "Kincardine", "High Valleyfield", "Oakley", "Townhill", "Crossgates",
]

# Outside Fife, from the BBC Edinburgh, East & Fife feed. Drop these unless Fife-wide.
OTHER_PLACES = [
    "Edinburgh", "Musselburgh", "Livingston",
]

SCHOOL_WORDS = [
    "school", "schools", "nursery", "nurseries", "academy", "academies",
    "pupil", "pupils", "headteacher", "catchment", "early learning",
    "school closure", "school closures", "term dates", "inset day",
]

FIFE_WIDE_WORDS = [
    "across fife", "all fife", "fife-wide", "fife wide", "throughout fife",
    "fife council", "schools in fife", "fife schools", "nurseries in fife",
    "schools in scotland", "number of schools",
]


# Nothing about sport. "East Fife" the area is not on this list (only the football club is).
SPORT_WORDS = [
    "Raith Rovers", "Raith", "Dunfermline Athletic", "the Pars", "East Fife FC",
    "East Fife v", "Kelty Hearts", "Cowdenbeath FC", "Scottish Cup",
    "Premier Sports", "football", "rugby", "cricket", "golf", "sport", "sports",
    "horse racing", "championship", "premier league", "football league",
    "cup tie", "home tie", "away tie", "striker", "midfielder", "goalkeeper",
    "full-time", "half-time", "play-off", "playoff", "fixture", "fixtures",
    "ice hockey", "basketball", "tennis", "snooker", "darts", "World Cup",
    "kick-off", "kickoff", "hat-trick", "equaliser",
]

# Soft features, even when they mention Fife or a local place.
SOFT_WORDS = [
    "In Pictures", "memories of", "review:", "happiest place", "I volunteer",
    "Guinness", "youth parliament", "Rotary", "Masterchef",
    "graduation", "mural", "your pictures", "debut album", "Christmas tree",
    "ivy", "autumn arrives", "name change", "Adoption Week", "conference",
]

# Things that would actually affect someone living in Methil / Leven.
# A92 / A915 / A955 and the Fife rail line count even when another town is named.
AFFECTS_WORDS = [
    "A92", "A915", "A955", "ScotRail", "timetable",
    "weather warning", "yellow warning", "amber warning", "red warning",
    "storm", "flood", "flooding", "heavy rain", "snow", "ice",
    "grit", "gritting", "bin collection", "bins", "refuse", "recycling centre",
    "council tax", "road closure", "road closed", "roadworks", "road works",
    "overnight work", "diversion", "travel warning", "disruption",
    "NHS Fife", "A&E", "GP practice", "GPs", "health services", "health centre",
    "walk-in clinic", "ambulance",
    "rail services", "bus service", "buses", "train services", "rail disruption",
    "line closure", "keeping fife moving",
    "power cut", "power outage", "water supply", "Scottish Water",
    "school closure", "school closures", "nursery", "nurseries",
    "Fife schools", "schools in Fife", "term dates", "inset day",
    "parking tickets", "speed limit", "industrial action", "strike",
    "care home", "tenancy", "housing",
]

# Roads / rail / hospital that serve Levenmouth even if the story names Kirkcaldy etc.
REGIONAL_RE = re.compile(
    r"(?<![A-Za-z])(?:A92|A915|A955|Fife routes|"
    r"ScotRail.{0,60}(?:Fife|Leven|Kirkcaldy|Markinch)|"
    r"(?:Fife|Leven|Kirkcaldy|Markinch).{0,60}ScotRail|"
    r"trains? to and from (?:Kirkcaldy|Markinch|Leven)|"
    r"NHS Fife|Fife A&E)(?![A-Za-z])",
    re.I | re.S,
)


def _words_re(terms: list[str]) -> re.Pattern:
    parts = [re.escape(t) for t in sorted(terms, key=len, reverse=True)]
    return re.compile(r"(?<![A-Za-z])(?:" + "|".join(parts) + r")(?![A-Za-z])", re.I)


LOCAL_RE = _words_re(LOCAL_PLACES)
OTHER_RE = _words_re(OTHER_PLACES)
FIFE_TOWN_RE = _words_re(FIFE_TOWNS)
SCHOOL_RE = _words_re(SCHOOL_WORDS)
FIFE_WIDE_RE = _words_re(FIFE_WIDE_WORDS)
SPORT_RE = _words_re(SPORT_WORDS)
SOFT_RE = _words_re(SOFT_WORDS)
AFFECTS_RE = _words_re(AFFECTS_WORDS)
FIFE_RE = re.compile(r"(?<![A-Za-z])Fife(?![A-Za-z])", re.I)


def _blob(*parts: str) -> str:
    return " ".join(p for p in parts if p) or ""


def is_local(*parts: str) -> bool:
    return bool(LOCAL_RE.search(_blob(*parts)))


def is_school(*parts: str) -> bool:
    return bool(SCHOOL_RE.search(_blob(*parts)))


def is_fife_wide(*parts: str) -> bool:
    return bool(FIFE_WIDE_RE.search(_blob(*parts)))


def is_other_place(*parts: str) -> bool:
    return bool(OTHER_RE.search(_blob(*parts)))


def is_sports(*parts: str) -> bool:
    return bool(SPORT_RE.search(_blob(*parts)))


def is_soft(*parts: str) -> bool:
    return bool(SOFT_RE.search(_blob(*parts)))


def is_affects(*parts: str) -> bool:
    blob = _blob(*parts)
    return bool(AFFECTS_RE.search(blob) or REGIONAL_RE.search(blob))


def _metoffice_excludes_fife(blob: str) -> bool:
    """Met Office RSS names the region (which includes Fife) then lists councils.

    'Central, Tayside & Fife: Angus, Falkirk, Stirling valid from ...' does not
    cover Fife. Only drop when that area list is present and Fife is not in it.
    """
    m = re.search(r":\s*(.+?)\bvalid from\b", blob, re.I)
    if not m:
        return False
    return not FIFE_RE.search(m.group(1))


def classify(title: str = "", summary: str = "", source: str = "") -> str:
    """Return 'local', 'fife', or 'drop'.

    local = Methil/Leven/Levenmouth area
    fife  = a Fife story that would affect someone in Levenmouth: schools and
            nurseries, NHS, A92/A915/A955, Fife trains, weather, council services
    drop  = sport, soft features, other towns' own news, or no Fife link
    """
    body = (title, summary)
    blob = _blob(*body)
    if is_sports(*body) or is_soft(*body):
        return "drop"
    if _metoffice_excludes_fife(blob):
        return "drop"
    if is_local(*body):
        return "local"
    if is_other_place(*body) and not REGIONAL_RE.search(blob) and not is_fife_wide(*body):
        return "drop"
    if REGIONAL_RE.search(blob):
        return "fife"
    if re.search(r"(?<![A-Za-z])Scotland(?![A-Za-z])", blob) and is_affects(*body) and re.search(
        r"weather warning|yellow warning|amber warning|red warning|flood|travel warning|"
        r"heavy rain|Met Office|snow|ice|storm", blob, re.I
    ):
        return "fife"
    other_town = bool(FIFE_TOWN_RE.search(blob))
    if source == "Fife Council" and not other_town and (is_affects(*body) or is_school(*body)):
        return "fife"
    if is_fife_wide(*body) and not other_town and (is_affects(*body) or is_school(*body)):
        return "fife"
    if is_fife_wide(*body) and (is_affects(*body) or is_school(*body)):
        return "fife"
    if FIFE_RE.search(blob) and is_affects(*body) and not other_town:
        return "fife"
    if FIFE_RE.search(blob) and is_affects(*body) and other_town:
        if re.search(
            r"(?<![A-Za-z])(?:in Fife|across Fife|Fife (?:routes|schools|A&E|GPs?|health|"
            r"weather|Council|motorists))", blob, re.I
        ):
            return "fife"
        return "drop"
    if is_school(*body) and FIFE_RE.search(blob) and not other_town:
        return "fife"
    return "drop"


def partition(items: list[dict]) -> tuple[list[dict], list[dict]]:
    local, fife = [], []
    for it in items:
        scope = classify(it.get("title", ""), it.get("summary", ""), it.get("source", ""))
        it = {**it, "scope": scope}
        if scope == "local":
            local.append(it)
        elif scope == "fife":
            fife.append(it)
    return local, fife

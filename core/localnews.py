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
    "Raith Rovers",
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


def _words_re(terms: list[str]) -> re.Pattern:
    parts = [re.escape(t) for t in sorted(terms, key=len, reverse=True)]
    return re.compile(r"(?<![A-Za-z])(?:" + "|".join(parts) + r")(?![A-Za-z])", re.I)


LOCAL_RE = _words_re(LOCAL_PLACES)
OTHER_RE = _words_re(OTHER_PLACES)
FIFE_TOWN_RE = _words_re(FIFE_TOWNS)
SCHOOL_RE = _words_re(SCHOOL_WORDS)
FIFE_WIDE_RE = _words_re(FIFE_WIDE_WORDS)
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


def classify(title: str = "", summary: str = "", source: str = "") -> str:
    """Return 'local', 'fife', or 'drop'.

    local = Methil/Leven/Levenmouth area
    fife  = Fife-wide, or a Fife school/council item that could affect the area
    drop  = other towns only, or no Fife link

    Place and Fife-wide checks use the title and summary only, not the feed name
    (otherwise every Fife Council item would count as Fife-wide).
    """
    body = (title, summary)
    if is_local(*body):
        return "local"
    if is_other_place(*body) and not is_fife_wide(*body) and not FIFE_TOWN_RE.search(_blob(*body)):
        return "drop"
    if FIFE_TOWN_RE.search(_blob(*body)):
        return "fife"
    if is_fife_wide(*body):
        return "fife"
    if is_school(*body) and FIFE_RE.search(_blob(*body)):
        return "fife"
    if FIFE_RE.search(_blob(*body)) and not is_other_place(*body):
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

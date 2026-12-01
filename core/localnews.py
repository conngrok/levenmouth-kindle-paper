"""Classify public Fife headlines for the Levenmouth Kindle paper.

Only uses title/summary text from public RSS or official notices.
Does not scrape login-only pages and does not try to identify children.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

# Places around Methil/Leven and the Levenmouth area.
LOCAL_PLACES = [
    "Methil", "Methilhill", "Methilhaven", "Levenmouth", "Leven",
    "Buckhaven", "Kennoway", "Windygates", "East Wemyss", "West Wemyss",
    "Coaltown of Wemyss", "Lundin Links", "Lower Largo", "Upper Largo",
    "Levenmouth Academy", "Aberhill", "Parkhill Primary", "Parkhill",
    "Mountfleurie", "St Agatha", "St Agatha's", "Viewforth",
    "Paxton Nursery", "Balcurvie", "Kirkland", "Wellesley",
    "Cameron Bridge", "Cameronbridge",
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
    "Arsenal", "Manchester City", "Man City", "Manchester United", "Man Utd",
    "Liverpool FC", "Chelsea", "Tottenham", "Celtic match", "Rangers", "Hearts fan",
    "Hibs", "Hibernian", "Match of the Day", "BBC Sport", "head coach", "title race",
    "Springboks", "Six Nations", "Nations Championship", "Formula 1", "Grand Prix",
    "WWE", "wrestler", "boxer", "boxing", "Olympic", "Olympics", "athletes",
]

# Soft features, even when they mention Fife or a local place.
SOFT_WORDS = [
    "In Pictures", "memories of", "review:", "happiest place", "I volunteer",
    "Guinness World Record", "Guinness Book", "youth parliament", "Rotary", "Masterchef",
    "graduation", "mural", "your pictures", "debut album", "Christmas tree",
    "ivy", "autumn arrives", "name change", "Adoption Week", "conference",
    # celebrity / lifestyle (UK and world feeds)
    "Strictly", "I'm a Celebrity", "Love Island", "X Factor", "Bake Off",
    "Harry Styles", "documentary", "concert", "pop star", "film star",
    "Black Friday", "Christmas food", "car review", "podcast", "Scotcast",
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


# Something happening at a school: threats, bomb threats, lockdowns, evacuations.
# Historic abuse cases and court reports are not on this list.
SCHOOL_INCIDENT_RE = re.compile(
    r"(?<![A-Za-z])(?:bomb|bomb threats?|threats?|threatening|hoax|lockdown|locked down|"
    r"evacuat\w*|suspicious (?:package|item|device)|weapon|knife|armed police|"
    r"emergency services|fire at|blaze|closed after|shut after|police (?:called|incident))(?![A-Za-z])",
    re.I,
)
SCOTLAND_RE = re.compile(r"(?<![A-Za-z])(?:Scotland|Scottish|across the UK|UK-wide|nationwide)(?![A-Za-z])", re.I)


def is_school_incident(*parts: str) -> bool:
    blob = _blob(*parts)
    return bool(SCHOOL_RE.search(blob) and SCHOOL_INCIDENT_RE.search(blob))


def is_big_event(*parts: str, source: str = "") -> bool:
    """Stories that should stay on the paper for a couple of days, not just today.

    School incidents (threats, weapons, lockdowns) and major NHS / Diageo news.
    Routine local stories are not on this list.
    """
    if is_school_incident(*parts):
        return True
    return is_major_nhs_diageo(*parts)


# ---- UK and world stories (BBC UK / World feeds, and BBC Scotland items with no Fife link)
# Kept only if they change daily life in Fife, or are big enough that someone who
# never watches the news would still want to know.
# UK-only bodies and schemes: these are about the UK by definition.
UK_AFFECTS_RE = re.compile(
    r"(?<![A-Za-z])(?:energy price cap|Ofgem|HMRC|DWP|universal credit|state pension|"
    r"winter fuel payment|child benefit|council tax|national insurance|Bank of England|"
    r"Royal Mail|TV licence|Scotland's NHS|NHS Scotland|NHS in Scotland|ScotRail|"
    r"Met Office|Scottish Water|Scottish Power|SSEN|Police Scotland warn\w*)(?![A-Za-z])",
    re.I,
)
# Everyday-life subjects that only count when the story says UK / Scotland.
GENERIC_AFFECTS_RE = re.compile(
    r"(?<![A-Za-z])(?:energy bills?|gas and electricity|electricity prices|gas prices|"
    r"fuel prices|petrol prices|diesel prices|fuel duty|income tax|VAT|minimum wage|"
    r"living wage|benefit (?:payments|claimants|cap)|cost of living|interest rates?|"
    r"mortgage rates?|inflation|stamp prices?|prescriptions?|GP appointments|"
    r"rail strike|train strike|bus fares|power cuts?|water shortage|scam warning|"
    r"comes? into force|new law|law change|ban (?:comes|starts)|bank holiday|"
    r"weather warning|snow and ice warning)(?![A-Za-z])",
    re.I,
)
UK_CONTEXT_RE = re.compile(
    r"(?<![A-Za-z])(?:UK|Britain|British|Scotland|Scottish|nationwide|households|"
    r"Chancellor|Holyrood|Westminster|Treasury|Budget)(?![A-Za-z])"
)
# Stories about England/Wales/NI only, or another country's system, do not affect Fife.
NOT_HERE_RE = re.compile(
    r"(?<![A-Za-z])(?:in England|England's|English|in Wales|Welsh|Northern Ireland|Irish|"
    r"Ireland|NHS England|Ofsted|US |American|Australian?|Canada|Canadian|France|French|"
    r"Spain|Spanish|Germany|German|Greek|Greece|Israel|Gaza|India|China)(?![A-Za-z])"
)
MAJOR_RE = re.compile(
    r"(?<![A-Za-z])(?:"
    r"(?:hundreds|thousands|\d{3,}|\d{1,3},\d{3}) (?:of people )?(?:people )?(?:are |have been |were |feared )?"
    r"(?:killed|dead|die|died)|death toll|"
    r"magnitude [7-9]|tsunami|volcan\w* erupt\w*|erupts|"
    r"declares? war|war (?:breaks out|begins|ends)|invades|invasion of|nuclear (?:attack|strike|test|weapon used)|"
    r"ceasefire (?:agreed|deal|signed|begins)|peace deal (?:agreed|signed)|"
    r"pandemic|state of emergency in the UK|national emergency|"
    r"(?:King|Queen|Pope|Prince of Wales)\b.{0,30}(?:dies|has died|abdicat\w*|cancer|is elected)|"
    r"new Pope|coup|assassinat\w*|"
    r"historic first|first (?:humans?|people|crew) (?:on|to land on|to reach) (?:the Moon|Mars)|"
    r"lands on the Moon|moon landing)(?![A-Za-z])",
    re.I,
)
WORLD_SOURCES = {"BBC UK", "BBC World", "BBC News"}
# Only taken from national feeds when the title says so: "Watch:" clips, live pages, etc.
SKIP_TITLE_RE = re.compile(r"^(?:Watch|Video|Listen|Live|In pictures|Quiz|Download now)\b", re.I)



# NHS Fife (the board that serves Levenmouth) and Diageo sites in Leven /
# Cameron Bridge count as local. NHS Scotland / UK and wider Diageo news
# are handled separately so they can sit in "also worth knowing" unless major.
NHS_FIFE_RE = re.compile(
    r"(?<![A-Za-z])(?:NHS Fife|Fife NHS|Victoria Hospital|Queen Margaret Hospital|"
    r"Fife (?:hospital|hospitals|A&E|health board|Health Board|health centre|"
    r"health services|GP(?:s)?|clinic|walk-in))(?![A-Za-z])",
    re.I,
)
NHS_SCOTLAND_RE = re.compile(
    r"(?<![A-Za-z])(?:NHS Scotland|Scotland's NHS|NHS in Scotland|"
    r"Scottish NHS|health boards? in Scotland)(?![A-Za-z])",
    re.I,
)
DIAGEO_RE = re.compile(r"(?<![A-Za-z])Diageo(?![A-Za-z])", re.I)
CAMERON_BRIDGE_RE = re.compile(r"(?<![A-Za-z])Cameron\s*Bridge(?![A-Za-z])", re.I)
NHS_FIFE_SOURCES = {"NHS Fife", "Google News NHS Fife"}
NHS_SCOTLAND_SOURCES = {"NHS Scotland", "Google News NHS Scotland"}
DIAGEO_SOURCES = {"Diageo", "Google News Diageo", "Google News Diageo Fife"}
# Company-level Diageo news (results, jobs, sites) vs product launches.
DIAGEO_COMPANY_RE = re.compile(
    r"(?<![A-Za-z])(?:trading statement|results|profit|loss|revenue|outlook|"
    r"jobs?|workforce|employ\w*|staff|redundanc\w*|invest\w*|dividend|"
    r"annual general|shareholders?|fiscal|plant|factory|"
    r"bottling|tax|duty)(?![A-Za-z])",
    re.I,
)
DIAGEO_PRODUCT_RE = re.compile(
    r"(?<![A-Za-z])(?:limited release|limited-edition|limited edition|"
    r"bartender|drinkware|cocktail|world class|prestige whisky|"
    r"flavour|flavor)(?![A-Za-z])",
    re.I,
)
MAJOR_NHS_DIAGEO_RE = re.compile(
    r"(?<![A-Za-z])(?:strike|industrial action|job losses|jobs? (?:cut|cuts|axed)|"
    r"redundanc\w*|plant clos\w*|site clos\w*|factory clos\w*|profit warning|"
    r"cyber.?attack|visiting restrictions?|ward(?:s)? clos\w*|outbreak|"
    r"major incident|A&E crisis|winter crisis|state of emergency)(?![A-Za-z])",
    re.I,
)


def is_nhs_fife(*parts: str, source: str = "") -> bool:
    return source in NHS_FIFE_SOURCES or bool(NHS_FIFE_RE.search(_blob(*parts)))


def is_diageo_fife(*parts: str, source: str = "") -> bool:
    blob = _blob(*parts)
    if not (DIAGEO_RE.search(blob) or source in DIAGEO_SOURCES or CAMERON_BRIDGE_RE.search(blob)):
        return False
    return bool(is_local(*parts) or FIFE_RE.search(blob) or CAMERON_BRIDGE_RE.search(blob))


def is_major_nhs_diageo(*parts: str) -> bool:
    return bool(MAJOR_NHS_DIAGEO_RE.search(_blob(*parts)))


def is_wider_nhs_or_diageo(*parts: str, source: str = "") -> bool:
    """NHS Scotland / wider Diageo, not NHS Fife or Diageo Fife sites."""
    if is_nhs_fife(*parts, source=source) or is_diageo_fife(*parts, source=source):
        return False
    blob = _blob(*parts)
    return bool(
        source in NHS_SCOTLAND_SOURCES
        or source in DIAGEO_SOURCES
        or NHS_SCOTLAND_RE.search(blob)
        or DIAGEO_RE.search(blob)
    )


def classify_nhs_diageo(title: str = "", summary: str = "", source: str = "") -> str | None:
    """Special NHS / Diageo scope, or None to fall through to the usual rules."""
    body = (title, summary)
    blob = _blob(*body)
    src = source or ""
    if is_nhs_fife(*body, source=src) or is_diageo_fife(*body, source=src):
        return "local"
    # Dedicated sources only: do not change how BBC UK / Scotland / World
    # already classify Scotland's NHS (that stays 'world' when it affects Fife).
    if src in NHS_SCOTLAND_SOURCES:
        return "world" if is_major_nhs_diageo(*body) else "fife"
    if src in DIAGEO_SOURCES:
        if is_major_nhs_diageo(*body):
            return "world"
        if DIAGEO_PRODUCT_RE.search(blob) and not is_major_nhs_diageo(*body):
            return None
        if DIAGEO_COMPANY_RE.search(blob) or src.startswith("Google News"):
            return "fife"
        return None
    return None


def classify_world(title: str = "", summary: str = "") -> str:
    """'world' if a UK/world story would affect someone in Fife or is genuinely major, else 'drop'."""
    body = (title, summary)
    blob = _blob(*body)
    if SKIP_TITLE_RE.search(title or "") or is_sports(*body) or is_soft(*body):
        return "drop"
    if MAJOR_RE.search(blob):
        return "world"
    if UK_AFFECTS_RE.search(blob) or (GENERIC_AFFECTS_RE.search(blob) and UK_CONTEXT_RE.search(blob)):
        # England-only or another country's bills/taxes don't change anything in Fife,
        # unless the story also says Scotland or the whole UK.
        if NOT_HERE_RE.search(blob) and not SCOTLAND_RE.search(blob):
            return "drop"
        return "world"
    return "drop"


def classify(title: str = "", summary: str = "", source: str = "") -> str:
    """Return 'local', 'fife', 'world', or 'drop'.

    local = Methil/Leven/Levenmouth area
    fife  = a Fife story that would affect someone in Levenmouth: schools and
            nurseries, NHS, A92/A915/A955, Fife trains, weather, council services
    world = UK/world story that would affect Fife or is genuinely major
    drop  = sport, soft features, other towns' own news, or no Fife link
    """
    body = (title, summary)
    blob = _blob(*body)
    if is_sports(*body):
        return "drop"
    # A threat, lockdown or evacuation at a school is never dropped as "soft" or
    # as "another town's news" if it is in Levenmouth, Fife-wide or Scotland-wide.
    if is_school_incident(*body):
        if is_local(*body):
            return "local"
        if FIFE_RE.search(blob) or SCOTLAND_RE.search(blob) or is_fife_wide(*body) \
                or source in ("Fife Council", "Fife Today"):
            return "fife"
    # NHS Fife and Diageo Fife sites are local even in a national feed or a soft feature.
    special = classify_nhs_diageo(title, summary, source)
    if special:
        return special
    if source in WORLD_SOURCES:
        if FIFE_RE.search(blob) or is_local(*body):
            pass  # a national story naming Fife goes through the Fife rules below
        else:
            return classify_world(title, summary)
    if is_soft(*body):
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
    # BBC Scotland items with no Fife link: same tight UK/world rule.
    if source == "BBC Scotland" and not other_town and not is_other_place(*body):
        return classify_world(title, summary)
    return "drop"


def partition3(items: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    local, fife, world = [], [], []
    for it in items:
        scope = classify(it.get("title", ""), it.get("summary", ""), it.get("source", ""))
        it = {**it, "scope": scope}
        {"local": local, "fife": fife, "world": world}.get(scope, []).append(it)
    return local, fife, world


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


# Reputable newsrooms and official sources only. Google News items are judged
# by their real publisher, not by the Google News feed name.
TRUSTED_PUBLISHERS = (
    "bbc", "bbc news", "bbc scotland", "bbc uk", "bbc world",
    "bbc edinburgh east and fife", "bbc edinburgh east fife",
    "stv", "stv news",
    "the courier", "dundee courier",
    "fife today",
    "fife free press",
    "the scotsman", "scotsman",
    "the herald", "herald scotland", "sunday herald",
    "daily record", "sunday mail",
    "pa", "pa media", "pa news", "press association",
    "sky news",
    "itv", "itv news",
    "nhs", "nhs fife", "nhs scotland", "nhs inform",
    "fife council",
    "police scotland",
    "diageo",
    "met office",
    "scottish government",
    "gov uk", "gov scot",
    "uk government",
    "scotrail",
    "scottish water",
    "sepa",
    "the guardian", "guardian",
    "the times", "the sunday times",
    "the telegraph", "daily telegraph", "sunday telegraph",
    "the independent", "independent",
    "reuters",
    "associated press", "ap news", "ap",
    "afp", "agence france presse",
    "channel 4", "channel 4 news",
    "the national",
    "dunfermline press",
    "central fife times",
    "east fife mail",
    "glenrothes gazette",
    "fife herald",
    "evening telegraph",
    "the press and journal", "press and journal",
    "daily mirror",
    "metro",
    "financial times",
    "scottish parliament",
    "holyrood",
)
TRUSTED_DOMAINS = (
    "bbc.co.uk", "bbc.com",
    "stv.tv",
    "thecourier.co.uk",
    "fifetoday.co.uk",
    "fifefreepress.co.uk",
    "scotsman.com",
    "heraldscotland.com",
    "dailyrecord.co.uk",
    "pa.media", "pressassociation.com",
    "news.sky.com", "sky.com", "skynews.com",
    "itv.com",
    "nhsfife.org", "nhs.scot", "nhsinform.scot",
    "fife.gov.uk",
    "scotland.police.uk",
    "diageo.com",
    "gov.uk", "gov.scot",
    "metoffice.gov.uk",
    "theguardian.com",
    "thetimes.co.uk", "thetimes.com",
    "telegraph.co.uk",
    "independent.co.uk",
    "reuters.com",
    "apnews.com",
    "channel4.com",
    "thenational.scot",
    "dunfermlinepress.com",
    "centralfifetimes.com",
    "scotrail.co.uk",
    "scottishwater.co.uk",
    "sepa.org.uk",
    "ft.com",
    "mirror.co.uk",
    "metro.co.uk",
    "pressandjournal.co.uk",
    "eveningtelegraph.co.uk",
    "parliament.scot",
    "holyrood.com",
)
# Blogs, social media, aggregators and satire — never kept, even if a name looks close.
BLOCKED_PUBLISHERS = (
    "the onion", "daily mash", "newsthump", "news thump",
    "waterford whispers", "the beaverton", "rochdale herald",
    "the pion", "weekly world news", "the daily bonnet",
    "facebook", "instagram", "twitter", "tiktok", "reddit",
    "youtube", "medium", "blogspot", "wordpress", "tumblr",
    "substack", "newsnow", "ground news", "flipboard", "newsbreak",
    "apple news", "google news", "yahoo", "msn",
    "wikipedia", "quora", "rumble", "telegram", "linkedin",
    "truth social", "patreon", "threads", "bluesky",
)
BLOCKED_DOMAINS = (
    "facebook.com", "instagram.com", "twitter.com", "x.com",
    "tiktok.com", "reddit.com", "youtube.com", "youtu.be",
    "medium.com", "blogspot.com", "wordpress.com", "tumblr.com",
    "substack.com", "newsnow.co.uk", "ground.news", "flipboard.com",
    "newsbreak.com", "msn.com", "yahoo.com", "news.yahoo.com",
    "wikipedia.org", "quora.com", "theonion.com", "thedailymash.co.uk",
    "newsthump.com", "waterfordwhispersnews.com", "thebeaverton.com",
)
# Google News article links are wrappers; they are not a publisher. Never use
# them to trust or reject a story — the real publisher name decides.
GOOGLE_WRAPPER_DOMAINS = ("news.google.com", "google.com")


def _norm_source_name(s: str) -> str:
    s = (s or "").casefold()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _host(link: str) -> str:
    if not link:
        return ""
    try:
        host = (urlparse(link).hostname or "").casefold()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _domain_matches(host: str, domains: tuple[str, ...]) -> bool:
    return bool(host) and any(host == d or host.endswith("." + d) for d in domains)


def _name_matches(name: str, phrases: tuple[str, ...]) -> bool:
    n = _norm_source_name(name)
    if not n:
        return False
    for phrase in phrases:
        if len(phrase) <= 3:
            if n == phrase or n.startswith(phrase + " "):
                return True
        elif n == phrase or n.startswith(phrase + " ") or n.endswith(" " + phrase) or f" {phrase} " in f" {n} ":
            return True
    return False


def is_trusted_source(source: str = "", publisher: str = "", link: str = "") -> bool:
    """True only for a reputable newsroom or official body.

    Google News items must name a real publisher; the feed name alone is not enough.
    Unknown publishers, blogs, social media, aggregators and satire are dropped.
    """
    src = (source or "").strip()
    pub = (publisher or "").strip()
    if src.casefold().startswith("google news"):
        if not pub:
            return False
        name = pub
    else:
        name = pub or src
    host = _host(link)
    wrapper = _domain_matches(host, GOOGLE_WRAPPER_DOMAINS)
    if _name_matches(name, BLOCKED_PUBLISHERS):
        return False
    if host and not wrapper and _domain_matches(host, BLOCKED_DOMAINS):
        return False
    return _name_matches(name, TRUSTED_PUBLISHERS) or (
        (not wrapper) and _domain_matches(host, TRUSTED_DOMAINS)
    )

"""AI morning brief: Levenmouth/Fife headlines + local weather, written up by an OpenRouter model when a key is set.

Written by the model at 05:47 ("full" mode), then again on the refresh runs (every 30 minutes)
whenever the last brief is `refresh_hours` old (plugin.yaml, default 3). Other refreshes reuse it
from the live site, and so does every refresh before `quiet_until` (default 06:00), so the night
doesn't produce briefs and the day's first one is the 05:47 morning edition.
If the model is unavailable, a plain brief is built from the headlines so the Kindle never goes blank.
"""
from datetime import date, datetime, time
from email.utils import format_datetime
from pathlib import Path

import html as html_lib
import re

import feedparser

import calendar
import time as _time

from core import fmt, llm
from core.fmt import attach_paper_weather_icon
from core.article import BOILER_RE, canonical_news_url, extract, is_repeat_of_title, og_description, summarise
from core.clothing import what_to_wear
from core.countdowns import fields as countdown_fields
from core.holidays import countdown
from core.feed import write_feed
from core.kindle_message import kindle_fields, load_kindle_message
from core.story_photos import attach_story_photos, og_image_url, rss_image_url
from core.localnews import (
    classify, is_big_event, is_diageo_fife, is_local, is_major_nhs_diageo, is_nhs_fife,
    is_school_incident, is_trusted_source, is_wider_nhs_or_diageo, partition3,
)

SYSTEM = (
    "You write a crisp morning brief for one reader, read on a small e-ink screen. "
    "Plain words, no hype, no emojis. Only use the stories you are given and refer to them by id; "
    "never invent facts, numbers or links. Reply with a single JSON object and nothing else."
)


FT_NEWS_URL = "https://www.fifetoday.co.uk/news"
FT_SKIP_PATH = ("/sport/", "/football/", "/rugby/", "/lifestyle/", "/recommended/",
                "/read-this/", "/must-read/", "/in-pictures/")
# A normal browser User-Agent for public news pages and feeds.
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36",
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "Accept-Language": "en-GB,en;q=0.9"}
# Fife Today article ids go up by roughly 2,000 a day.
FT_IDS_PER_DAY = 2000
METOFFICE_FIFE = "https://www.metoffice.gov.uk/public/data/PWSCache/WarningsRSS/Region/ta"
NHS_FIFE_NEWS_URL = "https://www.nhsfife.org/news-updates/latest-news/"
# STV has no working East Central RSS; the public listing keeps stories for several days.
STV_EAST_URL = "https://news.stv.tv/section/east-central"
# Free Google News RSS (no key). Fetched gently and skipped on 429/503.
GOOGLE_NEWS_FEEDS = [
    ("Google News NHS Fife",
     "https://news.google.com/rss/search?q=NHS+Fife&hl=en-GB&gl=GB&ceid=GB:en"),
    ("Google News NHS Scotland",
     "https://news.google.com/rss/search?q=%22NHS+Scotland%22+OR+%22Scotland%27s+NHS%22&hl=en-GB&gl=GB&ceid=GB:en"),
    ("Google News Diageo Fife",
     "https://news.google.com/rss/search?q=Diageo+(Leven+OR+%22Cameron+Bridge%22+OR+Fife)&hl=en-GB&gl=GB&ceid=GB:en"),
    ("Google News Fife",
     "https://news.google.com/rss/search?q=%22Levenmouth+Academy%22+OR+Levenmouth+OR+Methil+OR+Buckhaven+OR+%22Fife+school%22&hl=en-GB&gl=GB&ceid=GB:en"),
]


def collect_fifetoday_news(ctx):
    """Fife Today's /rss feed is often only sport and car reviews. The public
    /news page has the actual Fife stories (title and link only)."""
    items, seen = [], set()
    try:
        html = ctx.get_bytes(FT_NEWS_URL, timeout=20, headers=BROWSER).decode("utf-8", "replace")
    except Exception as e:
        ctx.log(f"Fife Today news page failed: {e}")
        return items
    for m in re.finditer(r'href="([^"]+)"[^>]*?(?:aria-label|title)="([^"]+)"', html):
        href = html_lib.unescape(m.group(1))
        title = html_lib.unescape(m.group(2)).strip()
        if not re.search(r"-\d+$", href) or not title:
            continue
        if href.startswith("/"):
            href = "https://www.fifetoday.co.uk" + href
        path = href.lower()
        if any(s in path for s in FT_SKIP_PATH):
            continue
        if title.lower().startswith("in pictures"):
            continue
        if title in seen:
            continue
        seen.add(title)
        items.append({"source": "Fife Today", "title": title, "link": href, "summary": "",
                      "_ft_id": int(re.search(r"-(\d+)$", href).group(1))})
        if len(items) >= 18:
            break
    # The page has no dates; estimate each story's age from its article id.
    newest = max((it["_ft_id"] for it in items), default=0)
    for it in items:
        it["age_h"] = round((newest - it.pop("_ft_id")) / FT_IDS_PER_DAY * 24, 1)
    ctx.log(f"Fife Today news page: {len(items)} stories")
    return items


def collect_metoffice(ctx):
    try:
        parsed = feedparser.parse(ctx.get_bytes(METOFFICE_FIFE, timeout=20, headers=BROWSER))
    except Exception as e:
        ctx.log(f"Met Office warnings failed: {e}")
        return []
    items = []
    for entry in parsed.entries:
        title = fmt.strip_html(entry.get("title", ""))
        summary = fmt.strip_html(entry.get("summary", ""), 280)
        if not title:
            continue
        items.append({
            "source": "Met Office",
            "title": title,
            "link": entry.get("link", ""),
            "summary": summary,
            "age_h": _age_h(ctx, entry),
        })
    return items



def _parse_uk_date_age_h(ctx, text):
    raw = fmt.strip_html(text or "")
    for fmt_s in ("%d %B %Y", "%d %b %Y"):
        try:
            d = datetime.strptime(raw, fmt_s)
            return round((ctx.now.timestamp() - d.replace(tzinfo=ctx.tz).timestamp()) / 3600, 1)
        except ValueError:
            continue
    return None


def collect_nhsfife_news(ctx):
    """Official NHS Fife news listing (no public RSS). Title, date, link, image."""
    items, seen = [], set()
    try:
        html = ctx.get_bytes(NHS_FIFE_NEWS_URL, timeout=20, headers=BROWSER).decode("utf-8", "replace")
    except Exception as e:
        ctx.log(f"NHS Fife news page failed: {e}")
        return _carry_over(ctx, "NHS Fife")
    for m in re.finditer(r'class="card card--news"(.*?)class="card__icon', html, re.S):
        card = m.group(1)
        title_m = re.search(r'<h3 class="card__title">(.*?)</h3>', card, re.S)
        href_m = re.search(r'<a href="([^"]+)"', card)
        if not title_m or not href_m:
            continue
        title = fmt.strip_html(title_m.group(1))
        href = html_lib.unescape(href_m.group(1)).strip()
        if not title or not href:
            continue
        if href.startswith("/"):
            href = "https://www.nhsfife.org" + href
        if title in seen:
            continue
        seen.add(title)
        date_m = re.search(r'<span class="card__subtitle[^"]*">(.*?)</span>', card, re.S)
        img_m = re.search(r'<img[^>]+src="([^"]+)"', card)
        image = html_lib.unescape(img_m.group(1)).strip() if img_m else ""
        if image.startswith("/"):
            image = "https://www.nhsfife.org" + image
        item = {
            "source": "NHS Fife",
            "title": title,
            "link": href,
            "summary": "",
            "age_h": _parse_uk_date_age_h(ctx, date_m.group(1) if date_m else ""),
        }
        if image:
            item["image"] = image
        items.append(item)
    ctx.log(f"NHS Fife news page: {len(items)} stories")
    return items


def collect_stv_east(ctx):
    """STV Edinburgh & East listing. No working RSS; this page still has stories
    from the last few days, including local school incidents Fife Today has dropped."""
    items, seen = [], set()
    try:
        html = ctx.get_bytes(STV_EAST_URL, timeout=20, headers=BROWSER).decode("utf-8", "replace")
    except Exception as e:
        ctx.log(f"STV East listing failed: {e}")
        return _carry_over(ctx, "STV News")
    for block in re.split(r'<section class="excerpt', html)[1:]:
        href_m = re.search(r'href="?(https://news\.stv\.tv/east-central/[^"\s>]+)', block)
        title_m = re.search(r'<h2 class="headline[^"]*">([^<]+)</h2>', block)
        if not href_m or not title_m:
            continue
        href = html_lib.unescape(href_m.group(1)).strip()
        headline = html_lib.unescape(title_m.group(1)).strip()
        if not href or not headline or headline in seen:
            continue
        alt_m = re.search(r'<img[^>]+alt="([^"]+)"', block)
        alt = html_lib.unescape(alt_m.group(1)).strip() if alt_m else ""
        # Listing headlines are often shortened and drop the place name, which
        # would make classify() drop a Levenmouth school story. Prefer a title
        # (or the URL slug) that still names the school or Fife.
        slug = href.rstrip("/").rsplit("/", 1)[-1].replace("-", " ")
        title = headline
        if not (is_local(headline) or re.search(r"(?<![A-Za-z])Fife(?![A-Za-z])", headline, re.I)):
            if alt and (is_local(alt) or re.search(r"(?<![A-Za-z])Fife(?![A-Za-z])", alt, re.I)):
                title = alt
        seen.add(headline)
        item = {
            "source": "STV News",
            "title": title,
            "link": href,
            "summary": slug,
        }
        img_m = re.search(r'<img[^>]+src="?(https://news\.stv\.tv/wp-content/uploads/[^"\s>]+)', block)
        if img_m:
            item["image"] = html_lib.unescape(img_m.group(1))
        items.append(item)
        if len(items) >= 24:
            break
    ctx.log(f"STV East listing: {len(items)} stories")
    return items


def _google_news_title(entry):
    title = fmt.strip_html(entry.get("title", ""))
    src = ""
    source = entry.get("source")
    if isinstance(source, dict):
        src = fmt.strip_html(source.get("title", ""))
    elif isinstance(source, str):
        src = fmt.strip_html(source)
    if src and title.endswith(" - " + src):
        title = title[: -len(" - " + src)].rstrip()
    return title, src


def collect_google_news(ctx):
    """Google News RSS queries. Space requests out and skip a feed that fails."""
    if ctx.demo:
        return []
    items = []
    per_feed = int(ctx.cfg.get("max_headlines_per_feed", 12))
    for i, (name, url) in enumerate(GOOGLE_NEWS_FEEDS):
        parsed = None
        if i:
            _time.sleep(4)
        for attempt in range(2):
            try:
                raw = ctx.get_bytes(url, timeout=20, headers=BROWSER)
                parsed = feedparser.parse(raw)
                break
            except Exception as e:
                ctx.log(f"feed {name} failed (attempt {attempt + 1}): {e}")
                if attempt == 0:
                    _time.sleep(8)
        if parsed is None:
            items.extend(_carry_over(ctx, name))
            continue
        kept = 0
        for entry in parsed.entries[:per_feed]:
            title, publisher = _google_news_title(entry)
            if not title:
                continue
            item = {
                "source": name,
                "title": title,
                "link": entry.get("link", ""),
                "summary": fmt.strip_html(entry.get("summary", ""), 280),
                "age_h": _age_h(ctx, entry),
            }
            if publisher:
                item["publisher"] = publisher
            image = rss_image_url(entry, base=item["link"])
            if image:
                item["image"] = image
            items.append(item)
            kept += 1
        ctx.log(f"feed {name}: {kept} stories")
    return items


def story_key(title: str) -> str:
    """Normalise a headline so the same story from two feeds is only kept once."""
    t = (title or "").casefold()
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"[^a-z0-9\s]+", "", t)
    return t


def _age_h(ctx, entry):
    t = entry.get("published_parsed") or entry.get("updated_parsed")
    if not t:
        return None
    return round((ctx.now.timestamp() - calendar.timegm(t)) / 3600, 1)


WEATHER_WORDS = ("weather warning", "flood", "storm", "heavy rain", "yellow warning",
                 "amber warning", "red warning", "travel warning", "snow", "ice warning")
# Normal stories are today-only (30h so a morning edition still has last evening).
# Big events sit for a couple of days; 5 days covers a Thursday story still showing Tuesday.
TODAY_MAX_H = 30
BIG_EVENT_MAX_H = 24 * 5
MAX_AGE_H = {"weather": 48, "world": 36, "big_event": BIG_EVENT_MAX_H, "other": TODAY_MAX_H}
SHOWN_STORIES = 4   # what fits on the 600x800 page with the weather strip and countdown
STORY_DATE_FMT = "%a %-d %b"  # Fri 27 Nov — used especially on carried-over stories


def _kind(it):
    blob = f"{it.get('title','')} {it.get('summary','')}".lower()
    if is_big_event(it.get("title", ""), it.get("summary", ""), source=it.get("source", "")):
        return "big_event"
    if any(k in blob for k in WEATHER_WORDS):
        return "weather"
    return "world" if it.get("scope") == "world" else "other"


def _fresh(it):
    age = it.get("age_h")
    return age is None or age <= MAX_AGE_H[_kind(it)]


def _carried_big(it):
    """A big event from a previous day, kept on the paper for a couple of days."""
    age = it.get("age_h")
    return bool(age is not None and age > TODAY_MAX_H and _kind(it) == "big_event")


def arrange_headlines(items: list[dict], shown: int = SHOWN_STORIES) -> list[dict]:
    """Today's stories lead; one short slot is kept for an older big event."""
    today, carried = [], []
    for it in items:
        (carried if _carried_big(it) else today).append(it)
    if not carried or shown < 1:
        return today + carried
    head = today[: max(shown - 1, 0)]
    extra_today = today[len(head):]
    return head + [carried[0]] + extra_today + carried[1:]


def _has(blob, words):
    return bool(re.search(r"(?<![a-z])(?:" + "|".join(re.escape(w) for w in words) + r")(?![a-z])", blob))


def rank(it):
    """Lower is shown first. Only about 4 stories and 2 notes fit on the Kindle."""
    blob = f"{it.get('title','')} {it.get('summary','')}".lower()
    scope = it.get("scope")
    age = it.get("age_h") or 0
    if is_school_incident(it.get("title", ""), it.get("summary", "")):
        # threats, bomb threats, lockdowns at local / Fife / Scottish schools
        return 0 if age <= 24 * 7 else 1
    if _has(blob, ("a92", "a915", "a955")):
        return 0
    if _has(blob, WEATHER_WORDS):
        return 0 if age <= 36 else 2
    if scope == "local":
        return 1
    if _has(blob, ("school", "schools", "nursery", "nurseries")):
        return 1
    # Routine NHS Scotland / wider Diageo sit in "also worth knowing" (rank 4);
    # major items from those beats can still be a top story.
    if scope != "local" and is_wider_nhs_or_diageo(it.get("title", ""), it.get("summary", ""),
                                                   source=it.get("source", "")):
        return 2 if is_major_nhs_diageo(it.get("title", ""), it.get("summary", "")) else 4
    if scope != "world" and _has(blob, ("nhs", "a&e", "gp", "gps", "health", "grit", "gritting",
                                        "winter", "scotrail", "train", "trains", "timetable",
                                        "bus", "buses", "bins")):
        return 2
    if scope == "world":
        return 3          # energy bills, benefits, NHS Scotland, or a genuinely big world story
    return 4


def _carry_over(ctx, source):
    """A feed that failed this run (Fife Council often 403s): reuse what the last
    published brief showed from it, aged by the time since, so it isn't lost."""
    prev = None if ctx.demo else ctx.previous_json("data/morning_brief.json")
    if not prev:
        return []
    since_h = (ctx.now.timestamp() - float(prev.get("generated_epoch") or ctx.now.timestamp())) / 3600
    out = []
    for it in (prev.get("stories") or []) + (prev.get("fife_notes") or []):
        if it.get("source") != source:
            continue
        age = it.get("age_h")
        carried = {"source": source, "title": it.get("title", ""), "link": it.get("link", ""),
                    "summary": it.get("summary", ""),
                    "age_h": None if age is None else round(age + since_h, 1)}
        if it.get("image"):
            carried["image"] = it["image"]
        if it.get("photo"):
            carried["photo"] = it["photo"]
        out.append(carried)
    if out:
        ctx.log(f"feed {source}: kept {len(out)} stories from the last published brief")
    return out


def _age_from_published(ctx, published):
    if not published:
        return None
    if published.tzinfo is None:
        published = published.replace(tzinfo=ctx.tz)
    return round((ctx.now.timestamp() - published.timestamp()) / 3600, 1)


def _fill_missing_ages(ctx, items, limit=10):
    """Fetch the article page for undated local/Fife stories to get a published date."""
    n = 0
    for it in items:
        if it.get("age_h") is not None or not it.get("link") or n >= limit:
            continue
        title, summary, source = it.get("title", ""), it.get("summary", ""), it.get("source", "")
        scope = it.get("scope") or classify(title, summary, source)
        if scope == "drop" and not is_big_event(title, summary, source=source):
            continue
        try:
            page = ctx.get_bytes(it["link"], timeout=20, headers=BROWSER).decode("utf-8", "replace")
        except Exception as e:
            ctx.log(f"age fetch {it['link']} failed: {e}")
            continue
        n += 1
        age = _age_from_published(ctx, extract(page).get("published"))
        if age is not None:
            it["age_h"] = age


def collect_headlines(ctx):
    per_feed = int(ctx.cfg.get("max_headlines_per_feed", 12))
    items = []
    for feed in ctx.cfg.get("feeds", []):
        parsed = None
        for attempt in range(1 if ctx.demo else 3):
            try:
                raw = ctx.fixture(f"feed_{feed['name'].lower().replace(' ', '_')}.xml") if ctx.demo \
                    else ctx.get_bytes(feed["url"], timeout=20, headers=BROWSER)
                parsed = feedparser.parse(raw)
                break
            except Exception as e:
                ctx.log(f"feed {feed['name']} failed (attempt {attempt + 1}): {e}")
                if not ctx.demo:
                    _time.sleep(3)
        if parsed is None:
            items.extend(_carry_over(ctx, feed["name"]))
            continue
        for entry in parsed.entries[:per_feed]:
            title = fmt.strip_html(entry.get("title", ""))
            if not title:
                continue
            item = {
                "source": feed["name"],
                "title": title,
                "link": entry.get("link", ""),
                "summary": fmt.strip_html(entry.get("summary", ""), 280),
                "age_h": None if ctx.demo else _age_h(ctx, entry),
            }
            image = rss_image_url(entry, base=item["link"])
            if image:
                item["image"] = image
            items.append(item)
    if not ctx.demo:
        items.extend(collect_fifetoday_news(ctx))
        items.extend(collect_metoffice(ctx))
        items.extend(collect_nhsfife_news(ctx))
        items.extend(collect_stv_east(ctx))
        items.extend(collect_google_news(ctx))
    # Interleave sources so one busy feed doesn't crowd out the rest.
    by_source = {}
    for it in items:
        by_source.setdefault(it["source"], []).append(it)
    mixed = []
    while any(by_source.values()):
        for src in list(by_source):
            if by_source[src]:
                mixed.append(by_source[src].pop(0))
    local, fife, world = partition3(mixed)
    # After classifying, show the original publisher on Google News items,
    # then drop anything that is not a trusted newsroom or official source.
    for group in (local, fife, world):
        for it in group:
            if it.get("publisher"):
                it["source"] = it["publisher"]
    kept, rejected = [], []
    for it in local + fife + world:
        if is_trusted_source(it.get("source", ""), it.get("publisher", ""), it.get("link", "")):
            kept.append(it)
        else:
            rejected.append(it)
    if rejected:
        names = sorted({(it.get("publisher") or it.get("source") or "unknown") for it in rejected})
        ctx.log(f"morning_brief: dropped {len(rejected)} stories from untrusted sources "
                f"({', '.join(names[:8])}{'…' if len(names) > 8 else ''})")
    local = [it for it in kept if it.get("scope") == "local"]
    fife = [it for it in kept if it.get("scope") == "fife"]
    world = [it for it in kept if it.get("scope") == "world"]
    # Listing pages (STV, sometimes Fife Today) have no dates; fill them in
    # from the article page so carried-over big events can show "Fri 27 Nov".
    if not ctx.demo:
        _fill_missing_ages(ctx, local + fife)
    pool = [it for it in local + fife + world if _fresh(it)]
    dropped = len(local) + len(fife) + len(world) - len(pool)
    if dropped:
        ctx.log(f"morning_brief: dropped {dropped} stale stories")
    # Stable sort: same rank keeps the newest first (unknown age last within its rank).
    pool.sort(key=lambda it: (rank(it), it.get("age_h") if it.get("age_h") is not None else 1e6))
    # Local stories first; a few Fife-wide items may appear as a short note.
    selected, seen = [], set()
    for it in pool:
        key = story_key(it["title"])
        if not key or key in seen:
            continue
        seen.add(key)
        selected.append(it)
    selected = arrange_headlines(selected)
    for i, it in enumerate(selected, 1):
        it["id"] = f"s{i}"
        if not it.get("when"):
            it["when"] = _when(ctx, it, None)
    return selected


def _prompt(ctx, headlines, weather, markets=None):
    want = int(ctx.cfg.get("ai", {}).get("stories", 5))
    lines = [f"Today is {ctx.now.strftime('%A %d %B %Y')} in {ctx.cfg['location']['name']}.",
             f"Reader: {ctx.cfg.get('ai', {}).get('reader_profile', '').strip()}", ""]
    if weather:
        n, t, a = weather["now"], weather["today"], weather["aqi"]
        lines.append(f"Weather: {n['label']}, {n['temp']}°C now, high {t['high']}° low {t['low']}°, "
                     f"rain chance {t['rain']}%. AQI {a['value']} ({a['label']}).")
    lines += ["", "Stories (id | scope | source | title | snippet). scope=local is Levenmouth area; scope=fife is wider Fife:"]
    lines += [f"{h['id']} | {h.get('scope','')} | {h['source']} | {h['title']} | {h['summary']}" for h in headlines[:45]]
    lines += ["", f"""Return JSON exactly in this shape:
{{
  "headline": "one line, max 12 words, the day's main theme for this reader",
  "summary": ["3 bullets, max 22 words each, what matters today and why"],
  "stories": [{{"id": "s3", "why": "max 25 words on why it matters to this reader"}}],
  "weather_note": "one short practical line about weather and air",
  "focus": "one short, practical nudge for the day"
}}
Pick the {want} most relevant stories, local first. Prefer scope=local.
Only pick a scope=fife story if it could clearly affect Fife or Fife schools as a whole.
Do not pick national or other-town stories. Never name children."""]
    return "\n".join(lines)


def _validate(ai, headlines, want):
    by_id = {h["id"]: h for h in headlines}
    stories = []
    for s in ai.get("stories", []) or []:
        h = by_id.get(str(s.get("id", "")).strip())
        if h and h not in [x["src"] for x in stories]:
            stories.append({"src": h, "why": fmt.strip_html(str(s.get("why", "")), 220)})
    summary = [fmt.strip_html(str(b), 200) for b in (ai.get("summary") or []) if str(b).strip()][:3]
    headline = fmt.strip_html(str(ai.get("headline", "")), 110)
    if not headline or not summary or not stories:
        raise ValueError("AI brief missing headline, summary or valid stories")
    return {
        "headline": headline,
        "summary": summary,
        "stories": [{**s["src"], "why": s["why"]} for s in stories[:want]],
        "weather_note": fmt.strip_html(str(ai.get("weather_note", "")), 160),
        "focus": fmt.strip_html(str(ai.get("focus", "")), 160),
    }


def _article_page(ctx, url):
    """Fetch an article page. Google News links are unwrapped to the publisher URL first."""
    urls = []
    for candidate in (canonical_news_url(url or ""), url):
        if candidate and candidate not in urls:
            urls.append(candidate)
    last_err = None
    for candidate in urls:
        for attempt in range(2):
            try:
                return ctx.get_bytes(candidate, timeout=20, headers=BROWSER).decode("utf-8", "replace")
            except Exception as e:
                last_err = e
                ctx.log(f"article {candidate} failed (attempt {attempt + 1}): {e}")
                if attempt == 0:
                    _time.sleep(2)
    if last_err:
        ctx.log(f"article {url} failed: {last_err}")
    return None


def _usable_detail(text, title, publisher=""):
    """Keep a paragraph only when it says more than the headline."""
    text = (text or "").strip()
    if not text or is_repeat_of_title(text, title, extra=publisher) or BOILER_RE.search(text):
        return ""
    return text


def _when(ctx, it, published):
    if published:
        return published.astimezone(ctx.now.tzinfo).strftime(STORY_DATE_FMT)
    if it.get("age_h") is not None:
        return datetime.fromtimestamp(ctx.now.timestamp() - it["age_h"] * 3600, ctx.now.tzinfo).strftime(STORY_DATE_FMT)
    return ""


def _budget(it):
    """Characters of report text under a headline. School threats get more room so
    the page can say what the school or council actually told parents."""
    return 360 if is_school_incident(it.get("title", ""), it.get("summary", "")) else 200


def add_details(ctx, headlines, shown=None, look_at=8):
    """Give the top stories a short paragraph copied from the report itself.

    Order of sources: the article page (JSON-LD body or its <p> text), then the
    paragraph the last published brief had for the same link (a page that 403'd
    this time), then the feed's own description if it says more than the title.
    Stories with no text at all move below the ones that have it, so the page
    shows detail under every top story instead of bare headlines.
    """
    shown = shown or SHOWN_STORIES
    prev = {} if ctx.demo else {
        it.get("link"): it for it in ((ctx.previous_json("data/morning_brief.json") or {}).get("stories") or [])
        if it.get("detail")}
    with_detail, without = [], []
    for it in headlines:
        if len(with_detail) >= shown or len(with_detail) + len(without) >= look_at:
            without.append(it)
            continue
        detail, src, published = "", "", None
        it = {**it}
        publisher = it.get("publisher") or ""
        if not ctx.demo and it.get("link"):
            page = _article_page(ctx, it["link"])
            if page:
                art = extract(page)
                published = art["published"]
                detail = _usable_detail(
                    summarise(art["paragraphs"], it["title"], budget=_budget(it)),
                    it["title"], publisher)
                if not detail:
                    detail = _usable_detail(og_description(page), it["title"], publisher)
                    if detail:
                        detail = summarise([detail], it["title"], budget=_budget(it)) or detail
                src = "article" if detail else ""
                if not it.get("image"):
                    image = og_image_url(page, base=it.get("link") or "")
                    if image:
                        it["image"] = image
        if it.get("link") in prev:
            earlier = prev[it["link"]]
            if not detail:
                prev_detail = _usable_detail(earlier["detail"], it["title"], publisher)
                if prev_detail:
                    detail, src = prev_detail, "previous brief (article page failed this run)"
            if not it.get("image") and earlier.get("image"):
                it["image"] = earlier["image"]
            if not it.get("photo") and earlier.get("photo"):
                it["photo"] = earlier["photo"]
        feed_text = (it.get("summary") or "").strip()
        if not detail:
            # Google News descriptions often repeat the headline plus the publisher.
            # Never use a duplicate; prefer no summary to showing the title twice.
            if _usable_detail(feed_text, it["title"], publisher):
                summarized = summarise([feed_text], it["title"])
                detail = _usable_detail(summarized or "", it["title"], publisher)
                if detail:
                    src = "feed description"
        it = {**it, "detail": detail, "detail_from": src, "when": _when(ctx, it, published)}
        (with_detail if detail else without).append(it)
        if not detail:
            ctx.log(f"morning_brief: no article text for {it['title']!r}")
        else:
            ctx.log(f"morning_brief: detail from {src} for {it['title']!r}")
    return with_detail + without


def _ensure_carried_big_event(brief, headlines, shown=SHOWN_STORIES):
    """If a big event from the last few days was squeezed out, give it a short slot."""
    stories = list(brief.get("stories") or [])
    if any(_carried_big(s) for s in stories):
        return brief
    used = {s.get("id") for s in stories}
    carried = next((h for h in headlines if _carried_big(h) and h.get("id") not in used), None)
    if not carried:
        return brief
    if "why" not in carried:
        carried = {**carried, "why": (carried.get("detail") or carried.get("summary") or "")[:200]}
    if len(stories) >= shown:
        stories = stories[: shown - 1] + [carried]
    else:
        stories.append(carried)
    notes = [n for n in (brief.get("fife_notes") or []) if n.get("id") != carried.get("id")]
    return {**brief, "stories": stories, "fife_notes": notes}


def _fallback(headlines, weather, want):
    w = ""
    if weather:
        w = (f"{weather['now']['label']}, {weather['today']['low']}–{weather['today']['high']}°C, "
             f"rain {weather['today']['rain']}%. {what_to_wear(weather)}.")
    # headlines are already in rank order (school incidents, A92, weather first).
    main = headlines[:SHOWN_STORIES]
    notes = headlines[SHOWN_STORIES:SHOWN_STORIES + 2]
    if any(h.get("scope") == "local" for h in main):
        headline = "Today around Levenmouth"
    elif any(h.get("scope") == "fife" for h in main):
        headline = "Today in Fife"
    else:
        headline = "Today's local paper"
    return {
        "headline": headline,
        # No bullet list: without AI it only repeated the top stories.
        "summary": [],
        "stories": [{**h, "why": h["summary"][:200]} for h in main],
        "fife_notes": notes,
        "weather_note": w,
        "focus": "",
    }


SLACK_MINUTES = 20   # scheduled runs drift; a brief this close to refresh_hours old counts as due


def _age_minutes(ctx, prev: dict) -> float | None:
    """Minutes since a published brief was written (older briefs only have date + generated_at)."""
    ts = prev.get("generated_epoch")
    if ts is None:
        try:
            ts = datetime.strptime(f"{prev['date']} {prev['generated_at']}", "%Y-%m-%d %H:%M") \
                .replace(tzinfo=ctx.now.tzinfo).timestamp()
        except (KeyError, TypeError, ValueError):
            return None
    return (ctx.now.timestamp() - float(ts)) / 60


def _finish(ctx, data):
    """Attach Kindle note fields and story thumbnails. Photo failures are ignored."""
    try:
        attach_story_photos(ctx, (data or {}).get("stories") or [])
    except Exception as exc:
        ctx.log(f"story photos skipped ({type(exc).__name__})")
    return data



def _weather_for_page(weather):
    """The fields the template draws: now, today, aqi, and a paper weather icon."""
    if not weather:
        return None
    return attach_paper_weather_icon({
        "now": weather.get("now") or {},
        "today": weather.get("today") or {},
        "aqi": weather.get("aqi") or {},
    })


def fetch(ctx):
    message_fields = kindle_fields(load_kindle_message(ctx))
    if ctx.mode == "refresh":
        prev = ctx.previous_json("data/morning_brief.json")
        quiet_until = time.fromisoformat(str(ctx.settings.get("quiet_until", "06:00")))
        if prev and ctx.now.time() < quiet_until:
            ctx.log(f"morning_brief: before {quiet_until:%H:%M}, keeping the brief from {prev.get('date')} {prev.get('generated_at')}")
            return _finish(ctx, {**prev, **message_fields})
        hours = float(ctx.settings.get("refresh_hours", 3) or 0)
        age = _age_minutes(ctx, prev) if prev and prev.get("date") == ctx.today else None
        if age is not None and (hours <= 0 or age < hours * 60 - SLACK_MINUTES):
            ctx.log(f"morning_brief: reusing the brief from {prev.get('generated_at')}")
            return _finish(ctx, {**prev, **message_fields})
        ctx.log("morning_brief: no brief for today yet, generating one" if age is None
                else f"morning_brief: last brief is {age / 60:.1f} h old, writing a fresh one")

    headlines = add_details(ctx, collect_headlines(ctx))
    weather, markets = ctx.usable("weather_aqi"), None
    if weather:
        weather = {**weather, "wear": weather.get("wear") or what_to_wear(weather)}
    want = int(ctx.cfg.get("ai", {}).get("stories", 5))
    if not headlines:
        return _finish(ctx, {"available": bool(weather), "date": ctx.today, "ai": False, "model": None,
                "countdown": countdown(ctx.now.date()), "wear": what_to_wear(weather),
                "weather": _weather_for_page(weather),
                **countdown_fields(ctx),
                **_fallback([], weather, want), **message_fields})

    if ctx.demo:
        ai, model = ctx.fixture("llm_brief.json"), "demo/fixture"
    else:
        ai, model = llm.generate_json(ctx, SYSTEM, _prompt(ctx, headlines, weather, markets))
    brief = None
    if ai:
        try:
            brief = _validate(ai, headlines, want)
        except ValueError as e:
            ctx.log(f"morning_brief: AI output rejected ({e}); using fallback")
    used_ai = brief is not None
    brief = brief or _fallback(headlines, weather, want)
    if "fife_notes" not in brief:
        used_ids = {s.get("id") for s in brief.get("stories") or []}
        brief["fife_notes"] = [h for h in headlines if h.get("scope") == "fife" and h.get("id") not in used_ids][:2]
    brief = _ensure_carried_big_event(brief, headlines)
    return _finish(ctx, {
        "available": True,
        "date": ctx.today,
        "date_long": ctx.now.strftime("%A, %d %B %Y"),
        "generated_at": ctx.now.strftime("%H:%M"),
        "generated_epoch": int(ctx.now.timestamp()),
        "pub_date": format_datetime(ctx.now),
        "ai": used_ai,
        "model": model if used_ai else None,
        "markets": [],
        "countdown": countdown(ctx.now.date()),
        "date_short": ctx.now.strftime("%a %-d %b"),
        "wear": what_to_wear(weather),
        **countdown_fields(ctx),
        **brief,
        **message_fields,
        "weather": _weather_for_page(weather),
    })


def publish(ctx, data, site_dir: Path):
    """Write the KOReader feed (brief.xml) and the dated archive pages."""
    write_feed(ctx, data, site_dir)


def tile(data):
    """Summary for the Kindle Hub card on Bookshelf's home screen."""
    stories = data.get("stories") or []
    text = data["headline"] if data.get("ai") else (stories[0]["title"] if stories else data.get("headline"))
    when = date.fromisoformat(data["date"]).strftime("%a %-d %b") if data.get("date") else ""
    return {
        "heading": f"Levenmouth paper · {when}" if when else "Levenmouth paper",
        "text": text,
        "context": f"{len(stories)} stories" if stories else None,
    }

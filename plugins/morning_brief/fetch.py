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

from core import fmt, llm
from core.feed import write_feed
from core.localnews import partition

SYSTEM = (
    "You write a crisp morning brief for one reader, read on a small e-ink screen. "
    "Plain words, no hype, no emojis. Only use the stories you are given and refer to them by id; "
    "never invent facts, numbers or links. Reply with a single JSON object and nothing else."
)


FT_NEWS_URL = "https://www.fifetoday.co.uk/news"
FT_SKIP_PATH = ("/sport/", "/football/", "/rugby/", "/lifestyle/", "/recommended/",
                "/read-this/", "/must-read/", "/in-pictures/")
METOFFICE_FIFE = "https://www.metoffice.gov.uk/public/data/PWSCache/WarningsRSS/Region/ta"


def collect_fifetoday_news(ctx):
    """Fife Today's /rss feed is often only sport and car reviews. The public
    /news page has the actual Fife stories (title and link only)."""
    items, seen = [], set()
    try:
        html = ctx.get_bytes(FT_NEWS_URL, timeout=20).decode("utf-8", "replace")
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
        items.append({"source": "Fife Today", "title": title, "link": href, "summary": ""})
        if len(items) >= 18:
            break
    ctx.log(f"Fife Today news page: {len(items)} stories")
    return items


def collect_metoffice(ctx):
    try:
        parsed = feedparser.parse(ctx.get_bytes(METOFFICE_FIFE, timeout=20))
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
        })
    return items



def collect_headlines(ctx):
    per_feed = int(ctx.cfg.get("max_headlines_per_feed", 12))
    items = []
    for feed in ctx.cfg.get("feeds", []):
        try:
            raw = ctx.fixture(f"feed_{feed['name'].lower().replace(' ', '_')}.xml") if ctx.demo \
                else ctx.get_bytes(feed["url"], timeout=20)
            parsed = feedparser.parse(raw)
        except Exception as e:
            ctx.log(f"feed {feed['name']} failed: {e}")
            continue
        for entry in parsed.entries[:per_feed]:
            title = fmt.strip_html(entry.get("title", ""))
            if not title:
                continue
            items.append({
                "source": feed["name"],
                "title": title,
                "link": entry.get("link", ""),
                "summary": fmt.strip_html(entry.get("summary", ""), 280),
            })
    if not ctx.demo:
        items.extend(collect_fifetoday_news(ctx))
        items.extend(collect_metoffice(ctx))
    # Interleave sources so one busy feed doesn't crowd out the rest.
    by_source = {}
    for it in items:
        by_source.setdefault(it["source"], []).append(it)
    mixed = []
    while any(by_source.values()):
        for src in list(by_source):
            if by_source[src]:
                mixed.append(by_source[src].pop(0))
    local, fife = partition(mixed)

    def _rank(it):
        blob = f"{it.get('title','')} {it.get('summary','')}".lower()
        src = it.get("source", "")
        if any(k in blob for k in ("school", "nursery", "nurseries", "a92", "a915", "a955")):
            return 0
        if src in ("BBC Scotland", "BBC Edinburgh East & Fife", "Met Office") and any(
            k in blob for k in ("weather warning", "flood", "storm", "heavy rain",
                                "yellow warning", "amber warning", "red warning", "travel warning")
        ):
            return 0
        if any(k in blob for k in ("weather warning", "flood", "storm", "heavy rain",
                                  "yellow warning", "amber warning", "red warning")):
            return 1
        if any(k in blob for k in ("nhs", "a&e", "gp", "health", "grit", "winter",
                                  "scotrail", "train", "timetable", "bus")):
            return 2
        return 3

    fife = sorted(fife, key=_rank)
    # Local stories first; a few Fife-wide items may appear as a short note.
    selected, seen = [], set()
    for it in local + fife:
        key = it["title"].casefold()
        if key in seen:
            continue
        seen.add(key)
        selected.append(it)
    for i, it in enumerate(selected, 1):
        it["id"] = f"s{i}"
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


def _fallback(headlines, weather, want):
    w = ""
    if weather:
        w = (f"{weather['now']['label']}, {weather['today']['low']}–{weather['today']['high']}°C, "
             f"rain {weather['today']['rain']}%. AQI {weather['aqi']['value']} ({weather['aqi']['label']}).")
    local = [h for h in headlines if h.get("scope") == "local"]
    fife = [h for h in headlines if h.get("scope") == "fife"]
    main = (local or fife)[:want]
    used = {h["id"] for h in main}
    notes = [h for h in fife if h["id"] not in used][:2]
    if local:
        headline = "Today around Levenmouth"
    elif fife:
        headline = "Today in Fife"
    else:
        headline = "Today's local paper"
    return {
        "headline": headline,
        "summary": [h["title"] for h in main[:3]],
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


def fetch(ctx):
    if ctx.mode == "refresh":
        prev = ctx.previous_json("data/morning_brief.json")
        quiet_until = time.fromisoformat(str(ctx.settings.get("quiet_until", "06:00")))
        if prev and ctx.now.time() < quiet_until:
            ctx.log(f"morning_brief: before {quiet_until:%H:%M}, keeping the brief from {prev.get('date')} {prev.get('generated_at')}")
            return prev
        hours = float(ctx.settings.get("refresh_hours", 3) or 0)
        age = _age_minutes(ctx, prev) if prev and prev.get("date") == ctx.today else None
        if age is not None and (hours <= 0 or age < hours * 60 - SLACK_MINUTES):
            ctx.log(f"morning_brief: reusing the brief from {prev.get('generated_at')}")
            return prev
        ctx.log("morning_brief: no brief for today yet, generating one" if age is None
                else f"morning_brief: last brief is {age / 60:.1f} h old, writing a fresh one")

    headlines = collect_headlines(ctx)
    weather, markets = ctx.usable("weather_aqi"), None
    want = int(ctx.cfg.get("ai", {}).get("stories", 5))
    if not headlines:
        return {"available": bool(weather), "date": ctx.today, "ai": False, "model": None,
                **_fallback([], weather, want)}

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
    return {
        "available": True,
        "date": ctx.today,
        "date_long": ctx.now.strftime("%A, %d %B %Y"),
        "generated_at": ctx.now.strftime("%H:%M"),
        "generated_epoch": int(ctx.now.timestamp()),
        "pub_date": format_datetime(ctx.now),
        "ai": used_ai,
        "model": model if used_ai else None,
        "markets": [],
        **brief,
    }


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

"""Public notices and headlines about Fife / Levenmouth schools and nurseries.

Sources: Fife Council news RSS, BBC Edinburgh East & Fife, Fife Today, and
(when Cloudflare is not blocking) the public Fife Council emergency closures page.
No login-only pages. Headlines only; do not name children.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

import feedparser

from core import fmt
from core.localnews import is_local, is_school, partition

COUNCIL_RSS = "https://www.fife.gov.uk/news/rss/rss-news"
BBC_RSS = "https://feeds.bbci.co.uk/news/scotland/edinburgh_east_and_fife/rss.xml"
FIFE_TODAY_RSS = "https://www.fifetoday.co.uk/rss"
CLOSURES_URL = "https://www.fife.gov.uk/closures"

CLOSURES_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; LevenmouthKindlePaper/1.0; +https://github.com/nv8k8yt6my-beep/kindle-hub)",
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._skip = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        elif tag in {"br", "p", "li", "tr", "h1", "h2", "h3", "h4", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        elif tag in {"p", "li", "tr", "h1", "h2", "h3", "h4", "div"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip == 0:
            self.parts.append(data)


def _plain_html(html: str) -> str:
    p = _TextExtractor()
    try:
        p.feed(html)
        p.close()
    except Exception:
        return ""
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _section_after(text: str, heading: str, stop_headings: list[str]) -> str:
    low = text.lower()
    start = low.find(heading.lower())
    if start < 0:
        return ""
    start += len(heading)
    end = len(text)
    for stop in stop_headings:
        i = low.find(stop.lower(), start)
        if i >= 0:
            end = min(end, i)
    return text[start:end].strip()


def _closure_lines(section: str) -> list[str]:
    lines = []
    for raw in section.splitlines():
        line = re.sub(r"\s+", " ", raw).strip(" -•|\t")
        if len(line) < 8 or len(line) > 200:
            continue
        if re.search(r"just a moment|enable javascript|cloudflare|attention required", line, re.I):
            continue
        if re.search(r"cookie|subscribe|sign in|log in", line, re.I):
            continue
        lines.append(line)
    # De-dupe while keeping order
    seen, out = set(), []
    for line in lines:
        key = line.lower()
        if key not in seen:
            seen.add(key)
            out.append(line)
    return out[:8]


def fetch_closures(ctx) -> dict:
    """Best-effort public closures page. If the site serves a bot challenge, skip it."""
    result = {"available": False, "status": "unavailable", "items": [], "url": CLOSURES_URL}
    try:
        r = ctx.session.get(CLOSURES_URL, headers=CLOSURES_HEADERS, timeout=20)
        r.raise_for_status()
        html = r.text
    except Exception as e:
        ctx.log(f"schools: closures page failed: {e}")
        result["status"] = "fetch_failed"
        return result

    if re.search(r"just a moment|cf-browser-verification|attention required", html, re.I):
        ctx.log("schools: closures page returned a bot challenge; skipping")
        result["status"] = "blocked"
        return result
    if "schools and nurseries" not in html.lower():
        ctx.log("schools: closures page did not contain the expected heading; skipping")
        result["status"] = "unexpected"
        return result

    text = _plain_html(html)
    section = _section_after(text, "Schools and nurseries", ["Council facilities", "Latest emergency road"])
    lines = _closure_lines(section)
    # If the council says there are no closures, keep a single clear line.
    if not lines:
        if re.search(r"there are no|no current|no emergency|none reported", section, re.I):
            lines = ["No school or nursery emergency closures are listed right now."]
        else:
            lines = ["The closures page is up, but no school or nursery notices could be read."]

    # Prefer Levenmouth lines first, but keep Fife-wide notices too.
    local = [ln for ln in lines if is_local(ln)]
    other = [ln for ln in lines if ln not in local]
    ordered = local + other
    result.update({"available": True, "status": "ok", "items": ordered[:6]})
    return result


def _feed_items(ctx, name: str, url: str, limit: int = 20) -> list[dict]:
    try:
        raw = ctx.get_bytes(url, timeout=20)
        parsed = feedparser.parse(raw)
    except Exception as e:
        ctx.log(f"schools: feed {name} failed: {e}")
        return []
    items = []
    for entry in parsed.entries[:limit]:
        title = fmt.strip_html(entry.get("title", ""))
        if not title:
            continue
        items.append({
            "source": name,
            "title": title,
            "link": entry.get("link", ""),
            "summary": fmt.strip_html(entry.get("summary", ""), 280),
        })
    return items


def fetch(ctx):
    closures = fetch_closures(ctx)
    raw = []
    raw += _feed_items(ctx, "Fife Council", COUNCIL_RSS)
    raw += _feed_items(ctx, "BBC Edinburgh East & Fife", BBC_RSS)
    raw += _feed_items(ctx, "Fife Today", FIFE_TODAY_RSS)

    # Keep school-related public headlines; partition drops other-town-only items.
    schoolish = [it for it in raw if is_school(it["title"], it["summary"])]
    local, fife = partition(schoolish)

    # If a local headline is not tagged as school but clearly is a local education site
    # (already handled by is_school). Local school stories first.
    stories = local + fife
    # De-dupe by title
    seen, uniq = set(), []
    for it in stories:
        key = it["title"].strip().lower()
        if key not in seen:
            seen.add(key)
            uniq.append(it)

    available = bool(uniq or closures.get("items") or closures.get("status") in {"ok", "blocked", "fetch_failed", "unavailable", "unexpected"})
    empty_reason = ""
    if not uniq and closures.get("status") != "ok":
        empty_reason = "No public school or nursery headlines were found for Levenmouth or Fife today."
    elif not uniq:
        empty_reason = "No public school or nursery headlines were found. Live closures are listed above when available."

    return {
        "available": available,
        "date_long": ctx.now.strftime("%A, %d %B %Y"),
        "closures": closures,
        "local_stories": uniq[:8],  # already local-first
        "local_count": sum(1 for s in uniq if s.get("scope") == "local"),
        "empty_reason": empty_reason if not uniq else "",
        "closures_url": CLOSURES_URL,
    }


def tile(data):
    local_n = data.get("local_count") or 0
    closures = (data.get("closures") or {}).get("items") or []
    if closures and not re.search(r"no school or nursery emergency", closures[0], re.I):
        text = closures[0]
    elif data.get("local_stories"):
        text = data["local_stories"][0]["title"]
    else:
        text = "No new school notices"
    return {
        "heading": "Schools & nurseries",
        "text": text,
        "context": f"{local_n} local stories" if local_n else None,
    }

"""Personal and Gazette countdowns for the Kindle paper.

Reads countdowns.json from the private fife-notes-data repo the same way
the Kindle note does (GitHub Contents API, no Grok usage). Built-in entries
from config.yaml are merged in. Yearly items roll over the day after they
happen; one-off items disappear once the date has passed.
"""
from __future__ import annotations

import base64
import calendar
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .context import ROOT

OWNER = "conngrok"
REPO = "fife-notes-data"
REMOTE_PATH = "countdowns.json"
BRANCH = "main"
CACHE_PATH = ROOT / "build" / "countdowns_cache.json"
SHOWN = 3

# Titles that refer to the same baby due date (Gazette has "BABY" / "baby sprog").
_BABY_RE = re.compile(r"\b(?:spog|sprog|baby)\b", re.I)


def _safe_date(year: int, month: int, day: int) -> date:
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last))


def parse_ymd(raw: Any) -> date | None:
    text = str(raw or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def is_yearly(item: dict) -> bool:
    repeat = str(item.get("repeat") or item.get("recurs") or "").casefold().strip()
    return repeat in {"yearly", "year", "annual", "annually"}


def next_occurrence(item: dict, today: date) -> date | None:
    """The next date this countdown should show, or None if it is a passed one-off."""
    start = parse_ymd(item.get("date"))
    if not start:
        return None
    if is_yearly(item):
        occ = _safe_date(today.year, start.month, start.day)
        if occ < today:
            occ = _safe_date(today.year + 1, start.month, start.day)
        return occ
    return start if start >= today else None


def format_countdown(name: str, days: int) -> str:
    name = (name or "").strip() or "Countdown"
    if days == 0:
        return f"Today is {name}"
    if days == 1:
        return f"{name} is tomorrow"
    return f"{days} days to {name}"


def _title_key(title: str) -> str:
    t = re.sub(r"[^a-z0-9]+", " ", (title or "").casefold()).strip()
    if _BABY_RE.search(t):
        return "baby-due"
    if "maeve" in t:
        return "maeve-birthday"
    return t


def upcoming(items: list[dict], today: date, limit: int = SHOWN) -> list[dict]:
    """Upcoming countdowns, soonest first. Yearly items have already rolled over."""
    seen = set()
    out: list[dict] = []
    ranked: list[tuple[int, date, dict]] = []
    for item in items:
        if item.get("deletedAt"):
            continue
        when = next_occurrence(item, today)
        if when is None:
            continue
        ranked.append(((when - today).days, when, item))
    ranked.sort(key=lambda row: (row[0], (row[2].get("title") or "").casefold()))
    for days, when, item in ranked:
        title = (item.get("title") or "").strip()
        key = _title_key(title)
        if not title or key in seen:
            continue
        seen.add(key)
        out.append({
            "title": title,
            "date": when.isoformat(),
            "days": days,
            "repeat": "yearly" if is_yearly(item) else "",
            "label": format_countdown(title, days),
        })
        if len(out) >= limit:
            break
    return out


def labels(items: list[dict], today: date, limit: int = SHOWN) -> list[str]:
    return [it["label"] for it in upcoming(items, today, limit=limit)]


def config_items(cfg: dict | None) -> list[dict]:
    raw = (cfg or {}).get("countdowns") or []
    out = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title or not parse_ymd(item.get("date")):
            continue
        out.append({
            "id": str(item.get("id") or f"config-{i}"),
            "title": title,
            "date": str(item.get("date")).strip(),
            "repeat": "yearly" if is_yearly(item) else "",
            "deletedAt": None,
            "source": "config",
        })
    return out


def parse_doc(doc: Any) -> list[dict]:
    if isinstance(doc, dict):
        raw = doc.get("countdowns")
    elif isinstance(doc, list):
        raw = doc
    else:
        return []
    items = []
    for item in raw or []:
        if not isinstance(item, dict) or item.get("deletedAt"):
            continue
        title = str(item.get("title") or "").strip()
        if not title or not parse_ymd(item.get("date")):
            continue
        items.append({
            "id": str(item.get("id") or title),
            "title": title,
            "date": str(item.get("date")).strip(),
            "repeat": "yearly" if is_yearly(item) else "",
            "deletedAt": None,
            "source": item.get("source") or "remote",
        })
    return items


def merge_items(*groups: list[dict]) -> list[dict]:
    """Earlier groups win when two entries are the same event (e.g. Spog / BABY)."""
    seen = set()
    out = []
    for group in groups:
        for item in group:
            key = _title_key(item.get("title") or "")
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(item)
    return out


def _token() -> str:
    for key in ("NOTES_SYNC_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        val = (os.environ.get(key) or "").strip()
        if val:
            return val
    for name in ("notes_sync_token", "gh_token"):
        path = Path.home() / ".config/conngrok" / name
        try:
            val = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if val:
            return val
    return ""


def _headers(token: str) -> dict:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "Cache-Control": "no-store",
    }


def read_override(path: str | os.PathLike | None = None) -> list[dict] | None:
    raw_path = str(path or os.environ.get("COUNTDOWNS_PATH") or "").strip()
    if not raw_path:
        return None
    file = Path(raw_path)
    if not file.is_file():
        return None
    try:
        return parse_doc(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def read_cache(path: Path | None = None) -> list[dict] | None:
    file = path or CACHE_PATH
    if not file.is_file():
        return None
    try:
        return parse_doc(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def write_cache(items: list[dict], path: Path | None = None) -> None:
    file = path or CACHE_PATH
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps({"version": 1, "countdowns": items}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8",
    )


def fetch_remote(ctx) -> list[dict] | None:
    """Return remote countdowns, [] if the file is missing, or None on failure."""
    token = _token()
    if not token:
        if ctx:
            ctx.log("countdowns: no token, skipping remote fetch")
        return None
    url = (
        f"https://api.github.com/repos/{OWNER}/{REPO}"
        f"/contents/{REMOTE_PATH}?ref={BRANCH}"
    )
    try:
        session = ctx.session
        response = session.get(url, headers=_headers(token), timeout=20)
        if response.status_code == 404:
            if ctx:
                ctx.log("countdowns: none saved yet")
            return []
        response.raise_for_status()
        payload = response.json()
        raw = base64.b64decode(str(payload.get("content") or "").encode("ascii"), validate=False)
        return parse_doc(json.loads(raw.decode("utf-8")))
    except Exception as exc:
        if ctx:
            ctx.log(f"countdowns: fetch failed ({type(exc).__name__})")
        return None


def load_items(ctx) -> list[dict]:
    """Config entries first (Maeve, Spog), then Gazette countdowns, minus duplicates."""
    builtin = config_items(getattr(ctx, "cfg", None) or {})
    override = read_override()
    if override is not None:
        if ctx:
            ctx.log("countdowns: using local override")
        return merge_items(builtin, override)

    if ctx is not None and getattr(ctx, "demo", False):
        return merge_items(builtin, read_cache() or [])

    remote = fetch_remote(ctx)
    if remote is not None:
        write_cache(remote)
        if ctx:
            ctx.log(f"countdowns: {len(remote)} from Gazette data repo")
        return merge_items(builtin, remote)

    cached = read_cache()
    if cached is not None:
        if ctx:
            ctx.log("countdowns: reusing last known Gazette list")
        return merge_items(builtin, cached)

    return builtin


def fields(ctx) -> dict:
    today = ctx.now.date() if ctx and getattr(ctx, "now", None) else date.today()
    items = upcoming(load_items(ctx), today)
    return {"event_countdowns": [it["label"] for it in items], "event_countdown_items": items}

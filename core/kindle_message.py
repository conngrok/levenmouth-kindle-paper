"""Connor's note from The Fife Gazette, shown at the top of the Levenmouth Kindle paper.

Fetched from the private fife-notes-data repo. A local file override
(KINDLE_MESSAGE_PATH) is for previews and tests only — never write a sample
to the real data repo. If the fetch fails, the last known message is reused.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

from .context import ROOT

KINDLE_MESSAGE_MAX = 200
KINDLE_OWNER = "conngrok"
KINDLE_REPO = "fife-notes-data"
KINDLE_PATH = "kindle_message.json"
KINDLE_BRANCH = "main"
CACHE_PATH = ROOT / "build" / "kindle_message_cache.json"


def normalise_kindle_text(raw: Any, max_len: int = KINDLE_MESSAGE_MAX) -> str:
    text = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.replace("\t", " ").rstrip() for line in text.split("\n")]
    # Collapse runs of blank lines to a single blank line, then trim edges.
    compact: list[str] = []
    blank = False
    for line in lines:
        if line.strip():
            compact.append(" ".join(line.split()))
            blank = False
        elif compact and not blank:
            compact.append("")
            blank = True
    text = "\n".join(compact).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def parse_kindle_message(doc: Any) -> dict:
    if not isinstance(doc, dict):
        doc = {}
    return {
        "text": normalise_kindle_text(doc.get("text")),
        "updatedAt": str(doc.get("updatedAt") or ""),
    }


def kindle_fields(doc: dict | None) -> dict:
    parsed = parse_kindle_message(doc)
    return {
        "kindle_message": parsed["text"],
        "kindle_message_updated": parsed["updatedAt"],
    }


def read_override(path: str | os.PathLike | None = None) -> dict | None:
    raw_path = str(path or os.environ.get("KINDLE_MESSAGE_PATH") or "").strip()
    if not raw_path:
        return None
    file = Path(raw_path)
    if not file.is_file():
        return None
    try:
        return parse_kindle_message(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def read_cache(path: Path | None = None) -> dict | None:
    file = path or CACHE_PATH
    if not file.is_file():
        return None
    try:
        return parse_kindle_message(json.loads(file.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def write_cache(doc: dict, path: Path | None = None) -> None:
    file = path or CACHE_PATH
    file.parent.mkdir(parents=True, exist_ok=True)
    parsed = parse_kindle_message(doc)
    file.write_text(json.dumps(parsed, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _github_headers(token: str) -> dict:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "Cache-Control": "no-store",
    }


def fetch_remote(ctx) -> dict | None:
    """Return the remote message, an empty message if the file is missing, or None on failure.

    Never logs the token or the Authorization header.
    """
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if not token:
        if ctx:
            ctx.log("kindle_message: no GH_TOKEN, skipping remote fetch")
        return None
    url = (
        f"https://api.github.com/repos/{KINDLE_OWNER}/{KINDLE_REPO}"
        f"/contents/{KINDLE_PATH}?ref={KINDLE_BRANCH}"
    )
    try:
        session = ctx.session
        response = session.get(url, headers=_github_headers(token), timeout=20)
        if response.status_code == 404:
            if ctx:
                ctx.log("kindle_message: none saved yet")
            return parse_kindle_message({"text": "", "updatedAt": ""})
        response.raise_for_status()
        payload = response.json()
        raw = base64.b64decode(str(payload.get("content") or "").encode("ascii"), validate=False)
        return parse_kindle_message(json.loads(raw.decode("utf-8")))
    except Exception as exc:
        if ctx:
            ctx.log(f"kindle_message: fetch failed ({type(exc).__name__})")
        return None


def _from_previous_brief(ctx) -> dict | None:
    if not ctx or ctx.demo:
        return None
    try:
        prev = ctx.previous_json("data/morning_brief.json")
    except Exception:
        prev = None
    if not isinstance(prev, dict):
        return None
    text = prev.get("kindle_message") or prev.get("kindle_message_text") or ""
    updated = prev.get("kindle_message_updated") or ""
    if not str(text).strip():
        return None
    if ctx:
        ctx.log("kindle_message: reusing message from last brief")
    return parse_kindle_message({"text": text, "updatedAt": updated})


def load_kindle_message(ctx) -> dict:
    override = read_override()
    if override is not None:
        if ctx:
            ctx.log("kindle_message: using local override")
        write_cache(override)
        return override

    # Demo builds should not need a GitHub token.
    if ctx is not None and getattr(ctx, "demo", False):
        cached = read_cache()
        return cached or parse_kindle_message({})

    remote = fetch_remote(ctx)
    if remote is not None:
        write_cache(remote)
        return remote

    cached = read_cache()
    if cached is not None:
        if ctx:
            ctx.log("kindle_message: reusing last known message")
        return cached

    prev = _from_previous_brief(ctx)
    if prev is not None:
        write_cache(prev)
        return prev

    return parse_kindle_message({})

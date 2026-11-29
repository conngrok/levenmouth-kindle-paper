"""Pull a short, faithful paragraph from a public news article. No AI.

Sentences are copied from the article itself (JSON-LD articleBody, or the <p>
text inside the article). Nothing is reworded: the paragraph is the first
sentences that add something beyond the headline, cut at a sentence end.
"""
from __future__ import annotations

import html as html_lib
import json
import re
from datetime import datetime

# Paragraphs that are site furniture, not the report.
BOILER_RE = re.compile(
    r"sign up|newsletter|subscribe|subscription|cookie|share this|share on|related|"
    r"read more|most popular|advert|follow us|copyright|©|image caption|image source|"
    r"getty images|pic:|\| pic|click here|download the app|terms of service|privacy policy|"
    r"javascript|skip to content|bbc homepage|accessibility help|your account|"
    r"news you can trust|our services are now back online|listen to this article|"
    r"watch:|video caption|media caption|follow bbc|^published\b",
    re.I,
)
CODEY_RE = re.compile(r"[{};=]|\bvar\b|function\s*\(|https?://")
SENT_RE = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"”’']))\s+(?=[\"“‘'A-Z0-9£])")
WORD_RE = re.compile(r"[a-z0-9]+")
STOP = set("the a an of to in on for and or is are was were be has have had with at by from as "
           "that this it its after over into than more new says said will".split())


def _clean(text: str) -> str:
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,;:!?’”)])", r"\1", text)
    # Fife Today glues "Published 27th Nov 2026, 16:18 GMT" onto the first paragraph.
    text = re.sub(r"^Published \d{1,2}\w{2} \w{3} \d{4}, \d{1,2}:\d{2} \w{2,4}\s*", "", text)
    return text


def _ld_objects(page: str):
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            x = stack.pop(0)
            if isinstance(x, dict):
                if "@graph" in x and isinstance(x["@graph"], list):
                    stack.extend(x["@graph"])
                yield x


def _region(page: str) -> str:
    """The article part of the page, so menus, 'most popular' and footers are left out."""
    for start_pat, end_pat in (
        (r"<article\b", r"</article>"),
        (r'class="[^"]*(?:article-content|article-body|js-article-page|story-body|entry-content)[^"]*"',
         r"<footer\b|</main>"),
        (r"<main\b", r"</main>"),
    ):
        s = re.search(start_pat, page, re.I)
        if not s:
            continue
        e = re.search(end_pat, page[s.end():], re.I)
        return page[s.start(): s.end() + (e.start() if e else len(page))]
    return page


def _ok_para(p: str) -> bool:
    return len(p) >= 40 and not BOILER_RE.search(p) and not CODEY_RE.search(p)


def extract(page: str) -> dict:
    """{'paragraphs': [...], 'published': datetime|None} from an article page."""
    published, body = None, None
    for x in _ld_objects(page):
        t = x.get("@type")
        types = t if isinstance(t, list) else [t]
        if not any(str(t).endswith("Article") or t == "Report" for t in types):
            continue
        if not published and x.get("datePublished"):
            try:
                published = datetime.fromisoformat(str(x["datePublished"]).replace("Z", "+00:00"))
            except ValueError:
                pass
        if not body and x.get("articleBody"):
            body = _clean(str(x["articleBody"]))
    if body and len(body) > 80:
        paras = [body]
    else:
        region = _region(re.sub(r"<(script|style|noscript|nav|aside|form|figure|figcaption)\b.*?</\1>",
                                " ", page, flags=re.S | re.I))
        paras = [_clean(m.group(1)) for m in re.finditer(r"<p\b[^>]*>(.*?)</p>", region, re.S | re.I)]
        paras = [p for p in paras if _ok_para(p)]
    if not published:
        m = re.search(r'article:published_time"\s+content="([^"]+)"', page)
        if m:
            try:
                published = datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
            except ValueError:
                pass
    return {"paragraphs": paras, "published": published}


def _words(s: str) -> set[str]:
    return {w for w in WORD_RE.findall(s.lower()) if w not in STOP}


def sentences(paras: list[str]) -> list[str]:
    out = []
    for p in paras:
        out += [s.strip() for s in SENT_RE.split(p) if s.strip()]
    return out


def summarise(paras: list[str], title: str, budget: int = 220) -> str:
    """First sentences of the report that say more than the headline, up to `budget` chars.

    Sentences are copied as written. If even the first useful sentence is longer
    than the budget it is cut at a word and ends with an ellipsis.
    """
    tw = _words(title)
    picked, used = [], 0
    sents = sentences(paras)

    def overlap(s):
        w = _words(s)
        return len(w & tw) / len(w) if w else 1.0

    # A lead that mostly restates the headline wastes the space; skip it when
    # the report has other sentences to show.
    if len(sents) > 1 and overlap(sents[0]) >= 0.4:
        sents = sents[1:]
    for s in sents:
        if not _ok_para(s) and len(s) < 40:
            continue
        if BOILER_RE.search(s) or CODEY_RE.search(s):
            continue
        if overlap(s) >= 0.6:
            continue   # mostly repeats the headline
        if picked and used + 1 + len(s) > budget:
            if used < budget * 0.6:
                # Too little so far: take the start of the next sentence, cut at a word.
                room = budget - used - 1
                cut = s[:room].rsplit(" ", 1)[0].rstrip(",;:—-")
                if len(cut) > 30:
                    picked.append(cut + "…")
            break
        picked.append(s)
        used += len(s) + 1
        if used >= budget:
            break
    text = " ".join(picked)
    if len(text) > budget:
        text = text[:budget].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"
    return text

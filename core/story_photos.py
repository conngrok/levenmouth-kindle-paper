"""Story thumbnails for the Kindle paper: RSS / og:image, converted to 16-grey e-ink thumbs.

Failures are ignored so a missing or broken image never breaks the build.
Only the top one or two stories get a thumbnail, to keep the 600x800 page readable.
"""
from __future__ import annotations

import base64
import io
import re
from typing import Any
from urllib.parse import urljoin

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

THUMB_SIZE = (120, 80)
PHOTO_STORIES = 2
MAX_BYTES = 2_000_000
MIN_SOURCE = 60

SKIP_IMAGE_RE = re.compile(
    r"(1x1|pixel|spacer|sprite|gravatar|emoji|badge|icon[-_./]|logo[-_./]|tracking|doubleclick|scorecard)",
    re.I,
)
BBC_SIZE_RE = re.compile(r"/ace/standard/\d+/")
OG_IMAGE_RE = re.compile(
    r'<meta[^>]+(?:property|name)=[\'"](?:og:image(?::secure_url)?|twitter:image)[\'"][^>]+content=[\'"]([^\'"]+)[\'"]',
    re.I,
)
OG_IMAGE_RE_SWAP = re.compile(
    r'<meta[^>]+content=[\'"]([^\'"]+)[\'"][^>]+(?:property|name)=[\'"](?:og:image(?::secure_url)?|twitter:image)[\'"]',
    re.I,
)
IMG_SRC_RE = re.compile(r"<img[^>]+?(?:src|data-src)=['\"]([^'\"]+)['\"]", re.I)

IMAGE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0 Safari/537.36",
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.9",
}


def upgrade_image_url(url: str) -> str:
    """Prefer a crisper BBC ichef size when the feed only offered 240px."""
    if "ichef.bbci.co.uk" in url and "/ace/standard/" in url:
        return BBC_SIZE_RE.sub("/ace/standard/800/", url)
    return url


def _clean_url(url: Any, base: str = "") -> str:
    url = str(url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        url = "https:" + url
    if base:
        url = urljoin(base, url)
    if not url.startswith("http://") and not url.startswith("https://"):
        return ""
    if SKIP_IMAGE_RE.search(url):
        return ""
    return upgrade_image_url(url.split("#", 1)[0])


def _add_candidate(found: list, url: Any, width: int = 0, height: int = 0, score: int = 0, base: str = "") -> None:
    cleaned = _clean_url(url, base)
    if not cleaned:
        return
    if width and width < MIN_SOURCE:
        return
    if height and height < MIN_SOURCE:
        return
    found.append({"url": cleaned, "score": score + int(width or 0)})


def _int(value: Any) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def rss_image_url(entry: Any, base: str = "") -> str:
    """Best image on a feedparser entry (media:thumbnail, media:content, enclosure, img in HTML)."""
    found: list[dict] = []
    if not isinstance(entry, dict):
        try:
            entry = dict(entry)
        except Exception:
            return ""

    for thumb in entry.get("media_thumbnail") or []:
        if isinstance(thumb, dict):
            _add_candidate(found, thumb.get("url") or thumb.get("href"),
                           _int(thumb.get("width")), _int(thumb.get("height")), 40, base)

    for content in entry.get("media_content") or []:
        if not isinstance(content, dict):
            continue
        typ = str(content.get("type") or "").lower()
        medium = str(content.get("medium") or "").lower()
        if medium in {"video", "audio"} or typ.startswith("video/") or typ.startswith("audio/"):
            continue
        if typ and not typ.startswith("image/") and medium and medium != "image":
            continue
        _add_candidate(found, content.get("url") or content.get("href"),
                       _int(content.get("width")), _int(content.get("height")), 80, base)

    for enc in entry.get("enclosures") or entry.get("links") or []:
        if not isinstance(enc, dict):
            continue
        typ = str(enc.get("type") or "").lower()
        rel = str(enc.get("rel") or "").lower()
        href = enc.get("href") or enc.get("url")
        if typ.startswith("image/") or (rel in {"enclosure", "thumbnail"} and not typ.startswith("video/") and not typ.startswith("audio/")):
            _add_candidate(found, href, _int(enc.get("width")), _int(enc.get("height")), 50, base)

    html_chunks = [str(entry.get("summary") or ""), str(entry.get("description") or ""),
                   str((entry.get("content") or [{}])[0].get("value") if entry.get("content") else "")]
    for src in IMG_SRC_RE.findall("\n".join(html_chunks)):
        _add_candidate(found, src, score=10, base=base)

    if not found:
        return ""
    found.sort(key=lambda c: c["score"], reverse=True)
    return found[0]["url"]


def og_image_url(html: str, base: str = "") -> str:
    if not html:
        return ""
    match = OG_IMAGE_RE.search(html) or OG_IMAGE_RE_SWAP.search(html)
    return _clean_url(match.group(1) if match else "", base)


GREYS_16 = tuple(min(255, i * 17) for i in range(16))  # 0, 17, …, 255; matches the page render snap


def _pixel_values(img: Image.Image) -> list[int]:
    if hasattr(img, "get_flattened_data"):
        return list(img.get_flattened_data())
    return list(img.getdata())


def _to_16_grey(img: Image.Image) -> Image.Image:
    """Quantise to 16 evenly spaced greys with no dithering.

    Floyd–Steinberg over a badly built palette was coming out as harsh 1-bit
    speckle on small thumbs. Clean 16-level posterisation stays recognisable
    and matches the final page snap in core/render.py (not 1-bit).
    """
    return img.point(lambda v: int(round(v / 17) * 17))


def eink_thumbnail(raw: bytes, size: tuple[int, int] = THUMB_SIZE) -> Image.Image | None:
    """Centre-cropped, level-stretched 16-grey thumbnail that stays readable on e-ink.

    None if the bytes are not an image. Never dithers to 1-bit.
    """
    if not raw:
        return None
    try:
        img = Image.open(io.BytesIO(raw[:MAX_BYTES]))
        img.load()
        img = ImageOps.exif_transpose(img)
    except Exception:
        return None
    try:
        img = img.convert("RGB")
        if min(img.size) < 40:
            return None
        # Crop to the centre of the frame first, so levels are measured on
        # what will actually be shown.
        img = ImageOps.fit(img, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        img = img.convert("L")
        # Stretch the histogram, then a slight brightness lift and a gamma
        # curve so midtones don't sit too dark on 16-grey e-ink.
        img = ImageOps.autocontrast(img, cutoff=1)
        img = ImageEnhance.Brightness(img).enhance(1.12)
        img = img.point(lambda v: int(round(255 * ((v / 255) ** 0.75))))
        img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=2))
        img = ImageOps.autocontrast(img, cutoff=0.4)
        return _to_16_grey(img)
    except Exception:
        return None


def thumbnail_data_uri(raw: bytes, size: tuple[int, int] = THUMB_SIZE) -> str | None:
    img = eink_thumbnail(raw, size=size)
    if img is None:
        return None
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _download(ctx, url: str) -> bytes | None:
    if not url:
        return None
    try:
        raw = ctx.get_bytes(url, timeout=10, headers=IMAGE_HEADERS)
        if not raw:
            return None
        return raw[:MAX_BYTES]
    except Exception as exc:
        if ctx:
            ctx.log(f"story photo download failed ({type(exc).__name__})")
        return None


def attach_story_photos(ctx, stories: list[dict] | None, limit: int = PHOTO_STORIES) -> list[dict]:
    """Add a `photo` data URI to the first `limit` stories that have a usable image.

    Never raises. Stories without a working image are left as they are.
    """
    stories = stories or []
    prev_by_link: dict[str, dict] = {}
    try:
        if ctx and not getattr(ctx, "demo", False):
            prev = ctx.previous_json("data/morning_brief.json") or {}
            for it in (prev.get("stories") or []):
                if it.get("link"):
                    prev_by_link[it["link"]] = it
    except Exception:
        prev_by_link = {}

    for story in stories[: max(0, limit)]:
        if story.get("photo"):
            continue
        try:
            url = story.get("image") or (prev_by_link.get(story.get("link") or "") or {}).get("image") or ""
            raw = _download(ctx, url) if url and ctx and not getattr(ctx, "demo", False) else None
            # Tests and local previews may pass raw image bytes or a file path in image_path.
            if raw is None and story.get("image_bytes"):
                raw = story.get("image_bytes")
            if raw is None and story.get("image_path"):
                try:
                    from pathlib import Path
                    raw = Path(story["image_path"]).read_bytes()
                except Exception:
                    raw = None
            uri = thumbnail_data_uri(raw) if raw else None
            if uri:
                if url:
                    story["image"] = url
                story["photo"] = uri
                if ctx:
                    ctx.log(f"story photo attached for {story.get('title', '')!r}")
                continue
            prev_photo = (prev_by_link.get(story.get("link") or "") or {}).get("photo") or ""
            if isinstance(prev_photo, str) and prev_photo.startswith("data:image/"):
                story["photo"] = prev_photo
                if url:
                    story["image"] = url
        except Exception as exc:
            if ctx:
                ctx.log(f"story photo skipped ({type(exc).__name__})")
            story.pop("photo", None)
    return stories

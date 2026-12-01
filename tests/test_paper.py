"""Run: .venv/bin/python -m pytest tests  (or .venv/bin/python tests/test_paper.py)"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.article import extract, summarise
from core.clothing import what_to_wear
from core.holidays import countdown, easter, next_holiday
from core.localnews import classify
from plugins.morning_brief.fetch import _fresh, _google_news_title, add_details, rank, story_key


def _it(title, source, summary="", age_h=None):
    return {"title": title, "summary": summary, "source": source, "age_h": age_h,
            "scope": classify(title, summary, source)}


def test_sport_dropped():
    assert classify("Raith Rovers boss says side must improve", "", "Fife Today") == "drop"
    assert classify("Arsenal draw with Man City leaves title race open", "", "BBC UK") == "drop"


def test_local_school_threat_kept_and_top():
    it = _it("Levenmouth Academy evacuated after bomb threat", "Fife Today", age_h=3)
    assert it["scope"] == "local"
    assert rank(it) == 0
    it = _it("Pupils sent home as police called to Methil primary school lockdown", "BBC Edinburgh East & Fife")
    assert it["scope"] == "local" and rank(it) == 0


def test_scotland_school_threat_kept():
    it = _it("Statement after threatening messages sent to a number of schools in Scotland", "Fife Council", age_h=50)
    assert it["scope"] == "fife" and rank(it) == 0 and _fresh(it)


def test_stale_storm_below_a92():
    storm = _it("Storm Austen: Fife weather warning issued as delays and disruption expected", "Fife Today", age_h=900)
    a92 = _it("Overnight work starts on stretch of A92 from this weekend", "Fife Today", age_h=1)
    assert a92["scope"] == "fife"
    assert not _fresh(storm) or rank(storm) > rank(a92)


def test_world_routine_dropped():
    for title in ("Taiwan's opposition fends off Beijing critic to hold Taipei mayoralty",
                  "Switzerland votes to ease strict arms export rules",
                  "Harry Styles fan injured after falling from balcony at concert",
                  "Education secretary says curriculum shake-up will help teenagers"):
        assert classify(title, "", "BBC World") == "drop", title


def test_major_world_kept():
    assert classify("Magnitude 8.1 earthquake strikes Japan, tsunami warning issued", "", "BBC World") == "world"
    assert classify("Hundreds killed as cyclone hits Bangladesh", "", "BBC World") == "world"


def test_uk_bills_and_nhs_kept():
    assert classify("Energy price cap to rise in January, Ofgem says", "", "BBC UK") == "world"
    assert classify("Swinney insists Scotland's NHS is safe despite hospital scandal", "", "BBC Scotland") == "world"
    assert classify("DWP deploys extra staff with services still offline after cyber attack", "", "BBC UK") == "world"
    assert classify("Energy bills to rise for households in England only", "", "BBC UK") == "drop"


def test_other_town_routine_dropped():
    assert classify("Dunfermline residents invited to help shape future school catchment areas", "", "Fife Council") == "drop"
    assert classify("Work underway as former Kirkcaldy cinema gets set for demolition", "", "Fife Today") == "drop"


def _w(feels, high, rain, wind=10, label="Cloudy"):
    return {"now": {"temp": feels, "feels": feels, "wind": wind, "label": label},
            "today": {"high": high, "low": high - 5, "rain": rain, "label": label}}


def test_what_to_wear():
    # today's real numbers, 29 Nov 2026: 8° now, feels 5°, 3–9°, rain 96%, wind 17 km/h
    assert what_to_wear({"now": {"temp": 8, "feels": 5, "wind": 17, "label": "Partly cloudy"},
                         "today": {"high": 9, "low": 3, "rain": 96, "label": "Light rain"}}) == "Coat and a waterproof"
    assert what_to_wear(_w(0, 2, 10)) == "Big coat, hat and gloves"
    assert what_to_wear(_w(11, 12, 10)) == "Jumper and a jacket"
    assert what_to_wear(_w(15, 16, 45)) == "A jumper should do, maybe a brolly"
    assert what_to_wear(_w(21, 23, 5)) == "T-shirt weather"
    assert what_to_wear(_w(6, 8, 20, wind=45)) == "Wear a coat, it's windy"


def test_holiday_countdown():
    assert countdown(date(2026, 11, 29)) == "St Andrew's Day is tomorrow"
    assert countdown(date(2026, 11, 30)) == "Today is St Andrew's Day"
    assert next_holiday(date(2026, 12, 1))[1] == "Christmas Day"
    assert countdown(date(2026, 12, 1)) == "24 days to Christmas Day"
    assert countdown(date(2026, 12, 24)) == "Christmas Day is tomorrow"
    assert next_holiday(date(2026, 12, 27))[1] == "Hogmanay"
    assert next_holiday(date(2027, 1, 3))[1] == "Burns Night"
    assert easter(2027) == date(2027, 3, 28)
    assert next_holiday(date(2027, 3, 2)) == (date(2027, 3, 7), "Mother's Day", 5)
    assert next_holiday(date(2027, 6, 1))[1] == "Father's Day"


FIX = Path(__file__).resolve().parent / "fixtures"


def test_school_statement_gets_article_paragraph():
    title = "Statement after threatening messages sent to a number of schools in Scotland"
    art = extract((FIX / "fife_council_school_statement.html").read_text(encoding="utf-8"))
    text = summarise(art["paragraphs"], title, budget=360)
    assert text and text != title
    assert "included all Fife schools" in text
    assert "hoaxes" in text
    assert "cookie" not in text.lower() and "back online" not in text
    # every sentence is copied from the article, not made up
    body = " ".join(art["paragraphs"])
    for sent in text.rstrip("…").split(". "):
        assert sent.strip(". ") in body


def test_summary_skips_headline_restatement():
    paras = ["Forecasters have warned of a risk of flooding and travel disruption as heavy rain hits parts of Scotland.",
             "The Met Office has issued a yellow weather warning from 03:00 on Monday until 20:00 on Tuesday."]
    out = summarise(paras, "Flood risk and travel warning as heavy rain to hit Scotland")
    assert out.startswith("The Met Office")




def test_kindle_message_normalise_and_parse():
    from core.kindle_message import KINDLE_MESSAGE_MAX, kindle_fields, normalise_kindle_text, parse_kindle_message

    assert normalise_kindle_text("  Pick up milk  ") == "Pick up milk"
    assert normalise_kindle_text("hello\n\n\n\nworld") == "hello\n\nworld"
    assert len(normalise_kindle_text("x" * 500)) == KINDLE_MESSAGE_MAX
    assert parse_kindle_message(None) == {"text": "", "updatedAt": ""}
    assert parse_kindle_message({"text": "  Bins out tonight  ", "updatedAt": "2026-11-30T10:00:00Z"}) == {
        "text": "Bins out tonight",
        "updatedAt": "2026-11-30T10:00:00Z",
    }
    assert kindle_fields({"text": ""})["kindle_message"] == ""
    fields = kindle_fields({"text": "See you at 6", "updatedAt": "2026-11-30T11:00:00Z"})
    assert fields["kindle_message"] == "See you at 6"
    assert fields["kindle_message_updated"] == "2026-11-30T11:00:00Z"


def test_kindle_message_override_and_reuse_on_failure():
    import os
    import tempfile
    from pathlib import Path

    from core import kindle_message as km

    class Ctx:
        demo = False
        session = None

        def log(self, *parts):
            pass

        def previous_json(self, rel):
            return None

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        cache = tmp / "cache.json"
        orig_cache = km.CACHE_PATH
        km.CACHE_PATH = cache
        os.environ.pop("KINDLE_MESSAGE_PATH", None)
        os.environ.pop("GH_TOKEN", None)
        os.environ.pop("GITHUB_TOKEN", None)
        try:
            empty = km.load_kindle_message(Ctx())
            assert empty["text"] == ""

            override = tmp / "sample.json"
            override.write_text(
                '{"text": "  Pick up milk, bins out tonight  ", "updatedAt": "2026-11-30T10:30:00Z"}',
                encoding="utf-8",
            )
            os.environ["KINDLE_MESSAGE_PATH"] = str(override)
            loaded = km.load_kindle_message(Ctx())
            assert loaded["text"] == "Pick up milk, bins out tonight"
            assert cache.is_file()

            os.environ.pop("KINDLE_MESSAGE_PATH")
            orig_fetch = km.fetch_remote
            km.fetch_remote = lambda ctx: None
            try:
                reused = km.load_kindle_message(Ctx())
                assert reused["text"] == "Pick up milk, bins out tonight"
            finally:
                km.fetch_remote = orig_fetch
        finally:
            km.CACHE_PATH = orig_cache
            os.environ.pop("KINDLE_MESSAGE_PATH", None)


def _brief_vars(**overrides):
    meta = {"date_long": "Monday, 30 November", "glyph": "", "title": "Levenmouth Paper", "updated": "11:00"}
    base = dict(
        kindle_message="",
        countdown=None,
        summary=[],
        stories=[],
        fife_notes=[],
        weather=None,
        wear="",
        focus="",
        generated_at="11:00",
        meta=meta,
        date_short="Mon 30 Nov",
    )
    base.update(overrides)
    return base


def test_kindle_message_strip_in_template():
    from pathlib import Path

    from liquid import Environment

    root = Path(__file__).resolve().parents[1]
    tmpl = (root / "plugins/morning_brief/template.liquid").read_text(encoding="utf-8")
    env = Environment()
    blank = env.from_string(tmpl).render(**_brief_vars())
    assert "Pick up milk" not in blank
    assert ">Note<" not in blank
    shown = env.from_string(tmpl).render(**_brief_vars(kindle_message="Pick up milk <please>"))
    assert shown.index("Note") < shown.index("Pick up milk")
    assert "Pick up milk &lt;please&gt;" in shown
    assert "Pick up milk <please>" not in shown


def _colour_photo_bytes():
    from io import BytesIO

    from PIL import Image

    img = Image.new("RGB", (240, 160))
    pixels = img.load()
    for y in range(160):
        for x in range(240):
            pixels[x, y] = ((x * 3) % 256, (y * 5) % 256, (x + y) % 256)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_story_photo_eink_and_rss_og_parse():
    from core.story_photos import (
        THUMB_SIZE,
        eink_thumbnail,
        og_image_url,
        rss_image_url,
        thumbnail_data_uri,
    )

    thumb = eink_thumbnail(_colour_photo_bytes())
    assert thumb is not None
    assert thumb.size == THUMB_SIZE
    assert thumb.mode == "L"
    pixels = list(thumb.get_flattened_data() if hasattr(thumb, "get_flattened_data") else thumb.getdata())
    values = set(pixels)
    allowed = {min(255, i * 17) for i in range(16)}
    assert values <= allowed
    assert len(values) >= 8  # recognisable photo, not 1-bit speckle
    assert 60 <= (sum(pixels) / len(pixels)) <= 200
    uri = thumbnail_data_uri(_colour_photo_bytes())
    assert uri and uri.startswith("data:image/png;base64,")

    assert eink_thumbnail(b"not-an-image") is None
    assert eink_thumbnail(b"") is None
    assert thumbnail_data_uri(b"%%%%") is None

    entry = {
        "media_thumbnail": [{"url": "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/pic.jpg", "width": "240"}],
        "media_content": [{"url": "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/pic.jpg", "width": "240", "medium": "image"}],
        "summary": '<img src="https://example.com/spacer.gif">',
    }
    url = rss_image_url(entry)
    assert "ichef.bbci.co.uk" in url
    assert "/ace/standard/800/" in url

    og_html = (
        '<html><head><meta property="og:image" content='
        '"https://www.fifetoday.co.uk/jpim-static/image/2026/road.jpg"></head></html>'
    )
    assert og_image_url(og_html) == "https://www.fifetoday.co.uk/jpim-static/image/2026/road.jpg"
    assert og_image_url("<html></html>") == ""
    assert og_image_url('<meta property="og:image" content="https://example.com/logo-header.png">') == ""


def test_story_photo_failure_leaves_story_intact():
    from pathlib import Path

    from liquid import Environment

    from core.story_photos import attach_story_photos

    class Ctx:
        demo = True

        def log(self, *parts):
            pass

        def previous_json(self, rel):
            return None

        def get_bytes(self, url, timeout=10, headers=None):
            raise RuntimeError("network should not be used")

    stories = [
        {
            "title": "Overnight work starts on the A92",
            "source": "Fife Today",
            "link": "https://example.com/a92",
            "detail": "Work starts this weekend.",
            "image": "https://example.com/missing.jpg",
        },
        {
            "title": "Flood warning",
            "source": "BBC Scotland",
            "link": "https://example.com/flood",
            "detail": "Heavy rain.",
            "image_bytes": b"not-an-image",
        },
        {
            "title": "Fife health services",
            "source": "Fife Today",
            "link": "https://example.com/health",
            "detail": "Winter plan.",
            "image_path": "/no/such/photo.jpg",
        },
    ]
    out = attach_story_photos(Ctx(), stories, limit=2)
    assert out is stories
    assert out[0]["title"] == "Overnight work starts on the A92"
    assert "photo" not in out[0]
    assert "photo" not in out[1]

    stories[0]["image_bytes"] = _colour_photo_bytes()
    stories[0].pop("photo", None)
    attach_story_photos(Ctx(), stories, limit=2)
    assert stories[0]["photo"].startswith("data:image/png;base64,")
    assert stories[1]["title"] == "Flood warning"
    assert "photo" not in stories[1]

    root = Path(__file__).resolve().parents[1]
    tmpl = (root / "plugins/morning_brief/template.liquid").read_text(encoding="utf-8")
    html = Environment().from_string(tmpl).render(
        **_brief_vars(stories=stories[:2], kindle_message="Bins out tonight")
    )
    assert "Overnight work starts on the A92" in html
    assert "Flood warning" in html
    assert stories[0]["photo"] in html
    assert html.count('width="120"') == 1
    assert "Bins out tonight" in html


def test_nhs_and_diageo_sources_classified():
    # Official / Fife-site stories count as local and can be top stories.
    visiting = _it("Fife hospital wards introduce visiting restrictions after Covid and flu outbreaks",
                   "The Courier", age_h=15)
    assert visiting["scope"] == "local" and rank(visiting) == 1 and _fresh(visiting)

    toolkit = _it("New NHS Fife digital toolkit launched to support mental health",
                  "Google News NHS Fife", age_h=24)
    assert toolkit["scope"] == "local" and rank(toolkit) == 1

    # Official NHS Fife items stay local even if the title would otherwise be "soft".
    mural = _it("Charity funding completes colourful theatre mural for young patients in Fife",
                "NHS Fife")
    assert mural["scope"] == "local"

    diageo = _it("Diageo to expand bottling at Cameron Bridge", "Google News Diageo Fife")
    assert diageo["scope"] == "local" and rank(diageo) == 1
    leven = _it("Jobs boost at Diageo's Leven site", "Fife Today")
    assert leven["scope"] == "local"

    # NHS Scotland / wider Diageo from dedicated sources go to "also worth knowing"
    # unless they are major.
    routine = _it("NHS Scotland publishes new waiting times figures", "Google News NHS Scotland", age_h=10)
    assert routine["scope"] == "fife" and rank(routine) == 4 and _fresh(routine)
    strike = _it("NHS Scotland nurses announce three-day strike", "NHS Scotland", age_h=5)
    assert strike["scope"] == "world" and rank(strike) == 2
    trading = _it("Diageo issues Fiscal 27 Q1 Trading Statement", "Diageo", age_h=20)
    assert trading["scope"] == "fife" and rank(trading) == 4
    jobs = _it("Diageo to cut 800 jobs after profit warning", "Diageo", age_h=6)
    assert jobs["scope"] == "world" and rank(jobs) == 2
    assert classify("Introducing Brora 1972 54 Year old Limited Release", "", "Diageo") == "drop"

    # Sport sponsorship still dropped; BBC Scotland NHS rule is unchanged.
    assert classify("Sky Media and Guinness launch Sky Sports' biggest expansion of live sports",
                    "", "Diageo") == "drop"
    assert classify("Swinney insists Scotland's NHS is safe despite hospital scandal",
                    "", "BBC Scotland") == "world"


def test_nhs_fife_listing_and_google_news_parse():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import feedparser
    from plugins.morning_brief.fetch import collect_nhsfife_news, collect_google_news

    html = (FIX / "nhs_fife_latest_news.html").read_bytes()
    rss = (FIX / "google_news_nhs_fife.xml").read_bytes()
    london = ZoneInfo("Europe/London")

    class Ctx:
        demo = False
        tz = london
        now = datetime(2026, 12, 1, 8, 30, tzinfo=london)
        cfg = {"max_headlines_per_feed": 20}

        def log(self, *parts):
            pass

        def previous_json(self, rel):
            return None

        def get_bytes(self, url, timeout=20, headers=None):
            if "nhsfife.org" in url:
                return html
            raise RuntimeError(f"unexpected url {url}")

    items = collect_nhsfife_news(Ctx())
    assert len(items) == 2
    assert items[0]["source"] == "NHS Fife"
    assert items[0]["title"].startswith("So just what is the difference")
    assert items[0]["link"].endswith("/cold-vs-flu/")
    assert items[0]["image"].startswith("https://www.nhsfife.org/media/")
    assert items[0]["age_h"] is not None and 24 * 6 <= items[0]["age_h"] <= 24 * 8
    assert items[1]["title"].startswith("Charity funding completes")
    assert "image" not in items[1]

    class Boom(Ctx):
        def get_bytes(self, url, timeout=20, headers=None):
            raise RuntimeError("site down")

    assert collect_nhsfife_news(Boom()) == []

    parsed = feedparser.parse(rss)
    title, publisher = _google_news_title(parsed.entries[0])
    assert title == "Fife hospital wards introduce visiting restrictions after Covid and flu outbreaks"
    assert publisher == "The Courier"
    # Same story from two feeds collapses to one key.
    assert story_key(title) == story_key(title + "!")
    assert story_key("NHS Fife digital toolkit") == story_key("nhs  fife digital toolkit")

    class Gn(Ctx):
        def get_bytes(self, url, timeout=20, headers=None):
            raise RuntimeError("429 Too Many Requests")

    # A failed Google News fetch must not break the build.
    import plugins.morning_brief.fetch as fetch_mod
    old_sleep = fetch_mod._time.sleep
    fetch_mod._time.sleep = lambda s: None
    try:
        assert collect_google_news(Gn()) == []
    finally:
        fetch_mod._time.sleep = old_sleep




def test_starley_hall_court_report_is_not_a_school_incident():
    """Court reports of historic abuse are not the 'school incident' band (threats, lockdowns)."""
    from core.localnews import is_school_incident

    title = "Former head of Fife residential school found guilty of assaulting pupils"
    assert is_school_incident(title) is False
    assert is_school_incident(title, "Philip Barton of Starley Hall in Burntisland was found guilty") is False
    it = _it(title, "Fife Today", age_h=16)
    assert it["scope"] == "fife"  # headline names Fife and a school, not a Levenmouth place
    assert rank(it) == 1          # school story, not rank 0 (incident / A92 / weather)


def test_repeat_summary_uses_og_description_or_stays_blank():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from core.article import is_repeat_of_title, og_description
    import plugins.morning_brief.fetch as fetch_mod

    title = "Fife hospital wards introduce visiting restrictions after Covid and flu outbreaks"
    feed = title + " The Courier"
    og = "Wards at two Fife hospitals have restricted visiting after outbreaks of Covid and flu."
    page = (
        '<html><head><meta property="og:description" content="' + og + '">'
        "</head><body><article><p>" + og +
        " Visitors are asked to stay away unless a nurse agrees.</p></article></body></html>"
    )
    assert is_repeat_of_title(feed, title, extra="The Courier")
    assert is_repeat_of_title(title, title)
    assert not is_repeat_of_title(og, title)
    assert og_description(page) == og

    london = ZoneInfo("Europe/London")

    class Ctx:
        demo = False
        now = datetime(2026, 12, 1, 8, 45, tzinfo=london)

        def log(self, *parts):
            pass

        def previous_json(self, rel):
            return None

        def get_bytes(self, url, timeout=20, headers=None):
            return page.encode("utf-8")

    item = {
        "title": title,
        "summary": feed,
        "source": "Google News NHS Fife",
        "publisher": "The Courier",
        "link": "https://news.google.com/rss/articles/example",
        "age_h": 15,
        "scope": "local",
    }
    out = add_details(Ctx(), [dict(item)], shown=4)
    assert out[0]["detail"]
    assert not is_repeat_of_title(out[0]["detail"], title, extra="The Courier")
    assert "stay away" in out[0]["detail"].casefold() or "restricted visiting" in out[0]["detail"].casefold()

    class Boom(Ctx):
        def get_bytes(self, url, timeout=20, headers=None):
            raise RuntimeError("503 Service Unavailable")

    old_sleep = fetch_mod._time.sleep
    fetch_mod._time.sleep = lambda s: None
    try:
        blank = add_details(Boom(), [dict(item)], shown=4)

        class GnShell(Ctx):
            def get_bytes(self, url, timeout=20, headers=None):
                return (
                    b"<html><head><meta property=\"og:description\" "
                    b'content="Comprehensive up-to-date news coverage, '
                    b'aggregated from sources all over the world by Google News."></head></html>'
                )
        gn = add_details(GnShell(), [dict(item)], shown=4)
    finally:
        fetch_mod._time.sleep = old_sleep
    assert blank[0]["detail"] == ""
    assert gn[0]["detail"] == ""
    assert not is_repeat_of_title(feed, title) or blank[0]["detail"] != feed


def test_weather_and_greeting_always_fit():
    """The weather strip and greeting must stay on the 600x800 page even with a full edition."""
    from core.context import Context, load_config
    from core.plugins import load_plugins
    from core.render import FIT_JS, screen_html
    from core.story_photos import thumbnail_data_uri
    from playwright.sync_api import sync_playwright

    photo = thumbnail_data_uri(_colour_photo_bytes())
    stories = []
    for i in range(4):
        stories.append({
            "title": f"A fairly long Fife headline number {i} about something happening today in Levenmouth",
            "source": "Fife Today",
            "when": "1 Dec",
            "detail": ("This is a longer paragraph that fills several lines of the story block "
                       "so the page is packed from the kindle note down to the title bar. ") * 4,
            "photo": photo if i < 2 else "",
        })
    weather = {
        "now": {"temp": 12, "label": "Light rain", "feels": 11},
        "today": {"low": 6, "high": 13, "rain": 100},
        "aqi": {"label": "Good"},
    }
    data = _brief_vars(
        kindle_message="Pick up milk on the way home, and the bins go out tonight. Hope you enjoy your Baynes.",
        countdown="24 days to Christmas Day",
        date_short="Tue 1 Dec",
        stories=stories,
        fife_notes=[
            {"title": "Funding completes mural at Victoria Hospital to ease surgery journey for youngsters"},
            {"title": "New NHS Fife digital toolkit launched to support mental health"},
        ],
        weather=weather,
        wear="Jumper and a waterproof",
    )
    ctx = Context(load_config(), mode="full", demo=True)
    plugin = next(p for p in load_plugins(["morning_brief"]) if p.name == "morning_brief")
    html = screen_html(ctx, plugin, data)
    assert "Light rain" in html and "Jumper and a waterproof" in html
    assert "hope you have a great day" in html
    # Notes sit in the data-fit region so they can be dropped; weather is reserved.
    fit_at = html.index('data-fit')
    assert html.index("Also worth knowing") > fit_at
    assert 'flex:none' in html[html.index("Light rain") - 400:html.index("Light rain")]

    w, h = 600, 800
    work = Path(__file__).resolve().parents[1] / "build" / "test-weather.html"
    work.parent.mkdir(parents=True, exist_ok=True)
    work.write_text(html, encoding="utf-8")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception:
            browser = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
        page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
        page.goto(work.as_uri())
        page.evaluate("document.fonts.ready")
        page.evaluate(FIT_JS)
        body = page.inner_text("body")
        assert "Light rain" in body
        assert "Jumper and a waterproof" in body
        assert "hope you have a great day" in body
        weather_box = page.locator("text=Jumper and a waterproof")
        greeting = page.locator("text=hope you have a great day")
        wr, gr = weather_box.bounding_box(), greeting.bounding_box()
        assert wr and gr
        assert wr["y"] >= 0 and wr["y"] + wr["height"] <= h - 1
        assert gr["y"] >= 0 and gr["y"] + gr["height"] <= h - 1
        # Weather stays below the stories and above the greeting.
        assert wr["y"] + wr["height"] <= gr["y"] + 2
        browser.close()


def test_publish_script_builds_from_committed_main():
    script = (Path(__file__).resolve().parents[1] / "tools" / "publish-gh-pages.sh").read_text(encoding="utf-8")
    assert "git worktree" in script
    assert "origin/main" in script
    assert "dirty working tree" in script.lower() or "Never builds from the dirty" in script




if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)

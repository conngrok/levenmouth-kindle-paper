"""Run: .venv/bin/python -m pytest tests  (or .venv/bin/python tests/test_paper.py)"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.article import extract, summarise
from core.clothing import what_to_wear
from core.holidays import countdown, easter, next_holiday
from core.localnews import classify
from plugins.morning_brief.fetch import _fresh, rank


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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)

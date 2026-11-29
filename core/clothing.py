"""One short line on what to wear, from the Open-Meteo numbers already collected.

No AI. Uses the feels-like temperature now and the day's high, the day's highest
rain chance and the wind now (km/h).
"""
from __future__ import annotations


def what_to_wear(weather: dict | None) -> str:
    if not weather:
        return ""
    now, today = weather.get("now") or {}, weather.get("today") or {}
    temp = now.get("temp")
    feels = now.get("feels", temp)
    high = today.get("high", temp)
    if feels is None and high is None:
        return ""
    # How cold it will feel when you're out: the colder of feels-like now and the day's high.
    t = min(x for x in (feels, high) if x is not None)
    rain = today.get("rain") or 0
    wind = now.get("wind") or 0
    label = f"{now.get('label', '')} {today.get('label', '')}".lower()
    wet = rain >= 60
    maybe_wet = 35 <= rain < 60
    windy = wind >= 35

    if "snow" in label or t <= 1:
        line = "Big coat, hat and gloves"
        if wet:
            line = "Big coat, gloves and boots"
    elif t <= 8:
        line = "Coat and a waterproof" if wet else "Wear a coat"
    elif t <= 13:
        line = "Jumper and a waterproof" if wet else "Jumper and a jacket"
    elif t <= 17:
        line = "Light jacket and a brolly" if wet else "A jumper should do"
    else:
        line = "T-shirt, but take a brolly" if wet else "T-shirt weather"
    if maybe_wet:
        line += ", maybe a brolly"
    if windy:
        line += ", it's windy"
    return line

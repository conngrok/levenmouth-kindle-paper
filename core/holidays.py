"""Closest upcoming holiday for the countdown line (UK / Scotland dates, no network)."""
from __future__ import annotations

from datetime import date, timedelta


def easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


MON, SUN = 0, 6


def holidays(year: int) -> list[tuple[date, str]]:
    e = easter(year)
    return sorted([
        (date(year, 1, 1), "New Year's Day"),
        (date(year, 1, 2), "2 January holiday"),
        (date(year, 1, 25), "Burns Night"),
        (date(year, 2, 14), "Valentine's Day"),
        (date(year, 3, 1), "St David's Day"),
        (date(year, 3, 17), "St Patrick's Day"),
        (e - timedelta(days=21), "Mother's Day"),
        (e - timedelta(days=2), "Good Friday"),
        (e, "Easter Sunday"),
        (e + timedelta(days=1), "Easter Monday"),
        (date(year, 4, 23), "St George's Day"),
        (_nth_weekday(year, 5, MON, 1), "May Day holiday"),
        (_last_weekday(year, 5, MON), "Spring holiday"),
        (_nth_weekday(year, 6, SUN, 3), "Father's Day"),
        (_nth_weekday(year, 8, MON, 1), "August holiday"),
        (date(year, 10, 31), "Halloween"),
        (date(year, 11, 5), "Bonfire Night"),
        (_nth_weekday(year, 11, SUN, 2), "Remembrance Sunday"),
        (date(year, 11, 30), "St Andrew's Day"),
        (date(year, 12, 24), "Christmas Eve"),
        (date(year, 12, 25), "Christmas Day"),
        (date(year, 12, 26), "Boxing Day"),
        (date(year, 12, 31), "Hogmanay"),
    ])


def next_holiday(today: date) -> tuple[date, str, int]:
    """The single closest holiday on or after today: (date, name, days away)."""
    for d, name in holidays(today.year) + holidays(today.year + 1):
        if d >= today:
            return d, name, (d - today).days
    raise RuntimeError("unreachable")


def countdown(today: date) -> str:
    d, name, days = next_holiday(today)
    if days == 0:
        return f"{name} today" if name.endswith("holiday") else f"Today is {name}"
    if days == 1:
        return f"{name} is tomorrow"
    return f"{days} days to {name}"

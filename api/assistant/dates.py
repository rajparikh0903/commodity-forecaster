"""Finds the day or period that a question is about, in plain code."""
import re
from datetime import date, timedelta
from typing import NamedTuple

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
# "may" and "march" are also ordinary words, so "may" needs a day, a year or "in" beside it
NAME = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
YEAR = r"(?:,?\s*(?:of\s+)?(20\d\d))?"
DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class Period(NamedTuple):
    day: date | None = None          # one day
    start: date | None = None        # or a period
    end: date | None = None

    def __bool__(self):
        return any(self)


def month_number(name):
    return next(i for i, month in enumerate(MONTHS, 1) if month.startswith(name[:3]))


def make(year, month, day, today):
    """A date, in the year written or else the newest one that is not in the future."""
    try:
        if year:
            return date(int(year), month, day)
        found = date(today.year, month, day)
        return found if found <= today else date(today.year - 1, month, day)
    except ValueError:
        return None


def month_period(year, month, today):
    first = make(year, month, 1, today)
    after = date(first.year + month // 12, month % 12 + 1, 1)
    return Period(start=first, end=after - timedelta(days=1))


def find(text, today):
    """`text` in small letters. Returns an empty Period when the question names no date."""
    if m := re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", text):
        return Period(day=make(m[1], int(m[2]), int(m[3]), today))
    if m := re.search(rf"\b{DAY}\s*(?:of\s+)?{NAME}\b{YEAR}", text):
        return Period(day=make(m[3], month_number(m[2]), int(m[1]), today))
    if m := re.search(rf"\b{NAME}\s+(?:the\s+)?{DAY}\b(?!\d){YEAR}", text):
        return Period(day=make(m[3], month_number(m[1]), int(m[2]), today))
    if m := re.search(rf"\b{NAME}\b{YEAR}", text):
        if m[1] != "may" or m[2] or re.search(r"\b(in|during|for|of|since)\s+may\b", text):
            return month_period(m[2], month_number(m[1]), today)
    if re.search(r"\bday before yesterday\b", text):
        return Period(day=today - timedelta(days=2))
    if re.search(r"\byesterday\b", text):
        return Period(day=today - timedelta(days=1))
    if m := re.search(rf"\b(?:last|on|this|past)\s+({'|'.join(WEEKDAYS)})\b", text):
        back = (today.weekday() - WEEKDAYS.index(m[1]) - 1) % 7 + 1
        return Period(day=today - timedelta(days=back))
    if re.search(r"\bthis month\b", text):
        return Period(start=today.replace(day=1), end=today)
    if re.search(r"\blast month\b", text):
        end = today.replace(day=1) - timedelta(days=1)
        return Period(start=end.replace(day=1), end=end)
    if re.search(r"\b(this|last|past) week\b", text):
        return Period(start=today - timedelta(days=7), end=today)
    if re.search(r"\bthis year\b", text):
        return Period(start=today.replace(month=1, day=1), end=today)
    return Period()

# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Direct answers to what is typed: a calculation, the date, the time here or elsewhere.
Everything is worked out here, in a few microseconds: no other program is asked, nothing typed
is ever run as code (the calculator reads its own small grammar)."""
import math
import re
import unicodedata
from datetime import datetime
from fractions import Fraction
from functools import lru_cache
from zoneinfo import ZoneInfo, available_timezones

from PyQt6.QtCore import QDate, QLocale, QTime

from lang import CODE, decimal_mark, mine, tr

DAYS = "lundi mardi mercredi jeudi vendredi samedi dimanche".split()
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
# Whole questions about here, then one about a place: (word for the time, its pattern).
ASK_DATE = mine({"fr": ("date", "la date", "date du jour", "aujourd hui", "quel jour", "quelle date", "on est quel jour"),
                 "en": ("date", "the date", "today", "today s date", "todays date", "what day is it", "what date is it",
                        "what is the date", "what s the date", "what is today s date")})
ASK_TIME = mine({"fr": ("heure", "l heure", "quelle heure", "quelle heure est il", "il est quelle heure"),
                 "en": ("time", "the time", "what time is it", "what is the time", "what s the time", "current time")})
ASK_PLACE = mine({"fr": [r"(?:quelle )?(?P<what>heure|date)(?: est[- ]il)? (?P<place>.+)"],
                  "en": [r"(?:what(?: is|['’]?s)? (?:the )?)?(?P<what>time|date)(?: is it)? (?:in )?(?P<place>.+)",
                         r"(?P<place>.+) (?P<what>time|date)"]})

# --- calculator ---

TOKEN = re.compile(r"\s*(?:(0x[0-9a-f]+)|(\d+(?:[.,]\d+)?|[.,]\d+)|([a-zà-ÿ]+)|(\*\*|[-+*/^()!%]))", re.I)
FUNCTIONS = {
    "sqrt": math.sqrt, "racine": math.sqrt, "abs": abs, "exp": math.exp, "ln": math.log, "log": math.log10,
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
}
CONSTANTS = {"pi": math.pi, "π": math.pi}
SAME = str.maketrans({"×": "*", "÷": "/", "∕": "/", "−": "-", "·": "*", "√": " racine ", "²": "^2 ", "³": "^3 "})
BIGGEST = 10 ** 40      # beyond, a power or a factorial would only freeze the search


class NotMath(Exception):
    pass


class _Reader:
    """sum = product (+- product)* ; product = signed (*/ signed)* ; power binds tighter."""

    def __init__(self, text):
        self.tokens, at = [], 0
        while at < len(text.rstrip()):
            m = TOKEN.match(text, at)
            if not m:
                raise NotMath
            hexa, number, word, sign = m.groups()
            if hexa:
                self.tokens.append(Fraction(int(hexa, 16)))
            elif number:
                self.tokens.append(Fraction(number.replace(",", ".")))
            else:
                self.tokens.append({"x": "*", "**": "^"}.get((word or sign).lower(), (word or sign).lower()))
            at = m.end()
        self.at = 0

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else None

    def take(self, *wanted):
        if self.peek() in wanted and isinstance(self.peek(), str):
            self.at += 1
            return self.tokens[self.at - 1]
        return None

    def sum(self):
        total = self.product()
        while sign := self.take("+", "-"):
            start = self.at
            right = self.product()
            # "80 + 15 %": fifteen per cent of the 80, as on a pocket calculator.
            if self.tokens[self.at - 1] == "%" and self.at - start == 2:
                right *= total
            total = total + right if sign == "+" else total - right
        return total

    def product(self):
        total = self.signed()
        while sign := self.take("*", "/", "de", "of", "mod"):
            right = self.signed()
            if sign in ("/", "mod") and right == 0:
                raise NotMath
            total = total / right if sign == "/" else total % right if sign == "mod" else total * right
        return total

    def signed(self):
        if self.take("-"):
            return -self.signed()
        self.take("+")
        return self.power()

    def power(self):
        base = self.after(self.atom())
        if self.take("^"):
            exponent = self.signed()
            if base and abs(exponent) * math.log10(abs(float(base)) + 10) > 60:
                raise NotMath
            if exponent.denominator == 1 if isinstance(exponent, Fraction) else False:
                if base == 0 and exponent < 0:
                    raise NotMath
                return base ** int(exponent)
            result = float(base) ** float(exponent)
            if isinstance(result, complex):
                raise NotMath
            return result
        return base

    def after(self, value):
        while sign := self.take("!", "%"):
            if sign == "%":
                value = value / 100
            else:
                if not isinstance(value, Fraction) or value.denominator != 1 or not 0 <= value <= 30:
                    raise NotMath
                value = Fraction(math.factorial(int(value)))
        return value

    def atom(self):
        token = self.peek()
        self.at += 1
        if isinstance(token, Fraction):
            return token
        if token == "(":
            value = self.sum()
            if not self.take(")") and self.peek() is not None:   # a last ")" may still be missing
                raise NotMath
            return value
        if token in CONSTANTS:
            return CONSTANTS[token]
        if token in FUNCTIONS:
            return FUNCTIONS[token](self.power())
        raise NotMath


def _number(value):
    """(text, whether it is rounded)"""
    if isinstance(value, Fraction) and value.denominator == 1:
        return str(value.numerator), False
    text = format(float(value), ".15g")
    if "e" in text or "n" in text:      # 1e+20, inf, nan
        if "n" in text:
            raise NotMath
        mantissa, power = text.split("e")
        text = f"{mantissa} × 10^{int(power)}"
    exact = "×" not in text and (Fraction(text) == value if isinstance(value, Fraction) else value.is_integer())
    return text.replace(".", decimal_mark()), not exact


def calculate(query):
    """(result to show, whether it is rounded), or None if this is not a calculation."""
    text = query.strip().translate(SAME)
    if re.fullmatch(r"\d{1,2}([-/.])\d{1,2}\1\d{2,4}|\d{4}-\d{1,2}-\d{1,2}", text):
        return None                     # a date, not a subtraction
    forced = text.startswith("=")
    text = re.sub(r"(?<=\d)[\s  ](?=\d{3}(?!\d))", "", text.strip("= "))     # 1 000
    if decimal_mark() == ".":
        text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)       # 1,000
    if not text or len(text) > 200 or not (re.search(r"\d", text) or "pi" in text.lower()):
        return None
    try:
        reader = _Reader(text)
        if len(reader.tokens) < 2 and not forced and not text.lower().startswith("0x"):
            return None                 # a number alone is something to look for
        if not forced and reader.tokens[0] in ("-", "+") and len(reader.tokens) == 2:
            return None
        value = reader.sum()
        if reader.at < len(reader.tokens):
            return None
        if abs(value) > BIGGEST:
            return None
        return _number(value)
    except (NotMath, ValueError, OverflowError, ZeroDivisionError, TypeError, RecursionError):
        return None


# --- date and time ---

# Names the system's time zones do not have: French spellings, countries, and large cities
# that share another city's zone.
CITIES = {
    "londres": "Europe/London", "edimbourg": "Europe/London", "lisbonne": "Europe/Lisbon", "rome": "Europe/Rome",
    "milan": "Europe/Rome", "venise": "Europe/Rome", "barcelone": "Europe/Madrid", "geneve": "Europe/Zurich",
    "bruxelles": "Europe/Brussels", "lyon": "Europe/Paris", "marseille": "Europe/Paris", "munich": "Europe/Berlin",
    "vienne": "Europe/Vienna", "varsovie": "Europe/Warsaw", "cracovie": "Europe/Warsaw", "copenhague": "Europe/Copenhagen",
    "athenes": "Europe/Athens", "bucarest": "Europe/Bucharest", "kiev": "Europe/Kyiv", "moscou": "Europe/Moscow",
    "le caire": "Africa/Cairo", "alger": "Africa/Algiers", "dakar": "Africa/Dakar", "jerusalem": "Asia/Jerusalem",
    "beyrouth": "Asia/Beirut", "dubai": "Asia/Dubai", "teheran": "Asia/Tehran", "bombay": "Asia/Kolkata",
    "mumbai": "Asia/Kolkata", "new delhi": "Asia/Kolkata", "delhi": "Asia/Kolkata", "singapour": "Asia/Singapore",
    "pekin": "Asia/Shanghai", "hong kong": "Asia/Hong_Kong", "osaka": "Asia/Tokyo", "kyoto": "Asia/Tokyo",
    "seoul": "Asia/Seoul", "hanoi": "Asia/Bangkok", "washington": "America/New_York", "boston": "America/New_York",
    "miami": "America/New_York", "montreal": "America/Toronto", "quebec": "America/Toronto", "dallas": "America/Chicago",
    "houston": "America/Chicago", "san francisco": "America/Los_Angeles", "seattle": "America/Los_Angeles",
    "las vegas": "America/Los_Angeles", "mexico": "America/Mexico_City", "la havane": "America/Havana",
    "rio": "America/Sao_Paulo", "rio de janeiro": "America/Sao_Paulo", "hawai": "Pacific/Honolulu",
    "tahiti": "Pacific/Tahiti", "noumea": "Pacific/Noumea", "la reunion": "Indian/Reunion",
    "japon": "Asia/Tokyo", "chine": "Asia/Shanghai", "coree": "Asia/Seoul", "inde": "Asia/Kolkata",
    "royaume uni": "Europe/London", "angleterre": "Europe/London", "portugal": "Europe/Lisbon",
    "utc": "UTC", "gmt": "UTC",
    "edinburgh": "Europe/London", "geneva": "Europe/Zurich", "venice": "Europe/Rome", "florence": "Europe/Rome",
    "barcelona": "Europe/Madrid", "krakow": "Europe/Warsaw", "frankfurt": "Europe/Berlin", "hamburg": "Europe/Berlin",
    "beijing": "Asia/Shanghai", "abu dhabi": "Asia/Dubai", "bangalore": "Asia/Kolkata", "philadelphia": "America/New_York",
    "atlanta": "America/New_York", "austin": "America/Chicago", "hawaii": "Pacific/Honolulu", "japan": "Asia/Tokyo",
    "china": "Asia/Shanghai", "korea": "Asia/Seoul", "india": "Asia/Kolkata", "uk": "Europe/London",
    "united kingdom": "Europe/London", "england": "Europe/London", "france": "Europe/Paris", "germany": "Europe/Berlin",
    "italy": "Europe/Rome", "spain": "Europe/Madrid",
}


def _plain(text):
    text = unicodedata.normalize("NFKD", text.lower())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())


@lru_cache(maxsize=1)
def _zones():
    """Every city of the system's own list, by plain name: tokyo, new york, los angeles..."""
    regions = ("Africa/", "America/", "Antarctica/", "Asia/", "Atlantic/", "Australia/", "Europe/", "Indian/", "Pacific/")
    found = {_plain(z.rsplit("/", 1)[1]): z for z in sorted(available_timezones()) if z.startswith(regions)}
    return found | CITIES


def _place(text):
    """(name, zone) of a city; a beginning is enough from 3 letters when only one place fits."""
    small = r"^(?:à|a|au|aux|en|de|du)\s+"
    typed = re.sub(small, "", text.strip(), flags=re.I)
    name = _plain(typed)
    zones = _zones()
    if name in zones:
        return typed, zones[name]       # with the accents typed
    near = [z for z in zones if z.startswith(name)] if len(name) >= 3 else []
    return (near[0], zones[near[0]]) if len({zones[z] for z in near}) == 1 else None


def _day(moment):
    """In English, in the order of the user's country: Tuesday, December 1 or Tuesday 1 December."""
    if CODE != "fr":
        english = QLocale(QLocale.Language.English, QLocale.system().territory())
        return english.toString(QDate(moment.year, moment.month, moment.day), QLocale.FormatType.LongFormat)
    day = "1er" if moment.day == 1 else moment.day
    return f"{DAYS[moment.weekday()]} {day} {MONTHS[moment.month - 1]} {moment.year}"


def _hour(moment):
    """15 h 05 in French, else as the user's country writes it: 15:05, 3:05 PM."""
    if CODE == "fr":
        return f"{moment.hour} h {moment.minute:02d}"
    return QLocale.system().toString(QTime(moment.hour, moment.minute), QLocale.FormatType.ShortFormat)


def clock(query, now=None):
    """The line answering "date", "time", "time tokyo", or None."""
    words = _plain(query)
    now = now or datetime.now().astimezone()
    if words in ASK_DATE:
        return tr("Today: {day}, week {week}", day=_day(now), week=now.isocalendar().week)
    if words in ASK_TIME:
        return tr("It is {time}", time=_hour(now))
    for pattern in ASK_PLACE:
        m = re.fullmatch(pattern, query.strip().rstrip("? "), re.I)
        if place := _place(m["place"]) if m else None:
            break
    if not place:
        return None
    there = now.astimezone(ZoneInfo(place[1]))
    name = place[0].upper() if place[0].lower() in ("utc", "gmt") else place[0].title()
    if m["what"].lower() == "date":
        return tr("{place}: {day}", place=name, day=_day(there))
    ahead = (there.utcoffset() - now.utcoffset()).total_seconds() / 3600
    hours = f"{abs(ahead):g}".replace(".", decimal_mark())
    gap = tr("same time as here") if not ahead else tr("{n} h ahead" if ahead > 0 else "{n} h behind", n=hours)
    day = "" if there.date() == now.date() else tr(", tomorrow") if there.date() > now.date() else tr(", yesterday")
    return tr("{place}: {time}{day} ({gap})", place=name, time=_hour(there), day=day, gap=gap)


def answers(query):
    """[{kind, ref, display, subtext}], at most one line."""
    if result := calculate(query):
        return [{"kind": "calc", "ref": result[0], "display": result[0].replace("-", "−"),
                 "subtext": tr("Rounded") if result[1] else ""}]
    if line := clock(query):
        return [{"kind": "date", "ref": line, "display": line, "subtext": ""}]
    return []

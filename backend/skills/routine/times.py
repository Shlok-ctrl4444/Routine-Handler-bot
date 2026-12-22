"""Turns words like "tomorrow at half past six" into dates and times. No model involved."""
import re
from datetime import date, datetime, time, timedelta

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
DAY = r"(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?"
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"


def _digits(words: str) -> str:
    """Lower-cases and writes number words as digits: "seven thirty" becomes "7:30"."""
    s = words.lower().replace("’", "'").replace("o'clock", "").replace("oh ", "0")
    s = re.sub(r"\b([ap])(?:\. ?m\.|\.?m\b)", r"\1m", re.sub(r"(\d)\s?([ap])(?:\. ?m\.|\s?m\b)", r"\1\2m", s))
    small, tens = "|".join(NUMBERS), "|".join(TENS)
    s = re.sub(rf"\b({tens})[ -]({small})\b", lambda m: str(TENS[m[1]] + NUMBERS[m[2]]), s)
    s = re.sub(rf"\b({tens})\b", lambda m: str(TENS[m[1]]), s)
    s = re.sub(rf"\b({small})\b", lambda m: str(NUMBERS[m[1]]), s)
    s = re.sub(r"\bhalf past (\d{1,2})\b", r"\1:30", s)
    s = re.sub(r"\bquarter past (\d{1,2})\b", r"\1:15", s)
    s = re.sub(r"\bquarter to (\d{1,2})\b", lambda m: f"{(int(m[1]) - 2) % 12 + 1}:45", s)
    s = re.sub(r"\b(\d{1,2}) (15|30|45)\b(?! ?(min|hour))", r"\1:\2", s)
    s = re.sub(r"\b(noon|midday)\b", "12:00pm", s)
    return re.sub(r"\bmidnight\b", "12:00am", s)


def day_index(word: str) -> int:
    return [d[:3] for d in DAYS].index(word[:3])


def clocks(words: str) -> list[tuple[int, int, bool]]:
    """Every clock time in order, as hour, minute, and whether morning or evening is certain."""
    found = []
    for m in re.finditer(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b", _digits(words)):
        h, minute, half = int(m[1]), int(m[2] or 0), m[3]
        if h > 23 or minute > 59 or (half and not 1 <= h <= 12):
            continue
        if half:
            h = h % 12 + (12 if half == "pm" else 0)
        found.append((h, minute, bool(half) or h > 12 or h == 0 or (m[1][0] == "0" and m[2] is not None)))
    # In "5 to 6 pm" the pm covers both.
    for i in range(len(found) - 1):
        (h, minute, sure), (h2, _, sure2) = found[i], found[i + 1]
        if not sure and sure2 and h2 >= 12 and h < 12 and h + 12 <= h2:
            found[i] = (h + 12, minute, True)
    return found


def day_part(words: str) -> str | None:
    m = re.search(r"\b(morning|afternoon|evening|night|tonight)\b", words.lower())
    return m and {"tonight": "evening", "night": "evening"}.get(m[1], m[1])


def daytime(h: int, minute: int, sure: bool, part: str | None = None) -> time:
    """Decides between morning and evening for a bare "7": the part of day if given, else 5 to 11 is morning."""
    if not sure and h < 12:
        if part in ("afternoon", "evening") or (part is None and h < 5):
            h += 12
    elif not sure and h == 12 and part == "evening":
        h = 0
    return time(h, minute)


def find_day(words: str, now: datetime) -> tuple[date | None, str]:
    """The day mentioned, and the text without it, so its numbers are not read as clock times."""
    s, today = _digits(words), now.date()
    for pattern, days in ((r"\b(the )?day after tomorrow\b", 2), (r"\btomorrow\b", 1), (r"\byesterday\b", -1),
                          (r"\b(today|tonight|this (morning|afternoon|evening))\b", 0)):
        if re.search(pattern, s):
            return today + timedelta(days), re.sub(pattern, " ", s)
    m = (re.search(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {MONTH}\b", s)
         or re.search(rf"\b{MONTH} (?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?![:.]\d)", s))
    if m:
        month = next(i for i, name in enumerate(MONTHS, 1) if name[:3] in re.findall(r"[a-z]{3}", m[0]))
        for year in (today.year, today.year + 1):
            try:
                found = date(year, month, int(m["d"]))
            except ValueError:
                continue
            if found >= today:
                return found, s.replace(m[0], " ")
    if m := re.search(rf"\b(?:(next|last) )?{DAY}\b", s):
        if m[1] == "last":
            ahead = -((today.weekday() - day_index(m[2])) % 7 or 7)
        else:
            ahead = (day_index(m[2]) - today.weekday()) % 7 or (7 if m[1] == "next" else 0)
        return today + timedelta(ahead), s.replace(m[0], " ")
    return None, s


def when(words: str, now: datetime) -> tuple[date | None, time | None]:
    """The date and time meant. A time without a day means the next time the clock shows it."""
    s = _digits(words)
    if m := re.search(r"\b(?:in|after) (half an?|an?|\d+)(?: and a half)? ?(min|hour|hr|day|week)", s):
        n = {"a": 1, "an": 1}.get(m[1], 0.5 if m[1].startswith("half") else None) or float(m[1])
        n += 0.5 if "and a half" in m[0] else 0
        unit = {"min": timedelta(minutes=1), "hou": timedelta(hours=1), "hr": timedelta(hours=1),
                "day": timedelta(1), "wee": timedelta(7)}[m[2][:3]]
        target = now + n * unit
        if unit < timedelta(1):
            return target.date(), target.time().replace(second=0, microsecond=0)
        if not clocks(s.replace(m[0], " ")):
            return target.date(), None
        return target.date(), daytime(*clocks(s.replace(m[0], " "))[0], day_part(words))
    day, rest = find_day(words, now)
    found = clocks(rest)
    if not found:
        return day, None
    h, minute, sure = found[0]
    part = day_part(words)
    if day is None or day == now.date():
        options = [time(h, minute)] if sure else [time(h % 12, minute), time(h % 12 + 12, minute)]
        if not sure and part:
            options = [daytime(h, minute, sure, part)]
        ahead = [t for t in options if t > now.time()]
        if ahead:
            return now.date(), ahead[0]
        if day is None:
            return now.date() + timedelta(1), options[0]
        return day, options[-1]
    clock = daytime(h, minute, sure, part)
    if day == now.date() + timedelta(7) and "next" not in rest:
        return day, clock
    return day, clock


def days(words: str) -> str:
    """Days of the week as digits, Monday being 0. Nothing recognised means every day."""
    s = words.lower()
    if re.search(r"\bweekdays?\b|\bworking days?\b", s):
        return "01234"
    if re.search(r"\bweekends?\b", s):
        return "56"
    if m := re.search(rf"\b{DAY} ?(?:to|-|–|through|till|until) ?{DAY}\b", s):
        first, last = day_index(m[1]), day_index(m[2])
        return "".join(sorted(str((first + i) % 7) for i in range((last - first) % 7 + 1)))
    named = {str(day_index(m[1])) for m in re.finditer(rf"\b{DAY}\b", s)}
    return "".join(sorted(named)) or "0123456"


def say_time(t: time | str) -> str:
    t = time.fromisoformat(t) if isinstance(t, str) else t
    return f"{t.hour % 12 or 12}{f':{t.minute:02}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"


def say_days(digits: str) -> str:
    known = {"0123456": "every day", "01234": "on weekdays", "56": "on weekends"}
    return known.get(digits) or "on " + join([DAYS[int(d)].capitalize() for d in digits])


def say_day(d: date, today: date) -> str:
    near = {0: "today", 1: "tomorrow", -1: "yesterday"}
    if (d - today).days in near:
        return near[(d - today).days]
    if 1 < (d - today).days < 7:
        return f"on {d:%A}"
    return f"on {d:%A} {d.day} {d:%B}"


def say_wait(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    parts = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((h, "hour"), (m, "minute")) if n]
    return " and ".join(parts) or "less than a minute"


def join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1] if parts else ""


def minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


def shift(clock: str, by: int) -> str:
    total = (minutes(clock) + by) % 1440
    return f"{total // 60:02}:{total % 60:02}"


def span(words: str, part: str | None = None, near: str | None = None) -> tuple[str, str | None] | None:
    """Start and end from words like "9 to 5". near helps choose between morning and evening."""
    found = clocks(words)[:2]
    if not found:
        return None
    (h, m, sure), *more = found
    start = daytime(h, m, sure, part)
    if near and not sure and part is None and h <= 12:
        start = min((time(h % 12, m), time(h % 12 + 12, m)), key=lambda t: abs(minutes(t.strftime("%H:%M")) - minutes(near)))
    end = None
    if more:
        h2, m2, sure2 = more[0]
        end = time(h2, m2)
        if not sure2 and h2 < 12 and end <= start:
            end = time(h2 + 12, m2)
    return start.strftime("%H:%M"), end and end.strftime("%H:%M")


def label(i: dict) -> str:
    """An activity's name inside a sentence. Calendar titles keep their capitals, which are often names."""
    return i["activity"] if i.get("event") else i["activity"][:1].lower() + i["activity"][1:]

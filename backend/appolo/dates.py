"""Works out what "before Friday" or "last week" means, from this computer's clock. No model's date is ever used."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from backend.skills.routine import times
from backend.skills.routine.times import DAY, MONTH, MONTHS

_NUMBER = r"(?:an?|a couple of|a few|\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
_CLOCK = r"(?:\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\b\.?|o'?clock)|\d{1,2}:\d{2}|(?<=\bat )\d{1,2}(?![\d:%.]|\s*(?:percent|degrees|places|people))|noon|midday|midnight)"
_PART = r"(?:morning|afternoon|evening|night)"
_WEEKDAY = DAY.replace("(mon", "(?:mon", 1)
_MONTH = MONTH.replace("(jan", "(?:jan", 1)
_FULL_MONTH = "(?:" + "|".join(MONTHS) + ")"
_DAY = (rf"(?:{_WEEKDAY} (?:of )?next week\b|next week (?:on )?{_WEEKDAY}\b|(?:the )?day after tomorrow|(?:the )?day before yesterday|today|tonight|tomorrow(?: {_PART})?|yesterday(?: {_PART})?|last night|this {_PART}|"
        rf"(?:the )?(?:end of (?:the |this |next )?(?:day|week|month|year))|(?:this|next|last|past|coming) (?:week(?:end)?|month|year|semester|summer|winter|{_FULL_MONTH}\b|{_WEEKDAY}\b)|the weekend|"
        rf"{_NUMBER} (?:minutes?|hours?|days?|weeks?|months?|years?) (?:ago|from now)|in {_NUMBER} (?:minutes?|hours?|days?|weeks?|months?|years?)(?! of)\b|"
        rf"(?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {_MONTH}\b(?:,? \d{{4}}\b)?|{_MONTH}\b \d{{1,2}}(?:st|nd|rd|th)?\b(?:,? \d{{4}}\b)?|\d{{4}}-\d\d-\d\d|{_FULL_MONTH}(?: \d{{4}})?\b|"
        r"the \d{1,2}(?:st|nd|rd|th)\b|(?<=\bby )\d{1,2}(?:st|nd|rd|th)\b|"
        rf"{_WEEKDAY}\b(?:(?: and |, ){_WEEKDAY}\b)*(?: {_PART})?|(?:19|20)\d\d\b)")
_REPEAT = (rf"(?:(?:every|each) (?:single )?(?:other )?(?:day|week|month|year|weekday|weekend|{_PART}|{_WEEKDAY}\b)(?:(?: and |, )(?:every )?{_WEEKDAY}\b)*(?: {_PART})?|daily|weekly|monthly|yearly|"
           rf"on (?:weekdays|weekends)|on (?:{_WEEKDAY.replace('(?:day)?s?', '(?:day)s')})(?:(?: and |, )(?:on )?{_WEEKDAY}\b)*|"
           rf"(?:once|twice|{_NUMBER} times) (?:a|per) (?:day|week|month|year))")
_LEAD = r"(?:(?:on|at|by|before|after|until|till|since|from|in|around|for|during|no later than) )"
PHRASE = re.compile(rf"\b(?:{_REPEAT}(?: {_LEAD}?{_CLOCK})?|{_LEAD}{{0,2}}{_CLOCK}(?: (?:in the |at ){_PART})?(?: {_LEAD}?(?:{_REPEAT}|{_DAY}))?|{_LEAD}{{0,2}}{_DAY}(?:,? {_LEAD}?{_CLOCK})?)", re.I)
_RELATION = {"by": "until", "before": "before", "no later than": "until", "until": "until", "till": "until", "after": "after", "since": "since", "from": "since"}


@dataclass
class When:
    """first and last are whole days. A repeat is weekdays as digits (Monday is 0), or "monthly" or "yearly"."""
    first: date | None = None
    last: date | None = None
    clock: str | None = None
    relation: str = "on"
    repeats: str | None = None
    text: str = ""


def find(sentence: str) -> str | None:
    """The longest time phrase in the sentence, in the user's own words."""
    found = [m[0].strip(" ,") for m in PHRASE.finditer(sentence) if not _not_a_time(sentence, m)]
    return max(found, key=len) if found else None


def every(sentence: str) -> list[str]:
    """All the time phrases, for sentences that hold several."""
    return [m[0].strip(" ,") for m in PHRASE.finditer(sentence) if not _not_a_time(sentence, m)]


def fixed(sentence: str, now: datetime, past: bool = False) -> tuple[str, When | None]:
    """The sentence with "on Monday" written as "on Monday 4 January", so that it is still true next week, and the days it covers."""
    days = []
    for phrase in every(sentence):
        w = resolve(phrase, now, past)
        if w and w.first and not w.repeats:
            days += [w.first, w.last]
            if re.search(rf"\b{_FULL_MONTH}\b|\b{_MONTH}\b|\d{{4}}", phrase, re.I):  # a date stays as they said it
                continue
            sentence = re.sub(rf"(?<!\w){re.escape(phrase)}(?!\w)", lambda _: say(w.first.isoformat(), w.last.isoformat(), w.clock, w.relation, None, None, date.min), sentence, count=1)
    return sentence, When(min(days), max(days)) if days else None


def _not_a_time(sentence: str, m: re.Match) -> bool:
    words = m[0].strip().lower()
    if words in ("may", "march", "sun", "sat", "mar", "in may be", "second"):  # "it may rain", "I sat"
        return not re.search(r"\b(?:in|on|by|before|after|since|until) (?:may|march|mar|sun|sat)$", words)
    return bool(re.search(r"\bfavou?rite (?:day|month|season)", sentence, re.I))


def without(sentence: str, phrase: str | None) -> str:
    if not phrase:
        return sentence
    return re.sub(r"\s+", " ", re.sub(rf"\s*,?\s*{re.escape(phrase)}(?!\w)", " ", sentence, count=1, flags=re.I)).strip(" ,")


def _month_end(d: date) -> date:
    return (d.replace(day=28) + timedelta(4)).replace(day=1) - timedelta(1)


def _count(word: str) -> int:
    word = word.lower()
    return {"a": 1, "an": 1, "a couple of": 2, "a few": 3}.get(word) or (int(word) if word.isdigit() else times.NUMBERS.get(word, 1))


def _months_on(d: date, n: int) -> date:
    year, month = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(year, month + 1, min(d.day, _month_end(date(year, month + 1, 1)).day))


def resolve(phrase: str | None, now: datetime, past: bool = False) -> When | None:
    """past means the sentence tells what happened, so "on Friday" was the last one. None when the words hold no time."""
    if not phrase:
        return None
    s, today = phrase.lower().strip(), now.date()
    relation = next((r for word, r in _RELATION.items() if re.match(rf"{word}\b", s)), "on")
    clock = None
    if re.search(_CLOCK, s, re.I) and (found := times.clocks(re.search(_CLOCK, s, re.I)[0])):
        clock = times.daytime(*found[0], times.day_part(s)).strftime("%H:%M")

    if re.search(_REPEAT, s, re.I):
        repeats = "yearly" if re.search(r"year", s) else "monthly" if re.search(r"month", s) else \
            times.days(s) if re.search(rf"\b{_WEEKDAY}\b|week(?:day|end)", s) else None if re.search(r"\bweek|times|once|twice|other", s) else "0123456"
        return When(clock=clock, repeats=repeats or "weekly", text=phrase)

    first = last = None
    if "day before yesterday" in s:
        first = today - timedelta(2)
    elif "next week" in s and re.search(rf"\b{DAY}\b", s):
        first = today - timedelta(today.weekday()) + timedelta(7 + times.day_index(re.search(rf"\b{DAY}\b", s)[1]))
    elif s.endswith("last night"):
        first = today - timedelta(1)
    elif m := re.search(rf"\b({_NUMBER}) (minute|hour|day|week|month|year)s?(?: (ago))?", s):
        n = _count(m[1]) * (-1 if m[3] else 1)
        if m[2] in ("minute", "hour"):
            at = now + n * timedelta(**{m[2] + "s": 1})
            first, clock = at.date(), at.strftime("%H:%M")
        else:
            first = today + n * timedelta(1 if m[2] == "day" else 7) if m[2] in ("day", "week") else _months_on(today, n * (12 if m[2] == "year" else 1))
    elif m := re.search(r"end of (?:the |this )?(next )?(day|week|month|year)", s):
        far = today + timedelta(7) if m[1] and m[2] == "week" else _months_on(today, 1) if m[1] and m[2] == "month" else today
        first = {"day": today, "week": far + timedelta(6 - far.weekday()), "month": _month_end(far), "year": date(today.year + bool(m[1]), 12, 31)}[m[2]]
    elif m := re.search(rf"\b(this|next|last|past|coming|the) (week(?:end)?|month|year|semester|summer|winter|{_FULL_MONTH})\b", s):
        step = {"next": 1, "last": -1, "past": -1}.get(m[1], 0)
        monday = today - timedelta(today.weekday()) + timedelta(7 * step)
        if m[2] == "week":
            first, last = monday, monday + timedelta(6)
        elif m[2] == "weekend":
            first, last = monday + timedelta(5), monday + timedelta(6)
        elif m[2] == "month":
            first = _months_on(today.replace(day=1), step)
            last = _month_end(first)
        elif m[2] == "year":
            first, last = date(today.year + step, 1, 1), date(today.year + step, 12, 31)
        elif m[2] in MONTHS:
            first, last = _named_month(m[2], None, today, past or step < 0)
        else:
            return When(text=phrase, relation=relation)  # "next semester" has no dates that can be known here
    elif m := re.search(r"\b(\d{4})-(\d\d)-(\d\d)\b", s):
        try:
            first = date(*map(int, m.groups()))
        except ValueError:
            return None
    elif m := re.search(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {MONTH}\b|{MONTH}\b (\d{{1,2}})(?:st|nd|rd|th)?\b)(?:,? (\d{{4}}))?", s):
        month = [n[:3] for n in MONTHS].index(m[2] or m[3]) + 1
        years = [int(m[5])] if m[5] else [today.year, today.year - 1] if past else [today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4]
        for year in years:
            try:
                d = date(year, month, int(m[1] or m[4]))
            except ValueError:
                continue  # 29 February
            if m[5] or (d <= today if past else d >= today):
                first = d
                break
        if first is None:
            return None
    elif (m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)\b", s)) and 1 <= int(m[1]) <= 31:
        for n in range(-2 if past else 0, 1 if past else 4):  # the next month that has this day
            start = _months_on(today.replace(day=1), n)
            if int(m[1]) <= _month_end(start).day and ((d := start.replace(day=int(m[1]))) <= today if past else d >= today):
                first = d
                if not past:
                    break
    elif m := re.search(rf"\b({_FULL_MONTH})\b(?: (\d{{4}}))?", s):
        first, last = _named_month(m[1], m[2], today, past)
    elif m := re.search(r"\b((?:19|20)\d\d)\b", s):
        first, last = date(int(m[1]), 1, 1), date(int(m[1]), 12, 31)
    else:
        first = times.find_day(s, now)[0]
        if first and past and first > today:
            first -= timedelta(7)
        if first is None and clock:
            first = today + timedelta(0 if past or clock > now.strftime("%H:%M") else 1)
    if first is None:
        return None
    return When(first, last or first, clock, relation, None, phrase)


def _named_month(name: str, year: str | None, today: date, past: bool) -> tuple[date, date]:
    month = MONTHS.index(name.lower()) + 1
    y = int(year) if year else today.year + (month < today.month and not past) - (month > today.month and past)
    return date(y, month, 1), _month_end(date(y, month, 1))


def say(first: str | None, last: str | None, clock: str | None, relation: str, repeats: str | None, text: str | None, today: date) -> str:
    """Written fresh each time, because "today" is only true for a day."""
    at = f" at {times.say_time(clock)}" if clock else ""
    if repeats:  # these words stay true, so they are kept as the user said them
        return f"every year on {date.fromisoformat(first).day} {date.fromisoformat(first):%B}" if repeats == "yearly" and first else text or times.say_days(repeats) + at
    if not first:
        return text or ""
    a, b = date.fromisoformat(first), date.fromisoformat(last or first)
    if a == b:
        day = _day(a, today)
        words = {"before": "before", "until": "by", "after": "after", "since": "since"}.get(relation)
        if words and clock:
            return f"{words} {times.say_time(clock)} {day}"
        return (f"{words} {day.removeprefix('on ')}" if words else day) + at
    lead = {"before": "before ", "until": "by the end of ", "after": "after ", "since": "since "}.get(relation, "")
    monday = today - timedelta(today.weekday())
    if (b - a).days == 6 and a.weekday() == 0:
        name = {0: "this week", 7: "next week", -7: "last week"}.get((a - monday).days) or f"in the week of {a.day} {a:%B}{_year(a, today)}"
    elif (b - a).days == 1 and a.weekday() == 5:
        name = {5: "this weekend", 12: "next weekend", -2: "last weekend"}.get((a - monday).days) or f"on the weekend of {a.day} {a:%B}"
    elif a.month == 1 and b.month == 12:
        name = {0: "this year", 1: "next year", -1: "last year"}.get(a.year - today.year) or f"in {a.year}"
    else:
        name = f"in {a:%B}{_year(a, today)}"
    return (lead + re.sub(r"^(?:in|on) ", "", name) if lead else name) + at


def _day(d: date, today: date) -> str:
    said = times.say_day(d, today)
    return said + _year(d, today) if not said.startswith(("today", "tomorrow", "yesterday")) else said


def _year(d: date, today: date) -> str:
    return "" if abs((d - today).days) < 200 else f" {d.year}"

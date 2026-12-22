"""Reads a description of a usual day, such as "I wake at 7, study from 9 to 12", into rows of the routine table."""
import re

from backend.skills.routine.data import clean
from backend.skills.routine.times import DAY, _digits, clocks, day_part, days, daytime, shift, span

CLOCK = r"\d{1,2}(?::\d{2})?\s?(?:am|pm)?\b"
RANGE = rf"(?:(?:from|between|at|around|about)\s+)*(?P<a>{CLOCK})\s*(?:-|–|to|until|till|and)\s*(?:around |about )?(?P<b>{CLOCK})"
SINGLE = (rf"(?:(?:at|from|around|about|by|@)\s+)+(?P<c>{CLOCK})|(?P<d>\d{{1,2}}:\d{{2}}\s?(?:am|pm)?|\d{{1,2}}\s?(?:am|pm))\b")
TIME = re.compile(rf"\b(?:{RANGE}|{SINGLE})")
LASTING = re.compile(r"\bfor (half an|an?|\d+)(?: and a half)? ?(hour|min)\w*")
DAYS = re.compile(rf"\b(?:(?:on|every|each) )*(?:weekdays?|weekends?|working days?|every ?day|daily|{DAY}(?:(?:,? and |, ?| ?& ?| to | ?- ?){DAY})*)\b")
LEAD = re.compile(r"^(?:i'm|i am|i|we|usually|normally|generally|always|then|also|and|have|do|go to|go for|start|begin|"
                  r"is|there's|my|a|an|the|to|it's)\b\s*")
TAIL = re.compile(r"\s*\b(?:is|are|starts?|begins?|on|at|from|usually|and|then|in the (?:morning|afternoon|evening)|at night|sharp)$")


def describe_day(message: str) -> list[dict] | None:
    """None when the wording is too unusual, so the caller can ask the model instead."""
    text = re.sub(r"(\d)\.(\d\d)\b", r"\1:\2", _digits(message))
    text = DAYS.sub(lambda m: f" <{days(m[0])}> ", text)
    listed = "\n" in text.strip()
    rows, carried, waiting = [], "0123456", ""
    for line in text.splitlines():
        if listed and waiting:
            return None
        named_here = False
        for piece in re.split(r"[,;]|\.(?:\s|$)|\bthen\b|\band\b(?!\s*\d)(?! a half)", line):
            times = list(TIME.finditer(piece))
            if not times:
                if day := re.fullmatch(r"\W*<(\d+)>\W*", piece):
                    carried, named_here = day[1], False  # a heading such as "Weekdays:"
                else:
                    waiting += f"{piece} "
                continue
            if len(times) > 1:
                return None
            m, piece_days = times[0], re.search(r"<(\d+)>", piece)
            on = piece_days[1] if piece_days else carried
            if piece_days and piece_days.start() < m.start() and not listed:
                carried, named_here = on, True
            words = waiting + piece[:m.start()] + " " + piece[m.end():]
            waiting = ""
            rows.append((on, m["a"] or m["c"] or m["d"], m["b"], words))
    if waiting.strip(" .!") or not rows:
        return None
    result = []
    for on, first, second, words in rows:
        activity = name(LASTING.sub(" ", words))
        if not activity or len(activity.split()) > 8 or not span(first):
            return None
        result.append({"days": on, "first": first, "second": second, "activity": activity, "part": day_part(words),
                       "length": None if second else lasting(words)})
    return in_order(result)


def lasting(words: str) -> int | None:
    """Minutes in "for an hour and a half", if the words say how long something takes."""
    m = LASTING.search(_digits(words))
    if not m:
        return None
    n = {"half an": 0.5, "a": 1, "an": 1}.get(m[1]) or int(m[1])
    return round((n + (0.5 if "and a half" in m[0] else 0)) * (60 if m[2] == "hour" else 1)) or None


def name(words: str) -> str:
    s = re.sub(r"\s+", " ", re.sub(r"<\d+>|[:|()–]", " ", words)).strip(" .-!")
    for pattern in (LEAD, TAIL):
        while (shorter := pattern.sub("", s).strip(" .-")) != s:
            s = shorter
    return s[:1].upper() + s[1:]


def from_model(text: str) -> list[dict]:
    """Rows from the model's "days | start | end | activity" lines."""
    rows, seen = [], set()
    for line in text.strip().splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) != 4 or line in seen or not span(cells[1]):
            continue
        seen.add(line)
        rows.append({"days": days(cells[0]), "first": cells[1], "second": None if cells[2].lower() == "none" else cells[2],
                     "activity": cells[3][:1].upper() + cells[3][1:], "part": day_part(cells[3]), "length": None})
    return in_order(rows)


def in_order(rows: list[dict]) -> list[dict]:
    """Settles morning or evening. A day runs forward, so "walk at 6" after noon means 6 PM."""
    items, last = [], {}
    for r in rows:
        start, end = span(f"{r['first']} to {r['second']}" if r["second"] else r["first"], r["part"])
        sure = clocks(r["first"])[0][2]
        if not sure and start < last.get(r["days"], "") and start < "12:00":
            start = shift(start, 720)
            end = shift(end, 720) if end and end < start else end
        last[r["days"]] = end if end and end < start else start  # after a night shift, the next day begins
        if r["length"]:
            end = shift(start, r["length"])
        try:
            items.append(clean({"id": None, "activity": r["activity"], "days": r["days"], "start": start, "end": end}))
        except ValueError:
            continue
    return items

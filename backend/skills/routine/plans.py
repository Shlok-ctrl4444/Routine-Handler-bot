"""Reads the steps out of a plan that a chat model suggested, so the user can say "add all of this to tomorrow"."""
import re

from backend.skills.routine.times import clocks, span

CLOCK = r"\d{1,2}(?:[:.]\d{2})? ?(?:[ap]\.?m\b\.?)?"
TIMES = rf"(?:(?:from|at|around|about) )?{CLOCK}(?: ?(?:-|to|until|till) ?{CLOCK}| onwards?)?"
SURE = re.compile(r"[ap]\.?m\b|\d[:.]\d\d", re.I)
PART_OF_DAY = re.compile(r"(early |late |mid-?)?(morning|afternoon|evening|night|day|noon)( block| session)?", re.I)
# "add all of this to my routine", "put those in tomorrow's schedule", "can you save this plan"
ALL_OF_IT = re.compile(r"\b(add|put|save|include|schedule|set|fit)\b.{0,40}\b(all|everything|these|those|them|plan|tips|steps|suggestions|ideas)\b", re.I)
THIS = re.compile(r"\b(add|put|save|include|schedule|set|fit)\b.{0,20}\b(this|that|it)\b", re.I)


def steps(text: str) -> list[dict]:
    """Lines that start with a time, bullets with a time in brackets, and bullets with a bold title. Anything else is only talk."""
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", re.sub(r"[\u00a0\u2007\u2009\u202f]", " ", text))
    found = []
    for line in text.split("\n"):
        bullet = re.match(r"\s*(?:[-•*]|\d+[.)])\s+", line)
        bold = re.match(r"\*\*(.+?)\*\*", line[bullet.end():]) if bullet else None
        plain = re.sub(r"[*_`#]+", "", line[bullet.end():] if bullet else line).strip()
        if (m := re.match(rf"({TIMES})\s*(?:[:,-]\s*|\s)(?=\S)(.+)", plain, re.I)) and SURE.search(m[1]):
            words, title = m[1], m[2]
        elif bullet and (m := re.match(rf"([^():]+?)\s*\(({TIMES})\)", plain, re.I)) and SURE.search(m[2]):
            words, title = m[2], m[1]
        elif bold:
            words, title = "", bold[1]
        else:
            continue
        title = re.split(r":(?!\d)|[.;!?](?:\s|$)| - |\(", title)[0].strip(" .,:-")
        if not re.search(r"[a-z]{2}", title, re.I) or PART_OF_DAY.fullmatch(title):
            continue
        start, end = span(words) if clocks(words) else (None, None)
        found.append({"text": title[:120], "start": start, "end": end})
    return found

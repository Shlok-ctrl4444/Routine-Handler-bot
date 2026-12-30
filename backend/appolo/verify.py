"""Stage 2, first part: is a reading true to what the user said? No model involved.

A model may leave out a "not", change a number or add a name. Such a reading is refused, never repaired by guessing.
"""
import re

from backend.appolo import dates
from backend.appolo.schema import Refused
from backend.appolo.words import AGAINST, NEGATIVE, STOP, UNSURE, keys, split, stem

SPOKEN = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
          "fifteen": "15", "sixteen": "16", "twenty": "20", "thirty": "30", "thirty-two": "32", "fifty": "50", "hundred": "100"}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d.,]*", text)}


# "The gym isn't at 6 any more, it's at 7": what no longer holds needn't be in the new memory.
OLD = re.compile(r"[^,.;]*\b(?:not|no longer|isn['’]?t|aren['’]?t|wasn['’]?t|don['’]?t|doesn['’]?t)\b[^,.;]*\b(?:any ?more|now)\b\s*[,.;]+\s*(?=\w+ \w+)|[^,.;]*\b(?:no longer|not)\b[^,.;]*[,;]\s*(?=(?:but|it's|they)\b)", re.I)


def faithful(reading: dict, said: str):
    """Raises Refused when something the user said was lost or something new was added."""
    memories = reading["memories"]
    if reading["operation_intent"] in ("create", "update") and not memories and not (reading["query"]["temporal_context"] or reading["query"]["words"]):
        raise Refused("nothing to save")
    if not memories:
        return
    kept = " ".join(f"{m['normalised_content']} {m['predicate']} {m['object']} {m['reason'] or ''} {m['temporal_context'] or ''}" for m in memories)
    if reading["operation_intent"] in ("create", "update"):
        said_all, said = said, OLD.sub("", said, count=1) if reading["operation_intent"] == "update" else said
        # "don't forget to" is a way to ask, not a "not".
        plain = re.sub(r"\b(?:don['’]?t|do not|never) (?:let me )?forget\b|\bnot sure\b|\bwhy don['’]?t you\b|\bnot only\b", " ", said, flags=re.I)
        if NEGATIVE.search(plain) and not any(m["negated"] or NEGATIVE.search(m["normalised_content"]) for m in memories):
            raise Refused("a negation was lost")
        if lost := _numbers(said) - _numbers(kept):
            raise Refused(f"numbers were lost: {len(lost)}")
        said = said_all
    if any(m["negated"] for m in memories) and not (NEGATIVE.search(said) or AGAINST.search(said) or re.search(r"\b(?:least|avoid|allergic|stop\w*|bad|worst|can'?t|over ?rated|hard|away from|off|against|sick of|tired of|rather than|cancel\w*)\b", said, re.I)):
        raise Refused("a negation was added")
    spoken = _numbers(said) | {SPOKEN[w] for w in said.lower().split() if w in SPOKEN}
    if new := _numbers(kept) - spoken:
        raise Refused(f"numbers were added: {len(new)}")
    known = {stem(w) for w in split(said)}
    for m in memories:
        for w in re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][\w'-]{2,}", m["normalised_content"] + " " + m["object"]):
            if stem(w) not in known and w.lower() not in STOP and not any(stem(w) in k or k in stem(w) for k in known if len(k) > 3):
                raise Refused("a name was added")
        meaning = keys(m["object"])
        if meaning and len({w for w in meaning if w in known or any(w[:5] == k[:5] for k in known if len(k) > 3)}) * 2 < len(meaning):
            raise Refused("it says something else")


def settle(m: dict, said: str, alone: bool, ruled: bool = False) -> dict:
    """The memory with what plain code is better at: doubt, time words and capital letters."""
    m = {**m, "entities": [dict(e) for e in m["entities"]]}
    if alone:
        if UNSURE.search(said) and m["category"] != "opinion":
            m["uncertain"] = True
        # The time words are always taken from the message itself.
        if m["temporal_context"] and m["temporal_context"].lower() not in said.lower() or not m["temporal_context"]:
            found = dates.find(said)
            m["temporal_context"] = found if found and (m["temporal_context"] or m["category"] in ("task", "intention", "event", "habit")) else None
    elif not ruled and m["temporal_context"] and m["temporal_context"].lower() not in said.lower():
        m["temporal_context"] = None
    m["normalised_content"] = dates.without(m["normalised_content"], m["temporal_context"]) or m["normalised_content"]
    m["normalised_content"] = re.sub(r"\s+", " ", m["normalised_content"]).strip(" .")
    m["topics"] = list(dict.fromkeys(t.strip().lower() for t in m["topics"] if t.strip()))[:4]
    names = {}
    for e in m["entities"]:
        if e["name"].strip() and keys(e["name"]) & {stem(w) for w in split(said)}:
            names.setdefault(e["name"].strip().lower(), {**e, "name": e["name"].strip()})
    m["entities"] = list(names.values())
    return m

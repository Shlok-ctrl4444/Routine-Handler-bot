"""Words APPOLO's answers. They are built from the saved memory, so they can't hold anything that isn't there."""
import re
from datetime import date, datetime

from backend.appolo import dates
from backend.appolo.rules import DO, LONG, PAST
from backend.appolo.words import joined, lower_first, plain, to_you, upper_first

NOT_NOUNS = DO | LONG | {"meet", "fly", "have", "wake", "host", "present", "attend", "see", "play", "watch"}


def when(m: dict, now: datetime) -> str:
    if m["repeats"] == "yearly" and m["starts"] and re.search(r"birthday|anniversary|date of birth", m["content"], re.I):
        day = date.fromisoformat(m["starts"])
        return f"on {day.day} {day:%B}"
    return dates.say(m["starts"], m["ends"], m["clock"], m["relation"], m["repeats"], m["time_words"], now.date())


def is_past(m: dict, now: datetime) -> bool:
    if not m["ends"] or m["repeats"] or m["relation"] in ("since", "after"):
        return False
    today = now.date().isoformat()
    return m["ends"] < today or m["ends"] == today and bool(m["clock"]) and m["clock"] < now.strftime("%H:%M")


def _because(m: dict) -> str:
    if not m["reason"]:
        return ""
    reason = m["reason"].strip(" .")
    return f", to {to_you(reason)}" if reason.split(" ")[0].lower() in DO | LONG else f" because {to_you(reason)}"


def _you(content: str) -> str:
    """"Prefers working at night" becomes "you prefer working at night"."""
    first, _, rest = content.partition(" ")
    if first.lower() in ("never", "always", "usually", "often", "sometimes", "rarely", "normally", "generally", "regularly", "typically", "mostly") and rest:
        second, _, tail = rest.partition(" ")
        return f"you {first.lower()} {plain(second)} {to_you(tail)}".strip()
    if content.lower().startswith(("no longer ", "hardly ever ")):
        a, b, verb, *tail = content.split(" ") + [""]
        return f"you {a.lower()} {b} {plain(verb)} {to_you(' '.join(tail))}".strip()
    if first.lower() in ("can", "can't", "won't"):
        return f"you {first.lower()} {to_you(rest)}"
    if first.lower() in PAST or first.lower() in ("did", "used"):
        return f"you {first.lower()} {to_you(rest)}".strip()
    if first.lower() == "is" and rest.startswith("not "):
        return f"you are {to_you(rest)}"
    return f"you {plain(first)} {to_you(rest)}".strip()


def _a(noun: str) -> str:
    first = noun.split(" ")[0].lower()
    if first in ("a", "an", "the", "my", "your", "our", "some", "two", "three", "no") or first[:1].isdigit() or noun.split(" ")[-1].endswith("s") and not noun.endswith("ss"):
        return noun
    return ("an " if first[:1] in "aeiou" else "a ") + noun


def told(m: dict, now: datetime, then: bool = False) -> str:
    """The memory as part of a sentence to the user: "you want to learn CUDA". then is for a question about the past: "what were my plans?"."""
    content, time, past, why = m["content"], when(m, now), then or is_past(m, now), _because(m)
    if m["starts"] and _named(m):  # the sentence says it already
        time = ""
    at = f" {time}" if time else ""
    first = content.split(" ")[0].lower()
    if m["category"] in ("task", "intention") and first in NOT_NOUNS | {"do"} or m["category"] == "event" and first in NOT_NOUNS and first not in PAST:
        if content.startswith("Do not "):
            return f"you {'were' if past else 'are'} not to {to_you(content[7:])}{at}{why}"
        verb = {"task": ("need", "needed"), "intention": ("want", "wanted"), "event": ("plan", "planned")}[m["category"]][past or m["status"] == "done"]
        return f"you {verb} to {to_you(lower_first(content))}{at}{why}"
    if m["category"] == "workflow" and first == "to":
        return to_you(lower_first(content)) + at + why
    if first in ("my", "our", "the"):
        verb = "was" if past else "is"
        return to_you(lower_first(content)) + (f" {verb}{at}" if time and (m["category"] == "event" or re.search(r"birthday|anniversary|date of birth", content, re.I)) and not re.search(r" (?:is|are|was|has) ", content) else at) + why
    if m["category"] == "event" and first not in PAST and not first.endswith("ed") and first not in ("did", "used", "has", "is", "was", "plans", "wants", "won't", "can't"):
        return f"you {'had' if past else 'have'} {_a(to_you(lower_first(content)))}{at}{why}"
    if m["subject"].lower() in ("i", "me", "user", "the user", "") and m["category"] != "knowledge" or m["category"] == "opinion":
        said = _you(content)
        if past and m["category"] in ("intention", "goal"):
            said = re.sub(r"^you (?:want|plan|hope)\b", lambda x: {"want": "you wanted", "plan": "you planned", "hope": "you hoped"}[x[0][4:]], said)
        return said + at + why
    return to_you(content) + at + why


def _named(m: dict) -> bool:
    day = date.fromisoformat(m["starts"])
    return bool(re.search(rf"\b{day.day}(?:st|nd|rd|th)?(?: of)? {day:%b}|\b{day:%b}[a-z]* {day.day}\b|\b{day:%B}(?: {day.year})?\b|\b(?:in|since) {day.year}\b", m["content"], re.I))


def one(m: dict, now: datetime, then: bool = False) -> str:
    text = told(m, now, then)
    if m["uncertain"]:
        text = f"I'm not certain, because you weren't sure yourself, but {text}"
    return upper_first(text) + "."


def short(m: dict, now: datetime, then: bool = False) -> str:
    """For lists and the page."""
    text = told(m, now, then)
    return upper_first(text) + (" (you weren't sure)" if m["uncertain"] else "")


def several(memories: list[dict], now: datetime, lead: str = "", most: int = 6, then: bool = False) -> str:
    if len(memories) == 1:
        return one(memories[0], now, then)
    shown = [short(m, now, then) for m in memories[:most]]
    more = f" There are {len(memories) - most} more on the memories page." if len(memories) > most else ""
    if len(shown) <= 2 and not lead:
        return ". ".join(shown) + "." + more
    return (lead or f"I found {len(memories)} memories.") + " " + ". ".join(shown) + "." + more


def stored(memories: list[dict], now: datetime) -> str:
    """The confirmation, said only after the database has taken it."""
    if len(memories) > 1:
        return "Got it. I've stored these: " + "; ".join(told(m, now) for m in memories) + "."
    m = memories[0]
    text = told(m, now)
    goal = re.match(r"you (?:want|need|plan|hope|intend|aim|wish) to (.+)$", text)
    if goal and m["category"] in ("intention", "goal", "task", "event") and not m["uncertain"]:
        return f"Got it. I've stored your {'task' if m['category'] == 'task' else 'goal' if m['category'] == 'goal' and 'learn' not in text else 'plan' if m['category'] == 'event' else 'intention'} to {goal[1]}."
    if m["uncertain"]:
        return f"Got it. I've noted that {text}, and that you weren't sure."
    return f"Got it. I'll remember that {text}."


def choices(memories: list[dict], now: datetime) -> str:
    return joined([f"{n}, {told(m, now)}" for n, m in enumerate(memories, 1)], "or").replace(", or ", "; or ") if len(memories) == 2 else "; ".join(f"{n}, {told(m, now)}" for n, m in enumerate(memories, 1))


def spoken(text: str) -> str:
    """How a voice should read it. "Appolo" with two p's comes out wrong, and "16GB" as letters."""
    text = re.sub(r"\bappolo\b", "Apollo", text, flags=re.I)
    for short_, long_ in (("KB", "kilobytes"), ("MB", "megabytes"), ("GB", "gigabytes"), ("TB", "terabytes"), ("GHz", "gigahertz"), ("Hz", "hertz"), ("mAh", "milliamp hours")):
        text = re.sub(rf"(?<=\d)\s?{short_}\b", f" {long_}", text)
    return text

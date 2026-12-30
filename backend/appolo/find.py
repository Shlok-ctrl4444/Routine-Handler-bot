"""Finds the memories a question is about, and memories that contradict each other. Nothing here guesses: what isn't found is not there."""
import re
from datetime import date, datetime, timedelta

from backend.appolo import dates, rules, say
from backend.appolo.store import Memories
from backend.appolo.words import keys, plain, split, stem

COMING = ("intention", "goal", "task", "event")
# Ways to say opposite things without a "not".
OPPOSITES = [("night", "morning"), ("early", "late"), ("alone", "group"), ("alone", "team"), ("silence", "music"), ("quiet", "loud"), ("hot", "cold"), ("indoor", "outdoor"), ("summer", "winter"),
             ("home", "office"), ("sweet", "savoury"), ("light", "dark"), ("window", "aisle"), ("morning", "evening")]


def on_days(m: dict, first: date, last: date) -> bool:
    """Whether a memory belongs to some days."""
    if m["repeats"]:
        if m["repeats"] == "yearly" and m["starts"]:
            d = date.fromisoformat(m["starts"])
            return any((first + timedelta(n)).timetuple()[1:3] == d.timetuple()[1:3] for n in range(min((last - first).days, 366) + 1))
        if m["repeats"].isdigit():
            return any(str((first + timedelta(n)).weekday()) in m["repeats"] for n in range(min((last - first).days, 6) + 1))
        return True
    if not m["starts"]:
        return False
    a, b = date.fromisoformat(m["starts"]), date.fromisoformat(m["ends"])
    if m["relation"] == "before":  # the last day to do it
        return first <= a - timedelta(1) <= last
    if m["relation"] == "until":
        return first <= b <= last
    if m["relation"] in ("after", "since"):
        return last >= a
    return a <= last and b >= first


def ask(store: Memories, query: dict, now: datetime, question: str = "") -> list[dict]:
    words, topics, categories = query["words"], query["topics"], query["categories"]
    past = bool(re.search(r"\b(?:did|was|were|had|happened|last|ago|yesterday)\b", question, re.I))
    span = dates.resolve(query["temporal_context"], now, past and not re.search(r"\b(?:today|tomorrow|tonight|next)\b", question, re.I))
    where, values = "status = 'active'", []
    if words == ["*"]:
        words = []
        found = store.many(limit=300)
    elif words or topics:
        # A done task is still an answer to "did I finish the report?"
        found = _covering(store.search(words, topics, "status IN ('active', 'done')"), words, topics)
        open_ones = [m for m in found if m["status"] == "active"]
        found = open_ones or found
    elif categories or span:
        if categories:
            where += f" AND category IN ({', '.join('?' * len(categories))})"
            values = categories
        found = store.many(where, *values)
    else:
        return []
    if categories and (words or topics):
        fitting = [m for m in found if m["category"] in categories]
        # "Do I like my job?" may be answered by a fact, but "what do I want to learn" must not be answered by a preference.
        found = fitting or ([] if set(categories) <= set(COMING) or not words else found)
    if re.search(r"\b(?:tasks?|to-?dos?|to-?do list)\b", question, re.I) and "task" in categories:  # a wish without a day is not a task
        found = [m for m in found if m["category"] == "task" or m["category"] != "event" and m["starts"]]
    if re.match(r"\W*(?:(?:what|who|how \w+) )?am i\b|.*\bmy allerg", question, re.I):  # "what am I allergic to?" is not about the roommate
        found = [m for m in found if m["subject"].lower() in ("i", "me", "user", "the user", "") and not m["content"].lower().startswith(("my ", "our "))]
    if side := re.match(r"\W*(?:what|which)\b.*\bdo i (?P<no>not |never )?(?:really )?(?P<verb>like|love|enjoy|dislike|hate)\b|\W*(?:what|which)\b.*\b(?P<dont>don'?t) i (?:like|enjoy)|\W*(?:what|which)\b.*\bi (?P<dont2>don'?t|do not) (?:like|enjoy)", question, re.I):
        against = bool(side["no"] or side["dont"] or side["dont2"] or (side["verb"] or "").lower() in ("dislike", "hate"))
        found = [m for m in found if m["category"] != "preference" or (slot(m["content"], "preference")[1] == "against") == against]
    if span and span.first and not span.repeats:
        found = [m for m in found if on_days(m, span.first, span.last) and (m["category"] != "habit" or "habit" in categories or words)]
    elif not span and set(categories) == set(COMING) and not past:
        found = [m for m in found if not say.is_past(m, now) or m["category"] == "task"]  # what is over is no longer a plan
    if set(categories) & set(COMING) or span:
        found.sort(key=lambda m: (m["starts"] or "9999", m["clock"] or "99"))
    return found


def _covering(found: list[dict], words: list[str], topics: list[str]) -> list[dict]:
    """Only the best matches: "my laptop's RAM" is not answered by everything about the laptop, and one shared word out of three is not enough."""
    asked = len(words) + len(topics)
    if not found or not asked:
        return []
    names = {stem(w) for w in words}

    def score(m):
        entity = any(keys(e["name"]) & names for e in m["entities"])
        return len(m["hits"]) + 0.5 * entity
    best = max(score(m) for m in found)
    if int(best) * 2 < asked:
        return []
    return [m for m in found if len(m["hits"]) >= int(best) and score(m) >= int(best)]


def related(store: Memories, message: str, most: int = 5) -> list[dict]:
    """A few memories that share something with a message, for "it" and corrections."""
    words = sorted(keys(message), key=len, reverse=True)[:6]
    raw = {stem(w): w for w in split(message)}
    return store.search([raw.get(w, w) for w in words], [])[:most] if words else []


# ---------------------------------------------------------------- What a memory is about

def slot(content: str, category: str, subject: str = "") -> tuple[str, str, bool]:
    """(about, value, only one). Two memories with the same "about" are the same thing, a new value for it, or a contradiction.
    Worked out from the sentence and not from a model's fields, so every reader's memories can be compared."""
    c = content
    if m := re.match(rf"my (?:[\w-]+ ){{0,3}}?({rules.DEVICES})(?:'s)? (.+)$", c, re.I):
        name = re.match(rf"my ((?:[\w-]+ ){{0,3}}?(?:{rules.DEVICES}))\b", c, re.I)[1].lower()
        got = rules._device(f"my {name}", c[len(name) + 3:].removeprefix("'s").strip(), c)
        if got and re.fullmatch(rules.PART, got[0]["predicate"], re.I):
            return f"device|{name}|{got[0]['predicate'].lower()}", _value(got[0]["object"]), True
        if got and got[0]["predicate"] == "is":
            return f"device|{name}|is", _value(got[0]["object"]), False
    if m := re.match(r"my ((?:least )?favou?rite [\w ]+?) (?:is|are) (.+)$", c, re.I):
        return f"favourite|{' '.join(sorted(keys(m[1])))}", _value(m[2]), True
    if category == "preference":
        # "Likes X" and "Dislikes X" are about X; the value is the side.
        verb, _, what = re.sub(r"^(?:doesn't|does not) ", "", c, flags=re.I).partition(" ")
        what = re.sub(r"^stand ", "", what, flags=re.I)
        against = bool(re.match(r"(?:doesn't|does not|dislike|hate|can't|cannot|detest|despise)", c, re.I)) != bool(re.match(r"(?:doesn't|does not) (?:hate|dislike)", c, re.I))
        return f"likes|{' '.join(sorted(keys(what) - {'only'})) or what.lower()}", "against" if against else "for", True
    if category in ("intention", "goal", "task"):
        bare = re.sub(r"^(?:do not|(?:doesn't|does not) (?:want|plan|hope|need|intend)(?: to)?|no longer (?:wants|plans)(?: to)?|(?:wants|plans|hopes|intends|aims|needs|wishes|decides)(?: to)?|has to|must) ", "", c, flags=re.I)
        return f"do|{' '.join(sorted(keys(bare))) or bare.lower()}", "against" if re.match(r"(?:do not|doesn't|does not|no longer)", c, re.I) else "for", True
    if category == "event" and not _happened(c):
        return f"event|{' '.join(sorted(keys(c))) or c.lower()}", "", True
    if m := re.match(r"my (.+?) (?:is|are) (.+)$", c, re.I):
        return f"my|{' '.join(sorted(keys(m[1]))) or m[1].lower()}|is", _value(m[2]), True
    if re.match(r"my (?:[\w' ]+ )?(?:birthday|anniversary|date of birth)$", c, re.I):
        return f"my|{' '.join(sorted(keys(c)))}|is", "", True
    if (m := re.match(r"(?:(never|no longer|doesn't|does not) )?(lives?|works? (?:at|for|as)|stud(?:y|ies) (?:at|in)|weighs?)\b (.+)$", c, re.I)):
        return f"i|{plain(m[2].split(' ')[0])}", (("not " if m[1] else "") + _value(m[3])), True
    if m := re.match(r"is (\d+)(?: years old)?$", c, re.I):
        return "i|age", m[1], True
    bare = re.sub(r"^(?:(?:is|are) (?:not|no longer)|doesn't|does not|never|no longer|did not) ", "", c, flags=re.I)
    return f"{category}|{' '.join(sorted(keys(bare))) or bare.lower()}", "against" if bare != c else "for", bare != c or category != "event"


def _value(text: str) -> str:
    return " ".join(sorted(keys(text))) or text.lower().strip()


def _happened(c: str) -> bool:
    first = c.split(" ")[0].lower()
    return first in rules.PAST or first.endswith("ed") or first in ("did", "used", "has")


# ---------------------------------------------------------------- Contradictions

def conflicts(memories: list[dict]) -> list[tuple[dict, dict, str]]:
    """Pairs that can't both be true, each with why."""
    found = []
    seen = [(m, *slot(m["content"], m["category"], m["subject"])) for m in memories if m["status"] == "active"]
    for i, (a, about, value, single) in enumerate(seen):
        for b, about2, value2, single2 in seen[i + 1:]:
            if about == about2 and value != value2 and (single or single2):
                found.append((a, b, "they say opposite things" if {value, value2} == {"for", "against"} else "only one of them can be right"))
            elif a["category"] == b["category"] == "preference" and (why := _opposed(a["content"], b["content"], about, about2, value, value2)):
                found.append((a, b, why))
    return found


def _opposed(a: str, b: str, about: str, about2: str, value: str, value2: str) -> str | None:
    if (x := re.match(r"prefers (.+?) (?:to|over|than|rather than) (.+)$", a, re.I)) and (y := re.match(r"prefers (.+?) (?:to|over|than|rather than) (.+)$", b, re.I)):
        if keys(x[1]) == keys(y[2]) and keys(x[2]) == keys(y[1]):
            return "each one puts the other first"
    if value != value2:
        return None
    k, k2 = set(about.split("|")[1].split()), set(about2.split("|")[1].split())
    if len(k ^ k2) == 2 and k & k2:  # "working at night" and "working in the morning"
        x, y = (k - k2).pop(), (k2 - k).pop()
        if any({x, y} == {stem(p), stem(q)} for p, q in OPPOSITES):
            return "they pull in opposite directions"
    return None

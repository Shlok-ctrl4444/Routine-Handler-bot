"""Who is being spoken to: "Hey Appolo" or "Hey Kronos", however it is typed or misheard."""
import re

HEY = r"(?:hey|hay|hi|hello|hiya|ok|okay|yo)"
# How people and speech recognition write it.
APPOLO = r"(?:a[ -]?p+[aeou]l+[aeou]w?s?|up+ol+o|a polo|app all ?o|apple ?o)"
_CALLED = re.compile(rf"^\W*(?:{HEY}\b[\s,.!]*{APPOLO}\b|{APPOLO}\b(?=\s*[,:!.?]|\s*$))[\s,.!?:;-]*", re.I)
_LAST = re.compile(rf"(?<=\w)[\s,]+(?:{HEY} )?appol+o(?=[\s.!?]*$)", re.I)
_KRONOS = re.compile(rf"^\W*(?:{HEY}\b[\s,.!]*(?:kronos|chronos|cronos|kronus|cronus)\b|(?:kronos|chronos|cronos)\b(?=\s*[,:!.?]|\s*$))[\s,.!?:;-]*", re.I)


def addressed(text: str) -> tuple[str | None, str]:
    """("appolo", "remember that I like tea") from "Hey Appolo, remember that I like tea". None when no name is said first."""
    if m := _CALLED.match(text):
        return "appolo", text[m.end():].strip()
    if m := _KRONOS.match(text):
        return "kronos", text[m.end():].strip()
    return None, text


def without_name(text: str) -> str:
    return _LAST.sub("", addressed(text)[1])


def after_name(heard: str) -> str:
    """What was asked after "Hey Appolo", when the wake model has just heard the name. Speech recognition may have written it in some other way."""
    heard = heard.strip()
    if m := _HEARD.search(heard[:80]):
        return _rest(heard[m.end():])
    if len(heard.split()) <= 5 and not _START.search(heard):
        return _rest(heard) if len(heard.split()) == 1 else ""  # only the name, in a spelling that isn't known
    if m := _START.search(heard):
        return heard[m.start():].strip()
    # The name is at most three words, and usually ends with a comma or a full stop.
    if m := re.match(r"(?:[\w'’]+[\s-]+){0,3}[\w'’]+[,.!?]\s*", heard):
        return _rest(heard[m.end():])
    return _rest(" ".join(heard.split()[2:]))


def _rest(text: str) -> str:
    """Nothing when only a single unclear word is left."""
    text = text.strip().lstrip(" ,.!?;:-")
    return text if len(re.findall(r"\w+", text)) > 1 or re.fullmatch(r"(?:yes|no|yeah|both|undo|thanks|help|stop)\W*", text, re.I) else ""


_HEARD = re.compile(rf"\b(?:{HEY}|pay|they|hate|hair|tay|chase|a)\b[\s,.!-]*(?:{APPOLO}|(?:a|up a?) ?p?[aeo]?l+[aeou]\w{{0,2}}|(?:a|up)? ?(?:pillow|below|ballow|follow)|"
                    r"apple(?:[\s,-]*(?:o|ole|no|low|ow))?|appal\w*|(?:yep|yup)[\s,]+(?:hello|along|alone))\b[\s,.!?:;-]*", re.I)
_START = re.compile(r"\b(?:remember|remind|forget|what|what's|when|where|who|which|why|how|do|does|did|am|save|note|store|delete|update|change|tell|show|i|i'm|my)\b", re.I)

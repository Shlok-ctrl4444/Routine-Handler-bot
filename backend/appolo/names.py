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

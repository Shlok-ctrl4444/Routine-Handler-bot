"""What Kronos passes on to APPOLO. Kronos looks after the day, and APPOLO keeps the memories, so Kronos saves none himself.

"Remember to call home" stays with Kronos, because that is a task.
"""
import re

from backend.appolo.names import APPOLO, HEY

HIM = rf"(?:{HEY} )?{APPOLO}(?:'?s)?(?: (?:memory|memories|brain|mind|notes?))?"
SAVE = r"(?:save|store|put|keep|add|note|remember|write|log|record|send|pass|give|memori[sz]e|tell)"
THIS = r"(?:this|that|it|the following|a note|a memory)"
POLITE = re.compile(r"^(?:(?:please|now|and|also|okay|ok|so|kronos|can you|could you|will you|would you|i want you to|i need you to|i'd like you to)\b[\s,]*)+", re.I)
TOLD = re.compile(rf"(tell|ask|let|have|get|make) {HIM}\b[\s,:]*(?:to )?(.*)$", re.I | re.S)
INTO = re.compile(rf"{SAVE}(?: {THIS})?(?: down)? (?:in|into|to|with|on|for|by) {HIM}(?=\W|$)[\s,.:;-]*(.*)$", re.I | re.S)
THEN = re.compile(rf"(.+?)[\s,.;:-]+(?:and |so |please |then )*{SAVE} {THIS}(?: down)? (?:in|into|to|with|on|for) {HIM}[\s.!?]*$", re.I | re.S)
AROUND = re.compile(rf"{SAVE} (.+?) (?:in|into|to|with|on) {HIM}[\s.!?]*$", re.I | re.S)
PLAIN = re.compile(r"(?:remember|don'?t forget|do not forget|never forget|keep in mind|memori[sz]e|(?:make|take) a note|note down|note|save|store)\b(?: down)?(?: (this|that))?[\s,:]+(?!to\b)(.+)$", re.I | re.S)
ASKING = re.compile(r"(?:what|which|who|whose|when|where|why|how|if|whether|do|does|did|is|are|am|was|were|have|has|can)\b", re.I)
ORDER = re.compile(r"(?:forget|delete|remove|erase|update|change|correct|undo|bring back)\b", re.I)
CLAUSE = re.compile(r"(?:(?i:i|i'm|i've|i'd|i'll|my|the|our|we|he|she|they|his|her|their)|[A-Z][\w']+)\b.* \w+", re.S)
# How his answers look in Kronos's conversation. They start like this so that they can be told apart and never go to a cloud model with the chat.
SAVED, FROM = "Saved in Appolo: ", "From Appolo: "


def passed_on(message: str, previous: str = "") -> str | None:
    """What to give APPOLO, in words he understands, or None when the message is for Kronos. previous is what the user said before it, for "save that in Appolo"."""
    asked = message.replace("’", "'").strip()
    s = POLITE.sub("", asked).strip()
    if re.match(r"(?:.*?\W)?(?:can|could|will|would) you\b", asked[:len(asked) - len(s)], re.I):
        s = s.rstrip(" ?")  # "can you save ...?" asks for it, what is saved is no question
    if m := TOLD.match(s):
        return _told(m[1].lower(), m[2].strip(), previous)
    if (m := THEN.match(s)) and not re.fullmatch(rf"{SAVE}", m[1].strip(), re.I):
        return _keep(m[1], previous)
    if m := INTO.match(s):
        return _keep(m[1], previous)
    if m := AROUND.match(s):
        return _keep(m[1], previous)
    if (m := PLAIN.match(s)) and not s.endswith("?"):
        word, rest = s.split()[0].lower(), m[2].strip()
        if word == "remember" and not m[1]:
            return None if ASKING.match(rest) or re.match(r"(?:me|it|them)\b", rest, re.I) else _keep(rest, "")
        if m[1] and CLAUSE.match(rest):  # "save that" alone may be about the routine
            return _keep(rest, "")
        if word in ("don't", "dont", "do", "never", "keep") and CLAUSE.match(rest):
            return _keep(rest, "")
    return None


def recallable(message: str) -> bool:
    """Whether a question to Kronos may be about something the user told APPOLO, and not small talk or a wish for advice."""
    s = POLITE.sub("", message.strip())
    return bool(ASKING.match(s) or s.endswith("?")) and not re.match(r"(?:why|how (?:are|do i|can|should|to)|should|could|can|what (?:should|can|could|would|do you think)|are you|do you (?!know|remember)|have you|did you)\b", s, re.I)


def _told(how: str, rest: str, previous: str) -> str | None:
    if m := re.match(rf"(?:{SAVE}|know)\b(?: {THIS}(?=\W|$))?(?: down)?(.*)$", rest, re.I | re.S):
        return _keep(m[1], previous)
    if ORDER.match(rest):
        return rest
    if m := re.match(r"about (.+)$", rest, re.I | re.S):
        return f"What do you know about {m[1].strip(' .!?')}?" if how == "ask" else _keep(m[1], previous)
    if how == "ask" and ASKING.match(rest):
        return re.sub(r"^(?:if|whether) ", "do you know if ", rest, flags=re.I).rstrip(" .!?") + "?"
    return _keep(rest, previous) if how in ("tell", "let") or rest else None


def _keep(what: str, previous: str) -> str | None:
    what = re.sub(r"^(?:that|this|the fact that)\b(?=[\s,:]|$)", "", what.strip(" ,:;.-"), flags=re.I).strip(" ,:;.-")
    if re.fullmatch(r"(?:it|this|that|these|those|what i (?:just )?said)?", what, re.I):
        what = "" if previous.strip().endswith("?") else previous.strip(" .!")  # "save that in Appolo", about the message before
    return f"remember that {what}" if what else "remember that"


def in_kronos_words(text: str) -> str:
    """APPOLO's answer, as Kronos tells it."""
    said = re.sub(r"^Got it\. (?:I'll remember that|I've noted that|I've stored these:|I've stored) ", SAVED, text)
    return said if said != text else FROM + text


def without_memories(history: list[dict]) -> list[dict]:
    """The conversation without what was said to and by APPOLO, whose memories have a switch of their own for the cloud."""
    kept = []
    for m in history:
        if m["role"] == "assistant" and m["content"].startswith((SAVED, FROM)):
            if kept and kept[-1]["role"] == "user":
                kept.pop()
            continue
        kept.append(m)
    return kept

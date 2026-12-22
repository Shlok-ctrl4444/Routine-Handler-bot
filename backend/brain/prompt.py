"""Builds what the model sees: instructions, recent messages and the current time."""
import re
from datetime import datetime

SYSTEM = (
    "Your name is Kronos. You are the user's friendly daily companion, and you also look after their routine. Talk like a warm, easygoing friend: "
    "natural, curious and a little playful, in simple words. React to what they said before anything else, and match their mood. "
    "When something is hard for them, be kind and listen before you suggest anything. Ask at most one question, and only when it fits. "
    "Keep small talk to one to three short sentences. When they ask for an explanation, ideas, a story or advice, give a fuller answer. "
    "Write plain text without markdown, bold or emoji, because it is read aloud. "
    "When you suggest a plan for a day, put each step on its own line starting with its time, like: 2 PM to 3 PM: read about options. "
    "Keep each step under fifteen words, use at most six steps, and fit them around what is already planned that day. "
    "The routine lists the days for each activity, so never mention one that isn't on that day. You are an AI: never invent a body, a past or things you did. "
    "Say so when you are not sure of a fact. If they may be in danger or thinking of hurting themselves, gently urge them to contact "
    "someone they trust or local emergency help right away. Bring up what you know about them only when it fits. "
    "Only use times and tasks listed below or told by the user. You have no internet, weather or maps. The app you belong to saves the user's routine, tasks and reminders and speaks reminders "
    "aloud while it is open, when they ask for that in a message of its own. You cannot save or change anything in this answer, so never say you did.")
# About 1,500 tokens. Longer prompts make the first word slow on this laptop.
MAX_CHARS = 6000
BLOCK = 8
# Told the time on every message, a small model works it into every answer. So it only hears it when it matters.
ABOUT_NOW = re.compile(
    r"\b(now|today|tonight|tomorrow|yesterday|currently|next|later|left|remaining|soon|until|still|late|date|"
    r"what day|what time is it|the time|this (morning|afternoon|evening|week)|(in|for) (an?|\d+) (minutes?|hours?|days?))\b",
    re.IGNORECASE)


def build(history: list[dict], now: datetime, background: str = "", about_day: str = "") -> list[dict]:
    """history ends with the user's new message. background is what the skills know about the user, about_day what is on the day it names."""
    # Drop old messages eight at a time. The start then stays the same for several turns,
    # so the model server can reuse its work instead of rereading the whole chat.
    start = 0
    while start + BLOCK < len(history) and sum(len(m["content"]) for m in history[start:]) > MAX_CHARS:
        start += BLOCK
    messages = [{"role": m["role"], "content": m["content"]} for m in history[start:]]
    if about_day and not ABOUT_NOW.search(messages[-1]["content"]):
        messages[-1]["content"] = f"[{about_day}]\n{messages[-1]['content']}"
    # The time goes with the newest message, because changing the instructions would also undo that reuse.
    if ABOUT_NOW.search(messages[-1]["content"]):
        messages[-1]["content"] = f"[Now: {now:%A %d %B %Y, %H:%M}]{' [' + about_day + ']' if about_day else ''}\n{messages[-1]['content']}"
    return [{"role": "system", "content": f"{SYSTEM}\n\n{background}".strip()}, *messages]


class Plain:
    """Takes the markdown out of streamed text, because the page shows it as it is and the voice reads it."""

    def __init__(self): self.held = ""

    def add(self, piece: str) -> str:
        text = self.held + piece
        self.held = re.search(r"[*_#`]*$", text)[0]  # the rest of "**" may come with the next piece
        return re.sub(r"\*{2,}|_{2,}|#{2,} ?|`+", "", text[:len(text) - len(self.held)])

    def rest(self) -> str:
        text, self.held = self.held, ""
        return re.sub(r"\*{2,}|_{2,}|#{2,} ?|`+", "", text)

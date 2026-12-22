"""Builds what the model sees: instructions, recent messages and the current time."""
import re
from datetime import datetime

SYSTEM = (
    "You are the user's friendly daily companion, and you also look after their routine. Talk like a warm, easygoing friend: "
    "natural, curious and a little playful, in simple words. React to what they said before anything else, and match their mood. "
    "When something is hard for them, be kind and listen before you suggest anything. Ask at most one question, and only when it fits. "
    "Keep small talk to one to three short sentences. When they ask for an explanation, ideas, a story or advice, give a fuller answer. "
    "Write plain text without markdown or emoji, because it is read aloud. You are an AI: never invent a body, a past or things you did. "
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


def build(history: list[dict], now: datetime, background: str = "") -> list[dict]:
    """history ends with the user's new message. background is what the skills know about the user."""
    # Drop old messages eight at a time. The start then stays the same for several turns,
    # so the model server can reuse its work instead of rereading the whole chat.
    start = 0
    while start + BLOCK < len(history) and sum(len(m["content"]) for m in history[start:]) > MAX_CHARS:
        start += BLOCK
    messages = [{"role": m["role"], "content": m["content"]} for m in history[start:]]
    # The time goes with the newest message, because changing the instructions would also undo that reuse.
    if ABOUT_NOW.search(messages[-1]["content"]):
        messages[-1]["content"] = f"[Now: {now:%A %d %B %Y, %H:%M}]\n{messages[-1]['content']}"
    return [{"role": "system", "content": f"{SYSTEM}\n\n{background}".strip()}, *messages]

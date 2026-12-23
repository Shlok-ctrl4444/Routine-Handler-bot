"""Opens apps and does simple things on the phone: "open WhatsApp", "call Mom", "set an alarm for 6". Rules only, no model.

It never reaches another person by itself. A call or a message is only prepared, and the user taps the last button.
"""
import asyncio
import json
import re
from datetime import datetime, time, timedelta
from difflib import SequenceMatcher
from urllib.parse import quote

from backend.brain.phone import POLITE, TIME_PART
from backend.skills.routine.skill import CALLED
from backend.skills.routine.times import DAY, _digits, clocks, days, join, say_days, say_time, when

HELP = ('I can open apps, set alarms and timers, find a contact to call or message, play music, search YouTube, Google or Maps, and switch the torch. '
        'Try "open WhatsApp" or "set a timer for 10 minutes".')
# For the cloud model, which can't do any of this itself.
ABLE = ("The app runs on the user's phone and can also open apps, set alarms and timers, prepare a call or a message, play music, search YouTube, Google or Maps, and "
        "switch the torch, when they ask in a short message of its own. If they seem to want that, tell them the words to say, such as: open WhatsApp.")
CONTACTS = 'I need to see your contacts for that. Go to the Phone tab, find "Opening apps and more" and tap Allow contacts.'
LOCKED = "Please unlock your phone first, then ask me again."
WHILE_LOCKED = ("torch", "media", "volume")
FAILED = "Your phone didn't let me do that."

# Other words for an app, best first. The names are compared without spaces and capitals.
CALLED_ALSO = {
    "insta": ["instagram"], "ig": ["instagram"], "fb": ["facebook"], "yt": ["youtube"], "whatsup": ["whatsapp"], "wa": ["whatsapp"], "twitter": ["x"], "snap": ["snapchat"],
    "browser": ["chrome", "samsunginternet", "internet", "firefox"], "internet": ["samsunginternet", "chrome"], "mail": ["gmail", "email", "outlook"], "email": ["gmail", "email", "outlook"],
    "dialer": ["phone"], "dialler": ["phone"], "sms": ["messages"], "text": ["messages"], "gallery": ["gallery", "photos"], "photos": ["photos", "gallery"],
    "music": ["spotify", "youtubemusic", "samsungmusic", "music"], "files": ["myfiles", "files", "filemanager"], "store": ["playstore"], "appstore": ["playstore"], "gpay": ["googlepay", "gpay"],
    "alarm": ["clock"], "timer": ["clock"], "maps": ["maps", "googlemaps"], "notes": ["samsungnotes", "notes", "keepnotes"],
}
FAMILY = [{"mom", "mum", "mummy", "mommy", "maa", "ma", "mama", "mother", "amma", "ammi", "mumma", "momma"}, {"dad", "daddy", "papa", "father", "baba", "abba", "appa", "pappa", "pitaji"}]

APP = r"(youtube|you tube|google|spotify|(?:the )?(?:google )?play ?store|(?:google )?maps?)"
SWITCHES = {r"wi-?\s?fi": ("wifi", "Wi-Fi"), r"bluetooth|blue tooth": ("bluetooth", "Bluetooth"), r"(?:mobile |cellular )?data": ("data", "mobile data"),
            r"(?:mobile )?hot ?spot": ("hotspot", "hotspot"), r"location|gps": ("location", "location"), r"(?:air|aero)plane mode|flight mode": ("airplane", "flight mode"),
            r"dark mode|brightness|display": ("display", "display"), r"battery saver|power saving(?: mode)?|battery": ("battery", "battery"),
            r"do not disturb|dnd|sound|ringtone": ("sound", "sound"), r"nfc": ("nfc", "NFC")}
NOT_A_NAME = re.compile(r"(?:me|it|that|this|him|her|them|everyone|back|off|is|was|isn't|will|has|does|doesn't|won't)\b", re.I)
NOT_MUSIC = re.compile(r"(?:with|in|on|at|for|against)\b|(?:.* )?(?:games?|chess|cricket|football|badminton|tennis|basketball|cards|ludo|carrom|outside)$", re.I)
# Answers that name someone from the contacts. See without_people().
NAMES_SOMEONE = re.compile(r"Tap the call button to ring|Check it and tap send\.$|^Here's your chat with |with the full name\.$|in your contacts\.$")
OWN_WORDS = re.compile(r"(?:routine|tasks?|schedule|reminders?|to-?do(?: list)?|plan|day)\b", re.I)


def norm(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower())


def parse(message: str, now: datetime) -> dict | None:
    """What the user wants the phone to do, or None when it is something else. Names of apps and people are still as said."""
    said = CALLED.sub("", message).strip().replace("’", "'")
    if len(said) > 300 or "\n" in said:
        return None
    s = re.sub(r"[\s,]*\b(?:please|for me|right now|now)$", "", POLITE.sub("", said).strip(" .!?"), flags=re.I).strip(" .!?,")
    low = s.lower()
    if re.fullmatch(r"(?:what|which) (?:apps?|things) can you (?:open|do(?: on (?:my|this|the) phone)?)|(?:open|launch|control) (?:other |my |any |all )?(?:apps?|(?:the |my )?phone)", low):
        return {"do": "help"}

    # Switches
    if m := re.fullmatch(r"(?:(?:turn|switch|put) )?(on|off)? ?(?:the |my )?(?:torch|flash ?light)(?: (on|off))?", low):
        if m[1] or m[2]:
            return {"do": "torch", "on": (m[1] or m[2]) == "on"}
    for words, (page, name) in SWITCHES.items():
        if re.fullmatch(rf"(?:turn|switch|put) (?:on|off) (?:the |my )?(?:{words})|(?:(?:turn|switch|put) )?(?:the |my )?(?:{words}) (?:on|off)|(?:enable|disable|connect) (?:the |my )?(?:{words})", low):
            return {"do": "settings", "page": page, "name": name, "switch": True}
        if re.fullmatch(rf"(?:open|show)(?: me)? (?:the |my )?(?:{words}) settings?", low):
            return {"do": "settings", "page": page, "name": name, "switch": False}
    if m := re.fullmatch(r"(?:(?:turn|set|put) )?(?:the |my )?volume (?:to |at )?(\d{1,3})(?: ?%| percent)?", _digits(low).strip()):
        return {"do": "volume", "to": min(100, int(m[1]))}
    if re.fullmatch(r"(?:(?:turn|put|raise|increase) )?(?:(?:the|my) )?(?:volume up|up (?:the )?volume|(?:raise|increase) (?:the )?volume)|(?:raise|increase|turn up) (?:the |my )?volume|(?:make it |a bit |much )?louder", low):
        return {"do": "volume", "by": 1}
    if re.fullmatch(r"(?:(?:turn|put) )?(?:the |my )?volume down|(?:lower|decrease|reduce|turn down) (?:the |my )?volume|(?:make it |a bit |much )?(?:quieter|softer)", low):
        return {"do": "volume", "by": -1}
    if re.fullmatch(r"mute(?: (?:it|the phone|my phone|the volume|the music|the sound))?", low):
        return {"do": "volume", "to": 0}

    # Music that is already there
    heard = r"(?:the |my |this |some )?(?:music|songs?|tracks?|video|playback)"
    if re.fullmatch(rf"pause(?: {heard})?|stop (?:playing )?{heard}|stop playing", low):
        return {"do": "media", "key": "pause"}
    if re.fullmatch(rf"(?:resume|continue|unpause|play)(?: playing)? {heard}", low):
        return {"do": "media", "key": "play"}
    if re.fullmatch(r"(?:(?:play )?(?:the )?next|skip(?: this| the)?|change the) (?:song|track|video|one)", low):
        return {"do": "media", "key": "next"}
    if re.fullmatch(r"(?:play |go back to )?(?:the )?(?:previous|last) (?:song|track)", low):
        return {"do": "media", "key": "previous"}

    # Clock
    if re.fullmatch(r"(?:cancel|delete|remove|stop|turn off|show|open|see|list|what are|check)(?: me)?(?: all)?(?: of)?(?: the| my)?(?: \S+){0,2} (?:alarms?|timers?)", low):
        return {"do": "alarms", "timer": "timer" in low, "show": bool(re.match(r"show|open|see|list|what|check", low))}
    if re.match(r"(?:set|start|put|create|make|begin|run|give me|i need|\d+|an? |half)", low) and re.search(r"\btimer\b", low) or re.match(r"timer\b", low):
        seconds, rest = length(low)
        label = re.search(r"\b(?:to|called|named|for)\s+((?!and\b)[a-z].*)", re.sub(r"\s+(?:for\s*)?$", "", re.sub(r"^.*?\btimer\b", "", rest)))
        return {"do": "timer", "seconds": seconds, "label": label[1].strip() if label else ""}
    waking = re.match(r"wake me\b", low)
    if waking or re.match(r"(?:(?:set|put|create|make|add)(?: up)? )?(?:an? |the |my |another )?(?:morning )?alarm\b", low):
        return _alarm(s, now, bool(waking))

    # Finding things
    if m := re.fullmatch(rf"(?:open )?{APP}(?: and|,) (?:search(?: for)?|look for|find|play|show(?: me)?|look up) (.+)", s, re.I) or re.fullmatch(rf"search (?:on |in )?{APP} for (.+)", s, re.I):
        return _search(m[1], m[2])
    if m := re.fullmatch(rf"(?:search(?: for)?|look for|find|play|show(?: me)?|look up|watch|put on) (.+?) (?:on|in|from) {APP}", s, re.I):
        return _search(m[2], m[1])
    if m := re.fullmatch(r"(?:(?:get |give |show )?(?:me )?(?:the )?(?:directions|route|way)|navigate(?: me)?|take me|drive me|how do i get) (?:to|for) (.+)", s, re.I):
        return {"do": "view", "say": f"Here's the way to {m[1]}.", "uri": f"https://www.google.com/maps/dir/?api=1&destination={quote(m[1])}"}
    if m := re.fullmatch(r"(?:find|show(?: me)?|search for|where(?:'s| is| are)) ((?:the |an? )?(?:.+ (?:near me|nearby|near here|around here)|(?:nearest|closest) .+))", s, re.I):
        return _search("maps", m[1])
    if (m := re.fullmatch(r"(?:google|search (?:the (?:web|internet) for|online for|for)) (.+)", s, re.I)) and not OWN_WORDS.search(m[1]):
        return _search("google", m[1])
    if m := re.fullmatch(r"(?:install|download) (?:the )?(.+?)(?: app)?", s, re.I):
        return _search("play store", m[1])
    if m := re.fullmatch(r"play (?:me )?(?:the |a |some )?(?:(?:songs?|music|tracks?|album) )?(?:by |called |named |from )?(.+)", s, re.I):
        return None if _timed(s) or NOT_MUSIC.match(m[1]) else {"do": "play", "what": m[1]}
    if m := re.fullmatch(r"(?:take|click|record|shoot) (?:an? |my )?(photo|picture|pic|selfie|video)", low):
        return {"do": "camera", "video": m[1] == "video", "selfie": m[1] == "selfie"}

    # People
    if found := _message(s):
        return found
    if m := re.fullmatch(r"(?:call|phone|dial|ring|make (?:a |the )?(?:phone )?call to|give (?=.+ a (?:call|ring)$))(?: up)? ?(.+?)(?: a (?:call|ring))?(?: on (?:the )?(?:phone|mobile))?", s, re.I):
        if re.fullmatch(r"\+?[\d\s()-]{3,20}", m[1]):
            return {"do": "call", "number": re.sub(r"[^\d+]", "", m[1])}
        if not _timed(s) and not NOT_A_NAME.match(m[1]):
            return {"do": "call", "who": m[1]}

    # Apps
    if m := re.fullmatch(r"(open|launch|fire up|start|run|switch to|close|quit|exit|kill)(?: up)? (?:the |my |up )?(.+?)( app(?:lication)?)?", s, re.I):
        verb = m[1].lower()
        if OWN_WORDS.match(m[2]) and not m[3]:
            return None
        return {"do": "close" if verb in ("close", "quit", "exit", "kill") else "open", "app": m[2], "said": bool(m[3]), "sure": verb in ("open", "launch", "fire up") or bool(m[3])}
    return None


def _timed(words: str) -> bool:
    return bool(TIME_PART.search(words))


def _search(where: str, what: str) -> dict:
    where, q = norm(where), quote(what)
    if "tube" in where:
        return {"do": "view", "say": f"Looking for {what} on YouTube.", "uri": f"https://www.youtube.com/results?search_query={q}"}
    if "spotify" in where:
        return {"do": "view", "say": f"Looking for {what} on Spotify.", "uri": f"https://open.spotify.com/search/{q}"}
    if "store" in where:
        return {"do": "view", "say": f"Here's {what} in the Play Store.", "uri": f"https://play.google.com/store/search?c=apps&q={q}"}
    if "map" in where:
        return {"do": "view", "say": f"Looking for {what} on the map.", "uri": f"https://www.google.com/maps/search/?api=1&query={q}"}
    return {"do": "view", "say": f"Searching Google for {what}.", "uri": f"https://www.google.com/search?q={q}"}


def _alarm(s: str, now: datetime, waking: bool) -> dict | None:
    words = re.sub(r"\b(?:to|called|named|labell?ed) (?!\d)(?!half|quarter|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b|eleven\b|twelve\b).*$", "", s, flags=re.I)
    if len(words) < len(s) and re.match(r"to\b", s[len(words):], re.I):
        return None  # a reminder is better, because it says what to do
    label = s[len(words):].partition(" ")[2].strip()
    day, clock = when(words, now)
    if clock is None:
        return None if waking else {"do": "alarm", "time": None}
    found = clocks(re.sub(r"\bin .*", "", words))
    if waking and found and not found[0][2] and 3 <= found[0][0] <= 11 and not re.search(r"\b(?:afternoon|evening|tonight)\b", words, re.I):
        clock = time(found[0][0], found[0][1])  # nobody means 6 in the evening
        if day == now.date() and clock <= now.time():
            day += timedelta(1)
    repeat = ""
    if re.search(rf"\b(?:every|each|daily|weekdays?|weekends?|(?:mon|tues|wednes|thurs|fri|satur|sun)days)\b", words, re.I):
        repeat = days(words)
    elif day and datetime.combine(day, clock) - now > timedelta(1):
        return None  # Android's clock only takes the next 24 hours, so this becomes a reminder
    return {"do": "alarm", "time": clock, "days": repeat, "label": label, "today": day == now.date()}


def length(words: str) -> tuple[int, str]:
    """How long in seconds, and the text without it: "1 hour and 30 minutes"."""
    s, total = _digits(words), 0.0
    pattern = r"\b(half an?|an?|\d+(?:\.\d+)?)(?:[ -]+(?:and )?a half)?[ -]*(hours?|hrs?|minutes?|mins?|seconds?|secs?)\b(?: and a half\b)?"
    for m in re.finditer(pattern, s):
        n = 0.5 if m[1].startswith("half") else 1.0 if m[1] in ("a", "an") else float(m[1])
        n += 0.5 if "a half" in m[0] else 0
        total += n * {"h": 3600, "m": 60, "s": 1}[m[2][0]]
    return round(total), re.sub(pattern, " ", s)


def _message(s: str) -> dict | None:
    says = r"(?:\s*:\s*|,?\s+(?:saying|that says|to say|telling (?:him|her|them)(?: that)?|and say|that)\s+)"
    on = r"(?: (?:on|via|through|over|in|using) (?P<via2>whats ?app|sms|text))?"
    m = re.fullmatch(rf"(?:send|write|draft) (?:an? )?(?P<via>whats ?app|sms|text)?\s*(?:message|text|msg)? ?to (?P<who>.+?){on}(?:{says}(?P<text>.+))?", s, re.I)
    m = m or re.fullmatch(rf"(?:send|write) (?P<who>(?!an? |the )\S+(?: \S+)??) (?:an? )?(?P<via>whats ?app|sms|text)?\s*(?:message|text|msg)?{on}(?:{says}(?P<text>.+))", s, re.I)
    m = m or re.fullmatch(rf"(?P<via>text|message|msg|whats ?app|sms) (?:to )?(?P<who>.+?){on}{says}(?P<text>.+)", s, re.I)
    if m:
        who, text = m["who"], m["text"] or ""
        if not text and _timed(s):
            return None
    elif m := re.fullmatch(rf"(?P<via>text|message|msg|whats ?app|sms) (?:to )?(?P<who>.+?){on}", s, re.I):
        who, text = m["who"], None  # where the name ends depends on the contacts
    else:
        return None
    if NOT_A_NAME.match(who):
        return None
    return {"do": "message", "who": who, "text": text, "whatsapp": "whats" in f"{m['via']}{m['via2']}".lower()}


def best(asked: str, names: list[str], also: dict[str, list[str]] | None = None, close: float = 0.8) -> list[int]:
    """Places in names that fit what was asked: usually one, several when it can't tell, none when nothing fits."""
    wanted, plain = norm(asked), [norm(n) for n in names]
    if not wanted:
        return []
    for word in [wanted, *(also or {}).get(wanted, [])]:
        if same := [i for i, n in enumerate(plain) if n == word]:
            return same
    words = set(re.findall(r"\w+", asked.lower()))
    if inside := [i for i, n in enumerate(names) if words <= set(re.findall(r"\w+", n.lower()))]:
        return inside
    if len(wanted) >= 3 and (starts := [i for i, n in enumerate(plain) if n.startswith(wanted)]):
        return starts
    scores = [SequenceMatcher(None, wanted, n).ratio() if n else 0 for n in plain]
    top = max(scores, default=0)
    return [i for i, score in enumerate(scores) if score == top] if top >= close else []


def find_app(asked: str, apps: list[dict], close: float = 0.8) -> dict | None:
    names = [a["name"] for a in apps]
    for words in (asked, re.sub(r"^(?:google|samsung|microsoft|the|my) ", "", asked, flags=re.I)):
        if places := best(words, names, CALLED_ALSO, close):
            return apps[min(places, key=lambda i: len(names[i]))]
    return None


def find_people(asked: str, people: list[dict]) -> list[dict]:
    """One entry for each person who fits. people has a line for every number, the main one first."""
    asked, first = re.sub(r"^(?:my|the|to) ", "", asked.strip(), flags=re.I), {}
    for p in people:
        first.setdefault(norm(p["name"]) or p["name"], p)
    known = list(first.values())
    also = {word: sorted(group - {word}) for group in FAMILY for word in group}
    return [known[i] for i in best(asked, [p["name"] for p in known], also, 0.82)]


def without_people(history: list[dict]) -> list[dict]:
    """The messages without calls and texts to people, so names and texts never go to a cloud model. The last message always stays."""
    hidden = {i for i, m in enumerate(history) if m["role"] == "assistant" and NAMES_SOMEONE.search(m["content"])}
    return [m for i, m in enumerate(history) if i not in hidden and not (m["role"] == "user" and i + 1 in hidden)]


class Device:
    """host is Engine.kt. Its methods here: locked() -> bool, apps() -> JSON, contacts() -> JSON or "" when not allowed, act(JSON) -> whether it worked."""

    def __init__(self, host): self.host = host

    async def answer(self, message: str, now: datetime, saved: list[str] = ()) -> str | None:
        """Does what was asked and says so, or returns None when the message isn't about the phone. saved are names in the routine."""
        wish = parse(message, now)
        return await asyncio.to_thread(self._do, wish, now, saved) if wish else None

    def _act(self, does: str, say: str, **details) -> str:
        if does not in WHILE_LOCKED and self.host.locked():
            return LOCKED
        return say if self.host.act(json.dumps({"do": does, **details})) else FAILED

    def _do(self, wish: dict, now: datetime, saved) -> str | None:
        return getattr(self, f"_{wish['do']}")(wish, now, saved)

    def _help(self, wish, now, saved): return HELP

    def _torch(self, wish, now, saved): return self._act("torch", f"Torch {'on' if wish['on'] else 'off'}.", on=wish["on"])

    def _settings(self, wish, now, saved):
        say = f"Android doesn't let me switch that myself, so here are the {wish['name']} settings." if wish["switch"] else f"Here are the {wish['name']} settings."
        return self._act("settings", say, page=wish["page"])

    def _volume(self, wish, now, saved):
        if "to" in wish:
            return self._act("volume", f"Volume at {wish['to']} percent." if wish["to"] else "Muted.", to=wish["to"])
        return self._act("volume", "Louder." if wish["by"] > 0 else "Quieter.", by=wish["by"])

    def _media(self, wish, now, saved):
        return self._act("media", {"pause": "Paused.", "play": "Playing.", "next": "Next one.", "previous": "Going back one."}[wish["key"]], key=wish["key"])

    def _alarms(self, wish, now, saved):
        thing = "timers" if wish["timer"] else "alarms"
        return self._act("alarms", f"Here are your {thing}." if wish["show"] else f"Here are your {thing}. You can turn them off there.", timer=wish["timer"])

    def _timer(self, wish, now, saved):
        if not 1 <= wish["seconds"] <= 86400:
            return 'How long should it be? Say it like "set a timer for 10 minutes".'
        parts = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((wish["seconds"] // 3600, "hour"), (wish["seconds"] % 3600 // 60, "minute"), (wish["seconds"] % 60, "second")) if n]
        return self._act("timer", f"Timer set for {join(parts)}.", seconds=wish["seconds"], label=wish["label"])

    def _alarm(self, wish, now, saved):
        if wish["time"] is None:
            return 'What time? Say it like "set an alarm for 6:30 AM".'
        day = say_days(wish["days"]) if wish["days"] else "today" if wish["today"] else "tomorrow"
        return self._act("alarm", f"Alarm set for {say_time(wish['time'])} {day}.", hour=wish["time"].hour, minute=wish["time"].minute, days=wish["days"], label=wish["label"])

    def _view(self, wish, now, saved): return self._act("view", wish["say"], uri=wish["uri"])
    def _play(self, wish, now, saved): return self._act("play", f"Looking for {wish['what']}.", what=wish["what"])
    def _camera(self, wish, now, saved): return self._act("camera", "Here's the camera.", video=wish["video"], selfie=wish["selfie"])

    def _open(self, wish, now, saved):
        apps, asked = json.loads(str(self.host.apps())), wish["app"]
        app = (wish["said"] and find_app(f"{asked} app", apps, 0.92)) or find_app(asked, apps) or (find_app(asked.partition(" and ")[0], apps) if " and " in asked else None)
        if not wish["sure"] and (app is None or norm(asked) not in (norm(app["name"]), *(a for a in CALLED_ALSO if norm(app["name"]) in CALLED_ALSO[a])) or norm(asked) in map(norm, saved)):
            return None  # "start gym" is about the routine
        if app is None:
            return f"I can't find an app called {asked} on this phone." if len(asked.split()) <= 4 else None
        if app["id"].startswith("app.kronos/"):
            return "I'm right here."
        return self._act("open", f"Opening {app['name']}.", id=app["id"])

    def _close(self, wish, now, saved):
        app = find_app(wish["app"], json.loads(str(self.host.apps())))
        return f"Android doesn't let me close other apps. You can swipe {app['name']} away in your recent apps." if app else None

    def _person(self, who: str, verb: str) -> tuple[dict | None, str]:
        """The one contact meant, or what to say instead."""
        if self.host.locked():
            return None, LOCKED
        if not (listed := str(self.host.contacts())):
            return None, CONTACTS
        found = find_people(who, json.loads(listed))
        if len(found) == 1:
            return found[0], ""
        if not found:
            return None, f"I can't find {who} in your contacts."
        return None, f"I found {join([p['name'] for p in found[:4]])}{' and others' if len(found) > 4 else ''}. Say \"{verb}\" with the full name."

    def _call(self, wish, now, saved):
        if number := wish.get("number"):
            return self._act("dial", "Here's the number. Tap the call button to ring it.", number=number)
        person, problem = self._person(wish["who"], "call")
        return problem or self._act("dial", f"Here's {person['name']}. Tap the call button to ring.", number=person["number"])

    def _message(self, wish, now, saved):
        who, text = wish["who"], wish["text"]
        if re.fullmatch(r"\+?[\d\s()-]{5,20}", who):
            person, problem = {"name": who, "number": re.sub(r"[^\d+]", "", who)}, ""
        elif text is None:
            # "text mom I'm late" has no sign of where the name ends, so the longest start that is a contact wins.
            words, text, (person, problem) = who.split(), "", self._person(who, "message")
            for end in range(min(3, len(words) - 1), 0, -1):
                if person or problem in (CONTACTS, LOCKED):
                    break
                person, trouble = self._person(" ".join(words[:end]), "message")
                if person:
                    text, problem = " ".join(words[end:]), ""
                elif trouble.startswith("I found"):
                    problem = trouble
            if problem and problem not in (CONTACTS, LOCKED) and len(words) > 1 and not problem.startswith("I found"):
                problem = f"I can't find {words[0]} in your contacts."
            if text and TIME_PART.match(f" {text}") and len(text.split()) <= 4:
                return None  # "text mom at 7" is something to do later
        else:
            person, problem = self._person(who, "message")
        if problem or not person:
            return problem
        app = "WhatsApp" if wish["whatsapp"] else "text"
        say = f"Here's your {app} message to {person['name']}. Check it and tap send." if text else f"Here's your chat with {person['name']}."
        return self._act("whatsapp" if wish["whatsapp"] else "sms", say, number=person["number"], text=text)

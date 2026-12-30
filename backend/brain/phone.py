"""Stands in for the local model on a phone, which is too slow for one. Rules pick the action instead.

When the rules are unsure, the cloud model picks, but only if the user lets it see their routine. Every answer is still written by
the routine skill, and nothing the cloud model picks can change the routine without the user's yes.
"""
import re
from typing import AsyncIterator

from backend.brain.cloud import Cloud, CloudError
from backend.skills.routine import instructions
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill, name_words
from backend.skills.routine.times import DAY, clocks

NO_CHAT = ("I can look after your routine and open apps right now. Try \"open WhatsApp\", \"what's next?\", \"remind me to call home at 7\" or \"add gym on Monday at 6 pm\". "
           "For everyday chat, connect Cloud chat on the My routine page.")
SHORT = {r"\b(thanks|thank you|thx)\b": "Any time.", r"^(hi|hello|hey|yo|good (morning|afternoon|evening))\b": "Hi! What can I do for you?",
         r"\b(bye|good ?night|see you)\b": "See you later.", r"^(ok|okay|cool|nice|great|got it|alright|never ?mind|yes|no|yeah)\b": "Okay."}
CLOUD_DOWN = "I couldn't reach the cloud model just now, so I can't chat. Your routine and reminders still work."

DAYS = rf"(?:{DAY.replace('(mon', '(?:mon')}|today|tonight|tomorrow|weekdays?|weekends?|every ?day|daily|this week|next week)"
POLITE = re.compile(r"^(?:(?:please|can you|could you|will you|would you|hey|yo|hi|so|and|also|actually|okay|ok|oh|now|no|wait|sorry|yes|yeah|i want you to|i'd like you to)\b[\s,]*)+", re.I)
SMALL_TALK = re.compile(r"(?:hi|hello|hey|yo|thanks?|thank you|thx|ok|okay|cool|nice|great|lol|haha\w*|bye|good (?:morning|night|evening|afternoon)|see you|wow|"
                        r"never ?mind|got it|alright)\b", re.I)
# Where the time starts in "call home at 7", "print my notes tomorrow".
TIME_PART = re.compile(rf"\s+((?:(?:on|at|by|before|after|in|from|every|each|this|next|until|till|around) )*(?:{DAYS}|the (?:morning|afternoon|evening)|noon|midnight|"
                       rf"half|quarter|\d[\d:.]*|an? (?:half )?(?:hour|minute)|half an hour|(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty)\b|"
                       rf"(?:after|before) \w+)\b.*)$", re.I | re.S)
SKIP = re.compile(rf"\b(?:skip|not on|except|don'?t|do not|no longer|only on|only for|also on|also do|as well)\b", re.I)
SHIFT = re.compile(r"(?:(?:please )?(?:move|shift|push|change|make|start|delay|reschedule|bring|postpone|do|put|switch|set|extend|let'?s do|let'?s move)\b)", re.I)
# "Buy eggs tomorrow" is something to do.
DO = re.compile(r"(?:buy|call|ring|pay|send|email|text|message|book|pick up|drop off|return|submit|finish|clean|wash|water|feed|visit|meet|print|order|renew|collect|take|get|fix|write|"
                r"reply|bring|check|study|practi[cs]e|prepare|pack)\b")
LATER = re.compile(r"\b(later|earlier|sooner|back|forward|instead)\b", re.I)


def pick(message: str, items: list[str], tasks: list[str], previous: str = "", topic: str = "") -> str | None:
    """One line in the form of instructions.ACTION_GRAMMAR, or None when the rules are unsure.
    previous is what the assistant said last, and topic is the item that was last changed or asked about. They explain "it"."""
    said = message.strip().replace("’", "'").replace("|", " ")
    s = POLITE.sub("", said).strip(" .!") or said
    low = s.lower().rstrip("?").strip()
    question = said.endswith("?") or bool(re.match(r"(what|when|which|who|how|why|where|am|is|are|do (?:i|you|we|they|my)|does|did|have (?:i|you)|whats|whens)\b", low))
    named = _named(s, items + tasks)
    about = topic if topic and (not previous or name_words(topic) <= name_words(previous)) else _named(previous, items + tasks) or _saved(previous) or topic
    timed = bool(clocks(s)) or bool(re.search(rf"\b{DAYS}\b", s, re.I))

    if SMALL_TALK.match(said) and len(said.split()) <= 5 and not named and not timed:
        return "chat"
    if re.fullmatch(r"(?:what(?:'s| is|s)? )?(?:the )?(?:time|date|day)(?: is it| today| now| is it today| is today)*|what day is (?:it|today)(?: today)?|what'?s today'?s date", low):
        return "time"

    # Reminders and tasks
    if m := re.match(r"add (?:one|an? (?:event|reminder|task)) ((?:for|on) .+?) (?:to|for|called) (.+)", s, re.I):
        return f"add {_name(m[2])}"
    if m := re.match(r"(?:remind me (?:again )?(?:to |about |of |that |when it'?s time (?:to |for ))?|don'?t let me forget (?:to |about )?|alert me (?:to |about )?|"
                     r"(?:ping|notify) me (?:to |about )?|tell me to |wake me |i need a reminder (?:to |for |about )?|set a reminder (?:to |for |about )?)(.*)", s, re.I | re.S):
        woken = re.match(r"wake", s, re.I)
        what, at = _split(f" {m[1]}")
        if woken:
            what = "wake me up"
            return f"{'change' if _named('wake', items) and not re.search(r'in (?:an?|half|[0-9]+)', s) and not clocks(s) else 'remind'} {_name(what)}" + (
                f" | {at}" if not (_named('wake', items) and not clocks(s) and not re.search(r'in (?:an?|half|[0-9]+)', s)) else "")
        if re.match(r"(?:on|at|in|by|tomorrow|today|tonight|every)\b", m[1].strip(), re.I) and (n := re.search(r"\b(?:to|about) (.+)", m[1], re.I)):
            what, at = n[1], m[1][:n.start()].strip()  # "remind me on friday at 6 to call grandma"
        if re.fullmatch(r"(?:it|that|this|them)", what, re.I) and about:
            what = about
        if not question or not said.endswith("?") or re.match(r"(?:can|could|will|would) you\b", said, re.I):
            return f"remind {_name(what)} | {at}"
    if m := re.match(r"(?:set|put|create|make) (?:an? |the )?(?:alarm|reminder|timer) (?:for |at |on |in )?(.+?) (?:to|for|about|called) (.+)", s, re.I):
        return f"remind {_name(m[2])} | {_name(m[1])}"
    if m := re.match(r"((?:in|at|on|by) .+?|tomorrow.*?|tonight),? (?:remind|tell|ping|alert) me (?:to |about )?(.+)", s, re.I):
        return f"remind {_name(m[2])} | {_name(m[1])}"
    if m := re.match(r"(?:add|put) (.+?) (?:on|to|in|into) (?:my |the )?(?:to-?do |tasks? )?(?:list|tasks?|to-?dos?)$", s, re.I):
        return f"task {_name(_split(m[1])[0])} | {_split(m[1])[1]}"
    if not question and re.match(r"(?:don'?t|do not|stop) (?:wake|waking)", low) and _named("wake", items):
        return f"change {_named('wake', items)}"

    # Finished
    if m := re.match(r"(?:i(?:'ve| have|'m)? (?:just |already |now )*(?:finished|did|done with|done|completed|submitted|sent|paid|handed in)|(?:just )?finished|done with|completed) (?:with )?(.+)", s, re.I):
        what = re.sub(r"\b(?:for )?(?:today|just now|already|now)$", "", m[1]).strip()
        if not question and (named or not re.match(r"(?:it|that|not|n't|a lot|nothing|well)\b", what, re.I)):
            verb = re.match(r"i(?:'ve| have)? (?:just )?(sent|paid|submitted)", s, re.I)
            one = named and not re.search(r",|\band\b", what)
            return f"done {_name(named if one else what)}" if named or not verb else "chat"
        if not question and re.match(r"(?:it|that)\b", what, re.I) and about:
            return f"done {about}"
    if named and not question and (re.fullmatch(r".{2,40}\b(?:done|finished|completed)", low) or named in tasks and re.match(
            r"i(?:'ve| have)? (?:just |already )?(?:bought|made|called|got|cleaned|wrote|written|picked|washed|booked|cooked|fixed|read|watered|returned|emailed|messaged|took|fed)\b", low)):
        return f"done {named}"
    if named and not question and re.search(r"\b(?:it'?s done|is done|is over|is finished)\b", low):
        return f"done {named}"

    # Looking after what is said about the user
    if re.search(r"\bwhat (?:do|did|have) (?:you|i) (?:know|told? you|tell you|remember|say)\b.*\b(?:me|myself)\b", low):
        return "facts"
    if re.search(r"\b(?:how (?:was|is|has|did)|did i|have i)\b.*\b(?:my (?:day|week|month|habits?)|this week|habits|do (?:well|today|this week))\b", low) and not named:
        return f"summary {_name(low)}"

    # Taking out
    if m := re.match(r"(?:take|leave|drop|kick|throw) (.+?) (?:out|off)\b(?: of (?:my|the) (?:routine|schedule|list))?", s, re.I):
        return f"delete {_name(m[1])}"
    if m := re.match(r"(?:drop|delete|remove|cancel|forget about|get rid of|scrap) (?:the |my )?(.+)", s, re.I):
        target = _named(m[1], items + tasks)
        if target and re.search(rf"\bon {DAYS}\b", m[1], re.I) and target in items:
            return f"change {target}"
        if target or re.match(r"(?:it|that|this|them|the other)\b", m[1], re.I):
            return f"delete {target or about or 'it'}"

    # Questions
    if re.search(r"\bfree\b|\bgaps?\b|\bbusy\b|\bavailable\b|\bspare time\b|\bhave (?:any |some |enough )?time (?:for|to|at|on)\b", low) and (question or re.match(r"(?:show|tell|find)", low)):
        return f"free {_name(low)}"
    if question and re.search(r"\b(?:left|remaining|still (?:to|have|left|coming))\b", low) and not re.search(r"\bleft (?:to|for)? ?do\b", low):
        return "left"
    if question and re.search(r"\bleft to do\b|\bto-?do\b|\bpending\b|\bmy tasks\b|\bmy reminders\b", low) or re.fullmatch(r"(?:my )?(?:tasks|reminders|to-?dos?)", low):
        return "tasks"
    if re.fullmatch(r"(?:and )?(?:what'?s|what is|what comes|whats(?: up)?|what'?s (?:coming )?up|when'?s|what do i have) (?:my |the |coming )?(?:next|up)(?: thing| one| up| for me| on my (?:schedule|routine|list|day))?(?: today)?|next", low) \
            or re.search(r"\b(?:supposed to|should i) (?:be )?(?:do|doing)\b.*\bnow\b|\bwhat now\b|\b(?:right|just) now\b", low) and question and not re.search(r"\b(?:feel|why)", low):
        return "next"
    if question and "that day" in low and (day := re.search(rf"\b{DAYS}\b", previous, re.I)):
        return f"schedule {day[0]}"
    if about and re.fullmatch(r"(?:when|what time|how long|what days?) (?:is|does|do) (?:it|that)(?: (?:start|end|finish|take|last|again))*", low):
        return f"when {about}"
    if named and question and not re.search(r"\b(?:should|why|tips?|worth|good|bad|how (?:do|can|to))\b", low) and not re.search(r"\b(?:after|before)\b", low):
        if not (named in tasks and named not in items and timed and re.search(r"\bwhat\b", low)):
            return f"when {named}"
    if m := re.match(r"(?:when|what time|(?:what|which) days?|how long) (?:do|does|is|are|am|will|should)(?: i| my| the)? ?(.+)", low):
        eat = re.search(r"\beat\b", m[1]) and next((n for n in items if re.search(r"dinner|lunch|breakfast|eat|supper", n, re.I)), None)
        if eat:
            return f"when {eat}"
        if not re.search(r"\b(?:the|sun|world|people|it)\b", low):
            return f"when {_name(m[1])}"
    if re.search(r"\b(?:my|the|today'?s|tomorrow'?s|todays|tomorrows|whole)\b.{0,12}\b(?:plan|schedule|day|routine|agenda|timetable)\b", low) and (
            question or re.match(r"(?:show|tell|read|give|list|say)\b", low)) or re.match(rf"(?:my |the )?(?:schedule|plan|routine)(?: for| on)? {DAYS}", low):
        return f"schedule {_name(low)}"
    if question and re.search(rf"\b(?:do i have|have i got|is there|are there|what'?s on|whats on|anything|happening|first|last|planned|what about|how about|and|what do i have|look like|like)\b", low) and (
            timed or re.search(r"\b(?:anything|that day|(?:after|before) \w+)\b", low)):
        return f"schedule {_name(low)}"
    if (question or len(low.split()) <= 3) and re.fullmatch(rf"(?:what about |how about |and |on )*(?:on )?{DAYS}", low):
        return f"schedule {_name(low)}"

    # Changing what is saved. A question never changes anything.
    if not question:
        if re.search(rf"\bon {DAYS},? (?:i|we|let me)\b", low) and named in items:
            return f"change {named}"
        if named and named in items and (re.match(r"(?:add|put)\b", low) and re.search(r"\b(?:also|too|other days|all days|every day|as well)\b", low)
                                         or SHIFT.match(s) and (timed or LATER.search(low)) or SKIP.search(low) and timed
                                         or re.search(r"\bshould (?:only |also |just )?(?:be|start|end|finish)\b", low) or re.search(r"\bis (?:only|now|actually)\b", low)):
            if not re.search(r"\b(?:i want|i'd like) to (?:start )?", low):
                return f"change {named}"
        if named and named in items and (re.match(r"no\b(?!,)", said, re.I) and timed or SHIFT.match(s) and re.search(r"\b(?:minutes?|mins?|hours?|hrs?)\b", low)):
            return f"change {named}"
        if named and named in tasks and SHIFT.match(s) and timed:
            return f"change {named}"
        if about and re.match(r"(?:add |do |put |make )?(?:it |that )?(?:the )?same\b", low):
            return f"change {about}"
        if about and timed and re.match(r"(?:also|only|just) (?:do|add|put|have) (?:it|that)\b", low):
            return f"change {about}"
        if about and (SKIP.match(low) and timed or re.match(r"(?:(?:move|shift|push|change|make|start|do|put|set|extend|delay|bring|let'?s do) )?(?:it'?s?|that'?s?|this|them)\b", low) and (timed or LATER.search(low))
                      or re.match(r"(?:add|also|only|just|not|skip|but|on|from|till|until|same|(?:its?|it'?s) (?:at|on|now))\b", low) and timed and len(low.split()) <= 9
                      and not re.match(r"add (?!(?:it|that|this|the same|same|one)?\s*(?:on |for |to )?(?:" + DAYS + r"|other days|all)\b)", low)
                      or re.fullmatch(rf"(?:and |on )*{DAYS}(?:,? (?:and )?{DAYS})* (?:also|too|as well)", low)
                      or re.match(r"(?:start|end|finish) (?:it )?(?:an? |half|\d)", low)):
            return f"change {about}"
        if m := re.match(rf"on {DAYS} (?:let me |i (?:do |have |want to )?|we (?:do |have )?)(\w+)", low):
            if target := _named(m[1], items):
                return f"change {target}"
        if m := re.match(r"(?:i (?:have|need|must|got|gotta|ought) to |i(?:'ve| have) got to |i must |i gotta |i need |need to |have to |gotta )(.+)", s, re.I):
            what, at = _split(m[1])
            return f"task {_name(what)} | {at}"
        if (m := re.match(r"i (?:should|better|will|'ll) (.+)", s, re.I)) and _split(m[1])[1] != "none" and not named:
            return f"task {_name(_split(m[1])[0])} | {_split(m[1])[1]}"
        if m := re.match(r"(?:add|put|create|schedule(?! for\b)|book|i want to (?:start |add |do )?|i'd like to (?:start |add |do )?|start|include)\s?(?:a |an |the )?(.+)", s, re.I):
            wants = re.match(r"i(?:'d| want)", s, re.I)
            what = re.sub(r"\b(?:in|to|into|on) (?:my|the) (?:routine|schedule|day)\b|^(?:schedule|activity|slot|time) (?:in which i|where i|when i|for|to) ", " ", m[1], flags=re.I)
            what, at = _split(f" {what.strip()}")
            if what.strip() and (not wants or re.search(r"\d|\b(?:at|from|every) ", s) or re.search(r"\b(?:before|after)\b", s, re.I)):
                return f"add {_name(what)}"
        if m := re.match(r"i(?:'ve| have) (?:got )?(?:an? |my |the )?(.+)", s, re.I):
            what, at = _split(m[1])
            if at != "none" and (clocks(at) or re.search(r"\b(?:appointment|meeting|class|call)\b", what, re.I)) and not re.search(r"\b(?:been|had|never)\b", what):
                return f"task {_name(what)} | {at}"
        if re.match(r"(?:on \w+ )?i (?:usually |always |normally )?(?:sleep|wake|get up|go to bed|study|work|eat|have (?:lunch|dinner|breakfast))\b", low) and clocks(s):
            return "routine"
        if DO.match(low) and _split(s)[1] != "none":
            return f"task {_name(_split(s)[0])} | {_split(s)[1]}"
    if len(low.split()) <= 3 and re.fullmatch(r"(?:show |read )?(?:me )?(?:my )?(?:schedule|plan|day|today|routine)", low):
        return "schedule today"
    return None


# How speech recognition writes "Hey Kronos": "Hey, Kranus", "Achronis", "Hey Kron is". The sound before the name may be cut off.
HEARD_NAME = re.compile(r"(?:\b(?:hey|hay|hee|he|hi|okay|ok|pay|holy|who)\b\W*(?:[kcq]h?[rl]?\w{1,4}n[aeiou]\w{0,2}(?:s|sh)|kron\W+is|kron\w*|chron\w*)|"
                        r"^\W*(?:a|the)?\W?(?:[kc]h?r[aou]+h?n[aeiou]?\w?(?:s|sh)|achron\w*|ron[ou]s|on[ou]s|n[ou]s))\b[\W]*", re.I)


def without_name(heard: str, called: bool = False) -> str:
    """What was asked after "Hey Kronos", or nothing if only the name was said. Words from before it are dropped too.
    called means the wake model heard the name, so the first two words are the name even when they are spelled in some other way."""
    heard = heard.strip()
    calls = list(HEARD_NAME.finditer(heard))
    if calls and calls[0].start() < 60:
        rest = heard[calls[-1].end():].strip()
    elif called:
        rest = " ".join(heard.split()[2:])
        rest = rest if len(rest.split()) > 1 else ""
    else:
        rest = heard
    return "" if re.fullmatch(r"(?:he|hey|hay|a|the|uh|um)?\W*", rest, re.I) else rest


def mend(heard: str, saved: list[str]) -> str:
    """Puts right what speech recognition often gets wrong in questions about a routine."""
    heard = re.sub(r"^(?:and my|i) (free|busy)\b", r"am I \1", heard, flags=re.I)
    heard = re.sub(r"\b(to|at|from|till|until) sex\b", r"\1 6", heard, flags=re.I)
    names = " ".join(saved).lower()
    if "gym" in names and "jim" not in names:
        heard = re.sub(r"\b(?:jim|gem)\b", "gym", heard, flags=re.I)
    return heard


def _named(words: str, names: list[str]) -> str | None:
    """The saved item that the words mention, or None. The closest and longest name wins."""
    said = name_words(words)
    whole = [n for n in names if name_words(n) <= said]
    if whole:
        return max(whole, key=lambda n: (len(name_words(n)), len(n)))
    near = [n for n in names if len(name_words(n) & said) * 2 >= len(name_words(n)) and any(len(w) > 2 for w in name_words(n) & said)]
    return near[0] if len(near) == 1 else None


def _saved(previous: str) -> str | None:
    """What an answer was about, when it isn't saved yet: "I'll add yoga from 6 PM ..."."""
    m = re.search(r"(?:I'll (?:add|change that to|take)|^Saved:|^Added to your tasks:) (.+?)(?: from | at | on |\.|,| tomorrow| today)", previous, re.I)
    return m[1] if m else None


def _split(words: str) -> tuple[str, str]:
    """"call home at 7" becomes "call home" and "at 7"."""
    m = TIME_PART.search(words)
    return (words[:m.start()].strip(), m[1].strip()[:90]) if m else (words.strip(), "none")


def _name(words: str) -> str:
    return re.sub(r"\s+", " ", words).strip(" ,.?!")[:60].strip() or "it"


# What the cloud model may answer: the same lines the grammar allows the local model.
LINE = re.compile(r"(?:(?:left|next|tasks|facts|list|routine|time|chat)|(?:schedule|when|free|done|remember|note|summary|add|change|delete) [^|\n]{1,90}|"
                  r"(?:task|remind) [^|\n]{1,90}\| ?[^|\n]{1,90})")


class PhoneModel:
    """Has the methods of LocalModel that the skill and the chat use."""

    def __init__(self, data: Routine, cloud: Cloud):
        self.data, self.cloud = data, cloud
        self.skill: RoutineSkill | None = None  # set once both exist; it knows what "it" is about

    async def start(self):
        pass

    async def close(self):
        pass

    async def complete(self, messages: list[dict], grammar: str, max_tokens: int) -> str:
        may_ask = self.cloud.on and self.cloud.shares
        if grammar != instructions.ACTION_GRAMMAR:  # it asks for a table of a described day
            if may_ask:
                try:
                    return await self.cloud.complete(messages, max_tokens)
                except CloudError:
                    pass
            return "end"
        context, _, message = messages[-1]["content"].rpartition("\nUser: ")
        message = message.removesuffix(" =>")
        spoken = re.findall(r"^Assistant: (.*)$", context, re.M)
        items = [i["activity"] for i in (self.skill.draft or self.data.items() if self.skill else self.data.items())]
        topic = self.skill.topic[0] if self.skill and self.skill.topic and spoken else ""
        line = pick(message, items, [t["text"] for t in self.data.tasks()], spoken[-1] if spoken else "", topic)
        if line is None and may_ask:
            try:
                answer = (await self.cloud.complete(messages, max_tokens)).strip().splitlines()
                line = answer[0].strip() if answer and LINE.fullmatch(answer[0].strip()) else None
            except CloudError:
                pass
        return line or "chat"

    async def reply(self, messages: list[dict]) -> AsyncIterator[str]:
        """Chat needs the cloud model. This runs when it is off or can't be reached."""
        said = messages[-1]["content"].split("\n")[-1]
        for pattern, answer in SHORT.items():
            if len(said.split()) <= 5 and re.search(pattern, said, re.I):
                yield answer
                return
        yield CLOUD_DOWN if self.cloud.on else NO_CHAT

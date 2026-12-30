"""The routine skill: carries out the action the model picked and words the answer in Python."""
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from backend.memory.database import transaction
from backend.skills.routine import instructions, plans, reminders
from backend.skills.routine.calendar import DAYS_AHEAD
from backend.skills.routine.data import Routine
from backend.skills.routine.describe import describe_day, from_model, lasting
from backend.skills.routine.times import (DAY, DAYS, MONTHS, clocks, day_part, days, find_day, join, label, minutes, say_day, say_days, say_time,
                                          say_wait, shift, span, when)

YES = re.compile(r"\b(yes|yeah|yep|yup|sure|ok|okay|save|correct|confirm|perfect|looks good|that's right|go ahead)\b", re.I)
NO = re.compile(r"\b(no|nope|not|cancel|discard|don't|never ?mind|wait|but|wrong)\b", re.I)
# "every day", "on weekdays", "Mondays"; but not "on Monday", which is one day.
REGULAR = re.compile(r"\b(every|each|daily|weekdays|weekends|(mon|tues|wednes|thurs|fri|satur|sun)days)\b", re.I)
IT = re.compile(r"(it|that|this|one|them|those|event|an event|a reminder|a task|something)?", re.I)
QUESTION_OR_ORDER = re.compile(r"(what|whats|when|which|who|how|why|where|am i|do i|did|is|are|can|could|add|put|create|move|change|delete|remove|"
                               r"remember|remind me (to|about)|show|tell|list|call me|my name|i (finished|did|have done))\b", re.I)
AGREED = re.compile(r"(?:yes|yeah|yep|yup|sure|ok|okay|correct|perfect)\b[\s,.!]*(?:and |please |now )*(.+)", re.I | re.S)
# "Hey Kronos, what's next?" is about what's next. Speech recognition may also spell the name with Ch or C.
CALLED = re.compile(r"^\s*(?:(?:hey|hi|hello|ok|okay)[ ,]+)?(?:kronos|chronos|cronos)\b[\s,.!:-]*(?=\w)|(?<=\w)[\s,]+(?:kronos|chronos|cronos)(?=[\s.!?]*$)", re.I)
ORDER = re.compile(r"(?:(?:can|could|will|would) you |please |now |ok(?:ay)? )*(?:add|put|save|include)\b", re.I)
DELETE = re.compile(r"(?:(?:no|please|i said|i meant|i told you to|can you|could you|now|and|just|why\b.{0,80}?)[\s,.!?]*)*"
                    r"(?:delete|remove|cancel|get rid of)\b", re.I | re.S)
DELETE_FILLER = re.compile(r"\b(delete|remove|cancel|get rid of|no|please|i said|i meant|i told you to|can you|could you|now|just|why|is|are|it|its|still|there|"
                           r"that|this|those|these|them|which|both|all|every|everything|from|out|of|times?|entry|entries|tasks?|to-?do|reminders?|activity|"
                           r"activities|routine|schedule|list|one|ones|two)\b|[?!.,]", re.I)
NO_TIME = re.compile(r"\b(any ?time|no (set |fixed |particular )?time|all day|whole day|doesn't matter|don't know|not sure|no idea)\b", re.I)
EVENT = r"(?:events?|meetings?|appointments?|holidays?)"
MONTH_NAMES = "|".join(MONTHS)
STOP = set("a an the my to of for and at in on with some do go have i me up task reminder time session".split())
NO_ROUTINE = ("I don't have your routine yet. Tell me about a usual day with times, "
              "for example: I wake at 7, work from 9 to 5 and go to bed at 11.")


@dataclass
class Answer:
    text: str
    changed: bool = False


@dataclass
class Asked:
    """A question the assistant asked, so the user's next message can answer it."""
    action: str
    text: str
    day: date | None
    at: datetime
    message: str = ""
    days: str = ""
    open: bool = True  # still waiting; afterwards it only explains what "it" means


class RoutineSkill:
    """model needs one method: complete(messages, grammar, max_tokens) -> str."""
    while_open = " as long as Kronos is open"  # the phone app reminds even when it is closed, so it clears this

    def __init__(self, data: Routine, model):
        self.data, self.model = data, model
        self.draft: list[dict] | None = None  # a changed table waiting for the user's yes
        self.asked: Asked | None = None
        self.plan: tuple[date, list[dict]] | None = None  # steps suggested in the chat, waiting for the user's yes
        self.history: list[dict] = []
        self.last_task: int | None = None  # saved most recently, so "no, at 6" can correct it
        self.topic: tuple[str, datetime] | None = None  # the item talked about last, for "push it back an hour"
        self.noticed = False  # whether the last message held something worth remembering
        self.keeps = True  # False when APPOLO keeps the memories. What was saved before stays, and is still used.
        self.pass_on = ""  # what the last message has for APPOLO
        self.start_conversation()
        self.last_deleted = ""  # so "the other one too" is understood

    def start_conversation(self):
        """Facts noticed later join the chat model's instructions in the next conversation. They are already in this one,
        and changing the instructions makes the local model reread everything, which takes many seconds."""
        self.newest_fact = max((f["id"] for f in self.data.facts()), default=0)

    # What the page and the chat model need to know
    def state(self, now: datetime) -> dict:
        return {"notices": self.notices, "keeps": self.keeps, "items": self.data.items(), "draft": self.draft, "facts": self.data.facts(), "tasks": self.data.tasks(), "settings": self.data.settings(),
                "today": now.date().isoformat(), "done": [i["id"] for i in self.data.on(now.date()) if i["done"]]}

    def background(self) -> str:
        """Goes into the chat model's instructions, so it only changes when the user's data does."""
        items, tasks, facts, name = self.data.items(), self.data.tasks(), self.data.facts(), self.data.settings()["name"]
        lines = [f"The user's name is {name}."] if name else []
        lines += ["The user's routine:"] + [f"- {describe(i)}" for i in items] if items else ["The user has not given a routine yet."]
        today = date.today()
        if events := [e for e in self.data.events() if today.isoformat() < e["end"] and e["start"] < (today + timedelta(7)).isoformat()]:
            lines += ["From their calendar:"] + [f"- {self._say_event(e, datetime.now())}" for e in events[:12]]
        if tasks:
            lines += ["Open tasks:"] + [f"- {t['text']}" for t in tasks[:15]]
        recent = (today - timedelta(14)).isoformat()  # an exam from last month is no longer news
        facts = [f for f in facts if (not f["noticed"] or f["id"] <= self.newest_fact) and (not f["day"] or f["day"] >= recent)]
        if facts:
            lines += ["What you know about the user:"] + [f"- {f['text']}" for f in facts[-30:]]
        return "\n".join(lines)

    def about_day(self, message: str, now: datetime) -> str:
        """What is on the day the message is about. Without it a model puts Monday's class on Wednesday."""
        day = find_day(message, now)[0]
        if not day or not now.date() <= day <= now.date() + timedelta(14):
            return ""
        return f"On {day:%A} {day.day} {day:%B} the user has only this planned: {join([slot(i) for i in self._timed(day)]) or 'nothing'}."

    # Answering
    async def answer(self, message: str, previous: str, now: datetime, history: list[dict] | None = None) -> Answer | None:
        """None means the message is ordinary conversation. history holds the messages before this one."""
        self.history = history if history is not None else [{"role": "assistant", "content": previous}] if previous else []
        self.noticed, self.pass_on = False, ""
        try:
            return await self._answer(CALLED.sub("", message), previous, now)
        except ValueError:
            return Answer("I didn't catch what to save. Could you say it another way?")

    async def warm_up(self):
        """Has the model read its instructions once, which takes seconds, before the user waits for it."""
        await self._pick("Hello", "")

    async def _pick(self, message: str, previous: str) -> str:
        return await self.model.complete(
            # The instructions never change, so the model server only reads them once.
            [{"role": "system", "content": instructions.PICK},
             {"role": "user", "content": self._context() + f"User: {message[:1500]} =>"}],
            instructions.ACTION_GRAMMAR, 60)

    def _follow_up(self, message: str, previous: str, now: datetime) -> Answer | None:
        """Reads the message as the answer to the assistant's last question, if it is one."""
        asked = self.asked
        if not asked or not asked.open:
            return None
        asked.open = False
        reply = re.sub(r"\b(u+[mh]+|e+r+m*|hmm+|well|so|please)\b[,.]*", " ", message, flags=re.I).strip(" ,.")
        if not previous or now - asked.at > timedelta(minutes=10) or "?" in reply or len(reply.split()) > 10:
            return None
        if QUESTION_OR_ORDER.match(reply) or self._obvious(reply):
            return None
        if asked.action == "delete":
            if NO.search(reply) and len(reply.split()) <= 4:
                return Answer("Okay, I didn't remove anything.")
            if clocks(reply) or re.search(r"\b(all|both|every)\b", reply, re.I):
                times = reply if re.search(r"\d:\d\d|[ap]\.?m\b|\bat\b", reply, re.I) or not clocks(reply) else f"at {reply}"
                return self._do_delete([], f"remove {asked.text} {times}", now)
            return None
        day, clock = when(reply, now)
        if not asked.text:  # it asked what to add
            if NO.search(reply) or YES.search(reply):
                return Answer("Okay, I left it out.") if NO.search(reply) else None
            text = re.sub(r"^(to|about) ", "", _without_time(reply))
            return self._once(text, day or asked.day, clock, asked.action, now) if text else None
        if clock is None and NO_TIME.search(reply) and asked.action in ("once", "remind"):
            return self._once(asked.text, day or asked.day, None, "task", now)
        if asked.action == "add" and (found := self._borrowed(reply, asked.text)):
            return self._add_item(asked.text, f"{asked.message} {reply}", found)
        if clock is None and day is None:
            return Answer(f"Okay, I left out {asked.text}.") if NO.search(reply) and len(reply.split()) <= 4 else None
        if asked.action in ("once", "remind"):
            if clock and asked.day and find_day(reply, now)[0] is None and not re.search(r"\bin (half|an?|\d+|\w+ (min|hour))", reply, re.I):
                day, clock = when(f"{reply} on {asked.day.day} {asked.day:%B}", now)
            return self._once(asked.text, day, clock, asked.action, now)
        if clock is None:
            return None
        if asked.action == "add":
            return self._do_add([asked.text, "", ""], f"{asked.message} {reply}", now)
        return self._do_move([asked.text, reply, ""], reply, now)

    def _ask(self, question: str, action: str, text: str, now: datetime, day: date | None = None, message="", days="") -> Answer:
        self.asked = Asked(action, text, day, now, message, days)
        return Answer(question)

    def _once(self, text: str, day: date | None, clock: time | None, action: str, now: datetime, end: str | None = None) -> Answer:
        """Saves something that happens once. action "task" needs no time; "once" and "remind" do."""
        if IT.fullmatch(text.strip()):
            if not (self.asked and self.asked.text and now - self.asked.at < timedelta(minutes=10)):
                return self._ask("What should I remind you about, and when?" if action == "remind" else "What should I add?",
                                 action, "", now, day)
            text, day = self.asked.text, day or self.asked.day  # "add it"
        name = f" {say_day(day, now.date())}" if day else ""
        if clock is None and action != "task":
            question = f"What time should I remind you to {text}{name}?" if action == "remind" else f"What time is {text}{name}?"
            return self._ask(question, action, text, now, day)
        if clock and action != "task" and datetime.combine(day, clock) <= now:
            return self._ask(f"{capital(say_time(clock))}{name} has already passed. When should I remind you?", action, text, now)
        task = {"text": text, "day": day and day.isoformat(), "time": clock and clock.strftime("%H:%M"), "end": end}
        self.topic = text, now
        with transaction(self.data.db):
            for t in self.data.tasks():
                if (day or clock) and not t["day"] and not t["time"] and name_words(t["text"]) == name_words(text):
                    self.data.delete_task(t["id"])  # the same thing, now with a time
            self.last_task = self.data.add_task(text, day, task["time"], action != "task", end)
        if action != "task":
            return Answer(f"Saved: {self._say_task(task, now)}. I'll remind you{self.while_open}.", True)
        return Answer(f"Added to your tasks: {self._say_task(task, now)}.", True)

    async def _answer(self, message: str, previous: str, now: datetime) -> Answer | None:
        if answer := self._follow_up(message, previous, now):
            return answer
        if answer := self._about_plan(message, now):
            return answer
        if (m := AGREED.fullmatch(message.strip())) and QUESTION_OR_ORDER.match(m[1]):  # "Yeah. Tell me about my class"
            if self.draft is None:
                return await self._answer(m[1], previous, now)
            self.save(self.draft, now)
            answer = await self._answer(m[1], previous, now)
            return Answer(f"Saved. {answer.text}" if answer else "Saved.", True)
        if self.draft is not None and re.match(r"\s*(no|i said|i meant)\b", message, re.I) and DELETE.match(message.strip()):
            self.draft = None  # the change it offered was the wrong one
        if self.draft is not None and len(message.split()) <= 6:
            if NO.search(message):
                if not clocks(message):  # "no, at 6" is a correction, so let it through
                    self.draft = None
                    return Answer("Okay, I didn't save that.", True)
            elif YES.search(message):
                self.save(self.draft, now)
                return Answer("Saved. " + ("You can ask me about your day any time." if any(i["remind"] for i in self.data.items())
                                          else "On the My routine page you can turn on reminders and daily briefings."), True)
        if self.draft is None and re.fullmatch(r"(yes|yeah|yep|ok|okay|sure|no|nope|nah)( (save (it|that)|please|thanks|thank you))?[ .!]*", message.strip(), re.I):
            return None  # nothing is waiting for a yes or no
        line = self._obvious(message) or await self._pick(message, previous)
        message = re.sub(r"\b(add|create|make|put|set|book|schedule) one\b(?! ?(am|pm|o'clock))", r"\1 it", message, flags=re.I)  # not 1 o'clock
        action, _, rest = line.strip().partition(" ")
        parts = [p.strip() for p in rest.split("|")]
        parts = ["" if p.lower() == "none" else p for p in parts] + ["", "", ""]
        if action == "chat" and DELETE.match(message.strip()):
            action = "delete"
        if action == "remember" and clocks(message) and not re.search(r"\b(remember|not|never|don'?t|before|after|prefer|like|usually)\b", message, re.I):
            action = "routine"  # "I sleep at 11" belongs in the routine
        if action in ("add", "change", "delete") and re.match(r"\s*(do i|did i|have i|is|are|am i|does|when|what|which|how)\b", message, re.I):
            # A question never changes anything.
            action = "when" if find(self._clean(parts[0]), self.data.items(), "activity") else "schedule"
        if ORDER.match(message) and (action in ("schedule", "list", "tasks", "left", "next") or action in ("add", "task", "remind") and re.match(
                r"(all|everything|these|those)\b( of (this|that|it|them|these|those))?($| (to|in|into|on|for)\b)", parts[0], re.I)):  # it asked to add something, not to hear the plan
            return self._ask("What should I add, and at what time?", "once", "", now, find_day(message, now)[0])
        if action == "routine":
            return await self._read_routine(message, now)
        if action == "task" and re.search(r"\bremind me\b|\bdon't let me forget\b", message, re.I):
            action = "remind"
        if action in ("add", "task", "remind"):
            parts[0] = self._clean(parts[0])
        if action == "remind" and re.search(r"\b(hours?|min(ute)?s?) (later|earlier)\b", message, re.I) and not re.search(r"\bremind\b", message, re.I) \
                and find(parts[0], self.data.items(), "activity"):
            action = "change"  # "wake me up half an hour later" moves the saved one
        if action == "remind" and not re.search(r"\b(remind|wake|tell|alert|notify|forget|alarm|ping)", message, re.I):
            action = "add" if self._borrowed(message, parts[0]) or REGULAR.search(message) else "task"
        if action == "add" and not clocks(message) and re.search(r"\b(list|tasks?|to-?do)\b", message, re.I):
            action, parts = "task", [parts[0], parts[1], ""]
        if action in ("add", "task", "remind") and IT.fullmatch(parts[0]):
            day, clock = when(message, now)
            return self._once(parts[0], day, clock, "once" if action == "add" else action, now)
        if action == "add" and not REGULAR.search(message) and not re.search(rf"\b{DAY}\b", message, re.I) and find_day(message, now)[0]:
            return self._once(parts[0], *when(message, now), "once", now)  # "tomorrow" is one day, not a routine
        if action in ("task", "remind") and re.match(r"\s*(no|nope|actually|sorry|i meant|i said)\b", message, re.I):
            if old := next((t for t in self.data.tasks() if t["id"] == self.last_task and find(parts[0], [t], "text")), None):
                return self._change_task(old, message, now)  # a correction, not a second one
        method = getattr(self, f"_do_{action}", None)
        return method(parts, message, now) if method else None

    def _about_plan(self, message: str, now: datetime) -> Answer | None:
        """Offers to save the steps a chat model just suggested, or handles the yes or no to that offer."""
        if self.plan:
            (day, steps), self.plan = self.plan, None
            left_out = re.search(r"\b(?:without|except|but not|skip|leave out|not)\b(.+)", message, re.I)
            if left_out and (YES.search(message[:left_out.start()]) or not NO.match(message.strip())):
                gone = [s for s in steps if closeness(left_out[1], s["text"])]
                if gone and len(gone) < len(steps):
                    return self._save_plan(day, [s for s in steps if s not in gone], message, now)
            elif NO.search(message) and len(message.split()) <= 6:
                return Answer("Okay, I didn't add them.")
            elif YES.match(message.strip()) and len(message.split()) <= 8:
                return self._save_plan(day, steps, message, now)
        if clocks(message) or len(message.split()) > 20 or not (plans.ALL_OF_IT.search(message) or plans.THIS.search(message)):
            return None
        for back, said in enumerate(reversed(self.history[-6:])):
            if said["role"] != "assistant" or said.get("source") == "routine":
                continue
            steps = plans.steps(said["content"])
            if len(steps) < 2 or not (back == 0 or plans.ALL_OF_IT.search(message)):
                return None  # only the newest answer from the chat counts
            place = len(self.history) - 1 - back
            question = self.history[place - 1]["content"] if place else ""
            day = find_day(message, now)[0] or find_day(question, now)[0] or now.date()
            there = self._timed(day)
            steps = [s for s in steps if not any(s["start"] == i["start"] and name_words(i["activity"]) <= name_words(s["text"]) for i in there)]
            if not steps:
                return Answer(f"All of that is already planned {say_day(day, now.date())}.")
            self.plan = day, steps
            timed, rest = [s for s in steps if s["start"]], [s for s in steps if not s["start"]]
            text = f"For {say_day(day, now.date())} I'd add {join([self._say_step(s) for s in timed or rest])}"
            text += f", and as tasks without a time: {join([s['text'] for s in rest])}" if timed and rest else ""
            return Answer(text + ". Shall I save them? Say \"yes, and remind me\" if you also want reminders.")
        return None

    def _say_step(self, s: dict) -> str:
        return slot({"event": True, "activity": s["text"], "start": s["start"], "end": s["end"]}) if s["start"] else s["text"]

    def _save_plan(self, day: date, steps: list[dict], message: str, now: datetime) -> Answer:
        remind = bool(re.search(r"\bremind", message, re.I))
        with transaction(self.data.db):
            for s in steps:
                late = s["start"] and datetime.combine(day, time.fromisoformat(s["start"])) <= now
                self.data.add_task(s["text"], day, s["start"], bool(remind and s["start"] and not late), s["end"])
        return Answer(f"Saved {len(steps)} for {say_day(day, now.date())}: {join([self._say_step(s) for s in steps])}."
                      + (f" I'll remind you when each one with a time starts{self.while_open and ',' + self.while_open}." if remind else ""), True)

    def _timed(self, day: date) -> list[dict]:
        """Everything with a time on one day: routine, calendar and tasks. The same thing saved twice is said once."""
        rows = [i for i in self.data.agenda(day) if i["start"]]
        rows += [{"event": t, "activity": t["text"], "start": t["time"], "end": t["end"]}
                 for t in self.data.tasks() if t["time"] and t["day"] == day.isoformat()]
        once = {}
        for i in sorted(rows, key=lambda i: i["start"]):
            once.setdefault((frozenset(name_words(i["activity"])), i["start"], i["end"]), i)
        return list(once.values())

    def _obvious(self, message: str) -> str | None:
        """Messages whose form settles the action, so the model cannot get them wrong."""
        s = message.strip()
        if re.fullmatch(r"(help|(so )?what (all |else )?(can|do) (you|u) do( for me)?)[ ?.!]*", s, re.I):
            return "help"
        if self.last_deleted and self.history and "removed" in self.history[-1]["content"] and re.fullmatch(
                r"(?:(?:and|also|now) )?the other(?: one)?(?: too| also| as well)?[ .!]*", s, re.I):
            return f"delete {self.last_deleted}"
        if DELETE.match(s) and (clocks(s) or _delete_subject(s)):
            return f"delete {s.replace('|', ' ')}"
        if re.fullmatch(r"(?:please )?(?:what'?s|what is|what do you have in|tell me|show(?: me)?|read(?: me)?|list|see) (?:about )?my "
                        r"(?:whole |full |entire |daily |weekly |current )?routine[?.! ]*", s, re.I):
            return "list"
        if "?" not in s and len(clocks(s)) >= 3 and not re.match(r"(please )?(add|move|remind|change)\b", s, re.I):
            return "routine"
        if m := re.fullmatch(r"(?:my name is|call me|i am called|i'm called) ([\w'’-]+)[.!]*", s, re.I):
            return f"name {m[1]}"
        if re.search(r"\b(what'?s|what is|what was|know|tell me|say) my name\b|^who am i\b", s.replace("’", "'"), re.I):
            return "whoami"
        if re.search(rf"\b(next|upcoming|coming) {EVENT}\b", s, re.I) or (
                re.search(rf"\b({EVENT}|calendar)\b", s, re.I) and period(s, date.today())
                and not re.match(r"(please )?(add|put|create|book|make|remind)\b", s, re.I)):
            return f"events {s.replace('|', ' ')}"
        if m := re.match(r"(?:please )?remember (?!to\b)(?:that )?(.+)", s, re.I | re.S):
            return f"remember {m[1].replace('|', ' ')}"
        if re.match(r"(please )?(add|put|create|book|make)\b.*\bcalendar\b", s, re.I):
            return "calendar"
        if re.search(r"\b(calendar|meetings?|events?|appointments?)\b", s, re.I) and re.match(
                r"(what|which|do i|have i|any|show|read|tell|list|is there|are there)", s, re.I):
            return f"schedule {s.replace('|', ' ')}"
        if re.match(r"(what|which|list|show|read|tell|do i have)\b.*\b(reminders|tasks|to-?dos?|to-do list)\b", s, re.I):
            return "tasks"
        if m := re.match(r"(?:am i|will i be) (?:free|busy|available)\b(.*)", s, re.I):
            return f"free {m[1].strip(' ?').replace('|', ' ') or 'today'}"
        if re.match(r"(when|what time|(what|which) days?|how long) (do|does|is|are|am|will)\b", s, re.I):
            known = [*self.data.items(), *({"activity": t["text"]} for t in self.data.tasks()),
                     *({"activity": e["title"]} for e in self.data.events())]
            subject = re.sub(r"^(when|what time|what|which|how long)|\b(days?|does|is|are|am|will|get|finish|start|end|over)\b|[?|]",
                             " ", s, flags=re.I)
            if find(subject, known, "activity"):
                return f"when {subject.strip()}"
        if m := re.fullmatch(r"(?:what time is|when is|when's) (?:my |the )?(?!it\b|now\b|next\b|this\b|that\b|sun(?:rise|set)\b)([a-z]+)[ ?]*", s, re.I):
            return f"when {m[1]}"  # even when it isn't saved, so the answer says so
        # "class?", "tell me about my class activity"
        m = re.fullmatch(r"(?:(?:tell me |and |what |how )?about )?(?:my |the )?(.+?)(?: activity| task| reminder)?[ ?.!]*", s, re.I | re.S)
        if m and len(m[1].split()) <= 4 and not clocks(s):
            if any(name_words(m[1]) <= name_words(name) for name in self._everything()):
                return f"when {m[1].replace('|', ' ')}"
        return None

    def _everything(self) -> list[str]:
        return ([i["activity"] for i in self.data.items()] + [t["text"] for t in self.data.tasks()] + [e["title"] for e in self.data.events()])

    def change(self, what: dict, now: datetime):
        """A change made on the page. Raises ValueError with a message for the user when it is not valid."""
        action, row = what.get("action"), what.get("id")
        if action == "save":
            self.save(what["items"], now)
        elif action == "settings":
            before = {a.key for a in reminders.due(self.data, now)}
            if what.get("notices") in ("on", "off"):
                self.data.put("notices", what["notices"])
            for name in ("name", "morning", "evening"):
                if name in what:
                    self.data.set(name, what[name])
            reminders.skip_past(self.data, now, before)
        elif action == "discard":
            self.draft = None
        elif action == "mark":
            self.data.mark(int(row), now.date(), bool(what.get("done")))
        elif action == "add_task":
            self.data.add_task(what["text"], date.fromisoformat(what["day"]) if what.get("day") else None)
        elif action == "finish_task":
            self.data.finish_task(int(row), now)
        elif action == "delete_task":
            self.data.delete_task(int(row))
        elif action == "delete_fact":
            self.data.delete_fact(int(row))

    def save(self, items: list[dict], now: datetime):
        before = {a.key for a in reminders.due(self.data, now)}
        self.data.replace(items, now.date())
        reminders.skip_past(self.data, now, before)
        self.draft = None

    def _context(self) -> str:
        """What is saved and what was just said. What changes least comes first, so the model server can reuse its work."""
        now = datetime.now()
        lines = ["Saved: " + ("; ".join(describe(i) for i in self._table()) or "nothing yet")]
        if tasks := self.data.tasks():
            lines.append("Tasks and reminders: " + "; ".join(self._say_task(t, now) for t in tasks[:15]))
        lines += [f"{'User' if m['role'] == 'user' else 'Assistant'}: {' '.join(m['content'].split())[:140]}" for m in self.history[-4:]]
        return "\n".join(lines) + "\n"

    async def _read_routine(self, message: str, now: datetime) -> Answer | None:
        if not clocks(message):  # nothing to read, and the model would invent a routine
            return self._do_list([], message, now)
        items = describe_day(message) or await self._ask_for_table(message)
        if not items:
            return Answer("I couldn't find any times in that. " + NO_ROUTINE.split(". ", 1)[1])
        if len(items) == 1:
            items[0]["start"], items[0]["end"] = likely(items[0]["activity"], message, items[0]["start"], items[0]["end"])
        current = self.data.items()
        for item in items:  # the same activity again is a correction, not a second entry
            current = [c for c in current if c["activity"].lower() != item["activity"].lower()
                       and not (c["start"] == item["start"] and name_words(c["activity"]) == name_words(item["activity"]))]
        return self._propose(current + items, "Here is what I understood: "
                             + join([describe(i, False) for i in items]) + ". Shall I save it?")

    async def _ask_for_table(self, message: str) -> list[dict]:
        text = await self.model.complete([{"role": "system", "content": instructions.READ_ROUTINE},
                                          {"role": "user", "content": message}],
                                         instructions.ROUTINE_GRAMMAR.replace("LINES", str(min(max(len(clocks(message)), 1), 30))), 700)
        items = from_model(text)
        if not re.search(rf"\b({DAY}|weekdays?|weekends?|working days?)\b", message, re.I):
            for item in items:  # no days were named, so any in the table are invented
                item["days"] = "0123456"
        return items

    def _propose(self, items: list[dict], text: str) -> Answer:
        self.draft = sorted(items, key=lambda i: i["start"])
        return Answer(text, True)

    # Questions
    def _do_schedule(self, parts, message, now):
        day = find_day(parts[0], now)[0] or find_day(message, now)[0] or now.date()
        agenda, tasks = self.data.agenda(day), self._tasks_on(day, now)
        items, all_day = self._timed(day), [i["activity"] for i in agenda if not i["start"]]
        tasks = [t for t in tasks if not (t["time"] and t["day"] == day.isoformat())]
        name = say_day(day, now.date())
        if not self._has_plan() and not tasks and not items:
            return Answer(NO_ROUTINE)
        text = f"{capital(name)} you have {join([slot(i) for i in items])}." if items else f"You have nothing planned {name}."
        text += f" All day: {join(all_day)}." if all_day else ""
        return Answer(text + self._say_tasks(tasks, now))

    def _do_left(self, parts, message, now):
        if not self._has_plan():
            return Answer(NO_ROUTINE)
        clock = now.strftime("%H:%M")
        items = [i for i in self.data.agenda(now.date()) if i["start"] and not i["done"] and (i["start"] > clock or ends_later(i, clock))]
        text = f"Still to come today: {join([slot(i) for i in items])}." if items else "Nothing else is planned today."
        return Answer(text + self._say_tasks(self._tasks_on(now.date(), now), now))

    def _do_next(self, parts, message, now):
        if not self._has_plan():
            return Answer(NO_ROUTINE)
        running = [i for start, end, i in self._blocks(now) if start <= now < end]
        text = f"Right now it's {join([label(i) + ' until ' + say_time(i['end']) for i in running])}. " if running else ""
        coming = [(start, label(i)) for start, _, i in self._blocks(now) if start > now]
        coming += [(datetime.combine(date.fromisoformat(t["day"]), time.fromisoformat(t["time"])), t["text"])
                   for t in self.data.tasks() if t["day"] and t["time"]]
        coming = sorted(c for c in coming if c[0] > now)
        if not coming:
            later = self._coming_events(now)
            return Answer(text + (f"Next is {self._list_events(later[:1], now)}." if later else "Nothing else is coming up."))
        start, name = coming[0]
        day = "" if start.date() == now.date() else f" {say_day(start.date(), now.date())}"
        wait = say_wait(round((start - now).total_seconds() / 60))
        return Answer(f"{text}Next is {name} at {say_time(start.time())}{day}, in {wait}.")

    def _coming_events(self, now: datetime) -> list[dict]:
        """Calendar events and dated tasks from now on, by start."""
        tasks = [{"title": t["text"], "start": f"{t['day']}T{t['time'] or '00:00'}", "end": f"{t['day']}T{t['time'] or '23:59'}",
                  "all_day": not t["time"]} for t in self.data.tasks() if t["day"]]
        return sorted((e for e in self.data.events() + tasks if e["end"] > now.isoformat()), key=lambda e: e["start"])

    def _list_events(self, events: list[dict], now: datetime) -> str:
        return join([e["title"] + ("" if e["all_day"] else f" at {say_time(e['start'][11:])}")
                     + f" {say_day(date.fromisoformat(e['start'][:10]), now.date())}" for e in events])

    def _do_events(self, parts, message, now):
        events, wanted, name = self._coming_events(now), period(message, now.date()), "ahead"
        if wanted:
            first, last, name = wanted
            events = [e for e in events if e["start"][:10] <= last.isoformat() and e["end"] > first.isoformat()]
        if not self.data.get("calendar_address") and not events:
            return Answer("Your Google Calendar isn't connected, so I can't see your events. You can connect it on the My routine page.")
        edge = now.date() + timedelta(DAYS_AHEAD)
        limit = f" I can see your calendar up to {edge.day} {edge:%B %Y}." if wanted and last > edge else ""
        if not events:
            return Answer(f"I don't see any events {name}.{limit}")
        if re.search(rf"\bnext {EVENT}\b", message, re.I):
            return Answer(f"Your next event{'' if name == 'ahead' else ' ' + name} is {self._list_events(events[:1], now)}.")
        more = f", and {len(events) - 5} more" if len(events) > 5 else ""
        return Answer(f"{capital(name) if wanted else 'Coming up'}: {self._list_events(events[:5], now)}{more}.{limit}")

    def _do_whoami(self, parts, message, now):
        told = [m[1] for f in self.data.facts() if (m := re.search(r"\bmy name is ([\w'’-]+)", f["text"], re.I))]
        name = self.data.settings()["name"] or (told[-1] if told else "")
        return Answer(f"Your name is {name}." if name else "I don't know your name yet. Say \"call me\" and your name, and I'll remember it.")

    def _do_when(self, parts, message, now):
        items = find(parts[0], self.data.items(), "activity")
        if items:
            self.topic = items[0]["activity"], now
            return Answer(" ".join(f"{describe(i)}{length(i)}." for i in items))
        if tasks := find(parts[0], self.data.tasks(), "text"):
            return Answer(" ".join(f"{self._say_task(t, now)}." for t in tasks))
        ahead = [e for e in self.data.events() if e["end"] > now.isoformat()]
        if events := find(parts[0], ahead, "title"):
            return Answer(f"{self._say_event(events[0], now)}.")
        return Answer(f"I don't see {parts[0]} in your routine, tasks or calendar." if self._has_plan() else NO_ROUTINE)

    def _do_free(self, parts, message, now):
        if not self._has_plan():
            return Answer(NO_ROUTINE)
        day, clock = when(parts[0], now)
        if clock is None:
            day = day or find_day(message, now)[0] or now.date()
            return Answer(self._gaps(day, now))
        at = datetime.combine(day, clock)
        busy = [i for start, end, i in self._blocks(at) if start <= at < end or start == at]
        name = f"at {say_time(clock)} {say_day(day, now.date())}"
        if busy:
            return Answer(f"No, {name} you have {join([slot(i) for i in busy])}.")
        after = [start for start, _, _ in self._blocks(at) if start > at and start.date() == day]
        return Answer(f"Yes, you're free {name}" + (f", until {say_time(min(after).time())}." if after else "."))

    def _do_tasks(self, parts, message, now):
        tasks = self.data.tasks()
        return Answer(f"You have {len(tasks)} open: {join([self._say_task(t, now) for t in tasks])}." if tasks
                      else "You have no open tasks.")

    @property
    def notices(self) -> bool:
        return self.data.get("notices") != "off"

    def _do_note(self, parts, message, now):
        """Quietly keeps something the user mentioned, then lets the conversation go on."""
        words = name_words(message)
        fact, own = parts[0].strip(" ."), name_words(parts[0]) - NOTE_WORDS
        if self.keeps and self.notices and "?" not in message and own and len(own & words) >= 0.6 * len(own):
            day = find_day(message, now)[0]
            if day:  # "on Friday" means nothing next week
                fact += f" ({day:%A} {day.day} {day:%B %Y})"
            self.data.add_fact(fact, now.date(), day)
            self.noticed = True
        return None

    def _do_facts(self, parts, message, now):
        if not self.keeps:
            self.pass_on = "What do you know about me?"
            return None
        facts = self.data.facts()
        return Answer("Here is what I know about you: " + ". ".join(f["text"].rstrip(".") for f in facts) + "." if facts
                      else "You haven't asked me to remember anything yet.")

    def _do_time(self, parts, message, now):
        return Answer(f"It's {say_time(now.time())} on {now:%A} {now.day} {now:%B}.")

    def _do_summary(self, parts, message, now):
        today = bool(re.search(r"\btoday\b", f"{parts[0]} {message}".lower()))
        habits = self.data.habits(now, 1 if today else 7)
        finished = self.data.finished_tasks(now.date() - timedelta(0 if today else 6))
        name = "Today" if today else "In the last seven days"
        if not habits and not finished:
            return Answer(f"{name}, nothing from your routine has come up yet." if self.data.items() else NO_ROUTINE)
        text = ""
        if habits:
            text = (f"{name} you did {sum(h['done'] for h in habits)} of {sum(h['due'] for h in habits)} planned activities: "
                    + join([f"{h['activity'].lower()} {h['done']} of {h['due']}" for h in habits]) + ".")
        if finished:
            text += f" You also finished {join([t['text'] for t in finished])}."
        return Answer(text.strip())

    # Changes that are saved at once
    def _do_task(self, parts, message, now, remind=False):
        if remind and REGULAR.search(message):
            return self._remind_regularly(parts[0], message, now)
        text, words = parts[0], trusted(parts[1], message)
        day, clock = when(words, now) if words else (None, None)
        if when(message, now)[0] is None:  # the model made the day up
            day = None
        elif words and find_day(words, now)[0] is None and (said := find_day(message, now)[0]):  # or left it out
            day, clock = when(f"{words} on {said.day} {said:%B}", now)
        day = day or find_day(message, now)[0]
        if day is None and not clocks(message):  # no time was said, so use the saved one in "after dinner", never the model's guess
            found = self._borrowed(message, text) if remind else None
            day, clock = when(found[0], now) if found else (None, None)
        if remind and not clocks(message) and find_day(message, now)[0] is None and clock is None and (
                items := [i for i in find(text, self.data.items(), "activity") if closeness(text, i["activity"]) > 0.5]):
            return self._remind_of(items[0], now)
        return self._once(text, day, clock, "remind" if remind else "task", now)

    def _do_remind(self, parts, message, now):
        return self._do_task(parts, message, now, remind=True)

    def _remind_regularly(self, text, message, now):
        """"Remind me to take my pills every day at 8" becomes part of the routine."""
        found = span(find_day(message, now)[1], day_part(message))
        if not found:
            return Answer(f"What time should I remind you to {text}?")
        item = {"id": None, "activity": capital(text), "days": days(message), "start": found[0], "end": found[1], "remind": 1}
        return self._propose(self._table() + [item], f"I'll add {describe(item, False)}, with a reminder. Shall I save it?")

    def _remind_of(self, item, now):
        before = {a.key for a in reminders.due(self.data, now)}
        self.data.replace([{**i, "remind": i["remind"] or i["id"] == item["id"]} for i in self.data.items()], now.date())
        reminders.skip_past(self.data, now, before)
        return Answer(f"I'll remind you: {describe(item, False)}.", True)

    def _do_name(self, parts, message, now):
        self.data.set("name", capital(parts[0]))
        return Answer(f"Nice to meet you, {capital(parts[0])}.", True)

    def _do_done(self, parts, message, now):
        names = [n for n in re.split(r",|\band\b", parts[0]) if n.strip()]
        if len(names) == 1 and not name_words(parts[0]) & name_words(message):  # the model named something the user didn't
            named = [n for n in self._everything() if name_words(n) <= name_words(message)]
            parts = named if len(named) == 1 else parts
        everything = re.search(r"\b(all of (them|it)|everything|them all|all my \w+)\b", message, re.I)
        today = [i for i in self.data.on(now.date()) if not i["done"]]
        several = ([i for i in today if i["start"] <= now.strftime("%H:%M")] if everything
                   else [i for i in today if any(i in find(n, today, "activity") for n in names)] if len(names) > 1 else [])
        if len(several) > 1:
            for i in several:
                self.data.mark(i["id"], now.date())
            return Answer(f"Nice. I marked {join([i['activity'].lower() for i in several])} done for today.", True)
        items = find(parts[0], self.data.on(now.date()), "activity")
        tasks = find(parts[0], self.data.tasks(), "text")
        if items and not (tasks and len(tasks) < len(items)):
            waiting = [i for i in items if not i["done"]]
            if not waiting:
                return Answer(f"{items[0]['activity']} is already marked done today.")
            self.data.mark(waiting[0]["id"], now.date())
            return Answer(f"Nice. I marked {waiting[0]['activity'].lower()} done for today.", True)
        if tasks:
            self.data.finish_task(tasks[0]["id"], now)
            return Answer(f"Nice. I ticked off {tasks[0]['text']}.", True)
        return Answer(f"I don't see {parts[0]} in today's routine or your tasks, so I didn't mark anything.")

    def _do_drop(self, parts, message, now):
        tasks = find(parts[0], self.data.tasks(), "text")
        if not tasks:
            return Answer(f"I don't see {parts[0]} in your tasks.")
        self.data.delete_task(tasks[0]["id"])
        return Answer(f"I removed {tasks[0]['text']} from your tasks.", True)

    def _do_remember(self, parts, message, now):
        if not name_words(parts[0]) <= name_words(message):  # keep the user's own words
            parts = [message]
        if not self.keeps:
            if QUESTION_OR_ORDER.match(parts[0]):  # "remember when we met"
                return None
            self.pass_on = f"remember that {parts[0]}"
            return None
        self.data.add_fact(parts[0])
        return Answer(f"I'll remember that: {parts[0].rstrip('.')}.", True)

    # Changes to the routine, which wait for the user's yes
    def _table(self) -> list[dict]:
        return self.draft if self.draft is not None else self.data.items()

    def _do_add(self, parts, message, now):
        name, words = self._clean(parts[0]), _without_length(trusted(parts[2], message) or message)
        found = span(words, day_part(f"{words} {message}")) or self._borrowed(message, name)
        same = [i for i in self._table() if name_words(i["activity"]) == name_words(name)]
        if same and found in (None, (same[0]["start"], same[0]["end"])) and days_said(message)[0] and same[0]["days"] == "0123456" and self.history:
            # "the same on all days" after an answer that listed several: the one that isn't daily yet
            others = [i for i in self._table() if i["days"] != "0123456" and i["activity"].lower() in self.history[-1]["content"].lower()]
            if len(others) == 1:
                same, found = others, None
        if same and (not found or found[0] == same[0]["start"]):  # "add class on Tuesday too"
            return self._change_item(same[0], message, now, adding=True)
        if not found:
            return self._ask(f"What time is {parts[0]}?", "add", parts[0], now, message=message, days=parts[1])
        return self._add_item(name, message, found)

    def _add_item(self, name: str, message: str, found: tuple[str, str | None]) -> Answer:
        start, end = likely(name, message, *found)
        self.topic = name, datetime.now()
        if end is None and (length := lasting(message)):
            end = shift(start, length)
        everyday, named, left_out = days_said(message)
        on = (set("0123456") if everyday or not named else named) - left_out
        item = {"id": None, "activity": capital(name), "days": "".join(sorted(on)) or "0123456", "start": start, "end": end}
        for old in self._table():  # "wake up" next to "wake me up" at the same time is one thing
            if old["start"] == start and name_words(old["activity"]) == name_words(name):
                new = {**old, "days": "".join(sorted({*old["days"], *item["days"]})), "end": end or old["end"]}
                if new == old:
                    return Answer(f"{describe(old)} is already in your routine.")
                return self._propose([i for i in self._table() if i != old] + [new], f"I'll change that to {describe(new, False)}. Shall I save it?")
        return self._propose(self._table() + [item], f"I'll add {describe(item, False)}. Shall I save it?")

    def _do_change(self, parts, message, now):
        """The model only names the item. The new days and time come from the user's words."""
        name = self._clean(parts[0])
        if self.topic and now - self.topic[1] < timedelta(minutes=10) and not name_words(name) & name_words(message):
            name = self.topic[0]  # "skip Wednesdays" is about what was discussed, whatever the model guessed
        items, tasks = find(name, self._table(), "activity"), find(name, self.data.tasks(), "text")
        tasks.sort(key=lambda t: t["id"] == self.last_task)
        if tasks and (not items or closeness(name, tasks[0]["text"]) > closeness(name, items[0]["activity"])
                      or tasks[-1]["id"] == self.last_task and self.history and "Saved: " + tasks[-1]["text"] in self.history[-1]["content"]):
            return self._change_task(tasks[-1], message, now)
        if not items:
            return Answer(f"I don't see {name} in your routine or tasks.")
        return self._change_item(items[0], message, now)

    def _change_item(self, old: dict, message: str, now: datetime, adding: bool = False) -> Answer:
        self.topic = old["activity"], now
        new = {**old, "days": new_days(message, old["days"], adding)}
        if not new["days"]:
            return self._propose([i for i in self._table() if i is not old and i != old],
                                 f"I'll take {describe(old, False)} out of your routine. Shall I save that?")
        if span_ := self._new_span(message, old):
            new["start"], new["end"] = span_
        if new == old:
            if adding:
                return Answer(f"{describe(old)} is already in your routine.")
            return self._ask(f"What should I change about {label(old)}? Tell me the new days or time.", "move", old["activity"], now)
        return self._propose([new if i == old else i for i in self._table()], f"I'll change that to {describe(new, False)}. Shall I save it?")

    def _change_task(self, old: dict, message: str, now: datetime) -> Answer:
        day, rest = find_day(message, now)
        if re.search(r"\bin (half an?|an?|\d+) ?(min|hour|hr)", rest):
            day, clock = when(message, now)
        else:
            found = self._new_span(rest, {"activity": old["text"], "start": old["time"], "end": old["end"]})
            clock = time.fromisoformat(found[0]) if found else old["time"] and time.fromisoformat(old["time"])
            day = day or old["day"] and date.fromisoformat(old["day"]) or (now.date() if clock else None)
        if (day and day.isoformat(), clock and clock.strftime("%H:%M")) == (old["day"], old["time"]):
            return Answer(f"What should the new day or time be for {old['text']}?")
        end = old["end"] and clock and shift(old["end"], minutes(clock.strftime("%H:%M")) - minutes(old["time"]))
        answer = self._once(old["text"], day, clock, "remind" if old["remind"] or (clock and not old["time"]) else "task", now, end or None)
        if answer.changed:
            self.data.delete_task(old["id"])
        return answer

    def _new_span(self, message: str, old: dict) -> tuple[str, str | None] | None:
        """A new start and end from the user's words, or None when they say nothing about time."""
        start, end, length_said = old["start"], old["end"], amount(message)
        long = (minutes(end) - minutes(start)) % 1440 if start and end else 0
        moved = re.search(r"\b(later|late|delay|push(?=.*\bby\b)|(?:push|move|put|shift)\b.*\bback|earlier|early|sooner|forward)\b", message, re.I)
        if start and length_said and moved:
            by = -length_said if moved[1].lower() in ("earlier", "early", "sooner", "forward") else length_said
            return shift(start, by), end and shift(end, by)
        if found := self._borrowed(message, old["activity"]):
            return found if found[0] != start else None
        words = _without_length(message)
        said = clocks(words)
        if not said:
            return (start, shift(start, length_said)) if start and length_said else None
        if start and len(said) == 1 and re.search(r"\b(till|until|til|upto|up to|ends?|finish(es)?|over by)\b", words, re.I):
            return start, span(f"{say_time(start)} to {words}")[1]
        found = span(words, day_part(words), near=start)
        return found if found[1] or not long else (found[0], shift(found[0], long))

    def _clean(self, name: str) -> str:
        """The activity alone, when the model copied its days or time too: "swimming on Saturday" is swimming."""
        s = re.sub(rf"\b(on |every |each )*({DAY}|every ?day|daily|weekdays?|weekends?|all (the )?other days)\b", " ", name, flags=re.I)
        s = re.sub(r"\b(today|tonight|tomorrow( (morning|afternoon|evening|night))?)\b", " ", _without_length(s), flags=re.I)
        # Only numbers that are clearly times: "buy 2 apples" keeps its 2.
        clock = r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.|o'clock)?"
        s = re.sub(rf"\b(at|by|around|from) {clock}( ?(to|till|until|-) ?{clock})?(?=\W|$)|\b\d{{1,2}}([:.]\d{{2}})?\s*(am|pm)\b|\b\d{{1,2}}:\d{{2}}\b"
                   r"|\bat (noon|midnight)\b", " ", s, flags=re.I)
        if (m := re.search(r"^(.+?)\b(?:right |just )?(?:before|after)\b (.+)", s, re.I)) and find(m[2], self._table(), "activity"):
            s = m[1]
        s = re.sub(r"( ?\b(on|at|from|to|for|and|every|each|in)\b)+$", "", s.strip(" ,.;"), flags=re.I).strip()
        return s or name

    def _borrowed(self, words: str, name: str) -> tuple[str, str | None] | None:
        """A time told through another activity: "same as gym", "same as on Monday", "after lunch for an hour"."""
        table = self._table()
        if m := re.search(r"\bsame(?: time)?(?: as| like)?\b(.*)", words, re.I | re.S):
            other = _without_time(re.sub(r"\b(on|time|for|days?|other|too|also|all|the|it)\b", " ", m[1], flags=re.I))
            rows = find(other, table, "activity") if other else []
            rows = rows or [i for i in table if name_words(i["activity"]) == name_words(name)]
            return (rows[0]["start"], rows[0]["end"]) if rows else None
        if clocks(_without_length(words)):
            return None
        if m := re.search(r"\b(after|before)\b (.+)", words, re.I | re.S):
            rows = [i for i in find(re.sub(r"\bfor\b.*", "", m[2]), table, "activity") if name_words(i["activity"]) != name_words(name)]
            length_said = amount(words)
            if rows and m[1].lower() == "after":
                start = rows[0]["end"] or rows[0]["start"]
                return start, shift(start, length_said) if length_said else None
            if rows and length_said:
                return shift(rows[0]["start"], -length_said), rows[0]["start"]
        return None

    def _do_help(self, parts, message, now):
        return Answer("I keep your daily routine, tasks and reminders. You can say \"add gym on weekdays at 6 pm\", \"move class to 11\", "
                      "\"remind me to call Mum at 7\", \"what's my day?\" or \"am I free at 5?\". I say reminders out loud while I'm open, "
                      "and I can read your Google Calendar if you connect it.")

    def _do_move(self, parts, message, now):
        table = self._table()
        items = find(parts[0], table, "activity")
        if not items:
            return Answer(f"I don't see {parts[0]} in your routine.")
        old, words = items[0], trusted(parts[1], message)
        found = span(words, day_part(words), near=old["start"])
        if not found:
            return self._ask(f"What time should {old['activity'].lower()} be?", "move", old["activity"], now)
        start, end = found
        if end is None and old["end"]:  # keep its length
            end = shift(start, minutes(old["end"]) - minutes(old["start"]))
        new = {**old, "start": start, "end": end}
        return self._propose([new if i is old else i for i in table], f"I'll change that to {describe(new, False)}. Shall I save it?")

    def _do_remove(self, parts, message, now):
        table = self._table()
        items = find(parts[0], table, "activity")
        if not items:
            return Answer(f"I don't see {parts[0]} in your routine.")
        return self._propose([i for i in table if i is not items[0]],
                             f"I'll take {describe(items[0], False)} out of your routine. Shall I save that?")

    def _do_list(self, parts, message, now):
        items = self.data.items()
        return Answer(f"Your routine: {join([describe(i, False) for i in items])}." if items else NO_ROUTINE)

    def _do_delete(self, parts, message, now):
        """Removes what matches the name and every time given. It never falls back to something else."""
        table = self._table()
        rows = ([{"name": t["text"], "time": t["time"], "task": t} for t in self.data.tasks()]
                + [{"name": i["activity"], "time": i["start"], "item": i} for i in table])
        if re.search(r"\b(tasks?|to-?do|reminders?)\b", message, re.I) and any("task" in r for r in rows):
            rows = [r for r in rows if "task" in r]
        elif re.search(r"\b(routine|activity)\b", message, re.I):
            rows = [r for r in rows if "item" in r]
        said = clocks(message) if re.search(r"\d:\d\d|\d ?[ap]\.? ?m\b|\bat (\d|noon|midnight|half|quarter)", message, re.I) else []
        subject = _delete_subject(message) if DELETE.match(message.strip()) else ""
        if re.search(r"\bother (one|1)\b|\bthe other\b", message, re.I) and self.last_deleted:
            subject, same = self.last_deleted, [r for r in rows if r["name"] == self.last_deleted]
            rows = [r for r in same if "task" in r] or same
        elif not subject and not said:
            subject = _without_time(parts[0]) if parts else ""  # the model's reading of "it"
        if not said and not subject:
            return Answer("Which one should I remove? Tell me its name or its time.")
        found = rows
        if said:
            found = [r for r in rows if r["time"] and any(same_time(r["time"], c) for c in said)]
        if subject:
            found = find(subject, found, "name")
        if not found:
            if find(subject, self.data.events(), "title") if subject else False:
                return Answer("That's in your Google Calendar, which I can only read. You can delete it there.")
            times = join([say_time(time(h, m)) for h, m, _ in said])
            return Answer(f"I don't see {subject or 'anything'}{f' at {times}' if times else ''} in your routine or tasks, so I didn't remove anything.")
        if len(found) > 1 and not said and not re.search(r"\b(all|both|every|them|those|these|tasks|reminders)\b", message, re.I):
            self.asked = Asked("delete", subject, None, now, message)
            return Answer(f"Which one: {self._say_rows(found, now, ' or ')}? You can also say all of them.")
        tasks, items = [r["task"] for r in found if "task" in r], [r["item"] for r in found if "item" in r]
        _, on, left_out = days_said(message)
        if len(items) == 1 and not tasks and (on | left_out) and not said:  # "remove gym on Fridays" keeps the other days
            return self._change_item(items[0], f"not on {join([DAYS[int(d)] for d in sorted(on | left_out)])}", now)
        self.last_deleted = found[0]["name"]
        for t in tasks:
            self.data.delete_task(t["id"])
        text = f"I removed {join([self._say_task(t, now) for t in tasks])} from your tasks." if tasks else ""
        if items:
            offer = self._propose([i for i in table if not any(i is x for x in items)],
                                  f"I'll take {join([describe(i, False) for i in items])} out of your routine. Shall I save that?")
            return Answer(f"{text} {offer.text}".strip(), True)
        return Answer(text, True)

    def _say_rows(self, rows: list[dict], now: datetime, last: str) -> str:
        names = [self._say_task(r["task"], now) if "task" in r else describe(r["item"], False) for r in rows]
        return ", ".join(names[:-1]) + last + names[-1]

    def _do_calendar(self, parts, message, now):
        return Answer("I can only read your Google Calendar, not change it. I can save it as a task or a reminder here instead."
                      if self.data.get("calendar_address") else
                      "I can't add calendar events. You can connect Google Calendar on the My routine page, so I can read yours.")

    # Helpers that need the data
    def _has_plan(self) -> bool:
        return bool(self.data.items() or self.data.get("calendar_address"))

    def _say_event(self, e: dict, now: datetime) -> str:
        start, end = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        day = say_day(start.date(), now.date())
        if e["all_day"]:
            return f"{e['title']} is {day}, all day"
        return f"{e['title']} is " + (f"from {say_time(start.time())} to {say_time(end.time())} " if end > start
                                      else f"at {say_time(start.time())} ") + day

    def _blocks(self, around: datetime):
        """Activities and calendar events from the day before to a week after, as real start and end times."""
        for back in range(-1, 8):
            day = around.date() + timedelta(back)
            for i in self.data.on(day):
                start = datetime.combine(day, time.fromisoformat(i["start"]))
                end = datetime.combine(day, time.fromisoformat(i["end"])) if i["end"] else start
                yield start, end + timedelta(1) if end < start else end, i
        for t in self.data.tasks():
            if t["day"] and t["time"] and t["end"]:
                start, end = (datetime.combine(date.fromisoformat(t["day"]), time.fromisoformat(t[k])) for k in ("time", "end"))
                yield start, end + timedelta(1) if end < start else end, {"event": t, "activity": t["text"], "start": t["time"], "end": t["end"]}
        first, last = around - timedelta(2), around + timedelta(8)
        for e in self.data.events():
            start, end = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
            if not e["all_day"] and e["busy"] and end >= first and start <= last:  # "free" events don't take up time
                yield start, end, {"event": e, "activity": e["title"], "start": e["start"][11:],
                                   "end": e["end"][11:] if end > start else None}

    def _gaps(self, day: date, now: datetime) -> str:
        blocks = sorted((s, e) for s, e, i in self._blocks(datetime.combine(day, time())) if s.date() == day or s < datetime.combine(day, time()) < e and i.get("event"))
        name = say_day(day, now.date())
        if not blocks:
            return f"You have nothing planned {name}, so you're free all day."
        gaps, until = [], blocks[0][0]
        if day == now.date():
            until = max(until, now.replace(second=0, microsecond=0))
        for start, end in blocks:
            if start - until >= timedelta(minutes=30):
                gaps.append(f"from {say_time(until.time())} to {say_time(start.time())}")
            until = max(until, end)
        return f"{capital(name)} you're free {join(gaps)}." if gaps else f"You have no free gaps between activities {name}."

    def _tasks_on(self, day: date, now: datetime) -> list[dict]:
        """Tasks for that day. Today also shows overdue and undated ones."""
        iso, today = day.isoformat(), day == now.date()
        return [t for t in self.data.tasks() if t["day"] == iso or (today and (t["day"] is None or t["day"] < iso))]

    def _say_tasks(self, tasks, now) -> str:
        return f" Open task{'s' if len(tasks) > 1 else ''}: {join([self._say_task(t, now) for t in tasks])}." if tasks else ""

    def _say_task(self, t: dict, now: datetime) -> str:
        day = f" {say_day(date.fromisoformat(t['day']), now.date())}" if t["day"] else ""
        clock = f" from {say_time(t['time'])} to {say_time(t['end'])}" if t.get("end") else f" at {say_time(t['time'])}" if t["time"] else ""
        return t["text"] + clock + day


def period(words: str, today: date) -> tuple[date, date, str] | None:
    """The first and last day of a week, month or year named in the words, and how to say it."""
    s = words.lower()
    monday = today - timedelta(today.weekday())
    if m := re.search(r"\b(this|next) week\b", s):
        first = monday + timedelta(7 if m[1] == "next" else 0)
        return first, first + timedelta(6), f"{m[1]} week"
    year = re.search(r"\b(20\d\d)\b", s)
    if m := re.search(rf"\b(?:in|for|during|this|next) ({MONTH_NAMES})\b(?! \d{{1,2}}\b)|\b(this|next) month\b", s):
        number = MONTHS.index(m[1]) + 1 if m[1] else today.month % 12 + 1 if m[2] == "next" else today.month
        first = date(int(year[1]) if year else today.year + (number < today.month), number, 1)
        name = f"in {first:%B}" + (f" {first.year}" if first.year != today.year else "")
        return first, (first + timedelta(31)).replace(day=1) - timedelta(1), name
    if re.search(r"\bnext year\b", s) or year:
        number = int(year[1]) if year else today.year + 1
        return date(number, 1, 1), date(number, 12, 31), f"in {number}"
    return None


def _without_time(words: str) -> str:
    """"call mum tomorrow at 6 pm" without the day and time."""
    s = re.sub(rf"\b(on |next |this )?({DAY}|today|tonight|tomorrow( (morning|afternoon|evening|night))?)\b", " ", words, flags=re.I)
    s = re.sub(r"\b(at |by |around )?\d{1,2}([:.]\d{2})?\s*(am|pm|a\.m\.|p\.m\.|o'clock)?(?=\s|$)|\bat (noon|midnight)\b", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" ,.")


def capital(s: str) -> str:
    return s[:1].upper() + s[1:]


def ends_later(i: dict, clock: str) -> bool:
    return bool(i["end"]) and i["start"] <= clock and (i["end"] > clock or i["end"] < i["start"])


def slot(i: dict) -> str:
    done = " (done)" if i.get("done") else ""
    return label(i) + (f" from {say_time(i['start'])} to {say_time(i['end'])}" if i["end"] else f" at {say_time(i['start'])}") + done


def describe(i: dict, starts_sentence: bool = True) -> str:
    text = f"{slot({**i, 'done': False})} {say_days(i['days'])}"
    return capital(text) if starts_sentence else text


def length(i: dict) -> str:
    return f", so {say_wait((minutes(i['end']) - minutes(i['start'])) % 1440)}" if i["end"] else ""


def _delete_subject(message: str) -> str:
    subject = " ".join(DELETE_FILLER.sub(" ", _without_time(message)).split())
    return re.sub(r"^((and|the|my|at|for|in|to|on)\b ?)+|( ?\b(and|the|my|at|for|in|to|on))+$", "", subject, flags=re.I)


def likely(name: str, message: str, start: str, end: str | None) -> tuple[str, str | None]:
    """Moves a bare "11" for sleeping, or "5" for guitar, from the morning to the evening. "5 am" stays."""
    h = int(start[:2])
    late = re.search(r"\b(sleep|bed|bedtime|dinner|supper)\b", name, re.I) and 6 <= h <= 11
    five = h == 5 and not re.search(r"\b(wake|get|up|run|jog|walk|gym|yoga|pray|prayer|swim|workout|exercise|meditat\w*|study)\b", name, re.I)
    if (late or five) and not day_part(message) and not re.search(r"\d ?a\.?m\b|\b0\d:", message, re.I):
        return shift(start, 720), end and shift(end, 720)
    return start, end


def amount(words: str) -> int | None:
    """Minutes in "half an hour", "90 minutes" or "an hour and a half", or None."""
    for part in re.finditer(r"\b(half an|an?|\d+|one|two|three|four)( and a half)?[ -]?(hours?|hrs?|minutes?|mins?)\b( and a half)?", words.lower()):
        count = {"half an": 0.5, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4}.get(part[1]) or int(part[1])
        return round((count + (0.5 if part[2] or part[4] else 0)) * (60 if part[3][0] == "h" else 1)) or None
    return None


def _without_length(words: str) -> str:
    """Without "for 2 hours", whose number is not a clock time."""
    return re.sub(r"\b(for |by )?(\d+|an?|half an?|one|two|three)( and a half)?[ -]?(hours?|hrs?|minutes?|mins?)\b( long)?", " ", words, flags=re.I)


def days_said(words: str) -> tuple[bool, set[str], set[str]]:
    """Whether every day is meant, the days named, and the days left out: "every day except Sunday"."""
    def named(s): return set(days(s)) if re.search(rf"\b({DAY}|weekdays?|weekends?|working days?)\b", s, re.I) else set()
    s = words.lower().replace("’", "'")
    everyday = bool(re.search(r"\b(every ?day|daily|each day|all days|all (the )?(other|remaining) days|(the )?other days|rest of the (week|days)|"
                              r"(whole|entire) week|all week)\b", s))
    m = re.search(r"\b(don'?t|do not|not|no|skip|except|excluding|without|instead of|but not|stop|apart from|drop|remove|cancel)\b(?!,)(.*)", s, re.S)
    if m and named(m[2]):
        return everyday, named(s[:m.start()]), named(m[2])
    return everyday, named(s), set()


def new_days(words: str, old: str, adding: bool = False) -> str:
    everyday, named, left_out = days_said(words)
    if everyday:
        on = set("0123456")
    elif not named or (not re.search(r"\b(only|just)\b", words, re.I)
                       and (adding or left_out or re.search(r"\b(also|too|as well|add|plus|put|and on)\b", words, re.I))):
        on = set(old) | named
    else:
        on = named
    return "".join(sorted(on - left_out))


def same_time(clock: str, said: tuple[int, int, bool]) -> bool:
    h, m, sure = said
    return minutes(clock) == h * 60 + m or (not sure and minutes(clock) % 720 == (h % 12) * 60 + m)


def name_words(s: str) -> set[str]:
    return {stem(w) for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP} or {s.lower().strip()}


def stem(word: str) -> str:
    return re.sub(r"(ing|ed|es|s|e)$", "", word) if len(word) > 3 else word


NOTE_WORDS = name_words("has is are was loves likes their they user users about")  # the model's own, around the user's


def closeness(a: str, b: str) -> float:
    return len(name_words(a) & name_words(b)) / len(name_words(a) | name_words(b))


def find(name: str, rows: list[dict], key: str) -> list[dict]:
    """Rows whose name shares the most words with name. Empty when nothing matches."""
    scored = [(closeness(name, r[key]), r) for r in rows]
    best = max((s for s, _ in scored), default=0)
    return [r for s, r in scored if s == best] if best else []


def trusted(copied: str, message: str) -> str:
    """The time words the model copied, or the whole message if it changed or dropped the clock time."""
    if not clocks(copied) and re.search(r"\d:\d\d|\d ?[ap]\.?m\b|\bat (\d|noon|half|quarter)", message, re.I):
        return message
    if not copied:
        return ""
    known = {(h % 12, m) for h, m, _ in clocks(message)}
    return copied if all((h % 12, m) in known for h, m, _ in clocks(copied)) else message

"""APPOLO: listens to a message, has stage 1 read it, and carries it out in stage 2. The model proposes, this code decides, and the database is only changed here."""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from backend.appolo import dates, find, rules, say
from backend.appolo.names import without_name
from backend.appolo.readers import Readers
from backend.appolo.schema import CATEGORIES, Refused
from backend.appolo.store import Memories
from backend.appolo.verify import settle
from backend.skills.routine import times
from backend.appolo.words import AGAINST, joined, keys, split, stem, topics, upper_first

YES = re.compile(r"\W*(?:yes|yeah|yep|yup|sure|ok|okay|please do|do it|go ahead|correct|right|exactly|save it|keep it|remember it|definitely|of course|haan|update it|change it|replace it|yes please)\b", re.I)
NO = re.compile(r"\W*(?:no|nope|nah|don'?t|do not|never ?mind|cancel|stop|leave it|forget it|not now|skip)\b", re.I)
BOTH = re.compile(r"\b(?:both|keep both|save both|separate(?:ly)?|also true|as well)\b", re.I)
UNDO = re.compile(r"\W*(?:undo(?: (?:that|it|this))?|bring (?:it|that|them) back|restore (?:it|that|them)|put (?:it|that|them) back|un-?forget (?:it|that)|i didn'?t mean (?:that|to))\b", re.I)
THINK = re.compile(r"\b(?:should i|could i|what can i|how can i|suggest|recommend|advise|advice|ideas?|why do i|why did i|compare|based on|summari[sz]e|help me)\b", re.I)
FRESH = timedelta(minutes=10)  # how long a question to the user stays open
ORDER = {"first": 1, "1": 1, "second": 2, "two": 2, "2": 2, "third": 3, "three": 3, "3": 3, "fourth": 4, "four": 4, "4": 4, "last": -1}


def _plural(category: str, count: int) -> str:
    many = {"knowledge": "pieces of knowledge", "opinion": "opinions"}
    return ({"knowledge": "piece of knowledge"}.get(category, category)) if count == 1 else many.get(category, category + "s")


@dataclass
class Answer:
    text: str
    read_by: str = "rules"
    changed: bool = False


@dataclass
class Waiting:
    """A question APPOLO asked, so that "yes" means something."""
    kind: str  # "save", "replace", "which" or "everything"
    at: datetime
    rows: list[dict] = field(default_factory=list)
    old: str = ""
    ids: list[str] = field(default_factory=list)
    then: str = ""
    change: dict = field(default_factory=dict)


async def _no_step(step: str):
    pass


class Appolo:
    def __init__(self, store: Memories, readers: Readers | None = None):
        self.store, self.readers = store, readers or Readers()
        self.waiting: Waiting | None = None
        self.last: list[str] = []  # memories talked about just now, for "it"
        self.removed: list[str] = []  # for "bring it back"
        self.before: list[str] = []

    async def answer(self, message: str, now: datetime, step=_no_step) -> Answer:
        """step is told what is going on: "extracting", "saving" or "retrieving"."""
        message = without_name(message).strip()
        if not message:
            return Answer("Yes? Tell me what to remember, or ask me what I know.")
        result = self._reply(message, now) or self._undo(message, now)
        if not result:
            await step("extracting")
            near = [say.short(m, now) for m in find.related(self.store, message)] if self.readers.cloud_on else []
            if self.last and self.readers.cloud_on and (m := self.store.get(self.last[0])):
                near.insert(0, f"(talked about last) {say.short(m, now)}")
            reading, who = await self.readers.read(message, now, self.before, near, bool(self.last))
            await step("retrieving" if reading["operation_intent"] in ("ask", "conflicts") else "saving" if reading["operation_intent"] != "chat" else "extracting")
            result = await self._carry_out(reading, who, message, now)
        self.before = [*self.before[-4:], f"User: {message}", f"APPOLO: {result.text}"]
        return result

    def settle(self, message: str, now: datetime) -> Answer | None:
        """For Kronos: only the answer to a question APPOLO asked, or "undo that"."""
        return self._reply(message, now) or self._undo(message, now)

    def recall(self, message: str, now: datetime) -> str | None:
        """For Kronos: an answer only when a memory holds every word of the question. It never says that nothing was found."""
        reading = rules.read(message)
        query = reading["query"]
        if reading["operation_intent"] != "ask" or not query["words"] or query["words"] == ["*"]:
            return None
        found = [m for m in find.ask(self.store, query, now, message) if m["status"] in ("active", "done")]
        wanted = {stem(w) for w in query["words"]}
        found = [m for m in found if wanted <= {stem(w) for w in split(f"{m['content']} {' '.join(e['name'] for e in m['entities'])}")}]
        if not found:
            return None
        self.last = [m["id"] for m in found][:5]
        self.store.touch(self.last, now)
        return say.several(found, now)

    async def _carry_out(self, reading: dict, who: str, message: str, now: datetime) -> Answer:
        operation = reading["operation_intent"]
        try:
            if operation == "ask":
                result = await self._ask(reading["query"], message, now)
            else:
                result = getattr(self, f"_{operation}")(reading, message, who, now)
        except Refused as error:
            logging.info("Not saved: %s", error)
            result = Answer("I couldn't be sure I understood that correctly, so I didn't save anything. Could you say it another way?")
        result.read_by = who if result.read_by == "rules" else result.read_by
        return result

    # ---------------------------------------------------------------- Stage 2: from a reading to a row

    def row(self, m: dict, said: str, who: str, confidence: float, now: datetime, alone: bool = True) -> dict:
        """Everything the database needs. Dates come from this computer's clock, and the type from the category and the date."""
        m = settle(m, said, alone, who == "rules")
        past = find._happened(m["normalised_content"])
        looks_back = past and not re.search(r"\b(?:i'd|i'll|will|would|going to)\b.* \w+", m["normalised_content"], re.I) or bool(re.search(r"\b(?:ago|last|yesterday|in (?:19|20)\d\d)\b", said, re.I)) and past
        time = dates.resolve(m["temporal_context"], now, looks_back)
        if time and re.search(r"\b(?:birthday|anniversary|date of birth)\b", m["normalised_content"], re.I) and time.first and time.first == time.last:
            time.repeats = "yearly"
        if time and m["category"] == "habit" and not time.repeats:  # "I usually run at 6" has no one day
            time.first = time.last = None
            time.repeats = times.days(m["temporal_context"].lower()) or "0123456"
            time.relation = "on"
        content = upper_first(m["normalised_content"])
        if not time and m["category"] not in ("preference", "opinion", "knowledge", "habit", "workflow"):
            content, time = dates.fixed(content, now, looks_back)
        kind = CATEGORIES[m["category"]]
        if m["category"] == "event" and not past and (not time or not time.last or time.last >= now.date()):
            kind = "prospective"
        about, value, _ = find.slot(content, m["category"], m["subject"])
        return {"type": kind, "category": m["category"], "subject": m["subject"].strip(), "predicate": m["predicate"].strip(), "object": m["object"].strip(), "content": content,
                "reason": m["reason"], "negated": m["negated"], "uncertain": m["uncertain"], "confidence": round(float(confidence), 2), "status": "active",
                "starts": time.first and time.first.isoformat() if time else None, "ends": time.last and time.last.isoformat() if time else None,
                "clock": time.clock if time else None, "relation": time.relation if time else "on", "repeats": time.repeats if time else None, "time_words": m["temporal_context"] if time else None,
                "about": about, "said": said[:1000], "read_by": who, "entities": m["entities"], "topics": m["topics"] or topics(content), "_value": value}

    @staticmethod
    def _fields(row: dict) -> dict:
        return {k: v for k, v in row.items() if k not in ("entities", "topics", "_value")}

    def _insert(self, row: dict, now: datetime) -> dict:
        id = self.store.add(self._fields(row), row["entities"], row["topics"], now)
        saved = self.store.get(id)
        if not saved:  # never say "saved" on trust
            raise RuntimeError("The memory wasn't there after saving it.")
        self.last = [id, *self.last][:5]
        return saved

    def _replace(self, id: str, row: dict, why: str, now: datetime) -> dict:
        self.store.update(id, self._fields(row), why, now, row["entities"], row["topics"])
        self.last = [id]
        return self.store.get(id)

    def _same(self, row: dict, now: datetime) -> list[dict]:
        """What is saved already about the same thing. An old plan that is over doesn't count."""
        return [m for m in self.store.about(row["about"]) if not (say.is_past(m, now) and row["starts"] and row["starts"] != m["starts"])]

    @staticmethod
    def _adds(old: dict, row: dict) -> bool:
        """The same memory with something new to it: a date, a reason, or certainty."""
        return bool(row["starts"] and not old["starts"] or row["repeats"] and not old["repeats"] or row["clock"] and not old["clock"] or row["reason"] and not old["reason"]
                    or old["uncertain"] and not row["uncertain"])

    @staticmethod
    def _time_differs(old: dict, row: dict) -> bool:
        return any(old[k] and row[k] and old[k] != row[k] for k in ("starts", "clock", "repeats"))

    def _place(self, row: dict, now: datetime, correcting: bool) -> tuple[str, dict]:
        """Decides between insert, update, reject and asking. Returns what happened: "stored", "known", "updated" or "ask"."""
        for old in self._same(row, now):
            differs = find.slot(old["content"], old["category"], old["subject"])[1] != row["_value"] or self._time_differs(old, row)
            if not differs:
                if self._adds(old, row):
                    merged = {**row, **{k: row[k] if row[k] not in (None, "") else old[k] for k in ("reason", "starts", "ends", "clock", "repeats", "time_words")}}
                    if old["starts"] and not row["starts"]:
                        merged["relation"] = old["relation"]
                    return "updated", self._replace(old["id"], merged, "more detail", now)
                self.last = [old["id"]]
                return "known", old
            if correcting:
                return "updated", self._replace(old["id"], row, "corrected", now)
            return "ask", old
        return "stored", self._insert(row, now)

    # ---------------------------------------------------------------- What the user can want

    def _create(self, reading: dict, message: str, who: str, now: datetime, correcting: bool = False) -> Answer:
        memories, sure = reading["memories"], reading["confidence"]
        asked = bool(rules.KEEP.match(rules.ASIDE.sub("", message.strip())) or rules.KEEP_AFTER.search(message))
        if not memories:
            return Answer("What should I remember? Tell me in one sentence." if asked else
                          "I'm not sure what to do with that. Say \"remember that...\" to save something, or ask me about something I know.")
        rows = [self.row(m, message, who, sure, now, len(memories) == 1) for m in memories]
        if sure < 0.6:
            self.waiting = Waiting("save", now, rows)
            return Answer(f"I'm not sure I got that right. Should I remember that {joined([say.told(self._shown(r), now) for r in rows])}?")
        if not asked and not correcting:
            known = [self._same(r, now) for r in rows]
            if not all(known):
                self.waiting = Waiting("save", now, rows)
                return Answer(f"Should I remember that {joined([say.told(self._shown(r), now) for r in rows])}?")
        return self._save(rows, now, correcting)

    @staticmethod
    def _shown(row: dict) -> dict:
        return {**row, "id": "", "version": 1}

    def _save(self, rows: list[dict], now: datetime, correcting: bool = False) -> Answer:
        stored, texts, changed = [], [], False
        for n, row in enumerate(rows):
            what, m = self._place(row, now, correcting)
            if what == "stored":
                stored.append(m)
            elif what == "known":
                texts.append(f"I know that already: {say.told(m, now)}.")
            elif what == "updated":
                texts.append(f"Updated. {say.one(m, now)}")
                changed = True
            else:
                self.waiting = Waiting("replace", now, rows[n:], old=m["id"])
                texts.append(f"I have it differently: {say.told(m, now)}. Should I change that to: {say.told(self._shown(row), now)}? You can also say \"keep both\".")
                break
        if stored:
            texts.insert(0, say.stored(stored, now))
        return Answer(" ".join(texts), changed=changed or bool(stored))

    def _update(self, reading: dict, message: str, who: str, now: datetime) -> Answer:
        query, memories = reading["query"], reading["memories"]
        if reading["confidence"] < 0.6 and not memories:
            return Answer("What should I change? Name the memory and the new value.")
        whole = [m for m in memories if m["subject"] or m["predicate"]]
        if whole:
            rows = [self.row(m, message, who, reading["confidence"], now, len(whole) == 1) for m in whole]
            if any(self._same(r, now) for r in rows):
                return self._save(rows, now, correcting=True)
        targets = self._meant(query, now)
        if not targets:
            if whole:
                return self._create({**reading, "memories": whole}, message, who, now)
            return Answer(f"I don't have a memory about {joined(query['words']) or 'that'} to change.")
        change = {"time": query["temporal_context"], "row": rows[0] if whole else None, "value": memories[0]["object"] if memories and not whole else None, "said": message, "who": who}
        if len(targets) > 1:
            return self._which(targets, "change", now, change)
        return self._apply(targets[0], change, now)

    def _apply(self, m: dict, change: dict, now: datetime) -> Answer:
        if change["row"]:
            return Answer(f"Updated. {say.one(self._replace(m['id'], change['row'], 'corrected', now), now)}", changed=True)
        if change["value"]:
            new, old = change["value"].strip(" ."), m["object"]
            if not old or old.lower() not in m["content"].lower():
                return Answer(f"I have this: {say.told(m, now)}. Tell me the whole new sentence, and I'll change it.")
            content = re.sub(re.escape(old), lambda _: new, m["content"], count=1, flags=re.I)
            about = find.slot(content, m["category"], m["subject"])[0]
            self.store.update(m["id"], {"object": new, "content": content, "about": about, "said": change["said"], "read_by": change["who"]}, "corrected", now, [*m["entities"], *rules._entities(f"x {new}")], topics(content) or m["topics"])
        else:
            time = dates.resolve(change["time"], now)
            if not time or not (time.first or time.repeats):
                return Answer("I didn't understand the new time. Try a day or a date.")
            values = {"starts": time.first and time.first.isoformat(), "ends": time.last and time.last.isoformat(), "clock": time.clock, "relation": time.relation, "repeats": time.repeats, "time_words": time.text}
            if re.fullmatch(rf"(?:at )?{dates._CLOCK}", change["time"].strip(), re.I) and m["starts"]:  # "make it 5 pm" keeps the day
                values = {"clock": time.clock, "time_words": None}
            elif not time.clock and m["clock"]:
                values.pop("clock")
            if m["relation"] in ("before", "until") and time.relation == "on":
                values["relation"] = m["relation"]
            self.store.update(m["id"], values, "new time", now)
        self.last = [m["id"]]
        return Answer(f"Updated. {say.one(self.store.get(m['id']), now)}", changed=True)

    def _meant(self, query: dict, now: datetime, statuses: str = "status = 'active'") -> list[dict]:
        """The memories that a request to change, finish or forget is about. Every word has to fit, because this changes things."""
        words = query["words"]
        if not words and not query["topics"]:
            return [m for i in self.last[:1] if (m := self.store.get(i)) and m["status"] == "active"]
        found = self.store.search(words, query["topics"], statuses)
        full = [m for m in found if len(m["hits"]) == len(words) + len(query["topics"])]
        if not full:  # a word like "my exam date" may not be part of the memory
            full = [m for m in found if len(m["hits"]) == len(found[0]["hits"]) and len(m["hits"]) * 3 >= 2 * len(words) and len(words) > 1]
        coming = [m for m in full if not say.is_past(m, now)]
        return coming or full

    def _which(self, targets: list[dict], then: str, now: datetime, change: dict | None = None) -> Answer:
        shown = targets[:5]
        self.waiting = Waiting("which", now, ids=[m["id"] for m in targets], then=then, change=change or {})
        more = f" and {len(targets) - 5} more" if len(targets) > 5 else ""
        return Answer(f"I found {len(targets)} that fit: {say.choices(shown, now)}{more}. Which one{', or all of them' if then != 'change' else ''}?")

    def _forget(self, reading: dict, message: str, who: str, now: datetime) -> Answer:
        query = reading["query"]
        if query["words"] == ["*"]:
            count = len(self.store.many(limit=100000))
            if not count:
                return Answer("There is nothing to forget. I have no memories yet.")
            self.waiting = Waiting("everything", now)
            return Answer(f"That would remove all {count} memories. Say \"yes, forget everything\" if you mean it.")
        targets = self._meant(query, now)
        if not targets:
            return Answer(f"I don't have a memory about {joined(query['words'])}." if query["words"] else "Which memory should I forget?")
        # "forget that I don't like coffee" must not remove "likes coffee".
        if len(targets) > 1 and re.search(r"\b(?:i|my|i'm)\b", message, re.I) and (sides := [m for m in targets if m["negated"] == bool(rules.NEGATIVE.search(re.sub(r"\bdon'?t remember\b", "", message, flags=re.I)))]):
            exact = [m for m in sides if keys(m["content"]) == {k for w in query["words"] for k in keys(w)}]
            targets = exact if len(exact) == 1 else targets
        if len(targets) > 1:
            return self._which(targets, "forget", now)
        return self._remove(targets, now)

    def _remove(self, targets: list[dict], now: datetime) -> Answer:
        for m in targets:
            self.store.update(m["id"], {"status": "forgotten"}, "forgotten", now)
        self.removed, self.last = [m["id"] for m in targets], []
        return Answer(f"I've removed that memory: {say.told(targets[0], now)}." if len(targets) == 1 else f"I've removed {len(targets)} memories.", changed=True)

    def _undo(self, message: str, now: datetime) -> Answer | None:
        if not UNDO.match(message) or not self.removed:
            return None
        back = [m for i in self.removed if (m := self.store.get(i)) and m["status"] in ("forgotten", "done")]
        for m in back:
            self.store.update(m["id"], {"status": "active"}, "brought back", now)
        self.removed, self.last = [], [m["id"] for m in back][:5]
        return Answer(f"It's back: {say.told(back[0], now)}." if len(back) == 1 else f"All {len(back)} are back.", changed=True) if back else None

    def _complete(self, reading: dict, message: str, who: str, now: datetime) -> Answer:
        targets = [m for m in self._meant(reading["query"], now) if m["category"] in find.COMING and not (m["category"] == "event" and find._happened(m["content"]))]
        if not targets:
            if reading["memories"]:
                return self._create(reading, message, who, now)
            return Answer("I don't have an open task like that.")
        if len(targets) > 1:
            return self._which(targets, "done", now)
        return self._finish(targets, now)

    def _finish(self, targets: list[dict], now: datetime) -> Answer:
        for m in targets:
            self.store.update(m["id"], {"status": "done"}, "finished", now)
        self.removed = [m["id"] for m in targets]
        return Answer(f"Well done. I've marked it as finished: {say.told(self.store.get(targets[0]['id']), now)}." if len(targets) == 1 else f"Well done. I've marked {len(targets)} as finished.", changed=True)

    def _chat(self, reading: dict, message: str, who: str, now: datetime) -> Answer:
        low = message.lower()
        if re.search(r"\bthank|\bthx\b", low):
            return Answer("You're welcome.")
        if re.search(r"\bwho are you|your name|what (?:can|do) you do|\bhelp\b", low):
            return Answer("I'm APPOLO, your memory. Tell me what to remember, ask me what I know, or tell me to change or forget something.")
        if re.match(r"\W*(?:hi|hello|hey|yo|good (?:morning|afternoon|evening)|are you there|can you hear me|how are you)\b", low):
            return Answer("I'm here. What should I remember, or what would you like to know?")
        if re.search(r"\b(?:bye|good ?night|see you)\b", low):
            return Answer("See you. Your memories are safe with me.")
        if rules.CHAT.fullmatch(message.strip()):
            return Answer("Okay.")
        return Answer("I look after your memories. Say \"remember that...\" to save something, or ask me what I know. For a chat, talk to Kronos.")

    async def _ask(self, query: dict, message: str, now: datetime) -> Answer:
        if not query["words"] and not query["topics"] and not query["categories"] and not query["temporal_context"]:
            if self.last and (m := self.store.get(self.last[0])):
                return Answer(say.one(m, now))
            return Answer("What would you like to know? Name a person, a thing, a topic or a day.")
        found = find.ask(self.store, query, now, message)
        if THINK.search(message):
            near = {m["id"]: m for m in [*found, *self.store.search(query["words"], query["topics"])[:8],
                                         *([] if not query["topics"] else [m for m in self.store.many("status = 'active' AND category IN ('preference', 'opinion')", limit=60) if set(m["topics"]) & set(query["topics"])])]}
            near = [m for m in near.values() if m["status"] == "active"][:12]
            if near:
                text, who = await self.readers.think(message, [say.short(m, now) for m in near])
                if text.strip():
                    self.last = [m["id"] for m in near][:5]
                    return Answer(re.sub(r"[*_#`]+", "", text).strip(), who)
                found = found or near
        if not found:
            return Answer(self._nothing(query, now, message))
        self.last = [m["id"] for m in found][:5]
        self.store.touch(self.last, now)
        if query["words"] == ["*"]:
            counts = {}
            for m in found:
                counts[m["category"]] = counts.get(m["category"], 0) + 1
            kinds = joined([f"{n} {_plural(c, n)}" for c, n in sorted(counts.items(), key=lambda x: -x[1])])
            return Answer(f"I have {len(found)} {'memory' if len(found) == 1 else 'memories'}: {kinds}. " + say.several(found[:3], now, "The newest are these.") if len(found) > 3 else say.several(found, now))
        then = bool(re.match(r"\W*(?:what|which|who|when|where|did|was|were)\b.{0,25}\b(?:were|did|was)\b", message, re.I)) and all(m["category"] in ("intention", "goal", "task", "event") for m in found)
        return Answer(self._yes_or_no(message, found, now) + say.several(found, now, then=then))

    def _yes_or_no(self, message: str, found: list[dict], now: datetime) -> str:
        """Starts the answer to "do I like coffee?" with yes or no, when the one memory found settles it."""
        m = re.match(r"\W*(?:do|did) i (?:really |still |even )?(like|love|enjoy|hate|dislike)\b", message, re.I)
        if not m or len(found) != 1 or found[0]["category"] != "preference" or found[0]["content"].startswith(("Prefers", "My ")):
            return ""
        asked_against = m[1].lower() in ("hate", "dislike")
        return "Yes. " if asked_against == (find.slot(found[0]["content"], "preference")[1] == "against") else "No. "

    def _nothing(self, query: dict, now: datetime, message: str) -> str:
        words = [w for w in query["words"] if w != "*"]
        phrase = " ".join(words)
        what = joined(query["topics"]) if query["topics"] else f"your {phrase}" if re.search(rf"\bmy {re.escape(phrase)}\b", message, re.I) and words else phrase if phrase.lower() in message.lower() else joined(words)
        time = dates.resolve(query["temporal_context"], now)
        when = f" for {re.sub(r'^(?:for|on|in|at) ', '', query['temporal_context'])}" if query["temporal_context"] and time else ""
        if re.match(r"\W*(?:(?:what|who|how \w+) )?am i\b", message, re.I):
            return "I don't have that in your memories."
        if query["words"] == ["*"] or not what and not when:
            return "I don't have any memories yet." if not self.store.many(limit=1) else "I don't have anything like that in your memories."
        return f"I don't have anything{f' about {what}' if what else ''}{when} in your memories."

    def _conflicts(self, reading: dict, message: str, who: str, now: datetime) -> Answer:
        query = reading["query"]
        memories = self.store.many(limit=2000)
        if query["categories"] and re.search(r"\b(?:preferences?|likes?|opinions?)\b", message, re.I):
            memories = [m for m in memories if m["category"] in ("preference", "opinion")]
        if words := {k for w in query["words"] for k in keys(w)}:
            memories = [m for m in memories if words & (keys(m["content"]) | {k for e in m["entities"] for k in keys(e["name"])})] or memories
        pairs = find.conflicts(memories)
        if not pairs:
            return Answer("I found no contradictions in your memories." if len(memories) > 1 else "There aren't enough memories yet to contradict each other.")
        for a, b, _ in pairs:
            self.store.link(a["id"], b["id"], "conflicts", now)
        self.last = [pairs[0][0]["id"], pairs[0][1]["id"]]
        told = [f"{upper_first(say.told(a, now))}, but {say.told(b, now)}: {why}" for a, b, why in pairs[:3]]
        return Answer(("I found one contradiction. " if len(pairs) == 1 else f"I found {len(pairs)} contradictions. ") + ". ".join(told) + ". Tell me which one to forget, if one is out of date.")

    # ---------------------------------------------------------------- Answers to APPOLO's own questions

    def _reply(self, message: str, now: datetime) -> Answer | None:
        asked, self.waiting = self.waiting, None
        if not asked or now - asked.at > FRESH:
            return None
        few = len(message.split()) <= 6
        if asked.kind == "everything":
            if YES.match(message) and re.search(r"\b(?:everything|all)\b", message, re.I):
                return self._remove(self.store.many(limit=100000), now)
            return Answer("Okay, I kept everything.") if few else None
        if asked.kind == "which":
            return self._chosen(asked, message, now)
        if not few:
            return None
        if asked.kind == "replace" and BOTH.search(message):
            m = self._insert(asked.rows[0], now)
            self.store.link(m["id"], asked.old, "conflicts", now)
            rest = self._save(asked.rows[1:], now).text if asked.rows[1:] else ""
            return Answer(f"Okay, I kept both. {rest}".strip(), changed=True)
        if YES.match(message) and not NO.match(message):
            if asked.kind == "save":
                return self._save(asked.rows, now)
            old = self.store.get(asked.old)
            m = self._replace(asked.old, asked.rows[0], "corrected", now) if old and old["status"] == "active" else self._insert(asked.rows[0], now)
            rest = self._save(asked.rows[1:], now).text if asked.rows[1:] else ""
            return Answer(f"Updated. {say.one(m, now)} {rest}".strip(), changed=True)
        if NO.match(message):
            return Answer("Okay, I won't save it." if asked.kind == "save" else "Okay, I left it as it was.") if few and len(message.split()) <= 4 else None
        return None

    def _chosen(self, asked: Waiting, message: str, now: datetime) -> Answer | None:
        low = message.lower()
        targets = [m for i in asked.ids if (m := self.store.get(i)) and m["status"] == "active"]
        if NO.match(message) and len(message.split()) <= 3:
            return Answer("Okay, I changed nothing.")
        if re.search(r"\b(?:all|both|every(?:thing)?)\b", low) and asked.then != "change":
            chosen = targets
        else:
            number = 1 if re.fullmatch(r"\W*(?:number |the )?one\W*", low) else next((ORDER[w] for w in re.findall(r"\w+", low) if w in ORDER), None) if len(low.split()) <= 5 else None
            if number and abs(number) <= len(targets):
                chosen = [targets[number - 1 if number > 0 else -1]]
            else:
                said = {stem(w) for w in split(re.sub(r"\b(?:the|that|one|ones|i|my|it's|it|is|memory|about|for|with|from|please|forget|delete)\b", " ", low))}
                chosen = [m for m in targets if said and said <= {stem(w) for w in split(f"{m['content']} {say.when(m, now)}".lower())}]
        if not chosen or len(chosen) > 1 and chosen != targets:
            return None
        return {"forget": self._remove, "done": self._finish}[asked.then](chosen, now) if asked.then != "change" else self._apply(chosen[0], asked.change, now)

    # ---------------------------------------------------------------- The memories page

    def state(self, now: datetime) -> list[dict]:
        shown = self.store.many("status <> 'replaced'", limit=1000)
        return [{"id": m["id"], "type": m["type"], "category": m["category"], "content": m["content"], "text": say.short(m, now), "reason": m["reason"], "status": m["status"], "uncertain": bool(m["uncertain"]),
                 "past": say.is_past(m, now), "when": say.when(m, now), "starts": m["starts"], "ends": m["ends"], "clock": m["clock"], "topics": m["topics"], "entities": [e["name"] for e in m["entities"]],
                 "said": m["said"], "read_by": m["read_by"], "version": m["version"], "created": m["created"], "changed": m["changed"]} for m in shown]

    def details(self, id: str, now: datetime) -> dict:
        links = [{"id": l["id"], "kind": l["kind"], "text": say.short(m, now)} for l in self.store.links(id) if (m := self.store.get(l["id"])) and m["status"] in ("active", "done")]
        return {"id": id, "links": links, "versions": [{"content": v["was"]["content"], "when": say.when({**v["was"]}, now), "why": v["why"], "changed": v["changed"]} for v in self.store.versions(id)]}

    def change(self, what: dict, now: datetime):
        """A change made on the page. Raises ValueError with text for the user."""
        action, id = what.get("action"), str(what.get("id") or "")
        m = self.store.get(id) if re.fullmatch(r"[0-9a-f-]{36}", id) else None
        if not m:
            raise ValueError("That memory isn't there any more.")
        if action == "forget":
            self._remove([m], now)
        elif action == "restore":
            self.store.update(id, {"status": "active"}, "brought back", now)
        elif action == "done":
            self.store.update(id, {"status": "done"}, "finished", now)
        elif action == "erase":
            if m["status"] != "forgotten":
                raise ValueError("Forget the memory first.")
            self.store.erase(id)
        elif action == "edit":
            content = re.sub(r"\s+", " ", str(what.get("content") or "")).strip(" .")
            category, starts = what.get("category"), what.get("starts") or None
            if not content or len(content) > 300:
                raise ValueError("Write the memory in up to 300 characters.")
            if category not in CATEGORIES:
                raise ValueError("Pick a category.")
            changes = {"content": upper_first(content), "category": category, "type": CATEGORIES[category] if category != m["category"] else m["type"], "uncertain": bool(what.get("uncertain")), "read_by": "user",
                       "negated": bool(rules.NEGATIVE.search(content) or AGAINST.match(content)), "about": find.slot(content, category, m["subject"])[0]}
            if starts != m["starts"]:
                try:
                    starts = starts and date.fromisoformat(starts).isoformat()
                except (TypeError, ValueError):
                    raise ValueError("Check the date.") from None
                changes |= {"starts": starts, "ends": starts, "clock": m["clock"] if starts else None, "repeats": None, "relation": m["relation"] if starts else "on", "time_words": None}
            old = m["object"]
            changes["object"] = old if old.lower() in content.lower() else content
            self.store.update(id, changes, "edited", now, m["entities"], topics(content) or m["topics"])
        else:
            raise ValueError("Unknown change.")

    def take_over(self, facts: list[dict], now: datetime) -> tuple[int, int]:
        """Copies what Kronos knows, when the user asks for it. Kronos keeps its own. Returns how many were copied and how many were known already."""
        copied = known = 0
        for fact in facts:
            text = fact["text"].strip()
            sentence = text if re.match(r"(?:i|my|i'm|the|our)\b", text, re.I) else f"I {say.plain(text.split(' ')[0])} {' '.join(text.split(' ')[1:])}"
            sentence = re.sub(r"^I are\b", "I am", re.sub(r"\b(?:their|the user's)\b", "my", sentence))
            reading = rules.read(f"remember that {sentence}")
            ms = reading["memories"]
            at = datetime.fromisoformat(fact["noticed"]) if fact.get("noticed") else now
            if reading["confidence"] < rules.FAIR or len(ms) != 1:
                ms = [{**rules.memory("fact", "I", "", text, upper_first(text), topics=topics(text))}]
            row = self.row(ms[0], sentence, "rules", min(reading["confidence"], 0.8), at)
            row["said"] = f"From Kronos: {text}"
            if fact.get("day"):
                row |= {"starts": fact["day"], "ends": fact["day"], "relation": "on", "repeats": None}
            if self._same(row, now):
                known += 1
                continue
            self._insert(row, now)
            copied += 1
        self.last = []
        return copied, known

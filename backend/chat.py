"""One open page: its messages, answers, voice and changes. Used by the laptop's server (main.py) and the phone app (phone.py)."""
import asyncio
import json
import logging
import time
from datetime import datetime

from backend.appolo.companion import Companion
from backend.appolo.handover import in_kronos_words, passed_on, without_memories
from backend.appolo.names import addressed
from backend.appolo.say import spoken
from backend.brain.cloud import Cloud, CloudError
from backend.brain.model import ModelError
from backend.brain.prompt import Plain, build
from backend.memory.database import transaction
from backend.memory.store import Store
from backend.skills.routine import reminders
from backend.skills.routine.calendar import Calendar, CalendarError
from backend.skills.routine.skill import CALLED, RoutineSkill
from backend.voice.sarvam import Sarvam
from backend.voice.voice import HEARING_RATE, MAX_SECONDS, Sentences

try:
    from starlette.websockets import WebSocketDisconnect
except ImportError:  # the phone app has no web server
    class WebSocketDisconnect(Exception):
        pass

MAX_MESSAGE = 4000
CHECK_SECONDS = 2  # how often reminders are looked at
CALENDAR_SECONDS = 600  # how often Google Calendar is read


async def no_step(step: str):
    pass


class Chat:
    """One open page. Runs at most one answer at a time. socket has receive(), send_json() and send_bytes()."""

    def __init__(self, socket, store: Store, model, voice, skill: RoutineSkill, calendar: Calendar, cloud: Cloud,
                 turn: asyncio.Lock, pages: set, sarvam: Sarvam, appolo: Companion | None = None, skills=None):
        self.socket, self.store, self.model, self.voice, self.turn = socket, store, model, voice, turn
        self.skill, self.calendar, self.cloud, self.pages = skill, calendar, cloud, pages
        self.sarvam, self.usual = sarvam, voice  # usual speaks when Sarvam can't
        self.source: str | None = None  # who is writing the current answer
        self.answer: asyncio.Task | None = None
        self.last_used = time.monotonic()
        self.able = ""  # what else this app can do, for the cloud model
        self.appolo, self.who = appolo, "kronos"  # who is on the stage: "kronos" or "appolo"
        self.skills = skills  # what Dynamis's stones hold; the skills themselves answer elsewhere
        self.passed = False  # whether APPOLO answered Kronos's last message, so "yes" may be for him
        if appolo:
            skill.keeps = False

    async def send(self, **message):
        try:
            await self.socket.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            pass  # the page has closed; the answer is still saved

    async def stop(self):
        if self.answer and not self.answer.done():
            self.answer.cancel()
            await asyncio.wait([self.answer])

    async def show_history(self):
        self.conversation = self.store.current_conversation()
        await self.send(type="history", who="kronos", messages=self.store.messages(self.conversation),
                        voice=self.voice is not None)

    # ---- APPOLO
    async def switch(self, who: str):
        """Brings Kronos or APPOLO to the stage. Each keeps his own conversation."""
        if not self.appolo or who not in ("kronos", "appolo"):
            return
        self.who = who
        await self.send(type="companion", who=who)
        if who == "appolo":
            self.appolo.warm_up()
            await self.appolo.open()
            await self.show_appolo()

    async def show_appolo(self):
        await self.send(type="history", who="appolo", messages=self.appolo.messages(), voice=self.voice is not None)
        await self.show_memories(everywhere=False)

    async def show_memories(self, everywhere: bool = True):
        if self.appolo:
            state = self.appolo.state()
            for page in list(self.pages) if everywhere else [self]:
                await page.send(type="appolo", **state)

    async def change_memory(self, what: dict):
        try:
            if what.get("action") == "details":
                if self.appolo.mind:
                    await self.send(type="memory", **self.appolo.mind.details(str(what.get("id")), datetime.now().astimezone()))
                return
            if what.get("action") == "try":
                if self.usual and not self.busy:
                    self.answer = asyncio.create_task(self.read_out("Hello, I'm Appolo. This is how I sound.", "appolo"))
                return
            if text := self.appolo.change(what):
                await self.send(type="error", text=text)
        except ValueError as error:
            await self.send(type="error", text=str(error))
        except Exception:
            logging.exception("Changing a memory failed")
            await self.send(type="error", text="That change didn't work. Reload the page and try again.")
        await self.show_memories()

    async def take(self, text: str):
        """Saves what the user said and shows it. "Hey Appolo" brings APPOLO, and "Hey Kronos" brings Kronos back."""
        called, rest = addressed(text) if self.appolo else (None, text)
        if called and called != self.who:
            await self.switch(called)
            text = rest or text if called == "kronos" else text
        self.said = text
        await self.send(type="message", who=self.who, message=self.keep("user", text))

    def keep(self, role: str, text: str, stopped: bool = False) -> dict:
        if self.who == "appolo":
            return self.appolo.say(role, text, self.source if role == "assistant" else None, stopped)
        return self.store.add(self.conversation, role, text, stopped=stopped, source=self.source if role == "assistant" else None)

    async def remember(self):
        """APPOLO's answer. The page shows each step."""
        async def step(name: str):
            await self.send(type="state", state=name)
        self.source = "rules"
        answer = await self.appolo.answer(self.said, step)
        self.source = answer.read_by
        if answer.changed:
            await self.show_memories()
        yield answer.text

    async def give_appolo(self, text: str) -> str:
        """Has APPOLO save or look something up from Kronos's conversation, and returns his answer in Kronos's words."""
        self.source, self.passed = "routine", True
        answer = await self.appolo.answer(text, no_step)
        if answer.changed:
            await self.show_memories()
        return in_kronos_words(answer.text)

    async def as_kronos(self, conversation: int):
        """Kronos's answer. What is to be remembered goes to APPOLO, and so does a question that only his memories can answer."""
        if not self.appolo:
            async for piece in self.think(conversation):
                yield piece
            return
        history = self.recent(conversation)
        message, passed, self.passed = CALLED.sub("", history[-1]["content"]), self.passed, False
        if passed and (answer := self.appolo.settle(message)):
            self.source, self.passed = "routine", True
            if answer.changed:
                await self.show_memories()
            yield in_kronos_words(answer.text)
            return
        said = next((m["content"] for m in reversed(history[:-1]) if m["role"] == "user"), "")
        if text := passed_on(message, said):
            yield await self.give_appolo(text)
            return
        async for piece in self.think(conversation):
            yield piece

    async def change_calendar(self, what: dict):
        now, action = datetime.now(), what.get("action")
        try:
            if action == "connect":
                await self.calendar.connect(what.get("address", ""), now)
            elif action == "disconnect":
                self.calendar.disconnect()
            elif action == "refresh":
                await self.calendar.refresh(now)
            elif action == "remind":
                self.calendar.set_reminder(str(what.get("minutes")))
        except CalendarError as error:
            await self.send(type="error", text=str(error))
        await self.show_routine()

    async def change_cloud(self, what: dict):
        try:
            if what.get("action") == "connect":
                await self.cloud.connect(what.get("key", ""))
            elif what.get("action") == "forget":
                await self.cloud.forget()
            elif what.get("action") == "turn":
                self.cloud.turn(what.get("on"), what.get("shares"))
        except CloudError as error:
            await self.send(type="error", text=str(error))
        await self.show_routine()
        await self.show_memories()

    async def change_voice(self, what: dict):
        try:
            if what.get("action") == "connect":
                await self.sarvam.connect(what.get("key", ""))
            elif what.get("action") == "forget":
                await self.sarvam.forget()
            elif what.get("action") == "turn":
                self.sarvam.turn(what.get("on"), what.get("voice"))
            elif what.get("action") == "try" and self.usual and not self.busy:
                self.answer = asyncio.create_task(self.read_out("Hi, I'm Kronos. This is how I sound."))
        except CloudError as error:
            await self.send(type="error", text=str(error))
        await self.show_routine()

    async def show_routine(self, everywhere: bool = True):
        state = {**self.skill.state(datetime.now()), "calendar": self.calendar.state(datetime.now()), "cloud": self.cloud.state(),
                 "sarvam": self.sarvam.state() if self.usual else None}
        for page in list(self.pages) if everywhere else [self]:
            await page.send(type="routine", **state)

    def recent(self, conversation: int) -> list[dict]:
        return self.store.recent(conversation)

    async def think(self, conversation: int):
        """Yields the answer to the newest message: from the routine skill if it can, else from a model."""
        history, now = self.recent(conversation), datetime.now()
        if self.appolo:  # the skill may ask a cloud model on the phone
            history = without_memories(history)
        previous = history[-2]["content"] if len(history) > 1 else ""
        self.source = "routine"
        if answer := await self.skill.answer(history[-1]["content"], previous, now, history[:-1]):
            if answer.changed:
                await self.show_routine()
            elif self.appolo and answer.text.startswith(("I don't see ", "I don't have your routine")) and (found := await self.appolo.recall(CALLED.sub("", history[-1]["content"]))):
                self.passed = True  # it isn't in the routine, but the user told APPOLO
                yield in_kronos_words(found)
                return
            yield answer.text
            return
        if self.skill.pass_on and self.appolo:
            text = await self.give_appolo(self.skill.pass_on)
            if not self.skill.pass_on.startswith("remember") and (old := self.skill.data.facts()):
                text += " From before, I know this: " + ". ".join(f["text"].rstrip(".") for f in old) + "."
            yield text
            return
        if self.appolo and (found := await self.appolo.recall(CALLED.sub("", history[-1]["content"]))):
            self.passed = True
            yield in_kronos_words(found)
            return
        if self.skill.noticed:
            await self.show_routine()
        about_day = self.skill.about_day(history[-1]["content"], now)
        if self.cloud.on:
            self.source = "cloud"
            try:
                shared = self.skill.background() if self.cloud.shares else ""
                day = about_day if self.cloud.shares else ""
                async for piece in plainly(self.cloud.reply(build(self.cloud.may_see(without_memories(history)), now, f"{self.able}\n\n{shared}".strip(), day))):
                    yield piece
                return
            except CloudError:
                pass  # the page shows why, and the local model answers
            finally:
                await self.show_routine()
        self.source = "local"
        async for piece in plainly(self.model.reply(build(history, now, self.skill.background(), about_day))):
            yield piece

    async def sound(self, sentence: str, who: str = "kronos"):
        """Sarvam's voice if it is on and working, else the usual one, which then says the whole sentence. APPOLO always has his own."""
        if who == "appolo":
            yield await asyncio.to_thread(self.usual.speak, spoken(sentence), self.appolo.voice)
            return
        if self.sarvam.ready:
            problem = self.sarvam.problem
            try:
                async for piece in self.sarvam.say(sentence):
                    yield piece
                return
            except CloudError:
                pass  # the page shows why
            finally:
                if self.sarvam.problem != problem:
                    await self.show_routine()
        yield await asyncio.to_thread(self.usual.speak, sentence)

    async def speak(self, sentences: asyncio.Queue, who: str = "kronos"):
        """Sends each sentence as sound, in order, until it gets None."""
        if self.appolo:
            await self.send(type="voice", who=who)
        try:
            while (sentence := await sentences.get()) is not None:
                async for sound in self.sound(sentence, who):
                    try:
                        await self.socket.send_bytes(sound)
                    except (WebSocketDisconnect, RuntimeError):
                        return
        except Exception:
            logging.exception("Speaking failed")
            await self.send(type="error", text="The voice stopped working. You can still read the answer.")

    async def hear(self, sound: bytes) -> str | None:
        """Turns a spoken question into the user's next message. Returns what went wrong, if anything."""
        try:
            text = await asyncio.to_thread(self.voice.hear, sound)
        except Exception:
            logging.exception("Listening failed")
            return "Listening didn't work. Try again, or type your message."
        if not text:
            return "I didn't catch any words. Hold the button while you speak."
        await self.take(text[:MAX_MESSAGE])

    async def reply(self, sound: bytes | None = None):
        """Answers the newest message, or the spoken question in sound."""
        conversation, text, saved, problem, speaker = self.conversation, "", False, None, None
        await self.send(type="state", state="thinking")
        try:
            if sound is not None:
                problem = await self.hear(sound)
            if not problem:
                cutter, sentences = Sentences(), asyncio.Queue()
                if self.voice:
                    speaker = asyncio.create_task(self.speak(sentences, self.who))
                async with self.turn:  # the model answers one page at a time
                    async for piece in self.remember() if self.who == "appolo" else self.as_kronos(conversation):
                        text += piece
                        await self.send(type="token", text=piece)
                        for sentence in cutter.add(piece):
                            sentences.put_nowait(sentence)
                message, saved = self.keep("assistant", text), True
                await self.send(type="done", who=self.who, message=message)
                if speaker:
                    await self.send(type="state", state="speaking")
                    for sentence in [*cutter.rest(), None]:
                        sentences.put_nowait(sentence)
                    await speaker
        except asyncio.CancelledError:
            pass  # stopped by the user; keep what was written
        except ModelError as error:
            problem = f"{error} Try again, or restart the assistant."
        except Exception:
            logging.exception("Answering failed")
            problem = "Something went wrong with that one. Try saying it another way."
        if speaker:
            speaker.cancel()
        if not saved:
            message = self.keep("assistant", text, stopped=True) if text else None
            await self.send(type="done", who=self.who, message=message)
        if problem:
            await self.send(type="error", text=problem)
        await self.send(type="state", state="idle")

    @property
    def busy(self) -> bool:
        return self.answer is not None and not self.answer.done()

    async def announce(self, message: dict):
        """Says something the user did not ask for: a reminder or a briefing, already saved."""
        for page in list(self.pages):
            if page.conversation == self.conversation:
                await page.send(type="alert", message=message, aloud=page is self)
        if self.voice:
            self.answer = asyncio.create_task(self.read_out(message["content"]))

    async def read_out(self, text: str, who: str = "kronos"):
        cutter, sentences = Sentences(), asyncio.Queue()
        for sentence in [*cutter.add(text), *cutter.rest(), None]:
            sentences.put_nowait(sentence)
        await self.send(type="state", state="speaking")
        try:
            await self.speak(sentences, who)
        except asyncio.CancelledError:
            pass  # stopped by the user
        await self.send(type="state", state="idle")

    async def run(self):
        self.pages.add(self)
        await self.show_history()
        await self.show_routine(everywhere=False)
        await self.show_memories(everywhere=False)
        if self.skills:
            await self.send(type="gems", gems=self.skills.state())
        await self.send(type="state", state="idle")
        try:
            while True:
                frame = await self.socket.receive()
                if frame["type"] == "websocket.disconnect":
                    break
                self.last_used = time.monotonic()
                if sound := frame.get("bytes"):
                    if not self.voice:
                        await self.send(type="error", text="Voice is not turned on.")
                    elif len(sound) > MAX_SECONDS * HEARING_RATE * 2:
                        await self.send(type="error", text=f"Please keep it under {MAX_SECONDS} seconds.")
                    else:
                        await self.stop()
                        self.answer = asyncio.create_task(self.reply(sound))
                    continue
                message = json.loads(frame.get("text") or "null")
                kind = message.get("type") if isinstance(message, dict) else None
                if kind == "text":
                    text = str(message.get("text", "")).strip()
                    if not text:
                        continue
                    if len(text) > MAX_MESSAGE:
                        await self.send(type="error", text=f"Please keep messages under {MAX_MESSAGE} characters.")
                        continue
                    await self.stop()
                    await self.take(text)
                    self.answer = asyncio.create_task(self.reply())
                elif kind == "stop":
                    await self.stop()
                elif kind == "new":
                    await self.stop()
                    if self.who == "appolo":
                        self.appolo.start_again()
                        await self.send(type="history", who="appolo", messages=[], voice=self.voice is not None)
                        continue
                    if self.store.recent(self.conversation):
                        self.store.new_conversation()
                        self.skill.start_conversation()
                    await self.show_history()
                elif kind == "companion":
                    if message.get("who") != self.who:  # the page and the wake word may both ask, and the second must not stop the answer
                        await self.stop()
                        await self.switch(message.get("who"))
                elif kind == "memory" and self.appolo:
                    await self.change_memory(message)
                elif kind == "calendar":
                    await self.change_calendar(message)
                elif kind == "cloud":
                    await self.change_cloud(message)
                elif kind == "sarvam":
                    await self.change_voice(message)
                elif kind == "routine":
                    try:
                        self.skill.change(message, datetime.now())
                    except (KeyError, TypeError, AttributeError):
                        await self.send(type="error", text="That change didn't work. Reload the page and try again.")
                    except ValueError as error:
                        await self.send(type="error", text=str(error))
                    await self.show_routine()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            self.pages.discard(self)
            await self.stop()


async def plainly(pieces):
    plain = Plain()
    async for piece in pieces:
        if text := plain.add(piece):
            yield text
    if text := plain.rest():
        yield text


async def check_reminders(skill: RoutineSkill, pages: set[Chat], now: datetime):
    """Announces what is due on the page used last. With no page open, or mid-answer, it waits for the next check."""
    page = max(pages, key=lambda p: p.last_used, default=None)
    if page is None or page.busy:
        return
    if alerts := reminders.due(skill.data, now):
        with transaction(skill.data.db):  # so a reminder never counts as given without being in the chat
            texts = [a.text for a in alerts if skill.data.claim(a.key, now)]
            message = page.store.add(page.conversation, "assistant", " ".join(texts), source="routine") if texts else None
        if message:
            await page.announce(message)


async def keep_checking(skill: RoutineSkill, pages: set[Chat]):
    while True:
        try:
            await check_reminders(skill, pages, datetime.now())
        except Exception:
            logging.exception("Checking reminders failed")  # try again at the next check
        await asyncio.sleep(CHECK_SECONDS)


async def keep_calendar_fresh(calendar: Calendar, pages: set[Chat]):
    while True:
        try:
            await calendar.refresh(datetime.now())
            for page in list(pages):
                await page.show_routine(everywhere=False)
        except Exception as error:
            logging.error("Reading the calendar failed: %s", type(error).__name__)  # the details could hold the address
        await asyncio.sleep(CALENDAR_SECONDS)

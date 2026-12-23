"""The assistant's backend: one page, one WebSocket.

    .venv\\Scripts\\python -m backend.main [--voice] [--no-browser]
"""
import asyncio
import json
import logging
import os
import sys
import time
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from backend.brain.cloud import Cloud, CloudError
from backend.brain.model import ROOT, LocalModel, ModelError
from backend.brain.prompt import Plain, build
from backend.memory.database import transaction
from backend.memory.store import Store
from backend.skills.routine import reminders
from backend.skills.routine.calendar import Calendar, CalendarError
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill
from backend.voice.sarvam import Sarvam
from backend.voice.voice import HEARING_RATE, MAX_SECONDS, LocalVoice, Sentences

PORT = int(os.environ.get("ASSISTANT_PORT", 8780))
MAX_MESSAGE = 4000
CHECK_SECONDS = 2  # how often reminders are looked at
CALENDAR_SECONDS = 600  # how often Google Calendar is read
# 5173 is the Vite development server.
ORIGINS = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (PORT, 5173)}


class Chat:
    """One open page. Runs at most one answer at a time."""

    def __init__(self, socket: WebSocket, store: Store, model, voice, skill: RoutineSkill, calendar: Calendar, cloud: Cloud,
                 turn: asyncio.Lock, pages: set, sarvam: Sarvam):
        self.socket, self.store, self.model, self.voice, self.turn = socket, store, model, voice, turn
        self.skill, self.calendar, self.cloud, self.pages = skill, calendar, cloud, pages
        self.sarvam = sarvam
        self.source: str | None = None  # who is writing the current answer
        self.answer: asyncio.Task | None = None
        self.last_used = time.monotonic()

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
        await self.send(type="history", messages=self.store.messages(self.conversation),
                        voice=self.voice is not None)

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

    async def change_voice(self, what: dict):
        try:
            if what.get("action") == "connect":
                await self.sarvam.connect(what.get("key", ""))
            elif what.get("action") == "forget":
                await self.sarvam.forget()
            elif what.get("action") == "turn":
                self.sarvam.turn(what.get("on"), what.get("voice"))
            elif what.get("action") == "try" and self.voice and not self.busy:
                self.answer = asyncio.create_task(self.read_out("Hi, I'm Kronos. This is how I sound."))
        except CloudError as error:
            await self.send(type="error", text=str(error))
        await self.show_routine()

    async def show_routine(self, everywhere: bool = True):
        state = {**self.skill.state(datetime.now()), "calendar": self.calendar.state(datetime.now()), "cloud": self.cloud.state(),
                 "sarvam": self.sarvam.state() if self.voice else None}
        for page in list(self.pages) if everywhere else [self]:
            await page.send(type="routine", **state)

    async def think(self, conversation: int):
        """Yields the answer to the newest message: from the routine skill if it can, else from a model."""
        history, now = self.store.recent(conversation), datetime.now()
        previous = history[-2]["content"] if len(history) > 1 else ""
        self.source = "routine"
        if answer := await self.skill.answer(history[-1]["content"], previous, now, history[:-1]):
            if answer.changed:
                await self.show_routine()
            yield answer.text
            return
        if self.skill.noticed:
            await self.show_routine()
        about_day = self.skill.about_day(history[-1]["content"], now)
        if self.cloud.on:
            self.source = "cloud"
            try:
                shared = self.skill.background() if self.cloud.shares else ""
                day = about_day if self.cloud.shares else ""
                async for piece in plainly(self.cloud.reply(build(self.cloud.may_see(history), now, shared, day))):
                    yield piece
                return
            except CloudError:
                pass  # the page shows why, and the local model answers
            finally:
                await self.show_routine()
        self.source = "local"
        async for piece in plainly(self.model.reply(build(history, now, self.skill.background(), about_day))):
            yield piece

    async def sound(self, sentence: str):
        """Sarvam's voice if it is on and working, else the usual one, which then says the whole sentence."""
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
        yield await asyncio.to_thread(self.voice.speak, sentence)

    async def speak(self, sentences: asyncio.Queue):
        """Sends each sentence as sound, in order, until it gets None."""
        try:
            while (sentence := await sentences.get()) is not None:
                async for sound in self.sound(sentence):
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
        await self.send(type="message", message=self.store.add(self.conversation, "user", text[:MAX_MESSAGE]))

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
                    speaker = asyncio.create_task(self.speak(sentences))
                async with self.turn:  # the model answers one page at a time
                    async for piece in self.think(conversation):
                        text += piece
                        await self.send(type="token", text=piece)
                        for sentence in cutter.add(piece):
                            sentences.put_nowait(sentence)
                message, saved = self.store.add(conversation, "assistant", text, source=self.source), True
                await self.send(type="done", message=message)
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
            message = self.store.add(conversation, "assistant", text, stopped=True, source=self.source) if text else None
            await self.send(type="done", message=message)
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

    async def read_out(self, text: str):
        cutter, sentences = Sentences(), asyncio.Queue()
        for sentence in [*cutter.add(text), *cutter.rest(), None]:
            sentences.put_nowait(sentence)
        await self.send(type="state", state="speaking")
        try:
            await self.speak(sentences)
        except asyncio.CancelledError:
            pass  # stopped by the user
        await self.send(type="state", state="idle")

    async def run(self):
        self.pages.add(self)
        await self.show_history()
        await self.show_routine(everywhere=False)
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
                    await self.send(type="message", message=self.store.add(self.conversation, "user", text))
                    self.answer = asyncio.create_task(self.reply())
                elif kind == "stop":
                    await self.stop()
                elif kind == "new":
                    await self.stop()
                    if self.store.recent(self.conversation):
                        self.store.new_conversation()
                        self.skill.start_conversation()
                    await self.show_history()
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


def create_app(store: Store, model, voice=None, calendar_http=None, cloud: Cloud | None = None, sarvam: Sarvam | None = None) -> FastAPI:
    data = Routine(store.db)
    skill, calendar = RoutineSkill(data, model), Calendar(data, calendar_http)
    cloud, sarvam = cloud or Cloud(data), sarvam or Sarvam(data)
    pages: set[Chat] = set()

    @asynccontextmanager
    async def lifespan(app):
        try:
            await model.start()
            await skill.warm_up()
            if voice:
                await asyncio.to_thread(voice.load)
            loops = [asyncio.create_task(keep_checking(skill, pages)), asyncio.create_task(keep_calendar_fresh(calendar, pages))]
            yield
            for loop in loops:
                loop.cancel()
        finally:
            await calendar.close()
            await cloud.close()
            await sarvam.close()
            await model.close()
            store.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    turn = asyncio.Lock()

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        # Browsers always send Origin, so this keeps other websites from reading the chat.
        if socket.headers.get("origin") not in ORIGINS:
            await socket.close(1008)
            return
        await socket.accept()
        await Chat(socket, store, model, voice, skill, calendar, cloud, turn, pages, sarvam).run()

    page = ROOT / os.environ.get("ASSISTANT_PAGE", "frontend/dist")
    if page.exists():
        app.mount("/", StaticFiles(directory=page, html=True))
    return app


def main():
    url = f"http://127.0.0.1:{PORT}/"
    store = Store(os.environ.get("ASSISTANT_DB", ROOT / "data/assistant.db"))
    store.look_after()
    server = uvicorn.Server(uvicorn.Config(
        create_app(store, LocalModel(port=PORT + 1, url=os.environ.get("ASSISTANT_MODEL_URL")),
                   LocalVoice(ROOT / "models") if "--voice" in sys.argv else None),
        host="127.0.0.1", port=PORT, log_level="warning"))

    async def run():
        serving = asyncio.create_task(server.serve())
        while not server.started and not serving.done():
            await asyncio.sleep(0.1)
        if server.started:
            print(f"Ready: {url}\nClose this window or press Ctrl+C to stop.", flush=True)
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
        await serving

    print("Loading the model...", flush=True)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

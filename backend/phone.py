"""The assistant inside the Android app. There is no server: the app hands messages in and gets answers through `host`.

host is android/app/src/main/java/app/kronos/Engine.kt, or a stand-in in the tests. Its methods:
    send(page, text), sound(page, sound), speak(text, who) -> bytes, alarm(milliseconds), notify(text), get_key(name) -> str, put_key(name, key),
    locked() -> bool, apps() -> JSON, contacts() -> JSON, act(JSON) -> bool, which backend/skills/device.py explains
"""
import asyncio
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from backend.appolo.companion import Companion
from backend.appolo.names import after_name
from backend.appolo.sqlite import Sqlite
from backend.brain.cloud import Cloud
from backend.brain.phone import PhoneModel, mend, without_name
from backend.chat import Chat
from backend.memory import database
from backend.memory.database import transaction
from backend.memory.store import Store
from backend.skills.device import ABLE, Device, without_people
from backend.skills.framework import Line, Registry
from backend.skills.registry import for_phone
from backend.skills.routine import reminders
from backend.skills.routine.calendar import Calendar
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill
from backend.voice.sarvam import Sarvam

CALENDAR_AGE = timedelta(minutes=30)  # read it again when it is older than this and the app is used
CALENDAR_WAKE = timedelta(hours=2)  # and this often while the app is closed, if it should remind about events
EARLY_SECONDS = 30
BUSY_AGAIN = timedelta(seconds=20)


class Passwords:
    """Keys are encrypted with one that Android's Keystore never gives out."""

    def __init__(self, host, name: str): self.host, self.name = host, name
    def get(self) -> str: return str(self.host.get_key(self.name) or "")
    def put(self, key: str): self.host.put_key(self.name, key)


class Voice:
    """Android's own voice. Speech arrives as text, because the app listens itself."""

    def __init__(self, host): self.host = host
    def speak(self, text: str, who: str = "kronos") -> bytes: return bytes(self.host.speak(text, who))


class Socket:
    """Looks like a WebSocket to Chat."""

    def __init__(self, host, page: str):
        self.host, self.page, self.waiting = host, page, asyncio.Queue()

    async def receive(self) -> dict:
        return await self.waiting.get()

    async def send_json(self, message: dict):
        self.host.send(self.page, json.dumps(message))

    async def send_bytes(self, sound: bytes):
        self.host.sound(self.page, sound)


class SkillSocket:
    """A page's line to the skills, looking like the laptop's second WebSocket. Its messages travel with the page's others."""

    def __init__(self, send): self.send_json, self.waiting = send, asyncio.Queue()

    async def receive_json(self) -> dict:
        if (message := await self.waiting.get()) is None:
            raise WebSocketDisconnect
        return message


class WebSocketDisconnect(Exception):
    """The page has closed its line."""


class Page(Chat):
    visible = True
    device: Device

    def recent(self, conversation: int) -> list[dict]:
        return without_people(super().recent(conversation))

    async def think(self, conversation: int):
        asked = self.skill.asked
        # "Call Mom" may also be the answer to "What should I remind you about?"
        if not (asked and asked.open and not asked.text and datetime.now() - asked.at < timedelta(minutes=10)):
            message = self.store.recent(conversation)[-1]["content"]
            if text := await self.device.answer(message, datetime.now(), [i["activity"] for i in self.skill.data.items()]):
                self.source = "routine"
                yield text
                return
        async for piece in super().think(conversation):
            yield piece

    async def show_routine(self, everywhere: bool = True):
        await super().show_routine(everywhere)
        self.plan_alarm()


class Phone:
    def __init__(self, folder: str, host):
        """Runs until the app's process ends, on a thread of its own."""
        os.environ.setdefault("HOME", folder)
        self.path, self.host = Path(folder) / "assistant.db", host
        self.pages: dict[str, tuple[Page, asyncio.Task]] = {}
        self.early: list[tuple[float, str, str]] = []  # said before its page was ready, which happens when the pop-up loads slowly
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="kronos", daemon=True).start()
        self.appolo: Companion | None = None
        self.skills: Registry | None = None
        self.lines: dict[str, SkillSocket] = {}
        self.quant, self.latest = None, ""  # QUANT's calculations, once it was opened, and the page that asked last
        self._wait(self._load())

    def _wait(self, work):
        return asyncio.run_coroutine_threadsafe(work, self.loop).result()

    async def _load(self):
        self.store = Store(self.path)
        self.store.look_after()
        self.data = Routine(self.store.db)
        self.cloud, self.calendar = Cloud(self.data, passwords=Passwords(self.host, "cloud")), Calendar(self.data)
        self.sarvam = Sarvam(self.data, passwords=Passwords(self.host, "sarvam"))
        self.model = PhoneModel(self.data, self.cloud)
        self.skill = self.model.skill = RoutineSkill(self.data, self.model)
        self.skill.while_open = ""
        self.turn, self.chats, self.reading = asyncio.Lock(), set(), None
        self.skills = self.skills or for_phone(self.path.parent, lambda name: Passwords(self.host, name), {"quant worker": self._make_quant})
        if self.appolo:  # after a restore only the settings are new; APPOLO's memories are in a file of their own
            self.appolo.settings, self.appolo.cloud, self.appolo.readers.cloud = self.data, self.cloud, self.cloud
        else:
            folder = self.path.parent
            self.appolo = Companion(folder, self.data, self.cloud, open_database=lambda: Sqlite(folder / "appolo.db"))
        self._plan_alarm()

    # Called by the app, from any thread
    def open(self, page: str, aloud: bool = True):
        self._wait(self._open(page, aloud))

    def close(self, page: str):
        self._wait(self._close(page))

    def receive(self, page: str, text: str):
        self.loop.call_soon_threadsafe(self._receive, page, text)

    def show(self, page: str, visible: bool):
        self.loop.call_soon_threadsafe(self._show, page, visible)

    def understood(self, heard: str, called: str) -> str:
        """What the user asked, from what speech recognition wrote. called is whose name it started with, "kronos" or "appolo", or empty."""
        return self._wait(self._understood(heard, called))

    def due(self):
        """The alarm rang. Returns when everything that is due has been given."""
        self._wait(self._due())

    def outside(self, url: str) -> list:
        """An address that QUANT's worker wants to read, as [status, bytes]. Runs on the thread that asks."""
        return list(self.quant.outside(url)) if self.quant else [403, b""]

    def restore(self, backup: str) -> str:
        """Takes over the data from a backup made on the laptop. Returns what went wrong, or nothing."""
        return self._wait(self._restore(Path(backup)))

    # On the loop's thread
    async def _understood(self, heard: str, called: str) -> str:
        if called == "appolo":
            return after_name(heard)
        return mend(without_name(heard, bool(called)), [i["activity"] for i in self.data.items()])

    async def _open(self, page: str, aloud: bool):
        await self._close(page)
        chat = Page(Socket(self.host, page), self.store, self.model, Voice(self.host) if aloud else None, self.skill, self.calendar,
                    self.cloud, self.turn, self.chats, self.sarvam, self.appolo, self.skills)
        chat.usual = Voice(self.host)  # the voice can be chosen and heard here even when answers aren't read aloud
        chat.plan_alarm, chat.device, chat.able = self._plan_alarm, Device(self.host), ABLE
        self.pages[page] = chat, asyncio.create_task(chat.run())
        early, self.early = self.early, []
        for at, name, text in early:
            if name == page and time.monotonic() - at < EARLY_SECONDS:
                self._receive(page, text)
        self._freshen()

    async def _close(self, page: str):
        self._leave_skills(page)
        if self.quant:
            self.quant.lost(page)
        if page in self.pages:
            chat, running = self.pages.pop(page)
            chat.socket.waiting.put_nowait({"type": "websocket.disconnect"})
            await asyncio.wait([running], timeout=5)

    def _make_quant(self):
        """Called when QUANT is first opened. The calculations run in the page, and the app only hands messages over."""
        from backend.skills.quant.in_page import PageWorker
        self.quant = PageWorker(lambda page, message: self.host.send(page, json.dumps({"quant": message})), lambda provider: Passwords(self.host, f"quant {provider.title()}").get())
        self.quant.page = self.latest
        return self.quant

    def _leave_skills(self, page: str):
        if line := self.lines.pop(page, None):
            line.waiting.put_nowait(None)

    def _to_skills(self, page: str, text: str) -> bool:
        """Messages for the skills behind Dynamis's stones, and from QUANT's worker in the page, don't go through the chat."""
        if not text.startswith('{"skills":') and not text.startswith('{"quant":'):
            return False
        message = json.loads(text)
        if "quant" in message:
            if self.quant and isinstance(message["quant"], dict):
                asyncio.create_task(self.quant.take(page, message["quant"]))
        elif message["skills"] is None:
            self._leave_skills(page)
        else:
            if page not in self.lines:
                async def send(answer: dict): self.host.send(page, json.dumps({"skills": answer}))
                self.lines[page] = SkillSocket(send)
                asyncio.create_task(Line(self.lines[page], self.skills).run())
            self.latest = page
            if self.quant:
                self.quant.page = page
            self.lines[page].waiting.put_nowait(message["skills"])
        return True

    def _receive(self, page: str, text: str):
        if page in self.pages and self._to_skills(page, text):
            return
        if page in self.pages:
            self.pages[page][0].socket.waiting.put_nowait({"type": "websocket.receive", "text": text})
        else:
            self.early.append((time.monotonic(), page, text))

    def _show(self, page: str, visible: bool):
        if page in self.pages:
            chat = self.pages[page][0]
            chat.visible = visible
            if visible:
                self._freshen()
                asyncio.create_task(self._refresh(chat))

    async def _refresh(self, chat: Page):
        """The day may have changed, and the pop-up may have added to the conversation."""
        if not chat.busy:
            await chat.show_history()
            if chat.who == "appolo":
                await chat.show_appolo()
        await chat.show_routine(everywhere=False)

    def _freshen(self):
        """Reads the calendar in the background when it is old."""
        if (not self.reading or self.reading.done()) and self._calendar_age() > CALENDAR_AGE:
            self.reading = asyncio.create_task(self._read_calendar())

    def _calendar_age(self) -> timedelta:
        updated = self.data.get("calendar_updated")
        return datetime.now() - datetime.fromisoformat(updated) if updated and self.data.get("calendar_address") else timedelta(0)

    async def _read_calendar(self):
        try:
            await self.calendar.refresh(datetime.now())
            for chat in list(self.chats):
                await chat.show_routine(everywhere=False)
        except Exception as error:
            logging.error("Reading the calendar failed: %s", type(error).__name__)  # the details could hold the address

    def _plan_alarm(self, soonest: timedelta = timedelta(0)):
        now = datetime.now()
        at = reminders.next_time(self.data, now)
        if self.data.get("calendar_address") and self.data.get("calendar_remind").isdigit():
            at = min(at or now + CALENDAR_WAKE, now + CALENDAR_WAKE)
        self.host.alarm(int(max(at, now + soonest).timestamp() * 1000) if at else 0)  # 0 means none

    async def _due(self):
        now, wait = datetime.now(), timedelta(0)
        try:
            if self._calendar_age() > CALENDAR_AGE:
                await asyncio.wait_for(self.calendar.refresh(now), 8)
        except Exception as error:
            logging.error("Reading the calendar failed: %s", type(error).__name__)
        try:
            seen = next((c for c in self.chats if c.visible), None)
            if seen and seen.busy:
                wait = BUSY_AGAIN  # it is talking, so this comes right after
                return
            if alerts := reminders.due(self.data, now):
                with transaction(self.store.db):  # so a reminder never counts as given without being in the chat
                    texts = [a.text for a in alerts if self.data.claim(a.key, now)]
                    message = self.store.add(self.store.current_conversation(), "assistant", " ".join(texts), source="routine") if texts else None
                if message and seen:
                    await seen.announce(message)
                elif message:
                    self.host.notify(message["content"])
                    for chat in list(self.chats):
                        await chat.send(type="alert", message=message, aloud=False)
        finally:
            self._plan_alarm(wait)

    async def _restore(self, backup: Path) -> str:
        for page in list(self.pages):
            await self._close(page)
        await self.calendar.close()
        await self.cloud.close()
        await self.sarvam.close()
        self.store.close()
        problem = ""
        try:
            database.restore(self.path, backup)
        except ValueError as error:
            problem = str(error)
        except Exception as error:
            logging.error("Restoring failed: %s", type(error).__name__)
            problem = "That file couldn't be read. Pick a file from the backups folder on your laptop."
        try:
            await self._load()
        except RuntimeError as error:  # from a newer version: go back to what was here
            problem = str(error)
            newest = max((self.path.parent / "backups").glob("*before-restore*.db"), key=lambda f: f.stat().st_mtime)
            database.restore(self.path, newest)
            await self._load()
        return problem

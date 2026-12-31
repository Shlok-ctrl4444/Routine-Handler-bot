"""What the skills behind Dynamis's five stones share: how one is registered, opened, asked and closed, and what it may touch.

A skill is a module, not an agent: it has no model and no process of its own until it is opened. To add one, write a class with Skill's methods
and put a line in backend/skills/registry.py. Its page goes in frontend/src/skills/pages.ts.
"""
import asyncio
import importlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

FINGERS = ("thumb", "index", "middle", "ring", "little")
Notify = Callable[[dict], Awaitable[None]]


class SkillError(Exception):
    """Its text is shown to the user."""


@dataclass(frozen=True)
class Gem:
    """One stone. With no `module` no skill is assigned to it, and the page says so."""
    finger: str
    id: str = ""
    name: str = ""
    about: str = ""
    module: str = ""  # "package.module:Class", imported only when the skill is first opened
    where: tuple[str, ...] = ("laptop",)  # which of the apps can run it
    may: tuple[str, ...] = ()  # "folder", "passwords", "internet"


@dataclass
class Tools:
    """What a skill is given. Asking for something its gem doesn't list is an error, so a skill can't quietly reach further."""
    gem: Gem
    data: Path
    passwords_for: Callable[[str], object]
    extra: dict = field(default_factory=dict)

    def _need(self, what: str):
        if what not in self.gem.may:
            raise PermissionError(f"{self.gem.id} is not allowed to use: {what}")

    @property
    def folder(self) -> Path:
        """A folder of its own. Kronos's and APPOLO's databases are not in it."""
        self._need("folder")
        return self.data / self.gem.id

    def passwords(self, provider: str):
        """The system's password store, for one provider's key."""
        self._need("passwords")
        return self.passwords_for(f"{self.gem.id} {provider}")

    def check_internet(self):
        self._need("internet")


class Skill:
    """The methods every skill has. `notify` sends something to the page while an answer is still being worked out."""

    def __init__(self, tools: Tools): self.tools = tools
    async def open(self) -> dict: return {}
    async def ask(self, do: str, args: dict, notify: Notify) -> dict: raise SkillError("This skill can't do that yet.")
    async def rest(self): """The last page that used it has closed."""
    async def close(self): """The app is closing."""


class Registry:
    def __init__(self, gems: tuple[Gem, ...], device: str, data: Path | None = None, passwords_for=None, extra: dict | None = None):
        fingers, ids = [g.finger for g in gems], [g.id for g in gems if g.id]
        if sorted(fingers) != sorted(FINGERS) or len(set(ids)) != len(ids):
            raise ValueError("Each finger holds one stone, and each skill has its own id.")
        self.gems, self.device, self.data, self.passwords_for = gems, device, data, passwords_for
        self.extra = extra or {}  # what this device offers instead of what a skill would do itself
        self.awake: dict[str, Skill] = {}
        self.users: dict[str, set] = {}

    def state(self) -> list[dict]:
        """For the page. It names no files and no permissions it doesn't have."""
        return [{"finger": g.finger, "skill": {"id": g.id, "name": g.name, "about": g.about} if g.module else None,
                 "ready": bool(g.module) and self.device in g.where,
                 "why": "No skill is assigned to this stone yet." if not g.module else "" if self.device in g.where else f"{g.name} runs in Kronos on your {g.where[0]}."}
                for g in self.gems]

    def get(self, id: str) -> Skill:
        """Imports and makes the skill the first time."""
        if id in self.awake:
            return self.awake[id]
        gem = next((g for g in self.gems if g.module and g.id == id), None)
        if not gem or self.device not in gem.where:
            raise SkillError("That skill isn't available here.")
        module, name = gem.module.split(":")
        try:
            skill = getattr(importlib.import_module(module), name)(Tools(gem, self.data, self.passwords_for, self.extra))
        except ImportError as error:
            logging.warning("%s could not start: %s", gem.name, error)
            raise SkillError(f"{gem.name} isn't installed completely. The README says how to add its packages.") from None
        self.awake[id] = skill
        return skill

    async def enter(self, id: str, page) -> dict:
        skill = self.get(id)
        self.users.setdefault(id, set()).add(page)
        return await skill.open()

    async def leave(self, id: str, page):
        users = self.users.get(id, set())
        if page in users:
            users.discard(page)
            if not users and id in self.awake:
                await self.awake[id].rest()

    async def close(self):
        for skill in self.awake.values():
            await skill.close()
        self.awake.clear()


class Line:
    """One page's connection to the skills. Every message has an id, and its answer carries the same one:

        {"id": 7, "skill": "quant", "do": "open"}   {"id": 7, "ok": true, "result": {...}}   {"id": 7, "ok": false, "error": "..."}

    In between, {"id": 7, "event": {...}} may tell how far it is. "leave" and "cancel" (with "of": the id to give up) are answered here."""

    def __init__(self, socket, registry: Registry):
        self.socket, self.registry = socket, registry
        self.jobs: dict[int, asyncio.Task] = {}
        self.entered: set[str] = set()

    async def send(self, message: dict):
        try:
            await self.socket.send_json(message)
        except Exception:  # the page has closed
            pass

    async def run(self):
        try:
            while True:
                message = await self.socket.receive_json()
                if not isinstance(message, dict) or not isinstance(message.get("id"), int):
                    continue
                if message.get("do") == "cancel":
                    if job := self.jobs.get(message.get("of")):
                        job.cancel()
                    continue
                job = asyncio.create_task(self._answer(message))
                self.jobs[message["id"]] = job
                job.add_done_callback(lambda _, id=message["id"]: self.jobs.pop(id, None))
        except Exception as error:  # Starlette's disconnect, or something that isn't JSON
            if type(error).__name__ != "WebSocketDisconnect":
                logging.info("The skills page sent something odd: %s", type(error).__name__)
        finally:
            for job in list(self.jobs.values()):
                job.cancel()
            for id in self.entered:
                await self.registry.leave(id, self)

    async def _answer(self, message: dict):
        id, skill, do, args = message["id"], str(message.get("skill")), str(message.get("do")), message.get("args")
        try:
            if do == "open":
                self.entered.add(skill)
                result = await self.registry.enter(skill, self)
            elif do == "leave":
                self.entered.discard(skill)
                await self.registry.leave(skill, self)
                result = {}
            elif skill not in self.entered:
                raise SkillError("Open the skill first.")
            else:
                result = await self.registry.get(skill).ask(do, args if isinstance(args, dict) else {}, lambda event: self.send({"id": id, "event": event}))
            await self.send({"id": id, "ok": True, "result": result})
        except asyncio.CancelledError:
            await self.send({"id": id, "ok": False, "error": "Stopped."})
        except SkillError as error:
            await self.send({"id": id, "ok": False, "error": str(error)})
        except Exception:
            logging.exception("A skill failed")
            await self.send({"id": id, "ok": False, "error": "Something went wrong inside this skill. Kronos and Apollo are not affected."})

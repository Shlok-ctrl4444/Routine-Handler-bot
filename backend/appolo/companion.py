"""APPOLO beside Kronos: opens his memories when he is first needed, and keeps his settings and daily copies. One for the whole app; service.py does the thinking."""
import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path

from backend.appolo.handover import recallable
from backend.appolo.readers import LOCAL, Readers, grammar
from backend.appolo.service import Answer, Appolo
from backend.appolo.store import Memories
from backend.brain.model import ModelError

KEEP_COPIES = 7
CLOSED = "APPOLO's memories aren't open. {} Kronos still works."


def on_laptop(folder: Path):
    """PostgreSQL if its programs are installed, else a file. Never changes from one to the other by itself: manage.py moves the memories."""
    from backend.appolo import postgres
    from backend.appolo.sqlite import Sqlite
    file, server = folder / "appolo.db", folder / "appolo-db"
    if postgres.programs() and (server.exists() or not file.exists()):
        return postgres.Postgres(postgres.Server(server, passwords(folder)))
    if server.exists():
        raise postgres.DatabaseError("They are in PostgreSQL, which isn't installed any more. Run: .venv\\Scripts\\pip install -r backend\\requirements.txt")
    return Sqlite(file)


def passwords(folder: Path):
    from backend.brain.cloud import PasswordStore
    from backend.brain.model import ROOT
    usual = folder.resolve() == (ROOT / "data").resolve()
    return PasswordStore("APPOLO database" + ("" if usual else " " + hashlib.sha256(str(folder.resolve()).encode()).hexdigest()[:8]))


class Companion:
    def __init__(self, folder: Path, settings, cloud=None, model=None, open_database=None):
        """settings is Kronos's Routine, which keeps the switches. model is the laptop's language model, or None on the phone."""
        self.folder, self.settings, self.cloud, self.model = Path(folder), settings, cloud, model
        self.open_database = open_database or (lambda: on_laptop(self.folder))
        self.readers = Readers(cloud, lambda: self.cloud_allowed, model)
        self.mind: Appolo | None = None
        self.problem = ""
        self.opening = asyncio.Lock()
        self.warmed = None

    @property
    def cloud_allowed(self) -> bool:
        return self.settings.get("appolo_cloud") == "on"

    @property
    def voice(self) -> str:
        return "appolo-low" if self.settings.get("appolo_voice") == "low" else "appolo"

    async def open(self) -> bool:
        """The first time takes a moment, so it is done when APPOLO is first called and not when Kronos starts."""
        async with self.opening:
            if not self.mind:
                try:
                    self.mind = await asyncio.to_thread(self._open)
                    self.problem = ""
                except Exception as error:
                    logging.exception("APPOLO's memories didn't open")
                    self.problem = CLOSED.format(str(error) if type(error).__name__ in ("DatabaseError", "RuntimeError") else "The reason is in the window where Kronos runs.")
        return self.mind is not None

    def _open(self) -> Appolo:
        db = self.open_database()
        try:
            memories, now = Memories(db), datetime.now().astimezone()
            self._copy(memories, now)
            memories.erase_old(now)
            return Appolo(memories, self.readers)
        except BaseException:
            db.close()
            raise

    def _copy(self, memories: Memories, now: datetime):
        """One readable copy a day, before anything is changed or erased."""
        folder = self.folder / "backups"
        file = folder / f"appolo-{now:%Y-%m-%d}.json"
        if file.exists() or not memories.many("1 = 1", limit=1):
            return
        folder.mkdir(parents=True, exist_ok=True)
        half = file.with_suffix(".part")
        half.write_text(json.dumps(memories.export(), ensure_ascii=False, indent=1), encoding="utf-8")
        half.replace(file)
        for old in sorted(folder.glob("appolo-????-??-??.json"))[:-KEEP_COPIES]:
            old.unlink()

    def warm_up(self):
        """Has the local model read its instructions while the user is still speaking. Only once: it keeps them."""
        if self.model and not self.warmed and hasattr(self.model, "extract"):
            self.warmed = asyncio.create_task(self._warm_up())

    async def _warm_up(self):
        try:
            await self.model.extract([{"role": "system", "content": LOCAL}, {"role": "user", "content": "Hi =>"}], grammar("Hi"), 1)
        except ModelError:
            self.warmed = None

    async def answer(self, message: str, step) -> Answer:
        if not await self.open():
            return Answer(self.problem)
        return await self.mind.answer(message, datetime.now().astimezone(), step)

    # ---- For Kronos
    def settle(self, message: str) -> Answer | None:
        """The answer to what APPOLO just asked in Kronos's conversation, such as "yes" or "keep both", or None when the message is about something else."""
        return self.mind.settle(message, datetime.now().astimezone()) if self.mind else None

    async def recall(self, message: str) -> str | None:
        """What the memories say to a question Kronos can't answer, or None. Only a question about the user opens the database for it."""
        if not recallable(message) or not self.mind and not (re.search(r"\b(?:i|my|me|mine)\b", message, re.I) and await self.open()):
            return None
        return self.mind.recall(message, datetime.now().astimezone())

    # ---- The conversation
    def say(self, role: str, content: str, read_by: str | None = None, stopped: bool = False) -> dict:
        if not self.mind:  # the page still has to show what was said
            return {"id": -int(datetime.now().timestamp() * 1000), "role": role, "content": content, "stopped": stopped, "source": read_by}
        return {**self.mind.store.say(role, content, datetime.now().astimezone(), read_by), "stopped": stopped}

    def messages(self) -> list[dict]:
        return self.mind.store.turns() if self.mind else []

    def start_again(self):
        if self.mind:
            self.mind.store.hide_turns()
            self.mind.waiting, self.mind.last, self.mind.before = None, [], []

    # ---- The page
    def state(self) -> dict:
        now = datetime.now().astimezone()
        return {"open": self.mind is not None, "problem": self.problem, "where": self.mind.store.kind if self.mind else "", "cloud": self.cloud_allowed, "voice": "low" if self.voice == "appolo-low" else "bright",
                "connected": bool(self.cloud and self.cloud.key), "facts": len(self.settings.facts()), "memories": self.mind.state(now) if self.mind else []}

    def change(self, what: dict) -> str:
        """Returns text to show, if any. Raises ValueError with text for the user."""
        action, now = what.get("action"), datetime.now().astimezone()
        if action == "cloud":
            if what.get("on") in ("on", "off"):
                self.settings.put("appolo_cloud", what["on"])
            return ""
        if action == "voice":
            if what.get("voice") in ("low", "bright"):
                self.settings.put("appolo_voice", what["voice"])
            return ""
        if not self.mind:
            raise ValueError(self.problem or "APPOLO's memories aren't open yet.")
        if action == "copy":
            copied, known = self.mind.take_over(self.settings.facts(), now)
            return f"Copied {copied} from Kronos." + (f" {known} were here already." if known else "")
        self.mind.change(what, now)
        return ""

    def close(self):
        if self.mind:
            self.mind.store.db.close()
            self.mind = None

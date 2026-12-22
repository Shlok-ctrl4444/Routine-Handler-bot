"""Chat history in one local SQLite file."""
import time
from datetime import datetime
from pathlib import Path

from backend.memory import database
from backend.memory.database import transaction

RECENT = 400  # far more than the model is ever shown
BLOCK = 8  # prompt.py drops old messages in blocks this long, counted from the start of the chat


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = database.connect(path)
        try:
            database.prepare(self.db)
        except BaseException:
            self.db.close()
            raise

    def new_conversation(self) -> int:
        with transaction(self.db):
            return self.db.execute("INSERT INTO conversations (created) VALUES (?)", (time.time(),)).lastrowid

    def current_conversation(self) -> int:
        row = self.db.execute("SELECT max(id) AS id FROM conversations").fetchone()
        return row["id"] or self.new_conversation()

    def add(self, conversation: int, role: str, content: str, stopped: bool = False, source: str | None = None) -> dict:
        """source is who wrote an answer: the routine skill, the local model or the cloud model."""
        with transaction(self.db):
            row = self.db.execute(
                "INSERT INTO messages (conversation, role, content, stopped, created, source) VALUES (?, ?, ?, ?, ?, ?)",
                (conversation, role, content, stopped, time.time(), source)).lastrowid
        return {"id": row, "role": role, "content": content, "stopped": stopped, "source": source}

    def messages(self, conversation: int) -> list[dict]:
        return self._from(conversation, 0)

    def recent(self, conversation: int) -> list[dict]:
        """The end of the chat, enough for one answer."""
        count = self.db.execute("SELECT count(*) FROM messages WHERE conversation = ?", (conversation,)).fetchone()[0]
        return self._from(conversation, max(0, count - RECENT) // BLOCK * BLOCK)

    def _from(self, conversation: int, first: int) -> list[dict]:
        rows = self.db.execute("SELECT id, role, content, stopped, source FROM messages WHERE conversation = ? ORDER BY id LIMIT -1 OFFSET ?",
                               (conversation, first))
        return [{"id": id, "role": role, "content": content, "stopped": bool(stopped), "source": source}
                for id, role, content, stopped, source in rows]

    def look_after(self):
        database.look_after(self.db, datetime.now())

    def close(self):
        database.close(self.db)

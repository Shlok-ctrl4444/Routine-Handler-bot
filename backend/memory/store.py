"""Chat history in one local SQLite file."""
import sqlite3
import time
from pathlib import Path


class Store:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Only the server's event loop uses this, but it may run in a different thread from the one that made it.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (id INTEGER PRIMARY KEY, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                conversation INTEGER NOT NULL REFERENCES conversations(id),
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                stopped INTEGER NOT NULL DEFAULT 0,
                created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS messages_by_conversation ON messages(conversation, id);
        """)

    def new_conversation(self) -> int:
        with self.db:
            return self.db.execute("INSERT INTO conversations (created) VALUES (?)", (time.time(),)).lastrowid

    def current_conversation(self) -> int:
        row = self.db.execute("SELECT max(id) AS id FROM conversations").fetchone()
        return row["id"] or self.new_conversation()

    def add(self, conversation: int, role: str, content: str, stopped: bool = False) -> dict:
        with self.db:
            row = self.db.execute(
                "INSERT INTO messages (conversation, role, content, stopped, created) VALUES (?, ?, ?, ?, ?)",
                (conversation, role, content, stopped, time.time())).lastrowid
        return {"id": row, "role": role, "content": content, "stopped": stopped}

    def messages(self, conversation: int) -> list[dict]:
        rows = self.db.execute("SELECT id, role, content, stopped FROM messages WHERE conversation = ? ORDER BY id",
                               (conversation,))
        return [{**row, "stopped": bool(row["stopped"])} for row in map(dict, rows)]

    def close(self):
        self.db.close()

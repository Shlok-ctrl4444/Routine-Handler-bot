"""APPOLO's memories in one SQLite file. For the phone, and for a laptop without PostgreSQL."""
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from backend.memory import database

KINDS = {"{id}": "TEXT", "{bool}": "INTEGER", "{date}": "TEXT", "{stamp}": "TEXT", "{json}": "TEXT", "{serial}": "INTEGER PRIMARY KEY AUTOINCREMENT"}
WORDS = ["CREATE VIRTUAL TABLE memory_words USING fts5 (id UNINDEXED, content, tokenize = 'porter unicode61')",
         "CREATE TRIGGER words_added AFTER INSERT ON memories BEGIN INSERT INTO memory_words VALUES (new.id, new.content || ' ' || coalesce(new.reason, '')); END",
         "CREATE TRIGGER words_gone AFTER DELETE ON memories BEGIN DELETE FROM memory_words WHERE id = old.id; END",
         "CREATE TRIGGER words_changed AFTER UPDATE OF content, reason ON memories BEGIN "
         "UPDATE memory_words SET content = new.content || ' ' || coalesce(new.reason, '') WHERE id = old.id; END"]


def _plain(value):
    if isinstance(value, datetime):  # always UTC, so that text sorts by time
        return value.astimezone(timezone.utc).isoformat(timespec="microseconds")
    return value.isoformat() if isinstance(value, date) else value


class Sqlite:
    kind = "SQLite"

    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = database.connect(path)
        self.db.execute("PRAGMA foreign_keys = ON")

    def fill(self, step: str) -> list[str]:
        if step == "{words}":
            return WORDS
        for mark, name in KINDS.items():
            step = step.replace(mark, name)
        return [step]

    def run(self, sql: str, *values):
        with database.transaction(self.db):
            self.db.execute(sql, [_plain(v) for v in values])

    def all(self, sql: str, *values) -> list[dict]:
        if sql.startswith("INSERT"):
            with database.transaction(self.db):
                return [dict(r) for r in self.db.execute(sql, [_plain(v) for v in values]).fetchall()]
        return [dict(r) for r in self.db.execute(sql, [_plain(v) for v in values])]

    def transaction(self):
        return database.transaction(self.db)

    def matching(self, word: str) -> list[dict]:
        return self.all("SELECT id FROM memory_words WHERE memory_words MATCH ? LIMIT 400", '"' + word.replace('"', " ") + '"')

    def columns(self, table: str) -> list[dict]:
        return self.all("SELECT name FROM pragma_table_info(?)", table)

    def after_load(self):
        pass

    def close(self):
        try:
            database.close(self.db)
        except sqlite3.Error:
            pass

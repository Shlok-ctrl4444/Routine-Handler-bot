"""The saved data: upgrades keep every record, wrong values are refused, and backups can be restored."""
import sqlite3
from datetime import date, datetime

import pytest

from backend.memory import database
from backend.memory.store import RECENT, Store
from backend.skills.routine.data import Routine

NOW = datetime(2026, 12, 22, 18, 50)
OLD = """
    CREATE TABLE conversations (id INTEGER PRIMARY KEY, created REAL NOT NULL);
    CREATE TABLE messages (id INTEGER PRIMARY KEY, conversation INTEGER NOT NULL REFERENCES conversations(id),
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')), content TEXT NOT NULL, stopped INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
    CREATE INDEX messages_by_conversation ON messages(conversation, id);
    CREATE TABLE routine (id INTEGER PRIMARY KEY, activity TEXT NOT NULL, days TEXT NOT NULL, start TEXT NOT NULL, end TEXT, since TEXT NOT NULL,
        remind INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE habit_log (item INTEGER NOT NULL REFERENCES routine(id) ON DELETE CASCADE, day TEXT NOT NULL, PRIMARY KEY (item, day));
    CREATE TABLE tasks (id INTEGER PRIMARY KEY, text TEXT NOT NULL, day TEXT, time TEXT, remind INTEGER NOT NULL DEFAULT 0, done TEXT);
    CREATE TABLE facts (id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE);
    CREATE TABLE announced (key TEXT PRIMARY KEY, at TEXT NOT NULL);
    CREATE TABLE events (key TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, all_day INTEGER NOT NULL, busy INTEGER NOT NULL);
    CREATE TABLE settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    INSERT INTO conversations VALUES (3, 1.5);
    INSERT INTO messages VALUES (7, 3, 'user', 'hello', 0, 2.5), (9, 3, 'assistant', 'hi', 1, 3.5);
    INSERT INTO routine VALUES (4, 'Gym', '024', '19:00', '20:00', '2026-12-01', 1), (6, 'Read', '0123456', '22:00', NULL, '2026-12-02', 0);
    INSERT INTO habit_log VALUES (4, '2026-12-21'), (6, '2026-12-21');
    INSERT INTO tasks VALUES (2, 'buy milk', NULL, NULL, 0, NULL), (5, 'call', '2026-12-23', '09:00', 1, '2026-12-22T10:00:00');
    INSERT INTO facts VALUES (1, 'likes tea');
    INSERT INTO announced VALUES ('task:5', '2026-12-22T09:00:00.123');
    INSERT INTO events VALUES ('e1', 'Trip', '2026-12-24', '2026-12-26', 1, 0);
    INSERT INTO settings VALUES ('name', 'Sam');
"""


def everything(db) -> dict:
    """Every record, by the columns that version 0 had."""
    columns = {"messages": "id, conversation, role, content, stopped, created", "facts": "id, text", "tasks": "id, text, day, time, remind, done"}
    return {t: sorted(map(repr, map(tuple, db.execute(f"SELECT {columns.get(t, '*')} FROM {t}")))) for t in database.TABLES}


@pytest.fixture
def old(tmp_path):
    db = sqlite3.connect(tmp_path / "a.db")
    db.executescript(OLD)
    yield db
    db.close()


def test_an_upgrade_keeps_every_record_and_a_backup(old, tmp_path):
    before = everything(old)
    old.close()
    for _ in range(2):  # opening again changes nothing
        store = Store(tmp_path / "a.db")
        assert everything(store.db) == before and database.version(store.db) == database.VERSION and database.problems(store.db) == []
        store.close()
    with sqlite3.connect(tmp_path / f"backups/a-before-version-{database.VERSION}.db") as copy:
        assert everything(copy) == before and database.version(copy) == 0
    copy.close()


def test_a_record_that_breaks_a_rule_is_kept_and_reported(old, tmp_path):
    old.execute("INSERT INTO tasks VALUES (8, 'odd', '2026-02-30', NULL, 0, NULL)")
    old.commit()
    before = everything(old)
    old.close()
    store = Store(tmp_path / "a.db")
    assert everything(store.db) == before
    assert database.problems(store.db) == ["tasks record 8: CHECK constraint failed"]
    assert len(Routine(store.db).tasks()) == 2
    store.close()


def test_a_failed_upgrade_changes_nothing(old, monkeypatch):
    before = everything(old)
    monkeypatch.setitem(database.INDEXES, "broken", "no_such_table(x)")
    with pytest.raises(sqlite3.OperationalError):
        database.prepare(old)
    assert everything(old) == before and database.version(old) == 0


def test_a_file_from_a_newer_version_is_left_alone(old, tmp_path):
    old.execute("PRAGMA user_version = 99")
    with pytest.raises(RuntimeError, match="newer version"):
        Store(tmp_path / "a.db")


@pytest.mark.parametrize("sql", [
    "INSERT INTO routine (activity, days, start, since) VALUES ('Gym', '7', '19:00', '2026-12-01')",
    "INSERT INTO routine (activity, days, start, since) VALUES ('Gym', '0', '24:10', '2026-12-01')",
    "INSERT INTO routine (activity, days, start, since) VALUES (' ', '0', '19:00', '2026-12-01')",
    "INSERT INTO tasks (text, day) VALUES ('x', '2026-02-30')",
    "INSERT INTO tasks (text, time) VALUES ('x', '9:00')",
    "INSERT INTO tasks (text, done) VALUES ('x', 'yes')",
    "INSERT INTO habit_log VALUES (99, '2026-12-22')",
    "INSERT INTO messages (conversation, role, content, created) VALUES (99, 'user', 'x', 1)"])
def test_wrong_values_are_refused(tmp_path, sql):
    store = Store(tmp_path / "a.db")
    with pytest.raises(sqlite3.IntegrityError):
        store.db.execute(sql)
    store.db.rollback()
    store.close()


def test_grouped_changes_are_saved_together_or_not_at_all(tmp_path):
    store = Store(tmp_path / "a.db")
    data, chat = Routine(store.db), store.current_conversation()
    with pytest.raises(ZeroDivisionError):
        with database.transaction(store.db):
            assert data.claim("k", NOW)
            store.add(chat, "assistant", "Reminder")
            1 / 0
    assert not data.announced("k") and store.messages(chat) == []
    store.close()


def test_daily_backups_rotate_and_restore(tmp_path):
    store = Store(tmp_path / "a.db")
    data = Routine(store.db)
    data.add_fact("first")
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups/a-my-own-copy.db").write_bytes(b"keep me")
    for day in range(1, 11):
        database.look_after(store.db, datetime(2026, 12, day))
    names = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert names == [f"a-2026-12-{d:02}.db" for d in range(4, 11)] + ["a-my-own-copy.db"]
    data.add_fact("second")
    store.close()
    database.restore(tmp_path / "a.db", tmp_path / "backups/a-2026-12-10.db")
    store = Store(tmp_path / "a.db")
    assert [f["text"] for f in Routine(store.db).facts()] == ["first"]
    store.close()
    saved = next((tmp_path / "backups").glob("a-before-restore-*.db"))
    with pytest.raises(ValueError):
        (tmp_path / "other.db").write_bytes(b"")
        database.restore(tmp_path / "a.db", tmp_path / "other.db")
    database.restore(tmp_path / "a.db", saved)
    store = Store(tmp_path / "a.db")
    assert [f["text"] for f in Routine(store.db).facts()] == ["first", "second"]
    store.close()


def test_recent_messages_are_the_end_of_the_chat(tmp_path):
    store = Store(tmp_path / "a.db")
    chat = store.current_conversation()
    with database.transaction(store.db):
        for n in range(RECENT + 21):
            store.add(chat, "user", str(n))
    whole, recent = store.messages(chat), store.recent(chat)
    assert recent == whole[16:] and store.recent(chat + 1) == []
    store.close()


def test_events_starting(tmp_path):
    store = Store(tmp_path / "a.db")
    data = Routine(store.db)
    data.replace_events([{"key": k, "title": k, "start": s, "end": s, "all_day": a, "busy": 1} for k, s, a in (
        ("early", "2026-12-22T18:34", 0), ("just", "2026-12-22T18:35", 0), ("soon", "2026-12-22T19:00", 0),
        ("later", "2026-12-22T19:01", 0), ("day", "2026-12-22", 1))])
    assert [e["key"] for e in data.events_starting(NOW.replace(minute=35), NOW.replace(hour=19, minute=0))] == ["just", "soon"]
    store.close()

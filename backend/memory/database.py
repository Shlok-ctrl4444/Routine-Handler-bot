"""The app's one SQLite file: its tables, settings, upgrades, checks and backups.

    .venv\\Scripts\\python -m backend.memory.database check
    .venv\\Scripts\\python -m backend.memory.database backup
    .venv\\Scripts\\python -m backend.memory.database restore data\\backups\\<file>    (close the assistant first)
"""
import logging
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

VERSION = 3
KEEP_BACKUPS = 7
CLOCK = "({0} GLOB '[0-2][0-9]:[0-5][0-9]' AND {0} < '24:00')"

# The columns keep their order, so an older copy of the app can still open the file.
TABLES = {
    "conversations": "(id INTEGER PRIMARY KEY, created REAL NOT NULL)",
    "messages": """(
        id INTEGER PRIMARY KEY,
        conversation INTEGER NOT NULL REFERENCES conversations(id),
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
        content TEXT NOT NULL,
        stopped INTEGER NOT NULL DEFAULT 0 CHECK (stopped IN (0, 1)),
        created REAL NOT NULL,
        source TEXT CHECK (source IN ('routine', 'local', 'cloud')))""",
    "routine": f"""(
        id INTEGER PRIMARY KEY,
        activity TEXT NOT NULL CHECK (trim(activity) <> ''),
        days TEXT NOT NULL CHECK (length(days) BETWEEN 1 AND 7 AND days NOT GLOB '*[^0-6]*'),
        start TEXT NOT NULL CHECK {CLOCK.format('start')},
        end TEXT CHECK (end IS NULL OR {CLOCK.format('end')}),
        since TEXT NOT NULL CHECK (since IS date(since)),
        remind INTEGER NOT NULL DEFAULT 0 CHECK (remind IN (0, 1)))""",
    "habit_log": """(
        item INTEGER NOT NULL REFERENCES routine(id) ON DELETE CASCADE,
        day TEXT NOT NULL CHECK (day IS date(day)),
        PRIMARY KEY (item, day)) WITHOUT ROWID""",
    "tasks": f"""(
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL CHECK (trim(text) <> ''),
        day TEXT CHECK (day IS date(day)),
        time TEXT CHECK (time IS NULL OR {CLOCK.format('time')}),
        remind INTEGER NOT NULL DEFAULT 0 CHECK (remind IN (0, 1)),
        done TEXT CHECK (done IS strftime('%Y-%m-%dT%H:%M:%S', done)),
        end TEXT CHECK (end IS NULL OR {CLOCK.format('end')}))""",
    "facts": """(
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL UNIQUE CHECK (trim(text) <> ''),
        noticed TEXT CHECK (noticed IS date(noticed)),
        day TEXT CHECK (day IS date(day)))""",
    "announced": "(key TEXT PRIMARY KEY NOT NULL, at TEXT NOT NULL) WITHOUT ROWID",
    "events": """(
        key TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
        all_day INTEGER NOT NULL CHECK (all_day IN (0, 1)), busy INTEGER NOT NULL CHECK (busy IN (0, 1)))""",
    "settings": "(name TEXT PRIMARY KEY, value TEXT NOT NULL)",
}
# Columns that older files don't have yet: "remind" came in phase 3, "end" with version 3, the others with version 2.
NEW_COLUMNS = {"routine": {"remind": "INTEGER NOT NULL DEFAULT 0"}, "messages": {"source": "TEXT"}, "facts": {"noticed": "TEXT", "day": "TEXT"},
               "tasks": {"end": "TEXT"}}
INDEXES = {
    "messages_by_conversation": "messages(conversation, id)",
    "habits_by_day": "habit_log(day)",
    "open_tasks": "tasks(day, time) WHERE done IS NULL",
    "events_by_start": "events(start)",
}


def connect(path: Path | str) -> sqlite3.Connection:
    # Only the server's event loop uses this, but it may run in a different thread from the one that made it.
    db = sqlite3.connect(path, timeout=5, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode = WAL")  # reading and saving don't block each other, and saving is faster
    db.execute("PRAGMA synchronous = FULL")  # when the app says "Saved", it survives a power cut
    return db


@contextmanager
def transaction(db: sqlite3.Connection):
    """Everything inside is saved together or not at all. One inside another joins it."""
    if db.in_transaction:
        yield
        return
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        db.rollback()
        raise
    db.commit()


def version(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def file_of(db: sqlite3.Connection) -> Path | None:
    name = db.execute("PRAGMA database_list").fetchone()[2]
    return Path(name) if name else None


def prepare(db: sqlite3.Connection):
    """Creates the tables, or upgrades an older file after backing it up. Safe to call again."""
    if version(db) < VERSION:
        db.execute("PRAGMA foreign_keys = OFF")  # or replacing a table would delete what points to it
        if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'").fetchone() and file_of(db):
            back_up(db, f"before-version-{VERSION}")
        with transaction(db):
            if version(db) < VERSION:  # another copy of the app may have just done it
                _upgrade(db)
                db.execute(f"PRAGMA user_version = {VERSION}")
    elif version(db) > VERSION:
        raise RuntimeError("Your saved data comes from a newer version of the assistant. Please update the assistant.")
    db.execute("PRAGMA foreign_keys = ON")


def _upgrade(db: sqlite3.Connection):
    existing = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table, columns in TABLES.items():
        if table not in existing:
            db.execute(f"CREATE TABLE {table} {columns}")
            continue
        for name, kind in NEW_COLUMNS.get(table, {}).items():
            if name not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
        names = ", ".join(row[1] for row in db.execute(f"PRAGMA table_info({table})"))
        db.execute("SAVEPOINT one_table")
        try:
            db.execute(f"CREATE TABLE new_{table} {columns}")
            db.execute(f"INSERT INTO new_{table} ({names}) SELECT {names} FROM {table}")
            before, after = (db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in (table, f"new_{table}"))
            if before != after:
                raise sqlite3.IntegrityError(f"{before} rows became {after}")
            db.execute(f"DROP TABLE {table}")
            db.execute(f"ALTER TABLE new_{table} RENAME TO {table}")
        except sqlite3.IntegrityError as error:
            # Never drop or change a saved record: the table stays as it was, and "check" lists the rows to look at.
            db.execute("ROLLBACK TO one_table")
            logging.warning("The %s table holds a record that breaks a rule (%s), so it was left as it was.", table, error)
        db.execute("RELEASE one_table")
    for name, where in INDEXES.items():
        db.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {where}")


def problems(db: sqlite3.Connection) -> list[str]:
    """Damage, broken links and records that break a rule. Names rows by number, never by content."""
    found = [row[0] for row in db.execute("PRAGMA integrity_check") if row[0] != "ok"]
    found += [f"{row[0]} row {row[1]} points to a missing {row[2]} row" for row in db.execute("PRAGMA foreign_key_check")]
    scratch = sqlite3.connect(":memory:")
    for table, columns in TABLES.items():
        scratch.execute(f"CREATE TABLE {table} {columns}")
        names = [row[1] for row in db.execute(f"PRAGMA table_info({table})")]
        if not names:
            found.append(f"the {table} table is missing")
            continue
        insert = f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' * len(names))})"
        for number, row in enumerate(db.execute(f"SELECT {', '.join(names)} FROM {table}"), 1):
            try:
                scratch.execute(insert, tuple(row))
            except sqlite3.IntegrityError as error:
                found.append(f"{table} record {row[0] if names[0] == 'id' else number}: {str(error).split(':')[0]}")
    scratch.close()
    return found


def back_up(db: sqlite3.Connection, name: str) -> Path:
    """Copies the file safely, even while it is in use. A half-written copy never gets the final name."""
    folder = file_of(db).parent / "backups"
    folder.mkdir(exist_ok=True)
    target, part = folder / f"{file_of(db).stem}-{name}.db", folder / f"{file_of(db).stem}-{name}.part"
    part.unlink(missing_ok=True)
    copy = sqlite3.connect(part)
    try:
        db.backup(copy)
        copy.execute("PRAGMA journal_mode = DELETE")  # one file, nothing beside it
    finally:
        copy.close()
    os.replace(part, target)
    return target


def look_after(db: sqlite3.Connection, now: datetime):
    """Once a day at start-up: checks the file, backs it up, and keeps the newest backups."""
    path = file_of(db)
    if not path or (path.parent / "backups" / f"{path.stem}-{now:%Y-%m-%d}.db").exists():
        return
    try:
        if (state := db.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
            logging.error("The saved data is damaged (%s). Earlier backups are in %s.", state, path.parent / "backups")
            return  # so a damaged copy never replaces a good one
        back_up(db, f"{now:%Y-%m-%d}")
        daily = sorted((path.parent / "backups").glob(f"{path.stem}-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].db"))
        for old in daily[:-KEEP_BACKUPS]:
            old.unlink()
    except (OSError, sqlite3.Error):
        logging.exception("The daily backup failed")  # the assistant still starts


def close(db: sqlite3.Connection):
    try:
        db.execute("PRAGMA optimize")  # refreshes the planner's statistics, only when needed
    except sqlite3.Error:
        pass  # never keeps the app from closing
    db.close()


def restore(path: Path, backup: Path):
    """Puts a backup in place of the current data, which is itself backed up first."""
    source = sqlite3.connect(f"{backup.resolve().as_uri()}?mode=ro", uri=True)
    try:
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or not source.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'messages'").fetchone():
            raise ValueError("That file is not a good backup of the assistant.")
        db = connect(path)
        try:
            back_up(db, f"before-restore-{datetime.now():%Y-%m-%d-%H%M%S-%f}")
            source.backup(db)
        finally:
            db.close()
    finally:
        source.close()


def main(arguments: list[str]):
    path = Path(os.environ.get("ASSISTANT_DB", Path(__file__).resolve().parents[2] / "data/assistant.db"))
    if not path.exists():
        sys.exit(f"No saved data at {path}")
    if arguments[:1] == ["restore"] and len(arguments) == 2:
        restore(path, Path(arguments[1]))
        print("Restored. The data from before is in the backups folder too.")
    elif arguments == ["backup"]:
        db = connect(path)
        print("Saved", back_up(db, f"{datetime.now():%Y-%m-%d-%H%M%S-%f}"))
        db.close()
    elif arguments == ["check"]:
        db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        found = problems(db)
        pages, free = (db.execute(f"PRAGMA {name}").fetchone()[0] for name in ("page_count", "freelist_count"))
        print(f"Version {version(db)}, {pages * 4} KB, {free * 4} KB of it empty. " + ("No problems found." if not found else f"{len(found)} to look at:"))
        print("\n".join(found))
        db.close()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

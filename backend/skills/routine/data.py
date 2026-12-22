"""The user's routine, tasks, habit log and saved facts, in the app's SQLite file."""
import re
import sqlite3
from datetime import date, datetime, timedelta

MAX_ITEMS = 60
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Routine:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript("""
            CREATE TABLE IF NOT EXISTS routine (
                id INTEGER PRIMARY KEY, activity TEXT NOT NULL, days TEXT NOT NULL,
                start TEXT NOT NULL, end TEXT, since TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS habit_log (
                item INTEGER NOT NULL REFERENCES routine(id) ON DELETE CASCADE, day TEXT NOT NULL, PRIMARY KEY (item, day));
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY, text TEXT NOT NULL, day TEXT, time TEXT,
                remind INTEGER NOT NULL DEFAULT 0, done TEXT);
            CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY, text TEXT NOT NULL UNIQUE);
            CREATE TABLE IF NOT EXISTS announced (key TEXT PRIMARY KEY, at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
                key TEXT PRIMARY KEY, title TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL,
                all_day INTEGER NOT NULL, busy INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)
        if "remind" not in {row["name"] for row in db.execute("PRAGMA table_info(routine)")}:
            db.execute("ALTER TABLE routine ADD COLUMN remind INTEGER NOT NULL DEFAULT 0")  # files from phase 3

    def _all(self, sql: str, *values) -> list[dict]:
        return [dict(row) for row in self.db.execute(sql, values)]

    def _write(self, sql: str, *values) -> int:
        with self.db:
            return self.db.execute(sql, values).lastrowid

    # Routine
    def items(self) -> list[dict]:
        return self._all("SELECT id, activity, days, start, end, remind, since FROM routine ORDER BY start, id")

    def on(self, day: date) -> list[dict]:
        done = {row["item"] for row in self._all("SELECT item FROM habit_log WHERE day = ?", day.isoformat())}
        return [{**i, "done": i["id"] in done} for i in self.items() if str(day.weekday()) in i["days"]]

    def replace(self, items: list[dict], today: date):
        """Saves the whole table. Items keep their history while their id stays in it."""
        items = [clean(i) for i in items]
        if len(items) > MAX_ITEMS:
            raise ValueError(f"Please keep the routine under {MAX_ITEMS} activities.")
        kept = {i["id"] for i in self.items()}
        with self.db:
            for gone in kept - {i["id"] for i in items}:
                self.db.execute("DELETE FROM habit_log WHERE item = ?", (gone,))
                self.db.execute("DELETE FROM routine WHERE id = ?", (gone,))
            for i in items:
                values = (i["activity"], i["days"], i["start"], i["end"], i["remind"])
                if i["id"] in kept:
                    kept.discard(i["id"])  # a repeated id becomes a new item
                    self.db.execute("UPDATE routine SET activity = ?, days = ?, start = ?, end = ?, remind = ? WHERE id = ?",
                                    (*values, i["id"]))
                else:
                    self.db.execute("INSERT INTO routine (activity, days, start, end, remind, since) VALUES (?, ?, ?, ?, ?, ?)",
                                    (*values, today.isoformat()))

    def mark(self, item: int, day: date, done: bool = True):
        if done:
            self._write("INSERT OR IGNORE INTO habit_log SELECT id, ? FROM routine WHERE id = ?", day.isoformat(), item)
        else:
            self._write("DELETE FROM habit_log WHERE item = ? AND day = ?", item, day.isoformat())

    def habits(self, now: datetime, days: int) -> list[dict]:
        """For each activity: how often it was done, out of the times it has come up."""
        result = []
        for i in self.items():
            due = 0
            for back in range(days):
                day = now.date() - timedelta(back)
                started = back > 0 or i["start"] <= now.strftime("%H:%M")
                due += str(day.weekday()) in i["days"] and day.isoformat() >= i["since"] and started
            first = (now.date() - timedelta(days - 1)).isoformat()
            done = self._all("SELECT count(*) AS n FROM habit_log WHERE item = ? AND day >= ?", i["id"], first)[0]["n"]
            if due or done:
                result.append({"activity": i["activity"], "done": done, "due": max(due, done)})
        return result

    # Tasks and reminders
    def tasks(self) -> list[dict]:
        return self._all("SELECT * FROM tasks WHERE done IS NULL ORDER BY day IS NULL, day, time IS NULL, time, id")

    def add_task(self, text: str, day: date | None = None, time: str | None = None, remind: bool = False) -> int:
        return self._write("INSERT INTO tasks (text, day, time, remind) VALUES (?, ?, ?, ?)", short(text),
                           day and day.isoformat(), time, remind)

    def finish_task(self, task: int, now: datetime):
        self._write("UPDATE tasks SET done = ? WHERE id = ?", now.isoformat(timespec="seconds"), task)

    def finished_tasks(self, since: date) -> list[dict]:
        return self._all("SELECT * FROM tasks WHERE done >= ? ORDER BY done", since.isoformat())

    def delete_task(self, task: int):
        self._write("DELETE FROM tasks WHERE id = ?", task)

    # Reminders already given, and the user's choices
    def announced(self, key: str) -> bool:
        return bool(self._all("SELECT 1 FROM announced WHERE key = ?", key))

    def claim(self, key: str, now: datetime) -> bool:
        """True for the first caller only, even when two copies of the app share the file."""
        with self.db:
            return self.db.execute("INSERT OR IGNORE INTO announced VALUES (?, ?)", (key, now.isoformat())).rowcount == 1

    def settings(self) -> dict:
        """The user's name and briefing times. Empty means not set."""
        return {name: self.get(name) for name in ("name", "morning", "evening")}

    def get(self, name: str) -> str:
        rows = self._all("SELECT value FROM settings WHERE name = ?", name)
        return rows[0]["value"] if rows else ""

    def put(self, name: str, value: str):
        self._write("INSERT INTO settings VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value", name, value)

    def set(self, name: str, value: str):
        value = re.sub(r"\s+", " ", str(value or "")).strip()[:40]
        if name not in ("name", "morning", "evening"):
            raise ValueError("Unknown setting.")
        if name != "name" and value and not CLOCK.fullmatch(value):
            raise ValueError("Check the briefing time.")
        self.put(name, value)

    # Events copied from Google Calendar
    def events(self) -> list[dict]:
        return self._all("SELECT * FROM events ORDER BY start, title")

    def replace_events(self, events: list[dict]):
        with self.db:
            self.db.execute("DELETE FROM events")
            self.db.executemany("INSERT INTO events VALUES (:key, :title, :start, :end, :all_day, :busy)", events)

    def agenda(self, day: date) -> list[dict]:
        """The routine and the calendar together for one day, by start time. All-day events have no start."""
        rows, iso = self.on(day), day.isoformat()
        for e in self._all("SELECT * FROM events WHERE start < ? AND (end > ? OR start >= ?) ORDER BY start",
                           (day + timedelta(1)).isoformat(), iso, iso):
            if e["all_day"]:
                rows.append({"event": e, "activity": e["title"], "start": "", "end": None, "done": False})
            elif e["start"][:10] == iso:
                rows.append({"event": e, "activity": e["title"], "start": e["start"][11:],
                             "end": e["end"][11:] if e["end"] > e["start"] else None, "done": False})
        return sorted(rows, key=lambda r: r["start"])

    # Facts
    def facts(self) -> list[dict]:
        return self._all("SELECT id, text FROM facts ORDER BY id")

    def add_fact(self, text: str):
        self._write("INSERT OR IGNORE INTO facts (text) VALUES (?)", short(text))

    def delete_fact(self, fact: int):
        self._write("DELETE FROM facts WHERE id = ?", fact)


def short(text) -> str:
    text = re.sub(r"\s+", " ", str(text)).strip()[:200]
    if not text:
        raise ValueError("Please enter some text.")
    return text


def clean(item: dict) -> dict:
    """Checks one row of the routine table, which may come from the page or the model."""
    activity = short(item.get("activity") or "")
    days = "".join(sorted(set(re.findall("[0-6]", str(item.get("days", ""))))))
    start, end = item.get("start"), item.get("end") or None
    if not days:
        raise ValueError(f"Pick at least one day for {activity}.")
    for value in (start, end):
        if value is not None and not CLOCK.fullmatch(str(value)):
            raise ValueError(f"Check the time for {activity}.")
    if start is None:
        raise ValueError(f"Add a start time for {activity}.")
    return {"id": item.get("id"), "activity": activity, "days": days, "start": start,
            "end": None if end == start else end, "remind": int(bool(item.get("remind")))}

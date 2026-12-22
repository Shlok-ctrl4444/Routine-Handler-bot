"""Times the app's own database code on a made-up history. No real data is used.

    .venv\\Scripts\\python -m benchmarks.database [years] [results.json]
"""
import json
import random
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from backend.memory.store import Store
from backend.skills.routine import reminders
from backend.skills.routine.data import Routine

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 18, 50)


def fill(db: sqlite3.Connection, years: float):
    """About 40 messages, 8 ticked activities, 3 finished tasks and 12 announcements a day."""
    random.seed(1)
    days = max(1, round(365 * years))
    first = NOW.date() - timedelta(days)
    with db:
        db.executemany("INSERT INTO routine (id, activity, days, start, end, since, remind) VALUES (?, ?, ?, ?, ?, ?, 1)",
                       [(n, f"Activity {n}", "0123456", f"{6 + n:02}:00", f"{6 + n:02}:30", first.isoformat()) for n in range(1, 13)])
        chats = max(1, days // 30)
        db.executemany("INSERT INTO conversations (id, created) VALUES (?, ?)", [(n, n * 2592000.0) for n in range(1, chats + 1)])
        for back in range(days):
            day = first + timedelta(back)
            chat = min(chats, back // 30 + 1)
            db.executemany("INSERT INTO messages (conversation, role, content, created) VALUES (?, ?, ?, ?)",
                           [(chat, "user" if n % 2 == 0 else "assistant", "a message of the usual length, more or less " * 2, back * 86400.0 + n)
                            for n in range(40)])
            db.executemany("INSERT INTO habit_log VALUES (?, ?)", [(n, day.isoformat()) for n in random.sample(range(1, 13), 8)])
            db.executemany("INSERT INTO tasks (text, day, time, remind, done) VALUES (?, ?, '09:00', 1, ?)",
                           [(f"task {back} {n}", day.isoformat(), f"{day}T10:00:00") for n in range(3)])
            db.executemany("INSERT INTO announced VALUES (?, ?)", [(f"item:{n}:{day}T0{n % 10}:{n:02}:00", f"{day}T09:00:00") for n in range(12)])
        db.executemany("INSERT INTO tasks (text, day, time, remind) VALUES (?, ?, '09:00', 1)",
                       [(f"open {n}", (NOW.date() + timedelta(n + 1)).isoformat()) for n in range(15)])
        db.executemany("INSERT INTO events VALUES (?, ?, ?, ?, 0, 1)", [(f"e{n}", f"Event {n}", *(
            (NOW + timedelta(hours=14 * n - 24 + h)).isoformat(timespec="minutes") for h in (0, 1))) for n in range(300)])
        db.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", [("name", "Sam"), ("morning", "08:00"), ("evening", "21:00"), ("calendar_remind", "10")])


def timed(action, runs: int) -> dict:
    took = []
    for n in range(runs):
        began = time.perf_counter()
        action(n)
        took.append((time.perf_counter() - began) * 1000)
    took.sort()
    return {"median_ms": round(statistics.median(took), 3), "p95_ms": round(took[int(len(took) * 0.95)], 3)}


def measure(years: float) -> dict:
    with tempfile.TemporaryDirectory(dir=ROOT / "data", ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "bench.db"
        store = Store(path)
        data = Routine(store.db)
        fill(store.db, years)
        store.db.execute("ANALYZE")
        chat, today = store.current_conversation(), NOW.date()
        events, late = data.events(), NOW.replace(hour=21, minute=30)
        data.claim(f"evening:{NOW.replace(hour=21, minute=0).isoformat()}", NOW)
        reads = {
            "reminder check, every 2 s": lambda n: reminders.due(data, NOW),
            "check after evening briefing": lambda n: reminders.due(data, late),
            "history for one answer": lambda n: getattr(store, "recent", store.messages)(chat),
            "whole chat for the page": lambda n: store.messages(chat),
            "one day's routine": lambda n: data.on(today),
            "one day with calendar": lambda n: data.agenda(today),
            "open tasks": lambda n: data.tasks(),
            "tasks finished this week": lambda n: data.finished_tasks(today - timedelta(6)),
            "habits of the week": lambda n: data.habits(NOW, 7),
        }
        writes = {
            "save a message": lambda n: store.add(chat, "user", "hello there"),
            "save a reminder": lambda n: data.add_task(f"new {n}", today, "20:00", True),
            "tick an activity": lambda n: data.mark(1 + n % 12, today + timedelta(1 + n)),
            "refresh 300 events": lambda n: data.replace_events(events),
        }
        result = {name: timed(action, 60) for name, action in reads.items()} | {name: timed(action, 40) for name, action in writes.items()}
        counted = []
        store.db.set_trace_callback(counted.append)
        reminders.due(data, NOW)
        store.db.set_trace_callback(None)
        plans = {sql: [row[3] for row in store.db.execute("EXPLAIN QUERY PLAN " + sql)] for sql in dict.fromkeys(counted)}
        size = lambda: store.db.execute("PRAGMA page_count").fetchone()[0] * 4096
        store.db.execute("VACUUM")
        full = size()
        for (name,) in store.db.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL").fetchall():
            store.db.execute(f"DROP INDEX {name}")
        store.db.execute("VACUUM")
        out = {"years": years, "file_kb": full // 1024, "added_indexes_kb": (full - size()) // 1024,
               "statements_per_check": len(counted), "times": result, "check_plans": plans}
        store.db.close()
        return out


if __name__ == "__main__":
    years = [float(sys.argv[1])] if len(sys.argv) > 1 else [0.1, 5]
    results = [measure(y) for y in years]
    for r in results:
        print(f"\n{r['years']} years: {r['file_kb']} KB, of which added indexes {r['added_indexes_kb']} KB, {r['statements_per_check']} statements per check")
        for name, t in r["times"].items():
            print(f"  {name:28} {t['median_ms']:9.3f} ms   95%: {t['p95_ms']:9.3f} ms")
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(results[0], indent=1), encoding="utf-8")
    else:
        for sql, plan in results[-1]["check_plans"].items():
            print(plan, "|", " ".join(sql.split())[:110])

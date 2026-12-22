import asyncio
import sqlite3
from datetime import datetime, timedelta

import pytest

from backend.chat import check_reminders
from backend.memory.store import Store
from backend.skills.routine.data import Routine
from backend.tests.test_chat import PAGE, FakeVoice, client, everything_until_idle, until
from backend.tests.test_routine import Scripted, ask, skill  # noqa: F401 (skill is a fixture)

DAY = datetime(2026, 12, 22)  # a Tuesday


def item(activity, start, days="0123456", remind=1, end=None):
    return {"id": None, "activity": activity, "days": days, "start": start, "end": end, "remind": remind}


class Page:
    """Stands in for an open page and records what it was told."""
    last_used, busy, conversation = 0, False, 1
    def __init__(self): self.said, self.store = [], self
    def add(self, conversation, role, text, source): return {"content": text}
    async def announce(self, message): self.said.append((self.now, message["content"]))


def run(skill, page, start, end, step=2, closed=(), busy=()):
    """Checks every 2 seconds, like the app, with the page closed or busy during the given spans."""
    async def day():
        now = start
        while now < end:
            page.now, page.busy = now, any(a <= now < b for a, b in busy)
            await check_reminders(skill, set() if any(a <= now < b for a, b in closed) else {page}, now)
            now += timedelta(seconds=step)
    asyncio.run(day())


def at(clock, day=0):
    return DAY + timedelta(day, hours=int(clock[:2]), minutes=int(clock[3:]))


def test_a_full_day_arrives_on_time_once_and_completely(skill):
    skill.data.replace([item("Wake up", "07:00"), item("Study", "09:00", end="12:00"), item("Lunch", "13:00", remind=0),
                        item("Gym", "18:00", days="1"), item("Piano", "18:30", days="0"), item("Sleep", "23:59")], DAY.date())
    skill.data.set("morning", "07:30"), skill.data.set("evening", "21:00"), skill.data.set("name", "Sam")
    skill.data.add_task("call home", DAY.date(), "19:00", True)
    skill.data.add_task("pay rent", DAY.date() + timedelta(1), "00:01", True)
    skill.data.add_task("buy milk", DAY.date())
    page = Page()
    run(skill, page, DAY, at("00:10", 1), closed=[(at("08:59"), at("09:05"))], busy=[(at("18:00"), at("18:00") + timedelta(seconds=30))], step=10)
    said = [(f"{when:%d %H:%M}", text.split(".")[0]) for when, text in page.said]
    assert said == [("22 07:00", "It's 7 AM, time for wake up"), ("22 07:30", "Good morning, Sam"),
                    ("22 09:05", "Study was planned for 9 AM"), ("22 18:00", "It's 6 PM, time for gym"),
                    ("22 19:00", "Reminder: call home"), ("22 21:00", "Evening check-in, Sam"),
                    ("22 23:59", "It's 11:59 PM, time for sleep"), ("23 00:01", "Reminder: pay rent")]


def test_nothing_repeats_after_a_restart_and_missed_reminders_come_late(tmp_path, skill):
    def open_app():
        db = sqlite3.connect(tmp_path / "a.db")
        db.row_factory = sqlite3.Row
        return type(skill)(Routine(db), Scripted())
    first, page = open_app(), Page()
    first.data.replace([item("Gym", "18:00")], DAY.date())
    first.data.add_task("call home", DAY.date(), "18:01", True)
    first.data.add_task("water plants", DAY.date(), "20:00", True)
    run(first, page, at("17:59"), at("18:03"))
    run(open_app(), page, at("18:03"), at("18:10"))
    assert len(page.said) == 2
    run(open_app(), page, at("09:00", 1), at("09:05", 1))
    assert [t for _, t in page.said[2:]] == ["You had a reminder at 8 PM yesterday: water plants."]


def test_done_activities_and_times_already_past_stay_quiet(skill):
    skill.data.replace([item("Gym", "18:00"), item("Walk", "18:05")], DAY.date())
    skill.data.mark(skill.data.items()[0]["id"], DAY.date())
    page = Page()
    run(skill, page, at("17:59"), at("18:04"))
    assert page.said == []
    skill.change({"action": "save", "items": [*skill.data.items(), item("Dinner", "18:00")]}, at("18:04"))
    skill.change({"action": "settings", "morning": "", "evening": "18:01"}, at("18:04"))
    run(skill, page, at("18:04"), at("18:30"))
    assert [t for _, t in page.said] == ["It's 6:05 PM, time for walk."]


def test_saving_does_not_swallow_a_reminder_that_was_already_due(skill):
    skill.data.replace([item("Gym", "18:00")], DAY.date())
    skill.change({"action": "save", "items": skill.data.items()}, at("18:00"))
    page = Page()
    run(skill, page, at("18:00"), at("18:01"))
    assert len(page.said) == 1


def test_briefings_say_what_matters(skill):
    skill.data.replace([item("Study", "09:00"), item("Gym", "18:00"), item("Reading", "22:00")], DAY.date())
    skill.data.set("morning", "08:00"), skill.data.set("evening", "21:00")
    skill.data.add_task("buy milk")
    page = Page()
    run(skill, page, at("08:00"), at("08:01"))
    assert page.said[-1][1] == ("Good morning. It's Tuesday 22 December. Ahead today: study at 9 AM, gym at 6 PM and reading at 10 PM. "
                                "Open task: buy milk.")
    skill.data.mark(skill.data.items()[0]["id"], DAY.date())
    run(skill, page, at("21:00"), at("21:01"))
    assert page.said[-1][1] == ("Evening check-in. You ticked off 1 of 2 activities so far today. Not ticked: gym. "
                                "Tell me which ones you did. Tomorrow starts with study at 9 AM.")


def test_reminders_by_chat(skill):
    skill.data.replace([item("Gym", "19:00", remind=0), item("Study", "09:00", remind=0), item("Walk", "10:00", remind=0)], DAY.date())
    now = at("15:20")
    assert "with a reminder. Shall I" in ask(skill, "remind me to take my pills every day at 8 pm", "remind take my pills | every day at 8 pm", now=now)
    ask(skill, "yes", now=now)
    assert [(i["activity"], i["start"], i["days"]) for i in skill.data.items() if i["remind"]] == [("Take my pills", "20:00", "0123456")]
    assert "I'll remind you: gym at 7 PM" in ask(skill, "remind me about gym", "remind gym | none", now=now)
    assert "already passed" in ask(skill, "remind me to call at 2 pm today", "remind call | 2 pm today", now=now)
    assert "marked study and walk done" in ask(skill, "I did study and walk", "done study and walk", now=now)
    assert "Nice to meet you, Sam" in ask(skill, "my name is sam", now=now)
    assert "The user's name is Sam." in skill.background()


def test_a_phase_3_file_still_opens(tmp_path):
    db = sqlite3.connect(tmp_path / "old.db")
    db.row_factory = sqlite3.Row
    db.executescript("""CREATE TABLE routine (id INTEGER PRIMARY KEY, activity TEXT NOT NULL, days TEXT NOT NULL,
                        start TEXT NOT NULL, end TEXT, since TEXT NOT NULL);
                        INSERT INTO routine VALUES (1, 'Walk', '0', '18:00', NULL, '2026-12-01');""")
    assert Routine(db).items()[0]["remind"] == 0 and len(Routine(db).items()) == 1


def test_a_real_reminder_reaches_the_pages_and_is_spoken_on_one(path):
    store = Store(path)
    Routine(store.db).add_task("stretch", datetime.now().date(), "00:00", True)
    store.close()
    with client(path, voice=FakeVoice()) as c, c.websocket_connect("/ws", headers=PAGE) as ws, c.websocket_connect("/ws", headers=PAGE) as other:
        alerts = [until(p, "alert") for p in (ws, other)]
        assert all("stretch" in a["message"]["content"] for a in alerts) and sum(a["aloud"] for a in alerts) == 1
        seen, sounds = everything_until_idle(ws if alerts[0]["aloud"] else other)
        assert sounds
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert len(until(ws, "history")["messages"]) == 1


@pytest.fixture
def path(tmp_path): return tmp_path / "chat.db"

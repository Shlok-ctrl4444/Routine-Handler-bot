import asyncio
import sqlite3
from datetime import date, datetime, time

import pytest

from backend.skills.routine.data import Routine
from backend.skills.routine.describe import describe_day, from_model
from backend.skills.routine.skill import RoutineSkill
from backend.skills.routine.times import clocks, days, span, when
from backend.tests.eval_routine import SETUPS

NOW = datetime(2026, 12, 22, 15, 20)  # a Tuesday
TUE, WED, FRI = date(2026, 12, 22), date(2026, 12, 23), date(2026, 12, 25)


@pytest.mark.parametrize("words, expected", [
    ("at 7", (TUE, time(19))), ("at 7 am", (WED, time(7))), ("7:30 PM", (TUE, time(19, 30))), ("at 3", (WED, time(3))),
    ("tomorrow at 7", (WED, time(7))), ("tomorrow at 3", (WED, time(15))), ("tomorrow evening at 7", (WED, time(19))),
    ("in 20 minutes", (TUE, time(15, 40))), ("in an hour", (TUE, time(16, 20))), ("in half an hour", (TUE, time(15, 50))),
    ("tonight at half past nine", (TUE, time(21, 30))), ("friday", (FRI, None)), ("on friday at noon", (FRI, time(12))),
    ("quarter to six", (TUE, time(17, 45))), ("18:00", (TUE, time(18))), ("seven thirty", (TUE, time(19, 30))),
    ("25 december at 9 am", (FRI, time(9))), ("December 25th", (FRI, None)), ("2 jan", (date(2027, 1, 2), None)),
    ("next tuesday", (date(2026, 12, 29), None)), ("in two days", (date(2026, 12, 24), None)), ("someday", (None, None)),
    ("today at 2", (TUE, time(14)))])
def test_when(words, expected):
    assert when(words, NOW) == expected


@pytest.mark.parametrize("words, expected", [
    ("weekdays", "01234"), ("every Monday", "0"), ("mon, wed and fri", "024"), ("Monday to Friday", "01234"),
    ("weekend", "56"), ("daily", "0123456"), ("Tuesdays and Thursdays", "13"), ("saturday", "5"), ("fri to mon", "0456")])
def test_days(words, expected):
    assert days(words) == expected


@pytest.mark.parametrize("words, expected", [
    ("9 to 5", ("09:00", "17:00")), ("5 to 6 pm", ("17:00", "18:00")), ("11 pm to 7 am", ("23:00", "07:00")),
    ("9 to 12", ("09:00", "12:00")), ("06:30", ("06:30", None)), ("11 to 1", ("11:00", "13:00")), ("later", None)])
def test_span(words, expected):
    assert span(words) == expected


def test_clocks_ignore_impossible_times():
    assert clocks("room 45 at 25:00 or 9:75") == []


def test_a_day_runs_forward():
    rows = from_model("every day | 7 | none | Wake up\nevery day | 9 | 12 | Study\nevery day | 6 | none | Walk\n"
                      "every day | 8 | 9 | Dinner\nevery day | 11 | none | Sleep\nweekends | 8 | none | Run\n")
    assert [(r["start"], r["end"]) for r in rows] == [
        ("07:00", None), ("09:00", "12:00"), ("18:00", None), ("20:00", "21:00"), ("23:00", None), ("08:00", None)]


def rows(items):
    return [f"{i['days']} {i['start']} {i['end'] or '-'} {i['activity'].lower()}" for i in items or []]


@pytest.mark.parametrize("text, wanted", SETUPS + [
    ("Weekdays:\n6 am run\n9-5 job\nWeekends:\n10am sleep in", ["01234 06:00 - run", "01234 09:00 17:00 job", "56 10:00 - sleep"]),
    ("I usually wake up at 6:30 am, then have breakfast at 7 for half an hour and go to the office from 9 to 6",
     ["0123456 06:30 - wake up", "0123456 07:00 07:30 breakfast", "0123456 09:00 18:00 office"]),
    ("I get up, shower and eat at 7, and gym is at 6 pm on Tuesdays and Thursdays", ["0123456 07:00 - get up", "13 18:00 - gym"]),
    ("Night shift from 10 pm to 6 am, sleep from 7 to 2", ["0123456 22:00 06:00 night shift", "0123456 07:00 14:00 sleep"])])
def test_describe_day(text, wanted):
    got = rows(describe_day(text))
    assert len(got) == len(wanted) and all(g.startswith(w) or w.split()[-1] in g and g[:20].split()[:3] == w.split()[:3]
                                           for g, w in zip(got, wanted)), got


@pytest.mark.parametrize("text", ["hello there", "I wake at 7 and then I'm not sure"])
def test_unclear_descriptions_go_to_the_model(text):
    assert describe_day(text) is None


class Scripted:
    """Plays the model: returns the next prepared action line."""
    def __init__(self): self.lines = []
    async def complete(self, messages, grammar, max_tokens): return self.lines.pop(0)


@pytest.fixture
def skill():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return RoutineSkill(Routine(db), Scripted())


def ask(skill, message, *lines, now=NOW):
    skill.model.lines = list(lines)
    return asyncio.run(skill.answer(message, "", now)).text


def test_setup_from_empty_saves_only_after_yes(skill):
    assert "don't have your routine" in ask(skill, "what's my day", "schedule today")
    assert "Shall I save it?" in ask(skill, SETUPS[0][0])
    assert skill.data.items() == [] and len(skill.draft) == 4
    assert ask(skill, "yes").startswith("Saved")
    assert rows(skill.data.items()) == ["0123456 07:00 - wake", "0123456 09:00 12:00 study", "0123456 18:00 - walk", "0123456 23:00 - sleep"]


def test_changes_reach_the_saved_table_and_keep_history(skill):
    ask(skill, SETUPS[0][0]), ask(skill, "yes")
    ask(skill, "I did my study", "done study")
    assert "study from 1 PM to 4 PM" in ask(skill, "move study to 1", "move study | 1")
    ask(skill, "sounds good, yes")
    assert "0123456 13:00 16:00 study" in rows(skill.data.items())
    assert "study 1 of 1" in ask(skill, "how was my week", "summary week")
    ask(skill, "drop the walk", "remove walk"), ask(skill, "ok")
    assert not any("walk" in r for r in rows(skill.data.items()))
    ask(skill, "remove sleep", "remove sleep")
    assert "didn't save" in ask(skill, "no don't") and len(skill.data.items()) == 3


def test_copied_times_are_checked_against_the_message(skill):
    assert "call mum at 7 PM today" in ask(skill, "remind me to call mum at 7", "remind call mum | 9 pm")
    assert "pay rent at 10 AM tomorrow" in ask(skill, "don't let me forget to pay rent tomorrow at 10", "task pay rent | tomorrow")
    assert "buy 2 apples." in ask(skill, "buy 2 apples", "task buy 2 apples | none")


def test_remember_and_unknown_items(skill):
    assert "calls before 10" in ask(skill, "Remember that I don't take calls before 10")
    assert skill.data.facts()[0]["text"] == "I don't take calls before 10"
    assert "don't see yoga" in ask(skill, "I did yoga", "done yoga")


@pytest.mark.parametrize("bad", [{"activity": "", "days": "0", "start": "07:00"}, {"activity": "x", "days": "", "start": "07:00"},
                                 {"activity": "x", "days": "0", "start": "7"}, {"activity": "x", "days": "0", "start": "25:00"},
                                 {"activity": "x", "days": "0", "start": None}])
def test_bad_rows_are_refused_and_nothing_is_lost(skill, bad):
    skill.data.replace([{"activity": "Walk", "days": "0", "start": "18:00"}], NOW.date())
    with pytest.raises(ValueError):
        skill.data.replace([bad], NOW.date())
    assert len(skill.data.items()) == 1


def test_adding_with_a_length(skill):
    assert "nap from 2 PM to 2:30 PM on weekends" in ask(skill, "add a nap at 2 pm for half an hour every weekend", "add nap | every weekend | 2 pm")

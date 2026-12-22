"""A plan suggested in the chat can be saved for a day, after a yes."""
import asyncio
import sqlite3
from datetime import timedelta

import pytest

from backend.brain.prompt import Plain, build
from backend.skills.routine import plans
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill
from backend.tests.test_routine import NOW, Scripted

MARKDOWN = """Here is a plan that fits around your day.

**Morning (before breakfast)**
- **Review vocabulary:** Spend 20\u201130 minutes on the words from last week.
**Afternoon (study 2\u202fPM\u20115\u202fPM)**
- **Focused grammar block (2\u202fPM\u20113:30\u202fPM):**
  1. Pick one topic.
  2. Read a summary (30 min).
- **Practice questions (3:30\u202fPM\u20135\u202fPM):**
  - Solve 2\u20133 problems. Write them down.
**Evening (gym 6 PM\u20117:30 PM)**
- Let the workout be a break.
**Night (dinner 8:30 PM\u20119 PM, then free time)**
- **Reflect & plan (9 PM\u20119:30 PM):** Note what you learned.

**Quick extra ideas if you find a spare 30\u2011minute slot:**
- Watch a short video."""
PLAIN = """Sure, this fits your day:
9 AM to 10 AM: review vocabulary, slowly
6 PM to 7:30 PM: Gym
8 PM - read a short story. Pick an easy one.
9:30 PM onwards: relax
Have fun with it!"""
TOMORROW = NOW.date() + timedelta(1)


@pytest.fixture
def skill():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    skill = RoutineSkill(Routine(db), Scripted())
    skill.data.replace([{"activity": "Gym", "days": "0123456", "start": "18:00", "end": "19:30"}, {"activity": "Wake up", "days": "0123456", "start": "06:30"},
                        {"activity": "Wake me up", "days": "0123456", "start": "06:30"}], NOW.date())
    return skill


def talk(skill, *messages, plan=MARKDOWN, line="schedule tomorrow"):
    history = [{"role": "user", "content": "tips for my language exam tomorrow"}, {"role": "assistant", "content": plan, "source": "cloud"}]
    answers = []
    for message in messages:
        skill.model.lines = [line]
        answer = asyncio.run(skill.answer(message, history[-1]["content"], NOW, list(history)))
        answers.append(answer and answer.text)
        history += [{"role": "user", "content": message}, {"role": "assistant", "content": answers[-1] or "ok", "source": "routine"}]
    return answers


def saved(skill): return [(t["text"], t["time"], t["end"], t["remind"]) for t in skill.data.tasks() if t["day"] == TOMORROW.isoformat()]


def test_reading_the_steps():
    assert [(s["text"], s["start"], s["end"]) for s in plans.steps(MARKDOWN)] == [
        ("Review vocabulary", None, None), ("Focused grammar block", "14:00", "15:30"), ("Practice questions", "15:30", "17:00"), ("Reflect & plan", "21:00", "21:30")]
    assert [(s["text"], s["start"], s["end"]) for s in plans.steps(PLAIN)] == [
        ("review vocabulary, slowly", "09:00", "10:00"), ("Gym", "18:00", "19:30"), ("read a short story", "20:00", None), ("relax", "21:30", None)]
    assert plans.steps("Rainbows form when light bends. In 2 steps: it enters, and it leaves.\n- Try it at home!") == []


def test_add_all_of_this_to_tomorrow(skill):
    offer, done, day = talk(skill, "Can you add all of this to my tomorrow's routine?", "yes", "what's my plan for tomorrow")
    assert "Focused grammar block from 2 PM to 3:30 PM" in offer and "Review vocabulary" in offer and offer.count("Shall I save them?") == 1
    assert done.startswith("Saved 4 for tomorrow") and len(saved(skill)) == 4 and not any(r for *_, r in saved(skill))
    assert "Practice questions from 3:30 PM to 5 PM" in day and day.lower().count("wake") == 1
    assert len(skill.data.items()) == 3  # the weekly routine itself is unchanged


def test_nothing_is_saved_without_a_yes(skill):
    assert talk(skill, "add all of this to tomorrow", "no")[1] == "Okay, I didn't add them." and saved(skill) == []
    talk(skill, "add all of this to tomorrow", "how are you", "yes", line="chat")
    assert saved(skill) == []


def test_reminders_leaving_steps_out_and_what_is_already_planned(skill):
    talk(skill, "put these in my schedule", "yes, and remind me", plan=PLAIN)
    assert [(s[0], s[3]) for s in saved(skill)] == [("review vocabulary, slowly", 1), ("read a short story", 1), ("relax", 1)]  # gym was there already


def test_leaving_a_step_out(skill):
    talk(skill, "add this to my routine", "yes but not the practice questions")
    assert [s[0] for s in saved(skill)] == ["Focused grammar block", "Reflect & plan", "Review vocabulary"]


def test_it_still_works_after_the_schedule_was_read_out(skill):
    assert "Shall I save them?" in talk(skill, "what's tomorrow like", "I said add all of this to tomorrow")[1]


def test_an_order_is_never_answered_with_the_schedule(skill):
    assert talk(skill, "can you add this to tomorrow", plan="Rainbows are pretty.") == ["What should I add, and at what time?"]


def test_a_block_keeps_its_length_when_it_moves(skill):
    talk(skill, "add all of this to tomorrow", "yes")
    talk(skill, "move the practice questions to 4 pm", line="change practice questions")
    assert ("Practice questions", "16:00", "17:30", 0) in saved(skill)


def test_the_model_is_told_what_is_really_on_that_day(skill):
    note = skill.about_day("tips for tomorrow", NOW)
    assert "gym from 6 PM to 7:30 PM" in note and note in build([{"role": "user", "content": "tips for tomorrow"}], NOW, "", note)[-1]["content"]
    assert skill.about_day("tips for chess", NOW) == ""


def test_markdown_is_taken_out_while_streaming():
    plain = Plain()
    assert "".join(plain.add(p) for p in ("**Mor", "ning*", "* 2*3 ", "## Title\n- `x`", "**")) + plain.rest() == "Morning 2*3 Title\n- x"


def test_all_of_this_without_a_plan_is_not_taken_as_a_name(skill):
    assert talk(skill, "can you add all of this to my tomorrow's routine?", plan="What are you studying?", line="add all of this to my tomorrow's routine") == [
        "What should I add, and at what time?"]

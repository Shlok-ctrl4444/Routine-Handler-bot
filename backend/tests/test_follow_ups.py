"""The assistant asks a question, and the next message answers it."""
from datetime import date, timedelta

import pytest

from backend.skills.routine.skill import new_days, period
from backend.tests.test_routine import NOW, ask, skill  # noqa: F401 (skill is a fixture)


def talk(skill, *turns):
    """turns are (message, the model's line). Returns the answers, passing each one on as the previous answer."""
    answers = []
    for message, line in turns:
        skill.model.lines = [line] if line else ["chat"]
        answers.append(ask_after(skill, message, answers[-1] if answers else ""))
    return answers


def ask_after(skill, message, previous, now=NOW):
    import asyncio
    answer = asyncio.run(skill.answer(message, previous, now))
    return answer.text if answer else None


class Lines:
    def __init__(self):
        self.lines = []

    async def complete(self, messages, grammar, max_tokens):
        return self.lines.pop(0) if self.lines else "chat"


@pytest.fixture
def talker(skill):  # noqa: F811
    skill.model = Lines()
    return skill


ADD = ("add one for tomorrow to start codefest", "add codefest | tomorrow | none")


@pytest.mark.parametrize("reply, answer", [
    ("tomorrow ummm 10 am", "Saved: codefest at 10 AM tomorrow."), ("10am", "Saved: codefest at 10 AM tomorrow."),
    ("make it half past nine in the evening", "Saved: codefest at 9:30 PM tomorrow."), ("friday at 6 pm", "Saved: codefest at 6 PM on Friday."),
    ("any time", "Added to your tasks: codefest tomorrow."), ("never mind", "Okay, I left out codefest.")])
def test_a_time_finishes_what_was_asked(talker, reply, answer):
    question, got = talk(talker, ADD, (reply, None))
    assert question == "What time is codefest tomorrow?" and got.startswith(answer)
    assert len(talker.data.tasks()) == (0 if reply == "never mind" else 1)


def test_the_day_and_then_the_time(talker):
    answers = talk(talker, ("remind me to pay the rent", "remind pay the rent | tomorrow"), ("Friday", None), ("6", None))
    assert answers[1] == "What time should I remind you to pay the rent on Friday?" and "pay the rent at 6 AM on Friday" in answers[2]


def test_add_it_after_changing_the_subject(talker):
    answers = talk(talker, ADD, ("what's next?", "next"), ("add it", "add it | none | none"), ("10am", None))
    assert answers[2] == "What time is codefest tomorrow?" and "codefest at 10 AM tomorrow" in answers[3]


def test_add_it_with_nothing_to_point_at(talker):
    answers = talk(talker, ("add it", "add it | none | none"), ("call mum tomorrow at 6 pm", None))
    assert answers[0] == "What should I add?" and answers[1].startswith("Saved: call mum at 6 PM tomorrow.")


def test_other_messages_are_not_taken_as_the_answer(talker):
    assert "3:20 PM" in talk(talker, ADD, ("what time is it?", "time"))[1]
    assert talk(talker, ADD, ("am I free at 5?", None))[1] != "" and talker.data.tasks() == []
    talk(talker, ADD)
    assert ask_after(talker, "10am", "") is None  # a new chat
    talk(talker, ADD)
    assert ask_after(talker, "10am", "x", NOW + timedelta(minutes=30)) is None and talker.data.tasks() == []


def test_routine_questions_still_wait_for_a_yes(talker):
    answers = talk(talker, ("add chess to my routine on weekdays", "add chess | weekdays | none"), ("5 to 6 pm", None), ("yes", None))
    assert answers[1] == "I'll add chess from 5 PM to 6 PM on weekdays. Shall I save it?" and answers[2].startswith("Saved")
    answers = talk(talker, ("move chess", "move chess | none"), ("7 pm", None))
    assert "chess from 7 PM to 8 PM" in answers[1]


def test_my_name(talker):
    assert "don't know your name" in ask(talker, "whats my name?>")
    talker.data.add_fact("My name is Alex")
    assert ask(talker, "What is my name?") == "Your name is Alex."
    talker.data.set("name", "Sam")
    assert ask(talker, "do you know my name") == "Your name is Sam."


def test_events_further_ahead(talker):
    assert "isn't connected" in ask(talker, "next event in 2027")
    talker.data.put("calendar_address", "x")
    talker.data.replace_events([
        {"key": k, "title": t, "start": s, "end": e, "all_day": a, "busy": 1} for k, t, s, e, a in [
            ("1", "Hackathon", "2027-01-09T10:00", "2027-01-09T18:00", 0), ("2", "Holi", "2027-03-22T00:00", "2027-03-23T00:00", 1)]])
    assert ask(talker, "next event in 2027") == "Your next event in 2027 is Hackathon at 10 AM on Saturday 9 January."
    assert "Holi on Monday 22 March" in ask(talker, "any events in March?")
    assert ask(talker, "what meetings do I have next week") == "I don't see any events next week."
    assert "up to 20 June 2027" in ask(talker, "events in december 2027")
    assert "Next is Hackathon" in ask(talker, "what's next", "next")


@pytest.mark.parametrize("words, first, last", [
    ("this week", (2026, 12, 21), (2026, 12, 27)), ("next month", (2027, 1, 1), (2027, 1, 31)), ("in february", (2027, 2, 1), (2027, 2, 28)),
    ("in 2027", (2027, 1, 1), (2027, 12, 31))])
def test_period(words, first, last):
    assert period(words, NOW.date())[:2] == (date(*first), date(*last))


@pytest.fixture
def busy(talker):
    talker.data.replace([{"activity": "Get up", "days": "0123456", "start": "06:30", "end": None},
                         {"activity": "class", "days": "0", "start": "10:00", "end": "12:00"}], NOW.date())
    for clock in ("18:40", "18:50"):
        talker.data.add_task("wake me up", NOW.date(), clock, True)
    return talker


@pytest.mark.parametrize("message, left", [
    ("Delete the 6:40 pm and 6:50 pm time.", []), ("I said remove the wake me up task which is at 6:40 pm and 6:50 pm", []),
    ("Why is still there wake me up at 6:50 pm remove that", ["18:40"]), ("delete both wake me up reminders", []),
    ("remove wake me up at 9 pm", ["18:40", "18:50"]), ("delete dinner at 6:40 pm", ["18:40", "18:50"]), ("remove that", ["18:40", "18:50"])])
def test_deleting_only_what_was_named(busy, message, left):
    ask(busy, message)
    assert [t["time"] for t in busy.data.tasks()] == left and busy.draft is None and len(busy.data.items()) == 2


def test_it_asks_which_one(busy):
    answers = talk(busy, ("remove wake me up", None), ("6:50", None))
    assert answers[0].startswith("Which one: wake me up at 6:40 PM today or wake me up at 6:50 PM today?")
    assert [t["time"] for t in busy.data.tasks()] == ["18:40"] and "6:50 PM" in answers[1]


def test_removing_from_the_routine_waits_for_a_yes(busy):
    assert "take get up at 6:30 AM every day out" in ask(busy, "delete get up from my routine")
    assert len(busy.data.items()) == 2
    ask(busy, "I said remove the 6:40 pm one")
    assert busy.draft is None  # the wrong offer is gone


@pytest.mark.parametrize("message", ["class?", "Tell me about my class activity", "Yeah. Tell me about my class activity", "what about class"])
def test_asking_about_one_activity(busy, message):
    assert ask(busy, message) == "Class from 10 AM to 12 PM on Monday, so 2 hours."


def test_my_routine_is_read_not_invented(busy):
    for line in ("list", "routine"):
        assert ask(busy, "Tell me my routine", line) == "Your routine: get up at 6:30 AM every day and class from 10 AM to 12 PM on Monday."
    assert ask(busy, "so what is the routine like", "routine").startswith("Your routine:") and busy.draft is None


def test_yes_and_another_question(busy):
    answers = talk(busy, ("delete get up", None), ("Yeah. Tell me about my class activity", None))
    assert answers[1].startswith("Saved. Class from 10 AM") and [i["activity"] for i in busy.data.items()] == ["class"]


@pytest.mark.parametrize("words, old, days", [
    ("add it for all other days too", "0", "0123456"), ("add tuesday also", "0", "01"), ("don't wake me up on sundays", "0123456", "012345"),
    ("only on fridays from now on", "02", "4"), ("drop college on fridays", "01234", "0123"), ("tuesday instead of monday", "0", "1"),
    ("every day except weekends", "0", "01234"), ("make it till 1", "024", "024"), ("not on weekends though", "0123456", "01234")])
def test_new_days(words, old, days):
    assert new_days(words, old) == days


@pytest.mark.parametrize("message, start, end", [
    ("make it till 1", "10:00", "13:00"), ("push it back by an hour", "11:00", "13:00"), ("15 minutes earlier", "09:45", "11:45"),
    ("shift it to 11", "11:00", "13:00"), ("same time as gym", "19:00", "20:00"), ("right after gym", "20:00", None), ("on fridays too", "10:00", "12:00")])
def test_a_new_time_is_worked_out_in_python(talker, message, start, end):
    talker.data.replace([{"activity": "class", "days": "0", "start": "10:00", "end": "12:00"},
                         {"activity": "gym", "days": "2", "start": "19:00", "end": "20:00"}], NOW.date())
    ask(talker, message, "change class")
    changed = next(i for i in talker.draft if i["activity"] == "class")
    assert (changed["start"], changed["end"]) == (start, end)


def test_no_corrects_the_last_reminder(talker):
    talk(talker, ("wake me up in 10 minutes", "remind wake me up | in 10 minutes"), ("no wake me up at 6:40 pm", "remind wake me up | 6:40 pm"))
    assert [t["time"] for t in talker.data.tasks()] == ["18:40"]


def test_the_other_one(busy):
    talk(busy, ("delete wake me up at 6:40 pm", None), ("the other one too", "delete wake me up"))
    assert busy.data.tasks() == [] and len(busy.data.items()) == 2


def test_a_day_the_model_left_out_is_kept(talker):
    assert ask(talker, "don't let me forget to pay the bill tomorrow at 10", "remind pay the bill | at 10").startswith("Saved: pay the bill at 10 AM tomorrow")


@pytest.mark.parametrize("message, line, start", [
    ("i sleep at 11", "remember i sleep at 11", "23:00"), ("add guitar on saturdays at 5", "add guitar", "17:00"),
    ("add a run every day at 5", "add run", "05:00"), ("add guitar on saturdays at 5 am", "add guitar", "05:00"), ("i wake up at 6", "routine", "06:00")])
def test_likely_time_of_day(talker, message, line, start):
    ask(talker, message, line)
    assert [i["start"] for i in talker.draft] == [start]


def test_a_question_changes_nothing(busy):
    assert ask(busy, "Do I have class on Thursday?", "change class").startswith("Class from 10 AM to 12 PM on Monday")
    assert busy.draft is None


def test_the_same_for_other_days_skips_what_is_daily(busy):
    answers = talk(busy, ("what about monday", "schedule monday"), ("add the same for other days too", "add get up"))
    assert answers[1] == "I'll change that to class from 10 AM to 12 PM every day. Shall I save it?"


def test_done_goes_by_what_the_user_named(busy):
    busy.data.add_task("print my notes")
    assert "don't see class" in ask(busy, "just got back from class, it's done", "done print my notes")
    assert "print my notes" in [t["text"] for t in busy.data.tasks()]
    assert "marked get up done" in ask(busy, "i did get up", "done print my notes")


def test_asking_about_something_that_is_not_saved(busy):
    assert "don't" in ask(busy, "What time is yoga?") and "yoga" in ask(busy, "when is yoga")


def test_a_time_the_user_did_not_say_is_never_used(busy):
    assert ask(busy, "remind me to take medicine later", "remind take medicine | at 8 pm").startswith("What time")
    busy.data.replace([{"activity": "Dinner", "days": "0123456", "start": "20:00", "end": "20:30"}], NOW.date())
    assert "take medicine at 8:30 PM" in ask(busy, "remind me to take medicine after dinner", "remind take medicine | after dinner")
    assert "take vitamins at 8:30 PM" in ask(busy, "remind me to take vitamins after dinner", "remind take vitamins | at 7 pm")


def test_later_moves_the_saved_item(talker):
    talker.data.replace([{"activity": "wake me up", "days": "0123456", "start": "06:00", "end": None}], NOW.date())
    assert "wake me up at 6:30 AM" in ask(talker, "wake me up half an hour later", "remind wake me up | half an hour later")
    assert talker.draft and talker.data.tasks() == []

"""Kronos passes what should be remembered on to APPOLO, and saves none of it himself."""
import asyncio
import json

import httpx
import pytest

from backend.appolo.handover import passed_on, without_memories
from backend.phone import Phone
from backend.tests.test_companion import KEY, Provider
from backend.tests.test_phone import Host


@pytest.mark.parametrize("said, given", [
    ("Save in Appolo that my locker number is 214", "remember that my locker number is 214"),
    ("save this in apollo: my wifi password is tiger-lily", "remember that my wifi password is tiger-lily"),
    ("My locker number is 214, save that in Appolo", "remember that My locker number is 214"),
    ("I parked on level 3 and remember it with Appolo", "remember that I parked on level 3"),
    ("tell Appolo that Priya is allergic to peanuts", "remember that Priya is allergic to peanuts"),
    ("Can you tell Appolo I like tea?", "remember that I like tea"),
    ("Can you remember that my rent is 9000?", "remember that my rent is 9000"),
    ("Kronos, could you save in Appolo that Priya likes mangoes?", "remember that Priya likes mangoes"),
    ("ask Appolo to remember that I like tea", "remember that I like tea"),
    ("Please store my passport number 1234 in Appolo's memory", "remember that my passport number 1234"),
    ("add to appolo's memory I moved to Pune", "remember that I moved to Pune"),
    ("Ask Appolo where I parked", "where I parked?"),
    ("ask Appolo about Priya", "What do you know about Priya?"),
    ("tell Appolo to forget my locker number", "forget my locker number"),
    ("remember that I parked on level 3", "remember that I parked on level 3"),
    ("Remember I don't take calls before 10", "remember that I don't take calls before 10"),
    ("Keep in mind that I'm vegetarian", "remember that I'm vegetarian"),
    ("don't forget that my mom hates loud music", "remember that my mom hates loud music"),
])
def test_what_goes_to_appolo(said, given):
    assert passed_on(said) == given


@pytest.mark.parametrize("said", ["remember to call home at 7", "Remind me to buy milk", "save it", "save that", "yes, save that", "Don't forget to water the plants", "add gym at 6", "add milk to my list",
                                  "do you remember when we met?", "can you remember when we met?", "can you remember me?", "can you remember to call home?", "remember me?", "who is Appolo?", "is Appolo better than you?", "keep going", "put lunch at 2", "tell me a story", "ask me something", "note that for tomorrow",
                                  "make a plan for tomorrow", "let me sleep", "I love chess"])
def test_what_stays_with_kronos(said):
    assert passed_on(said, "I like tea") is None


def test_that_means_the_message_before():
    assert passed_on("save that in Appolo", "I parked on level 3") == "remember that I parked on level 3"
    assert passed_on("tell Appolo", "I parked on level 3") == "remember that I parked on level 3"
    assert passed_on("save it to appolo", "what time is it?") == "remember that"


@pytest.fixture
def host(): return Host()


@pytest.fixture
def phone(tmp_path, host):
    phone = Phone(str(tmp_path), host)
    phone.open("main")
    host.wait("state")
    return phone


def ask(phone, host, text, count):
    phone.receive("main", json.dumps({"type": "text", "text": text}))
    return host.wait("done", count=count)["message"]["content"]


def test_kronos_saves_in_appolo_and_finds_it_again(phone, host):
    assert ask(phone, host, "Kronos, save in Appolo that I parked on level 3", 1) == "Saved in Appolo: you parked on level 3."
    assert "level 3" in ask(phone, host, "where did I park?", 2)
    assert ask(phone, host, "remember that my locker number is 214", 3).startswith("Saved in Appolo: ")
    assert phone.data.facts() == []
    assert len(phone.appolo.mind.store.many()) == 2
    phone.receive("main", json.dumps({"type": "companion", "who": "appolo"}))
    assert "214" in ask(phone, host, "what is my locker number?", 4)


def test_what_is_not_in_the_routine_may_be_a_memory(phone, host):
    ask(phone, host, "save in Appolo that my exam is on Friday", 1)
    assert "exam is " in (answer := ask(phone, host, "when is my exam?", 2)) and any(day in answer for day in ("Friday", "tomorrow", "today"))  # depends on the day it runs
    assert "Appolo" not in ask(phone, host, "when is my dentist?", 3)
    assert "Appolo" not in ask(phone, host, "remember when we met", 4)


def test_appolos_question_can_be_answered_in_kronoss_conversation(phone, host):
    ask(phone, host, "remember that I love coffee", 1)
    assert "keep both" in ask(phone, host, "remember that I don't like coffee", 2)
    ask(phone, host, "yes", 3)
    kept = phone.appolo.mind.store.many()
    assert len(kept) == 1 and kept[0]["negated"]


def test_the_routine_and_tasks_are_still_kronoss(phone, host):
    assert "Appolo" not in ask(phone, host, "remind me to buy milk tomorrow at 7 pm", 1)
    assert "Appolo" not in ask(phone, host, "remind me to call home tomorrow at 6 pm", 2)
    assert len(phone.data.tasks()) == 2 and not phone.appolo.mind


def test_what_kronos_noted_before_stays(phone, host):
    phone.data.add_fact("likes chess")
    answer = ask(phone, host, "what do you know about me?", 1)
    assert "likes chess" in answer and phone.data.facts()[0]["text"] == "likes chess"
    assert host.wait("routine")["keeps"] is False


def test_memories_do_not_go_to_the_cloud_with_the_chat(phone, host):
    provider = Provider()
    phone.cloud.http = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    asyncio.run_coroutine_threadsafe(phone.cloud.connect(KEY), phone.loop).result()
    phone.cloud.turn("on", "on")
    ask(phone, host, "remember that my locker number is 214", 1)
    ask(phone, host, "tell me something nice", 2)
    assert provider.sent and "214" not in json.dumps(provider.sent)
    assert without_memories([{"role": "user", "content": "hi"}]) == [{"role": "user", "content": "hi"}]


def test_a_statement_can_not_remove_anything():
    from backend.appolo.readers import grammar
    from backend.tests.eval_appolo import FRESH, SAMPLES
    for said, operations, *_ in SAMPLES + FRESH:
        rules = grammar(said)
        assert ('"forget "' in rules) or "forget" not in operations, said
        assert ('"ask "' in rules) or "ask" not in operations, said
    assert '"forget "' not in grammar("That internship at Bosch, yeah, I didn't end up taking it")
    assert '"ask "' not in grammar("Pretty sure my passport runs out in 2029 but I'd have to check")

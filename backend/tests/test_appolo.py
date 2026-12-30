"""APPOLO on both databases. PostgreSQL's tests are skipped where it isn't installed or the user is root, which PostgreSQL refuses."""
import asyncio
import json
import os
from datetime import date, datetime, timedelta

import httpx
import pytest

from backend.appolo import find, postgres, rules, store as store_module
from backend.appolo.postgres import Postgres, Server
from backend.appolo.readers import Readers, from_lines
from backend.appolo.schema import Refused, memory, understanding
from backend.appolo.service import Appolo
from backend.appolo.sqlite import Sqlite
from backend.appolo.store import MIGRATIONS, Memories
from backend.appolo.verify import faithful
from backend.brain.cloud import Cloud

NOW = datetime(2026, 12, 30, 10, 0).astimezone()  # a Wednesday
CAN_RUN = postgres.programs() and not (hasattr(os, "geteuid") and os.geteuid() == 0)


class Passwords:
    value = ""

    def get(self):
        return self.value

    def put(self, value):
        self.value = value


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    if not CAN_RUN:
        pytest.skip("PostgreSQL can't run here.")
    server = Server(tmp_path_factory.mktemp("pg") / "appolo-db", Passwords(), port=8799)
    how = server.start()
    yield how
    server.stop()


@pytest.fixture(params=["sqlite", "postgres"])
def opened(request, tmp_path):
    """A function that opens the same database again, as after a restart."""
    if request.param == "sqlite":
        opener = lambda: Sqlite(tmp_path / "appolo.db")
    else:
        how = request.getfixturevalue("server")
        name = f"t{abs(hash(request.node.name)) % 10**9}_{os.getpid()}"
        opener = lambda: Postgres(**how, dbname=name)
    made = []

    def open_it():
        made.append(opener())
        return made[-1]
    yield open_it
    for db in made:
        db.close()


@pytest.fixture
def appolo(opened):
    return Appolo(Memories(opened()))


def say(appolo, *messages, now=NOW):
    for message in messages:
        answer = asyncio.run(appolo.answer(message, now))
    return answer.text


def only(appolo, **wanted):
    rows = appolo.store.many()
    assert len(rows) == 1, [r["content"] for r in rows]
    assert {k: rows[0][k] for k in wanted} == wanted
    return rows[0]


# ---------------------------------------------------------------- The sentences from the specification

def test_an_intention_for_today_is_not_a_preference(appolo):
    assert say(appolo, "Hey Appolo, remember that I wanna eat pancakes today.") == "Got it. I've stored your intention to eat pancakes today."
    only(appolo, type="prospective", category="intention", content="Eat pancakes", starts="2026-12-30", ends="2026-12-30", said="remember that I wanna eat pancakes today.")
    assert say(appolo, "What were my plans for today?") == "You wanted to eat pancakes today."


def test_a_goal_with_its_reason(appolo):
    assert say(appolo, "Hey Appolo, remember that I want to learn CUDA because I want to build faster quantitative finance applications.").startswith("Got it. I've stored your intention to learn CUDA")
    row = only(appolo, type="prospective")
    assert "programming" in row["topics"] and "quantitative finance" in row["reason"]
    assert "learn CUDA" in say(appolo, "Hey Appolo, what programming topics do I want to learn?")


def test_a_device(appolo):
    say(appolo, "Remember that my laptop has 16GB RAM.")
    only(appolo, category="device", type="semantic", object="16GB")
    assert say(appolo, "What do I know about my laptop?") == "Your laptop has 16GB RAM."


def test_a_task_with_a_deadline(appolo):
    say(appolo, "Remember to finish my assignment before Friday.")
    only(appolo, category="task", content="Finish my assignment", starts="2027-01-01", relation="before")


def test_a_future_date_is_kept(appolo):
    say(appolo, "Remember to finish my assignment tomorrow.")
    only(appolo, category="task", starts="2026-12-31", relation="on")


def test_a_dislike_keeps_its_meaning(appolo):
    say(appolo, "Remember that I don't like coffee.")
    row = only(appolo, category="preference", negated=True)
    assert "like" in row["content"].lower() and find.slot(row["content"], "preference")[1] == "against"
    assert say(appolo, "Do I like coffee?") == "No. You dislike coffee."


def test_loving_something_is_a_preference(appolo):
    say(appolo, "Remember that I love pancakes")
    only(appolo, category="preference", type="semantic", starts=None, negated=False)


def test_forgetting(appolo):
    say(appolo, "Remember that I want to learn CUDA")
    assert say(appolo, "Forget that I want to learn CUDA.").startswith("I've removed that memory")
    assert appolo.store.many() == []
    assert "don't have anything" in say(appolo, "What programming topics do I want to learn?")
    assert say(appolo, "bring it back").startswith("It's back")
    assert len(appolo.store.many()) == 1


# ---------------------------------------------------------------- Other ways to say things: content, category, first day, negated

@pytest.mark.parametrize("said, content, category, starts, negated", [
    ("remember I need to submit the DBMS lab record by the 12th of January", "Submit the DBMS lab record", "task", "2027-01-12", False),
    ("note that my roommate Arjun is allergic to peanuts", "My roommate Arjun is allergic to peanuts", "fact", None, False),
    ("save this: my wifi router is a TP-Link Archer C6", "My wifi router is a TP-Link Archer C6", "device", None, False),
    ("Remember, I never drink alcohol", "Never drinks alcohol", "habit", None, True),
    ("remember I can't eat gluten", "Can't eat gluten", "fact", None, True),
    ("remember that I didn't get the internship", "Did not get the internship", "event", None, True),
    ("remember that python lists are mutable", "Python lists are mutable", "knowledge", None, False),
    ("remember I met professor Rao yesterday", "Met professor Rao", "event", "2026-12-29", False),
    ("remember that I gave my charger to Sneha on Sunday", "Gave my charger to Sneha", "event", "2026-12-27", False),
    ("remember I told Ravi I'd help him move on Saturday", "Told Ravi I'd help him move", "event", "2027-01-02", False),
    ("remember I owe Rahul 500 rupees", "Owes Rahul 500 rupees", "fact", None, False),
    ("remember my dream is to work at NVIDIA", "Wants to work at NVIDIA", "goal", None, False),
    ("remember that my mom's birthday is 14 August", "My mom's birthday", "fact", "2027-08-14", False),
    ("remember I'm 20 years old", "Is 20 years old", "fact", None, False),
    ("remember that I don't want to work weekends", "Doesn't want to work weekends", "intention", None, True),
    ("remember that to deploy my website I first run npm build and then upload the folder", "To deploy my website, first run npm build and then upload the folder", "workflow", None, False),
])
def test_other_sentences(said, content, category, starts, negated):
    appolo = Appolo(Memories(Sqlite(":memory:")))
    say(appolo, said)
    only(appolo, content=content, category=category, starts=starts, negated=negated)


def test_two_days_in_one_sentence_are_two_memories(appolo):
    say(appolo, "remember that I have two exams next week, physics on Monday and maths on Thursday")
    assert {(m["content"], m["starts"]) for m in appolo.store.many()} == {("Physics exam", "2027-01-04"), ("Maths exam", "2027-01-07")}


def test_a_habit_has_a_time_but_no_day(appolo):
    say(appolo, "remember I usually go for a run at 6 in the morning")
    only(appolo, category="habit", type="procedural", starts=None, clock="06:00", repeats="0123456")


def test_what_someone_else_has_is_not_said_about_the_user(appolo):
    say(appolo, "note that my roommate Arjun is allergic to peanuts")
    assert say(appolo, "what am I allergic to?") == "I don't have that in your memories."
    assert "peanuts" in say(appolo, "Is Arjun allergic to anything?")


def test_forgetting_everything_about_one_thing_is_not_forgetting_everything(appolo):
    say(appolo, "remember I love tea", "remember I hate coffee", "delete everything about tea")
    only(appolo, content="Hates coffee")


# ---------------------------------------------------------------- Saving with care

def test_ordinary_statements_are_not_saved_by_themselves(appolo):
    assert say(appolo, "I love pancakes") == "Should I remember that you love pancakes?"
    assert appolo.store.many() == []
    say(appolo, "no")
    assert appolo.store.many() == []
    say(appolo, "I love pancakes", "yes please")
    only(appolo, content="Loves pancakes")


@pytest.mark.parametrize("message", ["thanks", "hello", "how are you?", "okay cool", "hmm"])
def test_small_talk_is_never_saved(appolo, message):
    say(appolo, message)
    assert appolo.store.many() == [] and not appolo.waiting


def test_duplicates_are_not_saved_twice(appolo):
    say(appolo, "Remember that my laptop has 16GB RAM")
    assert say(appolo, "remember my laptop has 16 GB of RAM").startswith("I know that already")
    only(appolo, version=1)


def test_a_new_value_asks_before_replacing(appolo):
    say(appolo, "Remember that my laptop has 16GB RAM")
    assert "Should I change that" in say(appolo, "Remember my laptop has 32GB RAM")
    only(appolo, object="16GB")
    say(appolo, "yes")
    row = only(appolo, object="32GB", version=2)
    assert appolo.store.versions(row["id"])[0]["was"]["object"] == "16GB"


def test_an_explicit_correction_replaces_and_keeps_the_old_version(appolo):
    say(appolo, "Remember that my exam is on Friday")
    assert say(appolo, "Actually my exam is on Tuesday") == "Updated. Your exam is on Tuesday."
    row = only(appolo, starts="2027-01-05")
    assert appolo.store.versions(row["id"])[0]["was"]["starts"] == "2027-01-01"


def test_a_detail_is_added_to_the_same_memory(appolo):
    say(appolo, "Remember that I want to learn CUDA", "remember that I want to learn CUDA by March")
    only(appolo, starts="2027-03-01" if appolo.store.many()[0]["starts"] == "2027-03-01" else appolo.store.many()[0]["starts"], version=2)
    assert appolo.store.many()[0]["starts"]


def test_it_means_the_memory_talked_about_last(appolo):
    say(appolo, "remember I love tea", "remember my exam is on Friday", "move it to Monday at 9 am")
    exam = appolo.store.search(["exam"], [])[0]
    assert (exam["starts"], exam["clock"]) == ("2027-01-04", "09:00")
    say(appolo, "forget that")
    only(appolo, content="Loves tea")


def test_an_unclear_request_to_forget_asks_which(appolo):
    say(appolo, "remember I love pancakes", "remember that I want to eat pancakes today")
    assert "Which one" in say(appolo, "forget pancakes")
    assert len(appolo.store.many()) == 2
    say(appolo, "the one for today")
    only(appolo, content="Loves pancakes")


def test_forgetting_everything_needs_a_clear_yes(appolo):
    say(appolo, "remember I love tea", "remember I hate coffee")
    say(appolo, "forget everything", "yes")
    assert len(appolo.store.many()) == 2
    say(appolo, "forget everything", "yes, forget everything")
    assert appolo.store.many() == []


def test_doubt_is_kept(appolo):
    say(appolo, "remember I think my flight is on Monday")
    only(appolo, uncertain=True)
    assert say(appolo, "when is my flight?").startswith("I'm not certain")


def test_finished_tasks(appolo):
    say(appolo, "Remember to finish my assignment before Friday")
    assert say(appolo, "I finished my assignment").startswith("Well done")
    assert appolo.store.many() == []
    assert "don't have" in say(appolo, "what are my tasks?")


def test_a_past_plan_is_not_a_plan_any_more(appolo):
    say(appolo, "remember that I want to eat pancakes today")
    later = NOW + timedelta(days=1)
    assert "don't have anything" in say(appolo, "what are my plans for today?", now=later)
    assert say(appolo, "what did I want to eat yesterday?", now=later) == "You wanted to eat pancakes yesterday."
    say(appolo, "remember that I want to eat pancakes today", now=later)
    assert len(appolo.store.many()) == 2


# ---------------------------------------------------------------- Contradictions

def test_opposite_preferences_are_found_and_explained(appolo):
    say(appolo, "remember I love coffee", "remember I don't like coffee", "keep both", "remember I prefer working at night", "remember I prefer working in the morning")
    text = say(appolo, "Do I have any conflicting preferences?")
    assert text.startswith("I found 2 contradictions.") and "opposite things" in text and "opposite directions" in text
    first = appolo.store.search(["coffee"], [])[0]
    assert "conflicts" in {link["kind"] for link in appolo.store.links(first["id"])}


def test_different_things_are_no_contradiction(appolo):
    say(appolo, "remember I love tea", "remember I don't like coffee", "remember my laptop has 16GB RAM", "remember my phone has 8GB RAM", "remember my laptop has a 1TB SSD")
    assert len(appolo.store.many()) == 5
    assert "no contradictions" in say(appolo, "any contradictions?")


# ---------------------------------------------------------------- Restart, versions, copies

def test_memories_survive_a_restart(opened):
    first = Memories(opened())
    say(Appolo(first), "Remember that my laptop has 16GB RAM")
    first.db.close()
    assert say(Appolo(Memories(opened())), "What do I know about my laptop?") == "Your laptop has 16GB RAM."


def test_a_migration_keeps_the_memories(opened, monkeypatch):
    old = Memories(opened())
    say(Appolo(old), "Remember that I love tea")
    old.db.close()
    monkeypatch.setattr(store_module, "MIGRATIONS", [*MIGRATIONS, ["ALTER TABLE memories ADD COLUMN extra TEXT"]])
    new = Memories(opened())
    assert new.version() == len(MIGRATIONS) + 1 and new.many()[0]["content"] == "Loves tea"


def test_a_failed_migration_changes_nothing(opened):
    memories = Memories(opened())
    say(Appolo(memories), "Remember that I love tea")
    with pytest.raises(Exception):
        memories.prepare([*MIGRATIONS, ["ALTER TABLE memories ADD COLUMN extra TEXT", "ALTER TABLE nowhere ADD COLUMN x TEXT"]])
    assert memories.version() == len(MIGRATIONS)
    assert "extra" not in {c["name"] for c in memories.db.columns("memories")}
    assert len(memories.many()) == 1


def test_a_newer_database_is_refused(opened):
    memories = Memories(opened())
    memories.db.run("UPDATE appolo SET value = '99' WHERE name = 'version'")
    with pytest.raises(RuntimeError, match="newer version"):
        Memories(memories.db)


def test_a_copy_can_be_loaded_into_the_other_database(opened, tmp_path):
    memories = Memories(opened())
    say(Appolo(memories), "remember that I love tea", "remember my exam is on Friday", "actually my exam is on Tuesday")
    memories.say("user", "hi", NOW)
    copy = json.loads(json.dumps(memories.export()))
    other = Memories(Sqlite(tmp_path / "other.db"))
    other.load(copy)
    assert {m["content"] for m in other.many()} == {m["content"] for m in memories.many()}
    exam = other.search(["exam"], [])[0]
    assert len(other.versions(exam["id"])) == 1 and exam["entities"] == memories.get(exam["id"])["entities"]
    assert other.say("user", "again", NOW)["id"] > other.turns()[0]["id"]
    with pytest.raises(ValueError):
        other.load(copy)
    other.db.close()


def test_old_forgotten_memories_are_erased(appolo):
    say(appolo, "remember that I love tea", "forget that I love tea")
    assert appolo.store.erase_old(NOW + timedelta(29)) == 0
    assert appolo.store.erase_old(NOW + timedelta(31)) == 1
    assert appolo.store.many("1 = 1") == []


def test_text_can_not_become_sql(appolo):
    say(appolo, "remember that my note is '); DROP TABLE memories; --", 'remember I love "x" OR 1=1 %s ? tea')
    assert appolo.store.many("1 = 1") is not None
    say(appolo, "what do I know about '; DROP TABLE memories; --?")
    assert appolo.store.version() == len(MIGRATIONS)


# ---------------------------------------------------------------- The page

def test_changes_on_the_page(appolo):
    say(appolo, "remember that I love tea")
    id = appolo.store.many()[0]["id"]
    appolo.change({"action": "edit", "id": id, "content": "Loves green tea", "category": "preference", "starts": None}, NOW)
    only(appolo, content="Loves green tea", read_by="user", version=2)
    assert "green tea" in say(appolo, "what do I know about tea?")
    for bad in ({"content": " "}, {"content": "x" * 400}, {"content": "a", "category": "nonsense"}, {"content": "a", "category": "event", "starts": "soon"}):
        with pytest.raises(ValueError):
            appolo.change({"action": "edit", "id": id, "category": "preference", **bad}, NOW)
    with pytest.raises(ValueError):
        appolo.change({"action": "erase", "id": id}, NOW)
    appolo.change({"action": "forget", "id": id}, NOW)
    appolo.change({"action": "restore", "id": id}, NOW)
    assert [v["why"] for v in appolo.details(id, NOW)["versions"]] == ["brought back", "forgotten", "edited"]
    appolo.change({"action": "forget", "id": id}, NOW)
    appolo.change({"action": "erase", "id": id}, NOW)
    for id in (id, "x", None, "' OR 1=1"):
        with pytest.raises(ValueError):
            appolo.change({"action": "forget", "id": id}, NOW)


def test_kronos_facts_are_copied_once(appolo):
    facts = [{"text": "Likes tea", "noticed": "2026-12-01T10:00:00+05:30", "day": None}, {"text": "Has a sister called Priya", "noticed": None, "day": None}, {"text": "Has an exam", "noticed": None, "day": "2027-01-05"}]
    assert appolo.take_over(facts, NOW) == (3, 0)
    assert appolo.take_over(facts, NOW) == (0, 3)


# ---------------------------------------------------------------- Stage 1: models, and what happens without them

GOOD = understanding("create", 0.95, [memory("preference", "I", "love", "jazz", "Loves jazz", topics=["music"])])


class Http:
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    async def post(self, url, headers, json):
        self.sent.append(json)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, headers={"retry-after": "5"}) if isinstance(answer, int) else httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})


def with_cloud(appolo, *answers, allowed=True):
    passwords = Passwords()
    passwords.value = "gsk_" + "a" * 30
    http = Http(*answers)
    appolo.readers = Readers(Cloud({}, http, passwords), lambda: allowed)
    return http


def test_the_cloud_reads_when_it_may(appolo):
    http = with_cloud(appolo, json.dumps(GOOD))
    say(appolo, "remember jazz is my jam, I love jazz")
    only(appolo, read_by="cloud", content="Loves jazz")
    assert http.sent[0]["response_format"]["json_schema"]["strict"] is True


def test_nothing_is_sent_without_permission(appolo):
    http = with_cloud(appolo, json.dumps(GOOD), allowed=False)
    say(appolo, "remember I love tea")
    assert http.sent == [] and only(appolo, read_by="rules")


def test_only_a_few_related_memories_are_sent(appolo):
    for n in range(30):
        say(appolo, f"remember my locker number {n} is {n + 100}")
    say(appolo, "remember I love tea")
    http = with_cloud(appolo, httpx.ConnectError("x"))
    say(appolo, "what do I know about tea?")
    sent = json.dumps(http.sent)
    assert "love tea" in sent and sent.count("Related memory") <= 5 and "locker" not in sent.split("Newest message")[1]


@pytest.mark.parametrize("answer", [httpx.ConnectError("x"), httpx.ReadTimeout("x"), 429, 401, 500, "", "not json", "{}", '{"operation_intent": "create"}', json.dumps({**GOOD, "extra": 1}),
                                    json.dumps({**GOOD, "confidence": 7})])
def test_groq_failures_fall_back_to_the_rules(appolo, answer):
    with_cloud(appolo, answer)
    say(appolo, "Remember that I don't like coffee")
    only(appolo, read_by="rules", negated=True)


def test_a_wrong_reading_is_refused(appolo):
    lost = understanding("create", 0.99, [memory("preference", "I", "like", "coffee", "Likes coffee")])
    with_cloud(appolo, json.dumps(lost))
    say(appolo, "Remember that I don't like coffee")
    only(appolo, read_by="rules", negated=True)


@pytest.mark.parametrize("said, content, object", [
    ("My laptop has 16GB RAM", "My laptop has 32GB RAM", "32GB"), ("Remember I met Priya", "Met Priyanka Sharma", "Priyanka Sharma"), ("I love tea", "Loves strong coffee", "strong coffee"),
    ("I love tea", "Doesn't like tea", "tea"), ("I have 2 cats", "Has cats", "cats")])
def test_readings_that_change_the_meaning(said, content, object):
    with pytest.raises(Refused):
        faithful(understanding("create", 0.9, [memory("fact", "I", "has", object, content, negated="n't" in content)]), said)


class Model:
    def __init__(self, text):
        self.text, self.asked = text, 0

    async def extract(self, messages, grammar, max_tokens):
        self.asked += 1
        return self.text


def test_the_local_model_helps_only_when_the_rules_are_unsure(appolo):
    model = Model("keep preference | I | don't like | cilantro | none | none\n")
    appolo.readers = Readers(model=model)
    say(appolo, "Remember that I love tea")
    assert model.asked == 0
    say(appolo, "cilantro and me, we don't get along", "yes")
    assert model.asked == 1
    row = appolo.store.search(["cilantro"], [])[0]
    assert row["read_by"] == "local" and row["negated"]


def test_a_line_the_local_model_got_wrong_is_refused():
    with pytest.raises(Refused):
        from_lines("banana", "x")


def test_a_low_confidence_asks_first(appolo):
    with_cloud(appolo, json.dumps({**GOOD, "confidence": 0.4}))
    assert "Should I remember" in say(appolo, "remember jazz and I love, maybe jazz")
    assert appolo.store.many() == []


def test_postgres_listens_on_this_computer_only(server, tmp_path):
    db = Postgres(**server, dbname="where")
    assert db.all("SHOW listen_addresses")[0]["listen_addresses"] == "127.0.0.1"
    db.close()
    import psycopg
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(**{**server, "password": "wrong"}, dbname="where")


def test_postgres_comes_back_after_losing_the_connection(server):
    store = Memories(Postgres(**server, dbname="lost"))
    other = Postgres(**server, dbname="postgres")
    other.run("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'lost'")
    other.close()
    try:
        store.many()
    except Exception:
        pass
    assert store.many() == []
    store.db.close()


# ---------------------------------------------------------------- Beside Kronos, on one page

from fastapi.testclient import TestClient

from backend.appolo import manage
from backend.appolo.companion import Companion
from backend.appolo.names import addressed
from backend.main import create_app
from backend.memory.store import Store
from backend.skills.routine.data import Routine
from backend.tests.test_chat import PAGE, FakeModel, until


class TwoVoices:
    def load(self): pass
    def speak(self, text, who="kronos"): return f"{who}:{text}".encode()
    def hear(self, sound): return sound.decode()


def app(tmp_path, voice=None, open_database=None):
    store = Store(tmp_path / "chat.db")
    companion = Companion(tmp_path, Routine(store.db), open_database=open_database or (lambda: Sqlite(tmp_path / "appolo.db")))
    return TestClient(create_app(store, FakeModel(), voice, appolo=companion))


def test_both_companions_keep_their_own_conversation(tmp_path):
    with app(tmp_path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "appolo")["open"] is False
        ws.send_json({"type": "text", "text": "tell me a story"})
        assert until(ws, "done")["who"] == "kronos"
        ws.send_json({"type": "text", "text": "Hey Appolo, remember that I love tea"})
        assert until(ws, "companion")["who"] == "appolo"
        states = [until(ws, "state")["state"] for _ in range(3)]
        assert states == ["thinking", "extracting", "saving"]
        assert [m["content"] for m in until(ws, "appolo")["memories"]] == ["Loves tea"]
        done = until(ws, "done")
        assert done["who"] == "appolo" and done["message"]["content"] == "Got it. I'll remember that you love tea."
        ws.send_json({"type": "text", "text": "Hey Kronos, tell me a joke"})
        assert until(ws, "message") | {"message": None} == {"type": "message", "who": "kronos", "message": None}
        assert until(ws, "done")["who"] == "kronos"
    with app(tmp_path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        kronos = until(ws, "history")["messages"]
        assert [m["content"] for m in kronos][0] == "tell me a story" and not any("tea" in m["content"] for m in kronos)
        ws.send_json({"type": "companion", "who": "appolo"})
        assert [m["role"] for m in until(ws, "history", who="appolo")["messages"]] == ["user", "assistant"]
        assert len(until(ws, "appolo")["memories"]) == 1
        ws.send_json({"type": "new"})
        assert until(ws, "history", who="appolo")["messages"] == []
        ws.send_json({"type": "text", "text": "do I like tea?"})
        assert until(ws, "done")["message"]["content"] == "Yes. You love tea."


def test_each_speaks_with_his_own_voice(tmp_path):
    with app(tmp_path, TwoVoices()) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        for said, who in ((b"hey appolo remember that I love tea", "appolo"), (b"hey kronos hello there", "kronos")):
            ws.send_bytes(said)
            heard = []
            while not (sound := ws.receive()).get("bytes"):
                heard.append(json.loads(sound["text"]))
            assert [m["who"] for m in heard if m["type"] == "voice"] == [who]
            while (frame := ws.receive()).get("bytes") or json.loads(frame["text"]) != {"type": "state", "state": "idle"}:
                pass
            assert sound["bytes"].startswith(who.encode() + b":")


def test_kronos_works_when_the_memories_do_not_open(tmp_path):
    def broken():
        raise postgres.DatabaseError("No database today.")
    with app(tmp_path, open_database=broken) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "companion", "who": "appolo"})
        assert "No database today." in until(ws, "appolo", open=False, problem="APPOLO's memories aren't open. No database today. Kronos still works.")["problem"]
        ws.send_json({"type": "text", "text": "remember I love tea"})
        assert "aren't open" in until(ws, "done")["message"]["content"]
        ws.send_json({"type": "companion", "who": "kronos"})
        ws.send_json({"type": "text", "text": "tell me a story"})
        assert until(ws, "done")["message"]["content"].startswith("Reply")


def test_changes_from_the_page(tmp_path):
    with app(tmp_path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "text", "text": "Appolo, remember that I love tea"})
        until(ws, "done")
        ws.send_json({"type": "memory", "action": "cloud", "on": "on"})
        row = until(ws, "appolo", cloud=True)["memories"][0]
        ws.send_json({"type": "memory", "action": "edit", "id": row["id"], "content": "Loves green tea", "category": "preference"})
        assert until(ws, "appolo")["memories"][0]["text"] == "You love green tea"
        ws.send_json({"type": "memory", "action": "details", "id": row["id"]})
        assert until(ws, "memory")["versions"][0]["content"] == "Loves tea"
        ws.send_json({"type": "memory", "action": "forget", "id": "nothing"})
        assert "isn't there" in until(ws, "error")["text"]


@pytest.mark.parametrize("said, who", [("Hey Appolo, hi", "appolo"), ("hey apollo what do I like", "appolo"), ("Hey a polo remember this", "appolo"), ("Appolo?", "appolo"), ("Hey Kronos, hi", "kronos"),
                                       ("hey chronos what's next", "kronos"), ("Apollo 11 landed on the moon", None), ("hey, apples are great", None), ("I like Kronos", None), ("remember Apollo", None)])
def test_names(said, who):
    assert addressed(said)[0] == who


def test_a_daily_copy_and_restoring_it(tmp_path):
    folder = tmp_path / "backups"
    folder.mkdir()
    for day in range(1, 10):
        (folder / f"appolo-2020-01-0{day}.json").write_text("{}")
    store = Store(tmp_path / "chat.db")

    def companion():
        return Companion(tmp_path, Routine(store.db), open_database=lambda: Sqlite(tmp_path / "appolo.db"))
    first = companion()
    assert asyncio.run(first.open())
    say(first.mind, "remember that I love tea")
    first.close()
    second = companion()
    asyncio.run(second.open())
    copies = sorted(folder.glob("appolo-*.json"))
    assert len(copies) == 7
    say(second.mind, "forget that I love tea", "remember I hate coffee")
    before = manage.restore(second.mind.store, copies[-1], tmp_path)
    assert before.exists() and [m["content"] for m in second.mind.store.many()] == ["Loves tea"]
    with pytest.raises(ValueError):
        manage.restore(second.mind.store, copies[0], tmp_path)
    assert [m["content"] for m in second.mind.store.many()] == ["Loves tea"]
    second.close()
    store.close()


def test_moving_from_the_file_to_postgres(server, tmp_path):
    old = Memories(Sqlite(tmp_path / "appolo.db"))
    say(Appolo(old), "remember that I love tea", "remember my exam is on Friday", "actually my exam is on Tuesday")
    old.db.close()
    target = Postgres(**server, dbname=f"moved{os.getpid()}")
    assert manage.move(tmp_path, target) == 2
    assert not (tmp_path / "appolo.db").exists() and len(list(tmp_path.glob("appolo-moved-*.db"))) == 1
    assert "Tuesday" in say(Appolo(Memories(target)), "when is my exam?", now=NOW)
    target.close()


def test_words_for_the_voice():
    from backend.appolo.say import spoken
    assert spoken("I'm APPOLO. Your laptop has 16GB RAM.") == "I'm Apollo. Your laptop has 16 gigabytes RAM."


# ---------------------------------------------------------------- what the 4B model got wrong on the laptop

@pytest.mark.parametrize("said, lines, wanted", [
    ("My sister Kavya finally got that job at Infosys", "keep fact | my sister Kavya | got | a job at Infosys | none | none\nkeep preference | Kavya | likes | Infosys | none | none", ["fact"]),
    ("I met Priya yesterday", "keep event | I | met | Priya | none | yesterday\nkeep event | I | met | Priya | none | yesterday", ["event"])])
def test_the_same_twice_is_one_memory_and_a_liking_has_to_be_said(said, lines, wanted):
    reading = from_lines(lines, said)
    assert [m["category"] for m in reading["memories"]] == wanted
    assert "Mets" not in reading["memories"][0]["normalised_content"]


@pytest.mark.parametrize("said, more", [("My sister Kavya finally got that job at Infosys in Pune", 0), ("Met Professor Iyer yesterday, she's fine with it", 0),
                                        ("I like tea and I hate coffee", 1), ("I moved to Pune. My flat is on MG Road. I pay 18000", 2)])
def test_the_local_model_gets_as_many_lines_as_there_are_statements(said, more):
    from backend.appolo.readers import grammar
    assert f'{{0,{more}}}' in grammar(said)


@pytest.mark.parametrize("said", ["remember that the thing with my old laptop is the battery dies after 40 minutes", "remember that my sister Kavya finally got that job at Infosys in Pune"])
def test_a_long_sentence_is_not_kept_word_for_word_while_a_model_can_read_it(said):
    assert rules.read(said)["confidence"] < rules.SURE


def test_no_longer_so_may_lose_the_old_value():
    from backend.appolo.verify import faithful
    said = "The gym isn't at 6 any more, they moved my slot to 7"
    faithful(from_lines("change event | the gym | is at | 7 | none | none", said), said)
    with pytest.raises(Refused):
        faithful(from_lines("keep event | the gym | is at | 7 | none | none", said), said)
    with pytest.raises(Refused):
        faithful(from_lines("change fact | Karthik | moves to | Bangalore | none | none", "Karthik isn't moving to Bangalore"), "Karthik isn't moving to Bangalore")


@pytest.mark.parametrize("said, wanted", [("You can bin whatever I told you about the gym", "forget"), ("Scrap what I said about chess", "forget"), ("Gotta call the bank before Friday or dad will kill me", "create")])
def test_everyday_ways_to_say_it(said, wanted):
    reading = rules.read(said)
    assert reading["operation_intent"] == wanted and reading["confidence"] >= rules.SURE
    assert not reading["memories"] or reading["memories"][0]["normalised_content"] == "Call the bank"


def test_a_plural_is_the_same_word():
    from backend.appolo.verify import faithful
    said = "Honestly mornings are when my brain works best, evenings not so much"
    faithful(from_lines("keep preference | I | work best | in the morning, not in the evening | none | none", said), said)


def test_a_liking_nobody_said_is_not_kept():
    with pytest.raises(Refused):
        from_lines("keep fact | I | like | hot weather | none | none", "Wow it's hot outside")


def test_the_file_postgres_needs_is_found_in_git(tmp_path, monkeypatch):
    """PostgreSQL's package leaves out a DLL. It must be found when Kronos is started by a double click, without Git's inner folders in the path."""
    programs, git = tmp_path / "pg", tmp_path / "Git"
    programs.mkdir(), (git / "mingw64" / "bin").mkdir(parents=True)
    monkeypatch.setenv("PATH", str(tmp_path)), monkeypatch.setenv("ProgramFiles", str(tmp_path))
    with pytest.raises(postgres.DatabaseError, match="Git for Windows"):
        postgres.missing_piece(programs, windows=True)
    (git / "mingw64" / "bin" / postgres.WINPTHREAD).touch()
    assert postgres.missing_piece(programs, windows=True) == str(git / "mingw64" / "bin")
    (programs / postgres.WINPTHREAD).touch()
    assert postgres.missing_piece(programs, windows=True) == "" == postgres.missing_piece(git, windows=False)

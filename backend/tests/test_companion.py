"""Everyday conversation: the cloud switch and what it may see, falling back to the local model, and noticing things."""
import asyncio
import json
import sqlite3
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.brain.cloud import MODEL, Cloud
from backend.main import create_app
from backend.memory.store import Store
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill
from backend.tests.test_chat import PAGE, FakeModel, until
from backend.tests.test_routine import NOW, Scripted

KEY = "gsk_" + "a" * 40


class Passwords:
    key = ""
    def get(self): return self.key
    def put(self, key): self.key = key


class Provider:
    """Stands in for the cloud and records what it was sent."""

    def __init__(self): self.sent, self.status, self.headers, self.broken = [], 200, {"x-ratelimit-remaining-requests": "99"}, False

    def __call__(self, request):
        if self.broken:
            raise httpx.ConnectError("secret " + KEY)
        assert request.headers["authorization"] == f"Bearer {KEY}"
        if request.url.path.endswith("/models"):
            return httpx.Response(self.status, json={})
        self.sent.append(json.loads(request.content))
        parts = [{"choices": [{"delta": {"content": p}}]} for p in ("Hey ", "you")]
        return httpx.Response(self.status, headers=self.headers, text="".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n")


class Local(FakeModel):
    """Picks "list" for questions about the routine, and otherwise chats."""
    async def complete(self, messages, grammar, max_tokens): return "list" if "routine" in messages[-1]["content"].split("User:")[-1] else "chat"


@pytest.fixture
def app(tmp_path):
    store, provider, passwords = Store(tmp_path / "a.db"), Provider(), Passwords()
    data = Routine(store.db)
    data.replace([{"activity": "Swim", "days": "0123456", "start": "07:00"}], date(2026, 12, 1))
    data.add_fact("secret hobby")
    cloud = Cloud(data, httpx.AsyncClient(transport=httpx.MockTransport(provider)), passwords)
    with TestClient(create_app(store, Local(), cloud=cloud)) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.provider, ws.passwords, ws.db, ws.cloud = provider, passwords, store.db, cloud
        until(ws, "state")
        yield ws


def say(ws, text) -> dict:
    ws.send_json({"type": "text", "text": text})
    message = until(ws, "done")["message"]
    until(ws, "state")
    return message


def change(ws, **what) -> dict:
    ws.send_json({"type": "cloud", **what})
    return until(ws, "routine")["cloud"]


def test_the_switch_is_off_until_turned_on(app):
    assert say(app, "hello")["source"] == "local"
    state = change(app, action="connect", key=KEY)
    assert state["connected"] and not state["on"] and not state["shares"]
    assert say(app, "hello")["source"] == "local" and app.provider.sent == []
    assert change(app, action="turn", on="on")["on"]
    answer = say(app, "hello again")
    assert (answer["source"], answer["content"]) == ("cloud", "Hey you") and app.provider.sent[0]["model"] == MODEL
    assert not change(app, action="turn", on="off")["on"]
    assert say(app, "and now")["source"] == "local" and len(app.provider.sent) == 1


def test_the_cloud_sees_only_its_own_conversation_unless_allowed(app):
    say(app, "a local secret")
    change(app, action="connect", key=KEY)
    change(app, action="turn", on="on")
    say(app, "first")
    assert say(app, "what is my routine")["source"] == "routine"
    say(app, "second")
    sent = json.dumps(app.provider.sent)
    assert [m["content"] for m in app.provider.sent[-1]["messages"][1:]] == ["first", "Hey you", "second"]
    assert not any(word in sent for word in ("Swim", "swim", "secret", "my routine"))
    change(app, action="turn", shares="on")
    say(app, "third")
    sent = json.dumps(app.provider.sent[-1])
    assert "Swim" in sent and "secret hobby" in sent and "a local secret" in sent


@pytest.mark.parametrize("status, words", [(429, "limit is reached"), (401, "didn't accept the key"), (503, "status 503"), (None, "couldn't reach")])
def test_the_local_model_answers_when_the_cloud_cannot(app, status, words):
    change(app, action="connect", key=KEY)
    change(app, action="turn", on="on")
    app.provider.status, app.provider.broken = status or 200, status is None
    assert say(app, "hello")["source"] == "local"
    assert words in app.cloud.state()["problem"] and KEY not in app.cloud.state()["problem"]
    say(app, "again")
    assert len(app.provider.sent) == {429: 1, None: 0}.get(status, 2)  # no more tries until the limit has passed


def test_the_key_stays_in_the_password_store(app):
    state = change(app, action="connect", key=KEY)
    assert app.passwords.key == KEY and KEY not in json.dumps(state) and KEY not in "\n".join(app.db.iterdump())
    state = change(app, action="forget")
    assert app.passwords.key == "" and not state["connected"] and not state["on"]


def test_a_wrong_key_is_not_saved(app):
    app.send_json({"type": "cloud", "action": "connect", "key": "hello"})
    assert "gsk_" in until(app, "error")["text"]
    app.provider.status = 401
    app.send_json({"type": "cloud", "action": "connect", "key": KEY})
    assert "didn't accept" in until(app, "error")["text"] and app.passwords.key == ""


@pytest.fixture
def friend():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return RoutineSkill(Routine(db), Scripted())


def ask(skill, message, line):
    skill.model.lines = [line]
    return asyncio.run(skill.answer(message, "", NOW))


def test_it_notices_what_the_user_mentions_and_keeps_chatting(friend):
    assert ask(friend, "my exam is on friday and im so nervous", "note has an exam on Friday and is nervous") is None
    fact = friend.data.facts()[0]
    assert fact["text"].startswith("has an exam on Friday and is nervous (Friday") and fact["noticed"] and fact["day"] > NOW.date().isoformat()
    assert friend.noticed and "exam" not in friend.background()  # already in this conversation
    friend.start_conversation()
    assert "exam" in friend.background()


@pytest.mark.parametrize("message, line", [
    ("im so tired", "note has a sister called Maya"), ("should i learn chess?", "note wants to learn chess"), ("hello", "chat")])
def test_it_does_not_make_things_up(friend, message, line):
    assert ask(friend, message, line) is None and friend.data.facts() == []


def test_noticing_can_be_turned_off(friend):
    friend.change({"action": "settings", "notices": "off"}, NOW)
    assert ask(friend, "i love chess", "note loves chess") is None and friend.data.facts() == [] and not friend.state(NOW)["notices"]


def test_an_unexpected_error_does_not_leave_the_page_waiting(app, monkeypatch):
    async def broken(*args): raise TypeError("bug")
    monkeypatch.setattr(RoutineSkill, "_answer", broken)
    app.send_json({"type": "text", "text": "hello"})
    assert "went wrong" in until(app, "error")["text"]
    until(app, "state", state="idle")


def test_calling_it_by_name_changes_nothing_else():
    from backend.skills.routine.skill import CALLED
    for said, meant in {"Hey Kronos, what's next?": "what's next?", "Chronos delete gym": "delete gym", "what's next, Kronos?": "what's next?",
                        "yes Kronos": "yes", "Kronos?": "Kronos?", "what is Kronos about": "what is Kronos about", "hey, add gym at 6": "hey, add gym at 6"}.items():
        assert CALLED.sub("", said) == meant

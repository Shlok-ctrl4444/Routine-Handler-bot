import asyncio
import json
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.brain.model import ModelError
from backend.brain.prompt import BLOCK, MAX_CHARS, build
from backend.main import create_app
from backend.memory.store import Store
from backend.voice.voice import HEARING_RATE, MAX_SECONDS, Sentences

PAGE = {"origin": "http://127.0.0.1:8780"}


class FakeModel:
    """Answers 'Reply <n>.' and records what it was asked. 'slow' never finishes; 'fail' breaks midway."""
    def __init__(self): self.asked = []
    async def start(self): pass
    async def close(self): pass
    async def complete(self, messages, grammar, max_tokens): return "chat"

    async def reply(self, messages):
        self.asked.append(messages)
        yield "Reply "
        if "slow" in messages[-1]["content"]:
            await asyncio.sleep(60)
        if "fail" in messages[-1]["content"]:
            raise ModelError("The model server is not answering.")
        yield f"{len(self.asked)}."


@pytest.fixture
def path(tmp_path): return tmp_path / "chat.db"


class FakeVoice:
    """Speaks text as its own bytes, and hears bytes as text."""
    def load(self): pass
    def speak(self, text, character="woman"):
        if "3" in text: raise RuntimeError("no voice")
        return text.encode()
    def hear(self, sound): return sound.decode().strip()


def client(path, model=None, voice=None): return TestClient(create_app(Store(path), model or FakeModel(), voice))


def until(ws, kind, **match):
    while True:
        m = ws.receive_json()
        if m["type"] == kind and all(m[k] == v for k, v in match.items()):
            return m


def test_ten_messages_then_reload_and_restart(path):
    model = FakeModel()
    with client(path, model) as c:
        with c.websocket_connect("/ws", headers=PAGE) as ws:
            assert until(ws, "history")["messages"] == []
            for i in range(10):
                ws.send_json({"type": "text", "text": f"Question {i}"})
                assert until(ws, "done")["message"]["content"] == f"Reply {i + 1}."
        with c.websocket_connect("/ws", headers=PAGE) as ws:
            seen = until(ws, "history")["messages"]
    assert [m["content"] for m in seen[:2]] == ["Question 0", "Reply 1."] and len(seen) == 20
    assert model.asked[-1][1]["content"] == "Question 0"
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "history")["messages"] == seen


def test_stop_keeps_the_partial_answer_and_chat_continues(path):
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "text", "text": "slow one"})
        until(ws, "token")
        ws.send_json({"type": "stop"})
        message = until(ws, "done")["message"]
        assert message["content"] == "Reply " and message["stopped"]
        until(ws, "state", state="idle")
        ws.send_json({"type": "text", "text": "next"})
        assert until(ws, "done")["message"]["content"] == "Reply 2."


def test_closing_the_page_mid_answer_saves_it_and_frees_the_model(path):
    with client(path) as c:
        with c.websocket_connect("/ws", headers=PAGE) as ws:
            ws.send_json({"type": "text", "text": "slow one"})
            until(ws, "token")
        with c.websocket_connect("/ws", headers=PAGE) as ws:
            assert until(ws, "history")["messages"][-1]["content"] == "Reply "
            ws.send_json({"type": "text", "text": "next"})
            until(ws, "done")


def test_model_failure_is_reported(path):
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "text", "text": "fail"})
        assert "not answering" in until(ws, "error")["text"]
        until(ws, "state", state="idle")


def test_new_chat_starts_empty(path):
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "text", "text": "hello"})
        until(ws, "done")
        ws.send_json({"type": "new"})
        assert until(ws, "history")["messages"] == []


def test_other_websites_are_refused(path):
    with client(path) as c, pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws", headers={"origin": "https://example.com"}):
            pass


def test_long_chats_are_trimmed_in_blocks():
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i} today " + "x" * 400} for i in range(41)]
    out = build(history, datetime(2026, 12, 22, 9, 5))
    first = int(out[1]["content"].split()[0])
    assert first % BLOCK == 0 and out[1]["role"] == "user"
    assert sum(len(m["content"]) for m in history[first:]) <= MAX_CHARS
    assert out[-1]["content"].startswith("[Now: Tuesday 22 December 2026, 09:05]\n40 ")


@pytest.mark.parametrize("text, timed", [
    ("What should I do next?", True), ("What time is it?", True), ("Plan my evening today", True),
    ("What time do I study?", False), ("Thanks!", False), ("I know my knowledge test is at 9", False)])
def test_time_is_only_given_when_it_matters(text, timed):
    out = build([{"role": "user", "content": text}], datetime(2026, 12, 22, 9, 5))
    assert out[-1]["content"].startswith("[Now:") == timed


def everything_until_idle(ws):
    """Returns (json messages, sounds) up to the end of an answer."""
    seen, sounds = [], []
    while True:
        frame = ws.receive()
        if frame.get("bytes"):
            sounds.append(frame["bytes"])
            continue
        seen.append(json.loads(frame["text"]))
        if seen[-1] == {"type": "state", "state": "idle"}:
            return seen, sounds


def test_answers_are_spoken_and_spoken_questions_are_saved(path):
    with client(path, voice=FakeVoice()) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "history")["voice"] is True
        until(ws, "state", state="idle")
        ws.send_json({"type": "text", "text": "typed"})
        assert everything_until_idle(ws)[1] == [b"Reply 1."]
        ws.send_bytes(b"spoken question")
        seen, sounds = everything_until_idle(ws)
        assert sounds == [b"Reply 2."]
        assert [m["message"]["content"] for m in seen if m["type"] in ("message", "done")] == ["spoken question", "Reply 2."]
        ws.send_json({"type": "text", "text": "the voice breaks on this one"})
        seen, sounds = everything_until_idle(ws)
        assert not sounds and "voice stopped" in next(m["text"] for m in seen if m["type"] == "error")
        ws.send_json({"type": "new"})
        until(ws, "history")
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "history")["voice"] is False


def test_the_character_decides_the_voice_and_is_remembered(path):
    class Both(FakeVoice):
        def speak(self, text, character): return character.encode()
    with client(path, voice=Both()) as c, c.websocket_connect("/ws", headers=PAGE) as ws, c.websocket_connect("/ws", headers=PAGE) as other:
        assert until(ws, "routine")["character"] == until(other, "routine")["character"] == "woman"
        until(ws, "state", state="idle")
        ws.send_json({"type": "text", "text": "hello"})
        assert everything_until_idle(ws)[1] == [b"woman"]
        ws.send_json({"type": "character", "name": "man"})
        assert until(ws, "routine")["character"] == until(other, "routine", character="man")["character"] == "man"
        ws.send_json({"type": "text", "text": "hello"})
        assert everything_until_idle(ws)[1] == [b"man"]
        ws.send_json({"type": "character", "name": "dragon"})
        assert until(ws, "routine")["character"] == "man"
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "routine")["character"] == "man"


def test_silence_long_recordings_and_voice_off_are_explained(path):
    with client(path, voice=FakeVoice()) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        until(ws, "state", state="idle")
        ws.send_bytes(b"   ")
        assert "didn't catch" in until(ws, "error")["text"]
        until(ws, "state", state="idle")
        ws.send_bytes(b"x" * (MAX_SECONDS * HEARING_RATE * 2 + 2))
        assert "under 60 seconds" in until(ws, "error")["text"]
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        until(ws, "state", state="idle")
        ws.send_bytes(b"hello")
        assert "not turned on" in until(ws, "error")["text"]


def test_stopping_the_voice_does_not_save_the_answer_twice(path):
    class SlowVoice(FakeVoice):
        def speak(self, text, character): time.sleep(0.5); return b"late"
    with client(path, voice=SlowVoice()) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        until(ws, "state", state="idle")
        ws.send_json({"type": "text", "text": "hello"})
        until(ws, "state", state="speaking")
        ws.send_json({"type": "stop"})
        seen, sounds = everything_until_idle(ws)
        assert not sounds and len(seen) == 1
        ws.send_json({"type": "text", "text": "again"})
        assert everything_until_idle(ws)[1] == [b"late"]
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert [m["content"] for m in until(ws, "history")["messages"]] == ["hello", "Reply 1.", "again", "Reply 2."]


def test_speech_starts_at_the_first_comma_and_skips_symbols():
    cutter = Sentences()
    pieces = [p for word in "Good morning, Sam. **Study** at 9:00, then rest! \U0001f600 ".split(" ") for p in cutter.add(word + " ")]
    assert pieces + cutter.rest() == ["Good morning,", "Sam.", "Study at 9:00, then rest!"]


def test_routine_by_chat_and_by_page_reaches_every_open_page(path):
    with client(path) as c:
        with c.websocket_connect("/ws", headers=PAGE) as ws, c.websocket_connect("/ws", headers=PAGE) as other:
            assert until(ws, "routine")["items"] == []
            until(other, "routine")
            ws.send_json({"type": "text", "text": "I wake at 7, study from 9 to 12, walk at 6"})
            draft = until(ws, "routine")["draft"]
            assert "Shall I save it?" in until(ws, "done")["message"]["content"]
            assert [i["start"] for i in draft] == ["07:00", "09:00", "18:00"] == [i["start"] for i in until(other, "routine")["draft"]]
            ws.send_json({"type": "routine", "action": "save", "items": [{**draft[0], "start": "06:45"}, *draft[1:]]})
            state = until(other, "routine")
            assert state["draft"] is None and state["items"][0]["start"] == "06:45"
            until(ws, "routine")
            ws.send_json({"type": "routine", "action": "save", "items": [{"activity": "Walk", "days": "", "start": "18:00"}]})
            assert "at least one day" in until(ws, "error")["text"]
            assert len(until(ws, "routine")["items"]) == 3
            ws.send_json({"type": "routine", "action": "mark"})
            assert "didn't work" in until(ws, "error")["text"]
            until(ws, "routine")
            ws.send_json({"type": "routine", "action": "add_task", "text": "buy milk"})
            task = until(ws, "routine")["tasks"][0]
            ws.send_json({"type": "routine", "action": "finish_task", "id": task["id"]})
            assert until(ws, "routine")["tasks"] == []
    with client(path) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert len(until(ws, "routine")["items"]) == 3


def test_ordinary_chat_knows_the_routine(path):
    model = FakeModel()
    with client(path, model) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.send_json({"type": "routine", "action": "save", "items": [{"activity": "Walk", "days": "0123456", "start": "18:00"}]})
        ws.send_json({"type": "text", "text": "Any tips?"})
        until(ws, "done")
    assert "Walk at 6 PM every day" in model.asked[0][0]["content"]

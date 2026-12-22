import asyncio
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.brain.model import ModelError
from backend.brain.prompt import BLOCK, MAX_CHARS, build
from backend.main import create_app
from backend.memory.store import Store

PAGE = {"origin": "http://127.0.0.1:8780"}


class FakeModel:
    """Answers 'Reply <n>.' and records what it was asked. 'slow' never finishes; 'fail' breaks midway."""
    def __init__(self): self.asked = []
    async def start(self): pass
    async def close(self): pass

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


def client(path, model=None): return TestClient(create_app(Store(path), model or FakeModel()))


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

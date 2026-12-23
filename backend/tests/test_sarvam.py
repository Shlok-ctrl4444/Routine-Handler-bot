"""The Sarvam voice: its key and switch, what it is sent, and the usual voice taking over."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.memory.store import Store
from backend.skills.routine.data import Routine
from backend.tests.test_chat import PAGE, FakeModel, FakeVoice, until
from backend.voice.sarvam import MODEL, VOICES, Sarvam

KEY = "sk_" + "b" * 32
SOUND = bytes(range(256)) * 100  # 25,600 bytes


class Passwords:
    key = ""
    def get(self): return self.key
    def put(self, key): self.key = key


class Pieces(httpx.AsyncByteStream):
    def __init__(self, breaks): self.breaks = breaks

    async def __aiter__(self):
        for at in range(0, len(SOUND), 3001):  # odd, so pieces end mid-sample
            if self.breaks and at > 15_000:
                raise httpx.ReadError("secret " + KEY)
            yield SOUND[at:at + 3001]


class Provider:
    def __init__(self): self.sent, self.status, self.offline, self.breaks = [], 200, False, False

    def __call__(self, request):
        if self.offline:
            raise httpx.ConnectError("secret " + KEY)
        assert request.headers["api-subscription-key"] == KEY
        self.sent.append(json.loads(request.content))
        return httpx.Response(self.status, stream=Pieces(self.breaks)) if self.status == 200 else httpx.Response(self.status, json={"error": {}})


@pytest.fixture
def app(tmp_path):
    store, provider, passwords = Store(tmp_path / "a.db"), Provider(), Passwords()
    sarvam = Sarvam(Routine(store.db), httpx.AsyncClient(transport=httpx.MockTransport(provider)), passwords)
    with TestClient(create_app(store, FakeModel(), FakeVoice(), sarvam=sarvam)) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        ws.provider, ws.passwords, ws.db, ws.sarvam = provider, passwords, store.db, sarvam
        until(ws, "state")
        yield ws


def change(ws, **what) -> dict:
    ws.send_json({"type": "sarvam", **what})
    return until(ws, "routine")["sarvam"]


def sound_after(ws, message) -> bytes:
    """What the page hears until the assistant is idle again."""
    ws.send_json(message)
    heard, sizes = b"", []
    while True:
        frame = ws.receive()
        if frame.get("bytes"):
            sizes.append(len(frame["bytes"]))
            heard += frame["bytes"]
        elif json.loads(frame["text"]) == {"type": "state", "state": "idle"}:
            assert all(size % 2 == 0 for size in sizes) or not heard.startswith(SOUND[:9])  # never half a sample
            return heard


def ask(ws): return sound_after(ws, {"type": "text", "text": "hello"})


def test_without_a_key_the_usual_voice_speaks(app):
    assert ask(app) == b"Reply 1." and app.provider.sent == []


def test_connecting_turns_it_on_and_the_whole_sound_arrives(app):
    state = change(app, action="connect", key=f" {KEY} ")
    assert state["connected"] and state["on"] and app.passwords.key == KEY and KEY not in json.dumps(state)
    assert ask(app) == SOUND
    sent = app.provider.sent[-1]
    assert (sent["text"], sent["model"], sent["language_code"], sent["speaker"]) == ("Reply 1.", MODEL, "en-IN", next(iter(VOICES)))
    assert app.sarvam.data.get("sarvam_characters") == str(len("Hello.Reply 1."))
    assert KEY not in "\n".join(app.db.iterdump())
    assert not change(app, action="turn", on="off")["on"]
    assert ask(app) == b"Reply 2."


def test_the_voice_can_be_changed_and_heard(app):
    change(app, action="connect", key=KEY)
    other = list(VOICES)[1]
    assert change(app, action="turn", voice=other)["voice"] == other
    assert change(app, action="turn", voice="made_up")["voice"] == other
    assert SOUND in sound_after(app, {"type": "sarvam", "action": "try"}) and app.provider.sent[-1]["speaker"] == other


@pytest.mark.parametrize("status, words", [(402, "credit has run out"), (403, "didn't accept the key"), (429, "too many requests"), (500, "status 500"), (None, "couldn't reach")])
def test_the_usual_voice_takes_over(app, status, words):
    change(app, action="connect", key=KEY)
    app.provider.status, app.provider.offline = status or 200, status is None
    assert ask(app) == b"Reply 1." and words in app.sarvam.problem and KEY not in app.sarvam.problem
    tries = len(app.provider.sent)
    assert ask(app) == b"Reply 2." and len(app.provider.sent) == tries  # it doesn't keep trying
    app.provider.status, app.provider.offline = 200, False
    assert change(app, action="turn", on="on")["problem"] == ""
    assert ask(app) == SOUND


def test_it_comes_back_by_itself(app):
    change(app, action="connect", key=KEY)
    app.provider.offline = True
    ask(app)
    app.provider.offline, app.sarvam.wait_until = False, 0.0  # a minute later
    assert ask(app) == SOUND and app.sarvam.problem == ""


def test_the_usual_voice_repeats_a_sentence_that_broke_off(app):
    change(app, action="connect", key=KEY)
    app.provider.breaks = True
    heard = ask(app)
    assert heard.endswith(b"Reply 1.") and heard[:100] == SOUND[:100]


@pytest.mark.parametrize("key, status", [("short", 200), ("has spaces in the middle of it", 200), (KEY, 403), (KEY, 402)])
def test_a_key_that_does_not_work_is_not_kept(app, key, status):
    app.provider.status = status
    app.send_json({"type": "sarvam", "action": "connect", "key": key})
    assert until(app, "error")["text"] and not until(app, "routine")["sarvam"]["connected"] and app.passwords.key == ""
    app.provider.status = 200
    assert ask(app) == b"Reply 1."


def test_a_bad_new_key_keeps_the_working_one(app):
    change(app, action="connect", key=KEY)
    app.send_json({"type": "sarvam", "action": "connect", "key": "short"})
    assert until(app, "error") and until(app, "routine")["sarvam"]["on"] and ask(app) == SOUND


def test_removing_the_key(app):
    change(app, action="connect", key=KEY)
    state = change(app, action="forget")
    assert not state["connected"] and not state["on"] and app.passwords.key == ""
    assert ask(app) == b"Reply 1."


def test_nothing_is_offered_when_speech_is_off(tmp_path):
    with TestClient(create_app(Store(tmp_path / "a.db"), FakeModel())) as c, c.websocket_connect("/ws", headers=PAGE) as ws:
        assert until(ws, "routine")["sarvam"] is None

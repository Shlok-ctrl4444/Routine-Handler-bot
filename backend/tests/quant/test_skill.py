"""The framework, QUANT's process and its models. The models are stand-ins: no key and no internet is used."""
import asyncio
import json
import os
import sys

import httpx
import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from backend.skills.framework import FINGERS, Gem, Line, Registry, Skill, SkillError, Tools
from backend.skills.registry import GEMS, for_phone

KEY, ACCOUNT = "k" * 40, "a" * 32


class Safe:
    kept: dict = {}
    def __init__(self, name): self.name = name
    def get(self): return Safe.kept.get(self.name, "")
    def put(self, key): Safe.kept[self.name] = key


@pytest.fixture(autouse=True)
def empty_safe(): Safe.kept = {}


class Echo(Skill):
    made = 0
    def __init__(self, tools): super().__init__(tools); Echo.made += 1; self.log = []
    async def open(self): self.log.append("open"); return {"hello": 1}
    async def rest(self): self.log.append("rest")
    async def ask(self, do, args, notify):
        if do == "fail": raise SkillError("No.")
        if do == "crash": raise ZeroDivisionError
        if do == "slow": await asyncio.sleep(30)
        await notify({"say": "wait"}); return args


def test_only_quant_is_assigned_and_the_others_say_so():
    laptop, phone = Registry(GEMS, "laptop").state(), for_phone().state()
    assert [g["finger"] for g in laptop] == list(FINGERS) and [g["finger"] for g in laptop if g["ready"]] == ["index"]
    assert all(g["skill"] is None and "No skill" in g["why"] for g in laptop if g["finger"] != "index")
    assert [g["finger"] for g in phone if g["ready"]] == ["index"]
    elsewhere = Registry(tuple(Gem(f, f, f.title(), module="x:Y") for f in FINGERS), "phone")
    assert "laptop" in elsewhere.state()[0]["why"]
    with pytest.raises(SkillError): elsewhere.get("thumb")


def test_nothing_heavy_is_loaded_before_quant_is_opened():
    import subprocess
    code = "import backend.main, backend.phone, sys; print([m for m in ('pandas','duckdb','scipy','statsmodels','yfinance','backend.skills.quant') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


def test_a_registry_with_a_mistake_is_refused():
    with pytest.raises(ValueError): Registry(GEMS[:4], "laptop")
    with pytest.raises(ValueError): Registry(tuple(Gem(f, "same", module="x:Y") for f in FINGERS), "laptop")


def test_a_skill_gets_only_what_its_gem_lists(tmp_path):
    tools = Tools(Gem("thumb", "x", module="x:Y", may=("folder",)), tmp_path, Safe)
    assert tools.folder == tmp_path / "x"
    with pytest.raises(PermissionError): tools.passwords("Bank")
    with pytest.raises(PermissionError): tools.check_internet()


def app(registry):
    a = FastAPI()
    @a.websocket("/skills")
    async def s(socket: WebSocket): await socket.accept(); await Line(socket, registry).run()
    return TestClient(a)


def until(ws, id):
    events = []
    while True:
        m = ws.receive_json()
        if m["id"] == id and "ok" in m: return m, events
        events.append(m)


def test_the_line(tmp_path):
    Echo.made = 0
    r = Registry((Gem("thumb", "echo", "Echo", "", f"{__name__}:Echo"), *(Gem(f) for f in FINGERS[1:])), "laptop", tmp_path, Safe); sys.modules.setdefault(__name__, sys.modules[__name__])
    with app(r) as c, c.websocket_connect("/skills") as ws:
        ws.send_json({"id": 1, "skill": "echo", "do": "say"}); assert until(ws, 1)[0]["error"] == "Open the skill first."
        ws.send_json({"id": 2, "skill": "echo", "do": "open"}); assert until(ws, 2)[0]["result"] == {"hello": 1}
        ws.send_json({"id": 3, "skill": "echo", "do": "say", "args": {"a": 1}}); done, events = until(ws, 3)
        assert done["result"] == {"a": 1} and events == [{"id": 3, "event": {"say": "wait"}}]
        ws.send_json({"id": 4, "skill": "echo", "do": "fail"}); assert until(ws, 4)[0]["error"] == "No."
        ws.send_json({"id": 5, "skill": "echo", "do": "crash"}); assert "not affected" in until(ws, 5)[0]["error"]
        ws.send_json({"id": 6, "skill": "echo", "do": "slow"}); ws.send_json({"id": 7, "do": "cancel", "of": 6}); assert until(ws, 6)[0]["error"] == "Stopped."
        ws.send_json({"id": 8, "skill": "nope", "do": "open"}); assert not until(ws, 8)[0]["ok"]
        ws.send_json({"id": 9, "skill": "echo", "do": "leave"}); assert until(ws, 9)[0]["ok"]
    assert r.awake["echo"].log == ["open", "rest"] and Echo.made == 1


# From here on QUANT itself, with its real process -----------------------------------------------------------------------------------

def quant(tmp_path, answer=None):
    pytest.importorskip("statsmodels"); pytest.importorskip("duckdb")
    from backend.skills.quant.skill import Quant
    return Quant(Tools(GEMS[1], tmp_path, Safe), httpx.AsyncClient(transport=httpx.MockTransport(answer or (lambda r: httpx.Response(500)))))


CSV = "date,close\n" + "\n".join(f"{d},{100 + (i * 7919 % 97) / 10 + i / 50:.2f}" for i, d in enumerate(__import__("pandas").bdate_range("2020-01-01", periods=500).strftime("%Y-%m-%d"))) if __import__("importlib").util.find_spec("pandas") else ""


async def nothing(event): pass


def test_ten_openings_leave_no_process_behind(tmp_path, monkeypatch):
    q = quant(tmp_path); monkeypatch.setattr("backend.skills.quant.skill.REST_SECONDS", 0.05)
    async def go():
        pids = set()
        for _ in range(10):
            await q.open(); pids.add(q.worker.process.pid); await q.rest(); await asyncio.sleep(0.02); await q.open()  # opened again before it went
            await q.rest(); await asyncio.sleep(0.3); assert not q.worker.awake
        await q.close(); return pids
    pids = asyncio.run(go())
    assert len(pids) == 10
    if os.name == "posix":
        for pid in pids:
            with pytest.raises(ProcessLookupError): os.kill(pid, 0)


def test_data_stays_and_a_stopped_calculation_does_not_break_it(tmp_path):
    q = quant(tmp_path)
    async def go():
        await q.open(); await q.ask("import_csv", {"symbol": "MINE", "csv": CSV}, nothing)
        job = asyncio.create_task(q.ask("arima", {"dataset": "csv:MINE:1d:not-stated"}, nothing)); await asyncio.sleep(0.3); job.cancel()
        with pytest.raises(asyncio.CancelledError): await job
        about = (await q.open())["about"]; assert [d["symbol"] for d in about["datasets"]] == ["MINE"]
        with pytest.raises(SkillError): await q.ask("chart", {"dataset": "MINE", "indicators": "magic"}, nothing)
        await q.close()
    asyncio.run(go())
    assert {p.name for p in (tmp_path / "quant").iterdir()} >= {"bars", "quant.db"} and [p.name for p in tmp_path.iterdir()] == ["quant"]


def call(name, **args): return {"role": "assistant", "content": None, "extra_content": {"google": {"thought_signature": "S"}}, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def test_a_model_uses_tools_and_its_numbers_are_checked(tmp_path):
    bodies = []
    def answer(request):
        assert request.headers["authorization"] == f"Bearer {KEY}" and ACCOUNT in str(request.url)
        body = json.loads(request.content); bodies.append(body)
        if len(bodies) == 1: return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "ready"}}]})
        if len(bodies) == 2: return httpx.Response(200, json={"choices": [{"message": call("distribution", dataset="csv:MINE:1d:not-stated")}]})
        skew = json.loads(bodies[-1]["messages"][-1]["content"])["facts"]["skew"]
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": f"<think>hm</think>The skew is {skew:.3f}, and the price will be 987.65."}}]})
    q = quant(tmp_path, answer); events = []
    async def note(e): events.append(e)
    async def go():
        await q.open(); await q.ask("import_csv", {"symbol": "MINE", "csv": CSV}, nothing)
        with pytest.raises(SkillError, match="connect GLM"): await q.ask("research", {"text": "Is MINE interesting, and what makes it so?", "model": "glm"}, nothing)
        state = await q.ask("connect", {"model": "glm", "key": KEY, "account": ACCOUNT}, nothing); assert KEY not in json.dumps(state) and state["models"][0]["connected"] and not state["models"][1]["connected"]
        told = await q.ask("research", {"text": "Is it interesting, and what makes it so?", "model": "glm"}, note); await q.close(); return told
    told = asyncio.run(go())
    assert told["by"] == "GLM-4.7 Flash" and "<think>" not in told["text"] and told["checked"] == ["987.65"]
    assert [e["result"]["do"] for e in events if "result" in e] == ["distribution"]
    assert bodies[2]["messages"][-2]["extra_content"]["google"]["thought_signature"] == "S"  # Gemini needs it back
    assert KEY not in (tmp_path / "quant/worker.log").read_text() and KEY.encode() not in (tmp_path / "quant/quant.db").read_bytes()
    assert not any(w in json.dumps(bodies).lower() for w in ("appolo", "apollo", "kronos"))


@pytest.mark.parametrize("status, text, says", [(429, "", "free limit"), (401, "", "didn't accept"), (400, "used up your neurons", "free limit"), (500, "", "status 500")])
def test_a_model_that_fails_is_not_replaced(tmp_path, status, text, says):
    from backend.skills.quant.models import Models, ModelProblem
    hosts = []
    def answer(request): hosts.append(request.url.host); return httpx.Response(status, text=text)
    Safe.kept = {"Cloudflare": json.dumps({"key": KEY, "account": ACCOUNT}), "Google": json.dumps({"key": KEY, "account": ""})}
    m = Models(Safe, httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    async def go():
        await m.load()
        with pytest.raises(ModelProblem, match=says) as error: await m.ask("glm", [])
        assert KEY not in str(error.value) and error.value.__cause__ is None
    asyncio.run(go())
    assert hosts == ["api.cloudflare.com"]


def test_the_page_must_be_kronoss_own(tmp_path):
    from backend import main
    from backend.memory.store import Store
    class Model:
        async def start(self): pass
        async def close(self): pass
        async def extract(self, *a, **k): return "{}"
        async def complete(self, *a, **k): return "{}"
    from starlette.websockets import WebSocketDisconnect
    with TestClient(main.create_app(Store(tmp_path / "a.db"), Model(), skills=Registry(GEMS, "laptop", tmp_path, Safe))) as c:
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/skills", headers={"origin": "https://evil.example"}) as ws: ws.receive_json()
        with c.websocket_connect("/ws", headers={"origin": f"http://127.0.0.1:{main.PORT}"}) as ws:
            while (m := ws.receive_json())["type"] != "gems": pass
            assert len(m["gems"]) == 5

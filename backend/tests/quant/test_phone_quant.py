"""QUANT inside the phone app: the app's side of the worker, the worker's Python, and Yahoo's chart address. The page is a stand-in that runs the worker's Python here."""
import asyncio
import json
import threading
import time
from datetime import date

import httpx
import numpy as np
import pandas as pd
import pytest

from backend.phone import Phone
from backend.skills.framework import SkillError
from backend.skills.quant import desk, providers, store as store_module
from backend.skills.quant.in_page import PageWorker
from backend.skills.quant.store import Store
from backend.tests.quant.conftest import made_up
from backend.tests.test_phone import Host


def chart(frame, share=1.0, zone="Asia/Kolkata", hour=9.25):
    at = [int((pd.Timestamp(d).tz_localize(zone) + pd.Timedelta(hours=hour)).timestamp()) for d in frame.index]
    quotes = {c: [None if pd.isna(v) else float(v) for v in frame[c]] for c in frame}
    return json.dumps({"chart": {"result": [{"meta": {"currency": "INR", "longName": "Made up", "exchangeTimezoneName": zone}, "timestamp": at, "indicators": {"quote": [quotes], "adjclose": [{"adjclose": [None if v is None else v * share for v in quotes["close"]]}]}}]}}).encode()


def read(status, body, symbol="AAA.NS", timeframe="1d", adjusted=True, end=date(2025, 1, 31)):
    asked = []
    def get(url): asked.append(url); return status, body
    return providers.YahooChart(get).bars(symbol, timeframe, date(2025, 1, 1), end, adjusted), asked[0]


def test_yahoos_charts_are_read_and_adjusted():
    b = made_up(1).loc["2025-01-01":"2025-01-31"]
    got, url = read(200, chart(b, 0.5))
    assert np.allclose(got.bars[["open", "high", "low", "close"]], b[["open", "high", "low", "close"]] * 0.5) and np.allclose(got.bars["volume"], b["volume"])
    assert [str(d.date()) for d in got.bars.index] == [str(d.date()) for d in b.index] and got.bars.index.tz is None
    assert url.startswith("https://query1.finance.yahoo.com/v8/finance/chart/AAA.NS?") and "interval=1d" in url
    assert np.allclose(read(200, chart(b, 0.5), adjusted=False)[0].bars["close"], b["close"])


def test_an_empty_row_is_dropped_and_a_live_one_joined():
    b = made_up(1).loc["2025-01-01":"2025-01-10"].copy()
    b.iloc[2] = np.nan
    assert len(read(200, chart(b))[0].bars) == len(b) - 1
    twice = json.loads(chart(b.dropna()))
    r = twice["chart"]["result"][0]; q = r["indicators"]["quote"][0]
    r["timestamp"].append(r["timestamp"][-1] + 3600); r["indicators"]["adjclose"][0]["adjclose"].append(5000.0)
    for c, v in zip(("open", "high", "low", "close", "volume"), (5000.0, 5001.0, 4999.0, 5000.0, 10.0)): q[c].append(v)
    last = read(200, json.dumps(twice).encode())[0].bars
    assert len(last) == len(b) - 1 and last["close"].iloc[-1] == 5000 and last["open"].iloc[-1] == pytest.approx(b["open"].iloc[-1]) and last["high"].iloc[-1] == 5001


def test_only_whole_bars_are_kept_within_a_day():
    zone, days = "Asia/Kolkata", ("2025-01-02", "2025-01-03")
    at = [pd.Timestamp(f"{d} {t}", tz=zone).timestamp() for d, t in ((days[0], "14:15"), (days[0], "15:15"), (days[0], "15:30"), (days[1], "09:15"), (days[1], "10:15"), (days[1], "10:40:07"))]
    ends = [[{"end": pd.Timestamp(f"{d} 15:30", tz=zone).timestamp()}] for d in days]
    quotes = {c: [float(i) for i in range(1, 7)] for c in ("open", "high", "low", "close", "volume")}
    body = {"chart": {"result": [{"meta": {"exchangeTimezoneName": zone, "tradingPeriods": ends}, "timestamp": at, "indicators": {"quote": [quotes]}}]}}
    assert list(read(200, json.dumps(body).encode(), timeframe="1h")[0].bars["close"]) == [1, 2, 4, 5]


@pytest.mark.parametrize("status,body,says", [(404, b"", "no 1d prices"), (429, b"", "too many"), (599, b"", "couldn't reach"), (503, b"", "503"), (200, b"<html>", "can't read"), (200, b'{"chart":{"result":[{"meta":{}}]}}', "no 1d prices")])
def test_yahoos_failures_are_said_and_nothing_is_made_up(status, body, says):
    with pytest.raises(providers.ProviderError, match=says): read(status, body)


def test_only_the_price_providers_can_be_read_and_upstox_gets_its_key():
    seen = []
    def answer(request): seen.append(request); return httpx.Response(200, content=b"ok")
    worker = PageWorker(None, lambda provider: f"token of {provider}")
    with httpx.Client(transport=httpx.MockTransport(answer)) as http:
        for bad in ("https://example.com/", "http://query1.finance.yahoo.com/", "https://api.upstox.com@example.com/", "https://api.upstox.com:444/", "file:///etc/passwd", ""):
            assert worker.outside(bad, http) == (403, b"")
        assert not seen
        assert worker.outside("https://query1.finance.yahoo.com/v8/x", http) == (200, b"ok") and "authorization" not in seen[-1].headers
        assert worker.outside("https://assets.upstox.com/x", http)[0] == 200 and "authorization" not in seen[-1].headers
        assert worker.outside("https://api.upstox.com/v3/x", http)[0] == 200 and seen[-1].headers["authorization"] == "Bearer token of upstox"
    def fail(request): raise httpx.ConnectError("no")
    with httpx.Client(transport=httpx.MockTransport(fail)) as http: assert worker.outside("https://assets.upstox.com/x", http) == (599, b"")


def test_prices_are_kept_without_duckdb(tmp_path, monkeypatch):
    monkeypatch.setattr(store_module, "duckdb", None)
    from backend.skills.quant.engine import Engine
    from backend.tests.quant.conftest import FakeProvider
    e = Engine(Store(tmp_path), providers={"yahoo": FakeProvider()})
    e.work("fetch", {"symbols": ["AAA.NS"], "years": 3}); d = e.store.all()[0]; first = e.store.read(d["id"]); e.store.close()
    assert list(tmp_path.rglob("*.npz")) and not list(tmp_path.rglob("*.parquet"))
    again = Store(tmp_path)
    pd.testing.assert_frame_equal(again.read(d["id"]), first); assert len(first) > 500
    again.close()


class PageHost(Host):
    """A page whose worker runs the same Python as Pyodide does, on a thread."""
    def __init__(self, folder): super().__init__(); self.folder, self.did, self.silent, self.desk, self.phone = folder, [], False, None, None

    def send(self, page, text):
        m = json.loads(text)
        if "quant" not in m: return self.sent.append((page, {"type": "", **m}))
        self.did.append((page, m["quant"]["do"]))
        threading.Thread(target=self.work, args=(page, m["quant"])).start()

    def say(self, page, message): self.phone.receive(page, json.dumps({"quant": message}, separators=(",", ":")))

    def work(self, page, m):
        if m["do"] == "start":
            self.say(page, {"line": '{"id":0,"ok":true,"result":{}}'})
        elif m["do"] == "ask" and not self.silent:
            d = desk.Desk(str(self.folder), lambda message: self.say(page, {"line": json.dumps(message)}))
            d.handle(json.loads(m["line"])); d.engine.store.close()

    def answer(self, id):
        for _ in range(1500):
            for _, m in list(self.sent):
                if (s := m.get("skills")) and s.get("id") == id and "ok" in s: return s
            time.sleep(0.01)
        raise AssertionError(self.sent)


@pytest.fixture
def held(tmp_path, monkeypatch):
    monkeypatch.setitem(providers.PROVIDERS, "yahoo", providers.YahooChart(lambda url: (200, chart(made_up(3)))))
    host = PageHost(tmp_path / "worker"); phone = host.phone = Phone(str(tmp_path), host)
    phone.open("main", False)
    yield phone, host
    phone.close("main"); time.sleep(0.05)
    async def leave():
        for task in asyncio.all_tasks() - {asyncio.current_task()}: task.cancel()
    asyncio.run_coroutine_threadsafe(leave(), phone.loop).result(5)


def ask(phone, id, do, args=None, page="main"): phone.receive(page, json.dumps({"skills": {"id": id, "skill": "quant", "do": do, "args": args or {}}}, separators=(",", ":")))


def test_quant_works_through_the_phones_page(held):
    phone, host = held
    assert phone.outside("https://query1.finance.yahoo.com/") == [403, b""]  # closed until QUANT is opened
    ask(phone, 1, "open"); opened = host.answer(1)
    assert opened["ok"] and len(opened["result"]["catalog"]["tools"]) > 30 and host.did[0] == ("main", "start")
    ask(phone, 2, "fetch", {"symbols": ["AAA.NS"], "years": 3}); assert host.answer(2)["ok"]
    ask(phone, 3, "chart", {"dataset": "AAA.NS"}); assert host.answer(3)["result"]["blocks"]


def test_a_worker_that_stops_is_said_and_starts_again(held):
    phone, host = held
    ask(phone, 1, "open"); assert host.answer(1)["ok"]
    host.silent = True; ask(phone, 2, "chart", {"dataset": "AAA.NS"}); time.sleep(0.2)
    host.say("main", {"stopped": "There isn't enough free memory for that."})
    assert host.answer(2)["ok"] is False and "memory" in host.answer(2)["error"]
    host.silent = False; ask(phone, 3, "fetch", {"symbols": ["AAA.NS"]}); assert host.answer(3)["ok"]
    assert [d for _, d in host.did].count("start") == 2


def test_the_worker_ends_with_its_page_and_other_pages_cant_speak_for_it(held):
    phone, host = held
    ask(phone, 1, "open"); assert host.answer(1)["ok"]
    host.say("other", {"stopped": "x"}); time.sleep(0.1); assert phone.quant.awake
    phone.close("main"); time.sleep(0.1); assert not phone.quant.awake
    phone.open("main", False); ask(phone, 2, "open"); assert host.answer(2)["ok"]


def test_the_worker_is_given_no_key():
    said = []
    async def go():
        w = PageWorker(lambda page, m: said.append(m), lambda p: "secret"); w.page = "main"
        async def ready():
            await asyncio.sleep(0.01); await w.take("main", {"line": '{"id":0,"ok":true,"result":{}}'})
            await asyncio.sleep(0.05); await w.take("main", {"stopped": "done"})
        asyncio.create_task(ready())
        with pytest.raises(SkillError): await w.ask("fetch", {}, keys={"upstox": "secret"})
    asyncio.run(go())
    assert "secret" not in json.dumps(said) and "kept in the app" in json.dumps(said)

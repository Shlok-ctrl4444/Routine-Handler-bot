"""Data, results and requests: nothing is made up, mixed or silently replaced."""
import json

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")
from backend.skills.quant import quality
from backend.skills.quant.engine import TOOLS, VOLUME_IDEA, Problem
from backend.skills.quant.providers import ProviderError, Upstox, from_csv, guess_timeframe, resolve
from backend.skills.quant.reader import read, symbols

RULE = {"long_entry": "close > ema(n)", "long_exit": "close < ema(n)", "params": {"n": 20}}
TWO, FOUR = ["RELIANCE", "TCS"], ["RELIANCE", "TCS", "INFY", "SBIN"]
EXAMPLES = {
    "fetch": {"symbols": TWO}, "import_csv": {"symbol": "MINE", "csv": "Date,Close\n2024-01-01,10\n2024-01-02,11\n2024-01-03,12"}, "check_quality": {"dataset": "TCS"}, "show_data": {"dataset": "TCS"}, "query": {"dataset": "TCS"},
    "chart": {"dataset": "TCS", "indicators": "ema 20, macd, bollinger 20 2.5, ichimoku, stochastic, adx, vwap, rvol"}, "custom_indicator": {"dataset": "TCS", "formula": "(close - sma(50)) / atr(14)"}, "indicator_table": {"dataset": "TCS"}, "compare": {"datasets": TWO},
    "monthly_returns": {"dataset": "TCS"}, "realised_volatility": {"dataset": "TCS", "years": 3}, "distribution": {"dataset": "TCS"}, "stationarity": {"dataset": "TCS"}, "cointegration": {"datasets": TWO}, "autocorrelation": {"dataset": "TCS"},
    "arima": {"dataset": "TCS", "p": 1, "q": 1}, "garch": {"dataset": "TCS"}, "regimes": {"dataset": "TCS"}, "structural_breaks": {"dataset": "TCS"}, "correlations": {"datasets": FOUR}, "rolling_relation": {"datasets": TWO}, "regression": {"datasets": TWO},
    "liquidity": {"dataset": "TCS"}, "test_signal": {"datasets": ["TCS"], "formula": "-returns(5)"}, "backtest": {"datasets": TWO, "strategy": VOLUME_IDEA}, "sensitivity": {"datasets": ["TCS"], "strategy": RULE, "tries": {"n": [10, 20, 40]}},
    "walk_forward": {"datasets": ["TCS"], "strategy": RULE, "tries": {"n": [10, 40]}}, "pairs_backtest": {"datasets": TWO}, "optimise_portfolio": {"datasets": FOUR}, "portfolio_performance": {"datasets": TWO, "weights": {"RELIANCE": 70, "TCS": 30}},
    "value_at_risk": {"datasets": ["TCS"]}, "monte_carlo": {"datasets": ["TCS"], "paths": 500}, "stress_test": {"datasets": ["TCS"]}, "option_price": {"spot": 100, "strike": 105}, "implied_volatility": {"price": 3, "spot": 100, "strike": 100}, "option_payoff": {}, "explain": {"topic": "cointegration"},
}


def test_every_tool_has_an_example(): assert set(TOOLS) - set(EXAMPLES) == {"volatility_surface"}


@pytest.mark.parametrize("do", EXAMPLES)
def test_every_tool_gives_a_whole_result(engine, do):
    r = engine.work(do, EXAMPLES[do])
    json.dumps(r, allow_nan=False)
    assert r["title"] and (r["summary"] or do == "show_data") and r["blocks"] or do in ("import_csv",)
    assert r["basis"] in ("observed", "estimated", "simulated", "hypothetical", "reference")
    if TOOLS[do].section not in ("derivatives", "overview"): assert r["data"] and all(d["provider"] and d["fetched"] and d["version"] and d["adjustment"] for d in r["data"])


def test_what_is_only_fetched_by_itself_is_said(engine):
    r = engine.work("chart", {"dataset": "TCS"})
    assert any("no saved data for TCS.NS" in n for n in r["notes"])
    assert not any("no saved data" in n for n in engine.work("chart", {"dataset": "TCS"})["notes"])


def test_only_new_bars_are_downloaded(engine, provider):
    engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2024-01-31"})
    engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2024-06-28"})
    assert provider.calls[-1][1] >= "2024-01-15"
    b = engine.store.read("yahoo:TCS.NS:1d:total")
    assert b.index.is_unique and str(b.index[0])[:10] == "2020-01-01" and str(b.index[-1])[:10] == "2024-06-28"
    engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2024-06-28"}); assert len(provider.calls) == 2


def test_older_bars_are_added(engine, provider):
    engine.work("fetch", {"symbols": ["TCS"], "start": "2023-01-02", "end": "2024-06-28"})
    engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2023-06-30"})
    b = engine.store.read("yahoo:TCS.NS:1d:total")
    assert str(b.index[0])[:10] == "2020-01-01" and str(b.index[-1])[:10] == "2024-06-28" and b.index.is_unique


def test_a_new_adjustment_replaces_everything(engine, provider):
    engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2024-01-31"}); before = engine.store.read("yahoo:TCS.NS:1d:total")
    provider.scale = 0.98  # as after a dividend
    r = engine.work("fetch", {"symbols": ["TCS"], "start": "2020-01-01", "end": "2024-02-29"}); after = engine.store.read("yahoo:TCS.NS:1d:total")
    assert after["close"].iloc[0] == pytest.approx(before["close"].iloc[0] * 0.98) and any("adjusted the old ones again" in n for n in r["notes"])


def test_adjusted_and_unadjusted_are_kept_apart(engine):
    engine.work("fetch", {"symbols": ["TCS"]}); engine.work("fetch", {"symbols": ["TCS"], "adjusted": False})
    assert {m["adjustment"] for m in engine.store.all()} == {"splits and dividends", "splits only"} and len({m["path"] for m in engine.store.all()}) == 2


def test_a_failed_provider_is_said_and_nothing_is_saved(engine, provider):
    provider.down = True
    with pytest.raises(Problem, match="down"): engine.work("fetch", {"symbols": ["TCS"]})
    with pytest.raises(Problem, match="down"): engine.work("chart", {"dataset": "TCS"})
    assert engine.store.all() == []


def test_one_bad_symbol_does_not_stop_the_others(engine):
    r = engine.work("fetch", {"symbols": ["TCS", "NOSUCH"]})
    assert len(r["data"]) == 1 and any("NOSUCH" in n for n in r["notes"])


def test_upstox_needs_a_token_and_says_what_it_does_not_know():
    from datetime import date
    with pytest.raises(ProviderError, match="access token"): Upstox().bars("TCS.NS", "1d", date(2024, 1, 1), date(2024, 2, 1), False)
    with pytest.raises(ProviderError, match="adjusted"): Upstox().bars("TCS.NS", "1d", date(2024, 1, 1), date(2024, 2, 1), True, "x")


def test_upstox_candles():
    import httpx
    from datetime import date
    asked = []
    def answer(request):
        asked.append(str(request.url))
        if "instruments" in asked[-1]: return httpx.Response(200, json=[{"segment": "NSE_EQ", "trading_symbol": "TCS", "instrument_key": "NSE_EQ|INE467B01029", "name": "TCS LTD"}])
        assert request.headers["authorization"] == "Bearer tok"
        return httpx.Response(200, json={"data": {"candles": [["2024-01-02T09:15:00+05:30", 1, 3, 1, 2, 10, 0], ["2024-01-01T09:15:00+05:30", 1, 2, 1, 1, 5, 0]]}})
    got = Upstox(httpx.Client(transport=httpx.MockTransport(answer))).bars("TCS.NS", "15m", date(2024, 1, 1), date(2024, 1, 20), False, "tok")
    assert "/NSE_EQ%7CINE467B01029/minutes/15/2024-01-20/2024-01-01" in asked[-1]
    assert str(got.bars.index[0]) == "2024-01-01 09:15:00" and got.bars["close"].tolist() == [1, 2]


def test_bad_bars_are_left_out_and_counted():
    i = pd.DatetimeIndex(["2024-01-01", "2024-01-02", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"])
    b = pd.DataFrame({"open": [10, 10, 10, np.nan, 10, 10], "high": [11, 11, 12, 11, 5, 11], "low": [9, 9, 9, 9, 9, -1], "close": [10, 10, 11, 10, 10, 10], "volume": 1.0}, i)
    good, found = quality.clean(b)
    assert good["close"].tolist() == [10, 11] and (found["duplicates"], found["empty"], found["impossible"]) == (1, 1, 2)


def test_missing_days(bars):
    assert quality.missing_periods(bars.index, "1d") == []
    holed = bars.drop(bars.index[100:110])
    assert quality.missing_periods(holed.index, "1d")[0]["working_days"] == 10
    assert len(quality.missing_periods(bars.drop(bars.index[50]).index, "1d", bars.index)) == 1


def test_csv():
    b = from_csv("Date,Open,High,Low,Close,Volume\n31/01/2024,1,2,1,2,\"1,000\"\n01/02/2024,2,3,2,3,5\n02/02/2024,2,3,2,3,5")
    assert [str(x)[:10] for x in b.index] == ["2024-01-31", "2024-02-01", "2024-02-02"] and b["volume"].iloc[0] == 1000 and guess_timeframe(b.index) == "1d"
    with pytest.raises(ProviderError): from_csv("a,b\n1,2")


def test_sql_can_only_read_its_table(engine, tmp_path):
    secret = tmp_path / "secret.csv"; secret.write_text("a\n1")
    for sql in (f"SELECT * FROM '{secret}'", f"SELECT * FROM read_csv('{secret}')", "DROP TABLE bars", f"COPY bars TO '{tmp_path / 'x.csv'}'", "SELECT 1; SELECT 2", "SET memory_limit='9GB'", "INSTALL httpfs", f"ATTACH '{tmp_path / 'y.db'}'"):
        with pytest.raises(Problem): engine.work("query", {"dataset": "TCS", "sql": sql})
    assert engine.work("query", {"dataset": "TCS", "sql": "SELECT count(*) AS n FROM bars"})["blocks"][0]["rows"][0][0] > 500


@pytest.mark.parametrize("do, args", [("chart", {"dataset": "TCS", "colour": "x"}), ("chart", {"dataset": "TCS", "indicators": "magic 5"}), ("chart", {"dataset": "TCS", "indicators": "ema -5"}), ("chart", {"dataset": "../../etc"}), ("nothing", {}), ("backtest", {"datasets": ["TCS"]}),
                                      ("monte_carlo", {"datasets": ["TCS"], "paths": 10**9}), ("realised_volatility", {"dataset": "TCS", "window": 2.5}), ("cointegration", {"datasets": ["TCS"]}), ("option_price", {"spot": -1, "strike": 1}), ("fetch", {"symbols": ["TCS"], "timeframe": "3s"})])
def test_wrong_settings_are_explained(engine, do, args):
    with pytest.raises(Problem): engine.work(do, args)


def test_currencies_are_not_mixed_in_one_account(engine):
    with pytest.raises(Problem, match="currenc"): engine.work("backtest", {"datasets": ["TCS", "AAPL"], "strategy": RULE})


def test_runs_can_be_repeated_exactly(engine):
    a = engine.work("monte_carlo", {"datasets": ["TCS"], "paths": 300}); saved = engine.store.experiment(a["experiment"])
    assert engine.work(saved["do"], saved["args"])["facts"] == a["facts"] and saved["versions"]["pandas"] and saved["data"][0]["version"]


def test_only_kept_experiments_stay(engine, monkeypatch):
    monkeypatch.setattr("backend.skills.quant.store.FORGET_AFTER", 3)
    first = engine.work("distribution", {"dataset": "TCS"})["experiment"]; engine.store.keep(first, "Mine")
    for _ in range(8): engine.work("distribution", {"dataset": "TCS"})
    left = engine.store.experiments()
    assert left[0]["name"] == "Mine" and len(left) == 4


def test_held_back_part_comes_first(engine):
    r = engine.work("backtest", {"datasets": ["TCS"], "strategy": RULE})
    assert r["summary"].startswith("In the held-back part") and r["basis"] == "hypothetical" and any("Past results" in n for n in r["notes"]) and any("5 bps" in n for n in r["notes"])


def plan(text, *now): return read(text, {"datasets": list(now)})


def test_the_requests_from_the_brief():
    assert [d for d, _ in plan("Fetch five years of RELIANCE data, calculate RSI, EMA 20, EMA 50, and MACD, then plot everything.")] == ["fetch", "chart"]
    p = plan("Fetch five years of RELIANCE data, calculate RSI, EMA 20, EMA 50, and MACD, then plot everything.")
    assert p[0][1]["years"] == 5 and set(p[1][1]["indicators"].split(", ")) == {"rsi", "ema 20", "ema 50", "macd"}
    assert plan("Investigate whether RELIANCE and TCS have a cointegrated relationship.") == [("cointegration", {"datasets": ["RELIANCE", "TCS"]})]
    assert plan("Calculate the 20-day realized volatility of RELIANCE over the last three years and plot it.")[-1] == ("realised_volatility", {"window": 20, "years": 3})
    assert plan("Build and backtest a volume-based alpha strategy", "yahoo:TCS.NS:1d:total")[0][0] == "backtest"
    assert plan("Calculate its RSI.", "yahoo:TCS.NS:1d:total") == [("chart", {"dataset": "yahoo:TCS.NS:1d:total", "indicators": "rsi", "kind": "candlestick"})]


@pytest.mark.parametrize("text", ["Should I buy TCS?", "Why did RELIANCE fall?", "hello", "Write Python code for a momentum strategy on TCS", "Backtest TCS when RSI is under 30 and sell above 70", "Is it a good idea?"])
def test_what_needs_understanding_is_left_to_the_model(text): assert plan(text, "yahoo:TCS.NS:1d:total") is None


def test_symbols():
    assert symbols("Compare Infosys, M&M and BAJAJ-AUTO with bank nifty and AAPL") == ["INFOSYS", "M&M", "BAJAJ-AUTO", "BANK NIFTY", "AAPL"]
    assert symbols("Plot the RSI and MACD of it, then SHOW its ATR") == []
    assert (resolve("nifty"), resolve("TCS"), resolve("TCS", "BSE"), resolve("AAPL"), resolve("apple")) == ("^NSEI", "TCS.NS", "TCS.BO", "AAPL", "AAPL")

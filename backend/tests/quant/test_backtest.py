"""The backtester against trades that were worked out by hand."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")
from backend.skills.quant import backtest as bt
from backend.skills.quant.formula import FormulaError


def frame(rows): return pd.DataFrame(rows, pd.bdate_range("2024-01-01", periods=len(rows)), ["open", "high", "low", "close", "volume"], float)


RISE = frame([(10, 10, 10, 10, 1), (10, 11, 10, 11, 9), (12, 13, 12, 13, 1), (13, 14, 13, 14, 1), (14, 14, 12, 12, 8), (11, 11, 10, 10, 1), (10, 10, 10, 10, 1)])
FREE = {"cost_bps": 0, "slippage_bps": 0, "capital": 1200}


def go(spec, data=RISE, **more): return bt.run(bt.Strategy.read({**FREE, **spec}), data if isinstance(data, dict) else {"X": data}, 252, **more)


def test_orders_fill_at_the_next_open():
    r = go({"long_entry": "volume == 9", "long_exit": "volume == 8"})
    t = r.trades.iloc[0]
    assert (t["entry"], t["exit"], t["shares"], t["profit"], t["bars"]) == (12, 11, 100, -100, 3)
    assert r.equity.tolist() == [1200, 1200, 1300, 1400, 1200, 1100, 1100]
    assert r.metrics["total_return"] == pytest.approx(-100 / 1200) and r.metrics["trades"] == 1 and r.metrics["win_rate"] == 0


def test_costs_and_slippage():
    r = go({"long_entry": "volume == 9", "long_exit": "volume == 8", "cost_bps": 100, "slippage_bps": 100, "cost_fixed": 1})
    buy, sell = 12 * 1.01, 11 * 0.99
    n = np.floor((1200 - 1) / (buy * 1.01))
    assert r.trades.iloc[0]["shares"] == n
    assert r.equity.iloc[-1] == pytest.approx(1200 - n * buy * 1.01 - 1 + n * sell * 0.99 - 1)
    assert r.trades["profit"].sum() == pytest.approx(r.equity.iloc[-1] - 1200)


def test_short():
    r = go({"short_entry": "volume == 9", "short_exit": "volume == 8", "borrow_percent": 0})
    assert r.trades.iloc[0]["profit"] == 100 and r.equity.iloc[-1] == 1300
    paid = go({"short_entry": "volume == 9", "short_exit": "volume == 8", "borrow_percent": 50})
    assert paid.equity.iloc[-1] < 1300 and paid.trades["profit"].sum() == pytest.approx(paid.equity.iloc[-1] - 1200)


def test_stop_target_and_gap():
    assert go({"long_entry": "volume == 9", "target_percent": 10}).trades.iloc[0][["exit", "why"]].tolist() == [pytest.approx(13.2), "target"]
    r = go({"long_entry": "volume == 9", "stop_percent": 5})  # 11.4 lies between bar 4's low of 12 and bar 5's open of 11
    assert r.trades.iloc[0][["exit", "why"]].tolist() == [11, "stop"]
    both = frame([(10, 10, 10, 10, 9), (10, 12, 8, 10, 1), (10, 10, 10, 10, 1)])
    assert go({"long_entry": "volume == 9", "stop_percent": 10, "target_percent": 10}, both).trades.iloc[0][["exit", "why"]].tolist() == [9, "stop"]


def test_trailing_stop_and_time():
    r = go({"long_entry": "volume == 9", "trail_percent": 10})
    assert r.trades.iloc[0][["exit", "why"]].tolist() == [pytest.approx(12.6), "trailing stop"]
    assert go({"long_entry": "volume == 9", "max_bars": 2}).trades.iloc[0][["exit", "bars", "why"]].tolist() == [14, 2, "time"]


def test_open_position_is_valued_and_listed():
    r = go({"long_entry": "volume == 9", "long_exit": "volume == 77"})
    assert r.trades.iloc[0]["why"] == "still open" and r.equity.iloc[-1] == 1000


def test_the_last_bar_cannot_be_traded_on():
    late = RISE.copy(); late.iloc[-1, 4] = 9; late.iloc[1, 4] = 1
    assert len(go({"long_entry": "volume == 9", "long_exit": "volume == 8"}, late).trades) == 0


def test_the_future_changes_nothing(bars):
    spec = {"long_entry": "close > highest(shift(high, 1), 20)", "long_exit": "close < ema(20)", "short_entry": "close < lowest(shift(low, 1), 20)", "short_exit": "close > ema(20)", "stop_percent": 5, "cost_bps": 5, "slippage_bps": 5, "capital": 1e6}
    whole, part = go(spec, bars), go(spec, bars.iloc[:1000])
    pd.testing.assert_series_equal(whole.equity.iloc[:1000], part.equity)


@pytest.mark.parametrize("sizing", [{"sizing": "equity_percent", "size": 40}, {"sizing": "fixed_cash", "size": 200_000}, {"sizing": "risk_percent", "size": 1}, {"sizing": "volatility_target", "size": 10}])
def test_profits_add_up_to_the_change_of_the_account(bars, sizing):
    data = {"A": bars, "B": bars.iloc[::-1].set_axis(bars.index).assign(high=lambda b: b[["open", "high", "close"]].max(axis=1)), "C": bars.iloc[100:] * [2, 2, 2, 2, 1]}
    r = go({"long_entry": "close > ema(20)", "long_exit": "close < ema(20)", "short_entry": "close < ema(60)", "short_exit": "close > ema(60)", "stop_percent": 4, "cost_bps": 10, "slippage_bps": 10, "capital": 1e6, **sizing}, data)
    assert len(r.trades) > 50
    assert r.trades["profit"].sum() == pytest.approx(r.equity.iloc[-1] - 1e6, abs=1)
    assert (r.trades["shares"] % 1 == 0).all()


def test_random_rules_lose_their_costs(bars):
    """Without an edge a strategy should lose about what it pays. A bug that looks ahead would make money here."""
    flat = bars.copy(); rng = np.random.default_rng(0)
    c = 100 * np.exp(np.cumsum(rng.normal(-0.00005, 0.01, len(flat)))); o = np.r_[100, c[:-1]]
    flat["open"], flat["close"], flat["high"], flat["low"] = o, c, np.maximum(o, c), np.minimum(o, c)
    sharpes = [go({"long_entry": f"volume % {k} < {k / 2}", "long_exit": f"volume % {k} >= {k / 2}", "capital": 1e6}, flat).metrics["sharpe"] for k in range(7, 47)]
    assert abs(np.mean(sharpes)) < 0.5


def test_walk_forward_never_trades_what_it_chose_on(bars):
    s = bt.Strategy.read({"long_entry": "close > ema(n)", "long_exit": "close < ema(n)", "params": {"n": 20}})
    d = bt.walk_forward(s, {"X": bars}, 252, {"n": [10, 20, 50]}, 4)
    assert d["equity"].index[0] == bars.index[len(bars) // 2] and d["equity"].index.is_unique and len(d["steps"]) == 4
    changed = bars.copy(); changed.iloc[-200:, :4] *= 3  # the choice for the first steps can't know about this
    again = bt.walk_forward(s, {"X": changed}, 252, {"n": [10, 20, 50]}, 4)
    assert [x["chosen"] for x in d["steps"][:3]] == [x["chosen"] for x in again["steps"][:3]]


def test_deflated_sharpe_punishes_many_tries():
    r = pd.Series(np.random.default_rng(2).normal(0.0006, 0.01, 1000)); tries = np.random.default_rng(3).normal(0, 0.8, 100).tolist()
    assert bt.deflated_sharpe(r, tries, 252)["probability"] < bt.deflated_sharpe(r, tries[:2], 252)["probability"] <= 1


def test_pairs_make_money_only_on_a_real_pair():
    rng, days = np.random.default_rng(11), pd.bdate_range("2018-01-01", periods=1500)
    x, gap = np.cumsum(rng.normal(0, 0.01, 1500)), np.zeros(1500)
    for i in range(1, 1500): gap[i] = 0.9 * gap[i - 1] + rng.normal(0, 0.008)
    def f(v): c = np.exp(5 + v); return pd.DataFrame({"open": np.r_[c[0], c[:-1]], "close": c}, days)
    good = bt.pairs(f(x + gap), f(x), 252, 60); assert good["metrics"]["sharpe"] > 0.8 and good["metrics"]["trades"] > 20
    assert good["trades"]["profit"].sum() == pytest.approx(good["equity"].iloc[-1] - 1e6, rel=0.05) or good["open"]


@pytest.mark.parametrize("bad", [{}, {"long_entry": "close > 1"}, {"long_entry": "close > 1", "max_bars": 5, "evil": 1}, {"long_entry": "close > 1", "max_bars": 5, "capital": -1}, {"long_entry": "close", "max_bars": 5}, {"long_entry": "x > 1", "max_bars": 5},
                                 {"long_entry": "close > 1", "max_bars": 5, "sizing": "risk_percent"}, {"long_entry": "close > 1", "max_bars": 5, "params": {"n": "os"}}])
def test_strategies_that_are_refused(bad):
    with pytest.raises(FormulaError): go(bad)

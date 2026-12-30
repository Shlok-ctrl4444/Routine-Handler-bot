"""Indicators, formulas, statistics and options against published examples, known answers and other ways to work them out."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels")
from backend.skills.quant import derivatives as dv, indicators as ind, portfolio as pf, statistics as st
from backend.skills.quant.formula import Formula, FormulaError


def test_rsi_published_example():
    # StockCharts' worked example of Wilder's RSI
    close = pd.Series([44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826, 45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328, 46.4116, 46.2222, 45.6439])
    r = ind.rsi(close, 14)
    assert r[:14].isna().all()
    assert r[14:].round(2).tolist() == pytest.approx([70.53, 66.32, 66.55, 69.41, 66.36, 57.97], abs=0.02)


def test_averages_by_hand():
    x = pd.Series([1.0, 2, 3, 4, 5, 10])
    assert ind.sma(x, 3).tolist()[2:] == [2, 3, 4, pytest.approx(19 / 3)]
    assert ind.wma(x, 3).tolist()[2:] == pytest.approx([14 / 6, 20 / 6, 26 / 6, (4 + 10 + 30) / 6])
    assert ind.ema(x, 3).tolist()[2:] == [2, 3, 4, 7]
    assert ind.sma(x, 3)[:2].isna().all() and ind.ema(x, 3)[:2].isna().all()


def test_volume_indicators_by_hand():
    b = pd.DataFrame({"open": [10, 11, 12, 11.0], "high": [12, 13, 13, 12.0], "low": [9, 10, 11, 10.0], "close": [11, 12, 11, 12.0], "volume": [100, 200, 300, 400.0]}, pd.bdate_range("2024-01-01", periods=4))
    assert ind.obv(b).tolist() == [0, 200, -100, 300]
    assert ind.ad(b).tolist() == pytest.approx([100 / 3, 100, -200, 200])
    assert ind.rvol(b, 2).tolist()[2:] == [2, 1.6]
    assert ind.true_range(b).tolist()[1:] == [3, 2, 2]
    assert ind.donchian(b, 2)["upper"].tolist()[1:] == [13, 13, 13]
    assert ind.cmf(b, 2).iloc[1] == pytest.approx(100 / 300)


def test_vwap_starts_again_every_day():
    index = pd.DatetimeIndex(["2024-01-01 09:15", "2024-01-01 09:30", "2024-01-02 09:15", "2024-01-02 09:30"])
    b = pd.DataFrame({"open": 1.0, "high": [10, 20, 30, 40.0], "low": [10, 20, 30, 40.0], "close": [10, 20, 30, 40.0], "volume": [1, 3, 1, 1.0]}, index)
    assert ind.vwap(b).tolist() == [10, 17.5, 30, 35]


@pytest.mark.parametrize("name", ind.CATALOG)
def test_no_indicator_looks_ahead(name, bars):
    whole, cut = ind.compute(name, bars), ind.compute(name, bars.iloc[:900])
    whole, cut = (x if isinstance(x, pd.DataFrame) else x.to_frame() for x in (whole, cut))
    pd.testing.assert_frame_equal(whole.iloc[:900], cut, rtol=1e-6, atol=1e-6)
    assert cut.iloc[-1].notna().all()


@pytest.mark.parametrize("rule", ["close > ema(20) and rvol(20) > 1.5", "crosses_above(sma(10), sma(30))", "(close - sma(50)) / atr(14)", 'close > higher("week", sma(4))', 'higher("month", rsi(3))', "zscore(volume, 30) + rank(close, 50)",
                                  "not (close > boll_upper(20, 2.5))", "iff(close > open, volume, -volume)", "close > highest(shift(high, 1), 20)", "min(plus_di(14), minus_di(14)) + macd_hist(5, 20, 4)", "corr(close, volume, 30) + beta(close, open, 30)"])
def test_no_formula_looks_ahead(rule, bars):
    whole = Formula(rule)(bars)
    for end in (700, 701, 702, 703, 704):
        pd.testing.assert_series_equal(whole.iloc[:end], Formula(rule)(bars.iloc[:end]), check_names=False, rtol=1e-6)


def test_higher_timeframe_uses_the_last_finished_week(bars):
    seen = Formula('higher("week", close)')(bars)
    day = pd.Timestamp("2021-06-16")  # a Wednesday
    assert seen[day] == bars["close"][pd.Timestamp("2021-06-11")]


@pytest.mark.parametrize("bad", ["__import__('os')", "close.values", "open('x')", "[c for c in close]", "lambda: 1", "close > ", "shift(close, -1)", "sma(close, 0)", "exec('1')", "close if close else open", "foo(3)", "close[0]", "'a' * 9", "sma(n=3)", "", "close and 3 > 2 or 'x'"])
def test_formulas_that_are_refused(bad, bars):
    with pytest.raises(FormulaError): Formula(bad)(bars)


def test_huge_powers_end_quickly(bars): Formula("close > 9 ** 9 ** 2")(bars)


def test_rules_need_a_comparison(bars):
    with pytest.raises(FormulaError): Formula("ema(20)").rule(bars)
    assert not Formula("not (close > sma(100))").rule(bars)[:99].any()  # unknown isn't false


def test_black_scholes_published():
    d = lambda k: dv.black_scholes(42, 40, 0.5, 0.1, 0.2, k)["price"]  # Hull, example 15.6
    assert (round(d("call"), 2), round(d("put"), 2)) == (4.76, 0.81)
    g = dv.black_scholes(49, 50, 0.3846, 0.05, 0.2)  # Hull, chapter 19
    assert (round(g["delta"], 3), round(g["gamma"], 3), round(g["vega"] * 100, 1), round(g["theta"] * 365, 2), round(g["rho"] * 100, 2)) == (0.522, 0.066, 12.1, -4.31, 8.91)


def test_greeks_match_small_changes():
    for kind in ("call", "put"):
        f = lambda s=100, t=0.4, r=0.05, v=0.3: dv.black_scholes(s, 105, t, r, v, kind, 0.02)["price"]
        g, h = dv.black_scholes(100, 105, 0.4, 0.05, 0.3, kind, 0.02), 1e-4
        assert g["delta"] == pytest.approx((f(100 + h) - f(100 - h)) / 2 / h, rel=1e-5)
        assert g["gamma"] == pytest.approx((f(100.01) - 2 * f() + f(99.99)) / 1e-4, rel=1e-3)
        assert g["vega"] == pytest.approx((f(v=0.3 + h) - f(v=0.3 - h)) / 2 / h / 100, rel=1e-5)
        assert g["theta"] == pytest.approx(-(f(t=0.4 + h) - f(t=0.4 - h)) / 2 / h / 365, rel=1e-5)
        assert g["rho"] == pytest.approx((f(r=0.05 + h) - f(r=0.05 - h)) / 2 / h / 100, rel=1e-5)


def test_options_agree_with_each_other():
    c, p = (dv.black_scholes(100, 95, 0.7, 0.06, 0.25, k, 0.01)["price"] for k in ("call", "put"))
    assert c - p == pytest.approx(100 * np.exp(-0.007) - 95 * np.exp(-0.042))
    assert dv.binomial(100, 95, 0.7, 0.06, 0.25, "call", 0.01, american=False) == pytest.approx(c, abs=0.01)
    assert dv.binomial(50, 50, 5 / 12, 0.1, 0.4, "put") == pytest.approx(4.28, abs=0.01)  # Hull, example 21.1
    mc = dv.monte_carlo(100, 95, 0.7, 0.06, 0.25, "call", 0.01)
    assert abs(mc["price"] - c) < 4 * mc["error"]
    assert dv.implied_volatility(c, 100, 95, 0.7, 0.06, "call", 0.01) == pytest.approx(0.25, abs=1e-6)
    assert dv.implied_volatility(0.5, 100, 80, 0.5, 0.05) is None


def walk(n, seed): return np.cumsum(np.random.default_rng(seed).normal(0, 0.01, n))


def test_unit_root_and_stationary():
    noise = pd.Series(np.random.default_rng(3).normal(size=800))
    assert st.adf(noise)["p"] < 0.01 and st.kpss_test(noise)["p"] > 0.05
    assert st.adf(noise.cumsum())["p"] > 0.1


def test_cointegration_finds_a_real_pair_and_not_strangers():
    x, rng = walk(1500, 1), np.random.default_rng(9)
    gap = np.zeros(1500)
    for i in range(1, 1500): gap[i] = 0.9 * gap[i - 1] + rng.normal(0, 0.005)
    a, b, c = (pd.Series(np.exp(5 + v)) for v in (0.7 * x + gap, x, walk(1500, 2)))
    d = st.cointegration(a, b)
    assert d["p"] < 0.01 and d["johansen"]["cointegrated"]
    assert d["ways"]["a_on_b"]["hedge_ratio"] == pytest.approx(0.7, abs=0.05)
    assert d["half_life"] == pytest.approx(np.log(0.5) / np.log(0.9), rel=0.4)
    assert st.cointegration(c, b)["p"] > 0.05


def test_garch_recovers_its_parameters():
    rng, n = np.random.default_rng(5), 6000
    e, v = np.zeros(n), np.full(n, 1.0)
    for i in range(1, n): v[i] = 0.05 + 0.1 * e[i - 1] ** 2 + 0.85 * v[i - 1]; e[i] = np.sqrt(v[i]) * rng.normal()
    d = st.garch(pd.Series(100 * np.exp(np.cumsum(e / 100))), 252, spread="normal")
    assert d["converged"] and d["persistence"] == pytest.approx(0.95, abs=0.03)
    assert d["long_run"] == pytest.approx(0.01 * np.sqrt(252), rel=0.15)


def test_breaks_are_found_where_they_are():
    rng = np.random.default_rng(4)
    x = pd.Series(100 * np.exp(np.cumsum(np.r_[rng.normal(0, 0.005, 500), rng.normal(0, 0.02, 500)])), pd.bdate_range("2020-01-01", periods=1000))
    d = st.breaks(x)
    assert len(d["breaks"]) == 1 and abs((pd.Timestamp(d["breaks"][0]["date"]) - x.index[500]).days) < 30
    quiet = sum(len(st.breaks(pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(s).normal(0, 0.01, 600))), pd.bdate_range("2020-01-01", periods=600)))["breaks"]) > 0 for s in range(60))
    assert quiet <= 8  # about 5% by luck


def test_signal_test_finds_a_planted_one_and_no_other():
    rng = np.random.default_rng(6); n = 900; days = pd.bdate_range("2020-01-01", periods=n)
    signal = pd.DataFrame(rng.normal(size=(n, 8)), days)
    moves = 0.01 * rng.normal(size=(n, 8)); moves[2:] += 0.004 * signal.to_numpy()[1:-1]  # helps the bar after the next open
    close = pd.DataFrame(100 * np.exp(np.cumsum(moves, axis=0)), days); open_ = close.shift().bfill()
    assert st.forward_test(signal, close, 2, 5, open_)["p"] < 0.001
    assert st.forward_test(pd.DataFrame(rng.normal(size=(n, 8)), days), close, 2, 5, open_)["p"] > 0.01


def test_performance_by_hand():
    d = pf.performance(pd.Series([-0.1, 0.2, -0.05]), 3)
    assert d["total_return"] == pytest.approx(0.9 * 1.2 * 0.95 - 1) and d["cagr"] == pytest.approx(d["total_return"])
    assert d["max_drawdown"] == pytest.approx(-0.1)  # the first bar counts too
    assert pf.performance(pd.Series([0.0, 0, 0]), 3)["sharpe"] is None


def test_portfolio_weights():
    cov, mean = np.array([[0.04, 0.006], [0.006, 0.09]]), np.array([0.1, 0.12])
    w = pf.optimise(mean, cov, "min_variance")
    assert w[0] == pytest.approx((0.09 - 0.006) / (0.04 + 0.09 - 0.012), abs=1e-4)
    best = np.linalg.solve(cov, mean - 0.02)
    assert pf.optimise(mean, cov, "max_sharpe", 0.02) == pytest.approx(best / best.sum(), abs=1e-3)
    share = (rp := pf.optimise(mean, cov, "risk_parity")) * (cov @ rp)
    assert share[0] == pytest.approx(share[1], rel=1e-3)


def test_value_at_risk_of_a_bell_curve():
    r = pd.Series(np.random.default_rng(8).normal(0, 0.01, 200_000)); d = pf.value_at_risk(r, 0.95)
    assert d["historical"] == pytest.approx(0.01645, rel=0.02) and d["normal"] == pytest.approx(0.01645, rel=0.02) and d["cornish_fisher"] == pytest.approx(0.01645, rel=0.02)
    assert d["shortfall"] == pytest.approx(0.02063, rel=0.02)
    assert pf.var_backtest(r[:3000], 0.95)["p"] > 0.01


def test_simulation_is_repeatable(bars):
    r = bars["close"].pct_change()
    assert (pf.simulate(r, 50, 200, seed=3) == pf.simulate(r, 50, 200, seed=3)).all()
    assert np.log(pf.simulate(r, 100, 20000, "normal")[-1]).mean() == pytest.approx(100 * np.log1p(r).mean(), abs=0.005)


def test_frontier_runs_from_least_variance_to_the_best_return():
    cov, mean = np.diag([0.02, 0.05, 0.09]), np.array([0.05, 0.08, 0.15])
    line = pf.frontier(mean, cov)
    assert len(line) == 25 and line[-1] == (pytest.approx(0.3, abs=1e-3), pytest.approx(0.15, abs=1e-4)) and all(a[0] <= b[0] + 1e-6 for a, b in zip(line, line[1:]))

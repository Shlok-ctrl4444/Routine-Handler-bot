"""Indicators, written out so that each can be read and checked. Every one uses only the current and earlier bars, so none can look ahead, and gives NaN until it has enough of them.

RSI, ATR and ADX use Wilder's smoothing, started with a plain average. EMA starts with a plain average of its first n values, as TA-Lib does.
"""
import numpy as np
import pandas as pd

S = pd.Series


def sma(x: S, n: int = 20) -> S: return x.rolling(n).mean()


def _smooth(x: S, n: int, alpha: float) -> S:
    """An exponential average that starts with the plain average of the first n values it has."""
    out, values = np.full(len(x), np.nan), x.to_numpy(float)
    good = np.flatnonzero(~np.isnan(values))
    if len(good) < n: return S(out, x.index)
    at = good[n - 1]
    level = values[good[:n]].mean()
    out[at] = level
    for i in range(at + 1, len(values)):
        if not np.isnan(values[i]):
            level += alpha * (values[i] - level)
        out[i] = level
    return S(out, x.index)


def ema(x: S, n: int = 20) -> S: return _smooth(x, n, 2 / (n + 1))
def wilder(x: S, n: int = 14) -> S: return _smooth(x, n, 1 / n)


def wma(x: S, n: int = 20) -> S:
    weights = np.arange(1, n + 1)
    return x.rolling(n).apply(lambda v: v @ weights / weights.sum(), raw=True)


def macd(x: S, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(x, fast) - ema(x, slow)
    mark = ema(line, signal)
    return pd.DataFrame({"macd": line, "signal": mark, "histogram": line - mark})


def rsi(x: S, n: int = 14) -> S:
    change = x.diff()
    up, down = wilder(change.clip(lower=0), n), wilder(-change.clip(upper=0), n)
    return (100 * up / (up + down)).where(up + down > 0, 50.0).where(up.notna())


def roc(x: S, n: int = 12) -> S: return 100 * (x / x.shift(n) - 1)


def true_range(b: pd.DataFrame) -> S:
    before = b["close"].shift()
    return pd.concat([b["high"] - b["low"], (b["high"] - before).abs(), (b["low"] - before).abs()], axis=1).max(axis=1, skipna=False)


def atr(b: pd.DataFrame, n: int = 14) -> S: return wilder(true_range(b), n)


def adx(b: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up, down = b["high"].diff(), -b["low"].diff()
    plus, minus = up.where((up > down) & (up > 0), 0.0).where(up.notna()), down.where((down > up) & (down > 0), 0.0).where(up.notna())
    size = wilder(true_range(b), n)
    plus, minus = 100 * wilder(plus, n) / size, 100 * wilder(minus, n) / size
    both = plus + minus
    dx = (100 * (plus - minus).abs() / both).where(both > 0, 0.0).where(both.notna())
    return pd.DataFrame({"adx": wilder(dx, n), "plus_di": plus, "minus_di": minus})


def stochastic(b: pd.DataFrame, n: int = 14, smooth: int = 3, d: int = 3) -> pd.DataFrame:
    low, high = b["low"].rolling(n).min(), b["high"].rolling(n).max()
    k = (100 * (b["close"] - low) / (high - low)).where(high > low, 50.0).where(low.notna()).rolling(smooth).mean()
    return pd.DataFrame({"k": k, "d": k.rolling(d).mean()})


def bollinger(x: S, n: int = 20, width: float = 2.0) -> pd.DataFrame:
    middle, spread = sma(x, n), x.rolling(n).std(ddof=0)
    return pd.DataFrame({"upper": middle + width * spread, "middle": middle, "lower": middle - width * spread})


def donchian(b: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    upper, lower = b["high"].rolling(n).max(), b["low"].rolling(n).min()
    return pd.DataFrame({"upper": upper, "middle": (upper + lower) / 2, "lower": lower})


def ichimoku(b: pd.DataFrame, short: int = 9, middle: int = 26, long: int = 52) -> pd.DataFrame:
    """The cloud at a bar is what was worked out `middle` bars earlier. The lagging line is left out, because it would show later prices."""
    half = lambda n: (b["high"].rolling(n).max() + b["low"].rolling(n).min()) / 2
    turn, base = half(short), half(middle)
    return pd.DataFrame({"conversion": turn, "base": base, "span_a": ((turn + base) / 2).shift(middle), "span_b": half(long).shift(middle)})


def vwap(b: pd.DataFrame, n: int = 0) -> S:
    """For bars within the day it starts again every day. For longer bars, which have no session, it is over the last n bars (20)."""
    typical = (b["high"] + b["low"] + b["close"]) / 3
    within = len(b) > 1 and (b.index.normalize() != b.index).any()
    if n or not within:
        n = n or 20
        volume = b["volume"].rolling(n).sum()
        return ((typical * b["volume"]).rolling(n).sum() / volume).where(volume > 0)
    day = b.index.normalize()
    volume = b["volume"].groupby(day).cumsum()
    return ((typical * b["volume"]).groupby(day).cumsum() / volume).where(volume > 0)


def obv(b: pd.DataFrame) -> S: return (np.sign(b["close"].diff()).fillna(0) * b["volume"]).cumsum()


def _money(b: pd.DataFrame) -> S:
    span = b["high"] - b["low"]
    return (((b["close"] - b["low"]) - (b["high"] - b["close"])) / span).where(span > 0, 0.0) * b["volume"]


def ad(b: pd.DataFrame) -> S: return _money(b).cumsum()


def cmf(b: pd.DataFrame, n: int = 20) -> S:
    volume = b["volume"].rolling(n).sum()
    return (_money(b).rolling(n).sum() / volume).where(volume > 0)


def mfi(b: pd.DataFrame, n: int = 14) -> S:
    typical = (b["high"] + b["low"] + b["close"]) / 3
    flow, change = typical * b["volume"], typical.diff()
    up = flow.where(change > 0, 0.0).where(change.notna()).rolling(n).sum()
    down = flow.where(change < 0, 0.0).where(change.notna()).rolling(n).sum()
    return (100 * up / (up + down)).where(up + down > 0)


def vpt(b: pd.DataFrame) -> S: return (b["close"].pct_change().fillna(0) * b["volume"]).cumsum()


def rvol(b: pd.DataFrame, n: int = 20) -> S:
    """Volume against the average of the n bars before it."""
    usual = b["volume"].shift().rolling(n).mean()
    return (b["volume"] / usual).where(usual > 0)


def zscore(x: S, n: int = 20) -> S:
    spread = x.rolling(n).std()
    return ((x - x.rolling(n).mean()) / spread).where(spread > 0)


def returns(x: S) -> S: return x.pct_change()
def log_returns(x: S) -> S: return np.log(x).diff()
def volatility(x: S, n: int = 20, year: float = 252) -> S: return log_returns(x).rolling(n).std() * np.sqrt(year)
def autocorrelation(x: S, n: int = 60, lag: int = 1) -> S: return returns(x).rolling(n).corr(returns(x).shift(lag))


def regression(x: S, n: int = 50) -> pd.DataFrame:
    """A straight line through the last n values, as it stood at each bar: its end, its slope per bar and how far the price is from it."""
    t = np.arange(n) - (n - 1) / 2
    slope = x.rolling(n).apply(lambda v: v @ t / (t @ t), raw=True)
    line = x.rolling(n).mean() + slope * (n - 1) / 2
    return pd.DataFrame({"line": line, "slope": slope, "residual": x - line})


# name: (what it is called, where it is drawn, its settings with their defaults, which column is meant when only the name is written)
CATALOG = {
    "sma": ("Simple moving average", "price", {"n": 20}, None), "ema": ("Exponential moving average", "price", {"n": 20}, None), "wma": ("Weighted moving average", "price", {"n": 20}, None),
    "vwap": ("Volume-weighted average price", "price", {"n": 0}, None), "bollinger": ("Bollinger bands", "price", {"n": 20, "width": 2.0}, "middle"),
    "donchian": ("Donchian channel", "price", {"n": 20}, "middle"), "ichimoku": ("Ichimoku cloud", "price", {"short": 9, "middle": 26, "long": 52}, "base"),
    "regression": ("Moving regression line", "price", {"n": 50}, "line"),
    "rsi": ("Relative strength index", "own", {"n": 14}, None), "macd": ("MACD", "own", {"fast": 12, "slow": 26, "signal": 9}, "macd"),
    "stochastic": ("Stochastic oscillator", "own", {"n": 14, "smooth": 3, "d": 3}, "k"), "atr": ("Average true range", "own", {"n": 14}, None),
    "adx": ("Average directional index", "own", {"n": 14}, "adx"), "roc": ("Rate of change", "own", {"n": 12}, None), "obv": ("On-balance volume", "own", {}, None),
    "ad": ("Accumulation/distribution", "own", {}, None), "cmf": ("Chaikin money flow", "own", {"n": 20}, None), "mfi": ("Money flow index", "own", {"n": 14}, None),
    "vpt": ("Volume price trend", "own", {}, None), "rvol": ("Relative volume", "own", {"n": 20}, None), "zscore": ("Z-score", "own", {"n": 20}, None),
    "volatility": ("Realised volatility", "own", {"n": 20}, None), "autocorrelation": ("Rolling autocorrelation of returns", "own", {"n": 60, "lag": 1}, None),
}
ON_BARS = ("vwap", "donchian", "ichimoku", "stochastic", "atr", "adx", "obv", "ad", "cmf", "mfi", "vpt", "rvol")
LEVELS = {"rsi": (30, 70), "stochastic": (20, 80), "mfi": (20, 80), "adx": (25,), "rvol": (1,), "macd": (0,), "roc": (0,), "cmf": (0,), "zscore": (-2, 0, 2), "autocorrelation": (0,)}


def compute(name: str, bars: pd.DataFrame, settings: dict | None = None, year: float = 252):
    settings = {**CATALOG[name][2], **(settings or {})}
    if name == "volatility": settings["year"] = year
    return globals()[name](bars if name in ON_BARS else bars["close"], **settings)

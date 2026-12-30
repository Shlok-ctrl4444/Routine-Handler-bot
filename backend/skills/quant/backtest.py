"""Tests trading rules on past prices.

How it trades: rules are looked at when a bar closes, and orders are filled at the next bar's open, a little worse because of slippage. Every order pays costs. A stop or a target is filled inside a bar,
at the open when the price has already jumped past it, and when both were in reach the stop counts. Shares are whole. All instruments share one account.
"""
from dataclasses import dataclass, field, fields
from itertools import product

import numpy as np
import pandas as pd
from scipy import stats

from backend.skills.quant.formula import Formula, FormulaError
from backend.skills.quant.portfolio import performance

SIZING = {"equity_percent": "a share of the account in each position, in percent", "fixed_cash": "the same amount of money in each position", "risk_percent": "so much that the stop would lose this percent of the account",
          "volatility_target": "so much that each position moves about this many percent a year"}


@dataclass
class Strategy:
    """What the user or the model writes down. Only these fields exist, and the rules are formulas, so a strategy can't contain code."""
    long_entry: str = ""
    long_exit: str = ""
    short_entry: str = ""
    short_exit: str = ""
    params: dict = field(default_factory=dict)
    sizing: str = "equity_percent"
    size: float = 100.0
    stop_percent: float = 0.0
    target_percent: float = 0.0
    trail_percent: float = 0.0
    max_bars: int = 0
    capital: float = 1_000_000.0
    cost_bps: float = 5.0
    cost_fixed: float = 0.0
    slippage_bps: float = 5.0
    borrow_percent: float = 3.0
    max_positions: int = 10

    LIMITS = {"size": (0.01, 1e12), "stop_percent": (0, 95), "target_percent": (0, 10_000), "trail_percent": (0, 95), "max_bars": (0, 100_000), "capital": (1, 1e13), "cost_bps": (0, 1000), "cost_fixed": (0, 1e6),
              "slippage_bps": (0, 1000), "borrow_percent": (0, 100), "max_positions": (1, 200)}

    @classmethod
    def read(cls, spec: dict) -> "Strategy":
        known = {f.name for f in fields(cls)}
        if odd := set(spec) - known: raise FormulaError(f"A strategy has no setting called {', '.join(sorted(odd))}.")
        s = cls(**{k: v for k, v in spec.items() if v is not None and v != ""})
        for name, (low, high) in cls.LIMITS.items():
            try: value = float(getattr(s, name))
            except (TypeError, ValueError): raise FormulaError(f"{name} has to be a number.") from None
            if not low <= value <= high: raise FormulaError(f"{name} has to be between {low:g} and {high:g}.")
            setattr(s, name, int(value) if name in ("max_bars", "max_positions") else value)
        if s.sizing not in SIZING: raise FormulaError(f"sizing has to be one of: {', '.join(SIZING)}.")
        if s.sizing == "risk_percent" and not s.stop_percent: raise FormulaError("Sizing by risk needs a stop.")
        if not isinstance(s.params, dict) or not all(isinstance(k, str) and k.isidentifier() and isinstance(v, (int, float)) for k, v in s.params.items()): raise FormulaError("params has to be names with numbers, such as fast: 20.")
        if not (s.long_entry or s.short_entry): raise FormulaError("A strategy needs a rule for entering.")
        for side in ("long", "short"):
            if getattr(s, f"{side}_entry") and not (getattr(s, f"{side}_exit") or s.max_bars or s.stop_percent or s.target_percent or s.trail_percent):
                raise FormulaError(f"The {side} side needs a way out: an exit rule, a stop, a target or a longest holding time.")
        for name in RULES:
            if text := getattr(s, name): Formula(text, tuple(s.params))
        return s

    def spec(self) -> dict:
        blank = Strategy()
        return {f.name: getattr(self, f.name) for f in fields(self) if getattr(self, f.name) != getattr(blank, f.name) or f.name in ("sizing", "size", "capital", "cost_bps", "slippage_bps")}


RULES = ("long_entry", "long_exit", "short_entry", "short_exit")


@dataclass
class Result:
    equity: pd.Series
    trades: pd.DataFrame
    exposure: float
    turnover: float
    costs: float
    year: float
    metrics: dict
    skipped: int


def signals(s: Strategy, bars: pd.DataFrame, year: float, params: dict | None = None) -> dict[str, np.ndarray]:
    names, values = tuple(s.params), {**s.params, **(params or {})}
    return {n: Formula(getattr(s, n), names).rule(bars, values, year) if getattr(s, n) else np.zeros(len(bars), bool) for n in RULES}


def run(s: Strategy, data: dict[str, pd.DataFrame], year: float, params: dict | None = None, start=None, end=None, made: dict | None = None) -> Result:
    """Trades from `start` to `end`. The rules may use earlier bars to warm up. `made` are signals that were worked out before."""
    names = list(data)
    made = made or {n: signals(s, data[n], year, params) for n in names}
    times = data[names[0]].index
    for n in names[1:]: times = times.union(data[n].index)
    wide = lambda f: np.column_stack([data[n][f].reindex(times).to_numpy(float) for n in names])
    o, h, l, c = (wide(f) for f in ("open", "high", "low", "close"))
    sig = {r: np.column_stack([pd.Series(made[n][r], data[n].index).reindex(times, fill_value=False).to_numpy(bool) for n in names]) for r in RULES}
    if s.sizing == "volatility_target":
        vols = np.column_stack([np.log(data[n]["close"]).diff().rolling(20).std().mul(np.sqrt(year)).reindex(times).to_numpy() for n in names])
    first = times.searchsorted(pd.Timestamp(start)) if start is not None else 0
    stop_at = times.searchsorted(pd.Timestamp(end), side="right") if end is not None else len(times)
    k = len(names)
    cash, qty, entry, since, high_mark = s.capital, np.zeros(k), np.zeros(k), np.zeros(k, int), np.zeros(k)
    paid, last = np.zeros(k), np.full(k, np.nan)  # what each open position has cost in fees; the last known price of each
    orders: list[tuple[int, int, str]] = []  # instrument, wanted side (0 is out), why
    equity, busy, traded, costs, trades, skipped = np.empty(stop_at - first), 0, 0.0, 0.0, [], 0
    slip, fee = s.slippage_bps / 1e4, s.cost_bps / 1e4
    borrow = s.borrow_percent / 100 / year
    owed = np.zeros(k)

    def deal(i, amount, price, t, why):
        """Buys (or sells, when negative) at a price that slippage has made worse."""
        nonlocal cash, traded, costs
        fill = price * (1 + slip * np.sign(amount))
        cost = abs(amount) * fill * fee + s.cost_fixed
        cash -= amount * fill + cost
        traded += abs(amount) * fill; costs += cost + abs(amount) * abs(fill - price)
        if qty[i] == 0: qty[i], entry[i], since[i], paid[i], high_mark[i], owed[i] = amount, fill, t, cost, fill, 0.0
        else:
            size = qty[i]
            profit = size * (fill - entry[i]) - paid[i] - cost - owed[i]
            trades.append((names[i], "long" if size > 0 else "short", times[since[i]], entry[i], times[t], fill, abs(size), profit, profit / (abs(size) * entry[i]), t - since[i], why))
            qty[i] = 0

    for t in range(first, stop_at):
        there = ~np.isnan(c[t])
        late = []
        for i, side, why in orders:  # decided at an earlier close
            if not there[i]: late.append((i, side, why)); continue  # it didn't trade in this bar
            if qty[i] and side != np.sign(qty[i]): deal(i, -qty[i], o[t, i], t, why)
        known = np.where(np.isnan(last), 0, last)
        for i, side, why in orders:
            if not there[i] or not side or qty[i]: continue
            if np.count_nonzero(qty) >= s.max_positions: skipped += 1; continue
            worth = cash + float(qty @ known)
            price = o[t, i] * (1 + slip * side)
            if s.sizing == "equity_percent": money = worth * s.size / 100
            elif s.sizing == "fixed_cash": money = s.size
            elif s.sizing == "risk_percent": money = worth * s.size / s.stop_percent
            else: money = worth * s.size / 100 / vols[t - 1, i] if t and vols[t - 1, i] > 0 else 0
            # There is no borrowing: all positions together stay within the account.
            room = worth - float(np.abs(qty) @ known)
            shares = np.floor(max(0.0, min(money, room - s.cost_fixed) / (price * (1 + fee))))
            if shares < 1: skipped += 1; continue
            deal(i, shares * side, o[t, i], t, why)
        orders = late
        for i in np.flatnonzero(qty):
            if not there[i]: continue
            side = np.sign(qty[i])
            if side < 0: owe = -qty[i] * c[t, i] * borrow; cash -= owe; owed[i] += owe; costs += owe
            stops = []
            if s.stop_percent: stops.append((entry[i] * (1 - side * s.stop_percent / 100), "stop"))
            if s.trail_percent: stops.append((high_mark[i] * (1 - side * s.trail_percent / 100), "trailing stop"))
            line, why = (max if side > 0 else min)(stops) if stops else (None, "")
            goal = entry[i] * (1 + side * s.target_percent / 100) if s.target_percent else None
            worst, best = (l[t, i], h[t, i]) if side > 0 else (h[t, i], l[t, i])
            opened = since[i] == t
            if line is not None and side * (worst - line) <= 0:
                deal(i, -qty[i], line if opened or side * (o[t, i] - line) > 0 else o[t, i], t, why)
            elif goal is not None and side * (best - goal) >= 0:
                deal(i, -qty[i], goal if opened or side * (o[t, i] - goal) < 0 else o[t, i], t, "target")
            else: high_mark[i] = max(high_mark[i], h[t, i]) if side > 0 else min(high_mark[i], l[t, i])
        last = np.where(there, c[t], last)
        equity[t - first] = cash + float(qty @ np.where(np.isnan(last), 0, last))
        busy += bool(qty.any())
        if equity[t - first] <= 0:
            equity[t - first:] = max(0.0, equity[t - first]); break  # nothing is left
        waiting = {i for i, _, _ in orders}
        for i in range(k):
            if not there[i] or i in waiting: continue
            up, down = sig["long_entry"][t, i], sig["short_entry"][t, i]
            if up and down: up = down = False  # the rules disagree
            side = np.sign(qty[i])
            if side > 0 and (sig["long_exit"][t, i] or down): orders.append((i, -1 if down else 0, "reverse" if down else "rule"))
            elif side < 0 and (sig["short_exit"][t, i] or up): orders.append((i, 1 if up else 0, "reverse" if up else "rule"))
            elif side and s.max_bars and t - since[i] + 1 >= s.max_bars: orders.append((i, 0, "time"))
            elif not side and (up and not sig["long_exit"][t, i] or down and not sig["short_exit"][t, i]): orders.append((i, 1 if up else -1, "rule"))
    # What is still open is valued at the last close, and listed as open.
    final = stop_at - 1
    for i in np.flatnonzero(qty):
        profit = qty[i] * (last[i] - entry[i]) - paid[i] - owed[i]
        trades.append((names[i], "long" if qty[i] > 0 else "short", times[since[i]], entry[i], times[final], last[i], abs(qty[i]), profit, profit / (abs(qty[i]) * entry[i]), final - since[i], "still open"))
    log = pd.DataFrame(trades, columns=["symbol", "side", "opened", "entry", "closed", "exit", "shares", "profit", "return", "bars", "why"])
    curve = pd.Series(equity, times[first:stop_at])
    n = max(1, len(curve))
    exposure, turnover = busy / n, traded / max(1e-9, curve.mean()) / (n / year) if len(curve) else 0.0
    return Result(curve, log, exposure, turnover, costs, year, measure(curve, log, s.capital, year, exposure, turnover, costs), skipped)


def measure(curve: pd.Series, log: pd.DataFrame, capital: float, year: float, exposure: float, turnover: float, costs: float) -> dict:
    r = curve.pct_change()
    if len(r): r.iloc[0] = curve.iloc[0] / capital - 1
    won, lost = log.loc[log["profit"] > 0, "profit"].sum(), -log.loc[log["profit"] <= 0, "profit"].sum()
    return {**performance(r, year), "trades": len(log), "win_rate": float((log["profit"] > 0).mean()) if len(log) else None, "profit_factor": float(won / lost) if lost > 0 else None,
            "average_trade": float(log["return"].mean()) if len(log) else None, "average_bars": float(log["bars"].mean()) if len(log) else None, "exposure": exposure, "turnover": turnover, "costs": costs,
            "final": float(curve.iloc[-1]) if len(curve) else capital}


def buy_and_hold(data: dict[str, pd.DataFrame], start=None, end=None) -> pd.Series:
    """Equal parts of every instrument, bought at the first close and left alone, without costs. The growth of 1."""
    closes = pd.DataFrame({n: b["close"] for n, b in data.items()}).ffill().loc[start:end].dropna()
    return (closes / closes.iloc[0]).mean(axis=1) if len(closes) else pd.Series(dtype=float)


def grid(params: dict, most: int = 200) -> list[dict]:
    """Every combination of the values to try, such as {"fast": [10, 20], "slow": [50, 100]}."""
    for name, values in params.items():
        if not isinstance(values, list) or not values or not all(isinstance(v, (int, float)) for v in values): raise FormulaError(f"Give {name} a list of numbers to try.")
    out = [dict(zip(params, v)) for v in product(*params.values())]
    if len(out) > most: raise FormulaError(f"That is {len(out)} combinations. Please keep it to {most}.")
    return out


def split_time(data: dict, share: float) -> pd.Timestamp:
    times = next(iter(data.values())).index
    return times[min(len(times) - 1, int(len(times) * share))]


def deflated_sharpe(r: pd.Series, others: list[float], year: float) -> dict | None:
    """Bailey and López de Prado: how likely it is that the Sharpe ratio is above what the best of this many useless strategies would show by luck."""
    r = r.dropna(); n = len(r)
    tried = [x / np.sqrt(year) for x in others if x is not None]
    if n < 60 or r.std() < 1e-12: return None
    sharpe, count = r.mean() / r.std(), max(1, len(tried))
    spread = float(np.std(tried, ddof=1)) if count > 1 else 0.0
    g = 0.5772156649
    luck = spread * ((1 - g) * stats.norm.ppf(1 - 1 / count) + g * stats.norm.ppf(1 - 1 / (count * np.e))) if count > 1 else 0.0
    error = np.sqrt((1 - stats.skew(r) * sharpe + (stats.kurtosis(r) + 2) / 4 * sharpe ** 2) / (n - 1))
    return {"probability": float(stats.norm.cdf((sharpe - luck) / error)), "tried": count, "luck": float(luck * np.sqrt(year))}


def sensitivity(s: Strategy, data: dict, year: float, tries: dict, start=None, end=None) -> list[dict]:
    if set(tries) - set(s.params): raise FormulaError(f"The rules have no setting called {', '.join(sorted(set(tries) - set(s.params)))}. Write it in a rule, such as close > ema(fast), and give it a value in params.")
    rows = []
    for p in grid(tries):
        found = run(s, data, year, p, start, end)
        rows.append({**p, "result": found})
    return rows


def walk_forward(s: Strategy, data: dict, year: float, tries: dict, folds: int = 5, train_share: float = 0.5) -> dict:
    """Chooses the settings with the best Sharpe ratio on one stretch and trades the next stretch with them, again and again. Only the stretches it wasn't chosen on are put together."""
    times = next(iter(data.values())).index
    begin, choices = int(len(times) * train_share), grid(tries)
    if set(tries) - set(s.params): raise FormulaError("Every setting to try has to be in the rules and have a value in params.")
    edges = np.linspace(begin, len(times), folds + 1).astype(int)
    if min(np.diff(edges)) < 20: raise FormulaError("There are too few bars for that many steps.")
    made = [{n: signals(s, data[n], year, p) for n in data} for p in choices]
    steps, capital, curves, logs = [], s.capital, [], []
    exposure = turnover = costs = 0.0
    for a, b in zip(edges, edges[1:]):
        lo = times[max(0, a - begin)]
        inside = [run(s, data, year, p, lo, times[a - 1], m).metrics["sharpe"] for p, m in zip(choices, made)]
        best = max(range(len(choices)), key=lambda i: -np.inf if inside[i] is None else inside[i])
        part = Strategy(**{**s.__dict__, "capital": max(1.0, capital)})
        out = run(part, data, year, choices[best], times[a], times[b - 1], made[best])
        capital = float(out.equity.iloc[-1])
        share = (b - a) / (edges[-1] - edges[0])
        exposure += out.exposure * share; turnover += out.turnover * share; costs += out.costs
        curves.append(out.equity); logs.append(out.trades)
        steps.append({"from": str(times[a])[:10], "to": str(times[b - 1])[:10], "chosen": choices[best], "train_sharpe": inside[best], "test_sharpe": out.metrics["sharpe"], "test_return": out.metrics["total_return"], "trades": out.metrics["trades"]})
        if capital <= 1: break
    curve, log = pd.concat(curves), pd.concat([x for x in logs if len(x)]) if any(len(x) for x in logs) else logs[0]
    return {"steps": steps, "equity": curve, "trades": log, "metrics": measure(curve, log, s.capital, year, exposure, turnover, costs), "tried": len(choices)}


def pairs(a: pd.DataFrame, b: pd.DataFrame, year: float, window: int = 120, enter: float = 2.0, leave: float = 0.5, stop: float = 4.0, capital: float = 1_000_000, cost_bps: float = 5, slippage_bps: float = 5,
          borrow_percent: float = 3.0) -> dict:
    """Trades the gap between two shares when it is far from its usual size. The hedge ratio and the usual size come from the last `window` bars only; orders fill at the next open."""
    both = pd.concat([a[["open", "close"]].add_prefix("a_"), b[["open", "close"]].add_prefix("b_")], axis=1).dropna()
    if len(both) < window + 60: raise FormulaError(f"The two have only {len(both)} bars in common, which is too few.")
    x, y = np.log(both["b_close"]), np.log(both["a_close"])
    ratio = y.rolling(window).cov(x) / x.rolling(window).var()
    gap = y - ratio * x
    start = y.rolling(window).mean() - ratio * x.rolling(window).mean()
    spread = gap - start
    # The spread of the fit over the window, which has this closed form.
    size = np.sqrt((y.rolling(window).var() - ratio ** 2 * x.rolling(window).var()).clip(lower=0))
    z = (spread / size).where(size > 0)
    fee = (cost_bps + slippage_bps) / 1e4
    ao, ac, bo, bc = (both[f].to_numpy() for f in ("a_open", "a_close", "b_open", "b_close"))
    zs, rs = z.to_numpy(), ratio.to_numpy()
    cash, qa, qb, side, want, hedge, begun, base, blocked, costs = capital, 0.0, 0.0, 0, 0, 1.0, 0, 0.0, 0, 0.0
    curve, log = np.empty(len(both)), []
    for t in range(len(both)):
        if want != side:
            if side:
                cost = (abs(qa) * ao[t] + abs(qb) * bo[t]) * fee
                cash += qa * ao[t] + qb * bo[t] - cost; costs += cost
                log.append((both.index[begun], both.index[t], "long the first" if side > 0 else "short the first", hedge, cash - base, (cash - base) / base, t - begun))
                qa = qb = 0.0; side = 0
            if want:
                base, begun, side = cash, t, want
                hedge = rs[t - 1]; money = cash / (1 + abs(hedge))
                qa, qb = side * np.floor(money / ao[t]), -side * np.floor(money * hedge / bo[t])
                cost = (abs(qa) * ao[t] + abs(qb) * bo[t]) * fee
                cash -= qa * ao[t] + qb * bo[t] + cost; costs += cost
        owe = (max(0, -qa) * ac[t] + max(0, -qb) * bc[t]) * borrow_percent / 100 / year
        cash -= owe; costs += owe
        curve[t] = cash + qa * ac[t] + qb * bc[t]
        v = zs[t]
        if np.isnan(v): continue
        if blocked and abs(v) < leave: blocked = 0  # after a stop it waits until the gap has closed
        if side and (abs(v) >= stop): want, blocked = 0, 1
        elif side and side * v >= -leave: want = 0
        elif not side and not blocked and enter <= abs(v) < stop and rs[t] > 0: want = -1 if v > 0 else 1
    equity = pd.Series(curve, both.index)
    trades = pd.DataFrame(log, columns=["opened", "closed", "side", "hedge ratio", "profit", "return", "bars"])
    r = equity.pct_change()
    return {"equity": equity, "z": z, "ratio": ratio, "trades": trades, "costs": costs, "open": side != 0,
            "metrics": {**performance(r, year), "trades": len(trades), "win_rate": float((trades["profit"] > 0).mean()) if len(trades) else None}}

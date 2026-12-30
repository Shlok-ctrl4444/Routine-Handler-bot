"""Portfolios and risk. Returns are simple returns per bar; `year` is how many bars there are in one."""
import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import minimize


def performance(r: pd.Series, year: float, rate: float = 0.0) -> dict:
    """The usual measures of a series of returns. A ratio is None when there is nothing to divide by."""
    r = r.dropna(); growth = (1 + r).cumprod()
    total = float(growth.iloc[-1] - 1) if len(r) else 0.0
    years = len(r) / year if len(r) else 1
    extra = r - rate / year
    spread, down = extra.std(), np.sqrt((extra.clip(upper=0) ** 2).mean())
    cagr = float(growth.iloc[-1] ** (1 / years) - 1) if len(r) and growth.iloc[-1] > 0 else -1.0
    worst = (growth / growth.cummax().clip(lower=1) - 1).min() if len(r) else 0.0
    return {"total_return": total, "cagr": cagr, "volatility": float(spread * np.sqrt(year)), "sharpe": float(extra.mean() / spread * np.sqrt(year)) if spread > 1e-12 else None,
            "sortino": float(extra.mean() / down * np.sqrt(year)) if down > 1e-12 else None, "max_drawdown": float(worst), "calmar": float(cagr / -worst) if worst < 0 else None, "years": years}


def drawdown(value: pd.Series) -> pd.Series:
    return value / value.cummax() - 1


def drawdowns(value: pd.Series, most: int = 5) -> list[dict]:
    """The deepest falls, each from its peak until the value was back."""
    down, out, start = drawdown(value), [], None
    peak = value.index[0]
    for when, d in down.items():
        if d < 0 and start is None: start = peak
        if d == 0:
            if start is not None: out.append((start, when)); start = None
            peak = when
    if start is not None: out.append((start, None))
    rows = []
    for a, b in out:
        part = down.loc[a:b] if b is not None else down.loc[a:]
        rows.append({"peak": str(a)[:10], "lowest": str(part.idxmin())[:10], "back": str(b)[:10] if b is not None else "not yet", "depth": float(part.min()), "bars": len(part) - 1})
    return sorted(rows, key=lambda x: x["depth"])[:most]


def covariance(r: pd.DataFrame, year: float) -> tuple[np.ndarray, float]:
    """Ledoit and Wolf's covariance, pulled towards equal variances because the plain one is unreliable with few bars, and how far it was pulled."""
    x = r.to_numpy() - r.to_numpy().mean(axis=0); n, k = x.shape
    s = x.T @ x / n; mu = np.trace(s) / k
    d2 = ((s - mu * np.eye(k)) ** 2).sum() / k
    b2 = min(d2, (((x ** 2).T @ (x ** 2)).sum() / n - (s ** 2).sum()) / (n * k))
    pull = float(b2 / d2) if d2 > 0 else 0.0
    return (pull * mu * np.eye(k) + (1 - pull) * s) * year, pull


def optimise(mean: np.ndarray, cov: np.ndarray, goal: str, rate: float = 0.0, target: float | None = None, most: float = 1.0) -> np.ndarray:
    """Weights that add up to 1, none of them negative or above `most`."""
    k = len(mean); most = max(most, 1 / k + 1e-9)
    risk = lambda w: np.sqrt(w @ cov @ w)
    limits = [{"type": "eq", "fun": lambda w: w.sum() - 1}]
    if target is not None: limits.append({"type": "eq", "fun": lambda w: w @ mean - target})
    if goal == "risk_parity":
        # Spinu's form: its best point gives every asset the same share of the risk.
        found = minimize(lambda y: y @ cov @ y / 2 - np.log(y).sum() / k, 1 / np.sqrt(np.diag(cov)), jac=lambda y: cov @ y - 1 / (k * y), bounds=[(1e-9, None)] * k, method="L-BFGS-B", options={"maxiter": 5000, "ftol": 1e-15, "gtol": 1e-10})
        return found.x / found.x.sum()
    aim = {"min_variance": lambda w: w @ cov @ w * 10, "max_sharpe": lambda w: -(w @ mean - rate) / risk(w)}[goal]
    tries = [np.full(k, 1 / k)] + ([np.eye(k)[i] * 0.7 + 0.3 / k for i in range(k)] if goal == "max_sharpe" else [])
    if target is not None:  # a start that already gives this return: a mix of the best and the worst asset
        hi, lo = int(np.argmax(mean)), int(np.argmin(mean)); share = (target - mean[lo]) / max(mean[hi] - mean[lo], 1e-12)
        tries.append(np.eye(k)[hi] * share + np.eye(k)[lo] * (1 - share))
    found = [minimize(aim, w, bounds=[(0, most)] * k, constraints=limits, method="SLSQP", options={"maxiter": 500, "ftol": 1e-12}) for w in tries]
    good = [f for f in found if f.success]
    if not good: raise ValueError("No portfolio fits these limits.")
    w = np.clip(min(good, key=lambda f: f.fun).x, 0, None)
    return w / w.sum()


def frontier(mean: np.ndarray, cov: np.ndarray, points: int = 25, most: float = 1.0) -> list[tuple[float, float]]:
    low = optimise(mean, cov, "min_variance", most=most) @ mean
    out = []
    for target in np.linspace(low, np.sort(mean)[-1], points):
        try: w = optimise(mean, cov, "min_variance", target=target, most=most)
        except ValueError: continue
        out.append((float(np.sqrt(w @ cov @ w)), float(w @ mean)))
    return out


def value_at_risk(r: pd.Series, level: float = 0.95, bars: int = 1) -> dict:
    """Losses, as positive numbers, that a holding of `bars` bars stays under in `level` of cases; and the average loss in the others. Longer holdings use the square root of time."""
    r = r.dropna(); q, root = 1 - level, np.sqrt(bars)
    mean, std, skew, kurt = r.mean(), r.std(), stats.skew(r), stats.kurtosis(r)
    z = stats.norm.ppf(q)
    cf = z + (z ** 2 - 1) * skew / 6 + (z ** 3 - 3 * z) * kurt / 24 - (2 * z ** 3 - 5 * z) * skew ** 2 / 36
    line = r.quantile(q)
    out = {"historical": -line * root, "normal": -(mean * bars + z * std * root), "cornish_fisher": -(mean * bars + cf * std * root), "shortfall": -r[r <= line].mean() * root,
           "normal_shortfall": -(mean * bars - std * root * stats.norm.pdf(z) / q)}
    return {k: max(0.0, float(v)) for k, v in out.items()}


def var_backtest(r: pd.Series, level: float = 0.95, window: int = 250) -> dict | None:
    """Kupiec's test: whether losses went past yesterday's historical VaR as often as they should."""
    line = r.rolling(window).quantile(1 - level).shift().dropna(); real = r.loc[line.index]
    n, x, q = len(line), int((real < line).sum()), 1 - level
    if n < 100: return None
    share = x / n
    log = lambda p: (n - x) * np.log(max(1 - p, 1e-12)) + x * np.log(max(p, 1e-12))
    score = max(0.0, -2 * (log(q) - log(share)))
    return {"days": n, "exceeded": x, "expected": q * n, "p": float(stats.chi2.sf(score, 1)), "line": line, "returns": real}


def simulate(r: pd.Series, bars: int, paths: int, how: str = "bootstrap", seed: int = 7, block: int = 10) -> np.ndarray:
    """Growth of 1 over the coming bars, one column per path. "bootstrap" draws blocks of returns that really happened, which keeps fat tails and clusters; "normal" draws from a bell curve."""
    rng, x = np.random.default_rng(seed), np.log1p(r.dropna().to_numpy())
    if how == "normal": steps = rng.normal(x.mean(), x.std(ddof=1), (bars, paths))
    else:
        starts = rng.integers(0, max(1, len(x) - block + 1), (int(np.ceil(bars / block)), paths))
        steps = np.concatenate([x[np.minimum(starts + i, len(x) - 1)][:, None] for i in range(block)], axis=1).reshape(-1, paths)[:bars]
    return np.exp(np.vstack([np.zeros(paths), np.cumsum(steps, axis=0)]))

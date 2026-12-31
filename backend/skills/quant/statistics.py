"""Statistical tests and models. Each returns plain numbers and the series to draw; statsmodels and arch do the estimating."""
import warnings

import numpy as np
import pandas as pd
from scipy import stats


class NotEnough(Exception):
    """Its text is shown to the user."""


def need(x, least: int, what: str = "this"):
    if len(x) < least: raise NotEnough(f"There are only {len(x)} bars, and {what} needs at least {least}.")


def distribution(r: pd.Series) -> dict:
    r = r.dropna(); need(r, 30, "a distribution")
    jb, p = stats.jarque_bera(r)
    return {"observations": len(r), "mean": r.mean(), "std": r.std(), "skew": float(stats.skew(r)), "excess_kurtosis": float(stats.kurtosis(r)), "worst": r.min(), "best": r.max(),
            "p1": r.quantile(0.01), "p5": r.quantile(0.05), "median": r.median(), "p95": r.quantile(0.95), "p99": r.quantile(0.99), "jarque_bera": float(jb), "jarque_bera_p": float(p)}


def adf(x: pd.Series, trend: str = "c") -> dict:
    from statsmodels.tsa.stattools import adfuller
    x = x.dropna(); need(x, 40, "a unit root test")
    try: found = adfuller(x, regression=trend, autolag="AIC", result_object=False)
    except TypeError: found = adfuller(x, regression=trend, autolag="AIC")  # statsmodels 0.14, on the phone
    value, p, lags, used, critical, _ = found
    return {"statistic": float(value), "p": float(p), "lags": int(lags), "observations": int(used), "critical": {k: float(v) for k, v in critical.items()}}


def kpss_test(x: pd.Series, trend: str = "c") -> dict:
    from statsmodels.tsa.stattools import kpss
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the p-value is only tabulated from 0.01 to 0.1
        value, p, lags, critical = kpss(x.dropna(), regression=trend, nlags="auto")
    return {"statistic": float(value), "p": float(p), "lags": int(lags)}


def half_life(spread: pd.Series) -> float | None:
    """How many bars half of a gap takes to close, from an AR(1) fit. None when the spread doesn't come back."""
    before = spread.shift().dropna()
    b = np.polyfit(before, spread.loc[before.index], 1)[0]
    return float(-np.log(2) / np.log(b)) if 0 < b < 1 else None


def cointegration(a: pd.Series, b: pd.Series) -> dict:
    """Engle and Granger's test in both directions and Johansen's, on log prices. The spread is of the direction with the lower p-value."""
    from statsmodels.tsa.stattools import coint
    from statsmodels.tsa.vector_ar.vecm import coint_johansen
    both = pd.concat([np.log(a), np.log(b)], axis=1, keys=["a", "b"]).dropna(); need(both, 100, "a cointegration test")
    ways = {}
    for y, x in (("a", "b"), ("b", "a")):
        value, p, critical = coint(both[y], both[x], trend="c", autolag="aic")
        ratio, start = np.polyfit(both[x], both[y], 1)
        ways[f"{y}_on_{x}"] = {"statistic": float(value), "p": float(p), "hedge_ratio": float(ratio), "intercept": float(start)}
    best = min(ways, key=lambda k: ways[k]["p"])
    y, x = best.split("_on_")
    spread = both[y] - ways[best]["hedge_ratio"] * both[x] - ways[best]["intercept"]
    j = coint_johansen(both, det_order=0, k_ar_diff=1)
    middle = len(both) // 2
    halves = [float(coint(part["a"], part["b"], trend="c", autolag="aic")[1]) for part in (both.iloc[:middle], both.iloc[middle:])]
    return {"observations": len(both), "ways": ways, "best": best, "p": max(w["p"] for w in ways.values()), "p_best": ways[best]["p"], "half_life": half_life(spread), "spread_std": float(spread.std()),
            "johansen": {"trace": float(j.lr1[0]), "critical_95": float(j.cvt[0, 1]), "cointegrated": bool(j.lr1[0] > j.cvt[0, 1])}, "p_halves": halves,
            "return_correlation": float(both.diff().corr().iloc[0, 1]), "spread": spread, "z": (spread - spread.mean()) / spread.std()}


def acf(x: pd.Series, lags: int = 30) -> dict:
    from statsmodels.stats.diagnostic import acorr_ljungbox
    from statsmodels.tsa.stattools import acf as f, pacf
    x = x.dropna(); need(x, 60, "autocorrelation"); lags = min(lags, len(x) // 3)
    box = acorr_ljungbox(x, lags=[min(10, lags)])
    return {"lags": list(range(1, lags + 1)), "acf": f(x, nlags=lags, fft=True)[1:].tolist(), "pacf": pacf(x, nlags=lags)[1:].tolist(), "band": 1.96 / np.sqrt(len(x)),
            "ljung_box": float(box["lb_stat"].iloc[0]), "ljung_box_p": float(box["lb_pvalue"].iloc[0])}


def arima(x: pd.Series, order: tuple[int, int, int] | None = None, ahead: int = 20) -> dict:
    """Fits an ARIMA model, choosing p and q up to 3 by AIC when no order is given. Its errors are measured on the last fifth, which it isn't fitted to, against "no change"."""
    from statsmodels.tsa.arima.model import ARIMA
    x = np.log(x.dropna()); need(x, 120, "an ARIMA model")
    values, cut = pd.Series(x.to_numpy()), int(len(x) * 0.8)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fit = lambda o, v: ARIMA(v, order=o, trend="t" if o[1] == 1 else "c").fit()
        tried = {}
        for o in ([order] if order else [(p, 1, q) for p in range(4) for q in range(4)]):
            try: tried[o] = fit(o, values[:cut]).aic
            except (ValueError, np.linalg.LinAlgError): pass
        if not tried: raise NotEnough("No ARIMA model could be fitted to this.")
        best = min(tried, key=tried.get)
        test = fit(best, values[:cut]).append(values[cut:])
        step = test.predict(start=cut, end=len(values) - 1)
        final = fit(best, values)
        future = final.get_forecast(ahead)
    real, still = values[cut:], values.shift()[cut:]
    drift = values[:cut].diff().mean()
    band = future.conf_int(alpha=0.05).to_numpy()
    rmse = lambda e: float(np.sqrt((e ** 2).mean()))
    return {"order": best, "aic": float(final.aic), "tried": len(tried), "rmse": rmse(real - step), "rmse_random_walk": rmse(real - still - drift), "test_bars": len(real),
            "forecast": np.exp(future.predicted_mean).tolist(), "low": np.exp(band[:, 0]).tolist(), "high": np.exp(band[:, 1]).tolist(),
            "parameters": {k: float(v) for k, v in final.params.items()}}


def garch(x: pd.Series, year: float, ahead: int = 20, kind: str = "GARCH", spread: str = "t") -> dict:
    """GARCH(1,1), GJR-GARCH or EGARCH on daily returns in percent."""
    from arch import arch_model
    r = 100 * np.log(x).diff().dropna(); need(r, 250, "a GARCH model")
    settings = {"GARCH": {"vol": "GARCH", "o": 0}, "GJR": {"vol": "GARCH", "o": 1}, "EGARCH": {"vol": "EGARCH", "o": 1}}[kind]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = arch_model(r, mean="Constant", p=1, q=1, dist=spread, **settings)
        fit = model.fit(disp="off")
        future = fit.forecast(horizon=ahead, method="simulation" if kind == "EGARCH" else "analytic", simulations=2000, random_state=np.random.RandomState(7) if kind == "EGARCH" else None)
    names = fit.params
    lasting = {"GARCH": lambda: names["alpha[1]"] + names["beta[1]"], "GJR": lambda: names["alpha[1]"] + names["beta[1]"] + names["gamma[1]"] / 2, "EGARCH": lambda: names["beta[1]"]}[kind]()
    long = float(np.sqrt(names["omega"] / (1 - lasting) * year) / 100) if kind != "EGARCH" and lasting < 1 else None
    return {"kind": kind, "parameters": {k: float(v) for k, v in names.items()}, "p_values": {k: float(v) for k, v in fit.pvalues.items()}, "persistence": float(lasting), "converged": fit.convergence_flag == 0,
            "aic": float(fit.aic), "bic": float(fit.bic), "long_run": long, "now": float(fit.conditional_volatility.iloc[-1] * np.sqrt(year) / 100),
            "volatility": fit.conditional_volatility * np.sqrt(year) / 100, "forecast": (np.sqrt(future.variance.iloc[-1] * year) / 100).tolist(), "observations": len(r)}


def regimes(x: pd.Series, count: int = 2) -> dict:
    """A Markov-switching model in which returns have a different mean and spread in each regime. `now` uses only what was known at each bar; `later` also knows what followed."""
    from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression
    r = 100 * np.log(x).diff().dropna(); need(r, 250, "finding regimes")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        np.random.seed(7)
        fit = MarkovRegression(r.to_numpy(), k_regimes=count, trend="c", switching_variance=True).fit(search_reps=10)
    names = dict(zip(fit.model.param_names, fit.params))
    order = np.argsort([names[f"sigma2[{k}]"] for k in range(count)])  # the calmest first
    return {"regimes": [{"mean": float(names[f"const[{k}]"] / 100), "std": float(np.sqrt(names[f"sigma2[{k}]"]) / 100), "share": float(fit.smoothed_marginal_probabilities[:, k].mean()),
                         "lasts": float(fit.expected_durations[k])} for k in order],
            "now": pd.DataFrame(fit.filtered_marginal_probabilities[:, order], r.index), "later": pd.DataFrame(fit.smoothed_marginal_probabilities[:, order], r.index),
            "converged": bool(fit.mle_retvals.get("converged", True)), "observations": len(r)}


def breaks(x: pd.Series, most: int = 5) -> dict:
    """Dates on which the size of the moves changed for good: the log of squared returns is split where a shift in its mean explains the most, as long as Andrews' sup-F test at 5% agrees."""
    r = np.log(x).diff().dropna(); need(r, 200, "finding breaks")
    y = np.log(r ** 2 + r.var() * 1e-3).to_numpy()
    lag = int(4 * (len(y) / 100) ** (2 / 9))
    def split(lo, hi):
        v = y[lo:hi]; n = len(v)
        edge = max(30, int(0.15 * n))
        if n < 2 * edge + 10: return None
        total, k = np.cumsum(v), np.arange(1, n + 1)
        at = k[edge:n - edge]
        gap = total[at - 1] / at - (total[-1] - total[at - 1]) / (n - at)
        i = int(np.argmax(gap ** 2 * at * (n - at) / n)); cut = int(at[i])
        e = v - np.where(np.arange(n) < cut, v[:cut].mean(), v[cut:].mean())
        long = e @ e / n + 2 * sum((1 - j / (lag + 1)) * (e[j:] @ e[:-j]) / n for j in range(1, lag + 1))  # allows for volatility that comes in clusters
        return lo + cut, float(gap[i] ** 2 * cut * (n - cut) / n / long)
    found, parts = [], [(0, len(y))]
    while parts and len(found) < most:
        lo, hi = parts.pop(0)
        hit = split(lo, hi)
        if hit and hit[1] > 8.85:  # Andrews (1993), one parameter, 15% trimming
            found.append(hit); parts += [(lo, hit[0]), (hit[0], hi)]
    found.sort()
    edges = [0, *(f[0] for f in found), len(r)]
    return {"breaks": [{"date": str(r.index[i])[:10], "sup_f": f} for i, f in found], "critical": 8.85, "observations": len(r),
            "periods": [{"from": str(r.index[a])[:10], "to": str(r.index[b - 1])[:10], "std": float(r.iloc[a:b].std()), "mean": float(r.iloc[a:b].mean())} for a, b in zip(edges, edges[1:])]}


def regress(y: pd.Series, x: pd.DataFrame) -> dict:
    """Least squares with Newey-West standard errors."""
    import statsmodels.api as sm
    both = pd.concat([y.rename("y"), x], axis=1).dropna(); need(both, 30, "a regression")
    lag = int(4 * (len(both) / 100) ** (2 / 9))
    fit = sm.OLS(both["y"], sm.add_constant(both.drop(columns="y"))).fit(cov_type="HAC", cov_kwds={"maxlags": lag})
    return {"parameters": {k: float(v) for k, v in fit.params.items()}, "t": {k: float(v) for k, v in fit.tvalues.items()}, "p_values": {k: float(v) for k, v in fit.pvalues.items()},
            "r2": float(fit.rsquared), "observations": int(fit.nobs), "lags": lag, "data": both, "residuals": fit.resid}


def microstructure(b: pd.DataFrame, n: int = 21) -> dict:
    """What can be estimated about trading costs from ordinary bars. None of these is an order book: they stand in for one."""
    need(b, n + 5, "these estimates")
    change = b["close"].diff()
    cov = change.rolling(n * 3).cov(change.shift())
    roll = 2 * np.sqrt(-cov.where(cov < 0)) / b["close"]
    beta = np.log(b["high"] / b["low"]) ** 2
    beta = beta + beta.shift()
    gamma = np.log(b["high"].rolling(2).max() / b["low"].rolling(2).min()) ** 2
    k = 3 - 2 * np.sqrt(2)
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gamma / k)
    corwin = (2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))).clip(lower=0).rolling(n).mean()
    money = b["close"] * b["volume"]
    amihud = (b["close"].pct_change().abs() / money.where(money > 0)).rolling(n).mean() * 1e7
    return {"roll": roll, "corwin_schultz": corwin, "amihud": amihud}


def forward_test(signal: pd.DataFrame, close: pd.DataFrame, horizon: int, buckets: int = 5, open_: pd.DataFrame | None = None) -> dict:
    """How a signal, known at the close, goes with the return from the next bar's open over the `horizon` bars after it. With five or more instruments they are compared with each other on every date;
    with fewer, each is compared with its own history."""
    start = (open_ if open_ is not None else close).shift(-1)
    ahead = close.shift(-horizon) / start - 1 if horizon > 0 else None
    signal = signal.replace([np.inf, -np.inf], np.nan).astype(float)
    across = signal.shape[1] >= 5
    if across:
        ranks, later = signal.rank(axis=1), ahead.where(signal.notna()).rank(axis=1)
        ic = ranks.where(later.notna()).corrwith(later, axis=1).dropna()
        ic = ic.iloc[::horizon]  # returns that overlap would count the same move more than once
        place = signal.rank(axis=1, pct=True)
    else:
        rows = [(float(stats.spearmanr(*pair.iloc[::horizon].to_numpy().T).statistic), len(pair.iloc[::horizon])) for c in signal if len(pair := pd.concat([signal[c], ahead[c]], axis=1).dropna()) > 30 * 1]
        if not rows: raise NotEnough("There is too little data for this signal.")
        ic = pd.Series([r[0] for r in rows]); place = signal.rank(pct=True)
    group = np.ceil(place * buckets).clip(1, buckets)
    flat = pd.DataFrame({"g": group.to_numpy().ravel(), "r": ahead.to_numpy().ravel()}).dropna(); need(flat, 60, "testing a signal")
    table = flat.groupby("g")["r"].agg(["mean", "count", "std"])
    if across: mean, count = float(ic.mean()), len(ic); t = float(mean / ic.std() * np.sqrt(count)) if ic.std() > 0 else 0.0
    else: count = int(sum(r[1] for r in rows)); mean = float(np.average([r[0] for r in rows], weights=[r[1] for r in rows])); t = mean * np.sqrt(max(count - 2, 1) / max(1e-9, 1 - mean ** 2))
    return {"ic": mean, "t": float(t), "p": float(2 * stats.norm.sf(abs(t))), "independent": count, "across": across, "buckets": table["mean"].tolist(), "counts": table["count"].astype(int).tolist(),
            "observations": len(flat), "ic_series": ic if across else None}

"""Option prices, their sensitivities and implied volatility."""
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm


def black_scholes(spot, strike, years, rate, vol, kind="call", dividend=0.0) -> dict:
    """A European option on something with a steady dividend yield. Rates and volatility are yearly and as fractions; `vega` and `rho` are for one point, `theta` for one calendar day."""
    sign = 1 if kind == "call" else -1
    grow, discount = np.exp(-dividend * years), np.exp(-rate * years)
    root = np.sqrt(years)
    d1 = (np.log(spot / strike) + (rate - dividend + vol ** 2 / 2) * years) / (vol * root)
    d2 = d1 - vol * root
    price = sign * (spot * grow * norm.cdf(sign * d1) - strike * discount * norm.cdf(sign * d2))
    theta = -spot * grow * norm.pdf(d1) * vol / (2 * root) - sign * (rate * strike * discount * norm.cdf(sign * d2) - dividend * spot * grow * norm.cdf(sign * d1))
    return {"price": price, "delta": sign * grow * norm.cdf(sign * d1), "gamma": grow * norm.pdf(d1) / (spot * vol * root), "vega": spot * grow * norm.pdf(d1) * root / 100,
            "theta": theta / 365, "rho": sign * strike * years * discount * norm.cdf(sign * d2) / 100, "chance": norm.cdf(sign * d2), "d1": d1, "d2": d2}


def binomial(spot, strike, years, rate, vol, kind="call", dividend=0.0, american=True, steps=1000) -> float:
    """Cox, Ross and Rubinstein's tree, for options that can be used early."""
    dt = years / steps; up = np.exp(vol * np.sqrt(dt)); down = 1 / up
    chance, discount, sign = (np.exp((rate - dividend) * dt) - down) / (up - down), np.exp(-rate * dt), 1 if kind == "call" else -1
    if not 0 < chance < 1: raise ValueError("These rates don't fit this volatility.")
    prices = spot * up ** np.arange(steps, -steps - 1, -2.0)
    value = np.maximum(sign * (prices - strike), 0)
    for i in range(steps - 1, -1, -1):
        value = discount * (chance * value[:-1] + (1 - chance) * value[1:])
        if american: value = np.maximum(value, sign * (spot * up ** np.arange(i, -i - 1, -2.0) - strike))
    return float(value[0])


def implied_volatility(price, spot, strike, years, rate, kind="call", dividend=0.0) -> float | None:
    """None when no volatility gives this price."""
    gap = lambda v: black_scholes(spot, strike, years, rate, v, kind, dividend)["price"] - price
    try: return float(brentq(gap, 1e-4, 10, xtol=1e-8))
    except ValueError: return None


def monte_carlo(spot, strike, years, rate, vol, kind="call", dividend=0.0, paths=100_000, seed=7) -> dict:
    """The same European price by simulation, with its standard error."""
    z = np.random.default_rng(seed).standard_normal(paths // 2)
    end = spot * np.exp((rate - dividend - vol ** 2 / 2) * years + vol * np.sqrt(years) * np.array([z, -z]))
    pay = np.exp(-rate * years) * np.maximum((1 if kind == "call" else -1) * (end - strike), 0).mean(axis=0)  # each path with its mirror image
    return {"price": float(pay.mean()), "error": float(pay.std(ddof=1) / np.sqrt(len(pay))), "paths": len(pay) * 2, "seed": seed}


def surface(quotes: pd.DataFrame, spot: float, rate: float, dividend: float, today) -> pd.DataFrame:
    """Implied volatility of the options that are out of the money, whose quotes say the most. Quotes that no volatility explains are left out."""
    rows = []
    for q in quotes.itertuples():
        years = (pd.Timestamp(q.expiry) - pd.Timestamp(today)).days / 365
        if years <= 0 or (q.kind == "call") != (q.strike >= spot) or not 0.6 < q.strike / spot < 1.5: continue
        price = (q.bid + q.ask) / 2 if q.bid > 0 and q.ask > 0 else 0
        if price < 0.03 or (q.ask - q.bid) > 0.5 * price: continue
        vol = implied_volatility(price, spot, q.strike, years, rate, q.kind, dividend)
        if vol and 0.01 < vol < 3: rows.append((q.expiry, years, q.strike, q.strike / spot, vol))
    return pd.DataFrame(rows, columns=["expiry", "years", "strike", "moneyness", "volatility"])

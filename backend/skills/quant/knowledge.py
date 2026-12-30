"""QUANT's reference notes. Each says how settled it is: "established" is textbook theory, "debated" has evidence on both sides or fails often in practice.
What the model writes itself is never put here; the page marks that as a hypothesis."""
import re

E, D = "established", "debated"
# title, field, how settled, what it is, the formula, what goes wrong, other words for it
NOTES = [
    ("Returns and log returns", "Financial mathematics", E, "A simple return is the change divided by the old price. Log returns add up over time; simple returns add up across a portfolio.", "r = P1/P0 - 1;  g = ln(P1/P0)", "Mixing the two gives small errors that grow with volatility.", "log return"),
    ("Compounding and CAGR", "Financial mathematics", E, "The steady yearly growth that leads from the first value to the last.", "CAGR = (end/start)^(1/years) - 1", "It hides the path. Two strategies with the same CAGR can have very different falls on the way.", "annual return"),
    ("Annualised volatility", "Financial mathematics", E, "The standard deviation of returns, scaled to a year by the square root of time.", "sigma_year = sigma_bar x sqrt(bars per year)", "The square root assumes that returns are independent. Clusters and trends break this.", "volatility realised volatility standard deviation"),
    ("Geometric Brownian motion", "Financial mathematics", E, "The model behind Black and Scholes: prices follow random log returns with a constant drift and volatility.", "dS = mu S dt + sigma S dW", "Real returns have fatter tails and changing volatility, so it understates extreme moves.", "gbm random walk"),
    ("Stationarity", "Statistics", E, "A series whose mean and spread don't depend on time. Most methods need it. Prices rarely have it; returns roughly do.", "", "Regressing one trending price on another finds a relationship that isn't there.", "unit root stationary"),
    ("Augmented Dickey-Fuller test", "Statistics", E, "Tests whether a series has a unit root, which means that shocks never fade. A small p-value speaks against a unit root.", "dy = a + b y(-1) + sum c dy(-i) + e;  H0: b = 0", "It has little power for slow mean reversion, and breaks make it miss stationarity. Compare it with KPSS, whose null hypothesis is the opposite.", "adf unit root"),
    ("Cointegration", "Statistics", E, "Two prices that wander, but whose weighted difference doesn't. It is different from correlation, which is about short moves.", "y - b x is stationary", "Testing many pairs finds some by luck, and relationships end. A p-value under 0.05 on one stretch is a reason to look further, not to trade.", "pairs engle granger johansen hedge ratio"),
    ("Half-life of mean reversion", "Statistics", E, "How long it takes for half of a gap to close, from an AR(1) fit.", "h = -ln 2 / ln b", "It is biased towards looking fast in short samples.", "ornstein uhlenbeck mean reversion"),
    ("Autocorrelation and the Ljung-Box test", "Statistics", E, "How a series goes with its own past. The test asks whether all of the first few are zero.", "Q = n(n+2) sum r_k^2/(n-k)", "Changing volatility makes the usual bands too narrow for returns.", "acf pacf"),
    ("ARIMA models", "Statistics", E, "Describe a series by its own past values and past errors, after taking differences.", "ARIMA(p, d, q)", "For daily share prices they seldom beat 'no change' outside the sample they were fitted to.", "arma ar forecast"),
    ("GARCH models", "Statistics", E, "Volatility today depends on yesterday's surprise and yesterday's volatility, which describes how calm and wild periods cluster.", "v = omega + alpha e(-1)^2 + beta v(-1)", "It forecasts how large moves are, not which way they go. Alpha plus beta close to 1 often hides a break.", "arch egarch gjr volatility clustering"),
    ("Regime switching", "Statistics", D, "Assumes that the market moves between a few hidden states, each with its own mean and spread.", "", "The states are clear afterwards and unclear at the time. Only the filtered probabilities could have been known then.", "markov hidden regime"),
    ("Structural breaks", "Statistics", E, "Dates on which the way a series behaves changed for good.", "sup-F over possible dates", "Critical values are higher than for a date that was chosen beforehand.", "break change point"),
    ("Multiple testing", "Statistics", E, "The best of many tries looks good even when all are useless. With 20 tests at 5% one is expected to pass by luck.", "", "Count every version that was tried, also the ones that were thrown away.", "data snooping p-hacking bonferroni"),
    ("Information coefficient", "Alpha research", E, "The rank correlation between a signal and the return that follows it.", "IC = spearman(signal, later return)", "Overlapping returns make it look more certain than it is. For daily share signals 0.02 to 0.05 is already a lot.", "ic alpha signal"),
    ("Momentum", "Alpha research", D, "Shares that did well over the last 3 to 12 months have tended to keep doing better than others.", "", "It is documented across markets, and has sudden crashes. Costs take much of it.", "trend following factor"),
    ("Short-term reversal", "Alpha research", D, "Shares that fell most in the last days or weeks have tended to recover a little.", "", "Much of it is the spread between buying and selling, which a test on closing prices can't earn.", "mean reversion"),
    ("Volume as a signal", "Alpha research", D, "Unusual volume can mean news or attention, and is often used to confirm a breakout.", "relative volume = volume / its usual level", "The evidence is mixed, and it depends on the market, the period and how it is measured.", "rvol volume breakout obv"),
    ("Factor models", "Alpha research", E, "Explain returns by a few common sources such as the market, size, value and momentum.", "r = a + b1 f1 + b2 f2 + e", "Hundreds of factors have been published, and many don't hold up in new data.", "capm fama french beta"),
    ("Moving averages", "Trading", D, "Smooth the price to show its direction. EMA gives recent prices more weight.", "EMA = a P + (1-a) EMA(-1), a = 2/(n+1)", "They always lag, and lose money by switching often in a market without a trend.", "sma ema crossover"),
    ("RSI", "Trading", D, "Compares the size of recent rises and falls on a scale from 0 to 100, with Wilder's smoothing.", "RSI = 100 U/(U+D)", "In a strong trend it can stay above 70 or below 30 for weeks. The levels are conventions, not laws.", "relative strength index"),
    ("MACD", "Trading", D, "The gap between a fast and a slow EMA, and an EMA of that gap.", "EMA12 - EMA26; signal EMA9", "It is made only of past prices, so it adds nothing that they don't hold.", ""),
    ("VWAP", "Trading", E, "The average price of the day weighted by volume. Large orders are measured against it.", "sum(P V)/sum(V)", "It starts again each day; on daily bars only a rolling version makes sense.", ""),
    ("Transaction costs and slippage", "Trading", E, "Brokerage, taxes, the spread, and the price moving against an order.", "", "For Indian shares the securities transaction tax alone is large for fast strategies. A test without costs says nothing about them.", "fees brokerage stt spread"),
    ("Look-ahead and survivorship bias", "Backtesting", E, "Look-ahead uses something that wasn't known yet. Survivorship tests only the companies that still exist.", "", "Both make results look better than they were. Testing today's index members over ten years has the second.", "bias"),
    ("Overfitting", "Backtesting", E, "Rules that fit the noise of one stretch of history and fail on the next.", "", "Fewer settings, a stretch that isn't touched until the end, walk-forward tests and the deflated Sharpe ratio all help. None proves that a strategy works.", "walk forward out of sample deflated sharpe curve fitting"),
    ("Sharpe and Sortino ratio", "Portfolio and risk", E, "Return above the risk-free rate for each unit of volatility. Sortino counts only the downside.", "S = (r - rf)/sigma x sqrt(year)", "From five years of data a Sharpe ratio of 1 is uncertain by about 0.45 either way. Selling options looks great until it doesn't.", "sharpe sortino"),
    ("Drawdown", "Portfolio and risk", E, "The fall from the highest value so far.", "", "The deepest one yet to come is probably deeper than the one in the test.", "max drawdown calmar"),
    ("Mean-variance optimisation", "Portfolio and risk", E, "Finds the weights with the least risk for each expected return.", "min w'Cw with w'm = target", "It trusts past average returns, which are very uncertain. Equal weights or least variance often do better afterwards.", "markowitz efficient frontier"),
    ("Risk parity", "Portfolio and risk", D, "Gives every asset the same share of the total risk instead of the same amount of money.", "w_i (Cw)_i equal for all i", "It leans on bonds and on correlations staying as they were.", "risk budgeting"),
    ("Value at risk and expected shortfall", "Portfolio and risk", E, "VaR is the loss that is exceeded only in, say, 5% of cases. Shortfall is the average loss in those.", "", "VaR says nothing about how bad the bad cases are. Test how often it was exceeded.", "var cvar es kupiec"),
    ("Kelly criterion", "Portfolio and risk", E, "The bet size that makes wealth grow fastest in the long run when the odds are known.", "f = mu/sigma^2", "The odds are never known, and full Kelly has very deep falls. Many use half or less.", "position sizing"),
    ("Black-Scholes-Merton", "Derivatives", E, "The price of a European option from the price, strike, time, rate, volatility and dividend yield.", "C = S e^(-qT) N(d1) - K e^(-rT) N(d2)", "It assumes one constant volatility. Options at different strikes disagree, which is the smile.", "option pricing european"),
    ("The Greeks", "Derivatives", E, "How an option's price changes: delta with the share, gamma of delta, vega with volatility, theta with time and rho with rates.", "", "They hold for small moves and change themselves.", "delta gamma vega theta rho"),
    ("Implied volatility", "Derivatives", E, "The volatility that makes the model's price equal the market's.", "", "It holds a premium for risk, so it is usually above what follows. It isn't a pure forecast.", "iv smile skew volatility surface"),
    ("Put-call parity", "Derivatives", E, "Ties European calls and puts with the same strike and date together.", "C - P = S e^(-qT) - K e^(-rT)", "For American options it is only a range.", "parity"),
    ("Market microstructure", "Market structure", E, "How orders become prices: the spread, depth, and what trading itself does to the price.", "", "Ordinary bars don't show the order book. Roll, Corwin-Schultz and Amihud only estimate parts of it.", "order book liquidity bid ask"),
    ("Adjusted prices", "Data", E, "Past prices changed so that splits and dividends don't look like falls.", "", "Adjusted for dividends is right for returns. The price that was really paid is the one that isn't adjusted. Never mix the two in one series.", "split dividend"),
    ("Reproducible research", "Quant development", E, "Another run with the same data, settings, seed and versions gives the same numbers.", "", "Providers change their history without saying so, which is why every run here notes a fingerprint of its data.", "seed version"),
]
KEYS = ("title", "field", "status", "text", "formula", "pitfall", "words")
NOTES = [dict(zip(KEYS, n)) for n in NOTES]
COMMON = set("a an and are as at be by can do does for from how i in is it its me my of on or tell that the then this to use what whats when which who why with work works explain about mean means define difference between you should".split())


def look_up(text: str, most: int = 4) -> list[dict]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in COMMON]
    if not words: return []
    scored = []
    for note in NOTES:
        title, also, body = (set(re.findall(r"[a-z0-9]+", note[k].lower())) for k in ("title", "words", "text"))
        score = sum(4 * (w in title or w.rstrip("s") in title) + 3 * (w in also or w.rstrip("s") in also) + (w in body) for w in words)
        if score >= 3: scored.append((score, note))
    scored.sort(key=lambda s: -s[0])
    return [n for s, n in scored[:most] if s >= scored[0][0] * 0.5]

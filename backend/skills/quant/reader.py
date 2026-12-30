"""Reads plain requests without a model: "Fetch five years of RELIANCE data, calculate RSI, EMA 20 and MACD, then plot everything". What it isn't sure of it leaves to the model."""
import re

from backend.skills.quant import indicators as ind
from backend.skills.quant.engine import VOLUME_IDEA
from backend.skills.quant.providers import INDEXES, NSE, WORDS

NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())} | {"fifteen": 15, "twenty": 20, "thirty": 30, "fifty": 50, "a": 1, "an": 1}
# Capital words that aren't shares.
NOT_SYMBOLS = {n.upper() for n in ind.CATALOG} | set("""I A AN AND OR THE IT ITS OF ON IN TO FOR BY WITH THEN ALL MY IS ARE EMA SMA WMA RSI MACD VWAP ATR ADX OBV MFI CMF VPT ROC BB AD NSE BSE US USA INR USD CSV SQL PNG VAR ES CVAR ADF KPSS ACF PACF AR MA ARMA
ARIMA GARCH EGARCH GJR IV OHLC OHLCV API AI PDF ETF ETFS IPO P L Q D OK CALL PUT BUY SELL LONG SHORT PLOT SHOW FETCH GET DATA CAGR SHARPE HV RV QUANT KRONOS APOLLO APPOLO DYNAMIS DO WHAT WHY HOW CAN YOU PRICE PRICES RETURNS CHART VOLUME YEAR YEARS DAY DAYS MONTH MONTHS WEEK WEEKS
BACKTEST RUN TEST BUILD FIND CALCULATE COMPARE""".split())
SAYS = {"bollinger": r"bollinger|\bbbands?\b", "macd": r"\bmacd\b", "rsi": r"\brsi\b|relative strength index", "vwap": r"\bvwap\b", "stochastic": r"stochastic", "atr": r"\batr\b|average true range", "adx": r"\badx\b", "donchian": r"donchian",
        "ichimoku": r"ichimoku", "roc": r"\broc\b|rate of change", "obv": r"\bobv\b|on[- ]balance", "mfi": r"\bmfi\b|money flow index", "cmf": r"\bcmf\b|chaikin", "ad": r"accumulation", "vpt": r"\bvpt\b|volume price trend", "rvol": r"relative volume|\brvol\b", "zscore": r"\bz[- ]?score"}
AVERAGES = {"sma": r"sma|simple moving averages?|moving averages?", "ema": r"ema|exponential moving averages?", "wma": r"wma|weighted moving averages?"}


def symbols(text: str) -> list[str]:
    found: dict[int, str] = {}
    taken = [False] * len(text)
    def take(m, name):
        if not any(taken[m.start():m.end()]):
            taken[m.start():m.end()] = [True] * (m.end() - m.start()); found[m.start()] = name
    for name in sorted([*INDEXES, *WORDS], key=len, reverse=True):
        # META, IT and other plain words count only when they are written like a name.
        for m in re.finditer(rf"(?<![\w^.]){re.escape(name)}(?![\w.]*\w)", text, re.I if name not in ("META", "DOW", "KOTAK", "APPLE", "VIX") else 0): take(m, name)
    for m in re.finditer(r"(?<![\w.])(\^?[A-Za-z][A-Za-z0-9&\-]{0,14}\.(?:NS|BO)|\^[A-Z]{2,10})(?!\w)", text, re.I): take(m, m[1].upper())
    for m in re.finditer(r"(?<![\w.^])[A-Za-z][A-Za-z&\-]{1,13}(?![\w])", text):
        word = m[0]
        if word.upper() in NSE and (word.isupper() or len(word) > 4 or word.lower() in ("tcs", "infy", "sbin", "ntpc", "ongc")) or word.isupper() and len(word) <= 5 and word not in NOT_SYMBOLS: take(m, word.upper())
    return list(dict.fromkeys(found[k] for k in sorted(found)))


def count(word: str) -> float | None:
    return float(word) if re.fullmatch(r"\d+(\.\d+)?", word) else NUMBERS.get(word)


def years(text: str) -> float | None:
    if m := re.search(r"\b(\d+(?:\.\d+)?|" + "|".join(NUMBERS) + r")[- ]?(years?|yrs?|y|months?|weeks?|days?)\b(?!\s*(?:realis|realiz|volat|moving|ema|sma|rolling|rsi|window|average|high|low))", text.lower()):
        n = count(m[1])
        return n / {"y": 1, "m": 12, "w": 52.2, "d": 365.25}[m[2][0]] if n else None
    return 1.0 if re.search(r"\b(last|past) year\b", text.lower()) else None


def indicators(text: str) -> list[str]:
    low, out = text.lower(), []
    for name, says in AVERAGES.items():
        extra = r"(?<!exponential )(?<!weighted )" if name == "sma" else ""
        for m in re.finditer(rf"(?:(\d+)[- ]?(?:day|bar|period)?[- ]?)?{extra}\b(?:{says})\b[\s(]*(\d+(?:\s*(?:,|and|&|/)\s*\d+\b(?!\s*(?:year|month|day|%)))*)?", low):
            numbers = re.findall(r"\d+", m[2] or "") or ([m[1]] if m[1] else ["20"])
            if m[1] and m[2] is None: numbers = [m[1]]
            out += [f"{name} {n}" for n in numbers if 1 < int(n) <= 500]
    for name, says in SAYS.items():
        if m := re.search(rf"(?:{says})[\s(]*(\d{{1,3}}(?:\s*,\s*\d{{1,3}})*)?\)?(?!\s*(?:year|month))", low):
            only = len(ind.CATALOG[name][2])
            out.append(name + (" " + " ".join(re.findall(r"\d+", m[1])[:only]) if m[1] and only else ""))
    return list(dict.fromkeys(out))


def read(text: str, now: dict) -> list[tuple[str, dict]] | None:
    """The tools to run, in order, or None. `now` is what the conversation is about: "it" means the instruments in it."""
    low, names = " ".join(text.lower().split()), symbols(text)
    has = lambda *ways: any(re.search(w, low) for w in ways)
    about = names or now.get("datasets") or []
    span = years(text)
    # Questions, code and conditions need understanding, so the model gets them.
    if has(r"\bwhy\b", r"\bcode\b|\bpython\b|\bscript\b", r"\bshould i\b|\brecommend", r"\bunless\b|\binstead\b|\bexcept\b", r"\bif (?:the|it|its|price|close)\b"): return None
    if m := re.fullmatch(r"(?:please )?(?:what(?:'s| is| are)|explain|define|how (?:does|do)|tell me about) (.{2,80}?)(?: work| mean)?[?.! ]*", low):
        from backend.skills.quant.knowledge import look_up
        if not names and not has(r"\bits?\b", r"\bcurrent\b|\bnow\b|\btoday\b|\blatest\b") and look_up(m[1]): return [("explain", {"topic": m[1]})]
    fetches = has(r"\b(fetch|download|get|load|pull|import)\b") or span and names
    timeframe = next((t for t, w in (("1m", r"\b(?:1|one)[- ]?min"), ("5m", r"\b(?:5|five)[- ]?min"), ("15m", r"\b(?:15|fifteen)[- ]?min"), ("30m", r"\b(?:30|thirty)[- ]?min"), ("1h", r"\bhourly\b|\b(?:1|one)[- ]?hour"), ("1wk", r"\bweekly\b"), ("1mo", r"\bmonthly (?:bars|data|prices|candles)")) if has(w)), None)
    exchange = "BSE" if has(r"\bbse\b") else "NSE" if has(r"\bnse\b") else "auto"
    plan: list[tuple[str, dict]] = []
    if names and (fetches or timeframe or exchange != "auto"):
        plan.append(("fetch", {"symbols": names, "years": span or (5 if timeframe in (None, "1wk", "1mo") else 0.15 if timeframe != "1h" else 1.9), "timeframe": timeframe or "1d", "exchange": exchange}))
    # After a fetch, "it" is what was just fetched, so the tools that follow need no names.
    one = {} if plan and len(names) == 1 else {"dataset": about[0]} if about else {}
    many = {} if plan and len(names) > 1 else {"datasets": about} if about else {}
    if not about: return None
    found = indicators(text)
    bars = next((int(m[1]) for m in [re.search(r"\b(\d{1,3})[- ]?(?:day|bar|period|d)\b", low)] if m), None)
    if has(r"co-?integrat"):
        return [*plan, ("cointegration", many)] if len(about) == 2 else None
    if has(r"\bpairs? trad"): return [*plan, ("pairs_backtest", many)] if len(about) == 2 else None
    if has(r"back-?test|strategy|walk[- ]forward"):
        # Only its own example idea is certain enough; any other rule is for the model to write down.
        if has(r"volume") and not found and not has(r"\d+\s*%|\bwhen\b|crosses"): return [*plan, ("backtest", {**({} if plan else {"datasets": about}), "strategy": VOLUME_IDEA})]
        if len([f for f in found if f[:3] in ("ema", "sma")]) == 2 and len(found) == 2 and has(r"cross") and not has(r"\brsi\b|stop|short"):
            kind, fast, slow = found[0][:3], *sorted(int(f.split()[1]) for f in found)
            return [*plan, ("backtest", {**({} if plan else {"datasets": about}), "strategy": {"long_entry": f"{kind}(fast) > {kind}(slow)", "long_exit": f"{kind}(fast) < {kind}(slow)", "params": {"fast": fast, "slow": slow}}})]
        return None
    single = [("realised_volatility", r"(?:reali[sz]ed|historical|rolling)[a-z\- ]* vol(?:atility)?\b|\d+[- ]day vol(?:atility)?\b", {"window": bars or 20, **({"years": span} if span else {})}), ("garch", r"\bgarch\b", {}), ("arima", r"\barima\b", {}), ("regimes", r"\bregimes?\b", {}),
              ("structural_breaks", r"\bbreaks\b|\bstructural\b", {}), ("stationarity", r"\badf\b|stationar|unit root|dickey", {}), ("autocorrelation", r"auto-?correlation|\bacf\b", {}), ("distribution", r"distribution|histogram", {}), ("monthly_returns", r"monthly returns|seasonal", {}),
              ("check_quality", r"data quality|missing (?:days|periods|data)", {}), ("liquidity", r"liquidity|microstructure", {})]
    group = [("monte_carlo", r"monte[- ]?carlo", {}), ("value_at_risk", r"\bvar\b|value[- ]at[- ]risk|expected shortfall", {}), ("stress_test", r"stress", {}), ("optimise_portfolio", r"efficient frontier|optimi[sz]e|markowitz|risk parity", {}), ("portfolio_performance", r"draw-?down|sharpe|performance", {})]
    did = [(do, {**one, **more}) for do, says, more in single if has(says)] + [(do, {**many, **more}) if len(about) > 1 else (do, {**({} if plan else {"datasets": about[:1]}), **more}) for do, says, more in group if has(says)]
    if len(about) > 1:
        if has(r"rolling (?:correlation|beta)|\bbeta\b") and len(about) == 2: did.append(("rolling_relation", many))
        elif has(r"correlat") and not has(r"auto-?correlat"): did.append(("correlations", many))
        if not found and not did and has(r"\bcompare|\bversus\b|\bvs\.?\b") and len(about) <= 6: did.append(("compare", many))
    if found or not did and has(r"\b(plot|chart|draw|graph|show|candles?|candlesticks?|ohlc)\b"):
        kind = "line" if has(r"\bline (?:chart|plot|graph)") else "area" if has(r"\barea\b") else "ohlc" if has(r"\bohlc\b") else "candlestick"
        for name in about if len(about) <= 3 else about[:1]: did.append(("chart", {**(one if len(about) == 1 else {"dataset": name}), "indicators": ", ".join(found), "kind": kind}))
    if not did and not plan: return None
    # A longer request that was only partly understood goes to the model.
    if len(low.split()) > 22 and len(did) < 1: return None
    return plan + did

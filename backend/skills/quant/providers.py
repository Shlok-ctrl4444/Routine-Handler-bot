"""Where price bars come from. Each provider is one class with the same `bars` method, and a dataset always comes from exactly one of them.
A provider that fails is reported. Another never takes its place on its own."""
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import quote

import pandas as pd

TIMEFRAMES = ("1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo")
# Bare names that mean the NSE. Any other share needs its exchange, such as ZOMATO.NS or "zomato on the NSE".
NSE = set("""ADANIENT ADANIPORTS APOLLOHOSP ASIANPAINT AXISBANK BAJAJ-AUTO BAJFINANCE BAJAJFINSV BEL BHARTIARTL BPCL BRITANNIA CIPLA COALINDIA DIVISLAB DRREDDY EICHERMOT ETERNAL
GRASIM HCLTECH HDFCBANK HDFCLIFE HEROMOTOCO HINDALCO HINDUNILVR ICICIBANK INDIGO INDUSINDBK INFY ITC JIOFIN JSWSTEEL KOTAKBANK LT LTIM M&M MARUTI MAXHEALTH NESTLEIND NTPC ONGC POWERGRID
RELIANCE SBILIFE SBIN SHRIRAMFIN SUNPHARMA TATACONSUM TATAMOTORS TATASTEEL TCS TECHM TITAN TRENT ULTRACEMCO WIPRO VEDL DLF IRCTC PNB BANKBARODA IDEA YESBANK TATAPOWER ZEEL HAL IRFC
NIFTYBEES BANKBEES GOLDBEES JUNIORBEES LIQUIDBEES""".split())
WORDS = {"INFOSYS": "INFY", "HDFC BANK": "HDFCBANK", "HDFC": "HDFCBANK", "ICICI BANK": "ICICIBANK", "ICICI": "ICICIBANK", "STATE BANK": "SBIN", "SBI": "SBIN", "AIRTEL": "BHARTIARTL",
         "BHARTI AIRTEL": "BHARTIARTL", "TATA MOTORS": "TATAMOTORS", "TATA STEEL": "TATASTEEL", "ASIAN PAINTS": "ASIANPAINT", "AXIS BANK": "AXISBANK", "KOTAK": "KOTAKBANK",
         "LARSEN": "LT", "MAHINDRA": "M&M", "HUL": "HINDUNILVR", "BAJAJ FINANCE": "BAJFINANCE", "SUN PHARMA": "SUNPHARMA", "RELIANCE INDUSTRIES": "RELIANCE", "ZOMATO": "ETERNAL",
         "APPLE": "AAPL", "MICROSOFT": "MSFT", "GOOGLE": "GOOGL", "ALPHABET": "GOOGL", "AMAZON": "AMZN", "TESLA": "TSLA", "NVIDIA": "NVDA", "META": "META", "NETFLIX": "NFLX"}
INDEXES = {"NIFTY": "^NSEI", "NIFTY 50": "^NSEI", "NIFTY50": "^NSEI", "BANKNIFTY": "^NSEBANK", "BANK NIFTY": "^NSEBANK", "NIFTY BANK": "^NSEBANK", "SENSEX": "^BSESN", "INDIA VIX": "^INDIAVIX",
           "S&P 500": "^GSPC", "S&P500": "^GSPC", "SP500": "^GSPC", "SPX": "^GSPC", "NASDAQ": "^IXIC", "NASDAQ 100": "^NDX", "DOW": "^DJI", "DOW JONES": "^DJI", "VIX": "^VIX"}
SUFFIX = {"NSE": ".NS", "BSE": ".BO", "US": ""}


class ProviderError(Exception):
    """Its text is shown to the user."""


@dataclass
class Fetched:
    bars: pd.DataFrame  # open, high, low, close, volume; the index is the exchange's own time, without a zone
    name: str
    exchange: str
    currency: str
    timezone: str
    source: str
    note: str = ""


def resolve(text: str, exchange: str = "auto") -> str:
    """The symbol, as Yahoo writes it, of what the user typed."""
    name = " ".join(str(text).upper().split())
    if not name or len(name) > 30 or not re.fullmatch(r"[\^A-Z0-9&.\-= ]+", name):
        raise ProviderError(f'"{text}" doesn\'t look like a symbol. Try RELIANCE, TCS.BO, AAPL or NIFTY.')
    if name in INDEXES: return INDEXES[name]
    name = WORDS.get(name, name).replace(" ", "")
    if name.startswith("^") or "=" in name or name.endswith((".NS", ".BO")): return name
    if exchange in SUFFIX: return name + SUFFIX[exchange]
    return f"{name}.NS" if name in NSE else name


def exchange_of(symbol: str) -> str:
    if symbol.endswith(".NS") or symbol in ("^NSEI", "^NSEBANK", "^INDIAVIX"): return "NSE"
    if symbol.endswith(".BO") or symbol == "^BSESN": return "BSE"
    return "US"


class Yahoo:
    """Yahoo Finance through yfinance: free, unofficial and meant for personal use. Prices are always adjusted for splits; `adjusted` also takes dividends into account."""
    id, name = "yahoo", "Yahoo Finance"
    needs_key = False
    adjustments = {True: "splits and dividends", False: "splits only"}
    # How far back it goes, in days.
    REACH = {"1m": 7, "5m": 59, "15m": 59, "30m": 59, "1h": 729}

    def bars(self, symbol: str, timeframe: str, start: date, end: date, adjusted: bool, key: str = "") -> Fetched:
        import yfinance
        start, note = self._reach(timeframe, start)
        try:
            ticker = yfinance.Ticker(symbol)
            frame = ticker.history(start=start, end=end + timedelta(days=1), interval=timeframe, auto_adjust=adjusted, actions=False, raise_errors=True, timeout=20)
            about = ticker.history_metadata or {}
        except Exception as error:  # yfinance has many of its own, and requests' and curl's
            text = type(error).__name__
            if "RateLimit" in text: raise ProviderError("Yahoo is refusing requests for now because there were too many. Try again in a few minutes.") from None
            if "Missing" in text or "delisted" in str(error).lower() or "no data" in str(error).lower() or "not found" in str(error).lower():
                raise ProviderError(f"Yahoo has no {timeframe} prices for {symbol} in that period. Check the symbol and the exchange.") from None
            raise ProviderError(f"I couldn't get prices from Yahoo Finance ({text}). Check the internet connection.") from None
        if frame is None or frame.empty: raise ProviderError(f"Yahoo has no {timeframe} prices for {symbol} in that period. Check the symbol and the exchange.")
        return self._finish(symbol, timeframe, frame, about, note, "Yahoo Finance through yfinance (unofficial, for personal use)")

    def _reach(self, timeframe: str, start: date) -> tuple[date, str]:
        if (reach := self.REACH.get(timeframe)) and start < date.today() - timedelta(days=reach):
            start = date.today() - timedelta(days=reach)
            return start, f"Yahoo only has {timeframe} bars for the last {reach + 1} days, so it starts on {start}."
        return start, ""

    def _finish(self, symbol: str, timeframe: str, frame: pd.DataFrame, about: dict, note: str, source: str) -> Fetched:
        zone = str(frame.index.tz or about.get("exchangeTimezoneName") or "UTC")
        frame.index = frame.index.tz_localize(None)
        if timeframe in ("1d", "1wk", "1mo"): frame.index = frame.index.normalize()
        frame = frame.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
        # Today's bar isn't finished while the market is open.
        if timeframe == "1d" and len(frame) and not self._closed(frame.index[-1], zone):
            frame, note = frame.iloc[:-1], (note + " Today's bar was left out because the market hasn't closed yet.").strip()
        return Fetched(frame, about.get("longName") or about.get("shortName") or symbol, exchange_of(symbol), about.get("currency") or ("INR" if exchange_of(symbol) != "US" else "USD"),
                       zone, source, note)

    @staticmethod
    def _closed(day: pd.Timestamp, zone: str) -> bool:
        now = pd.Timestamp.now(tz=zone).tz_localize(None)
        return day.date() < now.date() or now.time() >= pd.Timestamp("16:30").time()

    def options(self, symbol: str) -> tuple[pd.DataFrame, float]:
        """Today's option quotes for a US symbol: expiry, strike, kind, bid, ask, last."""
        import yfinance
        try:
            ticker = yfinance.Ticker(symbol)
            days = [d for d in ticker.options if (date.fromisoformat(d) - date.today()).days >= 5][:8]
            parts = []
            for day in days:
                chain = ticker.option_chain(day)
                for kind, quotes in (("call", chain.calls), ("put", chain.puts)):
                    parts.append(quotes[["strike", "bid", "ask", "lastPrice"]].rename(columns={"lastPrice": "last"}).assign(expiry=day, kind=kind))
            spot = float(ticker.history(period="5d", auto_adjust=False)["Close"].iloc[-1])
        except Exception as error:
            raise ProviderError(f"I couldn't get option quotes from Yahoo Finance ({type(error).__name__}).") from None
        if not parts: raise ProviderError(f"Yahoo has no option quotes for {symbol}. It mostly has them for US shares, not for the NSE.")
        return pd.concat(parts, ignore_index=True), spot


class YahooChart(Yahoo):
    """The same prices without yfinance, which doesn't run on the phone: it reads the address behind Yahoo's own charts. `get(url)` returns a status and the bytes."""

    def __init__(self, get): self.get = get

    def bars(self, symbol: str, timeframe: str, start: date, end: date, adjusted: bool, key: str = "") -> Fetched:
        import json
        start, note = self._reach(timeframe, start)
        zone = "America/New_York" if exchange_of(symbol) == "US" else "Asia/Kolkata"
        at = lambda day: int(pd.Timestamp(day).tz_localize(zone).timestamp())
        status, body = self.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?period1={at(start)}&period2={at(end + timedelta(days=1))}&interval={timeframe}&includePrePost=false&events=div%2Csplits")
        nothing = ProviderError(f"Yahoo has no {timeframe} prices for {symbol} in that period. Check the symbol and the exchange.")
        if status == 429: raise ProviderError("Yahoo is refusing requests for now because there were too many. Try again in a few minutes.")
        if status == 599: raise ProviderError("I couldn't reach Yahoo Finance. Check the internet connection.")
        if status in (400, 404, 422): raise nothing
        if status != 200: raise ProviderError(f"Yahoo Finance answered with status {status}. Try again later.")
        try: found = json.loads(body)["chart"]["result"][0]
        except (ValueError, KeyError, TypeError, IndexError): raise ProviderError("Yahoo Finance sent something I can't read.") from None
        about = found.get("meta") or {}
        if not found.get("timestamp"): raise nothing
        quotes = found["indicators"]["quote"][0]
        frame = pd.DataFrame({c: quotes.get(c) for c in ("open", "high", "low", "close", "volume")}, index=pd.to_datetime(found["timestamp"], unit="s", utc=True), dtype="float64")
        frame.index = frame.index.tz_convert(about.get("exchangeTimezoneName") or zone)
        whole = (found["indicators"].get("adjclose") or [{}])[0].get("adjclose")
        if adjusted and whole:
            share = pd.Series(whole, frame.index, dtype="float64") / frame["close"]
            for column in ("open", "high", "low", "close"): frame[column] *= share
        frame = frame[frame[["open", "high", "low", "close"]].notna().any(axis=1)]
        if frame.empty: raise nothing
        if timeframe not in ("1d", "1wk", "1mo"):  # Yahoo adds the closing price and the price of this moment as rows of their own, which aren't whole bars
            periods = about.get("tradingPeriods")
            closes = pd.to_datetime([p["end"] for day in periods for p in day], unit="s", utc=True) if isinstance(periods, list) else []
            frame = frame[~frame.index.isin(closes)]
            if len(frame) > 1 and frame.index[-1] - frame.index[-2] < pd.Timedelta(timeframe.replace("m", "min")): frame = frame.iloc[:-1]
            if frame.empty: raise nothing
        if timeframe in ("1d", "1wk", "1mo") and len(frame) > 1:  # the price of this moment may come as a row of its own
            period = frame.index.tz_localize(None).to_period({"1d": "D", "1wk": "W", "1mo": "M"}[timeframe])
            if period[-1] == period[-2]:
                a, b = frame.iloc[-2], frame.iloc[-1]
                frame.iloc[-2] = [a["open"], max(a["high"], b["high"]), min(a["low"], b["low"]), b["close"], a["volume"] if timeframe == "1d" else a["volume"] + b["volume"]]
                frame = frame.iloc[:-1]
        return self._finish(symbol, timeframe, frame, about, note, "Yahoo Finance's chart data (unofficial, for personal use)")

    def options(self, symbol: str):
        raise ProviderError("Live option quotes only work in QUANT on the laptop. Prices, Greeks and implied volatility from your own numbers work here too.")


class Upstox:
    """The broker's official history for the NSE and BSE. It needs the user's own access token, which Upstox ends every day."""
    id, name = "upstox", "Upstox"
    needs_key = True
    adjustments = {True: "", False: "not stated by Upstox"}
    URL = "https://api.upstox.com/v3/historical-candle"
    LIST = "https://assets.upstox.com/market-quote/instruments/exchange/{}.json.gz"
    UNITS = {"1m": ("minutes", 1, 28), "5m": ("minutes", 5, 28), "15m": ("minutes", 15, 28), "30m": ("minutes", 30, 85), "1h": ("hours", 1, 85),
             "1d": ("days", 1, 3600), "1wk": ("weeks", 1, 3600), "1mo": ("months", 1, 3600)}
    INDEX = {"^NSEI": "NSE_INDEX|Nifty 50", "^NSEBANK": "NSE_INDEX|Nifty Bank", "^BSESN": "BSE_INDEX|SENSEX", "^INDIAVIX": "NSE_INDEX|India VIX"}

    def __init__(self, http=None): self.http, self.lists = http, {}

    def _get(self, url: str, **more):
        try:
            if not self.http: import httpx
            response = (self.http or httpx).get(url, timeout=30, **more)
        except Exception:
            raise ProviderError("I couldn't reach Upstox. Check the internet connection.") from None
        if response.status_code in (401, 403): raise ProviderError("Upstox didn't accept the access token. It ends every day at about 3:30 AM, so paste a new one in Settings.")
        if response.status_code == 429: raise ProviderError("Upstox is refusing requests for now because there were too many. Try again in a minute.")
        if response.status_code != 200: raise ProviderError(f"Upstox answered with status {response.status_code}.")
        return response

    def _instrument(self, symbol: str) -> tuple[str, str]:
        if symbol in self.INDEX: return self.INDEX[symbol], symbol
        if not symbol.endswith((".NS", ".BO")): raise ProviderError("Upstox only has the NSE and BSE. Use Yahoo Finance for other exchanges.")
        exchange, bare = exchange_of(symbol), symbol[:-3]
        if exchange not in self.lists:
            import gzip, json
            data = self._get(self.LIST.format(exchange)).content
            self.lists[exchange] = {i["trading_symbol"]: (i["instrument_key"], i.get("name", "")) for i in json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)
                                    if i.get("segment") == f"{exchange}_EQ"}
        if bare not in self.lists[exchange]: raise ProviderError(f"Upstox doesn't list {bare} on the {exchange}.")
        return self.lists[exchange][bare]

    def bars(self, symbol: str, timeframe: str, start: date, end: date, adjusted: bool, key: str = "") -> Fetched:
        if not key: raise ProviderError("Upstox needs your access token. Add it in Settings first.")
        if adjusted: raise ProviderError("Upstox doesn't say how its prices are adjusted, so I can't offer them as adjusted for dividends. Turn that off, or use Yahoo Finance.")
        instrument, name = self._instrument(symbol)
        unit, count, step = self.UNITS[timeframe]
        oldest = date(2022, 1, 1) if unit in ("minutes", "hours") else date(2000, 1, 1)
        note = f"Upstox has {timeframe} bars from {oldest}." if start < oldest else ""
        rows, last = [], end
        while last >= max(start, oldest):
            first = max(start, oldest, last - timedelta(days=step))
            answer = self._get(f"{self.URL}/{quote(instrument, safe='')}/{unit}/{count}/{last}/{first}", headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}).json()
            rows += answer.get("data", {}).get("candles", [])
            last = first - timedelta(days=1)
        if not rows: raise ProviderError(f"Upstox has no {timeframe} prices for {symbol} in that period.")
        frame = pd.DataFrame([r[:6] for r in rows], columns=["ts", "open", "high", "low", "close", "volume"])
        frame.index = pd.DatetimeIndex(pd.to_datetime(frame.pop("ts"), utc=True)).tz_convert("Asia/Kolkata").tz_localize(None)
        if unit in ("days", "weeks", "months"): frame.index = frame.index.normalize()
        return Fetched(frame.astype(float).sort_index(), name, exchange_of(symbol), "INR", "Asia/Kolkata", "Upstox historical candles, with your own access", note)


PROVIDERS = {p.id: p for p in (Yahoo(), Upstox())}

DATES = ("date", "datetime", "time", "timestamp", "ts", "day")


def from_csv(text: str) -> pd.DataFrame:
    """Bars from a CSV file of the user's. It needs a date and a close; without the other prices the close stands for them."""
    try:
        frame = pd.read_csv(io.StringIO(text), thousands=",")
    except Exception:
        raise ProviderError("I couldn't read that as a CSV file.") from None
    frame.columns = [re.sub(r"[^a-z]", "", str(c).lower()) for c in frame.columns]
    frame = frame.rename(columns={"closeprice": "close", "openprice": "open", "highprice": "high", "lowprice": "low", "ltp": "close", "vol": "volume", "tottrdqty": "volume", "totaltradedquantity": "volume"})
    frame = frame.loc[:, ~frame.columns.duplicated()]
    when = next((c for c in DATES if c in frame), None)
    if not when or "close" not in frame: raise ProviderError("The file needs a column named date and one named close. Open, high, low and volume are used when they are there.")
    texts = frame.pop(when).astype(str)
    # 2024-01-31 is clear. In 03/04/2024 the day comes first, unless that is impossible.
    iso = texts.str.match(r"\d{4}-\d\d").mean() > 0.9
    index = pd.to_datetime(texts, errors="coerce") if iso else pd.to_datetime(texts, errors="coerce", dayfirst=True, format="mixed")
    frame.index = pd.DatetimeIndex(index)
    if frame.index.tz is not None: frame.index = frame.index.tz_localize(None)
    frame = frame[frame.index.notna()]
    for column in ("open", "high", "low"):
        if column not in frame: frame[column] = frame["close"]
    if "volume" not in frame: frame["volume"] = 0.0
    frame = frame[["open", "high", "low", "close", "volume"]].apply(pd.to_numeric, errors="coerce")
    if len(frame) < 2: raise ProviderError("I found no usable rows in that file.")
    return frame


def guess_timeframe(index: pd.DatetimeIndex) -> str:
    step = pd.Series(index.sort_values()).diff().median().total_seconds() / 60
    return min(((1, "1m"), (5, "5m"), (15, "15m"), (30, "30m"), (60, "1h"), (1440, "1d"), (10080, "1wk"), (43200, "1mo")), key=lambda x: abs(x[0] - step) / x[0])[1]

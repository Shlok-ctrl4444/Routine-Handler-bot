"""Everything QUANT can work out, as one table of tools. The page's forms, the reader of plain requests and the model all use this same table, so a number is worked out in one way only."""
import inspect
import platform
import time
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from importlib.metadata import version

import numpy as np
import pandas as pd

from backend.skills.quant import backtest as bt
from backend.skills.quant import charts as ch
from backend.skills.quant import derivatives as dv
from backend.skills.quant import indicators as ind
from backend.skills.quant import knowledge, portfolio as pf, quality
from backend.skills.quant import statistics as st
from backend.skills.quant.formula import Formula, FormulaError
from backend.skills.quant.providers import PROVIDERS, TIMEFRAMES, ProviderError, exchange_of, from_csv, guess_timeframe, resolve
from backend.skills.quant.store import Store

PAST = "Past results say nothing certain about the future."
YEARS = {"1d": 252, "1wk": 52, "1mo": 12}
DEFAULT_YEARS = 5


class Problem(Exception):
    """Its text is shown to the user."""


@dataclass
class P:
    """One setting of a tool, for the form and for the model."""
    name: str
    kind: str  # dataset, datasets, text, long, formula, number, whole, choice, date, bool, params, strategy
    label: str
    default: object = None
    choices: tuple = ()
    help: str = ""
    must: bool = False


@dataclass
class Tool:
    do: str
    section: str
    title: str
    about: str
    params: list[P]
    run: object
    log: bool = True
    ask: bool = True  # whether the model may use it


TOOLS: dict[str, Tool] = {}


def tool(section: str, title: str, about: str, *params: P, **more):
    def add(f):
        TOOLS[f.__name__] = Tool(f.__name__, section, title, about, list(params), f, **more)
        return f
    return add


@dataclass
class R:
    """A result: what it says, what is drawn, what it rests on, and `facts`, the few numbers that the model may see."""
    title: str
    summary: str = ""
    basis: str = "observed"  # observed, simulated, estimated or hypothetical
    blocks: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    facts: dict = field(default_factory=dict)
    more: dict = field(default_factory=dict)

    def chart(self, figure: dict, name: str = ""): self.blocks.append({"kind": "chart", "figure": figure, "name": name or self.title}); return self
    def numbers(self, *items): self.blocks.append({"kind": "numbers", "items": [{"label": a, "value": tidy(v), "as": f} for a, v, f in items]}); return self
    def text(self, text: str): self.blocks.append({"kind": "text", "text": text}); return self

    def table(self, title: str, frame, formats: dict | None = None):
        frame = pd.DataFrame(frame)
        self.blocks.append({"kind": "table", "title": title, "columns": [{"name": str(c), "as": (formats or {}).get(c, "")} for c in frame.columns], "rows": [[tidy(v) for v in row] for row in frame.itertuples(index=False)]}); return self


def tidy(v):
    """A value that fits into JSON."""
    if v is None or isinstance(v, (bool, str)): return v
    if isinstance(v, (int, np.integer)): return int(v)
    if isinstance(v, (float, np.floating)): return float(f"{v:.8g}") if np.isfinite(v) else None
    if isinstance(v, pd.Timestamp): return str(v)[:10] if v == v.normalize() else str(v)[:16]
    if isinstance(v, dict): return {str(k): tidy(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)): return [tidy(x) for x in v]
    return str(v)


def pct(v, digits: int = 1) -> str: return "unknown" if v is None else f"{100 * v:.{digits}f}%"
def num(v, digits: int = 2) -> str: return "unknown" if v is None else f"{v:,.{digits}f}"
def small(p: float) -> str: return "below 0.001" if p < 0.001 else f"{p:.3f}"


DATA = P("dataset", "dataset", "Data", must=True, help="A symbol such as RELIANCE, or one of the saved datasets")
MANY = P("datasets", "datasets", "Instruments", must=True, help="Several symbols")
START, END = P("start", "date", "From"), P("end", "date", "To")


class Engine:
    def __init__(self, store: Store, say=lambda text: None, keys: dict | None = None, providers=None):
        self.store, self.say, self.keys, self.providers = store, say, keys or {}, providers or PROVIDERS
        self.now: dict = {"datasets": [], "strategy": None}  # what "it" means in a conversation
        self.used: dict[str, dict] = {}
        self.auto: list[str] = []
        self.warm: dict[tuple, pd.DataFrame] = {}

    # What the worker calls
    def work(self, do: str, args: dict, remember: bool = True) -> dict:
        if do not in TOOLS: raise Problem("QUANT has no such tool.")
        t, began = TOOLS[do], time.monotonic()
        args = self._check(t, args)
        self.used, self.auto = {}, []
        try:
            r: R = t.run(self, **args)
        except (FormulaError, ProviderError, st.NotEnough) as error:
            raise Problem(str(error)) from None
        data = [self._label(m) for m in self.used.values()]
        if remember and self.used and do != "correlations": self.now["datasets"] = list(self.used)
        out = {"do": do, "args": args, "title": r.title, "summary": r.summary, "basis": r.basis, "blocks": r.blocks, "notes": [*self.auto, *r.notes], "facts": tidy(r.facts), "data": data,
               "seconds": round(time.monotonic() - began, 2), **r.more}
        if t.log: out["experiment"] = self.store.log(r.title, do, args, out["facts"], {k: out[k] for k in ("title", "summary", "basis", "blocks", "notes", "data")}, data, versions())
        return out

    def _check(self, t: Tool, args: dict) -> dict:
        """Only known settings of the right kind get through, whoever sent them."""
        out, known = {}, {p.name: p for p in t.params}
        if odd := set(args) - set(known): raise Problem(f"{t.title} has no setting called {', '.join(sorted(odd))}.")
        for p in t.params:
            v = args.get(p.name)
            if v is None or v == "" or v == []: v = p.default
            if v is None and p.kind in ("dataset", "datasets") and self.now["datasets"]: v = self.now["datasets"][0] if p.kind == "dataset" else self.now["datasets"]
            if v is None and p.kind == "strategy": v = self.now["strategy"]
            if v is None:
                if p.must: raise Problem(f'{t.title} needs "{p.label}".')
                continue
            try:
                if p.kind in ("number", "whole"):
                    v = float(v)
                    if not np.isfinite(v) or p.kind == "whole" and v != int(v): raise ValueError
                    v = int(v) if p.kind == "whole" else v
                    if p.choices and not p.choices[0] <= v <= p.choices[1]: raise Problem(f"{p.label} has to be between {p.choices[0]:g} and {p.choices[1]:g}.")
                elif p.kind == "choice":
                    if v not in p.choices: raise Problem(f"{p.label} has to be one of: {', '.join(map(str, p.choices))}.")
                elif p.kind == "date": v = date.fromisoformat(str(v)[:10]).isoformat()
                elif p.kind == "bool": v = v if isinstance(v, bool) else str(v).lower() in ("true", "yes", "on", "1")
                elif p.kind == "datasets":
                    v = [str(x).strip() for x in (v.split(",") if isinstance(v, str) else v) if str(x).strip()]
                    if len(v) > 60: raise Problem("Please keep it to 60 instruments.")
                elif p.kind in ("params", "strategy"):
                    if not isinstance(v, dict): raise ValueError
                else: v = str(v)[:2_000_000 if p.kind == "long" else 2000]
            except (ValueError, TypeError): raise Problem(f'"{str(v)[:40]}" doesn\'t fit "{p.label}".') from None
            out[p.name] = v
        return out

    # Data
    @staticmethod
    def _label(m: dict) -> dict:
        return {k: m[k] for k in ("id", "symbol", "name", "exchange", "provider", "timeframe", "adjustment", "currency", "first", "last", "rows", "fetched", "version", "source")} | {"grade": m["quality"]["grade"], "problems": m["quality"]["notes"]}

    def find(self, text: str) -> dict:
        """The dataset with this id, or the best one for a symbol. When there is none, five years of daily prices are fetched, and the result says so."""
        if m := self.store.meta(text): return m
        symbol = resolve(text)
        fits = [m for m in self.store.all() if m["symbol"] == symbol]
        if fits: return min(fits, key=lambda m: (m["timeframe"] != "1d", not m["adjustment"].startswith("splits and"), -m["rows"]))
        m = self._fetch(symbol, "1d", date.today() - timedelta(days=int(365.25 * DEFAULT_YEARS)), date.today(), True, "yahoo")
        self.auto.append(f"There was no saved data for {symbol}, so I fetched {DEFAULT_YEARS} years of daily prices from Yahoo Finance.")
        return m

    def bars(self, text: str, start: str | None = None, end: str | None = None, least: int = 2) -> tuple[dict, pd.DataFrame]:
        m = self.find(text)
        key = (m["id"], m["version"])
        if key not in self.warm:
            if len(self.warm) > 60: self.warm.clear()
            self.warm[key] = self.store.read(m["id"])
        b = self.warm[key].loc[start:end]
        if len(b) < least: raise Problem(f"{m['symbol']} has only {len(b)} bars in that period. It has data from {m['first'][:10]} to {m['last'][:10]}.")
        self.used[m["id"]] = m
        return m, b

    def panel(self, names: list[str], start=None, end=None, least: int = 30, at_least: int = 2) -> tuple[list[dict], pd.DataFrame]:
        """Closing prices next to each other, on the dates that all of them have."""
        found = [self.bars(n, start, end) for n in dict.fromkeys(names)]
        if len({m["id"] for m, _ in found}) < at_least: raise Problem(f"This needs at least {at_least} different instruments.")
        if len({m["timeframe"] for m, _ in found}) > 1: raise Problem("These datasets have different timeframes. Choose ones with the same.")
        if len({m["adjustment"] for m, _ in found}) > 1: self.auto.append("Careful: these datasets are adjusted in different ways, so their returns aren't fully comparable.")
        if len({m["currency"] for m, _ in found}) > 1: self.auto.append("These are in different currencies. Each return is in its own, without the exchange rate.")
        closes = pd.DataFrame({m["symbol"]: b["close"] for m, b in found}).dropna()
        if len(closes) < least: raise Problem(f"They have only {len(closes)} dates in common.")
        return [m for m, _ in found], closes

    def year(self, m: dict, b: pd.DataFrame) -> float:
        """How many bars there are in a year."""
        return YEARS.get(m["timeframe"]) or 252 * float(b.groupby(b.index.normalize()).size().median())

    def _peers(self, m_exchange: str, adjustment: str, but: str) -> pd.DatetimeIndex | None:
        """The days on which at least two other datasets of the exchange have a price: what the exchange's calendar must have been."""
        others = [m for m in self.store.all() if m["exchange"] == m_exchange and m["timeframe"] == "1d" and m["id"] != but][:5]
        if len(others) < 2: return None
        count = pd.concat([pd.Series(1, self.store.read(m["id"]).index) for m in others], axis=1).sum(axis=1)
        return pd.DatetimeIndex(count.index[count >= 2])

    def _fetch(self, symbol: str, timeframe: str, start: date, end: date, adjusted: bool, provider: str) -> dict:
        p = self.providers.get(provider)
        if not p: raise Problem("I don't know that provider.")
        adjustment = p.adjustments[adjusted] or p.adjustments[False]
        id = f"{provider}:{symbol}:{timeframe}:{'total' if adjustment == 'splits and dividends' else 'price'}"
        old, had, note = self.store.meta(id), None, ""
        get = lambda a, b: p.bars(symbol, timeframe, a, b, adjusted, self.keys.get(provider, ""))
        self.say(f"Getting {symbol} from {p.name}")
        if old:
            had = self.store.read(id)
            asked_from = date.fromisoformat(min([h["asked"][:10] for h in self.store.history(id)] or [old["first"][:10]]))
            if start >= min(asked_from, had.index[0].date()):  # only the end is new
                overlap = had.index[-min(10, len(had))].date()
                if end <= had.index[-1].date() and timeframe in quality.DAILY: return old
                new = get(overlap, end)
                both = had.index.intersection(new.bars.index)
                same = len(both) and (np.abs(new.bars.loc[both, "close"] / had.loc[both, "close"] - 1) < 1e-4).all()
                if same:
                    joined = pd.concat([had[~had.index.isin(new.bars.index)], new.bars])
                else:
                    self.say(f"The past prices of {symbol} were adjusted again, so I am getting all of them")
                    new = get(min(start, had.index[0].date()), end); joined, note = new.bars, "All prices were replaced, because the provider had adjusted the old ones again, for example after a dividend."
            else: new = get(start, end); joined = new.bars; end = max(end, start)
        else: new = get(start, end); joined = new.bars
        if old and had is not None and joined is new.bars and not note:  # the period grew backwards; what is newer stays
            joined = pd.concat([had[had.index > new.bars.index[-1]], new.bars])
        good, cleaned = quality.clean(joined)
        if len(good) < 2: raise Problem(f"{p.name} sent no usable prices for {symbol}.")
        meta = {"id": id, "symbol": symbol, "name": new.name, "exchange": new.exchange, "provider": provider, "timeframe": timeframe, "adjustment": adjustment, "currency": new.currency, "timezone": new.timezone,
                "source": new.source, "quality": quality.report(good, cleaned, timeframe, self._peers(new.exchange, adjustment, id))}
        added = len(good) - (len(had) if had is not None else 0)
        return self.store.write(meta, good, f"{start} to {end}", len(new.bars), added, " ".join(x for x in (new.note, note) if x))

    def strategy(self, spec: dict) -> bt.Strategy:
        s = bt.Strategy.read(spec); self.now["strategy"] = s.spec()
        return s

    def many_bars(self, names: list[str]) -> tuple[list[dict], dict, float]:
        found = [self.bars(n, least=60) for n in dict.fromkeys(names)]
        if len({m["timeframe"] for m, _ in found}) > 1: raise Problem("These datasets have different timeframes. Choose ones with the same.")
        if len({m["currency"] for m, _ in found}) > 1: raise Problem("These are in different currencies, and one account can't hold both here. Choose ones in the same currency.")
        return [m for m, _ in found], {m["symbol"]: b for m, b in found}, self.year(*found[0])


def versions() -> dict:
    out = {"python": platform.python_version()}
    for name in ("numpy", "pandas", "scipy", "statsmodels", "arch", "duckdb", "yfinance"):
        try: out[name] = version(name)
        except Exception: pass
    return out


BARS = {"1d": "daily", "1wk": "weekly", "1mo": "monthly", "1h": "hourly"}


def daily(m: dict) -> bool: return m["timeframe"] == "1d"


def grouped(numbers: dict, *rows) -> list: return [(label, numbers.get(key), kind) for label, key, kind in rows]


# Market data ----------------------------------------------------------------------------------------------------------------

@tool("market", "Get prices", "Downloads historical prices and saves them. What is saved already is only brought up to date.",
      P("symbols", "datasets", "Symbols", must=True, help="RELIANCE, TCS.BO, AAPL, NIFTY"), P("years", "number", "Years back", 5, (0.01, 60)), P("start", "date", "Or from"), P("end", "date", "To"),
      P("timeframe", "choice", "Bars", "1d", TIMEFRAMES), P("adjusted", "bool", "Adjust for dividends", True), P("exchange", "choice", "Exchange", "auto", ("auto", "NSE", "BSE", "US")),
      P("provider", "choice", "Provider", "yahoo", tuple(PROVIDERS)), log=False)
def fetch(e: Engine, symbols, years, timeframe, adjusted, exchange, provider, start=None, end=None):
    stop = date.fromisoformat(end) if end else date.today()
    begin = date.fromisoformat(start) if start else stop - timedelta(days=int(365.25 * years))
    if begin >= stop: raise Problem("The first date has to be before the last one.")
    r, rows, failed = R("Prices saved"), [], []
    for text in symbols:
        try:
            old = e.store.meta(text)
            m = e._fetch(old["symbol"] if old else resolve(text, exchange), timeframe, begin, stop, adjusted, provider)
        except (Problem, ProviderError) as error: failed.append(f"{text}: {error}"); continue
        e.used[m["id"]] = m
        last = e.store.history(m["id"])[0]
        if last["note"]: r.notes.append(f"{m['symbol']}: {last['note']}")
        rows.append({"symbol": m["symbol"], "name": m["name"], "exchange": m["exchange"], "bars": m["rows"], "from": m["first"][:16], "to": m["last"][:16], "adjusted for": m["adjustment"], "quality": m["quality"]["grade"]})
    if not rows: raise Problem(" ".join(failed))
    r.title = f"Prices of {', '.join(x['symbol'] for x in rows[:4])}"
    r.summary = " ".join(f"{x['symbol']} ({x['name']}, {x['exchange']}): {x['bars']:,} bars from {x['from'][:10]} to {x['to'][:10]}, quality {x['quality']}." for x in rows[:6])
    r.notes += failed; r.facts = {"saved": rows, "failed": failed}
    if len(rows) == 1:
        m, b = e.bars(next(iter(e.used)))
        shown, note = ch.coarser(b)
        r.chart(ch.figure([ch.candles(shown, m["symbol"]), ch.volume(shown, 2)], [f"Price ({m['currency']})", "Volume"], [3, 1], daily=daily(m) and not note))
        if note: r.notes.append(note)
    return r.table("Datasets", rows)


@tool("market", "Import a CSV file", "Reads prices from a file of your own.", P("symbol", "text", "Name", must=True), P("csv", "long", "File", must=True), P("exchange", "choice", "Exchange", "NSE", ("NSE", "BSE", "US", "other")),
      P("adjustment", "choice", "The prices are adjusted for", "not stated", ("not stated", "nothing", "splits only", "splits and dividends")), P("currency", "text", "Currency", "INR"), P("source", "text", "Where it is from", "a file of yours"), log=False, ask=False)
def import_csv(e: Engine, symbol, csv, exchange, adjustment, currency, source):
    good, cleaned = quality.clean(from_csv(csv))
    if len(good) < 2: raise Problem("There are no usable prices in that file.")
    timeframe, name = guess_timeframe(good.index), " ".join(symbol.upper().split())[:30]
    id = f"csv:{name}:{timeframe}:{adjustment.replace(' ', '-')}"
    m = e.store.write({"id": id, "symbol": name, "name": name, "exchange": exchange, "provider": "csv", "timeframe": timeframe, "adjustment": adjustment, "currency": currency[:5].upper(), "timezone": "as in the file",
                       "source": f"CSV file: {source[:100]}", "quality": quality.report(good, cleaned, timeframe)}, good, "a file", cleaned["received"], len(good))
    e.used[id] = m
    return R(f"Imported {name}", f"{len(good):,} {BARS.get(timeframe, timeframe)} bars from {m['first'][:10]} to {m['last'][:10]}, quality {m['quality']['grade']}.", notes=m["quality"]["notes"], facts={"id": id, "bars": len(good)})


@tool("market", "Check the quality", "Says what is missing or odd in a dataset, and where it came from.", DATA, log=False)
def check_quality(e: Engine, dataset):
    m, b = e.bars(dataset); q = m["quality"]
    r = R(f"Quality of {m['symbol']}", f"The {BARS.get(m['timeframe'], m['timeframe'])} prices of {m['symbol']} from {m['provider']} are {q['grade']}. " + (" ".join(q["notes"]) or "I found nothing wrong."), facts={"grade": q["grade"], "notes": q["notes"], "gaps": q["gaps"][:10]})
    r.numbers(("Bars", m["rows"], "whole"), ("Gaps", q["gap_count"], "whole"), ("Repeated", q["duplicates"], "whole"), ("Left out", q["empty"] + q["impossible"], "whole"))
    if q["gaps"]: r.table("Gaps", [{"after": g["after"], "before": g["before"], "working days": g["working_days"]} for g in q["gaps"]])
    r.notes.append("Holidays that no other saved dataset shows can look like gaps, because there is no official calendar here.")
    return r.table("Downloads", [{"when (UTC)": h["at"][:16], "asked for": h["asked"], "received": h["received"], "new": h["added"], "note": h["note"]} for h in e.store.history(m["id"])])


# Data explorer ---------------------------------------------------------------------------------------------------------------

@tool("explorer", "Look at the bars", "Shows the prices themselves and a summary of the returns.", DATA, START, END, P("rows", "whole", "Rows", 60, (1, 1000)), log=False)
def show_data(e: Engine, dataset, rows, start=None, end=None):
    m, b = e.bars(dataset, start, end); r = R(f"{m['symbol']}, {BARS.get(m['timeframe'], m['timeframe'])} bars")
    change = b["close"].pct_change()
    r.summary = f"{len(b):,} bars. The close went from {num(b['close'].iloc[0])} to {num(b['close'].iloc[-1])} {m['currency']}, between {num(b['low'].min())} and {num(b['high'].max())}."
    r.facts = {"bars": len(b), "first_close": b["close"].iloc[0], "last_close": b["close"].iloc[-1], "low": b["low"].min(), "high": b["high"].max(), "change": b["close"].iloc[-1] / b["close"].iloc[0] - 1}
    r.numbers(("Last close", b["close"].iloc[-1], "number"), ("Change", b["close"].iloc[-1] / b["close"].iloc[0] - 1, "percent"), ("Best bar", change.max(), "percent"), ("Worst bar", change.min(), "percent"), ("Average volume", b["volume"].mean(), "whole"))
    t = b.tail(rows).iloc[::-1]
    return r.table(f"The last {len(t)} bars", t.assign(change=change).reset_index().rename(columns={"ts": "time"}), {"change": "percent", "volume": "whole"})


@tool("explorer", "Ask with SQL", "Runs one SELECT on a dataset's bars, which are in a table called bars (ts, open, high, low, close, volume). It can't change anything or reach other files.", DATA, P("sql", "long", "SQL", "SELECT year(ts) AS year, min(low) AS low, max(high) AS high, avg(volume) AS volume FROM bars GROUP BY 1 ORDER BY 1"), log=False)
def query(e: Engine, dataset, sql):
    import duckdb
    m, b = e.bars(dataset)
    db = duckdb.connect()
    try:
        db.execute("SET memory_limit='256MB'; SET threads=2")
        db.register("incoming", b.reset_index()); db.execute("CREATE TABLE bars AS SELECT * FROM incoming"); db.unregister("incoming")
        db.execute("SET enable_external_access=false; SET lock_configuration=true")
        kinds = db.extract_statements(sql)
        if len(kinds) != 1 or kinds[0].type.name != "SELECT": raise Problem("Only one SELECT is allowed here.")
        out = db.execute(sql).fetchmany(1000); names = [d[0] for d in db.description]
    except duckdb.Error as error: raise Problem(str(error).split("\n")[0][:300]) from None
    finally: db.close()
    return R(f"Query on {m['symbol']}", f"{len(out)} rows.", facts={"columns": names, "rows": [list(map(tidy, x)) for x in out[:20]]}).table("Result", pd.DataFrame(out, columns=names))


# Charts and indicators ---------------------------------------------------------------------------------------------------------

def read_indicators(e: Engine, items, b: pd.DataFrame, year: float) -> list[tuple]:
    """("rsi", {"n": 14}, frame) for "rsi 14", {"name": "rsi", "n": 14}, "macd(12,26,9)" or "ema20"."""
    import re
    out = []
    for item in items if isinstance(items, list) else str(items).replace(";", "\n").split("\n") if "(" in str(items) else str(items).split(","):
        if isinstance(item, dict): name, given = str(item.get("name", "")).lower(), {k: v for k, v in item.items() if k != "name"}
        else:
            found = re.match(r"\s*([a-z/]+)[\s(]*([\d.,\s]*)\)?\s*$", str(item).lower())
            if not found: raise Problem(f'I don\'t know the indicator "{item}".')
            name, given = found[1], [float(x) for x in re.findall(r"\d+(?:\.\d+)?", found[2])]
        name = {"bb": "bollinger", "boll": "bollinger", "stoch": "stochastic", "a/d": "ad", "vol": "volatility", "bands": "bollinger", "momentum": "roc"}.get(name, name)
        if name not in ind.CATALOG: raise Problem(f'I don\'t know the indicator "{name}". There are: {", ".join(ind.CATALOG)}.')
        usual = ind.CATALOG[name][2]
        if isinstance(given, list): given = dict(zip(usual, given))
        settings = {**usual, **given}
        if set(settings) != set(usual): raise Problem(f"{ind.CATALOG[name][0]} has these settings: {', '.join(usual) or 'none'}.")
        for k, v in settings.items():
            if not 0 <= float(v) <= 2000 or k != "width" and (float(v) != int(float(v)) or v < 1 and name != "vwap"): raise Problem(f"{v} doesn't fit {k} of {ind.CATALOG[name][0]}.")
            settings[k] = float(v) if k == "width" else int(float(v))
        out.append((name, settings, ind.compute(name, b, settings, year)))
    return out


def label(name: str, settings: dict) -> str:
    shown = [f"{v:g}" for k, v in settings.items() if v]
    return f"{name.upper() if len(name) < 5 else name.capitalize()}{' ' + ', '.join(shown) if shown else ''}"


@tool("charts", "Price chart", "Draws prices with indicators on them or below them.", DATA, P("indicators", "text", "Indicators", "", help="ema 20, ema 50, rsi 14, macd"), P("kind", "choice", "Kind", "candlestick", ("candlestick", "ohlc", "line", "area")),
      P("volume", "bool", "Volume", True), P("log_scale", "bool", "Logarithmic", False), START, END, log=False)
def chart(e: Engine, dataset, kind, volume, log_scale, indicators="", start=None, end=None):
    m, b = e.bars(dataset); year = e.year(m, b)
    # Worked out on everything first, so that the beginning of what is shown isn't empty.
    found = read_indicators(e, indicators, b, year) if indicators else []
    part = b.loc[start:end]
    if len(part) < 2: raise Problem("There are no bars in that period.")
    shown, note = ch.coarser(part)
    r = R(f"{m['symbol']}" + (f" with {', '.join(label(n, s) for n, s, _ in found)}" if found else ""))
    traces = [ch.candles(shown, m["symbol"], kind)] if kind in ("candlestick", "ohlc") else [ch.line(part["close"], m["symbol"], 0, fill=kind == "area")]
    titles, heights, shapes, color, latest = [f"Price ({m['currency']})"], [3.2], [], 0 if kind in ("candlestick", "ohlc") else 1, {}
    if volume and part["volume"].any(): titles.append("Volume"); heights.append(0.8); traces.append(ch.volume(shown, 2))
    for name, settings, values in found:
        text, own = label(name, settings), ind.CATALOG[name][1] == "own"
        lines = values if isinstance(values, pd.DataFrame) else values.to_frame(text)
        row = 1
        if own: titles.append(text); heights.append(1.0); row = len(titles); shapes += [ch.level(v, row) for v in ind.LEVELS.get(name, ())]
        for i, column in enumerate(lines):
            x = lines[column].loc[part.index[0]:part.index[-1]]
            title = text if column == text else f"{text} {column.replace('_', ' ')}"
            if column == "histogram": traces.append({**ch.bars(ch.thin(x).index, ch.thin(x), title, ch.SOFT + "90", row), "showlegend": False}); continue
            if name == "regression" and column != "line": continue
            band = name in ("bollinger", "donchian") and column != "middle"
            traces.append(ch.line(x, title, (i + 2 if own else color), row, "dot" if band else None, width=1.6, legend=not band and (not own or len(lines.columns) > 1)))
            if not own and not (name in ("bollinger", "donchian")): color += 1
        if name in ("bollinger", "donchian"):
            for t in traces[-3:]: t["line"]["color"] = ch.COLORS[color % 6]
            color += 1
        latest[text] = {c: lines[c].iloc[-1] for c in lines} if len(lines.columns) > 1 else lines.iloc[-1, 0]
        if lines.loc[part.index[0]:part.index[-1]].isna().all().all(): r.notes.append(f"{text} needs more bars than there are.")
    r.chart(ch.figure(traces, titles, heights, shapes=shapes, daily=daily(m) and not note, logs=log_scale))
    if note: r.notes.append(note)
    if m["quality"]["no_volume"] and any(n in ind.ON_BARS and n not in ("atr", "adx", "donchian", "ichimoku", "stochastic") for n, _, _ in found): r.notes.append("This dataset has no real volume, so volume indicators mean nothing here.")
    if latest:
        items = [(k if not isinstance(v, dict) else f"{k} {c.replace('_', ' ')}", x, "number") for k, v in latest.items() for c, x in (v.items() if isinstance(v, dict) else [("", v)])]
        r.numbers(("Close", b["close"].iloc[-1], "number"), *items[:11])
    r.summary = f"{len(part):,} {BARS.get(m['timeframe'], m['timeframe'])} bars of {m['symbol']} from {str(part.index[0])[:10]} to {str(part.index[-1])[:10]}, adjusted for {m['adjustment']}." + ("".join(f" {k} is {num(v)}." for k, v in latest.items() if not isinstance(v, dict)) if latest else "")
    r.facts = {"symbol": m["symbol"], "last_close": b["close"].iloc[-1], "last_date": b.index[-1], "latest": latest}
    return r


@tool("indicators", "Your own indicator", "Works out a formula of yours, such as (close - sma(50)) / atr(14).", DATA, P("formula", "formula", "Formula", must=True, help="(close - sma(50)) / atr(14)"), P("over_price", "bool", "Draw it on the price", False), START, END)
def custom_indicator(e: Engine, dataset, formula, over_price, start=None, end=None):
    m, b = e.bars(dataset); f = Formula(formula); x = f(b, year=e.year(m, b)).astype(float); part, x = b.loc[start:end], x.loc[start:end]
    shown, note = ch.coarser(part)
    traces = [ch.candles(shown, m["symbol"]), ch.line(x, f.text, 0, 1 if over_price else 2)]
    r = R(f"{f.text} on {m['symbol']}", f"Its last value is {num(x.iloc[-1], 4)}. {int(x.isna().sum())} bars at the beginning have none, because it needs earlier ones.", facts={"latest": x.iloc[-1], "mean": x.mean(), "min": x.min(), "max": x.max()})
    return r.chart(ch.figure(traces, [f"Price ({m['currency']})"] + ([] if over_price else ["Formula"]), None if over_price else [2, 1.2], daily=daily(m) and not note)).numbers(("Last", x.iloc[-1], "number"), ("Average", x.mean(), "number"), ("Lowest", x.min(), "number"), ("Highest", x.max(), "number"))


@tool("indicators", "Indicator values", "The numbers of one or more indicators for the last bars.", DATA, P("indicators", "text", "Indicators", "rsi 14, ema 20, ema 50, macd"), P("rows", "whole", "Rows", 30, (1, 500)), log=False)
def indicator_table(e: Engine, dataset, indicators, rows):
    m, b = e.bars(dataset); t = pd.DataFrame({"close": b["close"]})
    for name, settings, v in read_indicators(e, indicators, b, e.year(m, b)):
        if isinstance(v, pd.DataFrame):
            for c in v: t[f"{label(name, settings)} {c.replace('_', ' ')}"] = v[c]
        else: t[label(name, settings)] = v
    return R(f"Indicators of {m['symbol']}", f"At the close of {str(b.index[-1])[:10]}.", facts={"latest": t.iloc[-1].to_dict()}).table(f"The last {min(rows, len(t))} bars", t.tail(rows).iloc[::-1].reset_index().rename(columns={"ts": "time"}))


@tool("charts", "Compare instruments", "Draws several prices from the same starting value of 100.", MANY, START, END, log=False)
def compare(e: Engine, datasets, start=None, end=None):
    ms, c = e.panel(datasets, start, end)
    if len(c.columns) > 6: raise Problem("Please compare six at most, so that the lines can be told apart.")
    growth = 100 * c / c.iloc[0]; total = growth.iloc[-1] / 100 - 1
    r = R(f"{', '.join(c)} compared", f"From {str(c.index[0])[:10]} to {str(c.index[-1])[:10]}: " + ", ".join(f"{k} {pct(v)}" for k, v in total.sort_values(ascending=False).items()) + ".", facts={"total_return": total.to_dict()})
    return r.chart(ch.figure([ch.line(growth[k], k, i) for i, k in enumerate(growth)], "Start = 100", daily=daily(ms[0])))


@tool("charts", "Monthly returns", "A map of every month's return.", DATA, log=False)
def monthly_returns(e: Engine, dataset):
    m, b = e.bars(dataset); month = b["close"].resample("ME").last(); x = month.pct_change()
    x.iloc[0] = month.iloc[0] / b["open"].iloc[0] - 1
    t = pd.DataFrame({"y": x.index.year, "m": x.index.month, "v": x.to_numpy()}).pivot(index="y", columns="m", values="v").reindex(columns=range(1, 13))
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    r = R(f"Monthly returns of {m['symbol']}", f"{pct((x > 0).mean(), 0)} of {len(x)} months were up. The best was {pct(x.max())} and the worst {pct(x.min())}. The first and last months may not be whole.", facts={"best": x.max(), "worst": x.min(), "share_up": (x > 0).mean()})
    f = ch.figure([ch.heat(t, names, t.index, text=".1%")], "", dates=False); f["layout"]["yaxis"].update({"type": "category", "autorange": "reversed"}); f["layout"]["height"] = max(260, 34 * len(t) + 90)
    return r.chart(f)


# Statistics --------------------------------------------------------------------------------------------------------------------

@tool("statistics", "Realised volatility", "How much the price moved in the last bars, as a yearly figure.", DATA, P("window", "whole", "Bars", 20, (2, 1000)), P("years", "number", "Years to show", None, (0.05, 60)), START, END)
def realised_volatility(e: Engine, dataset, window, years=None, start=None, end=None):
    m, b = e.bars(dataset); year = e.year(m, b)
    v = ind.volatility(b["close"], window, year)
    if years: start = str((b.index[-1] - pd.Timedelta(days=int(365.25 * years))).date())
    v = v.loc[start:end].dropna()
    if len(v) < 2: raise Problem("There are too few bars for that window.")
    rank = float((v <= v.iloc[-1]).mean())
    r = R(f"{window}-bar realised volatility of {m['symbol']}", f"It is {pct(v.iloc[-1])} a year on {str(v.index[-1])[:10]}, higher than on {pct(rank, 0)} of the days from {str(v.index[0])[:10]}. Its average is {pct(v.mean())}.",
          facts={"latest": v.iloc[-1], "mean": v.mean(), "min": v.min(), "max": v.max(), "share_of_days_below": rank})
    r.numbers(("Now", v.iloc[-1], "percent"), ("Average", v.mean(), "percent"), ("Lowest", v.min(), "percent"), ("Highest", v.max(), "percent"))
    r.notes.append(f"The standard deviation of log returns over {window} bars, times the square root of {year:g} bars in a year.")
    return r.chart(ch.figure([ch.line(v, f"{window}-bar volatility", 0, fill=True)], "A year", shapes=[ch.level(float(v.mean()))], formats=[".0%"], daily=daily(m)))


@tool("statistics", "Distribution of returns", "Shape, extremes and tails of the returns.", DATA, START, END)
def distribution(e: Engine, dataset, start=None, end=None):
    m, b = e.bars(dataset, start, end, 31); x = b["close"].pct_change().dropna(); d = st.distribution(x)
    grid = np.linspace(x.min(), x.max(), 200); width = (x.max() - x.min()) / 60
    bell = np.exp(-((grid - d["mean"]) / d["std"]) ** 2 / 2) / d["std"] / np.sqrt(2 * np.pi) * width * len(x)
    tails = "The tails are much fatter than a bell curve's, so large moves come more often than it says." if d["excess_kurtosis"] > 1 else "The tails are close to a bell curve's."
    r = R(f"Returns of {m['symbol']}", f"{d['observations']:,} returns with an average of {pct(d['mean'], 3)} and a standard deviation of {pct(d['std'], 2)}. {tails}", facts=d)
    r.chart(ch.figure([{**ch.histogram(x, "Returns"), "showlegend": True}, {"type": "scatter", "mode": "lines", "x": ch.plain(grid), "y": ch.plain(bell), "name": "A bell curve with the same spread", "line": {"color": ch.COLORS[1], "width": 2}}], "Bars", x_title="Return", dates=False) | {})
    r.blocks[-1]["figure"]["layout"]["xaxis"]["tickformat"] = ".1%"
    r.numbers(("Average", d["mean"], "percent"), ("Std. deviation", d["std"], "percent"), ("Skew", d["skew"], "number"), ("Excess kurtosis", d["excess_kurtosis"], "number"), ("Worst", d["worst"], "percent"), ("Best", d["best"], "percent"), ("Worst 1%", d["p1"], "percent"), ("Jarque-Bera p", d["jarque_bera_p"], "p"))
    names = "Mon Tue Wed Thu Fri".split()
    if daily(m):
        f = ch.figure(ch.box({n: x[x.index.day_of_week == i].to_numpy() for i, n in enumerate(names)}), "Return", dates=False, formats=[".1%"]); r.chart(f, "By weekday")
    return r


@tool("statistics", "Stationarity (ADF and KPSS)", "Whether the price and its returns keep a steady mean.", DATA, P("formula", "formula", "Of a formula instead", "", help="close - sma(50)"), START, END)
def stationarity(e: Engine, dataset, formula="", start=None, end=None):
    m, b = e.bars(dataset, start, end, 50)
    tests = {formula: Formula(formula)(b).astype(float).dropna()} if formula else {"log price": np.log(b["close"]), "log returns": np.log(b["close"]).diff().dropna()}
    rows, said, facts = [], [], {}
    for name, x in tests.items():
        a, k = st.adf(x), st.kpss_test(x)
        verdict = "stationary" if a["p"] < 0.05 and k["p"] > 0.05 else "not stationary" if a["p"] >= 0.05 and k["p"] <= 0.05 else "unclear"
        rows.append({"series": name, "ADF statistic": a["statistic"], "ADF p": a["p"], "lags": a["lags"], "KPSS statistic": k["statistic"], "KPSS p (0.01 to 0.1)": k["p"], "both together": verdict})
        said.append(f"The {name} {'look' if name.endswith('s') else 'looks'} {verdict}" if verdict != "unclear" else f"For the {name} the two tests disagree"); facts[name] = {"adf_p": a["p"], "kpss_p": k["p"], "verdict": verdict}
    r = R(f"Stationarity of {m['symbol']}", ". ".join(said) + ".", facts=facts)
    r.notes.append("ADF's null hypothesis is a unit root, and KPSS's is that there is none. ADF chooses its lags by AIC.")
    return r.table("Tests", rows, {"ADF p": "p", "KPSS p (0.01 to 0.1)": "p"})


@tool("statistics", "Cointegration", "Whether two prices move together in the long run: Engle-Granger both ways, Johansen, hedge ratio and half-life.", MANY, START, END)
def cointegration(e: Engine, datasets, start=None, end=None):
    ms, c = e.panel(datasets, start, end, 100)
    if len(c.columns) != 2: raise Problem("Choose exactly two instruments.")
    a, b = c.columns; d = st.cointegration(c[a], c[b]); y, x = (a, b) if d["best"] == "a_on_b" else (b, a); w = d["ways"][d["best"]]
    strong, some = d["p"] < 0.05 and d["johansen"]["cointegrated"], d["p_best"] < 0.05 or d["johansen"]["cointegrated"]
    steady = all(p < 0.1 for p in d["p_halves"])
    verdict = "All tests find a cointegrated relationship over this period" if strong else "The tests disagree, so there is no reliable evidence of cointegration" if some else "I find no evidence of cointegration in this period"
    r = R(f"Cointegration of {a} and {b}", f"{verdict}. The Engle-Granger p-values are {small(d['ways']['a_on_b']['p'])} and {small(d['ways']['b_on_a']['p'])}, one for each direction, and Johansen's trace statistic is {num(d['johansen']['trace'])} against a 95% critical value of {num(d['johansen']['critical_95'])}. "
          + (("It also shows in both halves of the period." if steady else "It doesn't show in both halves of the period, so it isn't stable.") if some else ""),
          facts={"verdict": verdict, "p_a_on_b": d["ways"]["a_on_b"]["p"], "p_b_on_a": d["ways"]["b_on_a"]["p"], "johansen": d["johansen"], "hedge_ratio": w["hedge_ratio"], "dependent": y, "half_life_bars": d["half_life"], "p_in_each_half": d["p_halves"], "last_z": d["z"].iloc[-1], "return_correlation": d["return_correlation"], "observations": d["observations"]})
    r.numbers(("p, both ways at worst", d["p"], "p"), ("Hedge ratio", w["hedge_ratio"], "number"), ("Half-life in bars", d["half_life"], "number"), ("Spread now, in std. deviations", d["z"].iloc[-1], "number"), ("Correlation of returns", d["return_correlation"], "number"))
    growth = 100 * c / c.iloc[0]
    r.chart(ch.figure([ch.line(growth[a], a, 0), ch.line(growth[b], b, 1), ch.line(d["z"], "Spread", 2, 2, legend=False)], ["Start = 100", "Spread, std. dev."], [2, 1.3], shapes=[ch.level(v, 2) for v in (-2, 0, 2)], daily=daily(ms[0])))
    r.notes += [f"The spread is log({y}) - {w['hedge_ratio']:.3f} x log({x}), fitted on the whole period. A trading test must not use it, because that ratio wasn't known at the time. The pairs backtest fits it again as it goes.",
                "Testing many pairs finds some like this by luck."]
    return r


@tool("statistics", "Autocorrelation", "Whether returns, or their size, follow from the ones before.", DATA, P("of", "choice", "Of", "returns", ("returns", "squared returns", "price")), P("lags", "whole", "Lags", 30, (5, 200)), START, END)
def autocorrelation(e: Engine, dataset, of, lags, start=None, end=None):
    m, b = e.bars(dataset, start, end, 60); r0 = np.log(b["close"]).diff().dropna()
    d = st.acf({"returns": r0, "squared returns": r0 ** 2, "price": b["close"]}[of], lags)
    out = [i for i, v in zip(d["lags"], d["acf"]) if abs(v) > d["band"]]
    r = R(f"Autocorrelation of {m['symbol']}'s {of}", f"{len(out)} of {len(d['lags'])} lags are outside the 95% band, where about {0.05 * len(d['lags']):.0f} would be by luck. The Ljung-Box test over the first 10 has a p-value {'' if d['ljung_box_p'] < 0.001 else 'of '}{small(d['ljung_box_p'])}.", facts={"first": d["acf"][0], "outside": out, "ljung_box_p": d["ljung_box_p"]})
    f = ch.figure([ch.bars(d["lags"], d["acf"], "ACF", 0), ch.bars(d["lags"], d["pacf"], "PACF", 1, 2)], ["ACF", "PACF"], x_title="Bars back", dates=False, shapes=[ch.level(s * d["band"], k) for s in (-1, 1) for k in (1, 2)])
    return r.chart(f)


@tool("statistics", "ARIMA forecast", "Fits an ARIMA model, tests it on the last fifth, and shows its forecast with a 95% band.", DATA, P("p", "whole", "p", None, (0, 5)), P("d", "whole", "d", None, (0, 2)), P("q", "whole", "q", None, (0, 5)), P("ahead", "whole", "Bars ahead", 20, (1, 250)))
def arima(e: Engine, dataset, ahead, p=None, d=None, q=None):
    m, b = e.bars(dataset, least=120); e.say("Fitting ARIMA models")
    x = b["close"].tail(1500); order = (p or 0, 1 if d is None else d, q or 0) if any(v is not None for v in (p, d, q)) else None
    f = st.arima(x, order, ahead); better = 1 - f["rmse"] / f["rmse_random_walk"]
    ahead_at = pd.date_range(b.index[-1], periods=ahead + 1, freq={"1wk": "W", "1mo": "ME"}.get(m["timeframe"], "B"))[1:] if m["timeframe"] in quality.DAILY else [b.index[-1] + (i + 1) * (b.index[-1] - b.index[-2]) for i in range(ahead)]
    s = lambda v: pd.Series(v, pd.DatetimeIndex(ahead_at))
    r = R(f"ARIMA{f['order']} on {m['symbol']}", (f"On the last {f['test_bars']} bars, which it wasn't fitted to, its error was {abs(better) * 100:.2f}% {'smaller' if better > 0 else 'larger'} than when expecting no change apart from the average drift. " + ("That is too little to be useful." if better < 0.02 else "That is a small edge that needs more checking.")),
          "estimated", facts={"order": f["order"], "error_vs_random_walk": -better, "forecast_end": f["forecast"][-1], "band_end": [f["low"][-1], f["high"][-1]]})
    band = [{**ch.line(s(f["high"]), "95% band", 1, width=0, legend=False)}, {**ch.line(s(f["low"]), "95% band", 1, width=0), "fill": "tonexty", "fillcolor": ch.COLORS[1] + "30"}]
    r.chart(ch.figure([ch.line(x.tail(250), m["symbol"], 0), *band, ch.line(s(f["forecast"]), "Forecast", 1, dash="dash")], f"Price ({m['currency']})", daily=daily(m), basis="Forecast from a model"))
    r.notes.append(f"{'The order was chosen by AIC from ' + str(f['tried']) + ' models on the first 80%. ' if not order else ''}Up to 1,500 of the newest bars are used, on log prices.")
    return r.table("Parameters", [{"parameter": {"x1": "drift", "const": "mean", "sigma2": "variance of the errors"}.get(k, k), "value": v} for k, v in f["parameters"].items()])


@tool("statistics", "GARCH volatility", "Fits a model of how calm and wild periods cluster, and forecasts volatility.", DATA, P("kind", "choice", "Model", "GARCH", ("GARCH", "GJR", "EGARCH")), P("errors", "choice", "Errors", "t", ("t", "normal", "skewt")), P("ahead", "whole", "Bars ahead", 20, (1, 250)), START, END)
def garch(e: Engine, dataset, kind, errors, ahead, start=None, end=None):
    m, b = e.bars(dataset, start, end, 251); year = e.year(m, b); d = st.garch(b["close"], year, ahead, kind, errors)
    r = R(f"{kind}(1,1) on {m['symbol']}", f"The model puts volatility at {pct(d['now'])} a year now and {pct(d['forecast'][-1])} for the bar {ahead} ahead." + (f" Its long-run level is {pct(d['long_run'])}." if d["long_run"] else " It has no stable long-run level.") + f" Persistence is {num(d['persistence'], 3)}." + ("" if d["converged"] else " The fit did not converge, so don't rely on it."),
          "estimated", facts={k: d[k] for k in ("now", "long_run", "persistence", "parameters", "converged")} | {"forecast_end": d["forecast"][-1]})
    real = ind.volatility(b["close"], 20, year)
    r.chart(ch.figure([ch.line(real, "20-bar realised", ch.SOFT, width=1.2), ch.line(d["volatility"], f"{kind}", 0)], "A year", formats=[".0%"], daily=daily(m)))
    r.numbers(("Now", d["now"], "percent"), (f"In {ahead} bars", d["forecast"][-1], "percent"), ("Long run", d["long_run"], "percent"), ("Persistence", d["persistence"], "number"))
    return r.table("Parameters", [{"parameter": k, "value": v, "p": d["p_values"][k]} for k, v in d["parameters"].items()], {"p": "p"})


@tool("statistics", "Market regimes", "Splits the history into calm and wild states with a Markov-switching model.", DATA, P("count", "whole", "States", 2, (2, 3)), START, END)
def regimes(e: Engine, dataset, count, start=None, end=None):
    m, b = e.bars(dataset, start, end, 251); e.say("Fitting the regimes"); year = e.year(m, b); d = st.regimes(b["close"], count)
    names = ["Calm", "Wild"] if count == 2 else ["Calm", "Middle", "Wild"]; p = d["now"].iloc[-1]
    r = R(f"Regimes of {m['symbol']}", f"The model gives a {pct(p.max(), 0)} chance that it is in the {names[int(np.argmax(p.to_numpy()))].lower()} state now." + ("" if d["converged"] else " The fit did not converge, so don't rely on it."), "estimated", facts={"now": dict(zip(names, p.tolist())), "regimes": d["regimes"], "converged": d["converged"]})
    r.chart(ch.figure([ch.line(b["close"], m["symbol"], 0), ch.line(d["now"].iloc[:, -1], f"Chance of the {names[-1].lower()} state", 1, 2, fill=True)], [f"Price ({m['currency']})", "Chance"], [2, 1.1], daily=daily(m), formats=[None, ".0%"]))
    r.notes.append("The chance at each date uses only prices up to that date, but the model itself was fitted on all of them.")
    return r.table("States", [{"state": n, "average a year": x["mean"] * year, "volatility a year": x["std"] * np.sqrt(year), "share of the time": x["share"], "lasts, in bars": x["lasts"]} for n, x in zip(names, d["regimes"])], {"average a year": "percent", "volatility a year": "percent", "share of the time": "percent"})


@tool("statistics", "Structural breaks", "Dates on which the size of the moves changed for good.", DATA, START, END)
def structural_breaks(e: Engine, dataset, start=None, end=None):
    m, b = e.bars(dataset, start, end, 201); year = e.year(m, b); d = st.breaks(b["close"])
    r = R(f"Breaks in {m['symbol']}'s volatility", f"I find {len(d['breaks'])} breaks at the 5% level" + (": " + ", ".join(x["date"] for x in d["breaks"]) if d["breaks"] else "") + ".", facts={"breaks": d["breaks"], "periods": d["periods"]})
    marks = [{"type": "line", "x0": x["date"], "x1": x["date"], "yref": "paper", "y0": 0, "y1": 1, "line": {"color": ch.COLORS[1], "width": 1.5, "dash": "dash"}} for x in d["breaks"]]
    r.chart(ch.figure([ch.line(np.log(b["close"]).diff().dropna(), "Return", 0, width=1)], "Return", formats=[".0%"], shapes=marks, daily=daily(m)))
    r.notes.append("Andrews' sup-F test for a change in the average log of squared returns, with errors that allow for clusters, repeated inside each part.")
    return r.table("Periods", [{"from": x["from"], "to": x["to"], "volatility a year": x["std"] * np.sqrt(year), "average a year": x["mean"] * year} for x in d["periods"]], {"volatility a year": "percent", "average a year": "percent"})


@tool("statistics", "Correlations", "How closely the returns of several instruments move together.", MANY, START, END)
def correlations(e: Engine, datasets, start=None, end=None):
    ms, c = e.panel(datasets, start, end); x = c.pct_change().dropna().corr(); pairs = x.where(np.triu(np.ones(x.shape, bool), 1)).stack()
    r = R("Correlation of returns", f"The closest are {' and '.join(pairs.idxmax())} with {num(pairs.max())}, and the least close {' and '.join(pairs.idxmin())} with {num(pairs.min())}, over {len(c) - 1:,} returns.", facts={"matrix": x.round(3).to_dict()} if len(x) <= 12 else {"highest": [pairs.idxmax(), pairs.max()], "lowest": [pairs.idxmin(), pairs.min()]})
    f = ch.figure([ch.heat(x, x.columns, x.index, limit=1.0)], "", dates=False); f["layout"]["yaxis"]["autorange"] = "reversed"; f["layout"]["height"] = max(320, 40 * len(x) + 120)
    return r.chart(f)


@tool("statistics", "Rolling correlation and beta", "How the relationship of two instruments changed over time.", MANY, P("window", "whole", "Bars", 60, (10, 1000)), START, END)
def rolling_relation(e: Engine, datasets, window, start=None, end=None):
    ms, c = e.panel(datasets, start, end, window + 5)
    if len(c.columns) != 2: raise Problem("Choose exactly two instruments.")
    a, b = c.columns; x = c.pct_change(); corr = x[a].rolling(window).corr(x[b]); beta = x[a].rolling(window).cov(x[b]) / x[b].rolling(window).var()
    r = R(f"{a} against {b}", f"Over the last {window} bars the correlation is {num(corr.iloc[-1])} and the beta of {a} to {b} is {num(beta.iloc[-1])}.", facts={"correlation": corr.iloc[-1], "beta": beta.iloc[-1], "correlation_mean": corr.mean(), "beta_mean": beta.mean()})
    return r.chart(ch.figure([ch.line(corr, "Correlation", 0, legend=False), ch.line(beta, "Beta", 1, 2, legend=False)], ["Correlation", "Beta"], shapes=[ch.level(0), ch.level(1, 2)], daily=daily(ms[0])))


@tool("statistics", "Regression", "Explains the returns of the first instrument by those of the others.", MANY, START, END)
def regression(e: Engine, datasets, start=None, end=None):
    ms, c = e.panel(datasets, start, end, 40); x = c.pct_change().dropna(); y = x.columns[0]; d = st.regress(x[y], x.iloc[:, 1:]); year = YEARS.get(ms[0]["timeframe"], 252)
    r = R(f"{y} explained by {', '.join(x.columns[1:])}", f"{pct(d['r2'], 0)} of its movement is explained. " + " ".join(f"Beta to {k}: {num(d['parameters'][k])}." for k in x.columns[1:]) + f" Alpha is {pct(d['parameters']['const'] * year)} a year with a p-value {'' if d['p_values']['const'] < 0.001 else 'of '}{small(d['p_values']['const'])}.", facts={k: d[k] for k in ("parameters", "p_values", "r2", "observations")})
    if len(x.columns) == 2:
        o = x.columns[1]; edge = np.array([x[o].min(), x[o].max()])
        f = ch.figure([ch.dots(x[o].tail(3000), x[y].tail(3000), "One bar", 0, size=6), {"type": "scatter", "mode": "lines", "x": ch.plain(edge), "y": ch.plain(d["parameters"]["const"] + d["parameters"][o] * edge), "name": "Fitted line", "line": {"color": ch.COLORS[1], "width": 2}}], y, x_title=o, dates=False, formats=[".1%"]); f["layout"]["xaxis"]["tickformat"] = ".1%"
        r.chart(f)
    r.notes.append(f"Least squares with Newey-West errors over {d['lags']} lags.")
    return r.table("Coefficients", [{"of": "alpha, per bar" if k == "const" else k, "value": v, "t": d["t"][k], "p": d["p_values"][k]} for k, v in d["parameters"].items()], {"p": "p"})


@tool("statistics", "Liquidity estimates", "Estimates of the spread and of price impact from ordinary bars. The order book itself isn't in this data.", DATA, START, END)
def liquidity(e: Engine, dataset, start=None, end=None):
    m, b = e.bars(dataset, start, end, 70); d = st.microstructure(b)
    if m["quality"]["no_volume"]: raise Problem("This dataset has no volume, so liquidity can't be estimated.")
    last = {k: v.dropna().iloc[-1] if v.notna().any() else None for k, v in d.items()}
    r = R(f"Liquidity of {m['symbol']}", f"Corwin and Schultz's method puts the spread at about {pct(last['corwin_schultz'], 2)} of the price now. These are rough estimates from highs, lows and closes. Real spreads and depth need quote data, which isn't available here.", "estimated", facts=last)
    return r.chart(ch.figure([ch.line(d["corwin_schultz"], "Corwin-Schultz", 0), ch.line(d["roll"], "Roll", 1), ch.line(d["amihud"], "Amihud", 2, 2, legend=False)], ["Spread", f"Move per 10m {m['currency']}"], [1.4, 1], formats=[".2%", ".2%"], daily=daily(m)))


# Alpha research -----------------------------------------------------------------------------------------------------------------

@tool("alpha", "Test a signal", "Whether a formula says something about later returns. With five or more instruments they are compared with each other, otherwise each with its own past.", MANY, P("formula", "formula", "Signal", "rvol(20) * sign(returns(1))", must=True, help="-returns(5)"), P("horizon", "whole", "Bars held", 5, (1, 250)), P("buckets", "whole", "Groups", 5, (2, 10)), START, END)
def test_signal(e: Engine, datasets, formula, horizon, buckets, start=None, end=None):
    found = [e.bars(n, least=80) for n in dict.fromkeys(datasets)]; f = Formula(formula)
    if len({m["timeframe"] for m, _ in found}) > 1: raise Problem("These datasets have different timeframes. Choose ones with the same.")
    table = lambda g: pd.DataFrame({m["symbol"]: g(m, b) for m, b in found})
    signal, close, open_ = table(lambda m, b: f(b, year=e.year(m, b)).astype(float)).loc[start:end], table(lambda m, b: b["close"]), table(lambda m, b: b["open"])
    close, open_ = close.loc[signal.index[0]:], open_.loc[signal.index[0]:]
    cut = signal.index[int(len(signal) * 0.7)]
    all_ = st.forward_test(signal, close, horizon, buckets, open_)
    parts = {}
    for name, where in (("first 70%", signal.index < cut), ("last 30%", signal.index >= cut)):
        try: parts[name] = st.forward_test(signal[where], close[where], horizon, buckets, open_[where])
        except st.NotEnough: pass
    fades = {}
    for h in sorted({1, 2, 5, 10, 20, horizon}):
        try: fades[h] = st.forward_test(signal, close, h, buckets, open_)["ic"]
        except st.NotEnough: pass
    late = parts.get("last 30%"); holds = late and late["ic"] * all_["ic"] > 0
    verdict = "It isn't different from chance" if all_["p"] > 0.05 else "It is different from chance over the whole period" + (", and points the same way in the last 30%" if holds else ", but not in the last 30%, which is a bad sign")
    r = R(f"Signal: {f.text}", f"{verdict}. The information coefficient is {num(all_['ic'], 3)} with a p-value {'' if all_['p'] < 0.001 else 'of '}{small(all_['p'])}, from {all_['independent']:,} {'dates' if all_['across'] else 'returns'} that don't overlap.", "hypothetical",
          facts={"ic": all_["ic"], "p": all_["p"], "independent": all_["independent"], "bucket_returns": all_["buckets"], "ic_by_horizon": fades, "parts": {k: {"ic": v["ic"], "p": v["p"]} for k, v in parts.items()}, "verdict": verdict})
    r.chart(ch.figure([ch.bars([f"{i + 1}" for i in range(len(all_["buckets"]))], all_["buckets"], "Average return", 0, showlegend=False)], f"Return over {horizon} bars", x_title="Groups by signal, lowest to highest", dates=False, formats=[".2%"]), "Later return by group")
    r.chart(ch.figure([ch.bars([str(h) for h in fades], list(fades.values()), "IC", 0, showlegend=False)], "Information coefficient", x_title="Bars held", dates=False), "How it fades")
    r.table("Parts of the period", [{"part": k, "information coefficient": v["ic"], "t": v["t"], "p": v["p"]} for k, v in {"all": all_, **parts}.items()], {"p": "p"})
    r.notes += ["The signal is known at a close, and returns are counted from the next open. Costs are not included.", "This is an idea under test, not established knowledge. Every version you try makes a lucky one more likely."]
    if all_["across"]: r.notes.append("These are the instruments you chose today. If you chose them because they did well, the result is too good.")
    return r


# Strategies ------------------------------------------------------------------------------------------------------------------------

STRATEGY = P("strategy", "strategy", "Strategy", must=True)
VOLUME_IDEA = {"long_entry": "close > highest(shift(high, 1), window) and rvol(20) > surge", "long_exit": "close < ema(trend)", "params": {"window": 20, "surge": 1.5, "trend": 20}, "stop_percent": 8}
SHOW = (("Total return", "total_return", "percent"), ("CAGR", "cagr", "percent"), ("Sharpe", "sharpe", "number"), ("Sortino", "sortino", "number"), ("Max drawdown", "max_drawdown", "percent"), ("Volatility", "volatility", "percent"), ("Win rate", "win_rate", "percent"),
        ("Profit factor", "profit_factor", "number"), ("Average trade", "average_trade", "percent"), ("Average holding, bars", "average_bars", "number"), ("Trades", "trades", "whole"), ("Exposure", "exposure", "percent"), ("Turnover a year", "turnover", "times"), ("Costs paid", "costs", "whole"))


def say_costs(s: bt.Strategy) -> str:
    return (f"Orders fill at the next bar's open. Costs are {s.cost_bps:g} bps an order" + (f" plus {s.cost_fixed:g}" if s.cost_fixed else "") + f" and slippage {s.slippage_bps:g} bps" + (f", and borrowing shares costs {s.borrow_percent:g}% a year" if s.short_entry else "") + ". Sharpe and Sortino use a risk-free rate of 0.")


def trade_table(r: R, log: pd.DataFrame): return r.table(f"Trades ({len(log)}{', the last 300 shown' if len(log) > 300 else ''})", log.tail(300).iloc[::-1], {"return": "percent", "shares": "whole", "profit": "whole"})


def equity_chart(curve: pd.Series, capital: float, hold: pd.Series, cut=None, day: bool = True) -> dict:
    marks = [{"type": "line", "x0": str(cut)[:16], "x1": str(cut)[:16], "yref": "paper", "y0": 0, "y1": 1, "line": {"color": ch.SOFT, "width": 1.5, "dash": "dash"}}] if cut is not None else []
    f = ch.figure([ch.line(100 * curve / capital, "Strategy", 0), ch.line(100 * hold, "Buy and hold", 1, width=1.4), ch.line(pf.drawdown(curve), "Drawdown", ch.DOWN, 2, fill=True, width=1.2, legend=False)], ["Start = 100", "Drawdown"], [2.4, 1], formats=[None, ".0%"], shapes=marks, daily=day)
    f["layout"]["annotations"] = ([{"x": str(cut)[:16], "y": 1, "yref": "paper", "text": "held back from here", "showarrow": False, "xanchor": "left", "yanchor": "top", "xshift": 5, "font": {"size": 11, "color": ch.SOFT}}] if cut is not None else [])
    return f


@tool("backtesting", "Backtest", "Tests a strategy on past prices with costs. The newest part is held back and shown first.", MANY, STRATEGY, P("held_back", "number", "Held back, %", 30, (0, 80)), START, END)
def backtest(e: Engine, datasets, strategy, held_back, start=None, end=None):
    s = e.strategy(strategy); ms, data, year = e.many_bars(datasets); e.say("Trading through the history")
    times = next(iter(data.values())).loc[start:end].index
    if len(times) < 60: raise Problem("There are fewer than 60 bars in that period.")
    cut = times[int(len(times) * (1 - held_back / 100))] if held_back else None
    whole = bt.run(s, data, year, start=start, end=end); hold = bt.buy_and_hold(data, start, end)
    r = R(f"Backtest on {', '.join(data)}" if len(data) < 5 else f"Backtest on {len(data)} instruments", basis="hypothetical"); w = whole.metrics
    facts = {"rules": s.spec(), "whole": w, "buy_and_hold": pf.performance(hold.pct_change(), year)}
    if cut is not None:
        before, after = bt.run(s, data, year, start=start, end=times[times < cut][-1]), bt.run(s, data, year, start=cut, end=end)
        a, b0 = after.metrics, before.metrics; hold_after = bt.buy_and_hold(data, cut, end); h = pf.performance(hold_after.pct_change(), year)
        r.summary = f"In the held-back part, from {str(cut)[:10]}, it returned {pct(a['total_return'])} with a Sharpe ratio of {num(a['sharpe'])}, against {pct(h['total_return'])} for buying and holding. Over the whole period it returned {pct(w['total_return'])}, and its deepest fall was {pct(w['max_drawdown'])}."
        if a["trades"] < 30: r.notes.append(f"The held-back part has only {a['trades']} trades, which is too few to conclude much.")
        if b0["sharpe"] and a["sharpe"] is not None and b0["sharpe"] > 0.5 and a["sharpe"] < b0["sharpe"] / 2: r.notes.append("It did much worse in the held-back part than before. That is typical of rules that fit the past by chance.")
        r.numbers(*[(f"{x[0]}, held back", a.get(x[1]), x[2]) for x in SHOW[:7]])
        r.table("Side by side", [{"measure": n, "held back": a.get(k), "before that": b0.get(k), "whole period": w.get(k), "buy and hold": pf.performance(hold.pct_change(), year).get(k), "as": f} for n, k, f in SHOW], {"held back": "row", "before that": "row", "whole period": "row", "buy and hold": "row"})
        facts |= {"held_back": a, "before": b0, "buy_and_hold_held_back": h}
    else:
        r.summary = f"It returned {pct(w['total_return'])} with a Sharpe ratio of {num(w['sharpe'])}. Nothing was held back, so this is the past it may have been fitted to."; r.numbers(*grouped(w, *SHOW))
    r.chart(equity_chart(whole.equity, s.capital, hold, cut, daily(ms[0])), "Equity curve"); trade_table(r, whole.trades)
    if len(data) == 1:
        (name, b), log = next(iter(data.items())), whole.trades; b = b.loc[start:end]; shown, note = ch.coarser(b)
        mark = lambda t, p, n, sym, c: {"type": "scatter", "mode": "markers", "x": ch.plain(pd.DatetimeIndex(t)), "y": ch.plain(p), "name": n, "marker": {"symbol": sym, "size": 10, "color": c, "line": {"color": ch.PANEL, "width": 1}}}
        if len(log): r.chart(ch.figure([ch.candles(shown, name), mark(log["opened"], log["entry"], "In", "triangle-up", ch.COLORS[0]), mark(log["closed"], log["exit"], "Out", "triangle-down", ch.COLORS[1])], f"Price ({ms[0]['currency']})", daily=daily(ms[0]) and not note), "Trades on the price")
    if s.stop_percent or s.target_percent or s.trail_percent: r.notes.append("When a stop and a target were both inside one bar, the stop counted.")
    if whole.skipped: r.notes.append(f"{whole.skipped} entries were skipped because the account was full or too small.")
    if any(m["exchange"] in ("NSE", "BSE", "US") and not m["symbol"].startswith("^") for m in ms): r.notes.append("These companies still exist today. Ones that failed are missing, which makes results look better than they were.")
    r.notes = [say_costs(s), *r.notes, PAST]; r.facts = facts
    return r


TRIES = P("tries", "params", "Values to try", must=True, help="fast: 10, 20, 30")


@tool("backtesting", "Sensitivity", "Runs a strategy with many settings, to see whether a result hangs on one lucky choice, and corrects the best one for the number of tries.", MANY, STRATEGY, TRIES, START, END)
def sensitivity(e: Engine, datasets, strategy, tries, start=None, end=None):
    s = e.strategy(strategy); ms, data, year = e.many_bars(datasets); e.say(f"Trying {len(bt.grid(tries))} settings"); rows = bt.sensitivity(s, data, year, tries, start, end); names = list(tries)
    table = pd.DataFrame([{**{n: x[n] for n in names}, "sharpe": x["result"].metrics["sharpe"], "total return": x["result"].metrics["total_return"], "max drawdown": x["result"].metrics["max_drawdown"], "trades": x["result"].metrics["trades"]} for x in rows])
    if table["sharpe"].isna().all(): raise Problem("None of these settings made a trade.")
    best = rows[int(table["sharpe"].astype(float).idxmax())]; luck = bt.deflated_sharpe(best["result"].equity.pct_change(), table["sharpe"].dropna().tolist(), year); positive = float((table["sharpe"].fillna(0) > 0).mean())
    r = R("Sensitivity to the settings", f"{pct(positive, 0)} of {len(rows)} settings have a positive Sharpe ratio, with a median of {num(table['sharpe'].median())}. The best is {num(best['result'].metrics['sharpe'])} with {', '.join(f'{n} {best[n]:g}' for n in names)}." +
          (f" The best of this many useless rules would show about {num(luck['luck'])}, so the chance that this one is better than luck is {pct(luck['probability'], 0)}." if luck else ""), "hypothetical", facts={"share_positive": positive, "median": table["sharpe"].median(), "best": {n: best[n] for n in names}, "best_sharpe": best["result"].metrics["sharpe"], "deflated": luck})
    if luck and luck["probability"] < 0.95: r.notes.append("That is below the usual 95%, so choosing the best setting here is probably choosing luck.")
    if len(names) == 2:
        t = table.pivot(index=names[0], columns=names[1], values="sharpe"); f = ch.figure([ch.heat(t, t.columns, t.index)], names[0], x_title=names[1], dates=False); f["layout"]["xaxis"]["type"] = f["layout"]["yaxis"]["type"] = "category"; r.chart(f, "Sharpe ratio")
    elif len(names) == 1: r.chart(ch.figure([ch.bars([f"{v:g}" for v in table[names[0]]], table["sharpe"].astype(float), "Sharpe", 0, showlegend=False)], "Sharpe ratio", x_title=names[0], dates=False), "Sharpe ratio")
    r.notes += [say_costs(s), PAST]
    return r.table("All settings", table.sort_values("sharpe", ascending=False), {"total return": "percent", "max drawdown": "percent"})


@tool("backtesting", "Walk-forward test", "Chooses the settings on one stretch and trades the next with them, again and again, as you would have had to.", MANY, STRATEGY, TRIES, P("folds", "whole", "Steps", 5, (2, 30)))
def walk_forward(e: Engine, datasets, strategy, tries, folds):
    s = e.strategy(strategy); ms, data, year = e.many_bars(datasets); e.say(f"Walking forward through {folds} steps"); d = bt.walk_forward(s, data, year, tries, folds); w = d["metrics"]
    hold = bt.buy_and_hold(data, d["equity"].index[0], d["equity"].index[-1]); inside = float(np.mean([x["train_sharpe"] or 0 for x in d["steps"]])); up = sum(x["test_return"] > 0 for x in d["steps"])
    r = R("Walk-forward test", f"On the stretches it hadn't seen it returned {pct(w['total_return'])} with a Sharpe ratio of {num(w['sharpe'])}. While choosing, the average was {num(inside)}. {up} of {len(d['steps'])} steps made money. Buying and holding returned {pct(hold.iloc[-1] - 1)}.", "hypothetical", facts={"metrics": w, "steps": d["steps"], "average_train_sharpe": inside, "buy_and_hold": hold.iloc[-1] - 1})
    r.numbers(*grouped(w, *SHOW)).chart(equity_chart(d["equity"], s.capital, hold, None, daily(ms[0])), "Only the unseen stretches")
    r.table("Steps", [{"from": x["from"], "to": x["to"], "chosen": ", ".join(f"{k} {v:g}" for k, v in x["chosen"].items()), "Sharpe while choosing": x["train_sharpe"], "Sharpe after": x["test_sharpe"], "return after": x["test_return"], "trades": x["trades"]} for x in d["steps"]], {"return after": "percent"})
    r.notes += [say_costs(s), "Positions are valued at the end of each step, and the next step starts without any.", PAST]
    return trade_table(r, d["trades"])


@tool("backtesting", "Pairs trading", "Trades the gap between two shares when it is unusually wide. The hedge ratio is fitted again as it goes.", MANY, P("window", "whole", "Bars to fit on", 120, (30, 1000)), P("enter", "number", "Enter at", 2, (0.5, 6)), P("leave", "number", "Leave at", 0.5, (0, 3)), P("stop", "number", "Give up at", 4, (1, 20)),
      P("cost_bps", "number", "Costs, bps", 5, (0, 500)), P("slippage_bps", "number", "Slippage, bps", 5, (0, 500)), P("capital", "number", "Capital", 1_000_000, (1000, 1e12)))
def pairs_backtest(e: Engine, datasets, window, enter, leave, stop, cost_bps, slippage_bps, capital):
    ms, data, year = e.many_bars(datasets)
    if len(data) != 2: raise Problem("Choose exactly two instruments.")
    if not leave < enter < stop: raise Problem("Leave has to be below enter, and enter below give up.")
    (a, x), (b, y) = data.items(); d = bt.pairs(x, y, year, window, enter, leave, stop, capital, cost_bps, slippage_bps); w = d["metrics"]; cut = d["equity"].index[int(len(d["equity"]) * 0.7)]; late = pf.performance(d["equity"].loc[cut:].pct_change(), year)
    r = R(f"Pairs trading {a} and {b}", f"It returned {pct(w['total_return'])} with a Sharpe ratio of {num(w['sharpe'])} from {w['trades']} trades, and {pct(late['total_return'])} in the last 30% of the period. The deepest fall was {pct(w['max_drawdown'])}.", "hypothetical", facts={"metrics": w, "last_30_percent": late, "last_z": d["z"].iloc[-1]})
    r.numbers(*grouped(w, ("Total return", "total_return", "percent"), ("CAGR", "cagr", "percent"), ("Sharpe", "sharpe", "number"), ("Max drawdown", "max_drawdown", "percent"), ("Trades", "trades", "whole"), ("Win rate", "win_rate", "percent")))
    r.chart(ch.figure([ch.line(100 * d["equity"] / capital, "Equity", 0, legend=False), ch.line(d["z"], "Spread", 2, 2, legend=False), ch.line(d["ratio"], "Hedge ratio", 1, 3, legend=False)], ["Start = 100", "Spread, std. dev.", "Hedge ratio"], [1.6, 1, 0.8], shapes=[ch.level(v, 2) for v in (-enter, 0, enter)], daily=daily(ms[0])))
    if d["open"]: r.notes.append("A position is still open at the end and is valued at the last close.")
    r.notes += [f"Costs are {cost_bps:g} bps an order and slippage {slippage_bps:g} bps, with 3% a year for borrowing shares. In India shares can't be held short overnight in the cash market, so this needs futures or stock lending.", PAST]
    return r.table("Trades", d["trades"].iloc[::-1].head(300), {"return": "percent", "profit": "whole"})


# Portfolio and risk ----------------------------------------------------------------------------------------------------------------

@tool("portfolio", "Efficient frontier", "Weights with the least risk for each expected return, the best Sharpe ratio, least variance, risk parity and equal weights.", MANY, P("rate", "number", "Risk-free rate, %", 6.5, (-5, 50)), P("most", "number", "Most in one, %", 100, (5, 100)), START, END)
def optimise_portfolio(e: Engine, datasets, rate, most, start=None, end=None):
    ms, c = e.panel(datasets, start, end, 60); x = c.pct_change().dropna(); year = YEARS.get(ms[0]["timeframe"], 252); rate, most = rate / 100, most / 100
    if len(c.columns) > 30: raise Problem("Please keep it to 30 instruments.")
    mean, (cov, pull) = x.mean().to_numpy() * year, pf.covariance(x, year); names = list(c); cut = int(len(x) * 0.7)
    ways = {"Best Sharpe": "max_sharpe", "Least variance": "min_variance", "Risk parity": "risk_parity", "Equal": None}
    solve = lambda g, mu, cv: np.full(len(names), 1 / len(names)) if g is None else pf.optimise(mu, cv, g, rate, most=most)
    early, (early_cov, _) = x.iloc[:cut].mean().to_numpy() * year, pf.covariance(x.iloc[:cut], year)
    rows, weights = [], {}
    for name, g in ways.items():
        try: w = solve(g, mean, cov); later = pf.performance((x.iloc[cut:] * solve(g, early, early_cov)).sum(axis=1), year, rate)
        except ValueError: continue
        weights[name] = w; ret, vol = w @ mean, np.sqrt(w @ cov @ w); rows.append({"portfolio": name, "return a year": ret, "volatility": vol, "sharpe": (ret - rate) / vol, "Sharpe when chosen on the first 70% and held after": later["sharpe"]})
    r = R(f"Portfolios of {', '.join(names)}" if len(names) < 6 else f"Portfolios of {len(names)} instruments", f"The best Sharpe ratio looking back is {num(rows[0]['sharpe'])}. Chosen on the first 70% of the period and held after that, " + ", ".join(f"{x['portfolio'][0].lower() + x['portfolio'][1:]} had {num(x['Sharpe when chosen on the first 70% and held after'])}" for x in rows) + ".", "estimated",
          facts={"portfolios": rows, "weights": {k: dict(zip(names, map(float, v.round(4)))) for k, v in weights.items()}})
    line = pf.frontier(mean, cov, most=most); sd = np.sqrt(np.diag(cov))
    f = ch.figure([{"type": "scatter", "mode": "lines", "x": ch.plain([p[0] for p in line]), "y": ch.plain([p[1] for p in line]), "name": "Efficient frontier", "line": {"color": ch.COLORS[0], "width": 2}}, ch.dots(sd, mean, "One instrument", ch.SOFT, names, 8, mode="markers+text", textposition="top center", textfont={"size": 11}),
                   ch.dots([np.sqrt(w @ cov @ w) for w in weights.values()], [w @ mean for w in weights.values()], "Portfolio", 1, list(weights), 11, mode="markers+text", textposition="bottom center", textfont={"size": 11})], "Return a year", x_title="Volatility a year", dates=False, formats=[".0%"]); f["layout"]["xaxis"]["tickformat"] = ".0%"
    r.chart(f, "Efficient frontier").table("Portfolios", rows, {"return a year": "percent", "volatility": "percent"}).table("Weights", [{"instrument": n, **{k: float(v[i]) for k, v in weights.items()}} for i, n in enumerate(names)], {k: "percent" for k in weights})
    r.notes += ["No short positions, and weights are kept constant. Costs of going back to them are not included.", f"The covariance is pulled {pct(pull, 0)} towards equal variances, by Ledoit and Wolf's method.", "Average past returns are a poor guide to future ones, so the point with the best Sharpe ratio is the least reliable one.", PAST]
    return r


def holdings(e: Engine, datasets, weights, start, end) -> tuple[list[dict], pd.Series, float, dict]:
    """The returns of a portfolio that goes back to its weights every bar."""
    if len(set(datasets)) == 1:
        m, b = e.bars(datasets[0], start, end, 60); return [m], b["close"].pct_change().dropna(), e.year(m, b), {m["symbol"]: 1.0}
    ms, c = e.panel(datasets, start, end, 60); names = list(c); year = YEARS.get(ms[0]["timeframe"], 252)
    if weights:
        given = {resolve(k): float(v) for k, v in weights.items()}
        if set(given) != set(names): raise Problem(f"Give a weight for each of: {', '.join(names)}.")
        total = sum(given.values())
        if total <= 0: raise Problem("The weights have to add up to more than 0.")
        w = {n: given[n] / total for n in names}
    else: w = {n: 1 / len(names) for n in names}
    return ms, (c.pct_change().dropna() * pd.Series(w)).sum(axis=1), year, w


WEIGHTS = P("weights", "params", "Weights", None, help="RELIANCE: 60, TCS: 40. Equal when left empty.")


@tool("portfolio", "Portfolio performance", "Return, risk and drawdowns of a holding or a mix.", MANY, WEIGHTS, P("rate", "number", "Risk-free rate, %", 6.5, (-5, 50)), START, END)
def portfolio_performance(e: Engine, datasets, rate, weights=None, start=None, end=None):
    ms, x, year, w = holdings(e, datasets, weights, start, end); d = pf.performance(x, year, rate / 100); value = pd.concat([pd.Series([1.0], [x.index[0] - pd.Timedelta(days=1)]), (1 + x).cumprod()])
    r = R(f"Performance of {', '.join(w)}", f"{pct(d['cagr'])} a year with {pct(d['volatility'])} volatility, a Sharpe ratio of {num(d['sharpe'])} and a deepest fall of {pct(d['max_drawdown'])}.", facts=d | {"weights": w})
    r.numbers(("Total return", d["total_return"], "percent"), ("CAGR", d["cagr"], "percent"), ("Volatility", d["volatility"], "percent"), ("Sharpe", d["sharpe"], "number"), ("Sortino", d["sortino"], "number"), ("Max drawdown", d["max_drawdown"], "percent"), ("Calmar", d["calmar"], "number"))
    r.chart(ch.figure([ch.line(100 * value, "Value", 0, legend=False), ch.line(pf.drawdown(value), "Drawdown", ch.DOWN, 2, fill=True, width=1.2, legend=False)], ["Start = 100", "Drawdown"], [2.2, 1], formats=[None, ".0%"], daily=daily(ms[0])))
    if len(w) > 1: r.notes.append("Every bar goes back to these weights: " + ", ".join(f"{k} {pct(v, 0)}" for k, v in w.items()) + ". Costs are not included.")
    return r.table("Deepest falls", pf.drawdowns(value), {"depth": "percent"})


@tool("risk", "Value at risk", "How much a holding could lose, four ways, and whether the measure would have worked in the past.", MANY, WEIGHTS, P("level", "number", "Confidence, %", 95, (80, 99.9)), P("bars", "whole", "Holding, bars", 1, (1, 60)), P("amount", "number", "Amount held", 1_000_000, (1, 1e13)), START, END)
def value_at_risk(e: Engine, datasets, level, bars, amount, weights=None, start=None, end=None):
    ms, x, year, w = holdings(e, datasets, weights, start, end); d = pf.value_at_risk(x, level / 100, bars); k = pf.var_backtest(x, level / 100)
    r = R(f"Value at risk of {', '.join(w)}", f"In {level:g}% of cases a loss over {bars} bar{'s' if bars > 1 else ''} would stay under {pct(d['historical'], 2)}, or {amount * d['historical']:,.0f} of {amount:,.0f}, going by history. In the others the average loss was {pct(d['shortfall'], 2)}." +
          (f" Tested on the past, it was exceeded {k['exceeded']} times where {k['expected']:.0f} were expected" + (", which fits." if k["p"] > 0.05 else ", which doesn't fit.") if k else ""), "estimated", facts=d | {"backtest": {n: k[n] for n in ("days", "exceeded", "expected", "p")} if k else None})
    names = {"historical": "VaR from history", "normal": "VaR from a bell curve", "cornish_fisher": "VaR allowing for fat tails", "shortfall": "Average loss beyond VaR", "normal_shortfall": "The same from a bell curve"}
    r.table("Measures", [{"measure": n, "share": d[key], "amount": d[key] * amount} for key, n in names.items()], {"share": "percent", "amount": "whole"})
    if k: r.chart(ch.figure([ch.line(k["returns"], "Return", ch.SOFT, width=1), ch.line(k["line"], f"{level:g}% limit, known the bar before", 0)], "Return", formats=[".1%"], daily=daily(ms[0])))
    r.notes += ["Holdings of more than one bar use the square root of time, which is too kind when losses come in clusters.", "The past test is Kupiec's, with a 250-bar window."]
    return r


@tool("risk", "Monte Carlo", "Many possible futures, drawn from past returns.", MANY, WEIGHTS, P("bars", "whole", "Bars ahead", 252, (5, 2520)), P("paths", "whole", "Paths", 5000, (100, 50000)), P("how", "choice", "Drawn from", "bootstrap", ("bootstrap", "normal")), P("amount", "number", "Amount held", 1_000_000, (1, 1e13)), P("seed", "whole", "Seed", 7, (0, 2**31)), START, END)
def monte_carlo(e: Engine, datasets, bars, paths, how, amount, seed, weights=None, start=None, end=None):
    if bars * paths > 15_000_000: raise Problem("That is too many paths for that many bars. Please lower one of them.")
    ms, x, year, w = holdings(e, datasets, weights, start, end); v = pf.simulate(x, bars, paths, how, seed); last = v[-1]; levels = [5, 25, 50, 75, 95]; q = np.percentile(v, levels, axis=1); fall = (v / np.maximum.accumulate(v, axis=0) - 1).min(axis=0)
    r = R(f"Monte Carlo for {', '.join(w)}", f"After {bars} bars the middle outcome is {amount * q[2, -1]:,.0f} from {amount:,.0f}, and 90% of the paths end between {amount * q[0, -1]:,.0f} and {amount * q[4, -1]:,.0f}. {pct((last < 1).mean(), 0)} end with a loss. This is a simulation, not a forecast.", "simulated",
          facts={"median": q[2, -1], "p5": q[0, -1], "p95": q[4, -1], "chance_of_loss": (last < 1).mean(), "median_drawdown": np.median(fall), "seed": seed, "paths": paths})
    t = np.arange(bars + 1); shape = lambda y, n, **m: {"type": "scatter", "mode": "lines", "x": t.tolist(), "y": ch.plain(y * amount), "name": n, "line": {"color": ch.COLORS[0], "width": 0}, **m}
    f = ch.figure([shape(q[4], "", showlegend=False, hoverinfo="skip"), shape(q[0], "90% of paths", fill="tonexty", fillcolor=ch.COLORS[0] + "26"), shape(q[3], "", showlegend=False, hoverinfo="skip"), shape(q[1], "50% of paths", fill="tonexty", fillcolor=ch.COLORS[0] + "40"), shape(q[2], "Middle", line={"color": ch.COLORS[0], "width": 2.5}),
                   *[shape(v[:, i], "Example path", line={"color": ch.SOFT, "width": 0.8}, opacity=0.5, showlegend=i == 0, hoverinfo="skip") for i in range(6)]], "Value", x_title="Bars ahead", dates=False, basis="Simulated"); r.chart(f, "Paths")
    f = ch.figure([ch.histogram(last * amount)], "Paths", x_title="Value at the end", dates=False, basis="Simulated"); r.chart(f, "Where they end")
    r.numbers(("Chance of a loss", (last < 1).mean(), "percent"), ("Chance of losing 20%", (last < 0.8).mean(), "percent"), ("Typical deepest fall", np.median(fall), "percent"), ("Bad deepest fall, 1 in 20", np.percentile(fall, 5), "percent"))
    r.notes.append((f"Paths are made of {len(x):,} real returns, drawn in blocks of 10 so that calm and wild stretches stay together. " if how == "bootstrap" else "Paths are drawn from a bell curve, which has too few extreme moves. ") + f"Seed {seed}. Both assume that the future is like this past.")
    return r


@tool("risk", "Stress test", "What past crises and large shocks would do to a holding today.", MANY, WEIGHTS, P("amount", "number", "Amount held", 1_000_000, (1, 1e13)))
def stress_test(e: Engine, datasets, amount, weights=None):
    ms, x, year, w = holdings(e, datasets, weights, None, None); rows = []
    for name, a, b in (("Financial crisis 2008", "2008-09-01", "2009-03-09"), ("Taper tantrum 2013", "2013-05-22", "2013-08-28"), ("China and oil 2015-16", "2015-08-10", "2016-02-12"), ("Covid crash 2020", "2020-02-19", "2020-03-23"), ("Rate rises 2022", "2022-01-03", "2022-06-17")):
        part = x.loc[a:b]
        if len(part) >= 5 and x.index[0] <= pd.Timestamp(a) + pd.Timedelta(days=5): change = (1 + part).prod() - 1; rows.append({"case": name, "kind": "happened", "change": change, "amount": change * amount})
    for n in (1, 5, 20):
        roll = (1 + x).rolling(n).apply(np.prod, raw=True) - 1; rows.append({"case": f"Worst {n} bar{'s' if n > 1 else ''} in this data, to {str(roll.idxmin())[:10]}", "kind": "happened", "change": roll.min(), "amount": roll.min() * amount})
    for shock in (0.1, 0.2, 0.4): rows.append({"case": f"Everything falls {pct(shock, 0)} at once", "kind": "made up", "change": -shock, "amount": -shock * amount})
    worst = min((q for q in rows if q["kind"] == "happened"), key=lambda q: q["change"])
    return R(f"Stress test of {', '.join(w)}", f"The worst that happened in this data was {pct(worst['change'])}, in \"{worst['case']}\", which would be {worst['amount']:,.0f} of {amount:,.0f}.", "estimated", notes=["Crises from before the data begins are left out."], facts={"cases": rows}).table("Cases", rows, {"change": "percent", "amount": "whole"})


# Derivatives -----------------------------------------------------------------------------------------------------------------------

OPTION = (P("spot", "number", "Price of the share", must=True, choices=(0.0001, 1e9)), P("strike", "number", "Strike", must=True, choices=(0.0001, 1e9)), P("days", "number", "Days left", 30, (0.01, 20000)))
RATES = (P("rate", "number", "Interest rate, %", 6.5, (-5, 100)), P("dividend", "number", "Dividend yield, %", 0, (0, 100)))


@tool("derivatives", "Option price and Greeks", "Black-Scholes-Merton for European options and a binomial tree for American ones, checked by simulation.", *OPTION, P("volatility", "number", "Volatility, %", 25, (0.1, 500)), *RATES, P("style", "choice", "Style", "European", ("European", "American")))
def option_price(e: Engine, spot, strike, days, volatility, rate, dividend, style):
    t, v, i, q = days / 365, volatility / 100, rate / 100, dividend / 100; both = {k: dv.black_scholes(spot, strike, t, i, v, k, q) for k in ("call", "put")}
    price = {k: dv.binomial(spot, strike, t, i, v, k, q) if style == "American" else d["price"] for k, d in both.items()}; mc = dv.monte_carlo(spot, strike, t, i, v, "call", q)
    r = R(f"{style} option, strike {strike:g}, {days:g} days", f"The call is worth {num(price['call'])} and the put {num(price['put'])}. These follow from the numbers you gave, not from a market price.", "hypothetical", facts={"price": price, **{k: {g: d[g] for g in ("delta", "gamma", "vega", "theta", "rho")} for k, d in both.items()}})
    r.table("Price and Greeks", [{"": n, "call": price["call"] if g == "price" else both["call"][g], "put": price["put"] if g == "price" else both["put"][g]} for n, g in (("Price", "price"), ("Delta", "delta"), ("Gamma", "gamma"), ("Vega, per point of volatility", "vega"), ("Theta, per day", "theta"), ("Rho, per point of interest", "rho"), ("Chance of ending in the money", "chance"))])
    at = np.linspace(spot * 0.7, spot * 1.3, 121); shape = lambda y, n, c, d=None: {"type": "scatter", "mode": "lines", "x": ch.plain(at), "y": ch.plain(y), "name": n, "line": {"color": ch.COLORS[c], "width": 2, **({"dash": d} if d else {})}}
    f = ch.figure([shape(dv.black_scholes(at, strike, t, i, v, "call", q)["price"], "Call now", 0), shape(np.maximum(at - strike, 0), "Call at the end", 0, "dot"), shape(dv.black_scholes(at, strike, t, i, v, "put", q)["price"], "Put now", 1), shape(np.maximum(strike - at, 0), "Put at the end", 1, "dot")], "Value", x_title="Price of the share", dates=False); r.chart(f)
    r.notes.append(f"The European call by simulation: {mc['price']:.3f}, give or take {2 * mc['error']:.3f} (formula: {both['call']['price']:.3f})." + (" The Greeks are those of the European option." if style == "American" else ""))
    return r


@tool("derivatives", "Implied volatility", "The volatility that explains an option's market price.", P("price", "number", "Price of the option", must=True, choices=(0.0001, 1e9)), *OPTION, P("kind", "choice", "Kind", "call", ("call", "put")), *RATES)
def implied_volatility(e: Engine, price, spot, strike, days, kind, rate, dividend):
    v = dv.implied_volatility(price, spot, strike, days / 365, rate / 100, kind, dividend / 100)
    if v is None: raise Problem("No volatility gives that price. It is below what the option is worth at once, or above the share itself.")
    g = dv.black_scholes(spot, strike, days / 365, rate / 100, v, kind, dividend / 100)
    return R("Implied volatility", f"A {kind} at {price:g} implies {pct(v, 2)} a year.", "estimated", facts={"volatility": v, **{k: g[k] for k in ("delta", "gamma", "vega", "theta")}}).numbers(("Implied volatility", v, "percent"), ("Delta", g["delta"], "number"), ("Gamma", g["gamma"], "number"), ("Vega", g["vega"], "number"), ("Theta, per day", g["theta"], "number"))


@tool("derivatives", "Option strategy payoff", "Profit and loss of several options together at the end.", P("legs", "long", "Legs", "buy call 100 @ 5\nsell call 110 @ 2", help="One on each line: buy or sell, how many, call, put or share, strike, @ price"), P("spot", "number", "Price now", 100, (0.0001, 1e9)))
def option_payoff(e: Engine, legs, spot):
    import re
    read = []
    for line in filter(None, (x.strip() for x in re.split(r"[\n;]", legs))):
        g = re.fullmatch(r"(buy|sell)\s+(?:(\d+)\s*x?\s+)?(call|put|share)s?(?:\s+([\d.]+))?\s*(?:@|at)\s*([\d.]+)", line.lower())
        if not g or g[3] != "share" and not g[4]: raise Problem(f'I can\'t read "{line}". Write it like: buy 1 call 100 @ 5')
        read.append(((1 if g[1] == "buy" else -1) * int(g[2] or 1), g[3], float(g[4] or 0), float(g[5])))
    if not read: raise Problem("Write at least one leg.")
    strikes = sorted({x[2] for x in read if x[1] != "share"}); worth = lambda s: sum(n * ((np.maximum(s - k, 0) if kind == "call" else np.maximum(k - s, 0) if kind == "put" else s) - p) for n, kind, k, p in read)
    top = max([spot, *strikes]) * 2; at = np.unique(np.concatenate([np.linspace(0, top, 2001), strikes])); y = worth(at); slope = sum(n for n, kind, _, _ in read if kind != "put")
    zeros = [float(a - ya * (b - a) / (yb - ya)) for a, b, ya, yb in zip(at, at[1:], y, y[1:]) if ya * yb < 0] + [float(a) for a, ya in zip(at, y) if abs(ya) < 1e-9]
    zeros = sorted({round(z, 4) for z in zeros}) if len(zeros) < 10 else []
    best, worst = "no limit" if slope > 0 else num(y.max()), "no limit" if slope < 0 else num(y.min())
    lo, hi = min([spot, *strikes]) * 0.7, max([spot, *strikes]) * 1.3; keep = (at >= lo) & (at <= hi)
    f = ch.figure([{"type": "scatter", "mode": "lines", "x": ch.plain(at[keep]), "y": ch.plain(y[keep]), "name": "At the end", "line": {"color": ch.COLORS[0], "width": 2}, "showlegend": False}], "Profit or loss", x_title="Price at the end", dates=False, shapes=[ch.level(0), {"type": "line", "x0": spot, "x1": spot, "yref": "paper", "y0": 0, "y1": 1, "line": {"color": ch.COLORS[1], "width": 1, "dash": "dot"}}])
    return R("Option strategy", f"The most it can make is {best} and the most it can lose is {worst}, for one unit. It breaks even at {', '.join(num(z) for z in zeros) or 'no single price'}.", "hypothetical", facts={"best": best, "worst": worst, "break_even": zeros}, notes=["At the end only, without costs or the lot size."]).chart(f)


@tool("derivatives", "Volatility surface", "Implied volatility over strikes and dates, from today's option quotes. Yahoo has these for US shares, not for the NSE.", P("symbol", "text", "US symbol", must=True), P("rate", "number", "Interest rate, %", 4, (-5, 50)), P("dividend", "number", "Dividend yield, %", 0, (0, 50)))
def volatility_surface(e: Engine, symbol, rate, dividend):
    name = resolve(symbol)
    if exchange_of(name) != "US": raise Problem("I have no option quotes for the NSE or BSE. Yahoo only has them for US shares.")
    e.say(f"Getting option quotes for {name}"); quotes, spot = e.providers["yahoo"].options(name); s = dv.surface(quotes, spot, rate / 100, dividend / 100, date.today())
    if len(s) < 12 or s["expiry"].nunique() < 2: raise Problem(f"There are too few usable quotes for {name} right now. Outside market hours Yahoo often leaves out the bid and ask.")
    grid = np.linspace(0.8, 1.2, 25); rows, times = [], []
    for days, part in s.groupby("years"):
        part = part.groupby("moneyness")["volatility"].mean()
        if len(part) >= 4: rows.append(np.interp(grid, part.index, part, left=np.nan, right=np.nan)); times.append(days * 365)
    if len(rows) < 2: raise Problem("Too few dates have enough quotes.")
    near = s.assign(d=(s["moneyness"] - 1).abs()).sort_values("d").groupby("expiry").first()["volatility"]
    r = R(f"Volatility surface of {name}", f"From {len(s)} quotes with the share at {num(spot)}. Near the money it goes from {pct(near.iloc[0])} for {near.index[0]} to {pct(near.iloc[-1])} for {near.index[-1]}.", "estimated", facts={"spot": spot, "at_the_money": near.to_dict()})
    r.chart({"data": [{"type": "surface", "x": ch.plain(grid), "y": ch.plain(times), "z": [ch.plain(v) for v in rows], "colorscale": ch.SEQUENTIAL, "colorbar": {"thickness": 10, "tickformat": ".0%"}, "hovertemplate": "%{x:.0%} of the price, %{y:.0f} days: %{z:.1%}<extra></extra>"}],
             "layout": {"height": 520, "paper_bgcolor": ch.PANEL, "font": {"color": ch.SOFT, "size": 12}, "margin": {"l": 0, "r": 0, "t": 10, "b": 0}, "scene": {a: {"title": {"text": t}, "gridcolor": ch.GRID, "tickformat": f, "backgroundcolor": ch.PANEL} for a, t, f in (("xaxis", "Strike / price", ".0%"), ("yaxis", "Days left", ""), ("zaxis", "Volatility", ".0%"))}}}, "Surface")
    r.notes.append("Middle of bid and ask, options out of the money only. American exercise is ignored, which matters little for these.")
    return r


# Knowledge -------------------------------------------------------------------------------------------------------------------------

@tool("overview", "Look something up", "QUANT's reference notes on finance, statistics and trading.", P("topic", "text", "Topic", must=True, help="cointegration, Sharpe ratio, implied volatility"), log=False)
def explain(e: Engine, topic):
    notes = knowledge.look_up(topic)
    if not notes: raise Problem(f'I have no note on "{topic[:60]}".')
    r = R(notes[0]["title"], notes[0]["text"], "reference", facts={"notes": [{k: n[k] for k in ("title", "status", "text", "formula", "pitfall")} for n in notes]}); r.blocks = [{"kind": "notes", "notes": [{k: n[k] for k in ("title", "field", "status", "text", "formula", "pitfall")} for n in notes]}]
    return r


assert all(set(inspect.signature(t.run).parameters) - {"e"} == {p.name for p in t.params} for t in TOOLS.values())

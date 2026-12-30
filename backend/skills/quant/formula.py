"""A small language for custom indicators, trading rules and alpha ideas, such as  close > ema(50) and rvol(20) > 2

It is read with Python's parser and worked out by the table below. Nothing else in Python can be reached, and no function can see a later bar, so a rule can't look ahead.
"""
import ast
import operator

import numpy as np
import pandas as pd

from backend.skills.quant import indicators as ind


class FormulaError(Exception):
    """Its text is shown to the user."""


SERIES = ("open", "high", "low", "close", "volume")
BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod}
COMPARE = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Eq: operator.eq, ast.NotEq: operator.ne}
HIGHER = {"day": "D", "week": "W-SUN", "month": "ME"}
# Functions of a series; the series can be left out and is then the close.
OF_SERIES = {"sma": ind.sma, "ema": ind.ema, "wma": ind.wma, "rsi": ind.rsi, "roc": ind.roc, "zscore": ind.zscore, "volatility": ind.volatility, "autocorrelation": ind.autocorrelation,
             "highest": lambda x, n=20: x.rolling(n).max(), "lowest": lambda x, n=20: x.rolling(n).min(), "sum": lambda x, n=20: x.rolling(n).sum(), "std": lambda x, n=20: x.rolling(n).std(),
             "mean": ind.sma, "median": lambda x, n=20: x.rolling(n).median(), "rank": lambda x, n=20: x.rolling(n).rank(pct=True)}
# A function that gives several lines, and the names for them.
LINES = {"macd": ("macd", "macd"), "macd_signal": ("macd", "signal"), "macd_hist": ("macd", "histogram"), "boll_upper": ("bollinger", "upper"), "boll_middle": ("bollinger", "middle"),
         "boll_lower": ("bollinger", "lower"), "donchian_upper": ("donchian", "upper"), "donchian_lower": ("donchian", "lower"), "stoch_k": ("stochastic", "k"), "stoch_d": ("stochastic", "d"),
         "adx": ("adx", "adx"), "plus_di": ("adx", "plus_di"), "minus_di": ("adx", "minus_di"), "ichimoku_a": ("ichimoku", "span_a"), "ichimoku_b": ("ichimoku", "span_b"),
         "ichimoku_base": ("ichimoku", "base"), "ichimoku_conversion": ("ichimoku", "conversion"), "reg_line": ("regression", "line"), "reg_slope": ("regression", "slope"), "reg_residual": ("regression", "residual")}
ON_BARS = ("vwap", "atr", "obv", "ad", "cmf", "mfi", "vpt", "rvol")
PLAIN = ("abs", "log", "sqrt", "sign", "min", "max", "shift", "change", "returns", "crosses_above", "crosses_below", "corr", "beta", "iff", "higher")
FUNCTIONS = sorted({*OF_SERIES, *LINES, *ON_BARS, *PLAIN})
HELP = f"You can use {', '.join(SERIES)}, numbers, + - * /, comparisons, and, or, not, and these functions: {', '.join(FUNCTIONS)}."


class Formula:
    def __init__(self, text: str, names: tuple[str, ...] = ()):
        """`names` are the settings that a value is given for later, such as n in  close > ema(n)."""
        self.text = " ".join(str(text).split())
        if not self.text: raise FormulaError("The rule is empty.")
        if len(self.text) > 600: raise FormulaError("That rule is too long.")
        try:
            self.tree = ast.parse(self.text, mode="eval").body
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            raise FormulaError(f'I can\'t read "{self.text}". {HELP}') from None
        self.names: set[str] = set()
        self._check(self.tree, names)

    def _check(self, node, names):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and node.value in HIGHER: return
            if type(node.value) not in (int, float, bool) or abs(node.value) > 1e15: raise FormulaError(f"{node.value!r} can't be used in a rule.")
        elif isinstance(node, ast.Name):
            if node.id in names: self.names.add(node.id)
            elif node.id not in SERIES: raise FormulaError(f'I don\'t know "{node.id}". {HELP}')
        elif isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS or node.keywords:
                raise FormulaError(f'I don\'t know "{ast.unparse(node.func)}(...)". {HELP}')
            for a in node.args: self._check(a, names)
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY: self._check(node.left, names), self._check(node.right, names)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Not)): self._check(node.operand, names)
        elif isinstance(node, ast.BoolOp):
            for v in node.values: self._check(v, names)
        elif isinstance(node, ast.Compare) and all(type(o) in COMPARE for o in node.ops):
            for v in (node.left, *node.comparators): self._check(v, names)
        else: raise FormulaError(f'"{ast.unparse(node)}" can\'t be used in a rule. {HELP}')

    def __call__(self, bars: pd.DataFrame, values: dict | None = None, year: float = 252) -> pd.Series:
        try:
            with np.errstate(all="ignore"):
                out = _Run(bars, values or {}, year).get(self.tree)
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError, ZeroDivisionError):
            raise FormulaError(f'"{self.text}" doesn\'t work out. Check what each function is given.') from None
        return out if isinstance(out, pd.Series) else pd.Series(out, bars.index)

    def rule(self, bars: pd.DataFrame, values: dict | None = None, year: float = 252) -> np.ndarray:
        """True where it holds. Where an indicator has no value yet, it doesn't."""
        out = self(bars, values, year)
        if out.dtype != bool: raise FormulaError(f'"{self.text}" gives a number. A rule has to be a comparison, such as close > ema(20).')
        return out.to_numpy()


class _Run:
    def __init__(self, bars, values, year): self.bars, self.values, self.year = bars, values, year

    def get(self, node):
        if isinstance(node, ast.Constant): return node.value if isinstance(node.value, (bool, str)) else float(node.value)  # floats, so that 9**9**9 ends
        if isinstance(node, ast.Name): return self.values[node.id] if node.id in self.values else self.bars[node.id]
        if isinstance(node, ast.BinOp): return BINARY[type(node.op)](self.get(node.left), self.get(node.right))
        if isinstance(node, ast.UnaryOp):
            value = self.get(node.operand)
            if isinstance(node.op, ast.Not):
                # Not known isn't the same as false, so "not (x > y)" doesn't hold while x has no value.
                return ~self._truth(value) & self._known(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BoolOp):
            parts = [self._truth(self.get(v)) for v in node.values]
            out = parts[0]
            for p in parts[1:]: out = out & p if isinstance(node.op, ast.And) else out | p
            return out
        if isinstance(node, ast.Compare):
            sides, out = [self.get(v) for v in (node.left, *node.comparators)], None
            for op, a, b in zip(node.ops, sides, sides[1:]):
                hold = COMPARE[type(op)](a, b)
                if isinstance(op, ast.NotEq): hold = hold & self._valued(a) & self._valued(b)
                out = hold if out is None else out & hold
            return out
        return self.call(node.func.id, node.args)

    def _truth(self, value):
        if isinstance(value, pd.Series):
            if value.dtype != bool: raise FormulaError("and, or and not go between comparisons, such as close > open and volume > 1000.")
            return value
        return pd.Series(bool(value), self.bars.index)

    def _valued(self, x): return x.notna() if isinstance(x, pd.Series) else True

    def _known(self, node):
        known = pd.Series(True, self.bars.index)
        for part in ast.walk(node):
            if isinstance(part, ast.Call):
                value = self.get(part)
                if isinstance(value, pd.Series) and value.dtype != bool: known &= value.notna()
        return known

    def _count(self, value, least: int = 1) -> int:
        if isinstance(value, pd.Series) or int(value) != value or not least <= value <= 5000: raise FormulaError(f"A number of bars has to be a whole number from {least} to 5000.")
        return int(value)

    def _series(self, x): return x if isinstance(x, pd.Series) else pd.Series(float(x), self.bars.index)

    def call(self, name, nodes):
        if name == "higher":
            # The value on a longer timeframe, from its last finished bar only.
            if len(nodes) != 2 or not isinstance(nodes[0], ast.Constant) or nodes[0].value not in HIGHER: raise FormulaError('Write higher("week", ema(10)), with "day", "week" or "month".')
            grouped = self.bars.resample(HIGHER[nodes[0].value], label="right", closed="left" if nodes[0].value == "day" else "right")
            long = grouped.agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna(subset=["close"])
            value = _Run(long, self.values, self.year).get(nodes[1])
            value = value if isinstance(value, pd.Series) else pd.Series(value, long.index)
            # A bar is finished only after its period: from the next day for a week or a month, and from the next midnight for a day.
            value.index = value.index if nodes[0].value == "day" else value.index.normalize() + pd.Timedelta(days=1)
            out = value.reindex(self.bars.index, method="ffill")
            return out.eq(True) if value.dtype == bool else out
        args = [self.get(n) for n in nodes]
        if name in OF_SERIES:
            if not args or not isinstance(args[0], pd.Series): args = [self.bars["close"], *args]
            numbers = [self._count(a, 1 if name in ("sma", "ema", "wma", "roc", "sum", "mean", "highest", "lowest", "median", "rank") else 2 if i == 0 else 1) for i, a in enumerate(args[1:])]
            return OF_SERIES[name](args[0], *numbers, **({"year": self.year} if name == "volatility" else {}))
        if name in LINES or name in ON_BARS:
            source, line = LINES.get(name, (name, None))
            settings = dict(zip(ind.CATALOG[source][2], [a if source == "bollinger" and i == 1 else self._count(a) for i, a in enumerate(args)], strict=False))
            if len(args) > len(ind.CATALOG[source][2]): raise FormulaError(f"{name} takes fewer numbers.")
            out = ind.compute(source, self.bars, settings)
            return out[line] if line else out
        if name == "shift":
            return self._series(args[0]).shift(self._count(args[1] if len(args) > 1 else 1, 0))
        if name == "change": return self._series(args[0]).diff(self._count(args[1] if len(args) > 1 else 1))
        if name == "returns": return self.bars["close"].pct_change(self._count(args[0]) if args else 1)
        if name in ("crosses_above", "crosses_below"):
            a, b = map(self._series, args)
            return (a > b) & (a.shift() <= b.shift()) if name == "crosses_above" else (a < b) & (a.shift() >= b.shift())
        if name in ("min", "max"): return (np.fmin if name == "min" else np.fmax)(*map(self._series, args)).where(self._series(args[0]).notna() & self._series(args[1]).notna())
        if name == "corr": return args[0].rolling(self._count(args[2], 2)).corr(args[1])
        if name == "beta":
            n = self._count(args[2], 2)
            return args[0].rolling(n).cov(args[1]) / args[1].rolling(n).var()
        if name == "iff": return self._series(args[1]).where(self._truth(args[0]), self._series(args[2]))
        return {"abs": np.abs, "log": np.log, "sqrt": np.sqrt, "sign": np.sign}[name](args[0])

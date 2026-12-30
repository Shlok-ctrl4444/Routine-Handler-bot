"""Checks price bars before they are saved, and says what is wrong with them. Nothing is filled in or invented: impossible bars are left out and counted."""
import numpy as np
import pandas as pd

MINUTES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
DAILY = ("1d", "1wk", "1mo")


def clean(bars: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """The usable bars, and a report."""
    report = {"received": len(bars)}
    bars = bars.sort_index()
    twice = bars.index.duplicated(keep="last")
    bars = bars[~twice]
    empty = bars[["open", "high", "low", "close"]].isna().any(axis=1)
    bars = bars[~empty]
    slack = bars["close"].abs() * 1e-6  # adjusted prices are rounded
    wrong = ((bars[["open", "high", "low", "close"]] <= 0).any(axis=1) | (bars["volume"] < 0) | (bars["high"] + slack < bars[["open", "close", "low"]].max(axis=1))
             | (bars["low"] - slack > bars[["open", "close", "high"]].min(axis=1)))
    bars = bars[~wrong]
    return bars, {**report, "duplicates": int(twice.sum()), "empty": int(empty.sum()), "impossible": int(wrong.sum())}


def missing_periods(index: pd.DatetimeIndex, timeframe: str, peers: pd.DatetimeIndex | None = None) -> list[dict]:
    """Gaps that look too long. Without an official holiday calendar this can't tell a holiday from a missing day, so only gaps of more than
    four working days count, unless `peers`, the days on which other instruments of the exchange traded, shows more."""
    if len(index) < 3:
        return []
    days = index.normalize().unique()
    gaps = []
    if timeframe == "1d" and peers is not None and len(peers):
        lost = peers[(peers > days[0]) & (peers < days[-1])].difference(days)
        gaps += [{"after": str(d.date()), "before": str(d.date()), "working_days": 1} for d in lost]
    limit = {"1wk": 9, "1mo": 45}.get(timeframe, 4)
    for a, b in zip(days[:-1], days[1:]):
        away = int(np.busday_count(a.date(), b.date())) - 1
        if away > limit:
            gaps.append({"after": str(a.date()), "before": str(b.date()), "working_days": away})
    return gaps


def report(bars: pd.DataFrame, cleaned: dict, timeframe: str, peers: pd.DatetimeIndex | None = None) -> dict:
    """What is known about the quality of a dataset, and a grade: good, fair or poor."""
    gaps = missing_periods(bars.index, timeframe, peers)
    change = bars["close"].pct_change().abs()
    jumps = change[change > (0.25 if timeframe in DAILY else 0.12)]
    quiet = int((bars["volume"] == 0).sum())
    short = 0
    if timeframe in MINUTES:
        per_day = bars.groupby(bars.index.normalize()).size()
        short = int((per_day.iloc[1:-1] < 0.8 * per_day.median()).sum()) if len(per_day) > 2 else 0
    thrown = cleaned.get("empty", 0) + cleaned.get("impossible", 0)
    share = (thrown + sum(g["working_days"] for g in gaps)) / max(1, len(bars))
    no_volume = quiet > 0.5 * len(bars)
    grade = "poor" if share > 0.05 or len(bars) < 30 else "fair" if share > 0.002 or len(jumps) or short or quiet > 0.02 * len(bars) else "good"
    notes = []
    if cleaned.get("duplicates"): notes.append(f"{cleaned['duplicates']} repeated bars were merged.")
    if thrown: notes.append(f"{thrown} bars had missing or impossible prices and were left out.")
    if gaps: notes.append(f"{len(gaps)} gaps look longer than a holiday, the longest {max(g['working_days'] for g in gaps)} working days.")
    if len(jumps): notes.append(f"{len(jumps)} very large moves, such as {jumps.index[0]:%d %b %Y}. They may be real, or a split that wasn't adjusted for.")
    if short: notes.append(f"{short} days have fewer bars than usual.")
    if no_volume: notes.append("There is no volume for most of it, so volume indicators mean nothing here.")
    elif quiet: notes.append(f"{quiet} bars have no volume.")
    return {"grade": grade, "notes": notes, "gaps": gaps[:50], "gap_count": len(gaps), "no_volume": no_volume, **{k: cleaned.get(k, 0) for k in ("duplicates", "empty", "impossible")}}

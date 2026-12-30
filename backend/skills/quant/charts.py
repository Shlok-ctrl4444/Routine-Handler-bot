"""Charts as Plotly figures. The page draws them; here is what is in them and how they look."""
import numpy as np
import pandas as pd

# In a fixed order. Checked for colour blindness on this surface. The seventh series and later go to another chart.
COLORS = ["#1ba3c6", "#c98500", "#9085e9", "#d95926", "#3987e5", "#d55181"]
UP, DOWN, INK, SOFT, GRID, PANEL = "#1fa971", "#e0574f", "#e6edf3", "#93a1ae", "#1a2129", "#0b0e11"
SEQUENTIAL = [[0, "#0d2a35"], [0.5, "#14708a"], [1, "#7fe3fa"]]
DIVERGING = [[0, "#b8443c"], [0.5, "#20272f"], [1, "#12748f"]]
MOST = 4000  # points of one line; more can't be seen


def plain(x) -> list:
    """Numbers and dates that fit into JSON."""
    if isinstance(x, pd.DatetimeIndex): return x.strftime("%Y-%m-%d" if (x == x.normalize()).all() else "%Y-%m-%d %H:%M").tolist()
    a = np.asarray(x)
    if a.dtype.kind in "fiu":
        a = a.astype(float)
        size = np.nanmax(np.abs(a)) if a.size and np.isfinite(a).any() else 1
        digits = 0 if size > 1e7 else 4 if size > 1 else 8
        return [None if not np.isfinite(v) else round(v, digits) for v in a.tolist()]
    return [None if v is None else v if isinstance(v, (int, float, str)) else str(v)[:19] for v in a.tolist()]


def thin(x: pd.Series) -> pd.Series:
    """Keeps the highest and lowest of each stretch, so that no spike disappears."""
    if len(x) <= MOST: return x
    groups = np.array_split(np.arange(len(x)), MOST // 2)
    values = x.to_numpy(float)
    keep = sorted({i for g in groups for part in [values[g]] if not np.isnan(part).all() for i in (g[np.nanargmin(part)], g[np.nanargmax(part)])} | {0, len(x) - 1})
    return x.iloc[keep]


def line(x: pd.Series, name: str, color: int | str = 0, row: int = 1, dash: str | None = None, fill: bool = False, width: float = 2, legend: bool = True) -> dict:
    x = thin(x); c = COLORS[color % len(COLORS)] if isinstance(color, int) else color
    return {"type": "scatter", "mode": "lines", "x": plain(x.index), "y": plain(x), "name": name, "line": {"color": c, "width": width, **({"dash": dash} if dash else {})}, "showlegend": legend,
            **({"fill": "tozeroy", "fillcolor": c + "2b"} if fill else {}), **axes(row)}


def axes(row: int) -> dict: return {} if row == 1 else {"yaxis": f"y{row}"}


def coarser(b: pd.DataFrame, most: int = 1500) -> tuple[pd.DataFrame, str]:
    """Longer candles when there are too many to see, and a note that says so."""
    if len(b) <= most: return b, ""
    n = int(np.ceil(len(b) / most)); g = np.arange(len(b)) // n
    out = b.groupby(g).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    out.index = b.index[::n]
    return out, f"Each candle joins {n} bars, because {len(b):,} would be too many to see. The numbers use all of them."


def candles(b: pd.DataFrame, name: str, kind: str = "candlestick") -> dict:
    return {"type": kind, "x": plain(b.index), **{k: plain(b[k]) for k in ("open", "high", "low", "close")}, "name": name,
            "increasing": {"line": {"color": UP, "width": 1}, **({"fillcolor": "rgba(0,0,0,0)"} if kind == "candlestick" else {})}, "decreasing": {"line": {"color": DOWN, "width": 1}, **({"fillcolor": DOWN} if kind == "candlestick" else {})}}


def volume(b: pd.DataFrame, row: int) -> dict:
    up = (b["close"] >= b["open"]).to_numpy()
    return {"type": "bar", "x": plain(b.index), "y": plain(b["volume"]), "name": "Volume", "marker": {"color": [UP + "80" if u else DOWN + "80" for u in up], "line": {"width": 0}}, "showlegend": False, **axes(row)}


def bars(x, y, name: str = "", color: int | str = 0, row: int = 1, **more) -> dict:
    return {"type": "bar", "x": plain(x), "y": plain(y), "name": name, "marker": {"color": COLORS[color] if isinstance(color, int) else color, "cornerradius": 3}, **axes(row), **more}


def histogram(x, name: str = "", bins: int = 60) -> dict:
    a = np.asarray(x, float); counts, edges = np.histogram(a[np.isfinite(a)], bins)
    return {"type": "bar", "x": plain((edges[1:] + edges[:-1]) / 2), "y": counts.tolist(), "width": float(edges[1] - edges[0]) * 0.92, "name": name, "marker": {"color": COLORS[0]}, "showlegend": bool(name)}


def dots(x, y, name: str = "", color: int | str = 0, text=None, size: int = 8, **more) -> dict:
    return {"type": "scatter", "mode": "markers", "x": plain(x), "y": plain(y), "name": name, "marker": {"color": COLORS[color] if isinstance(color, int) else color, "size": size, "line": {"color": PANEL, "width": 1}},
            **({"text": list(text)} if text is not None else {}), **more}


def heat(z, x, y, middle: bool = True, text: str = ".2f", limit: float | None = None) -> dict:
    z = np.asarray(z, float); top = limit or float(np.nanmax(np.abs(z))) or 1
    return {"type": "heatmap", "z": [plain(r) for r in z], "x": [str(v) for v in x], "y": [str(v) for v in y], "colorscale": DIVERGING if middle else SEQUENTIAL, "xgap": 2, "ygap": 2,
            **({"zmin": -top, "zmax": top, "zmid": 0} if middle else {}), **({"texttemplate": "%{z:" + text + "}", "textfont": {"color": "#f4f7fa"}} if z.size <= 260 else {}), "hovertemplate": "%{y}, %{x}: %{z:" + text + "}<extra></extra>",
            "colorbar": {"thickness": 10, "outlinewidth": 0, "tickformat": text}}


def box(groups: dict[str, np.ndarray]) -> list[dict]:
    return [{"type": "box", "y": plain(v[-6000:]), "name": k, "marker": {"color": COLORS[0], "size": 3}, "line": {"width": 1.5}, "showlegend": False} for k, v in groups.items()]


def level(y: float, row: int = 1, color: str = SOFT) -> dict:
    return {"type": "line", "xref": "paper", "x0": 0, "x1": 1, "yref": "y" if row == 1 else f"y{row}", "y0": y, "y1": y, "line": {"color": color, "width": 1, "dash": "dot"}}


def figure(traces: list[dict], titles: list[str] | str = "", heights: list[float] | None = None, x_title: str = "", shapes=(), formats: list[str] | None = None, dates: bool = True, daily: bool = False,
           logs: bool = False, basis: str = "") -> dict:
    """Rows above each other that share their dates. Every row has one scale of its own. `basis` is written on the chart when it doesn't show what really happened."""
    titles = [titles] if isinstance(titles, str) else titles
    heights = heights or [1.0] * len(titles); gap = 0.035
    free = 1 - gap * (len(heights) - 1); top, layout = 1.0, {}
    for i, (h, t) in enumerate(zip(heights, titles)):
        size = free * h / sum(heights)
        layout["yaxis" if i == 0 else f"yaxis{i + 1}"] = {"domain": [max(0, top - size), top], "title": {"text": t, "font": {"size": 11}}, "gridcolor": GRID, "zerolinecolor": GRID, "automargin": True, "side": "right" if dates else "left",
                                                          **({"tickformat": formats[i]} if formats and formats[i] else {}), **({"type": "log"} if logs and i == 0 else {})}
        top -= size + gap
    last = "y" if len(titles) == 1 else f"y{len(titles)}"
    layout["xaxis"] = {"anchor": last, "gridcolor": GRID, "zeroline": False, "title": {"text": x_title}, "automargin": True, "rangeslider": {"visible": False},
                       **({"type": "date", "showspikes": True, "spikemode": "across", "spikethickness": 1, "spikecolor": SOFT, "spikedash": "solid", **({"rangebreaks": [{"bounds": ["sat", "mon"]}]} if daily else {})} if dates else {})}
    if not dates and traces and all(isinstance(v, str) for v in traces[0].get("x") or [0]): layout["xaxis"]["type"] = "category"
    layout.update({"shapes": list(shapes), "hovermode": "x unified" if dates else "closest", "bargap": 0.12, "paper_bgcolor": PANEL, "plot_bgcolor": PANEL, "font": {"color": SOFT, "size": 12},
                   "legend": {"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0, "font": {"color": INK}}, "margin": {"l": 14, "r": 14, "t": 34, "b": 30}, "colorway": COLORS,
                   "height": 340 + 105 * (len(titles) - 1)})
    if basis: layout["annotations"] = [{"text": basis, "xref": "paper", "yref": "paper", "x": 0.01, "y": 0.99, "xanchor": "left", "yanchor": "top", "showarrow": False, "font": {"size": 11, "color": "#f0b84a"}}]
    return {"data": traces, "layout": layout}

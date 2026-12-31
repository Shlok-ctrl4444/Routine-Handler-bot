"""QUANT's own files: price bars as Parquet, read and written by DuckDB, and a small SQLite file for what is known about them, experiments and strategies.

    data/quant/bars/<provider>/<exchange>/<timeframe>/<adjustment>/<symbol>.parquet
    data/quant/quant.db

Kronos's and APPOLO's databases are never opened here.
"""
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

try: import duckdb
except ImportError: duckdb = None  # on the phone, where the bars are kept in NumPy's files instead

COLUMNS = ["open", "high", "low", "close", "volume"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (id TEXT PRIMARY KEY, symbol TEXT NOT NULL, name TEXT NOT NULL, exchange TEXT NOT NULL, provider TEXT NOT NULL, timeframe TEXT NOT NULL,
    adjustment TEXT NOT NULL, currency TEXT NOT NULL, timezone TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL, rows INTEGER NOT NULL,
    fetched TEXT NOT NULL, quality TEXT NOT NULL, version TEXT NOT NULL, source TEXT NOT NULL, path TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS downloads (id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, at TEXT NOT NULL, asked TEXT NOT NULL, received INTEGER NOT NULL, added INTEGER NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS experiments (id INTEGER PRIMARY KEY, at TEXT NOT NULL, name TEXT NOT NULL, do TEXT NOT NULL, args TEXT NOT NULL, facts TEXT NOT NULL, result TEXT NOT NULL,
    data TEXT NOT NULL, versions TEXT NOT NULL, kept INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS strategies (name TEXT PRIMARY KEY, spec TEXT NOT NULL, at TEXT NOT NULL);
"""
FORGET_AFTER = 60  # runs that weren't kept


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def safe(part: str) -> str:
    """A symbol such as ^NSEI or M&M.NS as a file name that every system accepts, and that no other symbol gets."""
    plain = re.sub(r"[^A-Za-z0-9.\-]", "_", part).strip(".") or "_"
    return plain if plain == part and plain.upper() not in ("CON", "PRN", "AUX", "NUL") else f"{plain}-{hashlib.sha1(part.encode()).hexdigest()[:6]}"


class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        (self.folder / "bars").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.folder / "quant.db", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.duck = duckdb.connect() if duckdb else None
        if self.duck: self.duck.execute("SET memory_limit='512MB'; SET threads=2; SET preserve_insertion_order=true")

    # Price bars
    def all(self) -> list[dict]:
        return [self._meta(row) for row in self.db.execute("SELECT * FROM datasets ORDER BY symbol, timeframe, provider")]

    def meta(self, id: str) -> dict | None:
        row = self.db.execute("SELECT * FROM datasets WHERE id = ?", (id,)).fetchone()
        return self._meta(row) if row else None

    @staticmethod
    def _meta(row) -> dict:
        return {**dict(row), "quality": json.loads(row["quality"])}

    def read(self, id: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
        row = self.db.execute("SELECT path FROM datasets WHERE id = ?", (id,)).fetchone()
        if not row or not (self.folder / row["path"]).exists():
            raise KeyError(id)
        if row["path"].endswith(".npz"):
            with np.load(self.folder / row["path"]) as saved:
                frame = pd.DataFrame({c: saved[c] for c in COLUMNS}, pd.DatetimeIndex(saved["ts"], name="ts"))
            return frame.loc[start:end]
        where, values = ["TRUE"], [str(self.folder / row["path"])]
        for sign, value in ((">=", start), ("<=", end)):
            if value:
                where.append(f"ts {sign} CAST(? AS TIMESTAMP)")
                values.append(f"{value} 23:59:59" if sign == "<=" and len(value) == 10 else value)
        frame = self.duck.execute(f"SELECT * FROM read_parquet(?) WHERE {' AND '.join(where)} ORDER BY ts", values).df()
        return frame.set_index("ts")

    def write(self, meta: dict, bars: pd.DataFrame, asked: str, received: int, added: int, note: str = "") -> dict:
        """Saves all of a dataset's bars. The old file stays until the new one is complete."""
        path = Path("bars", *(safe(meta[k]) for k in ("provider", "exchange", "timeframe", "adjustment")), safe(meta["symbol"]) + (".parquet" if self.duck else ".npz"))
        target = self.folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        frame = bars[COLUMNS].astype("float64").rename_axis("ts").reset_index()
        frame["ts"] = frame["ts"].astype("datetime64[us]")
        if self.duck:
            self.duck.register("incoming", frame)
            try: self.duck.execute("COPY (SELECT * FROM incoming ORDER BY ts) TO '%s' (FORMAT PARQUET, COMPRESSION ZSTD)" % str(part).replace("'", "''"))
            finally: self.duck.unregister("incoming")
        else:
            with open(part, "wb") as file: np.savez_compressed(file, **{c: frame.sort_values("ts")[c].to_numpy() for c in ["ts", *COLUMNS]})
        os.replace(part, target)
        version = hashlib.sha256(pd.util.hash_pandas_object(frame, index=False).values.tobytes()).hexdigest()[:12]
        full = {**meta, "first": str(bars.index[0]), "last": str(bars.index[-1]), "rows": len(bars), "fetched": now(), "version": version, "path": path.as_posix(),
                "quality": json.dumps(meta["quality"])}
        names = [r[1] for r in self.db.execute("PRAGMA table_info(datasets)")]
        self.db.execute(f"INSERT OR REPLACE INTO datasets ({','.join(names)}) VALUES ({','.join('?' * len(names))})", [full[n] for n in names])
        self.db.execute("INSERT INTO downloads (dataset, at, asked, received, added, note) VALUES (?,?,?,?,?,?)", (meta["id"], now(), asked, received, added, note))
        return self.meta(meta["id"])

    def history(self, id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT at, asked, received, added, note FROM downloads WHERE dataset = ? ORDER BY id DESC LIMIT 200", (id,))]

    def remove(self, id: str):
        if row := self.db.execute("SELECT path FROM datasets WHERE id = ?", (id,)).fetchone():
            (self.folder / row["path"]).unlink(missing_ok=True)
            self.db.execute("DELETE FROM datasets WHERE id = ?", (id,))

    # Experiments
    def log(self, name: str, do: str, args: dict, facts: dict, result: dict, data: list, versions: dict) -> int:
        id = self.db.execute("INSERT INTO experiments (at, name, do, args, facts, result, data, versions) VALUES (?,?,?,?,?,?,?,?)",
                             (now(), name, do, *(json.dumps(x) for x in (args, facts, result, data, versions)))).lastrowid
        self.db.execute("DELETE FROM experiments WHERE kept = 0 AND id <= (SELECT id FROM experiments WHERE kept = 0 ORDER BY id DESC LIMIT 1 OFFSET ?)", (FORGET_AFTER,))
        return id

    def experiments(self) -> list[dict]:
        return [{**dict(r), "kept": bool(r["kept"]), "data": json.loads(r["data"])} for r in
                self.db.execute("SELECT id, at, name, do, data, kept FROM experiments ORDER BY kept DESC, id DESC LIMIT 200")]

    def experiment(self, id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM experiments WHERE id = ?", (id,)).fetchone()
        return row and {**dict(row), "kept": bool(row["kept"]), **{k: json.loads(row[k]) for k in ("args", "facts", "result", "data", "versions")}}

    def keep(self, id: int, name: str = "", kept: bool = True):
        self.db.execute("UPDATE experiments SET kept = ?, name = CASE WHEN ? = '' THEN name ELSE ? END WHERE id = ?", (int(kept), name, name, id))

    def forget(self, id: int):
        self.db.execute("DELETE FROM experiments WHERE id = ?", (id,))

    # Strategies
    def strategies(self) -> dict[str, dict]:
        return {r["name"]: json.loads(r["spec"]) for r in self.db.execute("SELECT name, spec FROM strategies ORDER BY name")}

    def save_strategy(self, name: str, spec: dict | None):
        if spec is None:
            self.db.execute("DELETE FROM strategies WHERE name = ?", (name,))
        else:
            self.db.execute("INSERT OR REPLACE INTO strategies VALUES (?,?,?)", (name, json.dumps(spec), now()))

    def close(self):
        if self.duck: self.duck.close()
        self.db.close()

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("statsmodels", reason="QUANT's packages aren't installed")
pytest.importorskip("duckdb", reason="QUANT's packages aren't installed")

from backend.skills.quant.engine import Engine  # noqa: E402
from backend.skills.quant.providers import Fetched, ProviderError, exchange_of  # noqa: E402
from backend.skills.quant.store import Store  # noqa: E402


def made_up(seed: int, start="2018-01-01", end="2025-12-31") -> pd.DataFrame:
    """Prices from a random number generator, for the tests only."""
    rng, days = np.random.default_rng(seed), pd.bdate_range(start, end)
    close = 1000 * np.exp(np.cumsum(rng.standard_t(4, len(days)) * 0.01 + 0.0003))
    open_ = np.r_[1000, close[:-1]] * (1 + rng.normal(0, 0.002, len(days)))
    high, low = np.maximum(open_, close) * (1 + abs(rng.normal(0, 0.004, len(days)))), np.minimum(open_, close) * (1 - abs(rng.normal(0, 0.004, len(days))))
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": rng.lognormal(13, 0.5, len(days)).round()}, days)


class FakeProvider:
    id, name, needs_key = "yahoo", "Test provider", False
    adjustments = {True: "splits and dividends", False: "splits only"}

    def __init__(self): self.calls, self.scale, self.down = [], 1.0, False

    def bars(self, symbol, timeframe, start, end, adjusted, key=""):
        self.calls.append((symbol, str(start), str(end)))
        if self.down: raise ProviderError("The provider is down.")
        if "NOSUCH" in symbol: raise ProviderError(f"No prices for {symbol}.")
        bars = made_up(sum(map(ord, symbol)))
        bars[["open", "high", "low", "close"]] *= self.scale
        return Fetched(bars.loc[str(start):str(end)], symbol, exchange_of(symbol), "INR" if exchange_of(symbol) != "US" else "USD", "Asia/Kolkata", "made up for tests")


@pytest.fixture
def bars(): return made_up(1)


@pytest.fixture
def provider(): return FakeProvider()


@pytest.fixture
def engine(tmp_path, provider):
    e = Engine(Store(tmp_path / "quant"), providers={"yahoo": provider})
    yield e
    e.store.close()

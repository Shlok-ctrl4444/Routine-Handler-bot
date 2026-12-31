"""What runs in the browser's worker inside the phone app (see in_page.py). frontend/src/quant/pocket.worker.ts calls `start` once and `take` for every request."""
import json
import os
import warnings

from backend.skills.quant import providers
from backend.skills.quant.desk import Desk

LATER = frozenset(("statsmodels", "arch", "duckdb"))  # large, so they are only loaded when something needs them
desk: Desk | None = None


class Web:
    """The little of httpx that a provider uses."""

    def __init__(self, get): self._get = get

    def get(self, url: str, **_):
        status, body = self._get(url)
        if status == 599: raise OSError
        return Answer(status, body)


class Answer:
    def __init__(self, status: int, body: bytes): self.status_code, self.content = status, body
    def json(self): return json.loads(self.content)


def start(folder: str, send, get):
    """send(text) gives a line back, and get(url) reads an address through the app, as (status, bytes)."""
    global desk
    os.environ["ARCH_NO_NUMBA"] = "1"
    warnings.filterwarnings("ignore")
    fetch = lambda url: (lambda found: (int(found[0]), bytes(found[1])))(get(url))
    providers.PROVIDERS.update(yahoo=providers.YahooChart(fetch), upstox=providers.Upstox(Web(fetch)))
    desk = Desk(folder, lambda message: send(json.dumps(message, allow_nan=False, separators=(",", ":"))))
    desk.later = LATER


def take(line: str) -> str:
    """Returns the package to load before trying again, or nothing."""
    return desk.handle(json.loads(line)) or ""

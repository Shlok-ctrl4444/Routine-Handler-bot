"""QUANT on the phone. Android has no SciPy or DuckDB for the app's own Python, so the calculations run in the app's page, in a worker of the browser
with the same packages compiled for it (Pyodide). This is that worker as seen from the app: it starts it, asks it and stops it, and gets prices from the internet for it.

frontend/src/quant/pocket.ts is the page's side, and pocket.py what runs in the worker.
"""
import asyncio
import json
from urllib.parse import urlsplit

from backend.skills.framework import SkillError
from backend.skills.quant.skill import START_SECONDS, Worker

HOSTS = {"query1.finance.yahoo.com": "", "api.upstox.com": "upstox", "assets.upstox.com": ""}  # what the worker may read, and whose key goes with it
MOST = 40 * 1024 * 1024


class PageWorker(Worker):
    rest_seconds = 60  # it lives in the memory of the page, which Android watches

    def __init__(self, send, key=lambda provider: ""):
        """send(page, message) reaches a page, and key(provider) is a price provider's key, which the worker itself never sees."""
        super().__init__(None)
        self.send, self.key, self.page, self.home, self.ready = send, key, None, None, False

    @property
    def awake(self) -> bool: return self.ready

    async def start(self):
        async with self.starting:
            if self.ready and self.home == self.page: return
            if self.ready: await self.stop()  # it is in a page that isn't used any more
            if not self.page: raise SkillError("Open Kronos to use QUANT.")
            self.home = self.page
            ready = asyncio.get_running_loop().create_future(); self.waiting[0] = (ready, None)
            self.send(self.home, {"do": "start"})
            try: await asyncio.wait_for(ready, START_SECONDS); self.ready = True
            except asyncio.TimeoutError:
                await self.stop()
                raise SkillError("QUANT didn't start in time. Close other apps and try again.") from None
            except SkillError:
                await self.stop()
                raise

    async def ask(self, do: str, args: dict, say=None, keys: dict | None = None):
        return await super().ask(do, args, say, {k: "kept in the app" for k in keys or {}})

    async def _give(self, line: str): self.send(self.home, {"do": "ask", "line": line})

    async def take(self, page: str, message: dict):
        """What the page's worker said."""
        if page != self.home: return
        if message.get("stopped"):
            self.ready = False
            self._give_up(str(message["stopped"])[:300])
        elif isinstance(message.get("line"), str): await self._take(json.loads(message["line"]))

    def lost(self, page: str):
        """The page is gone, and its worker with it."""
        if page == self.home: self.ready, self.home = False, None; self._give_up("QUANT was closed.")
        if page == self.page: self.page = None

    async def stop(self):
        if self.home: self.send(self.home, {"do": "stop"})
        self.ready = False
        self._give_up("QUANT's calculations were stopped. Ask again to start them.")

    def outside(self, url: str, http=None) -> tuple[int, bytes]:
        """Reads one address for the worker. Called from a thread of the app's, never from the event loop."""
        import httpx
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in HOSTS: return 403, b""
        headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
        if provider := HOSTS[parts.netloc]: headers["Authorization"] = f"Bearer {self.key(provider)}"
        try:
            with (http or httpx).stream("GET", url, headers=headers, timeout=25) as answer:
                body = b""
                for piece in answer.iter_bytes():
                    body += piece
                    if len(body) > MOST: return 413, b""
                return answer.status_code, body
        except httpx.HTTPError: return 599, b""  # nothing could be reached

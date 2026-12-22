"""The assistant's backend: one page, one WebSocket.

    .venv\\Scripts\\python -m backend.main [--no-browser]
"""
import asyncio
import os
import sys
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from backend.brain.model import ROOT, LocalModel, ModelError
from backend.brain.prompt import build
from backend.memory.store import Store

PORT = int(os.environ.get("ASSISTANT_PORT", 8780))
MAX_MESSAGE = 4000
# 5173 is the Vite development server.
ORIGINS = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (PORT, 5173)}


class Chat:
    """One open page. Runs at most one answer at a time."""

    def __init__(self, socket: WebSocket, store: Store, model, turn: asyncio.Lock):
        self.socket, self.store, self.model, self.turn = socket, store, model, turn
        self.answer: asyncio.Task | None = None

    async def send(self, **message):
        try:
            await self.socket.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            pass  # the page has closed; the answer is still saved

    async def stop(self):
        if self.answer and not self.answer.done():
            self.answer.cancel()
            await asyncio.wait([self.answer])

    async def show_history(self):
        self.conversation = self.store.current_conversation()
        await self.send(type="history", messages=self.store.messages(self.conversation))

    async def reply(self):
        conversation, text = self.conversation, ""
        await self.send(type="state", state="thinking")
        try:
            async with self.turn:  # the model answers one page at a time
                async for piece in self.model.reply(build(self.store.messages(conversation), datetime.now())):
                    text += piece
                    await self.send(type="token", text=piece)
        except asyncio.CancelledError:
            message = self.store.add(conversation, "assistant", text, stopped=True) if text else None
            await self.send(type="done", message=message)
        except ModelError as error:
            message = self.store.add(conversation, "assistant", text, stopped=True) if text else None
            await self.send(type="done", message=message)
            await self.send(type="error", text=f"{error} Try again, or restart the assistant.")
        else:
            await self.send(type="done", message=self.store.add(conversation, "assistant", text))
        await self.send(type="state", state="idle")

    async def run(self):
        await self.show_history()
        await self.send(type="state", state="idle")
        try:
            while True:
                message = await self.socket.receive_json()
                kind = message.get("type") if isinstance(message, dict) else None
                if kind == "text":
                    text = str(message.get("text", "")).strip()
                    if not text:
                        continue
                    if len(text) > MAX_MESSAGE:
                        await self.send(type="error", text=f"Please keep messages under {MAX_MESSAGE} characters.")
                        continue
                    await self.stop()
                    await self.send(type="message", message=self.store.add(self.conversation, "user", text))
                    self.answer = asyncio.create_task(self.reply())
                elif kind == "stop":
                    await self.stop()
                elif kind == "new":
                    await self.stop()
                    if self.store.messages(self.conversation):
                        self.store.new_conversation()
                    await self.show_history()
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            await self.stop()


def create_app(store: Store, model) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        try:
            await model.start()
            yield
        finally:
            await model.close()
            store.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    turn = asyncio.Lock()

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        # Browsers always send Origin, so this keeps other websites from reading the chat.
        if socket.headers.get("origin") not in ORIGINS:
            await socket.close(1008)
            return
        await socket.accept()
        await Chat(socket, store, model, turn).run()

    page = ROOT / "frontend/dist"
    if page.exists():
        app.mount("/", StaticFiles(directory=page, html=True))
    return app


def main():
    url = f"http://127.0.0.1:{PORT}/"
    store = Store(os.environ.get("ASSISTANT_DB", ROOT / "data/assistant.db"))
    server = uvicorn.Server(uvicorn.Config(
        create_app(store, LocalModel(url=os.environ.get("ASSISTANT_MODEL_URL"))),
        host="127.0.0.1", port=PORT, log_level="warning"))

    async def run():
        serving = asyncio.create_task(server.serve())
        while not server.started and not serving.done():
            await asyncio.sleep(0.1)
        if server.started:
            print(f"Ready: {url}\nClose this window or press Ctrl+C to stop.", flush=True)
            if "--no-browser" not in sys.argv:
                webbrowser.open(url)
        await serving

    print("Loading the model...", flush=True)
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()

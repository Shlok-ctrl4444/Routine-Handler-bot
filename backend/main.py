"""The assistant's backend: one page, one WebSocket.

    .venv\\Scripts\\python -m backend.main [--voice] [--no-browser]
"""
import asyncio
import os
import sys
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.staticfiles import StaticFiles

from backend.appolo.companion import Companion
from backend.brain.cloud import Cloud
from backend.brain.model import ROOT, LocalModel
from backend.chat import Chat, keep_calendar_fresh, keep_checking
from backend.memory.store import Store
from backend.skills.framework import Line, Registry
from backend.skills.registry import for_laptop
from backend.skills.routine.calendar import Calendar
from backend.skills.routine.data import Routine
from backend.skills.routine.skill import RoutineSkill
from backend.voice.sarvam import Sarvam
from backend.voice.voice import LocalVoice

PORT = int(os.environ.get("ASSISTANT_PORT", 8780))
# 5173 is the Vite development server.
ORIGINS = {f"http://{host}:{port}" for host in ("127.0.0.1", "localhost") for port in (PORT, 5173)}


def create_app(store: Store, model, voice=None, calendar_http=None, cloud: Cloud | None = None, sarvam: Sarvam | None = None, appolo: Companion | None = None,
               skills: Registry | None = None) -> FastAPI:
    data = Routine(store.db)
    skill, calendar = RoutineSkill(data, model), Calendar(data, calendar_http)
    cloud, sarvam = cloud or Cloud(data), sarvam or Sarvam(data)
    if appolo:
        appolo.cloud = appolo.readers.cloud = cloud
    pages: set[Chat] = set()

    @asynccontextmanager
    async def lifespan(app):
        try:
            await model.start()
            await skill.warm_up()
            if voice:
                await asyncio.to_thread(voice.load)
            loops = [asyncio.create_task(keep_checking(skill, pages)), asyncio.create_task(keep_calendar_fresh(calendar, pages))]
            yield
            for loop in loops:
                loop.cancel()
        finally:
            if skills:
                await skills.close()
            await calendar.close()
            await cloud.close()
            await sarvam.close()
            await model.close()
            if appolo:
                await asyncio.to_thread(appolo.close)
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
        await Chat(socket, store, model, voice, skill, calendar, cloud, turn, pages, sarvam, appolo, skills).run()

    @app.websocket("/skills")
    async def use_skills(socket: WebSocket):
        if not skills or socket.headers.get("origin") not in ORIGINS:
            await socket.close(1008)
            return
        await socket.accept()
        await Line(socket, skills).run()

    page = ROOT / os.environ.get("ASSISTANT_PAGE", "frontend/dist")
    if page.exists():
        app.mount("/", StaticFiles(directory=page, html=True))
    return app


def main():
    url = f"http://127.0.0.1:{PORT}/"
    path = Path(os.environ.get("ASSISTANT_DB", ROOT / "data/assistant.db"))
    store = Store(path)
    store.look_after()
    model = LocalModel(port=PORT + 1, url=os.environ.get("ASSISTANT_MODEL_URL"))
    server = uvicorn.Server(uvicorn.Config(
        create_app(store, model, LocalVoice(ROOT / "models") if "--voice" in sys.argv else None, appolo=Companion(path.parent, Routine(store.db), model=model),
                   skills=for_laptop(path.parent)),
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

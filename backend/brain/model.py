"""Runs llama.cpp's server and streams replies from it."""
import asyncio
import json
import os
import subprocess
from pathlib import Path
from typing import AsyncIterator

import httpx

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "tools/llama/llama-server.exe"
# Any chat model in GGUF format works. Check a new one with backend/tests/eval_routine.py.
MODEL = ROOT / os.environ.get("ASSISTANT_MODEL", "models/Qwen3.5-4B-Q4_K_M.gguf")
# Loads the model once (not a second copy next to the file) and keeps few old prompts: 3.4 GB instead of 5 GB.
LOW_MEMORY = ["-lm", "none", "-cram", "0", "-ctxcp", "4"]


class ModelError(Exception):
    pass


class LocalModel:
    def __init__(self, port: int = 8781, url: str | None = None):
        """With url, use a model server that is already running instead of starting one."""
        self.port, self.owned = port, url is None
        self.http = httpx.AsyncClient(base_url=url or f"http://127.0.0.1:{port}", timeout=httpx.Timeout(10, read=120))
        self.process: subprocess.Popen | None = None

    async def start(self):
        if self.owned:
            for file in (SERVER, MODEL):
                if not file.exists():
                    raise ModelError(f"Missing {file}. See the README for where to get it.")
            # Settings from phase 1: processor only, 4 threads, thinking off.
            # Three slots, so picking an action, chatting and APPOLO's reading each keep their own prompt ready.
            self.process = subprocess.Popen(
                [str(SERVER), "-m", str(MODEL), "-c", "12288", "-np", "3", "-t", "4", "-ngl", "0", "--device", "none",
                 "--host", "127.0.0.1", "--port", str(self.port), "--reasoning-budget", "0", "--jinja", *LOW_MEMORY],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(240):
            if self.process and self.process.poll() is not None:
                raise ModelError(f"The model server stopped while starting. Is port {self.port} in use?")
            try:
                if (await self.http.get("/health")).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            await asyncio.sleep(0.25)
        raise ModelError("The model did not load within a minute.")

    async def reply(self, messages: list[dict]) -> AsyncIterator[str]:
        body = {"messages": messages, "max_tokens": 600, "temperature": 0.6, "stream": True, "id_slot": 0,
                "chat_template_kwargs": {"enable_thinking": False}}
        try:
            async with self.http.stream("POST", "/v1/chat/completions", json=body) as response:
                if response.status_code != 200:
                    raise ModelError(f"The model server answered with status {response.status_code}.")
                async for line in response.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    choices = json.loads(line[6:]).get("choices")
                    if choices and (piece := choices[0]["delta"].get("content")):
                        yield piece
        except httpx.HTTPError as error:
            raise ModelError("The model server is not answering.") from error

    async def complete(self, messages: list[dict], grammar: str, max_tokens: int, slot: int = 1) -> str:
        """A short answer in a fixed format, used for picking actions."""
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": 0, "grammar": grammar, "id_slot": slot,
                "chat_template_kwargs": {"enable_thinking": False}}
        try:
            response = await self.http.post("/v1/chat/completions", json=body)
            if response.status_code != 200:
                raise ModelError(f"The model server answered with status {response.status_code}.")
            return response.json()["choices"][0]["message"]["content"]
        except httpx.HTTPError as error:
            raise ModelError("The model server is not answering.") from error

    async def extract(self, messages: list[dict], grammar: str, max_tokens: int) -> str:
        """The same for APPOLO, with its own slot so that Kronos's prompts stay ready."""
        return await self.complete(messages, grammar, max_tokens, slot=2)

    async def close(self):
        await self.http.aclose()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            await asyncio.to_thread(self.process.wait, 20)

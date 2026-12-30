"""The optional cloud model for ordinary conversation. Off until the user turns it on; the local model answers whenever it can't.

The key is kept in the system's password store. It is never sent to the page, saved in the database or written to a log.
"""
import asyncio
import json
import re
import time
from typing import AsyncIterator

import httpx

from backend.brain.model import ModelError
from backend.skills.routine.data import Routine

# Everything about the provider is here. Any service with an OpenAI-style API can take its place.
NAME = "Groq"
URL = "https://api.groq.com/openai/v1"
MODEL = "openai/gpt-oss-120b"
SMALL_MODEL = "openai/gpt-oss-20b"  # picks actions on the phone; it has its own free limit
OPTIONS = {"max_completion_tokens": 1500, "temperature": 0.8, "reasoning_effort": "low", "include_reasoning": False}
KEY = re.compile(r"gsk_[A-Za-z0-9]{20,200}")


class CloudError(Exception):
    """Its text is shown to the user."""


class PasswordStore:
    """Windows Credential Manager, or the same thing on another system."""
    SERVICE = "Routine assistant"  # the name from before Kronos; changing it would lose the saved key

    def __init__(self, provider: str = NAME):
        self.provider = provider

    def get(self) -> str:
        import keyring
        return keyring.get_password(self.SERVICE, self.provider) or ""

    def put(self, key: str):
        import keyring
        if key:
            keyring.set_password(self.SERVICE, self.provider, key)
        elif keyring.get_password(self.SERVICE, self.provider):
            keyring.delete_password(self.SERVICE, self.provider)


class Cloud:
    def __init__(self, data: Routine, http: httpx.AsyncClient | None = None, passwords=None):
        self.data, self.passwords = data, passwords or PasswordStore()
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(8, read=20))
        self.problem, self.left = "", None
        self.wait_until = 0.0  # after reaching a limit
        try:
            self.key = self.passwords.get()
        except Exception:  # each system's password store has its own errors
            self.key, self.problem = "", "I couldn't open this computer's password store."

    @property
    def on(self) -> bool:
        return bool(self.key) and self.data.get("cloud") == "on"

    @property
    def shares(self) -> bool:
        """Whether it may see the routine, tasks and saved facts."""
        return self.data.get("cloud_shares") == "on"

    def state(self) -> dict:
        return {"name": NAME, "connected": bool(self.key), "on": self.on, "shares": self.shares, "left": self.left, "problem": self.problem}

    async def connect(self, key: str):
        """Checks and saves the key. The switch stays as it was, which is off at first."""
        key = str(key).strip()
        if not KEY.fullmatch(key):
            raise CloudError(f"That isn't a {NAME} key. It starts with gsk_.")
        try:
            response = await self.http.get(f"{URL}/models", headers={"Authorization": f"Bearer {key}"})
        except httpx.HTTPError:
            raise CloudError(f"I couldn't reach {NAME}. Check the internet connection.") from None
        if response.status_code != 200:
            raise CloudError(self._explain(response))
        try:
            await asyncio.to_thread(self.passwords.put, key)
        except Exception:
            raise CloudError("I couldn't save the key in this computer's password store.") from None
        self.key, self.problem, self.wait_until = key, "", 0.0

    async def forget(self):
        self.turn("off", "off")
        try:
            await asyncio.to_thread(self.passwords.put, "")
        except Exception:
            raise CloudError("I couldn't remove the key from this computer's password store.") from None
        self.key, self.problem, self.left = "", "", None

    def turn(self, on: str | None = None, shares: str | None = None):
        for name, value in (("cloud", on), ("cloud_shares", shares)):
            if value in ("on", "off"):
                self.data.put(name, value)
        self.problem, self.wait_until = "", 0.0

    def may_see(self, history: list[dict]) -> list[dict]:
        """Without permission to share, only the new message and what was already said with the cloud model."""
        if self.shares:
            return history
        seen = []
        for question, answer in zip(history[:-1], history[1:]):
            if question["role"] == "user" and answer["role"] == "assistant" and answer.get("source") == "cloud":
                seen += [question, answer]
        return [*seen, history[-1]]

    async def reply(self, messages: list[dict]) -> AsyncIterator[str]:
        """Raises CloudError when nothing arrived, so the local model can answer instead."""
        if time.monotonic() < self.wait_until:
            raise CloudError(self.problem)
        started = False
        try:
            async with self.http.stream("POST", f"{URL}/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                                        json={"model": MODEL, "messages": messages, "stream": True, **OPTIONS}) as response:
                left = response.headers.get("x-ratelimit-remaining-requests", "")
                self.left = int(left) if left.isdigit() else self.left
                if response.status_code != 200:
                    raise CloudError(self._explain(response))
                async for line in response.aiter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    part = json.loads(line[6:])
                    if part.get("error"):
                        raise CloudError(f"{NAME} stopped with an error.")
                    choices = part.get("choices")
                    if choices and (piece := choices[0].get("delta", {}).get("content")):
                        started = True
                        yield piece
            if not started:
                raise CloudError(f"{NAME} sent an empty answer.")
            self.problem = ""
        except (httpx.HTTPError, ValueError, CloudError) as error:  # never logged or chained: a request holds the key
            self.problem = str(error) if isinstance(error, CloudError) else f"I couldn't reach {NAME}."
            if started:
                raise ModelError(f"The connection to {NAME} was lost.") from None
            raise CloudError(self.problem) from None

    async def complete(self, messages: list[dict], max_tokens: int) -> str:
        """A short answer in one piece, for picking actions. Raises CloudError; the caller has another way to answer."""
        if time.monotonic() < self.wait_until:
            raise CloudError(self.problem)
        try:
            response = await self.http.post(f"{URL}/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                                            json={"model": SMALL_MODEL, "messages": messages, "temperature": 0, "reasoning_effort": "low",
                                                  "include_reasoning": False, "max_completion_tokens": max_tokens + 500})  # it thinks first
            if response.status_code != 200:
                wait = self.wait_until
                problem = self._explain(response)
                self.wait_until = wait  # the chat model's limit is counted separately
                raise CloudError(problem)
            return response.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):  # never logged or chained: a request holds the key
            raise CloudError(f"I couldn't reach {NAME}.") from None

    async def structured(self, messages: list[dict], name: str, schema: dict) -> str:
        """JSON that follows a schema, for APPOLO's understanding step. Raises CloudError; the caller has another way to understand."""
        if time.monotonic() < self.wait_until:
            raise CloudError(self.problem)
        try:
            response = await self.http.post(f"{URL}/chat/completions", headers={"Authorization": f"Bearer {self.key}"},
                                            json={"model": MODEL, "messages": messages, "temperature": 0, "reasoning_effort": "low", "include_reasoning": False, "max_completion_tokens": 1800,
                                                  "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}})
            if response.status_code != 200:
                self.problem = self._explain(response)
                raise CloudError(self.problem)
            return response.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):  # never logged or chained: a request holds the key
            raise CloudError(f"I couldn't reach {NAME}.") from None

    def _explain(self, response: httpx.Response) -> str:
        status = response.status_code
        if status in (401, 403):
            return f"{NAME} didn't accept the key. Create a new one and connect again."
        if status == 429:
            try:
                wait = float(response.headers.get("retry-after", 60))
            except ValueError:
                wait = 60
            self.wait_until = time.monotonic() + min(wait, 3600)
            return f"The free {NAME} limit is reached for now."
        if status == 413:
            return f"That was too long for {NAME}'s free limit."
        return f"{NAME} isn't answering properly right now (status {status})."

    async def close(self):
        await self.http.aclose()

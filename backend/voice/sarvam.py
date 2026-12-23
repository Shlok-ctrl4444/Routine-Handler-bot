"""The optional Indian English voice from Sarvam. Used by the laptop and the phone app; their own voice speaks whenever it can't.

The key is kept in the system's password store. It is never sent to the page, saved in the database or written to a log.
"""
import asyncio
import re
import time
from typing import AsyncIterator

import httpx

from backend.brain.cloud import CloudError, PasswordStore
from backend.skills.routine.data import Routine
from backend.voice.voice import SPEAKING_RATE

NAME = "Sarvam"
URL = "https://api.sarvam.ai/text-to-speech/stream"
MODEL = "bulbul:v4-flash"
RUPEES = 20 / 10_000  # for each character, before tax
VOICES = {"shubh_enhi_companion": "Shubh, low and lively", "dev_en_conversational": "Dev, conversational", "shubh_en_narration": "Shubh, storyteller"}
KEY = re.compile(r"[\w-]{16,200}", re.ASCII)
FIRST, NEXT = SPEAKING_RATE // 5 * 2, SPEAKING_RATE * 2  # bytes sent to the page at once: a fifth of a second to start soon, then a second
HOUR = 3600


class Sarvam:
    def __init__(self, data: Routine, http: httpx.AsyncClient | None = None, passwords=None):
        self.data, self.passwords = data, passwords or PasswordStore(NAME)
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(4, read=8))
        self.problem = ""
        self.wait_until = 0.0  # after a failure, so each sentence doesn't wait for another one
        try:
            self.key = self.passwords.get()
        except Exception:  # each system's password store has its own errors
            self.key, self.problem = "", "I couldn't open the password store."

    @property
    def on(self) -> bool:
        return bool(self.key) and self.data.get("sarvam") == "on"

    @property
    def ready(self) -> bool:
        return self.on and time.monotonic() >= self.wait_until

    @property
    def voice(self) -> str:
        saved = self.data.get("sarvam_voice")
        return saved if saved in VOICES else next(iter(VOICES))

    def state(self) -> dict:
        return {"name": NAME, "connected": bool(self.key), "on": self.on, "voice": self.voice, "voices": VOICES,
                "spent": round(int(self.data.get("sarvam_characters") or 0) * RUPEES, 2), "problem": self.problem}

    async def connect(self, key: str):
        """Checks the key by making one short sound, saves it and turns the voice on. A new account's free credit covers that."""
        key = str(key).strip()
        if not KEY.fullmatch(key):
            raise CloudError(f"That doesn't look like a {NAME} key. Copy the whole key and try again.")
        old, self.key, self.wait_until = self.key, key, 0.0
        try:
            async for _ in self.say("Hello."):
                pass
        except CloudError:
            self.key = old
            problem, self.problem = self.problem, ""
            raise CloudError(problem) from None
        try:
            await asyncio.to_thread(self.passwords.put, key)
        except Exception:
            self.key = old
            raise CloudError("I couldn't save the key in the password store.") from None
        self.data.put("sarvam", "on")

    async def forget(self):
        self.turn("off")
        try:
            await asyncio.to_thread(self.passwords.put, "")
        except Exception:
            raise CloudError("I couldn't remove the key from the password store.") from None
        self.key = ""
        self.data.put("sarvam_characters", "0")

    def turn(self, on: str | None = None, voice: str | None = None):
        if on in ("on", "off"):
            self.data.put("sarvam", on)
        if voice in VOICES:
            self.data.put("sarvam_voice", voice)
        self.problem, self.wait_until = "", 0.0

    async def say(self, text: str) -> AsyncIterator[bytes]:
        """16-bit mono sound at SPEAKING_RATE, as it arrives. Raises CloudError if it fails, even after some sound."""
        try:
            async with self.http.stream("POST", URL, headers={"api-subscription-key": self.key}, json={
                    "text": text, "language_code": "en-IN", "model": MODEL, "speaker": self.voice, "enable_preprocessing": True,
                    "speech_sample_rate": SPEAKING_RATE, "output_audio_codec": "linear16"}) as response:
                if response.status_code != 200:
                    raise CloudError(self._explain(response.status_code))
                self.data.put("sarvam_characters", str(int(self.data.get("sarvam_characters") or 0) + len(text)))
                waiting, enough = b"", FIRST
                async for sound in response.aiter_bytes():
                    waiting += sound
                    if len(waiting) >= enough:
                        cut, enough = len(waiting) // 2 * 2, NEXT  # never half a sample
                        yield waiting[:cut]
                        waiting = waiting[cut:]
                if last := waiting[:len(waiting) // 2 * 2]:
                    enough = NEXT
                    yield last
            if enough == FIRST:
                raise CloudError(f"{NAME} sent no sound.")
            self.problem = ""
        except (httpx.HTTPError, CloudError) as error:  # never logged or chained: a request holds the key
            if not isinstance(error, CloudError):
                self._pause(60)
            self.problem = str(error) if isinstance(error, CloudError) else f"I couldn't reach {NAME}."
            raise CloudError(self.problem) from None

    def _pause(self, seconds: float):
        self.wait_until = time.monotonic() + seconds

    def _explain(self, status: int) -> str:
        if status in (401, 403):
            self._pause(HOUR)
            return f"{NAME} didn't accept the key. Create a new one and connect again."
        if status == 402:
            self._pause(HOUR)
            return f"Your {NAME} credit has run out."
        self._pause(60)
        if status == 429:
            return f"{NAME} is getting too many requests right now."
        return f"{NAME} isn't answering properly right now (status {status})."

    async def close(self):
        await self.http.aclose()

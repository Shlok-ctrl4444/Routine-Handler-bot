"""The two models that QUANT can ask: GLM-4.7 Flash on Cloudflare Workers AI for everyday questions, and Gemini 3.8 Flash for harder research and code.

The user chooses which one answers. When it can't, that is said, and the other doesn't step in by itself. Keys are kept in the system's password store and never reach the page, a file or a log.
Any service with an OpenAI-style API can be added as another line in MODELS.
"""
import asyncio
import json
import re
from dataclasses import dataclass

import httpx


class ModelProblem(Exception):
    """Its text is shown to the user."""


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    provider: str
    model: str
    url: str  # may contain {account}
    good_for: str
    privacy: str
    key: str  # what a key looks like
    options: dict
    key_page: str
    needs_account: bool = False


MODELS = {m.id: m for m in (
    Model("glm", "GLM-4.7 Flash", "Cloudflare", "@cf/zai-org/glm-4.7-flash", "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1", "Everyday questions. Cloudflare gives 10,000 free units a day.",
          "Cloudflare says it doesn't train models on this.", r"[A-Za-z0-9_\-]{30,200}", {"max_completion_tokens": 6000, "temperature": 0.2}, "https://dash.cloudflare.com/?to=/:account/ai/workers-ai", needs_account=True),
    Model("gemini", "Gemini 3.8 Flash", "Google", "gemini-3.8-flash", "https://generativelanguage.googleapis.com/v1beta/openai", "Harder research and code.",
          "With a free key, Google may use what is sent to improve its products.", r"[A-Za-z0-9_.\-]{30,200}", {"max_completion_tokens": 12000, "reasoning_effort": "medium"}, "https://aistudio.google.com/apikey"),
)}
ACCOUNT = re.compile(r"[0-9a-f]{32}")


class Models:
    def __init__(self, passwords_for, http: httpx.AsyncClient | None = None):
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(10, read=150))
        self.passwords, self.keys, self.trouble = {id: passwords_for(m.provider) for id, m in MODELS.items()}, {}, ""

    async def load(self):
        for id, passwords in self.passwords.items():
            try:
                if saved := await asyncio.to_thread(passwords.get): self.keys[id] = json.loads(saved)
            except Exception: self.trouble = "I couldn't open this computer's password store."  # each system's has its own errors

    def state(self) -> list[dict]:
        return [{"id": m.id, "name": m.name, "provider": m.provider, "good_for": m.good_for, "privacy": m.privacy, "key_page": m.key_page, "needs_account": m.needs_account, "connected": m.id in self.keys} for m in MODELS.values()]

    async def connect(self, id: str, key: str, account: str = ""):
        """Checks a key with one short question, then saves it."""
        if not (m := MODELS.get(id)): raise ModelProblem("I don't know that model.")
        key, account = str(key).strip(), str(account).strip().lower()
        if not re.fullmatch(m.key, key): raise ModelProblem(f"That doesn't look like a key from {m.provider}.")
        if m.needs_account and not ACCOUNT.fullmatch(account): raise ModelProblem("The account ID has 32 letters and numbers. Cloudflare shows it next to the token.")
        login = {"key": key, "account": account}
        await self._post(m, login, {"messages": [{"role": "user", "content": "Answer with the word ready."}], **m.options, "max_completion_tokens": 300})
        try: await asyncio.to_thread(self.passwords[id].put, json.dumps(login))
        except Exception: raise ModelProblem("I couldn't save the key in this computer's password store.") from None
        self.keys[id] = login

    async def forget(self, id: str):
        if id not in MODELS: raise ModelProblem("I don't know that model.")
        try: await asyncio.to_thread(self.passwords[id].put, "")
        except Exception: raise ModelProblem("I couldn't remove the key from this computer's password store.") from None
        self.keys.pop(id, None)

    async def ask(self, id: str, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """The model's next message, which may ask for tools."""
        m = MODELS.get(id)
        if not m or id not in self.keys: raise ModelProblem(f"{m.name if m else 'That model'} isn't connected yet. Add its key in Settings.")
        return await self._post(m, self.keys[id], {"messages": messages, **m.options, **({"tools": tools, "tool_choice": "auto"} if tools else {})})

    async def _post(self, m: Model, login: dict, body: dict) -> dict:
        try:
            response = await self.http.post(m.url.format(account=login["account"]) + "/chat/completions", headers={"Authorization": f"Bearer {login['key']}"}, json={"model": m.model, **body})
        except httpx.HTTPError as error:  # not chained or logged, because the request holds the key
            raise ModelProblem(f"{m.name} took too long to answer." if isinstance(error, httpx.TimeoutException) else f"I couldn't reach {m.provider}. Check the internet connection.") from None
        if response.status_code != 200: raise ModelProblem(self._explain(m, response.status_code, response.text))
        try:
            message = response.json()["choices"][0]["message"]
            if not isinstance(message, dict): raise TypeError
            return message
        except (ValueError, KeyError, IndexError, TypeError): raise ModelProblem(f"{m.name} sent an answer that I can't read.") from None

    @staticmethod
    def _explain(m: Model, status: int, text: str) -> str:
        if status in (401, 403): return f"{m.provider} didn't accept the key" + (" or the account ID" if m.needs_account else "") + ". Check it, or create a new one."
        if status == 429 or "neurons" in text.lower(): return f"The free limit of {m.name} is reached for now." + (" Cloudflare's starts again at 5:30 AM Indian time." if m.id == "glm" else "")
        if status == 404: return f"{m.provider} doesn't know this " + ("account ID or model." if m.needs_account else "model.")
        if status == 400 and "api key" in text.lower(): return f"{m.provider} didn't accept the key. Check it, or create a new one."
        return f"{m.name} isn't answering properly right now (status {status})."

    async def close(self): await self.http.aclose()

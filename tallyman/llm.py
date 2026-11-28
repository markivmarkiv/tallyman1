"""Minimal OpenAI-compatible chat client (stdlib only).

Works with Ollama (default, free, local), llama.cpp server, LM Studio, vLLM, or
any hosted endpoint that speaks /v1/chat/completions. The agent asks for JSON
and this module is strict about it: a reply that does not parse into the
expected keys is retried once with the parse error, then treated as a failure
(the agent stops cleanly rather than guessing).
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional


class LLMError(Exception):
    pass


@dataclass
class LLMReply:
    data: dict[str, Any]
    raw: str
    prompt_tokens: int
    completion_tokens: int
    seconds: float
    attempts: int


_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object in reply")
        text = text[start:end + 1]
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("reply is JSON but not an object")
    return obj


class LLMClient:
    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 240,
                 retries: int = 2, price_per_1k_tokens: float = 0.0, temperature: float = 0.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.retries = retries
        self.price = price_per_1k_tokens
        self.temperature = temperature

    def _post(self, messages: list[dict[str, str]], max_tokens: int) -> dict[str, Any]:
        body = json.dumps({
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": max_tokens,
        }).encode()
        req = urllib.request.Request(self.base_url + "/chat/completions", data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read())

    def chat_json(self, system: str, user: str, required: list[str], max_tokens: int = 700) -> LLMReply:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        t0 = time.time()
        pt = ct = 0
        last_err: Optional[str] = None
        attempts = 0
        for attempt in range(self.retries + 1):
            attempts = attempt + 1
            try:
                resp = self._post(messages, max_tokens)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = f"transport: {e}"
                time.sleep(min(8, 2 ** attempt))
                continue
            except json.JSONDecodeError as e:
                last_err = f"server sent non-JSON: {e}"
                continue
            usage = resp.get("usage") or {}
            pt += int(usage.get("prompt_tokens", 0))
            ct += int(usage.get("completion_tokens", 0))
            try:
                raw = resp["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError, TypeError):
                last_err = "malformed completion"
                continue
            try:
                data = extract_json(raw)
                missing = [k for k in required if k not in data]
                if missing:
                    raise ValueError(f"missing keys {missing}")
                return LLMReply(data, raw, pt, ct, time.time() - t0, attempts)
            except ValueError as e:  # includes JSONDecodeError
                last_err = f"bad JSON: {e}"
                messages = messages + [
                    {"role": "assistant", "content": raw[:2000]},
                    {"role": "user", "content": f"That was not valid. Error: {e}. Reply with ONLY one JSON object "
                                                f"with keys {required}. No prose, no code fences."},
                ]
        raise LLMError(f"LLM failed after {attempts} attempts: {last_err}")

    def cost(self, tokens: int) -> float:
        return tokens / 1000 * self.price

    def ping(self) -> str:
        req = urllib.request.Request(self.base_url + "/models")
        if self.api_key:
            req.add_header("Authorization", f"Bearer {self.api_key}")
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read())
        ids = [m.get("id") for m in data.get("data", [])]
        return ", ".join(i for i in ids if i) or "(no models listed)"

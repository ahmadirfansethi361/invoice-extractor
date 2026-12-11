"""Minimal LLM client.

Works with any OpenAI-compatible chat completions endpoint (OpenAI, Azure
OpenAI, Ollama, vLLM, LM Studio), so the pipeline is not tied to one vendor.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Protocol

import httpx


class LLMClient(Protocol):
    def complete_json(self, system: str, user: str, schema: dict) -> str: ...


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0


class OpenAICompatibleClient:
    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        self.model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self.base_url = (base_url or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.api_key = api_key or os.getenv("LLM_API_KEY", "")
        self.max_retries = max_retries
        self.usage = Usage()
        self._http = httpx.Client(timeout=timeout)

    def complete_json(self, system: str, user: str, schema: dict) -> str:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "invoice", "schema": schema},
            },
        }
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        last: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                r = self._http.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                r.raise_for_status()
                payload = r.json()
                u = payload.get("usage") or {}
                self.usage.prompt_tokens += u.get("prompt_tokens", 0)
                self.usage.completion_tokens += u.get("completion_tokens", 0)
                self.usage.calls += 1
                return payload["choices"][0]["message"]["content"]
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last = exc
                time.sleep(min(2**attempt, 8))
        raise RuntimeError(f"LLM call failed after {self.max_retries} attempts: {last}")

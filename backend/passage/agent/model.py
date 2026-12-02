"""Gemini GenerateContent tool calling using the existing provider configuration."""

import asyncio
import json
import re
from time import perf_counter
from typing import Any

import httpx
from pydantic import SecretStr

from passage.providers import ProviderUsage

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_RESPONSE_BYTES = 96 * 1024
MAX_REQUEST_BYTES = 512 * 1024
MODEL_ID = re.compile(r"gemini-[A-Za-z0-9_.-]{1,90}")


class ModelError(Exception):
    def __init__(self, code: str, usage: ProviderUsage):
        super().__init__(code)
        self.usage = usage


class GeminiModel:
    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr, model_id: str):
        if not api_key.get_secret_value() or not MODEL_ID.fullmatch(model_id):
            raise ValueError("Configure PASSAGE_GEMINI_API_KEY and a Gemini model ID.")
        self._client = client
        self._api_key = api_key
        self.model_id = model_id

    async def turn(
        self, system: str, contents: list[dict], declarations: list[dict],
    ) -> tuple[dict, ProviderUsage]:
        start = perf_counter()
        data: dict[str, Any] = {}

        def usage() -> ProviderUsage:
            reported_model = data.get("modelVersion")
            metadata = data.get("usageMetadata")
            if not isinstance(metadata, dict):
                metadata = {}

            def tokens(key: str) -> int | None:
                value = metadata.get(key)
                return value if type(value) is int and value >= 0 else None

            return ProviderUsage(
                provider="gemini",
                model_id=reported_model if isinstance(reported_model, str)
                and MODEL_ID.fullmatch(reported_model) else self.model_id,
                duration_ms=round((perf_counter() - start) * 1000, 2),
                input_tokens=tokens("promptTokenCount"),
                output_tokens=tokens("candidatesTokenCount"),
                total_tokens=tokens("totalTokenCount"),
            )

        payload = json.dumps({
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "tools": [{"functionDeclarations": declarations}],
            "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
            "generationConfig": {"candidateCount": 1, "maxOutputTokens": 4096},
        }).encode()
        if len(payload) > MAX_REQUEST_BYTES:
            raise ModelError("MODEL_CONTEXT_LIMIT", usage())

        for attempt in range(2):
            try:
                async with self._client.stream(
                    "POST", f"{ENDPOINT}/{self.model_id}:generateContent", content=payload,
                    headers={
                        "Content-Type": "application/json",
                        "x-goog-api-key": self._api_key.get_secret_value(),
                    },
                ) as response:
                    if response.status_code == 200:
                        raw = bytearray()
                        async for fragment in response.aiter_bytes():
                            raw.extend(fragment)
                            if len(raw) > MAX_RESPONSE_BYTES:
                                raise ValueError("Provider response exceeded limit.")
                        decoded = json.loads(raw)
                        if not isinstance(decoded, dict):
                            raise ValueError("Provider response must be an object.")
                        data = decoded
                        break
                    if response.status_code not in {429, 503} or attempt:
                        raise ModelError("MODEL_UNAVAILABLE", usage())
            except httpx.HTTPError:
                raise ModelError("MODEL_UNAVAILABLE", usage()) from None
            except (ValueError, RecursionError):
                raise ModelError("MODEL_INVALID_RESPONSE", usage()) from None
            await asyncio.sleep(0.4)

        try:
            (candidate,) = data["candidates"]
            message = candidate["content"]
            if candidate["finishReason"] != "STOP" or message["role"] != "model":
                raise ValueError("Provider response incomplete.")
            if not isinstance(message["parts"], list) or not message["parts"]:
                raise ValueError("Provider response has no parts.")
        except (KeyError, TypeError, ValueError):
            raise ModelError("MODEL_INVALID_RESPONSE", usage()) from None
        # Replay the exact provider parts, including any opaque thought signatures.
        return message, usage()

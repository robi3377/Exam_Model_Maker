"""
Unified AI client abstraction.

All callers use `get_ai_client()` and call `.chat_json(system, user, temperature)`.
The concrete provider is selected once at import-time from AI_PROVIDER in .env.
No caller needs to know which SDK is being used.
"""
from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from functools import lru_cache

from app.config import get_settings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> str:
    """
    Strip markdown code fences and return the inner JSON string.
    Handles ```json ... ``` and bare JSON objects/arrays.
    """
    # Remove markdown fences
    fenced = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    # Try to find a top-level JSON object or array
    obj = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
    if obj:
        return obj.group(1)
    return text


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class AIClient(ABC):
    """Provider-agnostic interface for all AI calls in this project."""

    @abstractmethod
    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        """
        Send a chat message and return a raw JSON string.
        The prompt MUST ask the model to respond with JSON only.
        """

    def chat_json_parsed(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> dict | list:
        """Convenience wrapper: returns parsed Python object instead of raw string."""
        raw = self.chat_json(system_prompt, user_prompt, temperature)
        return json.loads(raw)


# ---------------------------------------------------------------------------
# OpenAI implementation
# ---------------------------------------------------------------------------

class OpenAIClient(AIClient):
    def __init__(self, api_key: str, model: str) -> None:
        from openai import OpenAI
        self._client = OpenAI(api_key=api_key)
        self._model = model

    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=temperature,
        )
        return response.choices[0].message.content


# ---------------------------------------------------------------------------
# Anthropic Claude implementation
# ---------------------------------------------------------------------------

class AnthropicClient(AIClient):
    def __init__(self, api_key: str, model: str) -> None:
        import anthropic
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        message = self._client.messages.create(
            model=self._model,
            max_tokens=4096,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
            temperature=temperature,
        )
        raw_text = message.content[0].text
        # Claude sometimes wraps JSON in markdown — strip it
        return _extract_json(raw_text)


# ---------------------------------------------------------------------------
# Google Gemini implementation
# ---------------------------------------------------------------------------

class GeminiClient(AIClient):
    def __init__(self, api_key: str, model: str) -> None:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        self._model_name = model

    def chat_json(self, system_prompt: str, user_prompt: str, temperature: float = 0.3) -> str:
        import google.generativeai as genai

        model = genai.GenerativeModel(
            model_name=self._model_name,
            system_instruction=system_prompt,
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                temperature=temperature,
            ),
        )
        response = model.generate_content(user_prompt)
        return response.text


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_ai_client() -> AIClient:
    """
    Instantiate and cache the correct AI client based on AI_PROVIDER in .env.
    Called once; all services share the same instance.
    """
    settings = get_settings()
    provider = settings.ai_provider

    if provider == "openai":
        if not settings.openai_api_key:
            raise RuntimeError("AI_PROVIDER=openai but OPENAI_API_KEY is not set in .env")
        return OpenAIClient(api_key=settings.openai_api_key, model=settings.openai_model)

    if provider == "claude":
        if not settings.anthropic_api_key:
            raise RuntimeError("AI_PROVIDER=claude but ANTHROPIC_API_KEY is not set in .env")
        return AnthropicClient(api_key=settings.anthropic_api_key, model=settings.anthropic_model)

    if provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("AI_PROVIDER=gemini but GEMINI_API_KEY is not set in .env")
        return GeminiClient(api_key=settings.gemini_api_key, model=settings.gemini_model)

    raise RuntimeError(f"Unknown AI_PROVIDER: '{provider}'. Must be openai | claude | gemini")

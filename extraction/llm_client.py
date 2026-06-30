from __future__ import annotations

from collections.abc import Callable
from typing import Any

from core.config import Settings, get_settings


CompletionFn = Callable[..., Any]


class OpenAICompatibleClient:
    def __init__(
        self,
        settings: Settings | None = None,
        completion_fn: CompletionFn | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.completion_fn = completion_fn
        self._client: Any | None = None

    def complete_json(self, messages: list[dict[str, str]]) -> str:
        return self.complete(messages, response_format={"type": "json_object"})

    def complete(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, str] | None = None,
    ) -> str:
        self._validate_settings()
        completion = self.completion_fn or self._create_completion
        response = completion(
            model=self.settings.llm_model,
            messages=messages,
            temperature=self.settings.llm_temperature,
            timeout=self.settings.llm_timeout_seconds,
            response_format=response_format,
        )
        return _message_content(response)

    def _validate_settings(self) -> None:
        if not self.settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY is required for LLM extraction")
        if not self.settings.llm_model:
            raise RuntimeError("LLM_MODEL is required for LLM extraction")

    def _create_completion(self, **kwargs: Any) -> Any:
        if self._client is None:
            from openai import OpenAI

            client_kwargs: dict[str, Any] = {
                "api_key": self.settings.llm_api_key,
                "timeout": self.settings.llm_timeout_seconds,
            }
            if self.settings.llm_base_url:
                client_kwargs["base_url"] = self.settings.llm_base_url
            self._client = OpenAI(**client_kwargs)
        return self._client.chat.completions.create(**kwargs)


def _message_content(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, dict):
        return str(response["choices"][0]["message"]["content"])
    return str(response.choices[0].message.content)

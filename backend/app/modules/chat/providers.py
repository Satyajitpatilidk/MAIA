"""Provider-neutral streaming contract and a deterministic development adapter."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Iterator, Literal, Protocol

import httpx
from pydantic import SecretStr

from app.modules.identity.keyring import runtime_keys
from app.modules.competitors.discovery_provider import DiscoverySettings


@dataclass(frozen=True)
class ChatProviderEvent:
    event_type: Literal["delta", "tool_call", "done"]
    text: str | None = None
    tool_name: str | None = None
    tool_input: dict[str, Any] = field(default_factory=dict)
    provider_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChatProviderRequest:
    messages: list[dict[str, str]]
    available_tools: tuple[str, ...]
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    model: str = ""
    timeout_seconds: int = 60
    max_output_tokens: int = 2048
    response_mime_type: str | None = None


class ChatProvider(Protocol):
    """Adapters expose normalized events; vendor SDK types stay inside adapters."""

    provider_name: str
    provider_mode: str
    is_simulated: bool

    def stream_chat(self, request: ChatProviderRequest) -> Iterator[ChatProviderEvent]: ...


class ProviderNotConfiguredError(RuntimeError):
    pass


class ProviderUnavailableError(RuntimeError):
    pass


def chat_provider_configuration(settings: Any) -> tuple[str, str, SecretStr]:
    """Resolve explicit chat settings and the optional shared LLM configuration."""
    discovery = runtime_keys(DiscoverySettings())
    provider_name = settings.CHAT_PROVIDER.strip()
    model_name = settings.CHAT_MODEL.strip()
    default_provider = (
        discovery.DEFAULT_LLM_PROVIDER.strip()
        or (
            discovery.LLM_PROVIDER.strip()
            if (
                discovery.GEMINI_API_KEY.get_secret_value().strip()
                or discovery.LLM_PROVIDER_API_KEY.get_secret_value().strip()
            )
            else ""
        )
    )
    default_model = (
        discovery.DEFAULT_LLM_MODEL.strip()
        or discovery.LLM_MODEL.strip()
    )
    api_key = (
        discovery.GEMINI_API_KEY
        if discovery.GEMINI_API_KEY.get_secret_value().strip()
        else discovery.LLM_PROVIDER_API_KEY
    )

    if provider_name in {"", "deterministic_fake"} and default_provider:
        provider_name = default_provider
        model_name = default_model or model_name
    elif not provider_name:
        provider_name = default_provider or "deterministic_fake"

    provider_name = provider_name or "deterministic_fake"
    if _is_gemini_provider(provider_name):
        provider_name = "gemini"
        model_name = (
            default_model
            or ("" if model_name == "deterministic-v1" else model_name)
            or "gemini-3.1-flash-lite"
        )
        model_name = _gemini_model_id(model_name)
    else:
        model_name = model_name or "deterministic-v1"
    return provider_name, model_name, api_key


def _is_gemini_provider(provider_name: str) -> bool:
    normalized = provider_name.strip().casefold()
    return normalized == "gemini" or normalized.startswith(("gemini ", "gemini-"))


def _gemini_model_id(model_name: str) -> str:
    normalized = model_name.strip().removeprefix("models/")
    normalized = re.sub(r"\s+", "-", normalized.casefold())
    normalized = re.sub(r"[^a-z0-9.-]", "-", normalized)
    normalized = re.sub(r"-+", "-", normalized).strip("-")
    if not normalized.startswith("gemini-"):
        normalized = "gemini-" + normalized.removeprefix("gemini")
    return normalized


def _chunks(text: str, max_chunk_chars: int = 24) -> Iterator[str]:
    words = text.split()
    chunk = ""
    for word in words:
        candidate = f"{chunk} {word}".strip()
        if len(candidate) > max_chunk_chars and chunk:
            yield chunk + " "
            chunk = word
        else:
            chunk = candidate
    if chunk:
        yield chunk


class DeterministicFakeChatProvider:
    """Clearly labeled, repeatable fake; it never calls an external model."""

    provider_name = "deterministic_fake"
    provider_mode = "DETERMINISTIC_FAKE"
    is_simulated = True

    def stream_chat(self, request: ChatProviderRequest) -> Iterator[ChatProviderEvent]:
        if request.tool_results:
            result = request.tool_results[-1]
            if result.get("status") == "SUCCEEDED":
                summary = result["output"]["summary"]
                answer = (
                    f"[DETERMINISTIC MOCK] Your selected Company Context is {summary['name']}."
                    + (f" Industry: {summary['industry']}." if summary.get("industry") else "")
                    + f" I found {len(summary.get('offerings', []))} saved offering(s)."
                )
            else:
                answer = (
                    "[DETERMINISTIC MOCK] I could not read that Company Context. "
                    "Check that the conversation still has access to its selected context."
                )
        else:
            latest = next((m["content"] for m in reversed(request.messages) if m["role"] == "user"), "")
            context_question = re.search(r"\b(context|my company|our company|company profile)\b", latest, re.I)
            if context_question and "get_company_context" in request.available_tools:
                yield ChatProviderEvent(
                    event_type="tool_call",
                    tool_name="get_company_context",
                    tool_input={},
                )
                return
            answer = (
                "[DETERMINISTIC MOCK] I received your message. This development response was "
                "generated locally and is not a live provider result. Configure a supported "
                "provider adapter before relying on model-generated analysis."
            )

        for index, chunk in enumerate(_chunks(answer)):
            time.sleep(0.2 if index == 0 else 0.02)
            yield ChatProviderEvent(event_type="delta", text=chunk)
        yield ChatProviderEvent(event_type="done")


class GeminiChatProvider:
    """Gemini streaming adapter using the provider-neutral chat contract."""

    provider_name = "gemini"
    provider_mode = "GEMINI"
    is_simulated = False
    _API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: SecretStr) -> None:
        self._api_key = api_key

    def stream_chat(self, request: ChatProviderRequest) -> Iterator[ChatProviderEvent]:
        model = _gemini_model_id(request.model)
        url = f"{self._API_ROOT}/{model}:streamGenerateContent"
        payload = self._request_payload(request)
        received_content = False
        try:
            with httpx.Client(timeout=request.timeout_seconds) as client:
                with client.stream(
                    "POST",
                    url,
                    params={"alt": "sse"},
                    headers={"x-goog-api-key": self._api_key.get_secret_value()},
                    json=payload,
                ) as response:
                    if not response.is_success:
                        raise ProviderUnavailableError(
                            f"Gemini returned HTTP {response.status_code}."
                        )
                    for line in response.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if not raw or raw == "[DONE]":
                            continue
                        try:
                            chunk = json.loads(raw)
                        except json.JSONDecodeError as exc:
                            raise ProviderUnavailableError(
                                "Gemini returned an invalid streaming response."
                            ) from exc
                        if not isinstance(chunk, dict):
                            raise ProviderUnavailableError(
                                "Gemini returned an invalid streaming response."
                            )
                        candidates = chunk.get("candidates")
                        if not isinstance(candidates, list) or not candidates:
                            continue
                        candidate = candidates[0]
                        if not isinstance(candidate, dict):
                            continue
                        content = candidate.get("content")
                        parts = content.get("parts", []) if isinstance(content, dict) else []
                        if not isinstance(parts, list):
                            continue
                        for part in parts:
                            if not isinstance(part, dict) or part.get("thought") is True:
                                continue
                            function_call = part.get("functionCall")
                            if isinstance(function_call, dict):
                                name = function_call.get("name")
                                arguments = function_call.get("args", {})
                                if not isinstance(name, str) or not isinstance(arguments, dict):
                                    raise ProviderUnavailableError(
                                        "Gemini returned an invalid tool call."
                                    )
                                metadata = {}
                                signature = part.get("thoughtSignature")
                                if isinstance(signature, str):
                                    metadata["thought_signature"] = signature
                                received_content = True
                                yield ChatProviderEvent(
                                    event_type="tool_call",
                                    tool_name=name,
                                    tool_input=arguments,
                                    provider_metadata=metadata,
                                )
                                continue
                            text = part.get("text")
                            if isinstance(text, str) and text:
                                received_content = True
                                yield ChatProviderEvent(event_type="delta", text=text)
        except httpx.TimeoutException as exc:
            raise TimeoutError("Gemini request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError("Could not reach Gemini.") from exc
        if not received_content:
            raise ProviderUnavailableError("Gemini returned no usable response.")
        yield ChatProviderEvent(event_type="done")

    @staticmethod
    def _request_payload(request: ChatProviderRequest) -> dict[str, Any]:
        system_parts = [
            {"text": message["content"]}
            for message in request.messages
            if message["role"] == "system"
        ]
        contents = [
            {
                "role": "model" if message["role"] == "assistant" else "user",
                "parts": [{"text": message["content"]}],
            }
            for message in request.messages
            if message["role"] in {"user", "assistant"}
        ]
        for result in request.tool_results:
            name = result.get("tool_name")
            if not isinstance(name, str):
                raise ProviderUnavailableError("Gemini tool history was incomplete.")
            arguments = result.get("tool_input", {})
            if not isinstance(arguments, dict):
                raise ProviderUnavailableError("Gemini tool history was invalid.")
            function_part: dict[str, Any] = {
                "functionCall": {"name": name, "args": arguments}
            }
            provider_metadata = result.get("provider_metadata")
            signature = (
                provider_metadata.get("thought_signature")
                if isinstance(provider_metadata, dict)
                else None
            )
            if isinstance(signature, str):
                function_part["thoughtSignature"] = signature
            contents.append({"role": "model", "parts": [function_part]})
            response_data = (
                result.get("output")
                if result.get("status") == "SUCCEEDED"
                else {"error": result.get("error_code", "TOOL_FAILED")}
            )
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": name,
                                "response": response_data,
                            }
                        }
                    ],
                }
            )

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": request.max_output_tokens},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}
        if "get_company_context" in request.available_tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": "get_company_context",
                            "description": (
                                "Read the Company Context selected for this conversation."
                            ),
                            "parameters": {"type": "OBJECT", "properties": {}},
                        }
                    ]
                }
            ]
        if request.response_mime_type:
            payload["generationConfig"]["responseMimeType"] = request.response_mime_type
        return payload


def resolve_chat_provider(
    provider_name: str,
    environment: str,
    api_key: SecretStr | None = None,
) -> ChatProvider:
    if provider_name == "deterministic_fake":
        if environment.casefold() in {"production", "prod"}:
            raise ProviderNotConfiguredError(
                "No production chat provider adapter is configured. The deterministic fake is development-only."
            )
        return DeterministicFakeChatProvider()
    if _is_gemini_provider(provider_name):
        if api_key is None or not api_key.get_secret_value().strip():
            raise ProviderNotConfiguredError(
                "Gemini is selected, but GEMINI_API_KEY is not configured."
            )
        return GeminiChatProvider(api_key)
    raise ProviderNotConfiguredError(
        "The selected chat provider has no installed adapter. Configure an available provider before sending messages."
    )

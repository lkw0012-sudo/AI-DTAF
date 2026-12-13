"""Explicit provider boundary. Credentials exist only in memory, never config.

The legacy local client remains the Ollama implementation. Context is scoped to
one worker call, including nested structured/repair calls, and reset afterwards.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
import json
import time
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler

STRICT_ARTIFACT_SCHEMAS = ContextVar("strict_artifact_schemas",default=False)


@dataclass(frozen=True)
class ProviderConfig:
    mode: str = "local"
    endpoint: str = "http://localhost:11434/v1"
    model: str = "auto"
    profile: str = "safe"
    timeout: int = 600

    def validate(self):
        if self.mode not in {"local", "openai"}:
            raise ValueError("Select Local Ollama or OpenAI cloud.")
        url = urlparse(self.endpoint)
        if url.username or url.password or url.query or url.fragment:
            raise ValueError("Endpoints cannot contain credentials, queries or fragments.")
        if self.mode == "local" and (url.scheme not in {"http", "https"} or not url.hostname):
            raise ValueError("Enter a valid Ollama HTTP endpoint.")
        if self.mode == "openai" and self.endpoint != "https://api.openai.com/v1":
            raise ValueError("The OpenAI provider uses https://api.openai.com/v1.")
        if not self.model.strip() or (self.mode == "openai" and self.model == "auto"):
            raise ValueError("Select a model (cloud models require an explicit model ID).")
        if self.profile not in {"safe", "balanced", "performance"} or not 10 <= self.timeout <= 3600:
            raise ValueError("Invalid model profile or request timeout.")

    def to_dict(self):
        self.validate()
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        # Reject unexpected fields rather than propagating a credential into saves.
        if not isinstance(value, dict) or set(value) - set(cls.__dataclass_fields__):
            raise ValueError("Invalid AI configuration; secrets do not belong in projects.")
        result = cls(**value)
        result.validate()
        return result


class LLMProvider(Protocol):
    def complete(self, *, model, messages, max_tokens, timeout, retries, schema=None, json_response=False): ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CloudProvider:
    """OpenAI Chat Completions; schema instructions plus JSON mode and existing validators."""
    def __init__(self, key: str):
        if not key.strip():
            raise ValueError("Enter an OpenAI API key in Settings for this session.")
        self.__key = key.strip()

    def __repr__(self):
        return "CloudProvider(credentials=<session only>)"

    def complete(self, *, model, messages, max_tokens, timeout, retries, schema=None, json_response=False):
        messages = list(messages)
        payload = {"model": model, "messages": messages, "max_completion_tokens": max_tokens, "store": False}
        if schema is not None or json_response:
            messages.append({"role": "user", "content": "Return only a JSON object." + (" Match this schema: " + json.dumps(schema) if schema else "")})
            payload["response_format"] = {"type": "json_object"}
        for attempt in range(max(1, retries)):
            request = Request("https://api.openai.com/v1/chat/completions", data=json.dumps(payload).encode(),
                              headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.__key})
            try:
                with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
                    obj = json.loads(response.read())
                choice = obj["choices"][0]
                if choice.get("finish_reason") != "stop":
                    raise ValueError("Cloud response was incomplete or refused; retry with a suitable model.")
                content = choice["message"].get("content")
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("Cloud model returned no usable text.")
                # Do not persist a credential even if a service reflects it.
                return content.strip().replace(self.__key, "[REDACTED]")
            except HTTPError as exc:
                code = exc.code
                exc.close()
                if code not in {429, 500, 502, 503, 504} or attempt == max(1, retries) - 1:
                    raise RuntimeError(f"OpenAI request failed (HTTP {code}). Check credentials, model access and usage in Settings.") from None
            except (URLError, TimeoutError):
                if attempt == max(1, retries) - 1:
                    raise RuntimeError("Could not reach OpenAI before the request timeout. Check your connection and retry.") from None
            except (KeyError, IndexError, TypeError, json.JSONDecodeError):
                raise RuntimeError("OpenAI returned an invalid response format. Previous output is preserved.") from None
            time.sleep(min(2 ** attempt, 8))


ACTIVE_PROVIDER: ContextVar[LLMProvider | None] = ContextVar("dtafai_provider", default=None)


class OllamaProvider:
    def __init__(self, endpoint):
        self.endpoint = endpoint

    def complete(self, *, model, messages, max_tokens, timeout, retries, schema=None, json_response=False):
        from .client import chat_completions, ollama_native_chat
        token = ACTIVE_PROVIDER.set(None)
        try:
            common = dict(base_url=self.endpoint, model=model, messages=messages, max_tokens=max_tokens, timeout=timeout, retries=retries)
            if schema:
                return ollama_native_chat(**common, format_schema=schema)
            return chat_completions(**common, temperature=0, json_response=json_response)
        finally:
            ACTIVE_PROVIDER.reset(token)


@contextmanager
def provider_session(config: ProviderConfig, key=""):
    config.validate()
    # None deliberately preserves the existing native -> compatible local retry.
    token = ACTIVE_PROVIDER.set(CloudProvider(key) if config.mode == "openai" else None)
    try:
        yield
    finally:
        ACTIVE_PROVIDER.reset(token)

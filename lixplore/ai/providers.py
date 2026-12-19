"""One interface over the AI backends.

* Anthropic: the official ``anthropic`` SDK (``pip install "lixplore-cli[ai]"``).
* OpenAI-compatible chat APIs (OpenAI, Gemini, Mistral, Cohere, Azure, OpenRouter, Groq,
  Together, Hugging Face, LM Studio, llama.cpp, vLLM): plain HTTPS with ``requests``.
* Ollama: its native ``/api/chat`` endpoint.

``complete(system, prompt)`` returns a ``Completion``; every failure is an ``AIError`` with a
message written for the user.
"""

import os
import time
from dataclasses import dataclass
from typing import List, Optional

import requests

from . import config

TIMEOUT = 300  # local models on a laptop can be slow

# Claude models that take output_config.effort, and those with server-side refusal fallbacks
_EFFORT_PREFIXES = ("claude-opus-5", "claude-fable", "claude-mythos", "claude-sonnet-5",
                    "claude-haiku-5", "claude-opus-4-6", "claude-opus-4-7", "claude-opus-4-8",
                    "claude-sonnet-4-6")
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1",
                    "claude-sonnet-5-5")


class AIError(Exception):
    """A failure to show the user as-is."""


@dataclass
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    cached: bool = False


class Provider:
    def __init__(self, name: str, model: str):
        self.name = name
        self.info = config.PROVIDERS[name]
        self.model = model
        self.key, self.key_source = config.get_key(name)
        self.base_url = config.base_url(name)

    @property
    def label(self) -> str:
        return f"{self.name}/{self.model}"

    def complete(self, system: str, prompt: str, max_tokens: int = 16000,
                 effort: Optional[str] = None, want_json: bool = False) -> Completion:
        raise NotImplementedError

    def list_models(self) -> List[str]:
        raise NotImplementedError

    # helpers for the HTTP backends
    def _require_url(self):
        if not self.base_url:
            raise AIError(f"No endpoint set for {self.info.label}. Set {self.info.url_env} "
                          f"or run: lixplore --ai setup")

    def _http_error(self, resp) -> AIError:
        try:
            body = resp.json()
            detail = body.get("error", body)
            if isinstance(detail, dict):
                detail = detail.get("message") or detail
        except ValueError:
            detail = resp.text[:300]
        hints = {
            401: "the API key was rejected - check it with: lixplore --ai check",
            403: "the key has no access to this model or endpoint",
            404: f"model '{self.model}' or the endpoint was not found - see: lixplore --ai models {self.name}",
            429: "rate limit or quota reached - wait a moment or check your plan",
        }
        hint = hints.get(resp.status_code, "")
        return AIError(f"{self.info.label} returned HTTP {resp.status_code}: {detail}"
                       + (f" ({hint})" if hint else ""))


class AnthropicProvider(Provider):
    def _client(self):
        try:
            import anthropic
        except ImportError:
            raise AIError('The Anthropic backend needs the anthropic package: '
                          'pip install "lixplore-cli[ai]"')
        # Without a stored key the SDK still finds ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile
        return anthropic, (anthropic.Anthropic(api_key=self.key, timeout=TIMEOUT) if self.key
                           else anthropic.Anthropic(timeout=TIMEOUT))

    def _call(self, fn):
        anthropic, client = self._client()
        try:
            return fn(client)
        except anthropic.AuthenticationError:
            raise AIError("Anthropic rejected the API key - check it with: lixplore --ai check")
        except anthropic.PermissionDeniedError:
            raise AIError("This Anthropic key has no access to that model")
        except anthropic.NotFoundError:
            raise AIError(f"Unknown Anthropic model '{self.model}' - see: lixplore --ai models anthropic")
        except anthropic.RateLimitError:
            raise AIError("Anthropic rate limit reached - wait a moment and try again")
        except anthropic.BadRequestError as e:
            raise AIError(f"Anthropic rejected the request: {e.message}")
        except anthropic.APIStatusError as e:
            raise AIError(f"Anthropic API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError:
            raise AIError("Could not reach the Anthropic API - check the network connection")
        except TypeError as e:
            raise AIError(f"The installed anthropic package is too old ({e}); "
                          f'upgrade it: pip install -U "lixplore-cli[ai]"')

    def complete(self, system, prompt, max_tokens=16000, effort=None, want_json=False):
        params = dict(model=self.model, max_tokens=max_tokens, system=system,
                      messages=[{"role": "user", "content": prompt}])
        if effort and self.model.startswith(_EFFORT_PREFIXES):
            params["output_config"] = {"effort": effort}
        start = time.time()

        def send(client):
            if self.model in _FALLBACK_MODELS:
                # If a safety classifier declines, the API retries on a fallback model in the
                # same call; older SDKs without the parameter use the plain endpoint
                try:
                    return client.beta.messages.create(
                        betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params)
                except TypeError:
                    pass
            return client.messages.create(**params)

        resp = self._call(send)
        if resp.stop_reason == "refusal":
            details = getattr(resp, "stop_details", None)
            category = getattr(details, "category", None) if details else None
            raise AIError("The model declined this request"
                          + (f" (category: {category})" if category else ""))
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if resp.stop_reason == "max_tokens":
            raise AIError("The answer was cut off at the token limit; try fewer articles per run")
        usage = resp.usage
        return Completion(text, usage.input_tokens or 0, usage.output_tokens or 0,
                          time.time() - start)

    def list_models(self):
        return self._call(lambda client: [m.id for m in client.models.list()])


class OpenAICompatProvider(Provider):
    def _headers(self):
        headers = {"Content-Type": "application/json"}
        if self.key:
            if self.info.auth_header == "Authorization":
                headers["Authorization"] = f"Bearer {self.key}"
            else:
                headers[self.info.auth_header] = self.key
        return headers

    def complete(self, system, prompt, max_tokens=16000, effort=None, want_json=False):
        self._require_url()
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        start = time.time()
        try:
            resp = requests.post(f"{self.base_url}/chat/completions", json=body,
                                 headers=self._headers(), timeout=TIMEOUT)
        except requests.RequestException as e:
            raise AIError(f"Could not reach {self.info.label} at {self.base_url}: {e}")
        if resp.status_code != 200:
            raise self._http_error(resp)
        try:
            data = resp.json()
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError):
            raise AIError(f"Unexpected answer from {self.info.label}: {resp.text[:200]}")
        if choice.get("finish_reason") == "length":
            raise AIError("The answer was cut off at the token limit; try fewer articles per run")
        usage = data.get("usage") or {}
        return Completion(text, usage.get("prompt_tokens", 0) or 0,
                          usage.get("completion_tokens", 0) or 0, time.time() - start)

    def list_models(self):
        self._require_url()
        try:
            resp = requests.get(f"{self.base_url}/models", headers=self._headers(), timeout=30)
        except requests.RequestException as e:
            raise AIError(f"Could not reach {self.info.label} at {self.base_url}: {e}")
        if resp.status_code != 200:
            raise self._http_error(resp)
        data = resp.json()
        items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
        return sorted(str(m.get("id") or m.get("name")) for m in items if isinstance(m, dict))


class OllamaProvider(Provider):
    def complete(self, system, prompt, max_tokens=16000, effort=None, want_json=False):
        self._require_url()
        body = {"model": self.model, "stream": False,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        if want_json:
            body["format"] = "json"
        start = time.time()
        try:
            resp = requests.post(f"{self.base_url}/api/chat", json=body, timeout=TIMEOUT)
        except requests.RequestException:
            raise AIError(f"Could not reach Ollama at {self.base_url} - is it running? (ollama serve)")
        if resp.status_code != 200:
            if resp.status_code == 404:
                raise AIError(f"Ollama has no model '{self.model}' - pull it: ollama pull {self.model}")
            raise self._http_error(resp)
        data = resp.json()
        return Completion((data.get("message") or {}).get("content", ""),
                          data.get("prompt_eval_count", 0) or 0, data.get("eval_count", 0) or 0,
                          time.time() - start)

    def list_models(self):
        self._require_url()
        try:
            resp = requests.get(f"{self.base_url}/api/tags", timeout=30)
        except requests.RequestException:
            raise AIError(f"Could not reach Ollama at {self.base_url} - is it running? (ollama serve)")
        if resp.status_code != 200:
            raise self._http_error(resp)
        return sorted(m.get("name", "") for m in resp.json().get("models", []))


_KINDS = {"anthropic": AnthropicProvider, "openai": OpenAICompatProvider, "ollama": OllamaProvider}


def make_provider(name: str, model: Optional[str] = None, need_model: bool = True) -> Provider:
    if name not in config.PROVIDERS:
        raise AIError(f"Unknown AI provider '{name}'. Known: {', '.join(config.PROVIDERS)}")
    info = config.PROVIDERS[name]
    model = model or config.provider_settings(name).get("model") or info.default_model
    if need_model and not model:
        raise AIError(f"No model chosen for {info.label}. List them with "
                      f"'lixplore --ai models {name}', then: lixplore --ai use {name} MODEL")
    return _KINDS[info.kind](name, model or "")


def resolve(provider: Optional[str] = None, model: Optional[str] = None) -> Provider:
    """The provider for this run: --ai-provider/--ai-model, else the saved default."""
    config.load_env_file()
    default = config.get_default()
    # LIXPLORE_AI_PROVIDER / LIXPLORE_AI_MODEL: a default without a saved setup (GitHub Actions, the bot)
    provider = provider or os.environ.get("LIXPLORE_AI_PROVIDER", "").strip() or None
    model = model or (os.environ.get("LIXPLORE_AI_MODEL", "").strip() or None if provider else None)
    name = provider or default.get("provider")
    if not name:
        # No default saved: use the first provider with a key in the environment
        for candidate in config.PROVIDERS.values():
            if candidate.key_env and config.get_key(candidate.name)[0]:
                name = candidate.name
                break
    if not name:
        raise AIError("No AI provider is set up. Run: lixplore --ai setup\n"
                      "  (or set a key such as ANTHROPIC_API_KEY, or use a local model with Ollama)")
    if not model and name == default.get("provider"):
        model = default.get("model")
    return make_provider(name, model)

"""
LLM providers for CIPHER AI, with automatic fallback and an answer cache.

CIPHER tries each configured provider in order. When one is rate limited, out of
quota, down or misconfigured, the same request goes to the next one. When every
provider fails, the caller gets ProvidersUnavailable, with busy=True if any of them
was only busy or at its limit, so the app can show a friendly message.

Every provider here speaks the OpenAI-compatible chat completions API, so adding one
(for example Gemini) is one more Provider(...) entry in build_providers().
Only the `requests` package is needed.
"""

import hashlib
import json
import os
import threading
import time
from collections import OrderedDict

import requests

BUSY_MESSAGE = "CIPHER is busy or at its free limit right now. Please try again in a few minutes."
ERROR_MESSAGE = "Something went wrong. Please try again."
SETUP_MESSAGE = "No AI provider is set up yet. Add GROQ_API_KEY (and optionally OPENROUTER_API_KEY) to the server's environment variables."

# Status codes that mean "busy, at a limit or temporarily down": try the next provider.
# Groq uses 429 for rate limits and 413 when one request is over the tokens-per-minute
# limit; OpenRouter uses 402 when an account has no credits left.
BUSY_STATUSES = {402, 408, 409, 413, 429, 500, 502, 503, 504, 520, 522, 524, 529}


class ProviderError(Exception):
    def __init__(self, provider: str, status, message: str, busy: bool):
        super().__init__(f"{provider}: {status} {message}")
        self.provider, self.status, self.busy = provider, status, busy


class ProvidersUnavailable(Exception):
    """Raised when no provider could answer."""

    def __init__(self, errors: list):
        self.errors = errors
        self.busy = any(e.busy for e in errors)
        super().__init__("; ".join(str(e) for e in errors) or "No LLM provider is configured")

    @property
    def user_message(self) -> str:
        if not self.errors:
            return SETUP_MESSAGE
        return BUSY_MESSAGE if self.busy else ERROR_MESSAGE


class Answer:
    __slots__ = ("text", "provider", "model", "cached")

    def __init__(self, text: str, provider: str, model: str, cached: bool = False):
        self.text, self.provider, self.model, self.cached = text, provider, model, cached


class Provider:
    """One OpenAI-compatible chat completions endpoint."""

    def __init__(self, name: str, base_url: str, api_key: str, models: dict,
                 headers: dict = None, reasoning_models: str = None,
                 backup_model: str = None, timeout: float = 90):
        self.name = name
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.api_key = api_key
        self.models = models                    # mode -> model id; "default" covers any other mode
        self.headers = headers or {}
        self.reasoning_models = reasoning_models  # model ids starting with this accept reasoning_effort
        self.backup_model = backup_model        # same-provider retry when a model itself errors
        self.timeout = timeout

    def model_for(self, mode: str):
        return self.models.get(mode) or self.models.get("default")

    def complete(self, mode: str, messages: list, max_tokens: int, temperature: float,
                 reasoning_effort: str = None) -> tuple:
        model = self.model_for(mode)
        if not model:
            raise ProviderError(self.name, None, f"no model for mode {mode}", busy=False)
        try:
            return self._post(model, messages, max_tokens, temperature, reasoning_effort), model
        except ProviderError as e:
            # A model-specific error (retired model, bad parameter) on a text request:
            # retry once on this provider's backup model before moving on.
            if e.busy or not self.backup_model or model == self.backup_model or _has_image(messages):
                raise
            return self._post(self.backup_model, messages, max_tokens, temperature, reasoning_effort), self.backup_model

    def _post(self, model, messages, max_tokens, temperature, reasoning_effort, retried=False) -> str:
        body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
        if reasoning_effort and self.reasoning_models and model.startswith(self.reasoning_models):
            body["reasoning_effort"] = reasoning_effort
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", **self.headers}
        try:
            r = requests.post(self.url, headers=headers, json=body, timeout=self.timeout)
        except requests.RequestException as e:
            raise ProviderError(self.name, None, type(e).__name__, busy=True)

        if r.status_code != 200:
            busy = r.status_code in BUSY_STATUSES
            wait = _retry_after(r)
            # A short per-minute limit: wait a moment and try this provider once more.
            if busy and not retried and wait is not None and wait <= 3:
                time.sleep(wait)
                return self._post(model, messages, max_tokens, temperature, reasoning_effort, retried=True)
            raise ProviderError(self.name, r.status_code, _error_text(r), busy=busy)

        try:
            data = r.json()
        except ValueError:
            raise ProviderError(self.name, 200, "response was not JSON", busy=True)
        if data.get("error"):  # some providers report errors inside a 200 response
            err = data["error"] if isinstance(data["error"], dict) else {"message": str(data["error"])}
            code = err.get("code")
            raise ProviderError(self.name, code, str(err.get("message", ""))[:200],
                                busy=not isinstance(code, int) or code in BUSY_STATUSES)
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            text = ""
        if not text.strip():
            raise ProviderError(self.name, 200, "empty answer", busy=True)
        return text


class ProviderChain:
    def __init__(self, providers: list):
        self.providers = providers

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def complete(self, mode: str, messages: list, max_tokens: int = 4096, temperature: float = 0.6,
                 reasoning_effort: str = None, only: tuple = None) -> Answer:
        """Ask each provider in turn. `only` limits the call to the named providers."""
        errors = []
        for p in self.providers:
            if only and p.name not in only:
                continue
            try:
                text, model = p.complete(mode, messages, max_tokens, temperature, reasoning_effort)
                return Answer(text, p.name, model)
            except ProviderError as e:
                print(f"LLM provider failed: {e}")
                errors.append(e)
        raise ProvidersUnavailable(errors)


def build_providers(groq_models: dict, groq_backup_model: str = None) -> list:
    """The providers CIPHER uses, in order. A provider without its API key is skipped."""
    providers = []

    if os.getenv("GROQ_API_KEY"):
        providers.append(Provider(
            "groq", "https://api.groq.com/openai/v1", os.environ["GROQ_API_KEY"],
            models=groq_models, reasoning_models="openai/gpt-oss", backup_model=groq_backup_model,
        ))

    if os.getenv("OPENROUTER_API_KEY"):
        # "openrouter/free" picks any free model that is available and can handle the
        # request (for example one that reads images when the message has an image).
        providers.append(Provider(
            "openrouter", "https://openrouter.ai/api/v1", os.environ["OPENROUTER_API_KEY"],
            models={"default": os.getenv("OPENROUTER_MODEL", "openrouter/free")},
            headers={"X-Title": "CIPHER AI"}, timeout=120,
        ))

    # To add Gemini later, get a key in Google AI Studio and add an entry like this one
    # (check the current model id in Google's docs first):
    # if os.getenv("GEMINI_API_KEY"):
    #     providers.append(Provider(
    #         "gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
    #         os.environ["GEMINI_API_KEY"], models={"default": "<gemini model id>"},
    #     ))

    return providers


# ═══════════════════════════════════════════════════════
# ANSWER CACHE
# ═══════════════════════════════════════════════════════

class AnswerCache:
    """In-memory cache with a time limit, for answers to repeated identical requests.

    Keys always start with a scope (the signed-in user), so one user's answers can
    never reach another user. Everything that shapes the answer (mode, system prompt
    with any document context, recent history, the question) is part of the key.
    Lives in the server's memory, so it is cleared on every restart or deploy.
    """

    def __init__(self, ttl_seconds: int = 21600, max_items: int = 300):
        self.ttl, self.max_items = ttl_seconds, max_items
        self._items = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def key(scope: str, *parts) -> str:
        blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
        return f"{scope}:{hashlib.sha256(blob.encode()).hexdigest()}"

    def get(self, key: str):
        if self.ttl <= 0:
            return None
        with self._lock:
            item = self._items.get(key)
            if not item:
                return None
            if time.time() - item[0] > self.ttl:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return item[1]

    def put(self, key: str, value):
        if self.ttl <= 0:
            return
        with self._lock:
            self._items[key] = (time.time(), value)
            self._items.move_to_end(key)
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)

    def clear_scope(self, scope: str):
        with self._lock:
            for k in [k for k in self._items if k.startswith(scope + ":")]:
                del self._items[k]


def _has_image(messages: list) -> bool:
    return any(isinstance(m.get("content"), list) for m in messages)


def _retry_after(r):
    try:
        return float(r.headers.get("retry-after", ""))
    except ValueError:
        return None


def _error_text(r) -> str:
    try:
        err = r.json().get("error", {})
        return str(err.get("message", err) if isinstance(err, dict) else err)[:200]
    except Exception:
        return (r.text or "")[:200]

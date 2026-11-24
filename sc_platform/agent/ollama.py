"""Backend transport for local or tailnet Ollama and compatible HTTPS providers."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests


class AgentError(Exception):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


class OllamaToolFormatError(AgentError):
    """Ollama could not parse model-generated tool markup."""


@dataclass(frozen=True)
class Settings:
    base_url: str
    model: str
    max_iterations: int

    provider: str = "ollama"
    api_key: str | None = field(default=None, repr=False)

    @property
    def inference_location(self):
        if self.provider == "openai_compatible":
            return "cloud"
        return "tailnet" if self.base_url.startswith("https://") else "local"

    @property
    def target(self):
        return {"local": "Local Ollama", "tailnet": "Remote Ollama", "cloud": "The configured AI provider"}[
            self.inference_location]

    @classmethod
    def from_env(cls):
        try:
            provider = os.getenv("LLM_PROVIDER", "ollama")
            base = os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1").strip().rstrip("/")
            if any(char.isspace() or ord(char) < 32 or char == "\\" for char in base):
                raise ValueError
            url = urlsplit(base)
            host = url.hostname or ""
            model = os.getenv("LLM_MODEL", "qwen3.5:9b").strip()
            iterations = int(os.getenv("LLM_MAX_TOOL_ITERATIONS", "3"))
            key = os.getenv("LLM_API_KEY", "").strip() if provider == "openai_compatible" else None
            local = (url.scheme == "http" and host in {"127.0.0.1", "::1", "host.docker.internal"}
                     and url.port == 11434)
            https = url.scheme == "https" and url.port in {None, 443}
            tailnet = https and re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.ts\.net", host)
            cloud = https and re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", host) and key and key.isascii() and not any(
                char.isspace() or ord(char) < 32 or ord(char) == 127 for char in key)
            allowed = (provider == "ollama" and (local or tailnet) and "cloud" not in model.lower()
                       or provider == "openai_compatible" and cloud)
            if (not allowed or url.path != "/v1" or "@" in url.netloc
                    or url.query or url.fragment or not 1 <= iterations <= 5 or not 1 <= len(model) <= 100):
                raise ValueError
        except ValueError:
            raise AgentError("Check the configured AI provider, base URL, model, and tool iteration settings.") from None
        return cls(url.geturl(), model, iterations, provider, key)


class Ollama:
    def __init__(self, settings, session):
        self.settings = settings
        self.session = session

    def request(self, method, path, *, payload=None, timeout=5):
        settings = self.settings
        headers = {"Authorization": f"Bearer {settings.api_key}"} if settings.api_key else {}
        try:
            response = self.session.request(
                method, self.settings.base_url + path, json=payload,
                timeout=(3, timeout), allow_redirects=False, headers=headers,
            )
        except requests.Timeout:
            raise AgentError(f"{settings.target} did not respond before the timeout. Please retry.") from None
        except requests.RequestException:
            hint = {
                "local": "Start the Ollama service and retry.",
                "tailnet": "Check Tailscale and make sure Ollama is running on Windows.",
                "cloud": "Check the network and configured HTTPS endpoint.",
            }[settings.inference_location]
            raise AgentError(f"{settings.target} is unreachable. {hint}") from None
        if response.status_code == 404:
            raise AgentError("The AI provider returned HTTP 404. Check the configured endpoint and model.")
        if (settings.provider == "ollama" and response.status_code == 500 and payload and payload.get("tools")
                and "expected element type" in response.text
                and "<function>" in response.text.replace("\\u003c", "<").replace("\\u003e", ">")):
            raise OllamaToolFormatError(f"{settings.target} could not parse a generated tool call.", 502)
        if response.status_code != 200:
            raise AgentError(f"{settings.target} returned HTTP {response.status_code}. Check the service and model configuration.", 502)
        try:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError
            return body
        except ValueError:
            raise AgentError("The AI provider returned an invalid response.", 502) from None

    def ready(self):
        body = self.request("GET", "/models")
        models = body.get("data")
        if not isinstance(models, list):
            raise AgentError("The AI provider returned an invalid model list.", 502)
        if not any(isinstance(row, dict) and row.get("id") == self.settings.model for row in models):
            raise AgentError(f"The configured model is not listed by {self.settings.target}.")

    def complete(self, messages, tools=None):
        payload = {
            "model": self.settings.model, "messages": messages, "temperature": 0,
            "max_tokens": 450, "stream": False,
        }
        if self.settings.provider == "ollama":
            payload["reasoning_effort"] = "none"
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        else:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = self.request("POST", "/chat/completions", payload=payload, timeout=55)
        except OllamaToolFormatError:
            # The server rejected the generated markup before any tool ran.
            # Ask the same server once for a valid call. Connection errors never retry.
            hint = "Call a declared function using its exact name and named JSON arguments. Do not print markup."
            retry_messages = [{"role": "system", "content": messages[0]["content"] + "\n" + hint}, *messages[1:]]
            response = self.request("POST", "/chat/completions",
                                    payload=payload | {"messages": retry_messages}, timeout=55)
        try:
            message = response["choices"][0]["message"]
            if not isinstance(message, dict):
                raise TypeError
            return message
        except (KeyError, IndexError, TypeError):
            raise AgentError("The AI provider returned an invalid chat response.", 502) from None

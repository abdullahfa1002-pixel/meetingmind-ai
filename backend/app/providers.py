"""Backend-only interfaces for optional generation providers."""
import json
import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from . import generation_trace as trace


HOSTS = {
    "openai": ("OpenAI", "https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY", "gpt-4.1-mini"),
    "groq": ("Groq", "https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "GEMINI_API_KEY", "gemini-3.5-flash-lite"),
}


class ProviderError(Exception):
    pass


class InvalidOutput(ProviderError):
    pass


def local_completion(client, url, headers, payload):
    """Consume the local runner's SSE so cancellation can close its inference request."""
    body = {**payload, "stream": True, "stream_options": {"include_usage": True}}
    with client.stream("POST", url, headers=headers, json=body) as response:
        if not response.is_success or "text/event-stream" not in response.headers.get("Content-Type", ""):
            response.read()
            return response
        parts = []
        finish = None
        usage = {}
        for line in response.iter_lines():
            trace.check()
            if not line.startswith("data:"):
                continue
            item = line[5:].strip()
            if item == "[DONE]":
                break
            try:
                event = json.loads(item)
                usage = event.get("usage") or usage
                for choice in event.get("choices", []):
                    text = choice.get("delta", {}).get("content")
                    if isinstance(text, str):
                        parts.append(text)
                    finish = choice.get("finish_reason") or finish
            except (ValueError, AttributeError, TypeError):
                trace.reject("invalid_local_stream_event")
        return httpx.Response(200, json={"choices": [{"message": {"content": "".join(parts)},
                                                    "finish_reason": finish}], "usage": usage})


def decode_json(content, *, recover_notes=False, collection=None):
    collection = collection or ("notes" if recover_notes else None)
    if isinstance(content, str):
        content = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content.strip(), flags=re.I)
    try:
        result = json.loads(content)
    except (ValueError, TypeError):
        if not isinstance(content, str) or len(content) > 100_000:
            raise
        decoder = json.JSONDecoder()
        begin = content.find("{")
        if begin >= 0:
            try:
                result, _ = decoder.raw_decode(content, begin)
                trace.reject("json_wrapper_repaired")
                return result
            except ValueError:
                # Remove trailing delimiters outside strings only.
                cleaned = re.sub(r'("(?:[^"\\]|\\.)*")|,(?=\s*[}\]])', lambda match: match[1] or "", content)
                try:
                    result = json.loads(cleaned)
                    if isinstance(result, dict):
                        trace.reject("json_trailing_comma_repaired")
                        return result
                except ValueError:
                    pass
        start = re.search(r'\{\s*"' + re.escape(collection) + r'"\s*:\s*\[', content) if collection else None
        if not start:
            raise
        cursor = start.end()
        notes = []
        while cursor < len(content):
            while cursor < len(content) and (content[cursor].isspace() or content[cursor] == ","):
                cursor += 1
            try:
                note, cursor = decoder.raw_decode(content, cursor)
            except ValueError:
                break
            if not isinstance(note, dict):
                break
            notes.append(note)
        if not notes:
            raise
        trace.reject("json_partial_array_recovered")
        result = {collection: notes}
    if isinstance(result, list) and collection:
        result = {collection: result}
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


@dataclass(frozen=True)
class Provider:
    name: str
    label: str
    model: str
    url: str
    key: str = field(default="", repr=False)
    native_ollama: bool = False
    style: str = ""

    @property
    def cloud(self):
        return self.name in HOSTS

    def generate(self, system, user, tokens=600, schema=None):
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        messages = [{"role": "system", "content": system + self.style}, {"role": "user", "content": user}]
        payload = {"model": self.model, "messages": messages, "stream": False}
        if self.native_ollama:
            payload.update(format=schema or "json", keep_alive="30s",
                           options={"temperature": 0, "num_predict": tokens, "num_ctx": 4096})
        else:
            payload["response_format"] = {"type": "json_object"}
            if self.name == "groq" and self.model.startswith("openai/gpt-oss-"):
                payload["reasoning_effort"] = "low"
                tokens += 1024
            if self.name == "gemini" and self.model.startswith("gemini-3"):
                payload["reasoning_effort"] = "minimal"
                tokens += 1024
            if schema and self.name == "local" and os.getenv("MM_LOCAL_JSON_SCHEMA", "1") == "1":
                payload["response_format"] = {"type": "json_schema",
                                              "json_schema": {"name": "meetingmind", "schema": schema}}
                payload.update(temperature=0.1, repeat_penalty=1.08)
            if schema and (self.name in {"openai", "gemini"} or
                           self.name == "groq" and self.model.startswith("openai/gpt-oss-")):
                payload["response_format"] = {"type": "json_schema",
                                              "json_schema": {"name": "meetingmind", "schema": schema}}
            payload["max_completion_tokens" if self.name in {"openai", "groq"} else "max_tokens"] = tokens
        timeout = min(240, max(5, int(os.getenv("MM_LLM_TIMEOUT", "90"))))
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=8), follow_redirects=False,
                          trust_env=self.cloud) as client:
            for attempt in range(3):
                trace.check()
                try:
                    if self.native_ollama:
                        self.check_ollama_model(client)
                    with trace.timed("model", stage="Generating response"):
                        if self.name == "local" and trace.active.get() and os.getenv("MM_LOCAL_STREAM", "1") == "1":
                            response = local_completion(client, self.url, headers, payload)
                        else:
                            response = client.post(self.url, headers=headers, json=payload)
                    trace.check()
                except (httpx.TimeoutException, httpx.TransportError):
                    trace.reject("provider_connection_or_timeout")
                    if attempt == 2:
                        raise ProviderError(f"{self.label} did not respond. Check the provider connection and retry.") from None
                    trace.pause(2 ** attempt)
                    continue
                if response.status_code == 429 or response.status_code in {502, 503, 504}:
                    if attempt == 2:
                        raise ProviderError(f"{self.label} is rate limited or temporarily unavailable. Retry later.")
                    try:
                        delay = float(response.headers.get("Retry-After", ""))
                    except ValueError:
                        delay = 2 ** attempt
                    if delay > 15:
                        raise ProviderError(f"{self.label} requested a longer rate-limit delay. Retry later.")
                    trace.pause(max(0, delay))
                    continue
                if response.status_code in {401, 403}:
                    raise ProviderError(f"{self.label} rejected the credentials or model access.")
                if response.status_code == 404:
                    raise ProviderError(f"{self.label} could not find the selected model or endpoint. Check available models.")
                if not response.is_success:
                    raise ProviderError(f"{self.label} rejected the request (HTTP {response.status_code}). Check the model settings.")
                try:
                    with trace.timed("parsing", stage="Parsing response"):
                        result = response.json()
                        choice = result if self.native_ollama else result["choices"][0]
                        content = choice["message"]["content"]
                        usage = result.get("usage") or {}
                        finish = choice.get("finish_reason", choice.get("done_reason"))
                        trace.request_metadata(finish=finish if finish in {"stop", "length", "content_filter", "tool_calls",
                                                                          "load", "unload"} else "other",
                                               prompt_tokens=usage.get("prompt_tokens", result.get("prompt_eval_count")),
                                               output_tokens=usage.get("completion_tokens", result.get("eval_count")),
                                               prompt_chars=len(system) + len(user), output_chars=len(content or ""))
                        trace.raw(self.name, messages=messages, content=content)
                        properties = (schema or {}).get("properties", {})
                        collection = next((key for key in ("notes", "cards", "claims") if key in properties), None)
                        return decode_json(content, collection=collection)
                except (ValueError, KeyError, IndexError, TypeError):
                    trace.reject("invalid_or_empty_json")
                    raise InvalidOutput(f"{self.label} returned an incomplete or invalid structured response.") from None

    def check_ollama_model(self, client):
        response = client.post(self.url.rsplit("/", 1)[0] + "/show", json={"model": self.model})
        if not response.is_success:
            raise ProviderError("Ollama could not verify the model. Install a local model and start Ollama in local-only mode.")
        try:
            info = response.json()
            if not isinstance(info.get("model_info"), dict) or info.get("remote_host") or info.get("remote_model"):
                raise ProviderError("Select a locally installed Ollama model. Remote Ollama models are disabled.")
        except (ValueError, AttributeError):
            raise ProviderError("Ollama did not return local model information.") from None


def configure(name, model=None, *, consent=False):
    if name in HOSTS:
        label, url, key_name, default = HOSTS[name]
        if os.getenv("MM_CLOUD_PROVIDERS") == "0":
            raise ProviderError("Cloud generation is disabled for this workspace.")
        if not consent:
            raise ProviderError(f"Confirm that {label} may receive transcript text for this request.")
        key = os.getenv(key_name, "").strip()
        if not key:
            raise ProviderError(f"Set {key_name} in the backend environment to use {label}.")
        return Provider(name, label, model or os.getenv(f"MM_{name.upper()}_MODEL", default), url, key)
    if name == "ollama":
        url = os.getenv("MM_OLLAMA_URL") or (
            "" if os.getenv("MM_APP_ENV") == "production" else "http://127.0.0.1:11434")
        if not url:
            raise ProviderError("Set MM_OLLAMA_URL to enable the local-only Ollama service.")
        url = local_url(url)
        model = model or os.getenv("MM_OLLAMA_MODEL", "qwen2.5:1.5b")
        if re.search(r"(?:^|[-:/])cloud(?:$|[-:/])", model, re.IGNORECASE):
            raise ProviderError("Select a locally installed Ollama model. Remote Ollama models are disabled.")
        return Provider(name, "Ollama", model, url + "/api/chat", native_ollama=True)
    if name == "local":
        url = os.getenv("MM_LOCAL_LLM_URL", "")
        if not url:
            raise ProviderError("Set MM_LOCAL_LLM_URL to a running loopback OpenAI-compatible server.")
        return Provider(name, "Local model", model or os.getenv("MM_LOCAL_LLM_MODEL", "local"),
                        local_url(url) + "/v1/chat/completions", os.getenv("MM_LOCAL_LLM_API_KEY", "").strip())
    raise ProviderError("Choose a configured generative provider.")


def local_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1"}
            or parsed.username or parsed.password or parsed.path.rstrip("/") or parsed.query or parsed.fragment):
        raise ProviderError("Local inference must use a loopback HTTP address such as http://127.0.0.1:11434.")
    return value.rstrip("/")


def catalog():
    result = [{"id": name, "label": parts[0], "external": True,
               "configured": os.getenv("MM_CLOUD_PROVIDERS") != "0" and bool(os.getenv(parts[2], "").strip()),
               "model": os.getenv(f"MM_{name.upper()}_MODEL", parts[3])}
              for name, parts in HOSTS.items()]
    result.extend([
        {"id": "ollama", "label": "Ollama", "external": False,
         "configured": os.getenv("MM_APP_ENV") != "production" or bool(os.getenv("MM_OLLAMA_URL")),
         "model": os.getenv("MM_OLLAMA_MODEL", "qwen2.5:1.5b")},
        {"id": "local", "label": "Local OpenAI-compatible server", "external": False,
         "configured": bool(os.getenv("MM_LOCAL_LLM_URL")), "model": os.getenv("MM_LOCAL_LLM_MODEL", "local")},
    ])
    return result


def discover(name):
    provider = configure(name, consent=True)
    if provider.native_ollama:
        endpoint = provider.url.rsplit("/", 1)[0] + "/tags"
    else:
        endpoint = provider.url.rsplit("/chat/completions", 1)[0] + "/models"
    headers = {"Authorization": f"Bearer {provider.key}"} if provider.key else {}
    try:
        with httpx.Client(timeout=6, follow_redirects=False, trust_env=provider.cloud) as client:
            response = client.get(endpoint, headers=headers)
        if response.status_code in {401, 403}:
            raise ProviderError(f"{provider.label} rejected the credentials.")
        response.raise_for_status()
        data = response.json()
        models = [row.get("id") or row.get("name") for row in data.get("data", data.get("models", []))
                  if not row.get("remote_model") and not row.get("remote_host")]
        return {"status": "connected", "models": sorted({name for name in models if isinstance(name, str)}),
                "default_model": provider.model}
    except (httpx.HTTPError, ValueError, AttributeError):
        raise ProviderError(f"{provider.label} model discovery failed. Check that the service is running.") from None

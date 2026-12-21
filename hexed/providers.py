import json
import os
import urllib.error
import urllib.parse
import urllib.request


PROVIDERS = {
    "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY", "gpt-4o-mini"),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "llama-3.3-70b-versatile"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "openai/gpt-4o-mini"),
    "ollama": ("http://127.0.0.1:11434/v1/chat/completions", None, "llama3.2"),
}
DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
    "gemini": "gemini-2.0-flash",
    "groq": "llama-3.3-70b-versatile",
    "openrouter": "openai/gpt-4o-mini",
    "ollama": "llama3.2",
}
SUPPORTED_PROVIDERS = tuple(DEFAULT_MODELS)
KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}


class ProviderError(Exception):
    pass


def choose_model(messages, provider):
    prompt_size = sum(len(item["content"]) for item in messages)
    override = os.environ.get("HEXED_REASONING_MODEL") if prompt_size > 1200 else None
    if override:
        return override
    configured = os.environ.get("HEXED_MODEL")
    if configured:
        return configured
    return DEFAULT_MODELS[provider]


def _request(url, payload, headers):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        reason = error.read(1000).decode("utf-8", errors="replace")
        raise ProviderError(f"Provider returned HTTP {error.code}: {reason}") from error
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ProviderError(f"Provider request failed: {error}") from error


def _required_key(provider, api_key=None):
    if api_key:
        return api_key
    key_name = KEYS.get(provider) or PROVIDERS.get(provider, (None, None, None))[1]
    key = os.environ.get(key_name) if key_name else None
    if key_name and not key:
        raise ProviderError(f"{key_name} is not configured.")
    return key


def _complete_with(provider, model, messages, api_key=None):
    key = _required_key(provider, api_key)
    system = "You are HEXED (HEX), a composed, professional personal assistant. Be clear about uncertainty and never claim an action was completed unless verified."
    if provider in PROVIDERS:
        url = os.environ.get("OLLAMA_BASE_URL", PROVIDERS[provider][0]) if provider == "ollama" else PROVIDERS[provider][0]
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        data = _request(url, {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
        }, headers)
        return data["choices"][0]["message"]["content"]
    if provider == "anthropic":
        data = _request("https://api.anthropic.com/v1/messages", {
            "model": model,
            "max_tokens": 1200,
            "system": system,
            "messages": messages,
        }, {"x-api-key": key, "anthropic-version": "2023-06-01"})
        return "".join(part.get("text", "") for part in data["content"])
    if provider == "gemini":
        safe_model = urllib.parse.quote(model, safe="")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{safe_model}:generateContent"
        data = _request(url, {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": "user" if item["role"] == "user" else "model", "parts": [{"text": item["content"]}]}
                for item in messages
            ],
        }, {"x-goog-api-key": key})
        return "".join(part.get("text", "") for part in data["candidates"][0]["content"]["parts"])
    raise ProviderError(f"Unsupported provider: {provider}")


def complete(messages, selected_provider=None, api_key=None):
    if not messages:
        raise ProviderError("Conversation is empty.")
    provider = (selected_provider or os.environ.get("HEXED_PROVIDER", "")).strip().lower()
    if not provider:
        raise ProviderError("No AI provider is configured. Set HEXED_PROVIDER and the provider's API key.")
    fallback = [item.strip().lower() for item in os.environ.get("HEXED_FALLBACK_PROVIDERS", "").split(",") if item.strip()]
    providers = [provider, *[item for item in fallback if item != provider]]
    failures = []
    for candidate in providers:
        if candidate not in PROVIDERS and candidate not in KEYS:
            failures.append(f"{candidate}: unsupported provider")
            continue
        model = choose_model(messages, candidate)
        try:
            candidate_key = api_key if candidate == provider else None
            return {
                "text": _complete_with(candidate, model, messages, candidate_key),
                "provider": candidate,
                "model": model,
            }
        except (ProviderError, KeyError, IndexError, TypeError) as error:
            failures.append(f"{candidate}: {error}")
    raise ProviderError("; ".join(failures))

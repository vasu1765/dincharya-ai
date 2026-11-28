"""Stateless provider wire formats. No provider gets tools or database access."""
from dataclasses import dataclass
import json
import re

ENDPOINTS = {
    "sarvam": "https://api.sarvam.ai",
    "openai": "https://api.openai.com",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
}
# A compatible endpoint must additionally appear in the private owner allowlist.
HTTPS_ORIGIN = re.compile(r"https://(?:[a-z][a-z0-9-]{0,62}\.)+[a-z]{2,63}", re.ASCII)
MAX_RESPONSE = 65536
AUTH_HEADERS = {"sarvam": "api-subscription-key", "openai": "Authorization",
                "anthropic": "x-api-key", "gemini": "x-goog-api-key", "compatible": "Authorization"}


class CloudFailure(ValueError):
    """A fixed diagnostic category and optional status, without body or URL."""

    def __init__(self, category, status=None):
        super().__init__(category)
        self.category = category
        self.status = status


@dataclass(frozen=True)
class Completion:
    text: str | None
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    model: str
    state: str
    cache_write_tokens: int = 0


def endpoint_allowed(provider, endpoint, allowlist=()):
    if not isinstance(endpoint, str):
        return False
    if provider == "compatible":
        return (HTTPS_ORIGIN.fullmatch(endpoint) is not None and endpoint not in ENDPOINTS.values()
                and endpoint in allowlist)
    return ENDPOINTS.get(provider) == endpoint


def request_for(profile, key, instructions, prompt, schema, output_limit):
    p = profile
    if p.provider not in AUTH_HEADERS:
        raise CloudFailure("disabled_provider")
    auth = {AUTH_HEADERS[p.provider]: "Bearer " + key if p.provider in ("openai","compatible") else key}
    messages = [{"role": "system", "content": instructions}, {"role": "user", "content": prompt}]
    constraint = dict(name="dincharya_intent", strict=True, schema=schema)
    if p.provider == "openai":
        data = dict(model=p.model, instructions=instructions, input=prompt, max_output_tokens=output_limit,
                    text={"format": {"type": "json_schema", **constraint}}, store=False)
        if p.model.startswith("gpt-6"):
            data["reasoning"] = {"effort": "none"}
        return "/v1/responses", auth, data
    if p.provider == "anthropic":
        return "/v1/messages", auth | {"anthropic-version": "2023-06-01"}, dict(
            model=p.model, system=instructions, messages=messages[1:], max_tokens=output_limit,
            output_config={"format": {"type": "json_schema", "schema": schema}})
    if p.provider == "gemini":
        if not re.fullmatch(r"gemini-[a-z0-9.-]+", p.model):
            raise CloudFailure("model_id")
        return f"/v1beta/models/{p.model}:generateContent", auth, dict(
            systemInstruction={"parts": [{"text": instructions}]},
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            generationConfig={"maxOutputTokens": output_limit, "responseMimeType": "application/json",
                              "responseJsonSchema": schema, "candidateCount": 1})
    payload = dict(model=p.model, messages=messages, stream=False, max_tokens=output_limit,
                   response_format={"type": "json_schema", "json_schema": constraint})
    if p.provider == "sarvam":
        payload["reasoning_effort"] = None
        return "/v2/chat/completions", auth, payload
    if p.provider == "compatible":
        return "/v1/chat/completions", auth, payload
    raise CloudFailure("disabled_provider")


def _unpack(provider, raw):
    if provider == "openai":
        usage = raw["usage"]
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens", 0)
        written = (usage.get("input_tokens_details") or {}).get("cache_write_tokens", 0)
        calls = [item for item in raw["output"] if item["type"] not in ("reasoning", "message")]
        chunks = [c for item in raw["output"] if item["type"] == "message" and item.get("role", "assistant") == "assistant"
                  for c in item["content"]]
        chunks = chunks if not calls and len(chunks) == 1 and chunks[0]["type"] == "output_text" else []
        return Completion(chunks[0]["text"] if chunks else None, usage["input_tokens"], usage["output_tokens"],
                          cached, raw["model"], raw["status"], written)
    if provider == "anthropic":
        usage = raw["usage"]
        cached = usage.get("cache_read_input_tokens", 0)
        written = usage.get("cache_creation_input_tokens", 0)
        counts = (usage["input_tokens"], cached, written)
        if any(type(n) is not int or n < 0 for n in counts):
            raise CloudFailure("usage_envelope")
        content = raw["content"]
        text = content[0]["text"] if len(content) == 1 and content[0]["type"] == "text" else None
        return Completion(text, sum(counts), usage["output_tokens"], cached, raw["model"],
                          "completed" if raw["stop_reason"] == "end_turn" else "refused", written)
    if provider == "gemini":
        usage = raw["usageMetadata"]
        output = usage.get("candidatesTokenCount", 0)
        thinking = usage.get("thoughtsTokenCount", 0)
        if any(type(n) is not int or n < 0 for n in (output, thinking)):
            raise CloudFailure("usage_envelope")
        candidates = raw.get("candidates", [])
        candidate = candidates[0] if len(candidates) == 1 else {}
        parts = candidate.get("content", {}).get("parts", [])
        text = parts[0].get("text") if len(parts) == 1 and not parts[0].get("thought") else None
        return Completion(text, usage["promptTokenCount"], output + thinking,
                          usage.get("cachedContentTokenCount", 0), raw["modelVersion"],
                          "completed" if candidate.get("finishReason") == "STOP" else "refused")
    usage = raw["usage"]
    choices = raw["choices"]
    choice = choices[0] if len(choices) == 1 else {}
    msg = choice.get("message", {})
    text = msg.get("content") if not any(msg.get(k) for k in ("tool_calls", "function_call", "refusal")) else None
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return Completion(text, usage["prompt_tokens"], usage["completion_tokens"], cached, raw["model"],
                      "completed" if choice.get("finish_reason") == "stop" else "refused")


def complete(client, profile, key, instructions, prompt, schema, *, input_limit, output_limit):
    path, headers, data = request_for(profile, key, instructions, prompt, schema, output_limit)
    with client.stream("POST", profile.endpoint + path, headers=headers, json=data) as response:
        if response.status_code != 200:
            raise CloudFailure("http_status", response.status_code)
        body = bytearray()
        for piece in response.iter_bytes():
            if len(body) + len(piece) > MAX_RESPONSE:
                raise CloudFailure("response_size")
            body.extend(piece)
    try:
        result = _unpack(profile.provider, json.loads(body))
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        if isinstance(exc, CloudFailure):
            raise
        raise CloudFailure("response_shape") from None
    counts = (result.input_tokens, result.output_tokens, result.cached_tokens, result.cache_write_tokens)
    if (any(type(n) is not int or n < 0 for n in counts)
            or result.input_tokens > input_limit or result.output_tokens > output_limit
            or result.cached_tokens + result.cache_write_tokens > result.input_tokens):
        raise CloudFailure("usage_envelope")
    if result.model != profile.model:
        raise CloudFailure("model_identity")
    if result.text is not None and not isinstance(result.text, str):
        raise CloudFailure("response_shape")
    return result

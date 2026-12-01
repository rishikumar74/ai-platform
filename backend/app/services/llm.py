"""Thin client for any OpenAI-compatible Chat Completions API (OpenAI, Groq, Ollama, Gemini...)."""
import json
import logging
import re

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)


class LLMNotConfigured(Exception):
    """Raised when no API key is set in backend/.env."""


class LLMError(Exception):
    """Raised when the LLM provider returns an error or an unusable response."""


NOT_CONFIGURED_MSG = (
    "AI generation is not configured. Add LLM_API_KEY (and optionally LLM_BASE_URL / LLM_MODEL) "
    "to backend/.env and restart the backend. See README section 'Configure the LLM'."
)


def is_configured() -> bool:
    return get_settings().llm_configured


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_reasoning_param_supported = True  # switched off if the provider rejects reasoning_effort


def _post(body: dict) -> httpx.Response:
    settings = get_settings()
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {settings.llm_api_key}", "Content-Type": "application/json"}
    try:
        return httpx.post(url, headers=headers, json=body, timeout=settings.llm_timeout_seconds)
    except httpx.TimeoutException:
        raise LLMError("The AI provider took too long to respond. Please try again.")
    except httpx.HTTPError as exc:
        raise LLMError(f"Could not reach the AI provider at {settings.llm_base_url} ({exc.__class__.__name__}).")


def _message_text(message: dict) -> str:
    """Extract the final answer from a chat message.

    Reasoning models (gpt-oss, DeepSeek-R1, Qwen3...) return their chain of thought either in a
    separate `reasoning` / `reasoning_content` field (ignored here) or inline as <think>...</think>
    (stripped). Some providers return content as a list of parts."""
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    content = _THINK_RE.sub("", content or "")
    if "<think>" in content.lower():  # unterminated thinking block: keep what follows it, if anything
        content = content[content.lower().rfind("</think>") + 8 :] if "</think>" in content.lower() else ""
    return content.strip()


def chat(messages: list[dict], temperature: float = 0.3, max_tokens: int = 2000) -> str:
    global _reasoning_param_supported
    settings = get_settings()
    if not settings.llm_configured:
        raise LLMNotConfigured(NOT_CONFIGURED_MSG)

    body = {"model": settings.llm_model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    effort = settings.llm_reasoning_effort.strip().lower()
    if effort == "auto":  # gpt-oss models think a lot by default; "low" keeps answers quick
        effort = "low" if "gpt-oss" in settings.llm_model.lower() else ""
    if effort and effort != "none" and _reasoning_param_supported:
        body["reasoning_effort"] = effort

    resp = _post(body)
    if resp.status_code == 400 and "reasoning" in resp.text.lower() and "reasoning_effort" in body:
        # Model does not support reasoning_effort: drop it for this and later calls
        log.warning("Provider rejected reasoning_effort; retrying without it")
        _reasoning_param_supported = False
        body.pop("reasoning_effort")
        resp = _post(body)

    if resp.status_code == 401:
        raise LLMError("The AI provider rejected the API key (401). Check LLM_API_KEY in backend/.env.")
    if resp.status_code == 404:
        raise LLMError(f"Model or endpoint not found (404). Check LLM_BASE_URL and LLM_MODEL ('{settings.llm_model}').")
    if resp.status_code == 429:
        raise LLMError("The AI provider rate limit was reached (429). Wait a moment and try again.")
    if resp.status_code >= 400:
        snippet = resp.text[:300]
        if "decommissioned" in snippet or "model_not_found" in snippet or "does not exist" in snippet:
            raise LLMError(f"The model '{settings.llm_model}' is not available at this provider. Set LLM_MODEL in backend/.env (for Groq: openai/gpt-oss-20b).")
        raise LLMError(f"AI provider error {resp.status_code}: {snippet}")

    try:
        choice = resp.json()["choices"][0]
        message = choice["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise LLMError("The AI provider returned an unexpected response format.")
    content = _message_text(message)
    if not content and choice.get("finish_reason") == "length" and max_tokens < 6000:
        # A reasoning model spent the whole budget thinking; give it more room once.
        log.warning("Empty answer with finish_reason=length, retrying with a larger token budget")
        return chat(messages, temperature=temperature, max_tokens=max_tokens * 3)
    if not content:
        raise LLMError("The AI provider returned an empty response. Try again or use a different model.")
    return content


def extract_json(text: str):
    """Parse JSON from an LLM reply, tolerating ```json fences and surrounding prose."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE | re.MULTILINE).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start, end = cleaned.find(open_ch), cleaned.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError("The AI response could not be parsed as JSON. Please try again.")


def chat_json(messages: list[dict], temperature: float = 0.2, max_tokens: int = 2000):
    """Ask for JSON; retry once with a stricter reminder if the first reply is not valid JSON."""
    reply = chat(messages, temperature=temperature, max_tokens=max_tokens)
    try:
        return extract_json(reply)
    except LLMError:
        log.warning("LLM returned non-JSON, retrying once")
        retry = messages + [
            {"role": "assistant", "content": reply},
            {"role": "user", "content": "Return ONLY valid JSON matching the requested schema. No prose, no markdown."},
        ]
        return extract_json(chat(retry, temperature=0.0, max_tokens=max_tokens))

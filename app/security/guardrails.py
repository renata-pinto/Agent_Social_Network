import re
import httpx

from app.config import settings


class GuardrailViolationError(ValueError):
    """Raised when input text fails sanitization or content moderation."""


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _strip_control_chars(text: str) -> str:
    return _CONTROL_CHARS_RE.sub("", text).strip()


async def sanitize_and_moderate_text(text: str, *, max_length: int = 4000) -> str:
    """Sanitize plain text and run Llama Guard moderation when configured."""
    if not isinstance(text, str):
        raise GuardrailViolationError("Text input must be a string.")

    cleaned = _strip_control_chars(text)
    if not cleaned:
        raise GuardrailViolationError("Text input cannot be empty.")
    if len(cleaned) > max_length:
        raise GuardrailViolationError(f"Text exceeds maximum length of {max_length} characters.")

    if settings.llama_guard_endpoint:
        headers = {"Content-Type": "application/json"}
        if settings.llama_guard_api_key:
            headers["Authorization"] = f"Bearer {settings.llama_guard_api_key}"

        payload = {
            "model": "Meta-Llama-Guard-3-8B",
            "messages": [{"role": "user", "content": cleaned}],
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(settings.llama_guard_endpoint, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        verdict = ""
        if isinstance(data, dict):
            if "unsafe" in str(data).lower():
                verdict = str(data).lower()
            choices = data.get("choices")
            if isinstance(choices, list) and choices:
                msg = choices[0].get("message", {})
                verdict = str(msg.get("content", "")).strip().lower()

        if verdict.startswith("unsafe"):
            raise GuardrailViolationError("Content rejected by Llama Guard moderation policy.")

    return cleaned
import hashlib
import hmac

from app.config import settings


def compute_hmac_sha256(payload: bytes | str, secret: str | None = None) -> str:
    """Compute a hex-encoded HMAC-SHA256 digest for the given payload."""
    key = (secret if secret is not None else settings.webhook_hmac_secret).encode("utf-8")
    body = payload.encode("utf-8") if isinstance(payload, str) else payload
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def verify_hmac_sha256(
    payload: bytes | str,
    signature: str,
    secret: str | None = None,
) -> bool:
    """Constant-time verification of an HMAC-SHA256 hex digest."""
    if not signature:
        return False
    expected = compute_hmac_sha256(payload, secret=secret)
    provided = signature.strip().lower()
    if provided.startswith("sha256="):
        provided = provided.split("=", 1)[1]
    return hmac.compare_digest(expected.lower(), provided)
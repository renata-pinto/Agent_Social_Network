import hashlib
import hmac


def sign_webhook_payload(secret: str, raw_body: str) -> str:
    """Compute an HMAC-SHA256 hex signature for a webhook payload."""
    return hmac.new(
        key=secret.encode("utf-8"),
        msg=raw_body.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()
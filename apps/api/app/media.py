import base64
import hashlib
import hmac
import time


class MediaTokenError(Exception):
    pass


def _b64encode(value):
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")


def _b64decode(value):
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding).decode("utf-8")


def sign_media_token(sample_id, secret, ttl_seconds=3600):
    expires = int(time.time()) + int(ttl_seconds)
    payload = _b64encode(sample_id + ":" + str(expires))
    signature = hmac.new(
        secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256
    ).hexdigest()[:32]
    return payload + "." + signature


def verify_media_token(token, secret):
    try:
        payload, signature = token.rsplit(".", 1)
    except ValueError:
        raise MediaTokenError("malformed token")
    expected = hmac.new(
        secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256
    ).hexdigest()[:32]
    if not hmac.compare_digest(expected, signature):
        raise MediaTokenError("bad signature")
    try:
        decoded = _b64decode(payload)
        sample_id, expires = decoded.rsplit(":", 1)
        expires = int(expires)
    except Exception:
        raise MediaTokenError("malformed payload")
    if expires < int(time.time()):
        raise MediaTokenError("expired token")
    return sample_id


def media_url(base_url, token):
    return base_url.rstrip("/") + "/api/v1/media/" + token

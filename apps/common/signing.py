import hashlib
import hmac
import time

from django.conf import settings

MAX_AGE_SECONDS = 300  


def sign(body: bytes, timestamp: str) -> str:
    message = timestamp.encode() + b"." + body
    key = settings.INTERNAL_API_SECRET.encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def is_valid_signature(body: bytes, timestamp, signature) -> bool:
    try:
        age = abs(time.time() - int(timestamp))
    except (TypeError, ValueError):
        return False
    if age > MAX_AGE_SECONDS:
        return False
    
    return hmac.compare_digest(sign(body, timestamp), signature or "")
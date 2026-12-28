import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote


def generate_totp_secret(length_bytes: int = 20) -> str:
    """Generate a Base32-encoded TOTP secret compatible with Google Authenticator / Authy."""
    return base64.b32encode(secrets.token_bytes(length_bytes)).decode("ascii").rstrip("=")


def _normalize_b32(secret: str) -> bytes:
    cleaned = secret.strip().replace(" ", "").upper()
    padded = cleaned + "=" * (-len(cleaned) % 8)
    return base64.b32decode(padded, casefold=True)


def generate_totp_code(secret: str, for_time: int | None = None, step_seconds: int = 30, digits: int = 6) -> str:
    counter = int((for_time if for_time is not None else time.time()) // step_seconds)
    key = _normalize_b32(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_code(secret: str, code: str, window: int = 1, step_seconds: int = 30) -> bool:
    cleaned = "".join(ch for ch in code if ch.isdigit())
    if len(cleaned) != 6 or not secret:
        return False
    now = int(time.time())
    for delta in range(-window, window + 1):
        expected = generate_totp_code(secret, for_time=now + delta * step_seconds, step_seconds=step_seconds)
        if hmac.compare_digest(expected, cleaned):
            return True
    return False


def build_otpauth_uri(secret: str, email: str, issuer: str = "TrustShare") -> str:
    label = quote(f"{issuer}:{email}", safe=":")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def generate_recovery_codes(count: int = 8) -> list[str]:
    return [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}".upper() for _ in range(count)]

"""Key generation and verification (DESIGN.md, D2).

A key looks like  qk_<prefix>_<secret>:
  prefix  8 hex chars, public, only used to find the row quickly
  secret  64 hex chars = 256 bits of randomness

We store HMAC-SHA256(pepper, secret). The pepper lives only in the environment,
so a database dump alone cannot be used to check or build a key. HMAC rather than
a slow password hash because the secret is already unguessable, and this runs on
every request.
"""

import hmac
import re
import secrets
from dataclasses import dataclass
from hashlib import sha256

_KEY_PATTERN = re.compile(r"qk_([0-9a-f]{8})_([0-9a-f]{64})")


@dataclass(frozen=True)
class ParsedKey:
    prefix: str
    secret: str


@dataclass(frozen=True)
class GeneratedKey:
    prefix: str
    secret: str

    @property
    def full(self) -> str:
        return f"qk_{self.prefix}_{self.secret}"


def generate_key() -> GeneratedKey:
    return GeneratedKey(prefix=secrets.token_hex(4), secret=secrets.token_hex(32))


def parse_key(raw: str) -> ParsedKey | None:
    match = _KEY_PATTERN.fullmatch(raw)
    if match is None:
        return None
    return ParsedKey(prefix=match.group(1), secret=match.group(2))


def hash_secret(pepper: str, secret: str) -> bytes:
    return hmac.new(pepper.encode(), secret.encode(), sha256).digest()


def hashes_match(a: bytes, b: bytes) -> bool:
    return hmac.compare_digest(a, b)


def tokens_match(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())

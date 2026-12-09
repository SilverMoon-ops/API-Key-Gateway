import re

import pytest

from app.security import generate_key, hash_secret, hashes_match, parse_key


def test_generated_key_has_the_documented_shape() -> None:
    key = generate_key()
    assert re.fullmatch(r"qk_[0-9a-f]{8}_[0-9a-f]{64}", key.full)
    assert parse_key(key.full) == parse_key(f"qk_{key.prefix}_{key.secret}")


def test_generated_keys_are_unique() -> None:
    keys = {generate_key().full for _ in range(2000)}
    assert len(keys) == 2000


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        "qk_",
        "not-a-key",
        "qk_abcd1234_short",
        "QK_abcd1234_" + "a" * 64,
        "qk_ABCD1234_" + "a" * 64,
        "qk_abcd1234_" + "g" * 64,
        "qk_abcd1234_" + "a" * 65,
        " qk_abcd1234_" + "a" * 64,
        "qk_abcd1234_" + "a" * 64 + "\n",
    ],
)
def test_parse_rejects_anything_that_is_not_exactly_a_key(garbage: str) -> None:
    assert parse_key(garbage) is None


def test_hash_is_32_bytes_and_deterministic() -> None:
    first = hash_secret("pepper-pepper-pepper", "a" * 64)
    assert len(first) == 32
    assert hashes_match(first, hash_secret("pepper-pepper-pepper", "a" * 64))


def test_hash_depends_on_the_pepper() -> None:
    """Without the pepper the stored hash cannot be reproduced, even knowing the secret."""
    secret = "a" * 64
    assert not hashes_match(
        hash_secret("pepper-one-000000000", secret), hash_secret("pepper-two-000000000", secret)
    )


def test_hash_depends_on_the_secret() -> None:
    pepper = "pepper-pepper-pepper"
    assert not hashes_match(hash_secret(pepper, "a" * 64), hash_secret(pepper, "b" * 64))

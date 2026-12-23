from datetime import timedelta

import jwt
import pytest

from app.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def test_hash_and_verify_password() -> None:
    hashed = hash_password("secret123")
    assert verify_password("secret123", hashed) is True
    assert verify_password("wrong", hashed) is False


def test_access_token_payload() -> None:
    token = create_access_token(42)
    payload = decode_token(token)
    assert payload["sub"] == "42"
    assert payload["type"] == "access"
    assert "exp" in payload


def test_refresh_token_type() -> None:
    token = create_refresh_token(7)
    payload = decode_token(token)
    assert payload["type"] == "refresh"


def test_decode_garbage_raises() -> None:
    with pytest.raises(jwt.PyJWTError):
        decode_token("not-a-token")


def test_decode_expired_raises() -> None:
    token = create_access_token(1, expires_delta=timedelta(minutes=-1))
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(token)

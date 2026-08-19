import secrets
import warnings
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings

settings = get_settings()

if settings.jwt_secret_key:
    _JWT_SECRET_KEY = settings.jwt_secret_key
else:
    _JWT_SECRET_KEY = secrets.token_urlsafe(48)
    warnings.warn(
        'JWT_SECRET_KEY is not set; generated a random in-process secret. '
        'Tokens will not survive a restart and this is unsafe for production. '
        'Set JWT_SECRET_KEY in the environment.',
        stacklevel=2,
    )


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))


def create_access_token(subject: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload: dict[str, Any] = {'sub': subject, 'role': role, 'exp': expire}
    return jwt.encode(payload, _JWT_SECRET_KEY, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, _JWT_SECRET_KEY, algorithms=[settings.jwt_algorithm])

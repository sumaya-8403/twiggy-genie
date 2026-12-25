"""Passwords and login tokens."""
import hashlib
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import TOKEN_DAYS
from .db import get_db
from .errors import TwiggyError
from .models import Token, User

hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False)
# Checked when the email is unknown, so both kinds of failed login take the same time.
DUMMY_HASH = hasher.hash("not a real password")


def password_matches(password_hash: str | None, password: str) -> bool:
    try:
        hasher.verify(password_hash or DUMMY_HASH, password)
        return password_hash is not None
    except VerificationError:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(db: Session, user: User) -> str:
    """Only the hash is stored, so a leaked database contains no usable tokens."""
    token = secrets.token_urlsafe(32)
    db.add(Token(token_hash=hash_token(token), user_id=user.id,
                 expires_at=time.time() + TOKEN_DAYS * 86400))
    db.commit()
    return token


def user_from_token(db: Session, token: str) -> User | None:
    row = db.get(Token, hash_token(token))
    if row is None or row.expires_at < time.time():
        return None
    return db.get(User, row.user_id)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    user = user_from_token(db, credentials.credentials) if credentials else None
    if user is None:
        raise TwiggyError("UNAUTHORIZED", "Log in first.", 401)
    return user

from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from typing import Protocol
from uuid import UUID, uuid4

from shop.common import Problem


class Users(Protocol):
    def add(self, user_id: UUID, digest: bytes) -> None: ...
    def find(self, digest: bytes) -> UUID | None: ...


@dataclass(frozen=True)
class Session:
    user_id: UUID
    token: str


def digest(token: str) -> bytes:
    return sha256(token.encode()).digest()


def register(users: Users) -> Session:
    session = Session(uuid4(), token_urlsafe(32))
    users.add(session.user_id, digest(session.token))
    return session


def authenticate(users: Users, token: str) -> UUID:
    user = users.find(digest(token)) if len(token) == 43 else None
    if user is None:
        raise Problem(401, "invalid_token", "Podaj ważny token użytkownika.")
    return user

from uuid import UUID

from shop.adapters.db import Database


class UserStore:
    def __init__(self, database: Database):
        self.database = database

    def add(self, user_id: UUID, digest: bytes) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO identity.users (id, token_digest) VALUES (%s, %s)",
                (user_id, digest),
            )

    def find(self, digest: bytes) -> UUID | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT id FROM identity.users WHERE token_digest = %s", (digest,),
            ).fetchone()
            return row["id"] if row is not None else None

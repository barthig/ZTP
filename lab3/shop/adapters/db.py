from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

import psycopg
from psycopg.rows import dict_row


class Database:
    def __init__(self, url: str):
        self.url = url

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection]:
        with psycopg.connect(self.url, row_factory=dict_row, connect_timeout=3) as connection:
            yield connection


def database_now(connection: psycopg.Connection) -> datetime:
    return connection.execute("SELECT clock_timestamp() AS now").fetchone()["now"]

from dataclasses import asdict
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from shop.adapters.db import Database, database_now
from shop.contracts import OrderedItem, OrderRequested
from shop.orders.application import start_order
from shop.orders.domain import Notification, Purchase


class PurchaseTransaction:
    def __init__(self, connection: Connection):
        self.connection = connection

    def start(self, order: Purchase, user_id: UUID, notification: Notification) -> None:
        self.connection.execute(
            """
            INSERT INTO orders.purchases
                (id, user_id, cart_id, items, total_cents, submitted_at, started_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                order.id, user_id, order.cart_id, Jsonb([asdict(item) for item in order.items]),
                order.total_cents, order.submitted_at, order.started_at,
            ),
        )
        self.connection.execute(
            """
            INSERT INTO orders.notifications (order_id, user_id, created_at, message)
            VALUES (%s, %s, %s, %s) ON CONFLICT (order_id) DO NOTHING
            """,
            (notification.order_id, user_id, notification.created_at, notification.message),
        )


class OrderProjection:
    def __init__(self, database: Database):
        self.database = database

    def find(self, order_id: UUID, user_id: UUID) -> Purchase | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT id, cart_id, items, total_cents, submitted_at, started_at
                FROM orders.purchases WHERE id = %s AND user_id = %s
                """,
                (order_id, user_id),
            ).fetchone()
            if row is None:
                return None
            row["items"] = tuple(OrderedItem(**item) for item in row["items"])
            return Purchase(**row)

    def notifications(self, user_id: UUID) -> list[Notification]:
        with self.database.transaction() as connection:
            rows = connection.execute(
                """
                SELECT order_id, created_at, message FROM orders.notifications
                WHERE user_id = %s ORDER BY created_at DESC, order_id DESC
                """,
                (user_id,),
            )
            return [Notification(**row) for row in rows]


def process_next_order(database: Database) -> bool:
    with database.transaction() as connection:
        row = connection.execute(
            """
            SELECT order_id, payload, submitted_at FROM messaging.order_requested
            ORDER BY submitted_at, order_id LIMIT 1 FOR UPDATE SKIP LOCKED
            """,
        ).fetchone()
        if row is None:
            return False

        payload = row["payload"]
        event = OrderRequested(
            row["order_id"],
            UUID(payload["user_id"]),
            UUID(payload["cart_id"]),
            tuple(OrderedItem(**item) for item in payload["items"]),
            payload["total_cents"],
        )
        start_order(PurchaseTransaction(connection), event, row["submitted_at"], database_now(connection))
        # If processing fails, the transaction rolls back both effects and keeps the message.
        connection.execute(
            "DELETE FROM messaging.order_requested WHERE order_id = %s", (event.order_id,),
        )
        return True

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from shop.adapters.db import Database, database_now
from shop.carts.domain import Cart, CartView, Item, cart_not_found
from shop.contracts import OrderRequested


class BasketTransaction:
    def __init__(self, connection: Connection, cart: Cart):
        self.connection = connection
        self.cart = cart

    def now(self) -> datetime:
        return database_now(self.connection)

    def reserve(self, item: Item) -> bool:
        # The unique product_id serializes competing carts. Even before cleanup,
        # PostgreSQL can atomically transfer an expired reservation to a new cart.
        result = self.connection.execute(
            """
            INSERT INTO carts.items AS reservation
                (product_id, cart_id, name, unit_price_cents, expires_at)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (product_id) DO UPDATE SET
                cart_id = EXCLUDED.cart_id,
                name = EXCLUDED.name,
                unit_price_cents = EXCLUDED.unit_price_cents,
                expires_at = EXCLUDED.expires_at
            WHERE reservation.expires_at <= clock_timestamp()
            RETURNING product_id
            """,
            (
                item.product_id, self.cart.id, item.name, item.unit_price_cents,
                self.cart.expires_at,
            ),
        )
        return result.fetchone() is not None

    def remove(self, product_id: int) -> bool:
        result = self.connection.execute(
            "DELETE FROM carts.items WHERE cart_id = %s AND product_id = %s",
            (self.cart.id, product_id),
        )
        return result.rowcount == 1

    def extend_deadline(self, lifetime: timedelta) -> None:
        expires_at = self.now() + lifetime
        # The cart lock is still held. All its remaining reservations receive
        # the same deadline and commit together with the product modification.
        self.connection.execute(
            "UPDATE carts.items SET expires_at = %s WHERE cart_id = %s",
            (expires_at, self.cart.id),
        )
        self.connection.execute(
            "UPDATE carts.baskets SET expires_at = %s WHERE id = %s",
            (expires_at, self.cart.id),
        )

    def items(self) -> tuple[Item, ...]:
        rows = self.connection.execute(
            """
            SELECT product_id, name, unit_price_cents
            FROM carts.items WHERE cart_id = %s ORDER BY product_id FOR UPDATE
            """,
            (self.cart.id,),
        )
        return tuple(Item(**row) for row in rows)

    def close(self, event: OrderRequested) -> None:
        items = [asdict(item) for item in event.items]
        payload = {
            "user_id": str(event.user_id),
            "cart_id": str(event.cart_id),
            "items": items,
            "total_cents": event.total_cents,
        }
        self.connection.execute(
            "UPDATE carts.baskets SET order_id = %s, snapshot = %s WHERE id = %s",
            (event.order_id, Jsonb(items), self.cart.id),
        )
        self.connection.execute("DELETE FROM carts.items WHERE cart_id = %s", (self.cart.id,))
        self.connection.execute(
            """
            INSERT INTO messaging.order_requested (order_id, payload, submitted_at)
            VALUES (%s, %s, clock_timestamp())
            """,
            (event.order_id, Jsonb(payload)),
        )


class CartStore:
    def __init__(self, database: Database):
        self.database = database

    def create(self, cart_id: UUID, user_id: UUID, lifetime: timedelta) -> Cart:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                INSERT INTO carts.baskets (id, user_id, expires_at)
                VALUES (%s, %s, clock_timestamp() + %s)
                RETURNING id, user_id, expires_at, order_id
                """,
                (cart_id, user_id, lifetime),
            ).fetchone()
            return Cart(**row)

    @contextmanager
    def lock(self, cart_id: UUID, user_id: UUID) -> Iterator[BasketTransaction]:
        with self.database.transaction() as connection:
            # Serialize writes to the same cart across every API replica. Scope
            # the lock to the owner and commit line changes and outbox together.
            row = connection.execute(
                """
                SELECT id, user_id, expires_at, order_id FROM carts.baskets
                WHERE id = %s AND user_id = %s FOR UPDATE
                """,
                (cart_id, user_id),
            ).fetchone()
            if row is None:
                raise cart_not_found()
            yield BasketTransaction(connection, Cart(**row))

    def remove_expired(self) -> int:
        with self.database.transaction() as connection:
            return connection.execute(
                """
                WITH expired AS (
                    SELECT id FROM carts.baskets
                    WHERE order_id IS NULL AND expires_at <= statement_timestamp()
                    ORDER BY expires_at, id LIMIT 100 FOR UPDATE SKIP LOCKED
                )
                DELETE FROM carts.baskets USING expired WHERE baskets.id = expired.id
                """,
            ).rowcount


class CartProjection:
    def __init__(self, database: Database):
        self.database = database

    def find(self, cart_id: UUID, user_id: UUID) -> CartView | None:
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT basket.id, basket.user_id, basket.expires_at, basket.order_id,
                       COALESCE(basket.snapshot, (
                           SELECT jsonb_agg(
                               jsonb_build_object(
                                   'product_id', product_id,
                                   'name', name,
                                   'unit_price_cents', unit_price_cents
                               ) ORDER BY product_id
                           ) FROM carts.items WHERE cart_id = basket.id
                       ), '[]'::jsonb) AS items
                FROM carts.baskets AS basket
                WHERE basket.id = %s AND basket.user_id = %s
                  AND (basket.order_id IS NOT NULL OR basket.expires_at > statement_timestamp())
                """,
                (cart_id, user_id),
            ).fetchone()
            if row is None:
                return None
            items = tuple(Item(**item) for item in row.pop("items"))
            return CartView.from_cart(Cart(**row), items)

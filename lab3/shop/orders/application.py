from datetime import datetime
from typing import Protocol
from uuid import UUID

from shop.common import Problem
from shop.contracts import OrderRequested
from shop.orders.domain import Notification, Purchase


class OrderWriter(Protocol):
    def start(self, order: Purchase, user_id: UUID, notification: Notification) -> None: ...


class OrderReader(Protocol):
    def find(self, order_id: UUID, user_id: UUID) -> Purchase | None: ...
    def notifications(self, user_id: UUID) -> list[Notification]: ...


def start_order(
    writer: OrderWriter,
    request: OrderRequested,
    submitted_at: datetime,
    now: datetime,
) -> None:
    order = Purchase(
        request.order_id, request.cart_id, request.items, request.total_cents, submitted_at, now,
    )
    notification = Notification(order.id, now, "Rozpoczęto realizację zamówienia.")
    writer.start(order, request.user_id, notification)


def get_order(reader: OrderReader, order_id: UUID, user_id: UUID) -> Purchase:
    order = reader.find(order_id, user_id)
    if order is None:
        raise Problem(404, "order_not_found", "Zamówienie jest niedostępne.")
    return order


def list_notifications(reader: OrderReader, user_id: UUID) -> list[Notification]:
    return reader.notifications(user_id)

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from shop.contracts import OrderedItem


@dataclass(frozen=True)
class Purchase:
    id: UUID
    cart_id: UUID
    items: tuple[OrderedItem, ...]
    total_cents: int
    submitted_at: datetime
    started_at: datetime
    status: str = "processing"


@dataclass(frozen=True)
class Notification:
    order_id: UUID
    created_at: datetime
    message: str

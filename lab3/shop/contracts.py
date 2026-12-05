from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class OrderedItem:
    product_id: int
    name: str
    unit_price_cents: int


@dataclass(frozen=True)
class OrderRequested:
    order_id: UUID
    user_id: UUID
    cart_id: UUID
    items: tuple[OrderedItem, ...]
    total_cents: int

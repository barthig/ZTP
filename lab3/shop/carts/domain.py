from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from shop.common import Problem


@dataclass(frozen=True)
class Item:
    product_id: int
    name: str
    unit_price_cents: int


@dataclass(frozen=True)
class Cart:
    id: UUID
    user_id: UUID
    expires_at: datetime
    order_id: UUID | None

    def require_available(self, now: datetime) -> None:
        if self.order_id is None and self.expires_at <= now:
            raise cart_not_found()

    def require_open(self, now: datetime) -> None:
        self.require_available(now)
        if self.order_id is not None:
            raise Problem(409, "cart_closed", "Koszyk został już zatwierdzony.")


@dataclass(frozen=True)
class CartView:
    id: UUID
    expires_at: datetime
    order_id: UUID | None
    items: tuple[Item, ...]
    total_cents: int

    @classmethod
    def from_cart(cls, cart: Cart, items: tuple[Item, ...]) -> "CartView":
        return cls(cart.id, cart.expires_at, cart.order_id, items, total(items))


def cart_not_found() -> Problem:
    return Problem(404, "cart_not_found", "Koszyk nie istnieje lub wygasł.")


def total(items: tuple[Item, ...]) -> int:
    return sum(item.unit_price_cents for item in items)

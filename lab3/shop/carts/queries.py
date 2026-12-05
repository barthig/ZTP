from typing import Protocol
from uuid import UUID

from shop.carts.domain import CartView, cart_not_found


class CartReader(Protocol):
    def find(self, cart_id: UUID, user_id: UUID) -> CartView | None: ...


def get_cart(reader: CartReader, cart_id: UUID, user_id: UUID) -> CartView:
    cart = reader.find(cart_id, user_id)
    if cart is None:
        raise cart_not_found()
    return cart

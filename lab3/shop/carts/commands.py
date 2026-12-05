from datetime import datetime, timedelta
from typing import ContextManager, Protocol
from uuid import UUID, uuid4

from shop.carts.domain import Cart, Item, total
from shop.common import Problem
from shop.contracts import OrderedItem, OrderRequested


CART_IDLE_TIMEOUT = timedelta(minutes=15)


class LockedCart(Protocol):
    cart: Cart

    def now(self) -> datetime: ...
    def reserve(self, item: Item) -> bool: ...
    def remove(self, product_id: int) -> bool: ...
    def extend_deadline(self, lifetime: timedelta) -> None: ...
    def items(self) -> tuple[Item, ...]: ...
    def close(self, event: OrderRequested) -> None: ...


class CartCommands(Protocol):
    def create(self, cart_id: UUID, user_id: UUID, lifetime: timedelta) -> Cart: ...
    def lock(self, cart_id: UUID, user_id: UUID) -> ContextManager[LockedCart]: ...
    def remove_expired(self) -> int: ...


class ProductCatalog(Protocol):
    def find_available(self, product_id: int) -> Item: ...


def create_cart(store: CartCommands, user_id: UUID) -> Cart:
    return store.create(uuid4(), user_id, CART_IDLE_TIMEOUT)


def add_product(
    store: CartCommands,
    catalog: ProductCatalog,
    cart_id: UUID,
    user_id: UUID,
    product_id: int,
) -> None:
    # Check ownership before contacting the catalog. The HTTP call holds no database lock.
    with store.lock(cart_id, user_id) as basket:
        basket.cart.require_open(basket.now())
    item = catalog.find_available(product_id)

    with store.lock(cart_id, user_id) as basket:
        basket.cart.require_open(basket.now())
        reserved = basket.reserve(item)
        # The unique index may have waited for another cart's transaction.
        basket.cart.require_open(basket.now())
        if not reserved:
            raise Problem(409, "product_reserved", "Produkt ma już aktywną rezerwację.")
        renew_deadline(basket)


def remove_product(store: CartCommands, cart_id: UUID, user_id: UUID, product_id: int) -> None:
    with store.lock(cart_id, user_id) as basket:
        basket.cart.require_open(basket.now())
        removed = basket.remove(product_id)
        basket.cart.require_open(basket.now())
        if not removed:
            raise Problem(404, "item_not_found", "Produktu nie ma w koszyku.")
        renew_deadline(basket)


def renew_deadline(basket: LockedCart) -> None:
    basket.extend_deadline(CART_IDLE_TIMEOUT)
    # If a competing operation made us wait past the previous deadline, roll back
    # the entire write, including the attempted extension.
    basket.cart.require_open(basket.now())


def checkout(store: CartCommands, cart_id: UUID, user_id: UUID) -> UUID:
    with store.lock(cart_id, user_id) as basket:
        basket.cart.require_available(basket.now())
        if basket.cart.order_id is not None:
            return basket.cart.order_id
        items = basket.items()
        basket.cart.require_open(basket.now())
        if not items:
            raise Problem(409, "empty_cart", "Dodaj produkt przed zatwierdzeniem koszyka.")
        event = OrderRequested(
            uuid4(),
            user_id,
            cart_id,
            tuple(OrderedItem(item.product_id, item.name, item.unit_price_cents) for item in items),
            total(items),
        )
        basket.close(event)
        return event.order_id


def expire_carts(store: CartCommands) -> int:
    return store.remove_expired()

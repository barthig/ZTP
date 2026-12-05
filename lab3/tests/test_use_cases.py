from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from shop.carts import commands, queries
from shop.carts.domain import Cart, CartView, Item, cart_not_found
from shop.common import Problem
from shop.identity.application import authenticate, register
from shop.orders.application import get_order, list_notifications, start_order


class BasketFake:
    def __init__(self):
        self.time = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.products = {}
        self.event = None

    def create(self, cart_id, user_id, lifetime):
        self.cart = Cart(cart_id, user_id, self.time + lifetime, None)
        return self.cart

    @contextmanager
    def lock(self, cart_id, user_id):
        if (cart_id, user_id) != (self.cart.id, self.cart.user_id):
            raise cart_not_found()
        yield self

    def find(self, cart_id, user_id):
        if (cart_id, user_id) == (self.cart.id, self.cart.user_id):
            return CartView.from_cart(self.cart, self.items())
        return None

    def now(self):
        return self.time

    def reserve(self, item):
        if item.product_id in self.products:
            return False
        self.products[item.product_id] = item
        return True

    def remove(self, product_id):
        return self.products.pop(product_id, None) is not None

    def extend_deadline(self, lifetime):
        self.cart = replace(self.cart, expires_at=self.time + lifetime)

    def items(self):
        return tuple(self.products.values())

    def close(self, event):
        self.event = event
        self.cart = replace(self.cart, order_id=event.order_id)

    def remove_expired(self):
        return int(self.cart.order_id is None and self.time >= self.cart.expires_at)


class CatalogFake:
    def find_available(self, product_id):
        return Item(product_id, f"Produkt {product_id}", product_id * 105)


class OrderFake:
    def start(self, order, user_id, notification):
        self.order = order
        self.user_id = user_id
        self.notification = notification

    def find(self, order_id, user_id):
        if (order_id, user_id) == (self.order.id, self.user_id):
            return self.order
        return None

    def notifications(self, user_id):
        return [self.notification] if user_id == self.user_id else []


class UsersFake:
    def __init__(self):
        self.digests = {}

    def add(self, user_id, digest):
        self.digests[digest] = user_id

    def find(self, digest):
        return self.digests.get(digest)


def test_lifecycle_and_order_notification_without_server():
    store, catalog, orders = BasketFake(), CatalogFake(), OrderFake()
    owner = uuid4()
    cart = commands.create_cart(store, owner)
    assert cart.expires_at - store.time == timedelta(minutes=15)
    store.time += timedelta(minutes=10)
    commands.add_product(store, catalog, cart.id, owner, 5)
    assert queries.get_cart(store, cart.id, owner).expires_at == store.time + timedelta(minutes=15)
    commands.add_product(store, catalog, cart.id, owner, 3)
    assert queries.get_cart(store, cart.id, owner).total_cents == 840
    commands.remove_product(store, cart.id, owner, 5)
    order_id = commands.checkout(store, cart.id, owner)
    assert commands.checkout(store, cart.id, owner) == order_id
    assert store.event.total_cents == 315
    with pytest.raises(Problem, match="zatwierdzony"):
        commands.add_product(store, catalog, cart.id, owner, 7)

    start_order(orders, store.event, store.time, store.time)
    assert get_order(orders, order_id, owner).status == "processing"
    assert list_notifications(orders, owner)[0].order_id == order_id
    assert list_notifications(orders, uuid4()) == []
    with pytest.raises(Problem) as error:
        get_order(orders, order_id, uuid4())
    assert error.value.status == 404


def test_empty_foreign_and_expired_carts():
    store, owner = BasketFake(), uuid4()
    cart = commands.create_cart(store, owner)
    with pytest.raises(Problem) as error:
        commands.checkout(store, cart.id, owner)
    assert error.value.code == "empty_cart"
    with pytest.raises(Problem) as error:
        queries.get_cart(store, cart.id, uuid4())
    assert error.value.code == "cart_not_found"
    store.time = cart.expires_at
    with pytest.raises(Problem) as error:
        commands.checkout(store, cart.id, owner)
    assert error.value.code == "cart_not_found"
    assert commands.expire_carts(store) == 1


def test_registration_authenticates_using_a_digest():
    store = UsersFake()
    first = register(store)
    second = register(store)
    assert first.user_id != second.user_id and first.token != second.token
    assert authenticate(store, first.token) == first.user_id
    assert all(type(key) is bytes for key in store.digests)
    with pytest.raises(Problem) as error:
        authenticate(store, "x" * 43)
    assert error.value.status == 401

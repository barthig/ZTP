import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from shop.adapters import order_store
from shop.adapters.cart_store import CartStore
from shop.adapters.db import Database
from shop.http import create_app


@pytest.fixture
def system():
    admin_url = os.environ.get("TEST_DATABASE_URL")
    if not admin_url:
        pytest.skip("Set TEST_DATABASE_URL for PostgreSQL integration")
    catalog = os.environ.get("PRODUCT_API_URL", "http://products:8000/api/v1/products")
    name = "test_lab3_" + uuid4().hex
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            test_url = make_conninfo(admin_url, dbname=name)
            database = Database(test_url)
            schema = Path(__file__).resolve().parents[1] / "db" / "schema.sql"
            with database.transaction() as connection:
                connection.execute(schema.read_text(encoding="utf-8"))
            with TestClient(create_app(test_url, catalog)) as first:
                with TestClient(create_app(test_url, catalog)) as second:
                    yield first, second, database
        finally:
            admin.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


def session(client):
    response = client.post("/users")
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["token"]}


def cart(client, headers):
    response = client.post("/carts", headers=headers)
    assert response.status_code == 201
    return response.headers["Location"]


def race(*actions):
    ready = Barrier(len(actions))

    def run(action):
        ready.wait(timeout=5)
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as executor:
        return list(executor.map(run, actions))


def test_same_cart_writes_and_prices(system):
    first, second, database = system
    owner = session(first)
    basket = cart(first, owner)
    initial = second.get(basket, headers=owner).json()
    time_left = datetime.fromisoformat(initial["expires_at"]) - datetime.now(timezone.utc)
    assert 895 < time_left.total_seconds() <= 900
    assert first.post(basket + "/checkout", headers=owner).json()["code"] == "empty_cart"
    assert first.post(basket + "/items/1", headers=owner).status_code == 204

    responses = race(
        lambda: second.delete(basket + "/items/1", headers=owner),
        lambda: first.post(basket + "/items/2", headers=owner),
        lambda: second.post(basket + "/items/3", headers=owner),
    )
    assert [response.status_code for response in responses] == [204, 204, 204]
    view = second.get(basket, headers=owner).json()
    assert [item["product_id"] for item in view["items"]] == [2, 3]
    assert [item["unit_price_cents"] for item in view["items"]] == [189900, 89999]
    assert view["total_cents"] == 279899
    assert datetime.fromisoformat(view["expires_at"]) > datetime.fromisoformat(initial["expires_at"])
    with database.transaction() as connection:
        expiries = connection.execute(
            "SELECT DISTINCT expires_at FROM carts.items WHERE cart_id = %s",
            (UUID(basket.rsplit("/", 1)[1]),),
        ).fetchall()
    assert expiries == [{"expires_at": datetime.fromisoformat(view["expires_at"])}]
    assert first.delete(basket + "/items/1", headers=owner).status_code == 404
    assert first.post(basket + "/items/6", headers=owner).json()["code"] == "product_unavailable"
    assert first.post(basket + "/items/123456789", headers=owner).json()["code"] == "product_not_found"
    assert first.get(basket, headers=owner).json()["expires_at"] == view["expires_at"]


def test_exclusive_reservation_and_isolation(system):
    first, second, _ = system
    owner, other = session(first), session(second)
    left, right = cart(first, owner), cart(second, other)
    assert first.get(left).status_code == 401
    assert second.get(left, headers=other).status_code == 404
    assert second.delete(left + "/items/1", headers=other).status_code == 404
    assert second.post(left + "/items/1", headers=other).status_code == 404
    assert second.post(left + "/checkout", headers=other).status_code == 404

    responses = race(
        lambda: first.post(left + "/items/1", headers=owner),
        lambda: second.post(right + "/items/1", headers=other),
    )
    assert sorted(response.status_code for response in responses) == [204, 409]
    clients = [(first, left, owner), (second, right, other)]
    (winner, won, winner_key), (loser, lost, loser_key) = (
        clients if responses[0].status_code == 204 else clients[::-1]
    )
    assert winner.delete(won + "/items/1", headers=winner_key).status_code == 204
    assert loser.post(lost + "/items/1", headers=loser_key).status_code == 204


def move_deadline(database, basket_path, offset_seconds):
    basket_id = UUID(basket_path.rsplit("/", 1)[1])
    with database.transaction() as connection:
        deadline = connection.execute(
            "SELECT now() + %s * interval '1 second' AS deadline", (offset_seconds,),
        ).fetchone()["deadline"]
        connection.execute(
            "UPDATE carts.baskets SET expires_at = %s WHERE id = %s", (deadline, basket_id),
        )
        connection.execute(
            "UPDATE carts.items SET expires_at = %s WHERE cart_id = %s", (deadline, basket_id),
        )
    return basket_id


def test_activity_renews_all_reservations_near_timeout(system):
    first, second, database = system
    owner, other = session(first), session(second)
    basket, competing = cart(first, owner), cart(second, other)
    assert first.post(basket + "/items/1", headers=owner).status_code == 204
    basket_id = move_deadline(database, basket, 20)

    assert second.post(basket + "/items/2", headers=owner).status_code == 204
    view = first.get(basket, headers=owner).json()
    time_left = datetime.fromisoformat(view["expires_at"]) - datetime.now(timezone.utc)
    assert 895 < time_left.total_seconds() <= 900
    assert second.post(competing + "/items/1", headers=other).json()["code"] == "product_reserved"

    move_deadline(database, basket, 20)
    assert second.delete(basket + "/items/2", headers=owner).status_code == 204
    with database.transaction() as connection:
        row = connection.execute(
            """
            SELECT item.expires_at = basket.expires_at AS synchronized,
                   item.expires_at > now() + interval '14 minutes' AS renewed
            FROM carts.items AS item JOIN carts.baskets AS basket ON item.cart_id = basket.id
            WHERE basket.id = %s AND item.product_id = 1
            """,
            (basket_id,),
        ).fetchone()
    assert row == {"synchronized": True, "renewed": True}


def test_expired_reservation_can_be_reclaimed_before_worker_and_purged(system):
    first, second, database = system
    owner, other = session(first), session(second)
    expired, active = cart(first, owner), cart(second, other)
    assert first.post(expired + "/items/1", headers=owner).status_code == 204
    assert first.post(expired + "/items/2", headers=owner).status_code == 204
    expired_id = move_deadline(database, expired, -1)

    assert first.get(expired, headers=owner).status_code == 404
    assert first.post(expired + "/checkout", headers=owner).status_code == 404
    assert second.post(active + "/items/1", headers=other).status_code == 204
    assert CartStore(database).remove_expired() == 1
    with database.transaction() as connection:
        assert connection.execute(
            "SELECT id FROM carts.baskets WHERE id = %s", (expired_id,),
        ).fetchone() is None
        assert connection.execute("SELECT product_id FROM carts.items WHERE product_id = 2").fetchone() is None
    assert [item["product_id"] for item in second.get(active, headers=other).json()["items"]] == [1]
    assert second.post(active + "/items/2", headers=other).status_code == 204


def test_checkout_retries_and_worker_rollback(system, monkeypatch):
    first, second, database = system
    owner, other = session(first), session(second)
    basket, other_basket = cart(first, owner), cart(second, other)
    assert first.post(basket + "/items/1", headers=owner).status_code == 204
    responses = race(
        lambda: first.post(basket + "/checkout", headers=owner),
        lambda: second.post(basket + "/checkout", headers=owner),
    )
    assert [response.status_code for response in responses] == [202, 202]
    assert responses[0].json() == responses[1].json()
    order_path = responses[0].headers["Location"]
    assert first.get(order_path, headers=owner).status_code == 404
    assert first.get(basket, headers=owner).json()["total_cents"] == 329999
    assert first.post(basket + "/items/3", headers=owner).json()["code"] == "cart_closed"
    assert second.post(other_basket + "/items/1", headers=other).status_code == 204

    start_order = order_store.start_order

    def fail_after_write(*args):
        start_order(*args)
        raise RuntimeError("simulated worker failure")

    with monkeypatch.context() as patch:
        patch.setattr(order_store, "start_order", fail_after_write)
        with pytest.raises(RuntimeError):
            order_store.process_next_order(database)
    assert first.get("/notifications", headers=owner).json() == []

    results = race(
        lambda: order_store.process_next_order(database),
        lambda: order_store.process_next_order(database),
    )
    assert sorted(results) == [False, True]
    purchase = second.get(order_path, headers=owner).json()
    assert purchase["status"] == "processing" and purchase["total_cents"] == 329999
    notifications = second.get("/notifications", headers=owner).json()
    assert [entry["order_id"] for entry in notifications] == [purchase["id"]]
    assert second.get(order_path, headers=other).status_code == 404
    assert second.get("/notifications", headers=other).json() == []

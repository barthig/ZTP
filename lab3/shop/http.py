import logging
import os
from typing import Annotated
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, Path, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from shop.adapters.cart_store import CartProjection, CartStore
from shop.adapters.catalog_http import HttpProductCatalog
from shop.adapters.db import Database
from shop.adapters.order_store import OrderProjection
from shop.adapters.user_store import UserStore
from shop.carts import commands, queries
from shop.carts.domain import Cart, CartView
from shop.common import Problem
from shop.identity.application import Session, authenticate, register
from shop.orders import application as orders
from shop.orders.domain import Notification, Purchase


ProductId = Annotated[int, Path(ge=1, le=9_007_199_254_740_991)]


class OrderReceipt(BaseModel):
    order_id: UUID


def create_app(database_url: str, product_api_url: str) -> FastAPI:
    database = Database(database_url)
    cart_store = CartStore(database)
    cart_reader = CartProjection(database)
    order_reader = OrderProjection(database)
    users = UserStore(database)
    catalog = HttpProductCatalog(product_api_url)
    bearer = HTTPBearer(auto_error=False)
    app = FastAPI(title="ZTP Lab 3 — koszyk i zamówienia")

    def current_user(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> UUID:
        return authenticate(users, credentials.credentials if credentials else "")

    CurrentUser = Annotated[UUID, Depends(current_user)]

    @app.exception_handler(Problem)
    async def problem_response(request: Request, error: Problem) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else None
        return JSONResponse(
            {"code": error.code, "detail": error.detail},
            status_code=error.status,
            headers=headers,
        )

    @app.exception_handler(psycopg.OperationalError)
    async def database_unavailable(request: Request, error: psycopg.OperationalError) -> JSONResponse:
        logging.getLogger(__name__).error("Database operation failed", exc_info=error)
        return JSONResponse(
            {"code": "database_unavailable", "detail": "Baza danych jest niedostępna."},
            status_code=503,
        )

    @app.get("/health", tags=["Stan"])
    def health() -> dict[str, str]:
        with database.transaction() as connection:
            connection.execute("SELECT 1 FROM carts.baskets LIMIT 1")
        return {"status": "ok"}

    @app.post("/users", status_code=201, tags=["Użytkownicy"])
    def create_session() -> Session:
        return register(users)

    @app.post("/carts", status_code=201, tags=["Komendy koszyka"])
    def create(user: CurrentUser, response: Response) -> Cart:
        cart = commands.create_cart(cart_store, user)
        response.headers["Location"] = f"/carts/{cart.id}"
        return cart

    @app.get("/carts/{cart_id}", tags=["Zapytania koszyka"])
    def show(cart_id: UUID, user: CurrentUser) -> CartView:
        return queries.get_cart(cart_reader, cart_id, user)

    @app.post("/carts/{cart_id}/items/{product_id}", status_code=204, tags=["Komendy koszyka"])
    def add(cart_id: UUID, product_id: ProductId, user: CurrentUser) -> None:
        commands.add_product(cart_store, catalog, cart_id, user, product_id)

    @app.delete("/carts/{cart_id}/items/{product_id}", status_code=204, tags=["Komendy koszyka"])
    def remove(cart_id: UUID, product_id: ProductId, user: CurrentUser) -> None:
        commands.remove_product(cart_store, cart_id, user, product_id)

    @app.post("/carts/{cart_id}/checkout", status_code=202, tags=["Komendy koszyka"])
    def checkout(cart_id: UUID, user: CurrentUser, response: Response) -> OrderReceipt:
        order_id = commands.checkout(cart_store, cart_id, user)
        response.headers["Location"] = f"/orders/{order_id}"
        return OrderReceipt(order_id=order_id)

    @app.get("/orders/{order_id}", tags=["Zapytania zamówień"])
    def order(order_id: UUID, user: CurrentUser) -> Purchase:
        return orders.get_order(order_reader, order_id, user)

    @app.get("/notifications", tags=["Zapytania zamówień"])
    def notifications(user: CurrentUser) -> list[Notification]:
        return orders.list_notifications(order_reader, user)

    return app


app = create_app(
    os.environ.get("DATABASE_URL", "postgresql://shop:shop@localhost:5432/shop"),
    os.environ.get("PRODUCT_API_URL", "http://127.0.0.1:3000/api/v1/products"),
)

"""Read-only HTTP product catalog for the shopping cart demo."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


class Product(BaseModel, frozen=True):
    id: int
    name: str
    price: float
    quantity: int


app = FastAPI(title="Katalog produktów")
PRODUCTS = {
    item.id: item for item in (
        Product(id=1, name="Aparat cyfrowy", price=3299.99, quantity=1),
        Product(id=2, name="Obiektyw 50 mm", price=1899, quantity=1),
        Product(id=3, name="Statyw podróżny", price=899.99, quantity=1),
        Product(id=4, name="Torba fotograficzna", price=219.50, quantity=1),
        Product(id=5, name="Karta pamięci", price=99, quantity=1),
        Product(id=6, name="Lampa błyskowa", price=649, quantity=0),
        Product(id=7, name="Filtr polaryzacyjny", price=129, quantity=1),
        Product(id=8, name="Akumulator", price=169, quantity=1),
        Product(id=9, name="Czytnik kart", price=59, quantity=1),
    )
}


@app.get("/api/v1/products")
def list_products() -> list[Product]:
    return list(PRODUCTS.values())


@app.get("/api/v1/products/{product_id}")
def get_product(product_id: int) -> Product:
    if product_id not in PRODUCTS:
        raise HTTPException(404, "Produkt nie istnieje.")
    return PRODUCTS[product_id]

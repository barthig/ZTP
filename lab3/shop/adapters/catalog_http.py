import json
from decimal import Decimal, DecimalException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from shop.carts.domain import Item
from shop.common import Problem


class HttpProductCatalog:
    def __init__(self, url: str):
        self.url = url.rstrip("/")

    def find_available(self, product_id: int) -> Item:
        request = Request(f"{self.url}/{product_id}", headers={"Accept": "application/json"})
        try:
            with urlopen(request, timeout=3) as response:
                raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError
            product = json.loads(raw, parse_float=Decimal)
            price = product["price"]
            name = product["name"]
            quantity = product["quantity"]
            if (
                type(product["id"]) is not int or product["id"] != product_id
                or type(price) not in (int, Decimal)
                or not isinstance(name, str) or not name
                or type(quantity) is not int or quantity < 0
            ):
                raise ValueError
            cents = Decimal(price) * 100
            if not cents.is_finite() or not 0 <= cents <= 5_000_000 or cents != int(cents):
                raise ValueError
        except HTTPError as error:
            error.close()
            if error.code == 404:
                raise Problem(404, "product_not_found", "Produkt nie istnieje.") from error
            raise unavailable() from error
        except (URLError, OSError, ValueError, TypeError, KeyError, DecimalException) as error:
            raise unavailable() from error

        if quantity == 0:
            raise Problem(409, "product_unavailable", "Produkt jest niedostępny w katalogu.")
        return Item(product_id, name, int(cents))


def unavailable() -> Problem:
    return Problem(503, "catalog_unavailable", "Nie udało się odczytać katalogu produktów.")

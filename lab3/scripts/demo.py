import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(base, method, path, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    query = Request(base.rstrip("/") + path, method=method, headers=headers)
    try:
        result = urlopen(query, timeout=10)
    except HTTPError as error:
        result = error
    with result:
        raw = result.read()
        return result.status, json.loads(raw) if raw else None


def expect(result, status):
    actual, body = result
    if actual != status:
        raise RuntimeError(f"Oczekiwano HTTP {status}, otrzymano HTTP {actual}: {body}")
    return body


def in_parallel(first, second):
    barrier = Barrier(2)

    def start(action):
        barrier.wait(timeout=5)
        return action()

    with ThreadPoolExecutor(max_workers=2) as executor:
        return tuple(executor.map(start, (first, second)))


def demonstrate(primary, secondary, products):
    shared, removed, added = products
    user_a = expect(request(primary, "POST", "/users"), 201)
    user_b = expect(request(secondary, "POST", "/users"), 201)
    token_a, token_b = user_a["token"], user_b["token"]
    cart_a = "/carts/" + expect(request(primary, "POST", "/carts", token_a), 201)["id"]
    cart_b = "/carts/" + expect(request(secondary, "POST", "/carts", token_b), 201)["id"]
    expect(request(secondary, "GET", cart_a, token_b), 404)
    print("Użytkownik B nie może odczytać koszyka A (HTTP 404).")

    expect(request(primary, "POST", f"{cart_a}/items/{removed}", token_a), 204)
    results = in_parallel(
        lambda: request(primary, "DELETE", f"{cart_a}/items/{removed}", token_a),
        lambda: request(secondary, "POST", f"{cart_a}/items/{added}", token_a),
    )
    for result in results:
        expect(result, 204)
    view = expect(request(secondary, "GET", cart_a, token_a), 200)
    if [item["product_id"] for item in view["items"]] != [added]:
        raise RuntimeError(f"Niespójna zawartość koszyka: {view}")
    print(f"Równoczesne dodanie i usunięcie przez dwa API zapisane. Suma: {view['total_cents']} gr.")

    claim_a, claim_b = in_parallel(
        lambda: request(primary, "POST", f"{cart_a}/items/{shared}", token_a),
        lambda: request(secondary, "POST", f"{cart_b}/items/{shared}", token_b),
    )
    if sorted((claim_a[0], claim_b[0])) != [204, 409]:
        raise RuntimeError(f"Nieoczekiwany wynik rezerwacji: {claim_a}, {claim_b}")
    conflict = claim_b if claim_a[0] == 204 else claim_a
    if conflict[1]["code"] != "product_reserved":
        raise RuntimeError(f"Nieoczekiwany konflikt: {conflict}")
    print(f"Konkurencja o produkt {shared}: A otrzymał HTTP {claim_a[0]}, B otrzymał HTTP {claim_b[0]}.")

    winner_cart, winner_token, other_token = (
        (cart_a, token_a, token_b) if claim_a[0] == 204 else (cart_b, token_b, token_a)
    )
    orders = in_parallel(
        lambda: request(primary, "POST", winner_cart + "/checkout", winner_token),
        lambda: request(secondary, "POST", winner_cart + "/checkout", winner_token),
    )
    first, second = (expect(result, 202) for result in orders)
    if first != second:
        raise RuntimeError(f"Zatwierdzenie wygenerowało różne zamówienia: {orders}")
    order_id = first["order_id"]
    print(f"Obie próby zatwierdzenia wskazały zamówienie {order_id}.")

    deadline = monotonic() + 10
    while monotonic() < deadline:
        inbox = expect(request(primary, "GET", "/notifications", winner_token), 200)
        matching = [entry for entry in inbox if entry["order_id"] == order_id]
        if len(matching) == 1:
            break
        if matching:
            raise RuntimeError(f"Powielone powiadomienie o zamówieniu {order_id}")
        sleep(0.25)
    else:
        raise RuntimeError("Worker w ciągu 10 s nie dostarczył powiadomienia.")

    purchase = expect(request(secondary, "GET", f"/orders/{order_id}", winner_token), 200)
    if purchase["status"] != "processing":
        raise RuntimeError(f"Nieoczekiwany status zamówienia: {purchase}")
    expect(request(secondary, "GET", f"/orders/{order_id}", other_token), 404)
    if expect(request(secondary, "GET", "/notifications", other_token), 200):
        raise RuntimeError("Powiadomienie jest widoczne dla innego użytkownika.")
    print(f"Worker uruchomił realizację: {matching[0]['message']}")

    if winner_cart == cart_b:
        expect(request(primary, "DELETE", f"{cart_a}/items/{added}", token_a), 204)


def main():
    parser = argparse.ArgumentParser(description="Demo działania dwóch instancji API lab3.")
    parser.add_argument("--primary", default="http://127.0.0.1:8030")
    parser.add_argument("--replica", default="http://127.0.0.1:8031")
    parser.add_argument("--products", type=int, nargs=3, default=[1, 2, 3])
    args = parser.parse_args()
    if len(set(args.products)) != 3 or min(args.products) < 1:
        parser.error("--products wymaga trzech różnych dodatnich identyfikatorów")
    demonstrate(args.primary, args.replica, args.products)


if __name__ == "__main__":
    main()

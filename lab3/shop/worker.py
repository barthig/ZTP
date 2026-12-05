import logging
import os
from time import sleep

from shop.adapters.cart_store import CartStore
from shop.adapters.db import Database
from shop.adapters.order_store import process_next_order
from shop.carts.commands import expire_carts


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)
    database = Database(os.environ["DATABASE_URL"])
    carts = CartStore(database)
    logger.info("Cart expiry and order processing are ready")

    while True:
        try:
            expired = expire_carts(carts)
            if expired:
                logger.info("Deleted %d expired carts", expired)
        except Exception:
            logger.exception("Cart expiry failed and will be retried")

        try:
            for _ in range(100):
                if not process_next_order(database):
                    break
        except Exception:
            logger.exception("Order processing failed and will be retried")
        sleep(1)


if __name__ == "__main__":
    main()

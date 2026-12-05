CREATE SCHEMA IF NOT EXISTS identity;
CREATE SCHEMA IF NOT EXISTS carts;
CREATE SCHEMA IF NOT EXISTS messaging;
CREATE SCHEMA IF NOT EXISTS orders;

CREATE TABLE IF NOT EXISTS identity.users (
    id uuid PRIMARY KEY,
    token_digest bytea NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS carts.baskets (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES identity.users(id),
    expires_at timestamptz NOT NULL,
    order_id uuid UNIQUE,
    snapshot jsonb,
    CHECK ((order_id IS NULL) = (snapshot IS NULL))
);

CREATE INDEX IF NOT EXISTS baskets_pending_expiration
    ON carts.baskets (expires_at, id) WHERE order_id IS NULL;

CREATE TABLE IF NOT EXISTS carts.items (
    product_id bigint PRIMARY KEY,
    cart_id uuid NOT NULL REFERENCES carts.baskets(id) ON DELETE CASCADE,
    name text NOT NULL,
    unit_price_cents bigint NOT NULL CHECK (unit_price_cents >= 0),
    expires_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS items_cart_id ON carts.items (cart_id);

CREATE TABLE IF NOT EXISTS messaging.order_requested (
    order_id uuid PRIMARY KEY,
    payload jsonb NOT NULL,
    submitted_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS order_requested_submitted
    ON messaging.order_requested (submitted_at, order_id);

CREATE TABLE IF NOT EXISTS orders.purchases (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL,
    cart_id uuid NOT NULL UNIQUE,
    items jsonb NOT NULL,
    total_cents bigint NOT NULL CHECK (total_cents >= 0),
    submitted_at timestamptz NOT NULL,
    started_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS orders.notifications (
    order_id uuid PRIMARY KEY REFERENCES orders.purchases(id),
    user_id uuid NOT NULL,
    created_at timestamptz NOT NULL,
    message text NOT NULL
);

CREATE INDEX IF NOT EXISTS notifications_user_created
    ON orders.notifications (user_id, created_at DESC, order_id DESC);


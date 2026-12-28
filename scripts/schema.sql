-- Tables for the PostgreSQL benchmark. Run this before scripts/generate_data.py:
--   psql -U postgres -c "CREATE DATABASE ecommerce_analytics"
--   psql -U postgres -d ecommerce_analytics -f scripts/schema.sql

CREATE TABLE customers (
    customer_id  SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    email        TEXT NOT NULL UNIQUE,
    city         TEXT,
    state        TEXT,
    signup_date  DATE NOT NULL
);

CREATE TABLE products (
    product_id    SERIAL PRIMARY KEY,
    sku           TEXT NOT NULL UNIQUE,
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    price         NUMERIC(12, 2) NOT NULL CHECK (price >= 0)
);

CREATE TABLE orders (
    order_id     SERIAL PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers (customer_id),
    order_date   TIMESTAMP NOT NULL,
    status       TEXT NOT NULL
);

CREATE TABLE order_items (
    order_item_id    SERIAL PRIMARY KEY,
    order_id         INTEGER NOT NULL REFERENCES orders (order_id),
    product_id       INTEGER NOT NULL REFERENCES products (product_id),
    quantity         INTEGER NOT NULL CHECK (quantity > 0),
    unit_price       NUMERIC(12, 2) NOT NULL,
    discount_amount  NUMERIC(12, 2) NOT NULL DEFAULT 0
);

CREATE TABLE payments (
    payment_id             SERIAL PRIMARY KEY,
    order_id               INTEGER NOT NULL REFERENCES orders (order_id),
    amount                 NUMERIC(12, 2) NOT NULL,
    payment_method         TEXT NOT NULL,
    payment_status         TEXT NOT NULL,
    payment_date           TIMESTAMP,
    transaction_reference  TEXT UNIQUE
);

-- The app connects as this user, which can only read.
-- Choose your own password and put it in .env as ANALYST_DB_PASSWORD.
CREATE ROLE analyst_readonly LOGIN PASSWORD 'change_me';
GRANT USAGE ON SCHEMA public TO analyst_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO analyst_readonly;

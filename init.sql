-- ============================================================
-- INIT.SQL - Database Seed Script
--
-- File ini otomatis dijalankan oleh Docker saat container
-- PostgreSQL pertama kali dibuat (via docker-entrypoint-initdb.d).
--
-- Isi:
-- 1. Extension UUID (untuk generate UUID di DB level)
-- 2. Tabel-tabel yang mirror model SQLAlchemy di backend
-- 3. Dummy data produk
-- ============================================================

-- Extension untuk generate UUID
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ============================================================
-- ENUM TYPES
-- Harus dibuat sebelum tabel yang menggunakannya
-- ============================================================

CREATE TYPE order_status AS ENUM (
    'pending',
    'paid',
    'shipped',
    'delivered',
    'cancelled',
    'expired'
);

-- ============================================================
-- TABEL PRODUCTS
-- ============================================================

CREATE TABLE IF NOT EXISTS products (
    id              SERIAL PRIMARY KEY,
    name            VARCHAR(200) NOT NULL,
    price           NUMERIC(10, 2) NOT NULL,
    stock           INTEGER NOT NULL DEFAULT 0,
    reserved_stock  INTEGER NOT NULL DEFAULT 0,
    version         INTEGER NOT NULL DEFAULT 0,  -- untuk optimistic locking
    created_at      TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Index untuk query yang sering: list produk tersedia
CREATE INDEX idx_products_stock ON products(stock) WHERE stock > 0;

-- ============================================================
-- TABEL ORDERS
-- ============================================================

CREATE TABLE IF NOT EXISTS orders (
    id                  SERIAL PRIMARY KEY,
    order_number        VARCHAR(36) UNIQUE NOT NULL DEFAULT gen_random_uuid()::text,
    customer_email      VARCHAR(255) NOT NULL,
    status              order_status NOT NULL DEFAULT 'pending',
    total_amount        NUMERIC(10, 2) NOT NULL,
    idempotency_key     VARCHAR(64) UNIQUE,
    payment_deadline    TIMESTAMP NOT NULL,
    created_at          TIMESTAMP NOT NULL DEFAULT NOW(),
    paid_at             TIMESTAMP,
    shipped_at          TIMESTAMP,
    delivered_at        TIMESTAMP,
    cancelled_at        TIMESTAMP
);

CREATE INDEX idx_orders_order_number ON orders(order_number);
CREATE INDEX idx_orders_status ON orders(status);
CREATE INDEX idx_orders_email ON orders(customer_email);
-- Index untuk scheduler (cari order pending yang expired)
CREATE INDEX idx_orders_pending_deadline ON orders(payment_deadline)
    WHERE status = 'pending';

-- ============================================================
-- TABEL ORDER ITEMS
-- ============================================================

CREATE TABLE IF NOT EXISTS order_items (
    id              SERIAL PRIMARY KEY,
    order_id        INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id      INTEGER NOT NULL REFERENCES products(id),
    product_name    VARCHAR(200) NOT NULL,  -- snapshot nama
    unit_price      NUMERIC(10, 2) NOT NULL, -- snapshot harga
    quantity        INTEGER NOT NULL,
    subtotal        NUMERIC(10, 2) NOT NULL
);

CREATE INDEX idx_order_items_order_id ON order_items(order_id);

-- ============================================================
-- TABEL ORDER EVENTS (Audit Trail)
-- ============================================================

CREATE TABLE IF NOT EXISTS order_events (
    id              SERIAL PRIMARY KEY,
    order_id        INTEGER NOT NULL REFERENCES orders(id),
    from_status     order_status,
    to_status       order_status NOT NULL,
    triggered_by    VARCHAR(100) NOT NULL,  -- "customer", "admin", "system", "webhook"
    metadata_json   JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_order_events_order_id ON order_events(order_id);

-- ============================================================
-- TABEL PROCESSED WEBHOOKS (Idempotency untuk webhook)
-- ============================================================

CREATE TABLE IF NOT EXISTS processed_webhook (
    id              SERIAL PRIMARY KEY,
    event_id        VARCHAR(100) UNIQUE NOT NULL,
    event_type      VARCHAR(50) NOT NULL,
    processed_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- ============================================================
-- DUMMY DATA - PRODUK
-- Data ini untuk development & testing
-- ============================================================

INSERT INTO products (name, price, stock, reserved_stock) VALUES
    ('Laptop Gaming ASUS ROG',       15999000,  8,  0),
    ('Mechanical Keyboard Keychron', 1299000,   25, 0),
    ('Monitor 4K LG 27"',            5499000,   12, 0),
    ('Wireless Mouse Logitech MX',   899000,    30, 0),
    ('USB-C Hub 7-in-1',             399000,    50, 0),
    ('Webcam 1080p Logitech C920',   1199000,   15, 0),
    ('Headset Gaming HyperX Cloud',  1599000,   20, 0),
    ('SSD External 1TB Samsung',     1299000,   18, 0),
    ('RAM DDR5 32GB Corsair',        2199000,   5,  0),  -- low stock
    ('Mouse Pad XL Gaming',          299000,    40, 0),
    ('Laptop Stand Adjustable',      449000,    35, 0),
    ('Earbuds Sony WF-1000XM5',      3999000,   0,  0);  -- habis

-- ============================================================
-- DUMMY DATA - ORDER CONTOH (opsional, untuk testing UI)
-- ============================================================

-- Buat 1 order contoh dengan status PAID
WITH new_order AS (
    INSERT INTO orders (
        order_number,
        customer_email,
        status,
        total_amount,
        payment_deadline,
        paid_at
    ) VALUES (
        'demo-order-001',
        'demo@example.com',
        'paid',
        17298000,
        NOW() + INTERVAL '15 minutes',
        NOW() - INTERVAL '5 minutes'
    )
    RETURNING id
)
INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, subtotal)
SELECT
    new_order.id,
    p.id,
    p.name,
    p.price,
    1,
    p.price
FROM new_order, products p
WHERE p.name IN ('Laptop Gaming ASUS ROG', 'Mechanical Keyboard Keychron')
LIMIT 2;

-- Event untuk order demo
INSERT INTO order_events (order_id, from_status, to_status, triggered_by, metadata_json)
SELECT
    o.id,
    NULL,
    'pending',
    'customer',
    '{"customer_email": "demo@example.com"}'::jsonb
FROM orders o WHERE o.order_number = 'demo-order-001';

INSERT INTO order_events (order_id, from_status, to_status, triggered_by, metadata_json)
SELECT
    o.id,
    'pending',
    'paid',
    'webhook',
    '{"payment_method": "transfer"}'::jsonb
FROM orders o WHERE o.order_number = 'demo-order-001';

-- ============================================================
-- FUNCTION: auto-update updated_at
-- ============================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_products_updated_at
    BEFORE UPDATE ON products
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- Verifikasi data
SELECT 'Products seeded: ' || COUNT(*)::text FROM products;
SELECT 'Demo orders: ' || COUNT(*)::text FROM orders;
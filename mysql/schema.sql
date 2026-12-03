-- =====================================================================
-- E-commerce platform: relational core (MySQL 8.0)
-- System of record for users, sellable units (variants), stock,
-- carts (durable copy), orders, payments (tokens only), shipping, returns.
-- Shared identifiers with the other stores:
--   user_id, product_id, variant_id, order_id, cart_id, category_id
-- This file creates the BASELINE schema: primary keys, unique keys and
-- foreign keys only (InnoDB adds an index for every FK automatically).
-- Performance indexes are added separately in indexes_optimized.sql so
-- the before/after measurements in the report can be reproduced.
-- =====================================================================

DROP DATABASE IF EXISTS ecommerce;
CREATE DATABASE ecommerce CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE ecommerce;

-- ---------------------------------------------------------------------
-- Customers
-- ---------------------------------------------------------------------
CREATE TABLE users (
    user_id         INT UNSIGNED      NOT NULL,
    email           VARCHAR(255)      NOT NULL,
    password_hash   CHAR(60)          NOT NULL,            -- bcrypt hash, never plain text
    first_name      VARCHAR(80)       NOT NULL,
    last_name       VARCHAR(80)       NOT NULL,
    phone           VARCHAR(30)       NULL,
    timezone        VARCHAR(40)       NOT NULL DEFAULT 'UTC',
    created_at      DATETIME          NOT NULL,
    -- Denormalized order statistics (see report section 1.5).
    -- order_count counts every order; last_purchase_at is the newest order in a purchase status
    -- (paid, shipped, delivered, partially_returned, returned), so cancelled or pending orders
    -- never count as a purchase. Maintained by the two triggers on orders; recomputable from orders.
    order_count      INT UNSIGNED      NOT NULL DEFAULT 0,
    last_purchase_at DATETIME          NULL,
    PRIMARY KEY (user_id),
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB;

-- Sales-tax rate per state, kept as reference data instead of being hard-coded in the application
CREATE TABLE tax_rates (
    state           CHAR(2)        NOT NULL,
    tax_rate        DECIMAL(6,5)   NOT NULL,
    PRIMARY KEY (state),
    CONSTRAINT chk_tax_rate CHECK (tax_rate >= 0 AND tax_rate < 1)
) ENGINE=InnoDB;

CREATE TABLE addresses (
    address_id      INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    user_id         INT UNSIGNED      NOT NULL,
    address_type    ENUM('shipping','billing') NOT NULL,
    line1           VARCHAR(120)      NOT NULL,
    line2           VARCHAR(120)      NULL,
    city            VARCHAR(80)       NOT NULL,
    state           CHAR(2)           NOT NULL,
    postal_code     VARCHAR(12)       NOT NULL,
    country         CHAR(2)           NOT NULL DEFAULT 'US',
    is_default      BOOLEAN           NOT NULL DEFAULT FALSE,
    PRIMARY KEY (address_id),
    CONSTRAINT fk_addresses_user  FOREIGN KEY (user_id) REFERENCES users(user_id),
    CONSTRAINT fk_addresses_state FOREIGN KEY (state)   REFERENCES tax_rates(state)
) ENGINE=InnoDB;

-- Payment instruments: tokens from the payment provider ONLY.
-- No PAN, no CVV, no full bank account number is ever stored (PCI DSS Req. 3).
CREATE TABLE payment_methods (
    payment_method_id  INT UNSIGNED   NOT NULL AUTO_INCREMENT,
    user_id            INT UNSIGNED   NOT NULL,
    method_type        ENUM('credit_card','debit_card','bank_account','paypal') NOT NULL,
    provider           VARCHAR(30)    NOT NULL,             -- e.g. 'stripe'
    provider_token     VARCHAR(64)    NOT NULL,             -- e.g. 'pm_1Px...' issued by provider vault
    brand              VARCHAR(20)    NULL,                 -- 'visa', 'mastercard', bank name
    last4              CHAR(4)        NULL,                 -- display only
    exp_month          TINYINT UNSIGNED NULL,
    exp_year           SMALLINT UNSIGNED NULL,
    billing_address_id INT UNSIGNED   NULL,
    is_default         BOOLEAN        NOT NULL DEFAULT FALSE,
    created_at         DATETIME       NOT NULL,
    PRIMARY KEY (payment_method_id),
    UNIQUE KEY uq_pm_token (provider, provider_token),
    CONSTRAINT fk_pm_user    FOREIGN KEY (user_id) REFERENCES users(user_id),
    CONSTRAINT fk_pm_billing FOREIGN KEY (billing_address_id) REFERENCES addresses(address_id),
    CONSTRAINT chk_pm_last4  CHECK (last4 IS NULL OR last4 REGEXP '^[0-9]{4}$')
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Catalog core (descriptive, category-specific attributes live in MongoDB)
-- ---------------------------------------------------------------------
CREATE TABLE return_policies (
    return_policy_id    SMALLINT UNSIGNED NOT NULL,
    name                VARCHAR(60)    NOT NULL,
    return_window_days  SMALLINT UNSIGNED NOT NULL,
    restocking_fee_pct  DECIMAL(5,2)   NOT NULL DEFAULT 0.00,
    exchange_allowed    BOOLEAN        NOT NULL DEFAULT TRUE,
    PRIMARY KEY (return_policy_id)
) ENGINE=InnoDB;

CREATE TABLE categories (
    category_id       SMALLINT UNSIGNED NOT NULL,
    parent_id         SMALLINT UNSIGNED NULL,
    name              VARCHAR(60)    NOT NULL,
    slug              VARCHAR(60)    NOT NULL,
    return_policy_id  SMALLINT UNSIGNED NOT NULL,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_slug (slug),
    CONSTRAINT fk_cat_parent FOREIGN KEY (parent_id) REFERENCES categories(category_id),
    CONSTRAINT fk_cat_policy FOREIGN KEY (return_policy_id) REFERENCES return_policies(return_policy_id)
) ENGINE=InnoDB;

CREATE TABLE brands (
    brand_id    SMALLINT UNSIGNED NOT NULL,
    name        VARCHAR(80)    NOT NULL,
    PRIMARY KEY (brand_id),
    UNIQUE KEY uq_brands_name (name)
) ENGINE=InnoDB;

CREATE TABLE products (
    product_id    INT UNSIGNED    NOT NULL,
    category_id   SMALLINT UNSIGNED NOT NULL,              -- leaf category
    brand_id      SMALLINT UNSIGNED NOT NULL,
    name          VARCHAR(160)    NOT NULL,
    base_price    DECIMAL(10,2)   NOT NULL,
    status        ENUM('active','discontinued') NOT NULL DEFAULT 'active',
    created_at    DATETIME        NOT NULL,
    PRIMARY KEY (product_id),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES categories(category_id),
    CONSTRAINT fk_products_brand    FOREIGN KEY (brand_id)    REFERENCES brands(brand_id)
) ENGINE=InnoDB;

-- A variant is the sellable unit (SKU): e.g. dress / size M / aqua blue.
CREATE TABLE product_variants (
    variant_id    INT UNSIGNED    NOT NULL,
    product_id    INT UNSIGNED    NOT NULL,
    sku           VARCHAR(40)     NOT NULL,
    size          VARCHAR(10)     NULL,                    -- NULL when the category has no sizes
    color         VARCHAR(30)     NULL,                    -- marketing name, e.g. 'aqua blue'
    color_family  VARCHAR(15)     NULL,                    -- normalized: 'blue','red',...
    price         DECIMAL(10,2)   NOT NULL,
    weight_g      INT UNSIGNED    NULL,
    is_active     BOOLEAN         NOT NULL DEFAULT TRUE,
    PRIMARY KEY (variant_id),
    UNIQUE KEY uq_variants_sku (sku),
    CONSTRAINT fk_variants_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT chk_variant_price CHECK (price >= 0)
) ENGINE=InnoDB;

-- Stock per variant, kept in its own narrow table: it is the hottest
-- row in the system (every add-to-cart / checkout touches it).
CREATE TABLE inventory (
    variant_id         INT UNSIGNED  NOT NULL,
    quantity_on_hand   INT           NOT NULL,
    quantity_reserved  INT           NOT NULL DEFAULT 0,  -- held by in-flight checkouts
    quantity_available INT AS (quantity_on_hand - quantity_reserved) STORED,
    reorder_point      INT           NOT NULL DEFAULT 5,
    updated_at         DATETIME      NOT NULL,
    PRIMARY KEY (variant_id),
    CONSTRAINT fk_inventory_variant FOREIGN KEY (variant_id) REFERENCES product_variants(variant_id),
    CONSTRAINT chk_inventory_nonneg CHECK (quantity_on_hand >= 0 AND quantity_reserved >= 0)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Carts (durable copy; the live cart is in Redis, see redis/key_design.md)
-- ---------------------------------------------------------------------
CREATE TABLE shipping_options (
    shipping_option_id  TINYINT UNSIGNED NOT NULL,
    code                VARCHAR(20)    NOT NULL,
    name                VARCHAR(60)    NOT NULL,
    carrier             VARCHAR(30)    NOT NULL,
    min_days            TINYINT UNSIGNED NOT NULL,
    max_days            TINYINT UNSIGNED NOT NULL,
    base_fee            DECIMAL(8,2)   NOT NULL,
    is_return_option    BOOLEAN        NOT NULL DEFAULT FALSE,
    PRIMARY KEY (shipping_option_id),
    UNIQUE KEY uq_shipping_code (code)
) ENGINE=InnoDB;

CREATE TABLE carts (
    cart_id             BIGINT UNSIGNED NOT NULL,
    user_id             INT UNSIGNED   NOT NULL,
    status              ENUM('active','converted','abandoned') NOT NULL,
    created_device      ENUM('desktop','laptop','tablet','mobile') NOT NULL,
    last_device         ENUM('desktop','laptop','tablet','mobile') NOT NULL,
    revision            INT UNSIGNED   NOT NULL DEFAULT 0,  -- +1 on every cart change; stale writes are ignored
    created_at          DATETIME       NOT NULL,
    updated_at          DATETIME       NOT NULL,
    -- NULL unless the cart is active, so the UNIQUE key allows one active cart per user
    active_user_id      INT UNSIGNED AS (IF(status = 'active', user_id, NULL)) STORED,
    PRIMARY KEY (cart_id),
    UNIQUE KEY uq_one_active_cart (active_user_id),
    CONSTRAINT fk_carts_user FOREIGN KEY (user_id) REFERENCES users(user_id)
) ENGINE=InnoDB;

CREATE TABLE cart_items (
    cart_id      BIGINT UNSIGNED NOT NULL,
    variant_id   INT UNSIGNED    NOT NULL,
    quantity     SMALLINT UNSIGNED NOT NULL,
    unit_price   DECIMAL(10,2)   NOT NULL,                 -- price when added; re-priced at checkout
    added_at     DATETIME        NOT NULL,
    PRIMARY KEY (cart_id, variant_id),
    CONSTRAINT fk_cart_items_cart    FOREIGN KEY (cart_id)    REFERENCES carts(cart_id),
    CONSTRAINT fk_cart_items_variant FOREIGN KEY (variant_id) REFERENCES product_variants(variant_id),
    CONSTRAINT chk_cart_qty CHECK (quantity > 0)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Orders, payments, shipments
-- ---------------------------------------------------------------------
CREATE TABLE orders (
    order_id               BIGINT UNSIGNED NOT NULL,
    user_id                INT UNSIGNED   NOT NULL,
    cart_id                BIGINT UNSIGNED NULL,
    shipping_address_id    INT UNSIGNED   NOT NULL,
    shipping_option_id     TINYINT UNSIGNED NOT NULL,
    payment_method_id      INT UNSIGNED   NOT NULL,
    status                 ENUM('pending','paid','shipped','delivered','cancelled',
                                'partially_returned','returned') NOT NULL,
    subtotal               DECIMAL(10,2)  NOT NULL,
    tax_amount             DECIMAL(10,2)  NOT NULL,
    shipping_fee           DECIMAL(8,2)   NOT NULL,
    total_amount           DECIMAL(10,2)  NOT NULL,
    placed_at              DATETIME       NOT NULL,
    expected_ship_date     DATE           NOT NULL,
    expected_delivery_date DATE           NOT NULL,
    PRIMARY KEY (order_id),
    UNIQUE KEY uq_orders_cart (cart_id),                   -- a cart converts at most once
    CONSTRAINT fk_orders_user     FOREIGN KEY (user_id)             REFERENCES users(user_id),
    CONSTRAINT fk_orders_cart     FOREIGN KEY (cart_id)             REFERENCES carts(cart_id),
    CONSTRAINT fk_orders_address  FOREIGN KEY (shipping_address_id) REFERENCES addresses(address_id),
    CONSTRAINT fk_orders_shipping FOREIGN KEY (shipping_option_id)  REFERENCES shipping_options(shipping_option_id),
    CONSTRAINT fk_orders_pm       FOREIGN KEY (payment_method_id)   REFERENCES payment_methods(payment_method_id),
    CONSTRAINT chk_orders_total CHECK (total_amount = subtotal + tax_amount + shipping_fee)
) ENGINE=InnoDB;

CREATE TABLE order_items (
    order_item_id  BIGINT UNSIGNED NOT NULL,
    order_id       BIGINT UNSIGNED NOT NULL,
    variant_id     INT UNSIGNED    NOT NULL,
    product_id     INT UNSIGNED    NOT NULL,               -- copied from variant (immutable), saves a join
    item_description VARCHAR(200)  NOT NULL,               -- name/size/colour as shown at purchase time
    quantity       SMALLINT UNSIGNED NOT NULL,
    unit_price     DECIMAL(10,2)   NOT NULL,               -- price actually charged
    line_total     DECIMAL(10,2)   NOT NULL,
    PRIMARY KEY (order_item_id),
    CONSTRAINT fk_oi_order   FOREIGN KEY (order_id)   REFERENCES orders(order_id),
    CONSTRAINT fk_oi_variant FOREIGN KEY (variant_id) REFERENCES product_variants(variant_id),
    CONSTRAINT fk_oi_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT chk_oi_qty CHECK (quantity > 0)
) ENGINE=InnoDB;

CREATE TABLE payments (
    payment_id         BIGINT UNSIGNED NOT NULL,
    order_id           BIGINT UNSIGNED NOT NULL,
    payment_method_id  INT UNSIGNED   NOT NULL,
    amount             DECIMAL(10,2)  NOT NULL,
    currency           CHAR(3)        NOT NULL DEFAULT 'USD',
    status             ENUM('authorized','captured','failed','refunded','partially_refunded') NOT NULL,
    idempotency_key    CHAR(36)       NOT NULL,            -- sent with the charge request; a retry cannot charge twice
    provider_txn_id    VARCHAR(64)    NOT NULL,            -- provider charge/intent id, not card data
    created_at         DATETIME       NOT NULL,
    PRIMARY KEY (payment_id),
    UNIQUE KEY uq_payments_idempotency (idempotency_key),
    UNIQUE KEY uq_payments_txn (provider_txn_id),
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_payments_pm    FOREIGN KEY (payment_method_id) REFERENCES payment_methods(payment_method_id)
) ENGINE=InnoDB;

CREATE TABLE shipments (
    shipment_id      BIGINT UNSIGNED NOT NULL,
    order_id         BIGINT UNSIGNED NOT NULL,
    carrier          VARCHAR(30)    NOT NULL,
    tracking_number  VARCHAR(40)    NOT NULL,
    status           ENUM('label_created','in_transit','delivered','exception') NOT NULL,
    shipped_at       DATETIME       NULL,
    delivered_at     DATETIME       NULL,
    PRIMARY KEY (shipment_id),
    CONSTRAINT fk_shipments_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Returns, refunds, exchanges
-- ---------------------------------------------------------------------
CREATE TABLE returns (
    return_id                  BIGINT UNSIGNED NOT NULL,
    order_id                   BIGINT UNSIGNED NOT NULL,
    user_id                    INT UNSIGNED   NOT NULL,
    resolution                 ENUM('refund','exchange') NOT NULL,
    status                     ENUM('requested','label_issued','in_transit','received',
                                    'refunded','exchanged','rejected') NOT NULL,
    return_shipping_option_id  TINYINT UNSIGNED NOT NULL,
    return_tracking_number     VARCHAR(40)    NULL,
    created_at                 DATETIME       NOT NULL,
    updated_at                 DATETIME       NOT NULL,
    PRIMARY KEY (return_id),
    CONSTRAINT fk_returns_order    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_returns_user     FOREIGN KEY (user_id)  REFERENCES users(user_id),
    CONSTRAINT fk_returns_shipping FOREIGN KEY (return_shipping_option_id) REFERENCES shipping_options(shipping_option_id)
) ENGINE=InnoDB;

CREATE TABLE return_items (
    return_item_id       BIGINT UNSIGNED NOT NULL,
    return_id            BIGINT UNSIGNED NOT NULL,
    order_item_id        BIGINT UNSIGNED NOT NULL,
    quantity             SMALLINT UNSIGNED NOT NULL,
    reason               ENUM('wrong_size','damaged','not_as_described','changed_mind','other') NOT NULL,
    restocking_fee       DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
    refund_amount        DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
    exchange_variant_id  INT UNSIGNED   NULL,               -- replacement size/colour (exchange only)
    PRIMARY KEY (return_item_id),
    CONSTRAINT fk_ri_return      FOREIGN KEY (return_id)           REFERENCES returns(return_id),
    CONSTRAINT fk_ri_order_item  FOREIGN KEY (order_item_id)       REFERENCES order_items(order_item_id),
    CONSTRAINT fk_ri_exch_var    FOREIGN KEY (exchange_variant_id) REFERENCES product_variants(variant_id)
) ENGINE=InnoDB;

CREATE TABLE refunds (
    refund_id        BIGINT UNSIGNED NOT NULL,
    return_id        BIGINT UNSIGNED NOT NULL,
    payment_id       BIGINT UNSIGNED NOT NULL,
    amount           DECIMAL(10,2)  NOT NULL,
    status           ENUM('pending','processed','failed') NOT NULL,
    provider_refund_id VARCHAR(64)  NULL,
    created_at       DATETIME       NOT NULL,
    processed_at     DATETIME       NULL,
    PRIMARY KEY (refund_id),
    CONSTRAINT fk_refunds_return  FOREIGN KEY (return_id)  REFERENCES returns(return_id),
    CONSTRAINT fk_refunds_payment FOREIGN KEY (payment_id) REFERENCES payments(payment_id)
) ENGINE=InnoDB;

CREATE TABLE return_status_history (
    return_id    BIGINT UNSIGNED NOT NULL,
    status       ENUM('requested','label_issued','in_transit','received',
                      'refunded','exchanged','rejected') NOT NULL,
    changed_at   DATETIME       NOT NULL,
    note         VARCHAR(200)   NULL,
    PRIMARY KEY (return_id, changed_at, status),
    CONSTRAINT fk_rsh_return FOREIGN KEY (return_id) REFERENCES returns(return_id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Transactional outbox: rows written in the SAME transaction as the
-- business change, then published to MongoDB / Redis / graph by a relay.
-- ---------------------------------------------------------------------
CREATE TABLE outbox_events (
    event_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    aggregate_type  VARCHAR(30)    NOT NULL,               -- 'order','variant','inventory',...
    aggregate_id    BIGINT UNSIGNED NOT NULL,
    event_type      VARCHAR(40)    NOT NULL,               -- 'OrderPlaced','StockChanged',...
    payload         JSON           NOT NULL,
    created_at      DATETIME(3)    NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    published_at    DATETIME(3)    NULL,
    PRIMARY KEY (event_id),
    KEY ix_outbox_unpublished (published_at, event_id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Triggers maintaining the denormalized users.order_count / last_purchase_at
-- (bulk loads disable them and recompute once; see generator/commerce.py)
-- ---------------------------------------------------------------------
DELIMITER //
CREATE TRIGGER trg_orders_after_insert
AFTER INSERT ON orders
FOR EACH ROW
BEGIN
    IF @disable_triggers IS NULL THEN
        UPDATE users
           SET order_count      = order_count + 1,
               last_purchase_at = IF(NEW.status IN ('paid', 'shipped', 'delivered', 'partially_returned', 'returned'),
                                     GREATEST(COALESCE(last_purchase_at, NEW.placed_at), NEW.placed_at),
                                     last_purchase_at)
         WHERE user_id = NEW.user_id;
        INSERT INTO outbox_events (aggregate_type, aggregate_id, event_type, payload)
        VALUES ('order', NEW.order_id, 'OrderPlaced',
                JSON_OBJECT('order_id', NEW.order_id, 'user_id', NEW.user_id,
                            'placed_at', NEW.placed_at, 'total', NEW.total_amount));
    END IF;
END//

-- A status change can turn an order into a purchase (pending -> paid) or take one away
-- (paid -> cancelled), so the user's last purchase is recomputed from their purchase orders.
CREATE TRIGGER trg_orders_after_status_change
AFTER UPDATE ON orders
FOR EACH ROW
BEGIN
    IF @disable_triggers IS NULL AND NOT (OLD.status <=> NEW.status) THEN
        UPDATE users
           SET last_purchase_at = (SELECT MAX(placed_at) FROM orders
                                    WHERE user_id = NEW.user_id
                                      AND status IN ('paid', 'shipped', 'delivered', 'partially_returned', 'returned'))
         WHERE user_id = NEW.user_id;
    END IF;
END//
DELIMITER ;

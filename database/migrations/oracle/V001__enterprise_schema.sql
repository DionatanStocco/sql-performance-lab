CREATE TABLE schema_migrations (
    version VARCHAR2(30) NOT NULL,
    description VARCHAR2(200) NOT NULL,
    applied_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT pk_schema_migrations PRIMARY KEY (version)
);

CREATE TABLE customers (
    customer_id NUMBER(19) NOT NULL,
    email VARCHAR2(254) NOT NULL,
    first_name VARCHAR2(100) NOT NULL,
    last_name VARCHAR2(100) NOT NULL,
    customer_status VARCHAR2(20) NOT NULL,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT pk_customers PRIMARY KEY (customer_id),
    CONSTRAINT uq_customers_email UNIQUE (email),
    CONSTRAINT ck_customers_id CHECK (customer_id > 0),
    CONSTRAINT ck_customers_status CHECK (customer_status IN ('ACTIVE', 'INACTIVE', 'SUSPENDED'))
);

CREATE TABLE categories (
    category_id NUMBER(19) NOT NULL,
    parent_category_id NUMBER(19),
    category_name VARCHAR2(150) NOT NULL,
    description VARCHAR2(1000),
    CONSTRAINT pk_categories PRIMARY KEY (category_id),
    CONSTRAINT uq_categories_name UNIQUE (category_name),
    CONSTRAINT ck_categories_id CHECK (category_id > 0),
    CONSTRAINT fk_categories_parent FOREIGN KEY (parent_category_id) REFERENCES categories (category_id) ON DELETE SET NULL
);

CREATE TABLE suppliers (
    supplier_id NUMBER(19) NOT NULL,
    supplier_name VARCHAR2(200) NOT NULL,
    contact_email VARCHAR2(254),
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT pk_suppliers PRIMARY KEY (supplier_id),
    CONSTRAINT uq_suppliers_name UNIQUE (supplier_name),
    CONSTRAINT uq_suppliers_email UNIQUE (contact_email),
    CONSTRAINT ck_suppliers_id CHECK (supplier_id > 0)
);

CREATE TABLE products (
    product_id NUMBER(19) NOT NULL,
    sku VARCHAR2(64) NOT NULL,
    product_name VARCHAR2(200) NOT NULL,
    category_id NUMBER(19) NOT NULL,
    supplier_id NUMBER(19) NOT NULL,
    unit_price NUMBER(12, 2) NOT NULL,
    product_status VARCHAR2(20) NOT NULL,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT pk_products PRIMARY KEY (product_id),
    CONSTRAINT uq_products_sku UNIQUE (sku),
    CONSTRAINT ck_products_id CHECK (product_id > 0),
    CONSTRAINT ck_products_price CHECK (unit_price >= 0),
    CONSTRAINT ck_products_status CHECK (product_status IN ('ACTIVE', 'DISCONTINUED')),
    CONSTRAINT fk_products_category FOREIGN KEY (category_id) REFERENCES categories (category_id),
    CONSTRAINT fk_products_supplier FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
);

CREATE TABLE warehouses (
    warehouse_id NUMBER(19) NOT NULL,
    warehouse_code VARCHAR2(32) NOT NULL,
    warehouse_name VARCHAR2(150) NOT NULL,
    location VARCHAR2(200) NOT NULL,
    CONSTRAINT pk_warehouses PRIMARY KEY (warehouse_id),
    CONSTRAINT uq_warehouses_code UNIQUE (warehouse_code),
    CONSTRAINT ck_warehouses_id CHECK (warehouse_id > 0)
);

CREATE TABLE inventory (
    product_id NUMBER(19) NOT NULL,
    warehouse_id NUMBER(19) NOT NULL,
    quantity_on_hand NUMBER(19) DEFAULT 0 NOT NULL,
    reorder_level NUMBER(19) DEFAULT 0 NOT NULL,
    updated_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT pk_inventory PRIMARY KEY (product_id, warehouse_id),
    CONSTRAINT ck_inventory_quantity CHECK (quantity_on_hand >= 0),
    CONSTRAINT ck_inventory_reorder CHECK (reorder_level >= 0),
    CONSTRAINT fk_inventory_product FOREIGN KEY (product_id) REFERENCES products (product_id),
    CONSTRAINT fk_inventory_warehouse FOREIGN KEY (warehouse_id) REFERENCES warehouses (warehouse_id)
);

CREATE TABLE orders (
    order_id NUMBER(19) NOT NULL,
    customer_id NUMBER(19) NOT NULL,
    order_status VARCHAR2(20) NOT NULL,
    ordered_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    total_amount NUMBER(14, 2) NOT NULL,
    currency CHAR(3) DEFAULT 'USD' NOT NULL,
    CONSTRAINT pk_orders PRIMARY KEY (order_id),
    CONSTRAINT ck_orders_id CHECK (order_id > 0),
    CONSTRAINT ck_orders_total CHECK (total_amount >= 0),
    CONSTRAINT ck_orders_status CHECK (order_status IN ('PENDING', 'PAID', 'FULFILLED', 'CANCELLED', 'REFUNDED')),
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE order_items (
    order_id NUMBER(19) NOT NULL,
    line_number NUMBER(10) NOT NULL,
    product_id NUMBER(19) NOT NULL,
    quantity NUMBER(10) NOT NULL,
    unit_price NUMBER(12, 2) NOT NULL,
    discount_amount NUMBER(12, 2) DEFAULT 0 NOT NULL,
    CONSTRAINT pk_order_items PRIMARY KEY (order_id, line_number),
    CONSTRAINT ck_order_items_line CHECK (line_number > 0),
    CONSTRAINT ck_order_items_quantity CHECK (quantity > 0),
    CONSTRAINT ck_order_items_price CHECK (unit_price >= 0),
    CONSTRAINT ck_order_items_discount CHECK (discount_amount >= 0 AND discount_amount <= quantity * unit_price),
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id) REFERENCES products (product_id)
);

CREATE TABLE payments (
    payment_id NUMBER(19) NOT NULL,
    order_id NUMBER(19) NOT NULL,
    amount NUMBER(14, 2) NOT NULL,
    payment_status VARCHAR2(20) NOT NULL,
    payment_method VARCHAR2(30) NOT NULL,
    created_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    settled_at TIMESTAMP(6),
    CONSTRAINT pk_payments PRIMARY KEY (payment_id),
    CONSTRAINT ck_payments_id CHECK (payment_id > 0),
    CONSTRAINT ck_payments_amount CHECK (amount > 0),
    CONSTRAINT ck_payments_status CHECK (payment_status IN ('PENDING', 'AUTHORIZED', 'SETTLED', 'FAILED', 'REFUNDED')),
    CONSTRAINT ck_payments_method CHECK (payment_method IN ('CARD', 'BANK_TRANSFER', 'WALLET', 'CASH')),
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE TABLE shipments (
    shipment_id NUMBER(19) NOT NULL,
    order_id NUMBER(19) NOT NULL,
    carrier VARCHAR2(100) NOT NULL,
    tracking_number VARCHAR2(100),
    shipment_status VARCHAR2(20) NOT NULL,
    shipped_at TIMESTAMP(6),
    delivered_at TIMESTAMP(6),
    CONSTRAINT pk_shipments PRIMARY KEY (shipment_id),
    CONSTRAINT uq_shipments_tracking UNIQUE (tracking_number),
    CONSTRAINT ck_shipments_id CHECK (shipment_id > 0),
    CONSTRAINT ck_shipments_status CHECK (shipment_status IN ('PENDING', 'SHIPPED', 'DELIVERED', 'FAILED', 'RETURNED')),
    CONSTRAINT ck_shipments_dates CHECK (delivered_at IS NULL OR shipped_at IS NULL OR delivered_at >= shipped_at),
    CONSTRAINT fk_shipments_order FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE TABLE transaction_history (
    transaction_id NUMBER(19) NOT NULL,
    order_id NUMBER(19) NOT NULL,
    event_type VARCHAR2(50) NOT NULL,
    outcome VARCHAR2(20) NOT NULL,
    occurred_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    notes VARCHAR2(1000),
    CONSTRAINT pk_transaction_history PRIMARY KEY (transaction_id),
    CONSTRAINT ck_transaction_history_id CHECK (transaction_id > 0),
    CONSTRAINT ck_transaction_history_outcome CHECK (outcome IN ('SUCCESS', 'FAILED', 'REVERSED')),
    CONSTRAINT fk_transaction_order FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE TABLE audit_logs (
    event_id NUMBER(19) NOT NULL,
    entity_type VARCHAR2(50) NOT NULL,
    entity_id NUMBER(19) NOT NULL,
    action VARCHAR2(30) NOT NULL,
    actor VARCHAR2(100) NOT NULL,
    changed_at TIMESTAMP(6) DEFAULT CURRENT_TIMESTAMP NOT NULL,
    details VARCHAR2(2000),
    CONSTRAINT pk_audit_logs PRIMARY KEY (event_id),
    CONSTRAINT ck_audit_logs_id CHECK (event_id > 0),
    CONSTRAINT ck_audit_logs_entity_id CHECK (entity_id > 0)
);

CREATE INDEX idx_customers_created ON customers (created_at);
CREATE INDEX idx_products_category ON products (category_id);
CREATE INDEX idx_products_supplier ON products (supplier_id);
CREATE INDEX idx_inventory_warehouse ON inventory (warehouse_id);
CREATE INDEX idx_orders_customer_date ON orders (customer_id, ordered_at);
CREATE INDEX idx_orders_status_date ON orders (order_status, ordered_at);
CREATE INDEX idx_order_items_product ON order_items (product_id);
CREATE INDEX idx_payments_order_status ON payments (order_id, payment_status);
CREATE INDEX idx_shipments_order_status ON shipments (order_id, shipment_status);
CREATE INDEX idx_transactions_order_time ON transaction_history (order_id, occurred_at);
CREATE INDEX idx_audit_entity_time ON audit_logs (entity_type, entity_id, changed_at);

INSERT INTO schema_migrations (version, description)
VALUES ('001', 'Create enterprise commerce schema');
COMMIT;

import sqlite3

DATABASE = 'smartcart.db'


def init_db():
    """Creates all SmartCart tables in SQLite if they don't already exist."""
    conn = sqlite3.connect(DATABASE)
    cursor = conn.cursor()

    cursor.executescript("""
        -- --------------------------------------------------------
        -- TABLE: admin
        -- --------------------------------------------------------
        CREATE TABLE IF NOT EXISTS admin (
            admin_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT    NOT NULL,
            email         TEXT    UNIQUE NOT NULL,
            password      TEXT    NOT NULL,
            profile_image TEXT    DEFAULT NULL
        );

        -- --------------------------------------------------------
        -- TABLE: users
        -- --------------------------------------------------------
        CREATE TABLE IF NOT EXISTS users (
            user_id  INTEGER PRIMARY KEY AUTOINCREMENT,
            name     TEXT NOT NULL,
            email    TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            phone    TEXT DEFAULT NULL,
            address  TEXT DEFAULT NULL
        );

        -- --------------------------------------------------------
        -- TABLE: products
        -- --------------------------------------------------------
        CREATE TABLE IF NOT EXISTS products (
            product_id  INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            description TEXT    DEFAULT NULL,
            category    TEXT    DEFAULT NULL,
            price       REAL    NOT NULL,
            image       TEXT    DEFAULT NULL
        );

        -- --------------------------------------------------------
        -- TABLE: orders
        -- --------------------------------------------------------
        CREATE TABLE IF NOT EXISTS orders (
            order_id             INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id              INTEGER NOT NULL,
            razorpay_order_id    TEXT    DEFAULT NULL,
            razorpay_payment_id  TEXT    DEFAULT NULL,
            amount               REAL    NOT NULL,
            payment_status       TEXT    DEFAULT 'pending',
            delivery_address     TEXT    DEFAULT NULL,
            created_at           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        -- --------------------------------------------------------
        -- TABLE: order_items
        -- --------------------------------------------------------
        CREATE TABLE IF NOT EXISTS order_items (
            item_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id     INTEGER NOT NULL,
            product_id   INTEGER DEFAULT NULL,
            product_name TEXT    NOT NULL,
            quantity     INTEGER NOT NULL,
            price        REAL    NOT NULL,
            FOREIGN KEY (order_id)   REFERENCES orders(order_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        );
    """)

    conn.commit()
    conn.close()
    print("✅ Database initialized successfully! All tables created in 'smartcart.db'.")


if __name__ == '__main__':
    init_db()
import os
import sqlite3

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.getenv("STORE_DB_PATH", os.path.join(BASE_DIR, "data", "catalog.db"))

INTERVENTION_LOG_DDL = """
CREATE TABLE IF NOT EXISTS intervention_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id TEXT NOT NULL,
    cart_epoch INTEGER NOT NULL DEFAULT 1,
    root_cause_id TEXT,
    explanation TEXT,
    headline TEXT,
    body TEXT,
    shap_drivers TEXT,
    llm_used INTEGER DEFAULT 0,
    llm_latency_ms INTEGER,
    explanation_ai TEXT,
    features_json TEXT,
    decision_source TEXT DEFAULT 'model',
    user_response TEXT,
    action TEXT,
    responded_ts INTEGER,
    order_id TEXT,
    UNIQUE(session_id, root_cause_id, cart_epoch)
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS session_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    sku_id TEXT,
    query TEXT,
    results_shown_json TEXT,
    clicked_skus_json TEXT,
    ts_epoch_ms INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON session_events(session_id, ts_epoch_ms);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id INTEGER NOT NULL,
    sku_id TEXT NOT NULL,
    qty INTEGER NOT NULL DEFAULT 1,
    added_ts INTEGER NOT NULL,
    emi_enabled INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, sku_id)
);

CREATE TABLE IF NOT EXISTS user_state (
    user_id INTEGER PRIMARY KEY,
    cart_epoch INTEGER NOT NULL DEFAULT 1,
    last_epoch_start_ts INTEGER NOT NULL DEFAULT 0,
    session_id TEXT
);

CREATE TABLE IF NOT EXISTS evaluation_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id TEXT NOT NULL,
    trigger_event TEXT,
    at_risk INTEGER,
    risk_score REAL,
    root_cause_id TEXT,
    confidence REAL,
    guardrail_applied INTEGER
);

""" + INTERVENTION_LOG_DDL + """

CREATE TABLE IF NOT EXISTS intervention_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    intervention_id INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    cart_epoch INTEGER NOT NULL DEFAULT 1,
    action TEXT NOT NULL,
    action_ts INTEGER NOT NULL,
    payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_actions_intervention ON intervention_actions(intervention_id);

CREATE TABLE IF NOT EXISTS price_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    sku_id TEXT NOT NULL,
    target_price_inr REAL NOT NULL,
    created_ts INTEGER NOT NULL,
    triggered_ts INTEGER,
    status TEXT NOT NULL DEFAULT 'active'
);

CREATE TABLE IF NOT EXISTS current_decision (
    session_id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    state TEXT,
    at_risk INTEGER,
    risk_score REAL,
    root_cause_id TEXT,
    confidence REAL,
    guardrail_applied INTEGER,
    headline TEXT,
    body TEXT,
    explanation TEXT,
    shap_drivers TEXT,
    intervention_id INTEGER,
    epoch_ts INTEGER,
    similar_products_json TEXT,
    anchor_product_json TEXT
);
"""


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(current_decision)")}
        if "intervention_id" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN intervention_id INTEGER")
        if "epoch_ts" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN epoch_ts INTEGER")
        if "similar_products_json" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN similar_products_json TEXT")
        if "anchor_product_json" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN anchor_product_json TEXT")
        if "offer_type" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN offer_type TEXT")
        if "offer_expires_at" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN offer_expires_at INTEGER")
        if "decision_source" not in cols:
            conn.execute("ALTER TABLE current_decision ADD COLUMN decision_source TEXT DEFAULT 'model'")
        ucols = {r[1] for r in conn.execute("PRAGMA table_info(user_state)")}
        if "delivery_waived_until" not in ucols:
            conn.execute("ALTER TABLE user_state ADD COLUMN delivery_waived_until INTEGER")
        pcols = {r[1] for r in conn.execute("PRAGMA table_info(products)")}
        if "specs_json" not in pcols:
            conn.execute("ALTER TABLE products ADD COLUMN specs_json TEXT")
        if "reviews_json" not in pcols:
            conn.execute("ALTER TABLE products ADD COLUMN reviews_json TEXT")
        ecols = {r[1] for r in conn.execute("PRAGMA table_info(evaluation_log)")}
        if "decision_source" not in ecols:
            conn.execute("ALTER TABLE evaluation_log ADD COLUMN decision_source TEXT DEFAULT 'model'")
        icols = {r[1] for r in conn.execute("PRAGMA table_info(intervention_log)")}
        if "cart_epoch" not in icols:
            # Pre-3-state schema: wipe dev rows and rebuild with per-epoch
            # attribution + 3-state logging columns (UNIQUE now includes cart_epoch).
            # NOTE: re-run the full SCHEMA, not just INTERVENTION_LOG_DDL — the
            # DROP below removes intervention_actions/price_alerts if present.
            conn.execute("DROP TABLE IF EXISTS intervention_log")
            conn.executescript(SCHEMA)
        # Self-heal: tables that the pre-3-state migration above could have
        # dropped, or that were never created on older DBs.
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "intervention_actions" not in tables or "price_alerts" not in tables:
            conn.executescript(SCHEMA)
        if "explanation_ai" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN explanation_ai TEXT")
        if "features_json" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN features_json TEXT")
        if "decision_source" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN decision_source TEXT DEFAULT 'model'")
        ccols = {r[1] for r in conn.execute("PRAGMA table_info(cart_items)")}
        if "emi_enabled" not in ccols:
            conn.execute("ALTER TABLE cart_items ADD COLUMN emi_enabled INTEGER NOT NULL DEFAULT 0")
        _ensure_seller_columns(conn, pcols)
        conn.commit()
    finally:
        conn.close()


SELLER_COLUMNS = {
    "seller_name": "TEXT",
    "seller_shop": "TEXT",
    "seller_location": "TEXT",
    "delivery_partner": "TEXT",
    "seller_rating": "REAL",
    "seller_products": "INTEGER",
    "on_time_rate": "REAL",
    "seller_tenure_years": "INTEGER",
}

# Deterministic pools — same (brand, category) always maps to the same seller,
# so the seller card stays stable across page loads and the rating math below
# is real (computed over the seller's actual catalog rows).
SELLER_NAMES = [
    "Anand Mehta", "Rohit Malhotra", "Priya Venkatesh", "Imran Shaikh",
    "Kavitha Reddy", "Arjun Nair", "Sneha Deshpande", "Vikram Singhania",
    "Farhan Ali", "Divya Krishnan", "Rahul Saxena", "Meera Iyer",
]
SHOP_WORDS = ["Electronics", "Digital Hub", "Traders", "Collection", "Mart",
              "Retail", "Enterprises", "Store", "Zone", "Outfitters"]
CITIES = [
    "Mumbai, Maharashtra", "Delhi NCR", "Bengaluru, Karnataka",
    "Hyderabad, Telangana", "Chennai, Tamil Nadu", "Pune, Maharashtra",
    "Kolkata, West Bengal", "Jaipur, Rajasthan", "Ahmedabad, Gujarat",
]
DELIVERY_PARTNERS = ["Ekart", "Delhivery", "Blue Dart", "Shadowfax",
                     "DTDC", "XpressBees", "India Post Speed Post"]


def _ensure_seller_columns(conn, pcols) -> None:
    for col, ctype in SELLER_COLUMNS.items():
        if col not in pcols:
            conn.execute(f"ALTER TABLE products ADD COLUMN {col} {ctype}")
    if conn.execute("SELECT 1 FROM products WHERE seller_name IS NOT NULL LIMIT 1").fetchone():
        return
    _backfill_sellers(conn)


def _backfill_sellers(conn) -> None:
    """Assign a seller per (brand, category) group, then compute the seller's
    rating/products_count over ALL of their rows — so "avg rating for his
    products" is a real aggregate, not a per-product fiction."""
    groups: dict[str, list] = {}
    for r in conn.execute(
        "SELECT sku_id, brand, category, rating FROM products"
    ).fetchall():
        groups.setdefault(f"{r['brand']} | {r['category']}", []).append(r)

    assigned: dict[str, dict] = {}
    for key, items in groups.items():
        brand, _cat = key.split(" | ", 1)
        h = sum(ord(c) for c in key)
        name = SELLER_NAMES[h % len(SELLER_NAMES)]
        shop = f"{brand} {SHOP_WORDS[(h // 7) % len(SHOP_WORDS)]}"
        assigned[key] = {
            "seller_name": name,
            "seller_shop": shop,
            "seller_location": CITIES[(h // 3) % len(CITIES)],
            "delivery_partner": DELIVERY_PARTNERS[h % len(DELIVERY_PARTNERS)],
            "on_time_rate": 93.0 + (h % 7),
            "seller_tenure_years": 3 + (h % 10),
        }
        for it in items:
            conn.execute(
                "UPDATE products SET seller_name=?, seller_shop=?, seller_location=?, "
                "delivery_partner=?, on_time_rate=?, seller_tenure_years=? WHERE sku_id=?",
                (assigned[key]["seller_name"], assigned[key]["seller_shop"],
                 assigned[key]["seller_location"], assigned[key]["delivery_partner"],
                 assigned[key]["on_time_rate"], assigned[key]["seller_tenure_years"],
                 it["sku_id"]),
            )

    for key, meta in assigned.items():
        aggr = conn.execute(
            "SELECT COUNT(*) AS n, AVG(rating) AS avg_r FROM products "
            "WHERE seller_name = ?",
            (meta["seller_name"],),
        ).fetchone()
        conn.execute(
            "UPDATE products SET seller_rating=?, seller_products=? WHERE seller_name=?",
            (round(aggr["avg_r"], 2), aggr["n"], meta["seller_name"]),
        )

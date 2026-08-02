import os
import sqlite3

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DB_PATH = os.getenv("STORE_DB_PATH", os.path.join(BASE_DIR, "data", "catalog.db"))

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

CREATE TABLE IF NOT EXISTS intervention_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    session_id TEXT NOT NULL,
    root_cause_id TEXT,
    explanation TEXT,
    headline TEXT,
    body TEXT,
    shap_drivers TEXT,
    llm_used INTEGER DEFAULT 0,
    llm_latency_ms INTEGER,
    explanation_ai TEXT,
    features_json TEXT,
    user_response TEXT,
    UNIQUE(session_id, root_cause_id)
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
        pcols = {r[1] for r in conn.execute("PRAGMA table_info(products)")}
        if "specs_json" not in pcols:
            conn.execute("ALTER TABLE products ADD COLUMN specs_json TEXT")
        if "reviews_json" not in pcols:
            conn.execute("ALTER TABLE products ADD COLUMN reviews_json TEXT")
        ecols = {r[1] for r in conn.execute("PRAGMA table_info(evaluation_log)")}
        if "decision_source" not in ecols:
            conn.execute("ALTER TABLE evaluation_log ADD COLUMN decision_source TEXT DEFAULT 'model'")
        icols = {r[1] for r in conn.execute("PRAGMA table_info(intervention_log)")}
        if "explanation_ai" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN explanation_ai TEXT")
        if "features_json" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN features_json TEXT")
        if "decision_source" not in icols:
            conn.execute("ALTER TABLE intervention_log ADD COLUMN decision_source TEXT DEFAULT 'model'")
        conn.commit()
    finally:
        conn.close()

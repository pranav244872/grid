"""Seed storefront data: one admin + synthetic customer accounts, all sharing a single
password, all with empty carts. Deletes the old demo accounts (demo_customer,
judge_account) and their session/cart/order data."""

import os
import sqlite3
import sys

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__)))
DB_PATH = os.getenv("STORE_DB_PATH", os.path.join(BASE_DIR, "data", "catalog.db"))

SHARED_PASSWORD = "password123"

ADMIN = ("admin_grid", "admin@cartflip.in")

CUSTOMERS = [
    ("priya.sharma", "priya.sharma@gmail.com"),
    ("arjun.mehta", "arjun.mehta@gmail.com"),
    ("sneha.patel", "sneha.patel@gmail.com"),
    ("rahul.verma", "rahul.verma@gmail.com"),
    ("ananya.iyer", "ananya.iyer@gmail.com"),
    ("vikram.singh", "vikram.singh@gmail.com"),
    ("meera.nair", "meera.nair@gmail.com"),
    ("rohan.kapoor", "rohan.kapoor@gmail.com"),
    ("divya.reddy", "divya.reddy@gmail.com"),
    ("karan.malhotra", "karan.malhotra@gmail.com"),
    ("ishaan.gupta", "ishaan.gupta@gmail.com"),
    ("tanvi.desai", "tanvi.desai@gmail.com"),
    ("aditya.kulkarni", "aditya.kulkarni@gmail.com"),
    ("kavya.joshi", "kavya.joshi@gmail.com"),
    ("nikhil.rao", "nikhil.rao@gmail.com"),
    ("shruti.agrawal", "shruti.agrawal@gmail.com"),
    ("amit.khanna", "amit.khanna@gmail.com"),
    ("pooja.bhatia", "pooja.bhatia@gmail.com"),
    ("siddharth.chopra", "siddharth.chopra@gmail.com"),
    ("neha.tandon", "neha.tandon@gmail.com"),
]

DELETED_DEMO = ("demo_customer", "judge_account")


def hash_password(password: str) -> str:
    import bcrypt
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def purge_demo_users(conn):
    tables = _tables(conn)
    for username in DELETED_DEMO:
        row = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if not row:
            continue
        user_id = row["id"]
        if "session_events" in tables:
            for sid in conn.execute("SELECT session_id FROM session_events WHERE user_id = ?", (user_id,)):
                conn.execute("DELETE FROM session_events WHERE session_id = ?", (sid["session_id"],))
                conn.execute("DELETE FROM current_decision WHERE session_id = ?", (sid["session_id"],))
                conn.execute("DELETE FROM evaluation_log WHERE session_id = ?", (sid["session_id"],))
                conn.execute("DELETE FROM intervention_log WHERE session_id = ?", (sid["session_id"],))
        for t in ("cart_items", "user_state"):
            if t in tables:
                conn.execute(f"DELETE FROM {t} WHERE user_id = ?", (user_id,))
        if "orders" in tables:
            conn.execute("DELETE FROM orders WHERE user_id = ?", (str(user_id),))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        print(f"  removed demo user {username}")


def seed_users(conn):
    pw = hash_password(SHARED_PASSWORD)
    for username, email, role in [(ADMIN[0], ADMIN[1], "admin")] + [(u, e, "customer") for u, e in CUSTOMERS]:
        row = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if row:
            conn.execute("UPDATE users SET password_hash = ?, email = ?, role = ? WHERE username = ?",
                         (pw, email, role, username))
        else:
            conn.execute("INSERT INTO users (username, password_hash, email, role) VALUES (?, ?, ?, ?)",
                         (username, pw, email, role))
    print(f"  ensured {1 + len(CUSTOMERS)} accounts (shared password: {SHARED_PASSWORD})")


def empty_all_carts(conn):
    tables = _tables(conn)
    for t in ("cart_items", "user_state", "session_events", "current_decision",
              "evaluation_log", "intervention_log"):
        if t in tables:
            conn.execute(f"DELETE FROM {t}")
    print("  cleared all carts, session state, and evaluation data")


def main():
    fresh = "--fresh" in sys.argv[1:]
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        purge_demo_users(conn)
        seed_users(conn)
        if fresh:
            empty_all_carts(conn)
        else:
            print("  preserved all carts, session state, and evaluation data")
        conn.commit()
    finally:
        conn.close()
    print("Seed complete.")


if __name__ == "__main__":
    main()

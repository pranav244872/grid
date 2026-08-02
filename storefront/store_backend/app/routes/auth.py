import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    username: str
    password: str
    email: str = ""


class LoginRequest(BaseModel):
    username: str
    password: str


def _new_browsing_session(conn, user_id: int) -> str:
    """Fresh session per login/register: rotate session_id, wipe cart epoch state,
    and purge any current_decision rows left behind by this user's previous
    sessions so a stale intervention from last login never leaks into this one."""
    session_id = f"u{user_id}_{uuid.uuid4().hex[:12]}"
    conn.execute(
        """
        INSERT INTO user_state (user_id, cart_epoch, last_epoch_start_ts, session_id)
        VALUES (?, 1, 0, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            session_id = excluded.session_id,
            cart_epoch = 1,
            last_epoch_start_ts = 0
        """,
        (user_id, session_id),
    )
    # Purge any prior decisions tied to this user's previous session ids
    conn.execute(
        "DELETE FROM current_decision WHERE session_id LIKE ?",
        (f"u{user_id}_%",),
    )
    conn.commit()
    return session_id


@router.post("/register")
def register(req: RegisterRequest):
    username = req.username.strip()
    if len(username) < 3 or len(req.password) < 4:
        raise HTTPException(status_code=400, detail="Username (min 3) and password (min 4) required")
    conn = db.get_conn()
    try:
        exists = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="Username already taken")
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, email, role) VALUES (?, ?, ?, 'customer')",
            (username, auth.hash_password(req.password), req.email),
        )
        conn.commit()
        user_id = cur.lastrowid
        session_id = _new_browsing_session(conn, user_id)
    finally:
        conn.close()
    return {"token": auth.create_token(user_id, "customer"), "username": username,
            "role": "customer", "session_id": session_id}


@router.post("/login")
def login(req: LoginRequest):
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (req.username,)).fetchone()
        if not row or not auth.verify_password(req.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username or password")
        session_id = _new_browsing_session(conn, row["id"])
    finally:
        conn.close()
    return {"token": auth.create_token(row["id"], row["role"]),
            "username": row["username"], "role": row["role"], "session_id": session_id}


@router.post("/logout")
def logout(user: dict = Depends(auth.get_current_user)):
    """Ends the current browsing session deterministically: open interventions
    resolve to 'ignored', the active decision is cleared, and in-memory epoch
    timers/closure flags are dropped. Idempotent — safe to call repeatedly.
    The next login rotates to a fresh session_id via _new_browsing_session."""
    user_id = user["user_id"]
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT session_id FROM user_state WHERE user_id = ?", (user_id,),
        ).fetchone()
        session_id = row["session_id"] if row else None
        if session_id:
            conn.execute(
                "UPDATE intervention_log SET user_response = 'ignored' "
                "WHERE session_id = ? AND user_response IS NULL",
                (session_id,),
            )
            conn.execute("DELETE FROM current_decision WHERE session_id = ?", (session_id,))
        conn.commit()
    finally:
        conn.close()
    if session_id:
        decision.reset_session(user_id, session_id)
    return {"status": "ok"}

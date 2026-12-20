"""Authentication and server-side RBAC/ABAC authorization helpers backed by SQLite."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from fastapi import Depends, HTTPException, Request, status

from backend.config import DB_PATH, GOVERNANCE_DB_PATH, get_auth_secret_key, resolve_data_path

try:
    import bcrypt
except ImportError:  # pragma: no cover
    bcrypt = None  # type: ignore[assignment]


VALID_ROLES = {"admin", "responder", "operator", "customer"}
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
UPPER_PATTERN = re.compile(r"[A-Z]")
LOWER_PATTERN = re.compile(r"[a-z]")
DIGIT_PATTERN = re.compile(r"[0-9]")
SPECIAL_PATTERN = re.compile(r"[^A-Za-z0-9\s]")


def _validate_password_strength(password: str) -> None:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if not UPPER_PATTERN.search(password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not LOWER_PATTERN.search(password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not DIGIT_PATTERN.search(password):
        raise ValueError("Password must contain at least one number.")
    if not SPECIAL_PATTERN.search(password):
        raise ValueError("Password must contain at least one special character (e.g. @, #, !, $).")


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    username: str
    display_name: str
    role: str  # admin | responder | operator | customer
    subject_id: str | None = None
    session_id: str = ""

    def to_public_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "display_name": self.display_name,
            "role": self.role,
            "subject_id": self.subject_id,
        }


def _hash_password(password: str) -> str:
    if bcrypt is not None:
        return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=8)).decode("utf-8")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
    return f"pbkdf2${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("$2") and bcrypt is not None:
        return bcrypt.checkpw(password.encode("utf-8"), stored_hash.encode("utf-8"))
    if stored_hash.startswith("pbkdf2$"):
        _, salt, expected = stored_hash.split("$", 2)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()
        return hmac.compare_digest(actual, expected)
    return False


def _connect_governance_db() -> sqlite3.Connection:
    GOVERNANCE_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(GOVERNANCE_DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_accounts (
            username TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL,
            subject_id TEXT,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def _resolve_or_create_customer_subject(email: str, full_name: str, created_at: str) -> str:
    """Link an existing dataset user by email, or create an isolated customer row in disposable shop.db."""
    db_file = resolve_data_path(DB_PATH)
    conn = sqlite3.connect(db_file)
    try:
        row = conn.execute(
            "SELECT id FROM users WHERE lower(email) = lower(?)",
            (email,),
        ).fetchone()
        if row is not None:
            return str(row[0])

        local_slug = re.sub(r"[^a-z0-9]+", "_", email.split("@", 1)[0]).strip("_")[:20] or "user"
        short_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()[:6]
        new_id = f"cust_{local_slug}_{short_hash}"
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, name, email, phone, dob, city, pincode, address, created_at)
            VALUES (?, ?, ?, '', '', '', '', '', ?)
            """,
            (new_id, full_name, email, created_at),
        )
        conn.commit()
        return new_id
    finally:
        conn.close()


# No hardcoded outside demo accounts — all logins come from accounts created in auth_accounts.
DEMO_ACCOUNTS_PUBLIC: list[dict] = []

TOKEN_TTL_SECONDS = 8 * 60 * 60  # 8 hours


def count_registered_accounts() -> int:
    conn = _connect_governance_db()
    try:
        row = conn.execute("SELECT COUNT(*) FROM auth_accounts").fetchone()
        return int(row[0]) if row else 0
    finally:
        conn.close()


def register_account(
    username: str,
    password: str,
    display_name: str,
    role: str,
    subject_id: str | None = None,
) -> AuthenticatedUser:
    clean_email = username.strip().lower()
    clean_display = display_name.strip()
    clean_role = role.strip().lower()
    clean_subject = (subject_id or "").strip() or None

    if len(clean_display) < 2:
        raise ValueError("Full name must be at least 2 characters long.")
    if len(clean_display) > 80:
        raise ValueError("Full name must not exceed 80 characters.")
    if len(clean_email) > 120 or not EMAIL_PATTERN.match(clean_email):
        raise ValueError("Enter a valid email address (e.g. name@example.com).")
    _validate_password_strength(password)
    if clean_role not in VALID_ROLES:
        raise ValueError(f"Role must be one of: {', '.join(sorted(VALID_ROLES))}.")

    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect_governance_db()
    try:
        existing = conn.execute(
            "SELECT 1 FROM auth_accounts WHERE lower(username) = lower(?)",
            (clean_email,),
        ).fetchone()
        if existing is not None:
            raise FileExistsError(f"An account with email '{clean_email}' already exists.")

        if clean_role == "customer":
            if clean_subject:
                db_file = resolve_data_path(DB_PATH)
                db_conn = sqlite3.connect(db_file)
                try:
                    found = db_conn.execute("SELECT 1 FROM users WHERE id = ?", (clean_subject,)).fetchone()
                finally:
                    db_conn.close()
                if found is None:
                    raise ValueError(f"Subject ID '{clean_subject}' was not found in the dataset (shop.db).")
                user_id = clean_subject
            else:
                clean_subject = _resolve_or_create_customer_subject(clean_email, clean_display, created_at)
                user_id = clean_subject
        else:
            clean_subject = None
            local_slug = re.sub(r"[^a-z0-9]+", "_", clean_email.split("@", 1)[0]).strip("_")[:24] or "user"
            short_hash = hashlib.sha256(clean_email.encode("utf-8")).hexdigest()[:6]
            user_id = f"staff_{local_slug}_{short_hash}"

        conn.execute(
            """
            INSERT INTO auth_accounts (username, user_id, display_name, role, subject_id, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                clean_email,
                user_id,
                clean_display,
                clean_role,
                clean_subject,
                _hash_password(password),
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return AuthenticatedUser(
        user_id=user_id,
        username=clean_email,
        display_name=clean_display,
        role=clean_role,
        subject_id=clean_subject,
        session_id="",
    )


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def authenticate_user(username: str, password: str) -> AuthenticatedUser | None:
    clean_username = username.strip()
    if not clean_username or not password:
        return None
    conn = _connect_governance_db()
    try:
        row = conn.execute(
            """
            SELECT username, user_id, display_name, role, subject_id, password_hash
            FROM auth_accounts
            WHERE lower(username) = lower(?)
            """,
            (clean_username,),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    if not _verify_password(password, row["password_hash"]):
        return None
    return AuthenticatedUser(
        user_id=str(row["user_id"]),
        username=str(row["username"]),
        display_name=str(row["display_name"]),
        role=str(row["role"]),
        subject_id=row["subject_id"],
        session_id=f"sess_{secrets.token_hex(8)}",
    )


def create_access_token(user: AuthenticatedUser) -> str:
    now = int(time.time())
    payload = {
        "sub": user.user_id,
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "subject_id": user.subject_id,
        "sid": user.session_id or f"sess_{secrets.token_hex(8)}",
        "iat": now,
        "exp": now + TOKEN_TTL_SECONDS,
    }
    header_b64 = _b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(get_auth_secret_key().encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64encode(signature)}"


def decode_access_token(token: str) -> AuthenticatedUser | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(get_auth_secret_key().encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(_b64encode(expected_sig), sig_b64):
        return None
    try:
        payload = json.loads(_b64decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return AuthenticatedUser(
        user_id=str(payload["sub"]),
        username=str(payload["username"]),
        display_name=str(payload.get("display_name", payload["username"])),
        role=str(payload["role"]),
        subject_id=payload.get("subject_id"),
        session_id=str(payload.get("sid", "")),
    )


def _extract_bearer(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        return token or None
    return None


def get_optional_user(request: Request) -> AuthenticatedUser | None:
    token = _extract_bearer(request)
    if not token:
        return None
    return decode_access_token(token)


def get_current_user(request: Request) -> AuthenticatedUser:
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = decode_access_token(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this action. Required: {sorted(allowed)}.",
            )
        return user

    return _checker


def can_access_subject(user: AuthenticatedUser, target_subject_id: str) -> bool:
    """ABAC check: customers may only access their own subject_id; staff may access subjects."""
    if user.role in {"admin", "operator", "responder"}:
        return True
    return user.role == "customer" and user.subject_id == target_subject_id


def ensure_subject_access(user: AuthenticatedUser, target_subject_id: str) -> None:
    if not can_access_subject(user, target_subject_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are only permitted to access your own privacy records.",
        )


def allowed_roles_label(roles: Iterable[str]) -> str:
    return ", ".join(sorted(roles))

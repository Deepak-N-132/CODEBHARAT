
"""Shared data location configuration for CodeBharat."""

import os
import secrets
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Defaults to the disposable test dataset.
# A different approved data directory can be supplied through an environment variable.
DATA_ROOT = Path(
    os.environ.get("CODEBHARAT_DATA_ROOT", PROJECT_ROOT / "test_seed_app")
).resolve()

DB_PATH = DATA_ROOT / "shop.db"
DATA_PATH = DATA_ROOT / "data"
LOG_PATH = DATA_ROOT / "logs"
REQUEST_DB_PATH = DATA_ROOT / ".erasure_requests.sqlite3"
GOVERNANCE_DB_PATH = DATA_ROOT / ".governance.sqlite3"

# Integration settings (non-conflicting ports by default: backend=8000, seed_app=8001, frontend=5173)
SEED_APP_BASE_URL = os.environ.get("SEED_APP_BASE_URL", "http://127.0.0.1:8001").rstrip("/")
ALLOWED_CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "CODEBHARAT_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if origin.strip()
]
MAX_REQUEST_BODY_BYTES = int(os.environ.get("CODEBHARAT_MAX_BODY_BYTES", str(2 * 1024 * 1024)))
RATE_LIMIT_PER_MINUTE = int(os.environ.get("CODEBHARAT_RATE_LIMIT_PER_MINUTE", "240"))

# Safety guard: destructive operations must never target the original seed app.
ORIGINAL_SEED_APP = (PROJECT_ROOT / "seed_app").resolve()


def load_or_create_secret(env_var: str, filename: str) -> str:
    """Load a secret from env or persist a locally generated key outside source control."""
    env_val = os.environ.get(env_var)
    if env_val:
        return env_val
    secret_file = DATA_ROOT / filename
    try:
        DATA_ROOT.mkdir(parents=True, exist_ok=True)
        if secret_file.is_file():
            existing = secret_file.read_text(encoding="utf-8").strip()
            if existing:
                return existing
        generated = secrets.token_hex(32)
        secret_file.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return secrets.token_hex(32)


def get_audit_hmac_key() -> bytes:
    """Return the HMAC key used for tamper-evident audit hash chaining."""
    return load_or_create_secret("CODEBHARAT_AUDIT_HMAC_KEY", ".audit_hmac_key").encode("utf-8")


def get_auth_secret_key() -> str:
    """Return the signing key used for bearer auth tokens."""
    return load_or_create_secret("CODEBHARAT_AUTH_SECRET", ".auth_secret_key")


# Set DEMO_MODE=true by default on disposable test_seed_app only.
DEMO_MODE = os.environ.get("CODEBHARAT_DEMO_MODE", "true").lower() in {"1", "true", "yes"}

def _is_within(path: Path, parent: Path) -> bool:
    """Return whether path is equal to or nested under parent."""
    try:
        return os.path.commonpath((str(path), str(parent))) == str(parent)
    except ValueError:
        return False


if _is_within(DATA_ROOT, ORIGINAL_SEED_APP) or _is_within(
    ORIGINAL_SEED_APP, DATA_ROOT
):
    raise RuntimeError(
        "Safety check failed: the configured data root must not include or "
        "be inside the original seed_app."
    )


def resolve_data_path(path: Path) -> Path:
    """Resolve a data path and reject traversal or symlink escapes."""
    resolved = path.resolve()
    if not _is_within(resolved, DATA_ROOT):
        raise ValueError("Storage path is outside the configured data root.")
    if _is_within(resolved, ORIGINAL_SEED_APP):
        raise ValueError("Storage path cannot target the original seed_app.")
    return resolved

import hashlib
import hmac
import json
import secrets
from typing import Dict, Optional

from .config import ROOT

ADMIN_FILE = ROOT / "data" / "admin.json"
ADMIN_FILE.parent.mkdir(parents=True, exist_ok=True)

# In-memory sessions: token -> username. Cleared on server restart (re-login required).
_SESSIONS: Dict[str, str] = {}

_ITERATIONS = 200_000
COOKIE_NAME = "searchbot_session"


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _ITERATIONS)


def is_setup() -> bool:
    return ADMIN_FILE.exists()


def create_admin(username: str, password: str) -> None:
    username = (username or "").strip()
    if not username or not password:
        raise ValueError("Username and password are required.")
    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters.")
    salt = secrets.token_bytes(16)
    digest = _hash(password, salt)
    ADMIN_FILE.write_text(json.dumps({
        "username": username,
        "salt": salt.hex(),
        "hash": digest.hex(),
        "iterations": _ITERATIONS,
    }))


def verify(username: str, password: str) -> bool:
    if not is_setup():
        return False
    try:
        data = json.loads(ADMIN_FILE.read_text())
    except Exception:
        return False
    if data.get("username") != (username or "").strip():
        return False
    salt = bytes.fromhex(data["salt"])
    expected = bytes.fromhex(data["hash"])
    return hmac.compare_digest(_hash(password, salt), expected)


def create_session(username: str) -> str:
    token = secrets.token_urlsafe(32)
    _SESSIONS[token] = username
    return token


def get_session(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    return _SESSIONS.get(token)


def delete_session(token: Optional[str]) -> None:
    if token:
        _SESSIONS.pop(token, None)

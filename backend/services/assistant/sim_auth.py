"""Phone-number sign-in for the simulated exchange.  TEST MODE ONLY.

* No SMS is sent.  The project has no SMS provider account, so the one-time code is returned in the
  API answer and shown on the screen, and the page says so.  Anyone who types a number can sign in
  as that number: this proves nothing about who owns the phone.  It only gives a demo user the same
  wallet on every browser and device.
* The full phone number is never stored or logged.  The account id is HMAC-SHA256(pepper, +84...)
  cut to 16 hex; the database keeps only that id and a masked number (0912***678) for display.
  A plain SHA-256 of a phone number could be reversed by trying every number, hence the pepper:
  ``SIM_AUTH_PEPPER`` from the environment, or a random value made once and kept in the database.
* Sessions: a random token kept by the browser (header ``X-Sim-Session``); the server keeps only
  its SHA-256.  The account id is the exchange wallet id (sim_exchange.py).
* Phone wallet (``phone_wallet``): the exchange pages no longer sign in.  A number typed on the
  wallet box or the order page opens that number's wallet directly (same account id, no code).
* Limits chosen for this demo (not taken from any standard): code valid 300 s, 5 wrong tries,
  a new code for the same number after 60 s, session valid 7 days.

Pending codes live in this process's memory (one uvicorn process, like sim_exchange._LOCK); a
restart drops them and the user asks for a new one.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from store import Store, now_iso

MODE = "test"
CODE_TTL_S = 300
MAX_TRIES = 5
RESEND_AFTER_S = 60
SESSION_DAYS = 7
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
# Vietnamese mobile numbers: 0 or +84/84, then 3/5/7/8/9 and 8 more digits (format check only)
_PHONE_RE = re.compile(r"^(?:\+?84|0)([35789]\d{8})$")

_pending: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


class AuthError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, **extra: Any):
        super().__init__(message)
        self.code, self.message, self.status, self.extra = code, message, status, extra


def normalize_phone(raw: Any) -> str:
    digits = re.sub(r"[\s.\-()]", "", str(raw or ""))
    m = _PHONE_RE.match(digits)
    if not m:
        raise AuthError("invalid_phone", "Enter a Vietnamese mobile number, e.g. 0912 345 678")
    return "+84" + m.group(1)


def mask(phone: str) -> str:
    local = "0" + phone[3:]
    return f"{local[:4]}***{local[-3:]}"


def _pepper(store: Store) -> str:
    env = os.environ.get("SIM_AUTH_PEPPER")
    if env:
        return env
    return store.sim_secret("sim_auth_pepper", lambda: secrets.token_hex(32))


def account_id(store: Store, phone: str) -> str:
    return hmac.new(_pepper(store).encode(), phone.encode(), hashlib.sha256).hexdigest()[:16]


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def request_code(store: Store, raw_phone: Any, clock: Callable[[], float] = time.time) -> dict[str, Any]:
    phone = normalize_phone(raw_phone)
    key = account_id(store, phone)          # pending codes are keyed by the id, not the number
    now = clock()
    with _lock:
        old = _pending.get(key)
        if old and now - old["sent_at"] < RESEND_AFTER_S:
            wait = int(RESEND_AFTER_S - (now - old["sent_at"])) + 1
            raise AuthError("too_soon", f"Wait {wait} s before asking for a new code", 429, retry_after_s=wait)
        code = f"{secrets.randbelow(1_000_000):06d}"
        _pending[key] = {"code_hash": _digest(code), "sent_at": now, "expires": now + CODE_TTL_S, "tries": 0}
    return {"mode": MODE, "delivery": "shown_on_screen", "test_code": code, "phone_masked": mask(phone),
            "expires_in_s": CODE_TTL_S, "resend_after_s": RESEND_AFTER_S,
            "note": "Test mode: no SMS is sent and the code is shown on the screen."}


def verify_code(store: Store, raw_phone: Any, code: Any, clock: Callable[[], float] = time.time) -> dict[str, Any]:
    phone = normalize_phone(raw_phone)
    key = account_id(store, phone)
    now = clock()
    with _lock:
        p = _pending.get(key)
        if p is None or now > p["expires"]:
            _pending.pop(key, None)
            raise AuthError("code_expired", "No valid code for this number: ask for a new one", 400)
        if not hmac.compare_digest(p["code_hash"], _digest(str(code or "").strip())):
            p["tries"] += 1
            left = MAX_TRIES - p["tries"]
            if left <= 0:
                _pending.pop(key, None)
                raise AuthError("too_many_tries", "Too many wrong codes: ask for a new one", 429)
            raise AuthError("wrong_code", "Wrong code", 400, tries_left=left)
        _pending.pop(key, None)
    store.sim_save_account({"id": key, "phone_masked": mask(phone), "created_at": now_iso()})
    token = secrets.token_urlsafe(32)
    expires = datetime.fromtimestamp(now, timezone.utc) + timedelta(days=SESSION_DAYS)
    store.sim_save_session({"token_hash": _digest(token), "account_id": key, "created_at": now_iso(),
                            "expires_at": expires.isoformat(timespec="seconds")})
    return {"session": token, "account": {"id": key, "phone_masked": mask(phone)},
            "expires_at": expires.isoformat(timespec="seconds"), "mode": MODE}


def account_for(store: Store, token: str | None) -> dict[str, Any] | None:
    """The signed-in account for a session token, or None (no token, bad token, expired)."""
    if not token or not SESSION_RE.match(token):
        return None
    s = store.sim_get_session(_digest(token))
    if s is None or datetime.fromisoformat(s["expires_at"]) < datetime.now(timezone.utc):
        return None
    acct = store.sim_get_account(s["account_id"])
    return {"id": s["account_id"], "phone_masked": (acct or {}).get("phone_masked"), "expires_at": s["expires_at"]}


def phone_wallet(store: Store, raw_phone: Any) -> tuple[str, str]:
    """TEST MODE phone wallet: the wallet of a number is its account id, with no code asked.
    Anyone who types a number sees (and can use) that number's simulated units; the units are
    simulated and carry no money, and the page says so.  Returns (wallet id, masked number);
    the account row (id + masked number only) is kept so the masked number can be shown later."""
    phone = normalize_phone(raw_phone)
    key = account_id(store, phone)
    if store.sim_get_account(key) is None:
        store.sim_save_account({"id": key, "phone_masked": mask(phone), "created_at": now_iso()})
    return key, mask(phone)


def sign_out(store: Store, token: str | None) -> None:
    if token and SESSION_RE.match(token):
        store.sim_delete_session(_digest(token))

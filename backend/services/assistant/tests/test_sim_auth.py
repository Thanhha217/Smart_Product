"""Test-mode phone sign-in: code shown on screen, phone never stored, account = exchange wallet."""
import pytest

import orders
import sim_auth as a
import sim_exchange as x
from store import MemoryStore

CARD = {"name": "Laptop", "price_vnd": 1000, "co2e_kg": 40.0, "category": "laptop", "co2e_source": "manufacturer"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    a._pending.clear()
    monkeypatch.delenv("SIM_AUTH_PEPPER", raising=False)
    yield
    a._pending.clear()


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def _sign_in(s, phone="0912 345 678", clock=None):
    clock = clock or Clock()
    code = a.request_code(s, phone, clock)["test_code"]
    return a.verify_code(s, phone, code, clock)


@pytest.mark.parametrize("raw", ["0912345678", "+84912345678", "84 912 345 678", "091.234.5678", "(091) 234-5678"])
def test_vietnamese_mobile_formats_give_one_number(raw):
    assert a.normalize_phone(raw) == "+84912345678"


@pytest.mark.parametrize("raw", ["", "012345678", "0212345678", "09123456789", "abc", "+1 650 555 0100", None])
def test_other_input_is_refused(raw):
    with pytest.raises(a.AuthError) as e:
        a.normalize_phone(raw)
    assert e.value.code == "invalid_phone"


def test_code_is_shown_not_sent_and_phone_is_never_stored():
    s = MemoryStore()
    r = a.request_code(s, "0912345678", Clock())
    assert r["mode"] == "test" and r["delivery"] == "shown_on_screen" and len(r["test_code"]) == 6
    assert r["phone_masked"] == "0912***678"
    out = a.verify_code(s, "0912345678", r["test_code"], Clock())
    assert out["account"] == {"id": a.account_id(s, "+84912345678"), "phone_masked": "0912***678"}
    dump = str(s.__dict__) + str(a._pending)
    assert "912345678" not in dump and out["session"] not in dump       # token kept only as its hash


def test_same_number_same_account_other_number_other_account():
    s = MemoryStore()
    one = _sign_in(s, "0912345678")["account"]["id"]
    assert _sign_in(s, "+84 912 345 678")["account"]["id"] == one
    assert _sign_in(s, "0987654321")["account"]["id"] != one


def test_account_id_needs_the_pepper():
    s1, s2 = MemoryStore(), MemoryStore()     # each store makes its own random pepper
    assert a.account_id(s1, "+84912345678") != a.account_id(s2, "+84912345678")


def test_pepper_from_environment_wins(monkeypatch):
    monkeypatch.setenv("SIM_AUTH_PEPPER", "p" * 32)
    assert a.account_id(MemoryStore(), "+84912345678") == a.account_id(MemoryStore(), "+84912345678")


def test_wrong_code_tries_then_locked():
    s, clock = MemoryStore(), Clock()
    code = a.request_code(s, "0912345678", clock)["test_code"]
    bad = "000000" if code != "000000" else "111111"
    for left in range(a.MAX_TRIES - 1, 0, -1):
        with pytest.raises(a.AuthError) as e:
            a.verify_code(s, "0912345678", bad, clock)
        assert e.value.code == "wrong_code" and e.value.extra["tries_left"] == left
    with pytest.raises(a.AuthError) as e:
        a.verify_code(s, "0912345678", bad, clock)
    assert e.value.code == "too_many_tries"
    with pytest.raises(a.AuthError) as e:               # the right code no longer works either
        a.verify_code(s, "0912345678", code, clock)
    assert e.value.code == "code_expired"


def test_code_expires_and_is_single_use():
    s, clock = MemoryStore(), Clock()
    code = a.request_code(s, "0912345678", clock)["test_code"]
    clock.t += a.CODE_TTL_S + 1
    with pytest.raises(a.AuthError) as e:
        a.verify_code(s, "0912345678", code, clock)
    assert e.value.code == "code_expired"
    clock.t += a.RESEND_AFTER_S
    code = a.request_code(s, "0912345678", clock)["test_code"]
    a.verify_code(s, "0912345678", code, clock)
    with pytest.raises(a.AuthError):
        a.verify_code(s, "0912345678", code, clock)


def test_new_code_only_after_the_wait():
    s, clock = MemoryStore(), Clock()
    a.request_code(s, "0912345678", clock)
    clock.t += 10
    with pytest.raises(a.AuthError) as e:
        a.request_code(s, "0912345678", clock)
    assert e.value.code == "too_soon" and e.value.status == 429 and e.value.extra["retry_after_s"] == 51
    clock.t += 50
    assert a.request_code(s, "0912345678", clock)["test_code"]


def test_session_lookup_expiry_and_sign_out():
    s = MemoryStore()
    out = _sign_in(s)
    assert a.account_for(s, out["session"])["phone_masked"] == "0912***678"
    assert a.account_for(s, None) is None and a.account_for(s, "short") is None
    assert a.account_for(s, "x" * 43) is None
    a.sign_out(s, out["session"])
    assert a.account_for(s, out["session"]) is None
    old = _sign_in(MemoryStore(), clock=Clock())            # a session made in 2027 has not expired yet
    s2 = MemoryStore()
    sess = _sign_in(s2)
    th = a._digest(sess["session"])
    s2._sessions[th]["expires_at"] = "2020-01-01T00:00:00+00:00"
    assert a.account_for(s2, sess["session"]) is None and old["session"]


def test_signed_in_account_is_the_wallet_on_every_device():
    s = MemoryStore()
    acct = x.WalletId(_sign_in(s)["account"]["id"])
    o = orders.create_order(s, [{"product_id": "1", "quantity": 1}], "user", lambda pid: dict(CARD),
                            lambda c: None, with_carbon_offset=True)
    orders.confirm_order(s, o["id"], "web-ui", acct)
    assert s.registry_entries()[-1]["to"] == str(acct)
    assert x.wallet(s, x.WalletId(str(acct)))["balance_kg"] == 40.0
    x.place_order(s, acct, "sell", 10, 500)
    assert x.wallet(s, acct)["reserved_kg"] == 10.0
    assert x.wallet(s, "browser-secret-1")["balance_kg"] == 0   # an anonymous wallet is a different one


def test_sql_store_keeps_accounts_sessions_and_one_pepper(tmp_path):
    from store import SqlStore
    s = SqlStore(f"sqlite:///{tmp_path / 'auth.db'}")
    assert s.sim_secret("p", lambda: "first") == "first" and s.sim_secret("p", lambda: "second") == "first"
    out = _sign_in(s)
    again = SqlStore(f"sqlite:///{tmp_path / 'auth.db'}")        # a restart keeps the sign-in
    assert a.account_for(again, out["session"]) == {**out["account"], "expires_at": out["expires_at"]}
    a.sign_out(again, out["session"])
    assert a.account_for(s, out["session"]) is None


def test_phone_wallet_is_the_signed_in_account_and_keeps_only_the_masked_number():
    s = MemoryStore()
    signed = _sign_in(s, "0912 345 678")
    wid, masked = a.phone_wallet(s, "+84 912 345 678")
    assert wid == signed["account"]["id"] and masked == "0912***678"
    other, _ = a.phone_wallet(s, "0987654321")
    assert other != wid and "987654321" not in str(s.sim_get_account(other))


def test_phone_wallet_refuses_a_number_that_is_not_a_vietnamese_mobile():
    with pytest.raises(a.AuthError) as err:
        a.phone_wallet(MemoryStore(), "12345")
    assert err.value.code == "invalid_phone"

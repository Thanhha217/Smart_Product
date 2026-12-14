"""Persistence for AI pages (B1), test orders (B3) and the simulated carbon registry.

Postgres (tables assistant_page, test_order, test_order_item, test_order_event, carbon_registry_sim)
when POSTGRES_URL is set, otherwise an in-memory store (tests, quick demos).
Only technical data is kept: the question, the page JSON, timings, order lines.
No payment data.  Test sign-in (sim_auth.py) keeps a keyed hash of the phone number and a masked
number (0912***678), never the number itself.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Protocol



def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store(Protocol):
    def save_page(self, page: dict[str, Any]) -> None: ...
    def get_page(self, page_id: str) -> dict[str, Any] | None: ...
    def save_order(self, order: dict[str, Any]) -> None: ...
    def get_order(self, order_id: str) -> dict[str, Any] | None: ...
    def append_registry(self, build: Callable[[dict | None], dict]) -> dict[str, Any]: ...
    def registry_entries(self) -> list[dict[str, Any]]: ...
    def save_exchange_order(self, order: dict[str, Any]) -> None: ...
    def exchange_orders(self) -> list[dict[str, Any]]: ...
    def sim_secret(self, name: str, make: Callable[[], str]) -> str: ...
    def sim_save_account(self, account: dict[str, Any]) -> None: ...
    def sim_get_account(self, account_id: str) -> dict[str, Any] | None: ...
    def sim_save_session(self, session: dict[str, Any]) -> None: ...
    def sim_get_session(self, token_hash: str) -> dict[str, Any] | None: ...
    def sim_delete_session(self, token_hash: str) -> None: ...


class MemoryStore:
    def __init__(self) -> None:
        self._pages: dict[str, dict] = {}
        self._orders: dict[str, dict] = {}
        self._registry: list[dict] = []
        self._xorders: dict[str, dict] = {}
        self._secrets: dict[str, str] = {}
        self._accounts: dict[str, dict] = {}
        self._sessions: dict[str, dict] = {}
        self._lock = threading.Lock()

    def save_page(self, page):
        with self._lock:
            self._pages[page["id"]] = json.loads(json.dumps(page))

    def get_page(self, page_id):
        page = self._pages.get(page_id)
        return json.loads(json.dumps(page)) if page else None

    def save_order(self, order):
        with self._lock:
            self._orders[order["id"]] = json.loads(json.dumps(order))

    def get_order(self, order_id):
        order = self._orders.get(order_id)
        return json.loads(json.dumps(order)) if order else None

    def append_registry(self, build):
        """build(head or None) -> new entry; read-head-and-append under one lock."""
        with self._lock:
            entry = build(json.loads(json.dumps(self._registry[-1])) if self._registry else None)
            self._registry.append(json.loads(json.dumps(entry)))
            return entry

    def registry_entries(self):
        return json.loads(json.dumps(self._registry))

    def save_exchange_order(self, order):
        with self._lock:
            self._xorders[order["id"]] = json.loads(json.dumps(order))

    def exchange_orders(self):
        return [json.loads(json.dumps(o)) for o in self._xorders.values()]

    def sim_secret(self, name, make):
        with self._lock:
            return self._secrets.setdefault(name, make())

    def sim_save_account(self, account):
        with self._lock:
            self._accounts.setdefault(account["id"], dict(account))

    def sim_get_account(self, account_id):
        a = self._accounts.get(account_id)
        return dict(a) if a else None

    def sim_save_session(self, session):
        with self._lock:
            self._sessions[session["token_hash"]] = dict(session)

    def sim_get_session(self, token_hash):
        s = self._sessions.get(token_hash)
        return dict(s) if s else None

    def sim_delete_session(self, token_hash):
        with self._lock:
            self._sessions.pop(token_hash, None)


def _tables():
    """SQLAlchemy is imported only when Postgres is used."""
    from sqlalchemy import Column, DateTime, Float, Integer, MetaData, String, Table, Text

    _meta = MetaData()
    assistant_page = Table(
        "assistant_page", _meta,
        Column("id", String(36), primary_key=True),
        Column("created_at", DateTime(timezone=True)),
        Column("query", Text), Column("lang", String(8)), Column("parent_id", String(36)),
        Column("page_spec", Text), Column("product_ids", Text), Column("model", String(64)),
        Column("latency_ms", Integer), Column("number_check_failures", Integer),
    )
    test_order = Table(
        "test_order", _meta,
        Column("id", String(36), primary_key=True),
        Column("created_at", DateTime(timezone=True)), Column("status", String(32)), Column("mode", String(8)),
        Column("total_vnd", Float), Column("total_co2e_kg", Float), Column("baseline_co2e_kg", Float),
        Column("saved_co2e_kg", Float), Column("created_by", String(16)),
        Column("confirmed_at", DateTime(timezone=True)), Column("payload", Text),
    )
    test_order_item = Table(
        "test_order_item", _meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("order_id", String(36), index=True), Column("product_id", String(32)), Column("quantity", Integer),
        Column("unit_price_vnd", Float), Column("co2e_kg", Float),
    )
    test_order_event = Table(
        "test_order_event", _meta,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("order_id", String(36), index=True), Column("at", DateTime(timezone=True)),
        Column("actor", String(16)), Column("action", String(32)), Column("detail", Text),
    )
    carbon_registry_sim = Table(
        "carbon_registry_sim", _meta,
        Column("seq", Integer, primary_key=True, autoincrement=False),
        Column("serial", String(32), unique=True), Column("order_id", String(36), unique=True),
        Column("retired_at", DateTime(timezone=True)), Column("co2e_kg", Float),
        # unique: two writers reading the same head cannot both append after it
        Column("prev_hash", String(64), unique=True), Column("hash", String(64), unique=True),
        Column("payload", Text),
    )
    sim_exchange_order = Table(
        "sim_exchange_order", _meta,
        Column("id", String(36), primary_key=True), Column("trader", String(64), index=True),
        Column("side", String(4)), Column("status", String(16), index=True),
        Column("created_at", DateTime(timezone=True)), Column("payload", Text),
    )
    sim_secret = Table("sim_secret", _meta, Column("name", String(64), primary_key=True), Column("value", Text))
    sim_account = Table(
        "sim_account", _meta,
        Column("id", String(16), primary_key=True), Column("phone_masked", String(16)),
        Column("created_at", DateTime(timezone=True)),
    )
    sim_session = Table(
        "sim_session", _meta,
        Column("token_hash", String(64), primary_key=True), Column("account_id", String(16), index=True),
        Column("created_at", DateTime(timezone=True)), Column("expires_at", DateTime(timezone=True)),
    )
    return (_meta, assistant_page, test_order, test_order_item, test_order_event, carbon_registry_sim,
            sim_exchange_order, sim_secret, sim_account, sim_session)


def _dt(value: str | None):
    return datetime.fromisoformat(value) if value else None


class SqlStore:
    def __init__(self, url: str) -> None:
        from sqlalchemy import create_engine

        (meta, self.page_t, self.order_t, self.item_t, self.event_t, self.registry_t, self.xorder_t,
         self.secret_t, self.account_t, self.session_t) = _tables()
        if url.startswith("postgresql://"):   # SQLAlchemy 2.1 would pick psycopg 3; the image ships psycopg2
            url = "postgresql+psycopg2://" + url[len("postgresql://"):]
        self.engine = create_engine(url, pool_pre_ping=True)
        meta.create_all(self.engine)

    def save_page(self, page):
        from sqlalchemy import insert

        assistant_page = self.page_t
        meta = page.get("meta", {})
        with self.engine.begin() as conn:
            conn.execute(insert(assistant_page).values(
                id=page["id"], created_at=_dt(page["created_at"]), query=page["query"], lang=page["lang"],
                parent_id=page.get("parent_id"), page_spec=json.dumps(page, ensure_ascii=False),
                product_ids=json.dumps(list(page.get("products", {}))), model=meta.get("model"),
                latency_ms=meta.get("latency_ms"), number_check_failures=meta.get("number_check_failures"),
            ))

    def get_page(self, page_id):
        from sqlalchemy import select

        assistant_page = self.page_t
        with self.engine.connect() as conn:
            row = conn.execute(select(assistant_page.c.page_spec).where(assistant_page.c.id == page_id)).first()
        return json.loads(row[0]) if row else None

    def save_order(self, order):
        from sqlalchemy import insert, select, update

        test_order, test_order_item, test_order_event = self.order_t, self.item_t, self.event_t
        payload = json.dumps(order, ensure_ascii=False)
        values = dict(status=order["status"], mode=order["mode"], total_vnd=order["total_vnd"],
                      total_co2e_kg=order["total_co2e_kg"], baseline_co2e_kg=order.get("baseline_co2e_kg"),
                      saved_co2e_kg=order.get("saved_co2e_kg"), created_by=order["created_by"],
                      confirmed_at=_dt(order.get("confirmed_at")), payload=payload)
        with self.engine.begin() as conn:
            exists = conn.execute(select(test_order.c.id).where(test_order.c.id == order["id"])).first()
            if exists:
                conn.execute(update(test_order).where(test_order.c.id == order["id"]).values(**values))
                known = conn.execute(select(test_order_event.c.id).where(test_order_event.c.order_id == order["id"])).all()
                new_events = order["events"][len(known):]
            else:
                conn.execute(insert(test_order).values(id=order["id"], created_at=_dt(order["created_at"]), **values))
                for item in order["items"]:
                    conn.execute(insert(test_order_item).values(
                        order_id=order["id"], product_id=item["product_id"], quantity=item["quantity"],
                        unit_price_vnd=item["unit_price_vnd"], co2e_kg=item["co2e_kg"]))
                new_events = order["events"]
            for e in new_events:
                conn.execute(insert(test_order_event).values(order_id=order["id"], at=_dt(e["at"]), actor=e["actor"],
                                                             action=e["action"], detail=e.get("detail")))

    def get_order(self, order_id):
        from sqlalchemy import select

        test_order = self.order_t
        with self.engine.connect() as conn:
            row = conn.execute(select(test_order.c.payload).where(test_order.c.id == order_id)).first()
        return json.loads(row[0]) if row else None


    def append_registry(self, build):
        from sqlalchemy import insert, select, text
        from sqlalchemy.exc import IntegrityError

        reg = self.registry_t
        for _ in range(3):   # a concurrent append took the head: read it again
            try:
                with self.engine.begin() as conn:
                    if conn.dialect.name == "postgresql":
                        # appends wait for each other (lock released at commit); the unique
                        # prev_hash stays as the last guard
                        conn.execute(text("SELECT pg_advisory_xact_lock(72310001)"))
                    row = conn.execute(select(reg.c.payload).order_by(reg.c.seq.desc()).limit(1)).first()
                    entry = build(json.loads(row[0]) if row else None)
                    conn.execute(insert(reg).values(
                        seq=entry["seq"], serial=entry["serial"], order_id=entry.get("order_id"),
                        retired_at=_dt(entry.get("retired_at") or entry.get("at")), co2e_kg=entry["co2e_kg"], prev_hash=entry["prev_hash"],
                        hash=entry["hash"], payload=json.dumps(entry, ensure_ascii=False)))
                    return entry
            except IntegrityError:
                continue
        raise RuntimeError("carbon registry busy")

    def registry_entries(self):
        from sqlalchemy import select

        with self.engine.connect() as conn:
            rows = conn.execute(select(self.registry_t.c.payload).order_by(self.registry_t.c.seq)).all()
        return [json.loads(r[0]) for r in rows]

    def save_exchange_order(self, order):
        from sqlalchemy import insert, select, update

        t = self.xorder_t
        values = dict(trader=order["trader"], side=order["side"], status=order["status"],
                      payload=json.dumps(order, ensure_ascii=False))
        with self.engine.begin() as conn:
            if conn.execute(select(t.c.id).where(t.c.id == order["id"])).first():
                conn.execute(update(t).where(t.c.id == order["id"]).values(**values))
            else:
                conn.execute(insert(t).values(id=order["id"], created_at=_dt(order["created_at"]), **values))

    def exchange_orders(self):
        from sqlalchemy import select

        with self.engine.connect() as conn:
            rows = conn.execute(select(self.xorder_t.c.payload).order_by(self.xorder_t.c.created_at)).all()
        return [json.loads(r[0]) for r in rows]

    def sim_secret(self, name, make):
        from sqlalchemy import insert, select
        from sqlalchemy.exc import IntegrityError

        t = self.secret_t
        for _ in range(2):   # two processes making it at once: the second reads the first one's value
            with self.engine.connect() as conn:
                row = conn.execute(select(t.c.value).where(t.c.name == name)).first()
            if row:
                return row[0]
            try:
                with self.engine.begin() as conn:
                    conn.execute(insert(t).values(name=name, value=make()))
            except IntegrityError:
                continue
        with self.engine.connect() as conn:
            return conn.execute(select(t.c.value).where(t.c.name == name)).scalar_one()

    def sim_save_account(self, account):
        from sqlalchemy import insert, select

        t = self.account_t
        with self.engine.begin() as conn:
            if not conn.execute(select(t.c.id).where(t.c.id == account["id"])).first():
                conn.execute(insert(t).values(id=account["id"], phone_masked=account["phone_masked"],
                                              created_at=_dt(account["created_at"])))

    def sim_get_account(self, account_id):
        from sqlalchemy import select

        t = self.account_t
        with self.engine.connect() as conn:
            row = conn.execute(select(t.c.id, t.c.phone_masked).where(t.c.id == account_id)).first()
        return {"id": row[0], "phone_masked": row[1]} if row else None

    def sim_save_session(self, session):
        from sqlalchemy import insert

        with self.engine.begin() as conn:
            conn.execute(insert(self.session_t).values(
                token_hash=session["token_hash"], account_id=session["account_id"],
                created_at=_dt(session["created_at"]), expires_at=_dt(session["expires_at"])))

    def sim_get_session(self, token_hash):
        from sqlalchemy import select

        t = self.session_t
        with self.engine.connect() as conn:
            row = conn.execute(select(t.c.account_id, t.c.expires_at).where(t.c.token_hash == token_hash)).first()
        if not row:
            return None
        exp = row[1] if row[1].tzinfo else row[1].replace(tzinfo=timezone.utc)
        return {"token_hash": token_hash, "account_id": row[0], "expires_at": exp.isoformat(timespec="seconds")}

    def sim_delete_session(self, token_hash):
        from sqlalchemy import delete

        with self.engine.begin() as conn:
            conn.execute(delete(self.session_t).where(self.session_t.c.token_hash == token_hash))


def make_store() -> Store:
    url = os.environ.get("POSTGRES_URL")
    if url:
        try:
            return SqlStore(url)
        except Exception as error:  # the demo must still run without the database
            print(f"assistant: database unavailable ({error.__class__.__name__}), using memory store", flush=True)
    return MemoryStore()

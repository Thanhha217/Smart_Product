"""db-search creates the unaccent extension at startup; on a fresh database it must wait for Postgres
(staging run 07/12/2026: the first attempt hit "connection refused" and /api/search returned 500)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RANKING_SYSTEM_URL", "http://ranking.test")
os.environ.setdefault("POSTGRES_URL", "sqlite://")

# other test files stub sqlmodel / green_score to test pure helpers; this one needs the real modules
for _stub in ("sqlmodel", "green_score", "search_api", "co2_queries", "db_search_functions", "main"):
    sys.modules.pop(_stub, None)
main = pytest.importorskip("main")


class _Conn:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, statement):
        self.log.append(str(statement))


class _FlakyEngine:
    """Refuses the first `failures` connections, like Postgres while it is still starting."""

    def __init__(self, failures):
        self.failures, self.log = failures, []

    def begin(self):
        if self.failures:
            self.failures -= 1
            raise ConnectionError("connection refused")
        return _Conn(self.log)


def test_unaccent_is_created_once_the_database_accepts_connections(monkeypatch):
    engine = _FlakyEngine(failures=2)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr("time.sleep", lambda s: None)
    main._enable_unaccent()
    assert engine.log == ["CREATE EXTENSION IF NOT EXISTS unaccent"]


def test_startup_gives_up_without_crashing_when_the_database_never_comes(monkeypatch):
    engine = _FlakyEngine(failures=99)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr("time.sleep", lambda s: None)
    main._enable_unaccent()                       # no exception: the search endpoint reports it later
    assert engine.log == [] and engine.failures == 89

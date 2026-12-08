"""POST /query with a photo (T17): the picture goes to the ranking service unchanged, an unreadable
picture is a 400 for the caller (not a 500), products come back in the ranker's order."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RANKING_SYSTEM_URL", "http://ranking.test")
os.environ.setdefault("POSTGRES_URL", "sqlite://")

for _stub in ("sqlmodel", "green_score", "search_api", "co2_queries", "db_search_functions", "main"):
    sys.modules.pop(_stub, None)
main = pytest.importorskip("main")
from fastapi.testclient import TestClient  # noqa: E402


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise main.requests.exceptions.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture()
def ranking(monkeypatch):
    calls = []

    def post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json})
        if json.get("image") == "bad":
            return _Resp(400, {"detail": "not a readable image"})
        return _Resp(200, {"products": [12, 11], "reasons": {}})

    monkeypatch.setattr(main.requests, "post", post)
    monkeypatch.setattr(main, "get_products_data_from_ids", lambda ids: [{"product": {"id": i}} for i in ids])
    return calls


def test_photo_reaches_the_ranker_and_order_is_kept(ranking):
    res = TestClient(main.app).post("/query?limit=5", json={"image": "aGVsbG8="})
    assert res.status_code == 200
    assert ranking[-1] == {"url": "http://ranking.test/query?limit=5", "json": {"image": "aGVsbG8="}}
    assert [p["product"]["id"] for p in res.json()["products"]] == [12, 11]


def test_unreadable_photo_is_400(ranking):
    assert TestClient(main.app).post("/query", json={"image": "bad"}).status_code == 400

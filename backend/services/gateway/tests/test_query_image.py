"""POST /query with a photo (T17): forwarded as base64, oversized body refused (413), unreadable photo -> 400."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RANKING_SYSTEM_URL", "http://ranking.test")
os.environ.setdefault("DB_SEARCH_URL", "http://db.test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise main.requests.exceptions.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture()
def posts(monkeypatch):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json})
        if json and json.get("image") == "bad":
            return _Resp(400, {"detail": "The image could not be read"})
        return _Resp(200, {"products": [{"product": {"id": 7}}]})

    monkeypatch.setattr(main.requests, "post", fake_post)
    return calls


def test_photo_is_forwarded_to_db_search(posts):
    res = TestClient(main.app).post("/query?limit=12", json={"image": "aGVsbG8="})
    assert res.status_code == 200
    assert posts[-1] == {"url": "http://db.test/query?limit=12", "json": {"image": "aGVsbG8="}}
    assert res.json()["products"]["products"][0]["product"]["id"] == 7


def test_oversized_photo_is_refused_before_forwarding(posts, monkeypatch):
    monkeypatch.setattr(main, "MAX_IMAGE_BASE64_CHARS", 10)
    res = TestClient(main.app).post("/query", json={"image": "x" * 11})
    assert res.status_code == 413
    assert posts == []


def test_unreadable_photo_is_a_client_error(posts):
    res = TestClient(main.app).post("/query", json={"image": "bad"})
    assert res.status_code == 400

"""Search cards carry the short display name from etl-worker, and the full name for older rows."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))
sys.modules.setdefault("green_score", types.SimpleNamespace(green_score=None, parse_references=None))

import pytest  # noqa: E402

import search_api  # noqa: E402
from search_api import card  # noqa: E402


@pytest.fixture(autouse=True)
def _no_score(monkeypatch):
    # green_score is stubbed above (no database driver here); a card without CO2 has no score anyway
    monkeypatch.setattr(search_api, "green_score", lambda *a, **k: None)
    monkeypatch.setattr(search_api, "parse_references", lambda *a, **k: [])

ROW = {"id": 7, "name": "Tai nghe nhét tai Samsung IA500 (Đen)", "product_url": "u", "final_price": 1.0,
       "original_price": None, "product_rating": None, "review_count": None, "co2e_kg": None, "co2e_source": None,
       "co2e_confidence": None, "co2e_category": None, "co2e_references": None, "category": "headphones",
       "platform": "p", "image_url": None}


def test_card_uses_the_stored_display_name():
    item = card({**ROW, "display_name": "Samsung IA500"})
    assert item["display_name"] == "Samsung IA500"
    assert item["name"] == ROW["name"]          # the full shop name is still there


def test_card_falls_back_to_the_full_name():
    assert card({**ROW, "display_name": None})["display_name"] == ROW["name"]
    assert card(dict(ROW))["display_name"] == ROW["name"]

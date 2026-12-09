"""Picture encoding: one result per URL in order (None for a failure), unreadable uploads -> BadImage."""
import base64
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import open_clip_functions as ocf  # noqa: E402


class _Vec:
    def __init__(self, value):
        self.value = value

    def squeeze(self):
        return self

    def tolist(self):
        return [self.value]


class _FakeModel:
    def encode_image(self, image_input):
        return _Vec(image_input)


class _Resp:
    def __init__(self, status, content):
        self.status_code, self.content = status, content


def _png(colour=(10, 20, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def fake_model(monkeypatch):
    monkeypatch.setattr(ocf, "_model", _FakeModel())
    monkeypatch.setattr(ocf, "_preprocess", lambda picture: type("T", (), {"unsqueeze": lambda self, d: picture.size})())
    monkeypatch.setattr(ocf, "_load_model", lambda: None)


def test_failed_picture_keeps_its_place(fake_model, monkeypatch):
    responses = {"a": _Resp(200, _png()), "b": _Resp(404, b""), "c": _Resp(200, b"not an image"), "d": _Resp(200, _png())}

    def get(url, timeout=None):
        if url == "e":
            raise ConnectionError("down")
        return responses[url]

    monkeypatch.setattr(ocf.requests, "get", get)
    out = ocf.encode_images_from_urls(["a", "b", "c", "e", "d"])
    assert out == [[(4, 4)], None, None, None, [(4, 4)]]


def test_base64_upload_with_data_url_prefix(fake_model):
    data = "data:image/png;base64," + base64.b64encode(_png()).decode()
    assert ocf.encode_image_from_base64(data) == [(4, 4)]


def test_unreadable_upload_is_a_bad_image(fake_model):
    with pytest.raises(ocf.BadImage):
        ocf.encode_image_from_base64(base64.b64encode(b"hello").decode())

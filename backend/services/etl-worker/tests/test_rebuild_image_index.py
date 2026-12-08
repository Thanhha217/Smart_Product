"""tools.rebuild_image_index: one vector per image row under its image id, cached downloads, a delay per
shop, robots.txt, failures listed instead of shifting other pictures. No network, no database."""
import base64

import pytest

from tools import rebuild_image_index as rb


class _Resp:
    def __init__(self, status=200, content=b"", text=""):
        self.status_code, self.content, self.text = status, content, text


def test_shop_key_groups_hosts_of_one_shop():
    assert rb.shop_key("https://cdn.tgdd.vn/a.jpg") == rb.shop_key("https://cdnv2.tgdd.vn/b.jpg") == "tgdd.vn"
    assert rb.shop_key("https://cdn2.fptshop.com.vn/x.png") == "fptshop.com.vn"
    assert rb.shop_key("https://lh3.googleusercontent.com/abc") == "googleusercontent.com"


def test_cache_name_is_stable_and_keeps_known_suffixes():
    a = rb.cache_name("https://cdn.tgdd.vn/p/1.jpg")
    assert a == rb.cache_name("https://cdn.tgdd.vn/p/1.jpg") and a.endswith(".jpg")
    assert rb.cache_name("https://lh3.googleusercontent.com/abc=w500").endswith(".img")


def test_throttle_waits_between_two_requests_to_one_shop():
    now = [100.0]
    slept = []
    throttle = rb.HostThrottle(5.0, clock=lambda: now[0], sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    throttle.wait("tgdd.vn")
    now[0] += 1.0
    throttle.wait("tgdd.vn")
    throttle.wait("fptshop.com.vn")          # another shop: no wait
    assert slept == [pytest.approx(4.0)]


def test_robots_disallow_and_missing_file():
    def get(url):
        if url == "https://a.test/robots.txt":
            return _Resp(200, text="User-agent: *\nDisallow: /private/\n")
        return _Resp(404)
    robots = rb.Robots(get)
    assert robots.allowed("https://a.test/img/1.jpg")
    assert not robots.allowed("https://a.test/private/1.jpg")
    assert robots.allowed("https://b.test/anything.jpg")      # no robots.txt: allowed


def test_fetch_uses_cache_and_saves_downloads(tmp_path):
    calls = []

    def get(url):
        calls.append(url)
        return _Resp(200, b"JPEGDATA") if not url.endswith("robots.txt") else _Resp(404)
    throttle, robots = rb.HostThrottle(0), rb.Robots(get)
    data, status = rb.fetch_bytes("https://a.test/1.jpg", tmp_path, get, throttle, robots)
    assert (data, status) == (b"JPEGDATA", "downloaded")
    data, status = rb.fetch_bytes("https://a.test/1.jpg", tmp_path, get, throttle, robots)
    assert (data, status) == (b"JPEGDATA", "cached")
    assert calls.count("https://a.test/1.jpg") == 1


def test_build_rows_keeps_each_vector_on_its_own_image_id(tmp_path):
    pictures = {"https://a.test/1.jpg": b"one", "https://a.test/3.jpg": b"three", "https://b.test/4.jpg": b"bad"}

    def get(url):
        if url.endswith("robots.txt"):
            return _Resp(404)
        return _Resp(200, pictures[url]) if url in pictures else _Resp(404)

    def encode(b64):
        raw = base64.b64decode(b64)
        if raw == b"bad":
            raise ValueError("unreadable")
        return [float(len(raw))] * rb.EMBED_DIM

    rows = [(4, 40, "https://b.test/4.jpg"), (1, 10, "https://a.test/1.jpg"),
            (2, 10, "https://a.test/missing.jpg"), (3, 30, "https://a.test/3.jpg")]
    results, vectors = rb.build_rows(rows, tmp_path, get, encode, rb.HostThrottle(0), rb.Robots(get))
    assert [r["image_id"] for r in results] == [1, 2, 3, 4]
    assert sorted(vectors) == [1, 3]
    assert vectors[1][0] == 3.0 and vectors[3][0] == 5.0          # "one" -> 3 bytes, "three" -> 5 bytes
    status = {r["image_id"]: r["status"] for r in results}
    assert status[2] == "http_404" and status[4].startswith("encode_failed")
    assert all(r["sha256"] for r in results if r["bytes"])


def test_write_index_replaces_the_file_with_image_ids(tmp_path):
    faiss = pytest.importorskip("faiss")
    from data.process.data_loader import new_index
    path = str(tmp_path / "images.faiss")
    vectors = {7: [1.0] + [0.0] * (rb.EMBED_DIM - 1), 3: [0.0, 1.0] + [0.0] * (rb.EMBED_DIM - 2)}
    assert rb.write_index(vectors, path, new_index) == 2
    assert rb.index_ids(path) == {3, 7}
    index = faiss.read_index(path)
    import numpy as np
    _, ids = index.search(np.asarray([vectors[7]], dtype="float32"), 1)
    assert ids[0][0] == 7

"""The model is loaded once, at startup, even when requests arrive during the download."""
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import open_clip_functions as ocf  # noqa: E402


def test_concurrent_requests_share_one_download(monkeypatch):
    calls = []

    def slow_create(*args, **kwargs):
        calls.append(1)
        time.sleep(0.2)          # the download
        return type("M", (), {"eval": lambda self: self})(), None, "preprocess"

    monkeypatch.setattr(ocf, "_model", None)
    monkeypatch.setattr(ocf.open_clip, "create_model_and_transforms", slow_create)
    monkeypatch.setattr(ocf.open_clip, "get_tokenizer", lambda name: "tok")
    threads = [threading.Thread(target=ocf._load_model) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == [1] and ocf.model_loaded()


def test_preload_runs_in_the_background(monkeypatch):
    started = threading.Event()
    # preload loads + warms up ViT-B-32 (then the Marqo tower, tests/test_marqo.py)
    monkeypatch.setattr(ocf, "warm_up_b32", started.set)
    monkeypatch.setattr(ocf.marqo_image, "warm_up", lambda: None)
    ocf.preload_in_background()
    assert started.wait(2)

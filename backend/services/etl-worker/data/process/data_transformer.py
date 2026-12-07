import os
import threading
import time

import requests

OPEN_CLIP_PROVIDER = os.environ.get("OPEN_CLIP_PROVIDER_URL", "http://smartproductfinder-backend-clip-provider:8067")

_session = requests.Session()

# How long a message waits for clip-provider before it is given up. On a fresh stack the provider
# downloads its model first (~35 min at 0.5 MB/s, staging run 07/12/2026); a message that failed
# right away was skipped and lost (offset already committed). Waiting keeps it in Kafka instead.
CLIP_WAIT_S = float(os.environ.get("CLIP_WAIT_S", "3600"))
# One request may not hang forever: on 07/12/2026 a request sent while the provider was still loading
# its model got no answer for 38 minutes. A timed-out request is retried like a refused connection.
# Image batches download every image first, so they get the longer default.
CLIP_REQUEST_TIMEOUT_S = float(os.environ.get("CLIP_REQUEST_TIMEOUT_S", "300"))
CLIP_READY_POLL_S = float(os.environ.get("CLIP_READY_POLL_S", "10"))
_TRANSIENT = (requests.ConnectionError, requests.Timeout)

_ready = threading.Event()
_ready_lock = threading.Lock()


def _clip_reports_ready(get) -> bool:
    try:
        response = get(f"{OPEN_CLIP_PROVIDER}/", timeout=10)
    except _TRANSIENT:
        return False
    if response.status_code != 200:
        return False
    try:
        body = response.json()
    except ValueError:
        return False
    # An older provider without the flag loads its model on the first request: treat it as ready.
    return bool(body.get("model_loaded", True)) if isinstance(body, dict) else False


def wait_until_clip_ready(get=None, sleep=time.sleep, poll_s=None) -> None:
    """Block until clip-provider has its model loaded. The Kafka consumers call this before their first
    poll: a consumer that waits for the model inside a message stays away from poll() longer than
    max_poll_interval_ms, leaves its group and processes the whole batch again (staging, 07/12/2026).
    Only one thread asks the provider; the others wait for its answer."""
    if _ready.is_set():
        return
    get = get or _session.get
    poll_s = CLIP_READY_POLL_S if poll_s is None else poll_s
    with _ready_lock:
        waited = 0.0
        while not _ready.is_set():
            if _clip_reports_ready(get):
                _ready.set()
                break
            if waited % 60 < poll_s:  # about one line per minute, not one per poll
                print(f"Waiting for clip-provider to load its model ({waited:.0f}s so far)", flush=True)
            sleep(poll_s)
            waited += poll_s


def _post_to_clip_provider(path, payload, wait_s=None, sleep=time.sleep, post=None):
    post = post or _session.post
    deadline = time.monotonic() + (CLIP_WAIT_S if wait_s is None else wait_s)
    delay = 5.0
    while True:
        try:
            response = post(f"{OPEN_CLIP_PROVIDER}{path}", json=payload, timeout=CLIP_REQUEST_TIMEOUT_S)
            if response.status_code not in (502, 503, 504):
                response.raise_for_status()
                return response.json()
            problem = f"HTTP {response.status_code}"
        except _TRANSIENT as error:
            problem = type(error).__name__
        if time.monotonic() >= deadline:
            raise RuntimeError(f"clip-provider unavailable ({problem}) for {path}")
        print(f"clip-provider not ready ({problem}); retrying {path} in {delay:.0f}s", flush=True)
        sleep(delay)
        delay = min(delay * 2, 60.0)

def generate_embeddings(parsed_data):

    text_to_encode = parsed_data["product"].name + " " + parsed_data["product"].description
    text_vector = _post_to_clip_provider("/encode-text", {"text": text_to_encode})

    image_urls = [image.image_url for image in parsed_data["images"]]
    image_embeddings = []

    if image_urls:
        try:
            batch_vectors = _post_to_clip_provider("/encode-images-from-urls", {"image_urls": image_urls})
            image_embeddings = batch_vectors
        except Exception as e:
            print(f"Error processing product images: {e}", flush=True)

    return text_vector, image_embeddings


def encode_text(text):
    # CLIP text embedding via the provider (used by carbon_estimator).
    return _post_to_clip_provider("/encode-text", {"text": text})


def encode_texts(texts, chunk=64):
    """Batch CLIP embeddings (clip-provider /encode-texts); one request per text if the endpoint is missing."""
    out = []
    for start in range(0, len(texts), chunk):
        part = texts[start:start + chunk]
        try:
            out.extend(_post_to_clip_provider("/encode-texts", {"texts": part}))
        except requests.HTTPError as error:
            if error.response is None or error.response.status_code != 404:
                raise
            out.extend(encode_text(t) for t in part)
    return out

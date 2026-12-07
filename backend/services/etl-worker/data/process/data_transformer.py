import os
import time

import requests

OPEN_CLIP_PROVIDER = os.environ.get("OPEN_CLIP_PROVIDER_URL", "http://smartproductfinder-backend-clip-provider:8067")

_session = requests.Session()

# How long a message waits for clip-provider before it is given up. On a fresh stack the provider
# downloads its model first (~35 min at 0.5 MB/s, staging run 07/12/2026); a message that failed
# right away was skipped and lost (offset already committed). Waiting keeps it in Kafka instead.
CLIP_WAIT_S = float(os.environ.get("CLIP_WAIT_S", "3600"))
_TRANSIENT = (requests.ConnectionError, requests.Timeout)


def _post_to_clip_provider(path, payload, wait_s=None, sleep=time.sleep, post=None):
    post = post or _session.post
    deadline = time.monotonic() + (CLIP_WAIT_S if wait_s is None else wait_s)
    delay = 5.0
    while True:
        try:
            response = post(f"{OPEN_CLIP_PROVIDER}{path}", json=payload)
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

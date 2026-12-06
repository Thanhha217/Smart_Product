"""robots.txt and crawl-delay for requests made OUTSIDE Scrapy's downloader.

Scrapy obeys robots.txt for its own requests (ROBOTSTXT_OBEY = True in settings.py). The MWG
listing (TGDD / Dien May Xanh) calls the FilterProductBox API with urllib, which bypasses that
middleware, so it asks this module first. A robots.txt that cannot be fetched (404, network
error) allows everything, as Scrapy's own middleware does.
"""
from __future__ import annotations

import logging
import re
import time
from html import unescape
import urllib.request
import urllib.robotparser
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

_PARSERS: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def _parser(url: str, user_agent: str, fetch=None) -> urllib.robotparser.RobotFileParser | None:
    parts = urlsplit(url)
    host = f"{parts.scheme}://{parts.netloc}"
    if host not in _PARSERS:
        rp = urllib.robotparser.RobotFileParser()
        try:
            if fetch is None:
                def fetch_robots():
                    req = urllib.request.Request(f"{host}/robots.txt", headers={"User-Agent": user_agent})
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        return resp.read().decode("utf-8", "replace")
                text = with_retries(fetch_robots)   # MWG sites drop TLS now and then (SSL EOF)
            else:
                text = fetch(f"{host}/robots.txt")
            rp.parse(text.splitlines())
            _PARSERS[host] = rp
        except Exception as exc:  # noqa: BLE001 - unreachable robots.txt = no rules
            logger.info("[politeness] no robots.txt for %s (%s): allowed", host, exc)
            _PARSERS[host] = None
    return _PARSERS[host]


def robots_text_from_html(html: str) -> str:
    """robots.txt as a browser renders it (FlareSolverr returns the page HTML: text inside <pre>)."""
    m = re.search(r"<pre[^>]*>(.*?)</pre>", html or "", re.S | re.I)
    text = m.group(1) if m else re.sub(r"<[^>]+>", "\n", html or "")
    return unescape(text)


def allowed(url: str, user_agent: str, fetch=None) -> bool:
    rp = _parser(url, user_agent, fetch)
    return True if rp is None else rp.can_fetch(user_agent, url)


def crawl_delay(url: str, user_agent: str, default: float = 1.0, fetch=None) -> float:
    """Seconds to wait between two requests to this host: robots.txt Crawl-delay, at least `default`."""
    rp = _parser(url, user_agent, fetch)
    declared = rp.crawl_delay(user_agent) if rp is not None else None
    return max(float(declared or 0), default)


def with_retries(call, attempts: int = 3, backoff: float = 2.0, sleep=time.sleep):
    """Run call(); on an exception wait backoff, 2*backoff, ... and retry. Re-raises the last error."""
    for attempt in range(1, attempts + 1):
        try:
            return call()
        except Exception as exc:  # noqa: BLE001
            if attempt == attempts:
                raise
            logger.warning("[politeness] attempt %d/%d failed: %s", attempt, attempts, exc)
            sleep(backoff * attempt)

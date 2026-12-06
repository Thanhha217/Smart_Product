import os
import re

# The browser stack (scrapy-playwright + Camoufox) is optional: it is commented out in
# airflow-requirements.txt, and the MWG spiders (dienmayxanh, tgdd) do not need it.
# Without it every request uses Scrapy's plain HTTP downloader. SCRAPY_USE_BROWSER=0
# forces plain HTTP even when the packages are installed.
try:
    from camoufox.pkgman import launch_path
    import scrapy_playwright  # noqa: F401
    USE_BROWSER = os.environ.get("SCRAPY_USE_BROWSER", "1") == "1"
except ImportError:
    USE_BROWSER = False
# Scrapy settings for scrapers project
#
# For simplicity, this file contains only settings considered important or
# commonly used. You can find more settings consulting the documentation:
#
#     https://docs.scrapy.org/en/latest/topics/settings.html
#     https://docs.scrapy.org/en/latest/topics/downloader-middleware.html
#     https://docs.scrapy.org/en/latest/topics/spider-middleware.html

BOT_NAME = "Mozilla"

SPIDER_MODULES = ["scrapers.sites"]
NEWSPIDER_MODULE = "scrapers.sites"

ADDONS = {}


# Crawl responsibly by identifying yourself (and your website) on the user-agent
# USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# Obey robots.txt rules
# Obey robots.txt (CLAUDE.md crawling rule). MWG listing and Phong Vu check it themselves (base/politeness.py).
ROBOTSTXT_OBEY = True

# Concurrency and throttling settings
# CONCURRENT_REQUESTS = 16
CONCURRENT_REQUESTS_PER_DOMAIN = 4
DOWNLOAD_DELAY = 1.0

# Disable cookies (enabled by default)
#COOKIES_ENABLED = False

# Disable Telnet Console (enabled by default)
TELNETCONSOLE_ENABLED = False

# Override the default request headers:
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

DEFAULT_REQUEST_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-Me;q=0.8,en;q=0.7",
    "User-Agent": USER_AGENT,
}

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"

# The lazada spider imports scrapy_playwright at module level; without this a missing
# optional package would stop every spider from loading.
SPIDER_LOADER_WARN_ONLY = True

if USE_BROWSER:
    DOWNLOAD_HANDLERS = {
        "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
        "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
    }


    PLAYWRIGHT_BROWSER_TYPE = "firefox"

    PLAYWRIGHT_LAUNCH_OPTIONS = {
        "executable_path": launch_path(),
        "headless": False,
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
            "--disable-dev-shm-usage",  
            "--no-sandbox",
            # "--blink-settings=imagesEnabled=false",
        ],
    }

PLAYWRIGHT_CONTEXT_ARGS = {
    "locale": "vi-VN",
    "timezone_id": "Asia/Ho_Chi_Minh",
    # "user_agent": USER_AGENT,
}

# PLAYWRIGHT_CONTEXTS = {
#     "default": {
#         "user_data_dir": "data_dir",
#     },
# }

# 1. Define the handler function
BLOCK_EXTENSIONS_PATTERN = re.compile(
    r"\.(jpg|jpeg|png|gif|webp|svg|ico|mp3|mp4|avi|mov|wav|flv|mkv|webm|woff|woff2|ttf|eot|otf|css)(\?|$)", 
    re.IGNORECASE
)

def should_abort_request(request):
    # 1. Broad category block provided natively by Playwright
    if request.resource_type in ["media"]:
        return True
    
    # 2. Fast regex fallback lookup for hidden extensions in CDN parameters
    # if BLOCK_EXTENSIONS_PATTERN.search(request.url):
    #     return True
        
    return False

# PLAYWRIGHT_ABORT_REQUEST = should_abort_request

# Enable or disable spider middlewares
# See https://docs.scrapy.org/en/latest/topics/spider-middleware.html
#SPIDER_MIDDLEWARES = {
#    "fpt_scraper.middlewares.FptScraperSpiderMiddleware": 543,
#}

# Enable or disable downloader middlewares
# See https://docs.scrapy.org/en/latest/topics/downloader-middleware.html
#DOWNLOADER_MIDDLEWARES = {
#    "fpt_scraper.middlewares.FptScraperDownloaderMiddleware": 543,
#}

# ROTATING_PROXY_LIST_PATH = os.path.join(os.path.dirname(__file__), 'proxies.txt')
# PROXY_POOL_ENABLED = True

# # Ban detection - only mark as banned on specific HTTP status codes
# ROTATING_PROXY_BAN_POLICY = 'rotating_proxies.policy.BanDetectionPolicy'
# ROTATING_PROXY_BAN_DETECTION_ENABLED = True
# ROTATING_PROXY_BAN_DETECTION_NETWORK_ERRORS_ONLY = False
# # Only treat these status codes as definite bans (429=rate limited, 403=forbidden)
# ROTATING_PROXY_BAN_STATUS_CODES = [429, 403]
# # Increase backoff times for better proxy recovery
# ROTATING_PROXY_BACKOFF_BASE = 30
# ROTATING_PROXY_BACKOFF_CAP = 300
# # Increase timeout before marking dead
# ROTATING_PROXY_RESPONSE_TIMEOUT = 30

DOWNLOADER_MIDDLEWARES = {
    'scrapy.downloadermiddlewares.useragent.UserAgentMiddleware': None,
    'scrapy.downloadermiddlewares.retry.RetryMiddleware': None,
    'scrapy_fake_useragent.middleware.RandomUserAgentMiddleware': 400,
    # 'scrapy_fake_useragent.middleware.RetryUserAgentMiddleware': 401,
    # 'rotating_proxies.middlewares.RotatingProxyMiddleware': 610,
    # 'rotating_proxies.middlewares.BanDetectionMiddleware': 620,
}


FAKEUSERAGENT_PROVIDERS = [
    'scrapy_fake_useragent.providers.FakeUserAgentProvider',
    'scrapy_fake_useragent.providers.FakerProvider',  
    'scrapy_fake_useragent.providers.FixedUserAgentProvider',
]

# Configure item pipelines
# See https://docs.scrapy.org/en/latest/topics/item-pipeline.html
# ITEM_PIPELINES = {
#    "scrapers.pipelines.FptScraperPipeline": 300,
# }

# ITEM_PIPELINES = {
#     "scrapy.pipelines.images.ImagesPipeline": 1
# }

# Enable and configure the AutoThrottle extension (disabled by default)
# See https://docs.scrapy.org/en/latest/topics/autothrottle.html
AUTOTHROTTLE_ENABLED = True
# The initial download delay
AUTOTHROTTLE_START_DELAY = 1.5
# The maximum download delay to be set in case of high latencies
AUTOTHROTTLE_MAX_DELAY = 60
# The average number of requests Scrapy should be sending in parallel to
# each remote server
AUTOTHROTTLE_TARGET_CONCURRENCY = 4.0
# Enable showing throttling stats for every response received:
AUTOTHROTTLE_DEBUG = False

# Enable and configure HTTP caching (disabled by default)
# See https://docs.scrapy.org/en/latest/topics/downloader-middleware.html#httpcache-middleware-settings
# HTTPCACHE_ENABLED = True
# HTTPCACHE_EXPIRATION_SECS = 21600  # 6 hours
# HTTPCACHE_DIR = "/opt/airflow/httpcache"
# HTTPCACHE_IGNORE_HTTP_CODES = [500, 502, 503, 504]
# HTTPCACHE_STORAGE = "scrapy.extensions.httpcache.FilesystemCacheStorage"

# Set settings whose default value is deprecated to a future-proof value
FEED_EXPORT_ENCODING = "utf-8"

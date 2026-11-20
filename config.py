"""Configuration for the Flipkart Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT             port the API listens on (default 8000)
    FLIPKART_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                     (default: none, requests go out from your own connection).
                     Flipkart's JSON API answers home, cloud-server and
                     datacenter IPs alike, in India and the US, so you very
                     likely don't need this. Flipkart rate limits its product
                     page call on every IP alike (about 4 of 10 tries answer
                     HTTP 429); the scraper simply retries it, and a proxy
                     does not help there.

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

FLIPKART_PROXY = os.environ.get("FLIPKART_PROXY") or None


# ---- what the flipkart module reads: defaults for a direct run ----
FLIPKART_EXIT = FLIPKART_PROXY      # the exit every session leaves through: your proxy, or direct
FLIPKART_PRODUCT_MAX_RETRIES = 6
FLIPKART_PRODUCT_RETRY_BACKOFF = 0.5
FLIPKART_SELLER_BUSINESS_DETAILS = False
MAX_RETRIES = 3
RETRY_BACKOFF = 2

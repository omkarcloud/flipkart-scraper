"""Flipkart transport: plain curl_cffi with chrome TLS on the JSON API the
site's own pages call (rome.api.flipkart.com). No browser, no login, no
token, and no cookie: every call goes out as a brand-new visitor. Egress:
one session per thread on the exit config.FLIPKART_EXIT names — the pod's
own IP, which answered eight of the nine calls here on the first try, the
ninth being rate limited on every exit alike (pod probes 2026-11-19, tables
in notes/config/flipkart.md). A retryable failure drops the session, so the
retry rides a fresh connection.

The client header decides everything. Each call carries X-User-Agent:
"<a browser User-Agent> FKUA/<client>". Without it the API answers 403;
with the FKUA part alone, 404. The client named there picks the layout
of the answer, whatever the host or path:
  FKUA/website/42/website/Desktop   the desktop site: lists as product
                                    cards with filters, the sellers list,
                                    the product page
  FKUA/msite/0.0.4/msite/Mobile     the mobile site: the only client the
                                    reviews page answers (the desktop one
                                    gets HTTP 500 "Content Not Found!!")

Seven upstream calls, all POST with a JSON body (2026-11-19):

  LIST     /api/4/page/fetch   {pageUri, pageContext{fetchSeoData,
           paginatedFetch, pageNumber}, requestContext{type: BROWSE_PAGE}}
           pageUri is the site's own page link: /search?q=<text> or
           /<slug>/pr?sid=<category>, with sort=<token> and one p[] param
           per filter token. The page comes from pageNumber alone (page=
           in the link is not read). Without requestContext.type the
           answer holds the filters and no products. 24 products a page
           in list view, 40 in grid view; the site's page count is wrong:
           it serves the first 1,000 products and an empty page after.
  PRODUCT  /api/4/page/fetch   {pageUri: /<slug>/p/<item id>?pid=<pid>,
           pageContext{fetchSeoData}} -> the product page as a tree of
           named screen components. The slug is not read. This call alone
           is rate limited by the site in a way that follows nothing we
           send: about 4 of 10 answer HTTP 429 from every exit (the pod's
           own IP 4/10, the gateway exit 4/10 and 7/10; pod probe
           2026-11-19), and the next try a second later passes. So it has
           its own, longer retry (config.FLIPKART_PRODUCT_MAX_RETRIES).
           An unknown pid answers HTTP 200 with an empty shell (a blank
           title, no listing): parsers.parse_product reports it and api
           raises FlipkartNotFound. An unknown item id answers 404.
  REVIEWS  1.rome /4/page/fetch   {pageUri: /<slug>/product-reviews/<item
           id>?pid=<pid>&sortOrder=<token>, pageContext{pageNumber}}, the
           mobile client. 10 reviews a page, 20 pages per sort order. An
           unknown pid answers HTTP 500 "Content Not Found!!".
  SELLERS  /api/3/page/dynamic/product-sellers   {requestContext{productId},
           locationContext{pincode?}} -> every seller's offer. An unknown
           pid answers a bare HTTP 500, like a real failure, so a 500 is
           settled with one SUMMARY call: no such product -> not found.
  SUMMARY  /api/3/product/summary   {requestContext{products[{productId}]}}
           -> {pid: card}; an unknown pid is left out.
  SWATCH   /api/4/product/swatch   {pidLidMap{pid: ""}} -> the variants;
           {} for a product without any and for an unknown pid.
  COMPARE  /api/3/compare   {productIds[1..4], locationContext{pincode}};
           HTTP 400 with the site's message for an unknown pid or for
           products of two kinds.
  SUGGEST  /api/4/discover/autosuggest   {query, contextUri,
           marketPlaceId, types, rows} -> up to 10 suggestions.

The site remembers a pincode in the session cookie once the sellers call
has sent one, and applies it to later calls of that session. Cookies are
therefore cleared before every call.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  FlipkartUpstreamError  transport failure / 5xx / unreadable    — retryable
  FlipkartBlocked        401 / 403 / 429                         — retryable
  FlipkartBadRequest     the site's HTTP 400 with its message    — never retried
  FlipkartNotFound       404 / unknown product or category       — never retried
"""
import json
import os
import re
import sys
import threading
from types import SimpleNamespace

# Allow direct execution (python flipkart/fetch.py): flat imports resolve
# like under the server. Idempotent when imported normally.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from flipkart.refs import SITE, category_uri, product_uri, reviews_uri
from scraper_utils import retry, sessions

IMPERSONATE = "chrome"
PAGE_TIMEOUT = 30        # a list page is 0.3-1.4 MB, a product page 0.4-1.2 MB
CALL_TIMEOUT = 20        # the small calls answer in well under a second

API = "https://2.rome.api.flipkart.com"            # the host the desktop pages call
MOBILE_API = "https://1.rome.api.flipkart.com"     # the host the mobile-site pages call
PAGE_FETCH = API + "/api/4/page/fetch"
MOBILE_PAGE_FETCH = MOBILE_API + "/4/page/fetch"
SELLERS = API + "/api/3/page/dynamic/product-sellers"
SUMMARY = API + "/api/3/product/summary"
SWATCH = API + "/api/4/product/swatch"
COMPARE = API + "/api/3/compare"
AUTOSUGGEST = API + "/api/4/discover/autosuggest"

DESKTOP_CLIENT = "FKUA/website/42/website/Desktop"
MOBILE_CLIENT = "FKUA/msite/0.0.4/msite/Mobile"
_CAPTURED_CHROME = 157       # the Chrome that made the captured calls (2026-11-19)
_USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
               "Chrome/{major}.0.0.0 Safari/537.36")

BROWSE_PAGE = "BROWSE_PAGE"
SUGGESTION_TYPES = ["QUERY", "QUERY_STORE", "PRODUCT", "RICH", "PARTITION"]
SUGGESTION_ROWS = 10         # the site's own value; a larger one still answers 10
MARKETPLACE = "FLIPKART"

_NOT_FOUND_MESSAGES = ("content not found", "url not found")
_UNKNOWN_IDS_MESSAGE = "invalid product ids"


class FlipkartUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unreadable answer — retryable."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class FlipkartBlocked(FlipkartUpstreamError, Blocked):
    """401 / 403 / 429 — retryable."""


class FlipkartBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class FlipkartNotFound(NotFound):
    """No such product, category or page — never retried."""


# ---- the headers, as the site's own pages send them --------------------------------------
# From the captured calls (the sellers page's product-sellers call and the
# mobile pages' page/fetch call, 2026-11-19): every header with its value.
# Left to the session: user-agent, the sec-ch-ua client hints,
# accept-language (it follows the exit) and accept-encoding.

def _chrome_major():
    """The Chrome version the session's TLS profile stands for, so the
    client header names the same browser as the User-Agent."""
    try:
        from curl_cffi.requests import impersonate
        match = re.search(r"(\d+)", str(getattr(impersonate, "DEFAULT_CHROME", "")))
        if match:
            return int(match.group(1))
    except Exception:
        pass
    return _CAPTURED_CHROME


def client_user_agent(client):
    """The X-User-Agent value: the browser's User-Agent, then the client."""
    return f"{_USER_AGENT.format(major=_chrome_major())} {client}"


def _api_headers(client):
    return {
        "accept": "*/*",
        "content-type": "application/json",
        "origin": SITE,
        "referer": SITE + "/",
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-site",
        "x-user-agent": client_user_agent(client),
    }


DESKTOP_HEADERS = _api_headers(DESKTOP_CLIENT)
MOBILE_HEADERS = _api_headers(MOBILE_CLIENT)


# ---- sessions ----------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: nothing is carried between them.
_local = threading.local()


def _session():
    return sessions.thread_session(
        _local, lambda: egress.exit_session(config.FLIPKART_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only FlipkartUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, FlipkartUpstreamError, lambda e: _drop_session())


def _retrying_product(fn):
    """The product page's own retry: more tries, closer together, because
    the site answers about 4 of 10 of these calls with HTTP 429 and the
    next one a second later passes."""
    policy = SimpleNamespace(MAX_RETRIES=config.FLIPKART_PRODUCT_MAX_RETRIES,
                             RETRY_BACKOFF=config.FLIPKART_PRODUCT_RETRY_BACKOFF)
    return retry.run(fn, policy, FlipkartUpstreamError, lambda e: _drop_session())


# ---- one request -------------------------------------------------------------------------

def _error_message(resp):
    """The ERROR_MESSAGE of the API's error body; '' when there is none."""
    try:
        payload = resp.json()
    except Exception:
        return ""
    if not isinstance(payload, dict):
        return ""
    message = payload.get("ERROR_MESSAGE")
    return str(message)[:200] if message else ""


def _classify(resp, label):
    """A 200 passes. 404, and the API's "Content Not Found!!" 500, ->
    NotFound; 400 -> BadRequest with the site's message; 401 / 403 / 429 ->
    Blocked; anything else -> upstream error (its status kept)."""
    status = resp.status_code
    if status == 200:
        return
    if status in (401, 403, 429):
        raise FlipkartBlocked(f"HTTP {status} for {label}", status)
    message = _error_message(resp)
    if status == 404 or any(m in message.lower() for m in _NOT_FOUND_MESSAGES):
        raise FlipkartNotFound(f"{label} not found")
    if status == 400:
        raise FlipkartBadRequest(message or f"the site rejected {label}")
    raise FlipkartUpstreamError(f"HTTP {status} for {label}" + (f": {message}" if message else ""), status)


def _response(resp, label):
    """The RESPONSE of the API's envelope."""
    try:
        payload = resp.json()
    except Exception:
        raise FlipkartBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
    if not isinstance(payload, dict) or not isinstance(payload.get("RESPONSE"), dict):
        raise FlipkartUpstreamError(f"unexpected payload for {label}: {resp.text[:120]!r}")
    return payload["RESPONSE"]


def _send(url, body, label, headers, timeout):
    sess = _session()
    sess.cookies.clear()        # a brand-new visitor every time: the site keeps a pincode in the session
    try:
        return sess.post(url, data=json.dumps(body, separators=(",", ":")), headers=headers, timeout=timeout)
    except Exception as e:
        raise FlipkartUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")


def _post(url, body, label, headers=DESKTOP_HEADERS, timeout=CALL_TIMEOUT, retrying=_retrying):
    """POST -> the RESPONSE object of the answer."""
    def once():
        resp = _send(url, body, label, headers, timeout)
        _classify(resp, label)
        return _response(resp, label)
    return retrying(once)


# ---- the calls ---------------------------------------------------------------------------

def list_uri(query=None, category=None, sort=None, filter_part=""):
    """The site's own link of a result page: a search (/search?q=), a
    category's list (/<slug>/pr?sid=), or a search inside a category."""
    from urllib.parse import quote_plus
    if category:
        uri = category_uri(category) + (f"&q={quote_plus(query)}" if query else "")
    else:
        uri = f"/search?q={quote_plus(query or '')}"
    if sort:
        uri += f"&sort={sort}"
    return uri + filter_part


def fetch_list(uri, page=1):
    """One result page of a search or a category."""
    body = {"pageUri": uri,
            "pageContext": {"fetchSeoData": True, "paginatedFetch": False, "pageNumber": page},
            "requestContext": {"type": BROWSE_PAGE}}
    return _post(PAGE_FETCH, body, f"list {uri!r} page {page}", timeout=PAGE_TIMEOUT)


def fetch_product(ref):
    """The product page of a pid or an item id."""
    body = {"pageUri": product_uri(ref), "pageContext": {"fetchSeoData": True}}
    return _post(PAGE_FETCH, body, f"product {ref}", timeout=PAGE_TIMEOUT, retrying=_retrying_product)


def fetch_reviews(pid, sort_token, page=1):
    """One page of a product's reviews (10), in one sort order."""
    body = {"pageUri": reviews_uri(pid, sort_token), "pageContext": {"pageNumber": page}}
    try:
        return _post(MOBILE_PAGE_FETCH, body, f"reviews of {pid} page {page}", headers=MOBILE_HEADERS,
                     timeout=PAGE_TIMEOUT)
    except FlipkartNotFound:
        raise FlipkartNotFound(f"product {pid} not found")


def fetch_summary(pids):
    """{pid: card} for the pids the site knows; the others are left out."""
    body = {"requestContext": {"products": [{"productId": pid} for pid in pids]}}
    return _post(SUMMARY, body, f"summary of {len(pids)} products", timeout=PAGE_TIMEOUT)


def fetch_sellers(pid, pincode=None):
    """Every seller's offer of a product, for a delivery pincode when given."""
    label = f"sellers of {pid}"
    body = {"requestContext": {"productId": pid}, "locationContext": {"pincode": pincode} if pincode else {}}

    def once():
        resp = _send(SELLERS, body, label, DESKTOP_HEADERS, CALL_TIMEOUT)
        if resp.status_code == 500 and not _known(pid):
            raise FlipkartNotFound(f"product {pid} not found")
        _classify(resp, label)
        return _response(resp, label)
    return _retrying(once)


def _known(pid):
    """Does the site know this pid? (The sellers call answers an unknown
    one with the same bare HTTP 500 as a failure of its own.) A summary
    call that fails says nothing, so the pid counts as known."""
    try:
        resp = _send(SUMMARY, {"requestContext": {"products": [{"productId": pid}]}}, f"summary of {pid}",
                     DESKTOP_HEADERS, CALL_TIMEOUT)
        if resp.status_code != 200:
            return True
        return pid in _response(resp, f"summary of {pid}")
    except FlipkartUpstreamError:
        return True


def fetch_swatch(pid):
    """The variants of a product: {} when it has none (or is unknown)."""
    payload = _post(SWATCH, {"pidLidMap": {pid: ""}}, f"variants of {pid}")
    details = payload.get("productSwatchDetails")
    return details if isinstance(details, dict) else {}


def fetch_compare(pids):
    """The site's side-by-side view of 1 to 4 products of one kind."""
    label = f"comparison of {', '.join(pids)}"
    try:
        return _post(COMPARE, {"productIds": list(pids), "locationContext": {"pincode": ""}}, label)
    except FlipkartBadRequest as e:
        if _UNKNOWN_IDS_MESSAGE in str(e).lower():
            raise FlipkartNotFound("one of the products was not found: " + ", ".join(pids))
        raise


def fetch_suggestions(query):
    """The search box's suggestions for a text."""
    body = {"query": query, "contextUri": "/", "marketPlaceId": MARKETPLACE, "types": SUGGESTION_TYPES,
            "rows": SUGGESTION_ROWS}
    return _post(AUTOSUGGEST, body, f"suggestions for {query!r}")

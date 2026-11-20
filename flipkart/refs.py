"""Reference resolvers, link builders and the choice tables for /flipkart/*.

ONE param per input: `product` accepts a product id OR any flipkart.com
product link; `category` a category id OR a category link. Resolvers raise
ValueError with a user-facing message (RefField turns it into a 400).

Identifier shapes (www.flipkart.com, 2026-11-19):
  * product   three ids name the same thing on the site:
                pid      MOBHQV9YCUG4ZQZK   16 capitals and digits; ONE
                         variant (a colour + storage). Every call takes it.
                item id  itmc61b40459dd98   the page id inside a product
                         link (/<slug>/p/<item id>); it opens the product
                         page, which then names the pid.
                listing  LSTMOBHQV9YCUG4ZQZKUTWGGY   one seller's offer of
                         a pid; returned, never needed as an input.
              A product link is /<slug>/p/<item id>?pid=<pid>; the slug is
              not read by the site (/x/p/x?pid=<pid> opens the same page).
  * category  the store path: tyy (Mobiles & Accessories), tyy/4io
              (Mobiles under it). Answers print it with slashes, links carry
              it as sid=tyy,4io; a link's slug is not read by the site, and
              a slug without the sid is unknown to it.
  * seller    16 hex characters (cefe51c4e5b94709); the site has no seller
              page on the web, so a seller is never an input.
"""
import re
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlparse

SITE = "https://www.flipkart.com"
HOSTS = ("flipkart.com",)

PID_RE = re.compile(r"^[A-Z0-9]{16}$")
ITEM_RE = re.compile(r"^itm[0-9a-z]{9,16}$")
_CATEGORY_PART_RE = re.compile(r"^[0-9a-z]{2,4}$")     # every id seen has 3 characters per level
PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
_FACET_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,59}$")

MAX_BULK_PRODUCTS = 100      # one summary call answered 281 ids (2026-11-19); 100 keeps an answer under ~0.7 MB
MAX_COMPARE_PRODUCTS = 4     # the site's own cap: 5 ids answer "Invalid Input Passed" (2026-11-19)
MIN_COMPARE_PRODUCTS = 2
MAX_CATEGORY_DEPTH = 8

# The site serves the first 1,000 products of any list and nothing after:
# page 41 at 24 a page (961-984) and page 25 at 40 a page (961-1,000) are
# the last ones with products, whatever its own page count says.
LIST_CAP = 1000
MAX_LIST_PAGE = 41
REVIEWS_PER_PAGE = 10
MAX_REVIEWS_PAGE = 20        # 200 reviews per sort order; page 21 is empty for every product tried

# public value -> the token the site's own sort links send (sort=<token>)
SORTS = {
    "relevance": "relevance",
    "popularity": "popularity",
    "price_asc": "price_asc",
    "price_desc": "price_desc",
    "recency_desc": "recency_desc",
}
# public value -> the review page's sortOrder
REVIEW_SORTS = {
    "most_helpful": "MOST_HELPFUL",
    "most_recent": "MOST_RECENT",
    "positive_first": "POSITIVE_FIRST",
    "negative_first": "NEGATIVE_FIRST",
}
# the "Customer Ratings" and "Discount" filters every list carries
MIN_RATINGS = (4, 3, 2, 1)
MIN_DISCOUNTS = (50, 40, 30, 20, 10)

FACET_BRAND = "brand"
FACET_PRICE = "price_range"
FACET_RATING = "rating"
FACET_DISCOUNT = "discount_range_v1"
FACET_F_ASSURED = "fulfilled_by"
FACET_AVAILABILITY = "availability"
# a named param owns each of these, so `filters` refuses them
NAMED_FACETS = {
    FACET_BRAND: "brand", FACET_PRICE: "min_price / max_price", FACET_RATING: "min_rating",
    FACET_DISCOUNT: "min_discount", FACET_F_ASSURED: "f_assured", FACET_AVAILABILITY: "include_out_of_stock",
}
MAX_FILTERS = 10
MAX_BRANDS = 10

_PRODUCT_HELP = ("Must be a Flipkart product id (MOBHQV9YCUG4ZQZK) or a flipkart.com product link "
                 "(https://www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK).")
_CATEGORY_HELP = ("Must be a Flipkart category id (tyy,4io) or a flipkart.com category link "
                  "(https://www.flipkart.com/mobiles/pr?sid=tyy,4io).")

# The size the site's own product data names for its pictures
# (image/1500/1500/...?q=70 in the product page's structured data).
IMAGE_WIDTH = 1500
IMAGE_HEIGHT = 1500
IMAGE_QUALITY = 70


# ---- links ---------------------------------------------------------------------------

def _site_url(value):
    """A flipkart.com link or a bare site path -> its parsed URL; None when
    the value is neither. A link to another host raises ValueError."""
    if value.startswith("/") and not value.startswith("//"):
        return urlparse(SITE + value)
    url = value
    if url.startswith("//"):
        url = "https:" + url
    elif re.match(r"^(www\.|dl\.|m\.)?flipkart\.com/", url, re.I):
        url = "https://" + url
    elif not url.lower().startswith(("http://", "https://")):
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ValueError(f"Not a flipkart.com link: {value[:80]}")
    return parsed


def _query_value(parsed, name):
    values = parse_qs(parsed.query).get(name)
    return values[0].strip() if values else None


def resolve_product(value):
    """'MOBHQV9YCUG4ZQZK' / 'itmc61b40459dd98' / a product, reviews or
    sellers link -> the pid (capitals) when the input names one, else the
    item id (lower case). Raises ValueError otherwise."""
    value = (value or "").strip()
    parsed = _site_url(value)
    if parsed is None:
        if ITEM_RE.match(value.lower()):         # before the pid: an item id can be 16 characters too
            return value.lower()
        if PID_RE.match(value.upper()):
            return value.upper()
        raise ValueError(_PRODUCT_HELP)
    pid = (_query_value(parsed, "pid") or "").upper()
    if PID_RE.match(pid) and not pid.startswith("ITM"):
        return pid
    parts = [unquote(p) for p in parsed.path.split("/") if p]
    for marker in ("p", "product-reviews"):
        if marker in parts[:-1]:
            item = parts[parts.index(marker) + 1].lower()
            if ITEM_RE.match(item):
                return item
    raise ValueError(_PRODUCT_HELP)


def is_item_id(ref):
    """True when a resolved product ref is an item id, not a pid."""
    return bool(ref) and ref.startswith("itm")


_REF_START_RE = re.compile(r"^(https?://|//|/|(www\.|m\.|dl\.)?flipkart\.com/|[A-Za-z0-9]{12,20}$)", re.I)


def resolve_products(value, maximum=MAX_BULK_PRODUCTS, minimum=1):
    """'MOBHQV9YCUG4ZQZK, <link>, ...' -> the resolved refs joined by
    commas, in order, repeats dropped (a string, so it is a cache key). A
    comma inside a link stays with its link."""
    parts = []
    for part in re.split(r"[\s,]+", (value or "").strip()):
        if not part:
            continue
        if parts and not _REF_START_RE.match(part):
            parts[-1] += "," + part
        else:
            parts.append(part)
    refs_out = []
    for part in parts:
        ref = resolve_product(part)
        if ref not in refs_out:
            refs_out.append(ref)
    if len(refs_out) < minimum:
        raise ValueError(f"Give at least {minimum} products, comma-separated. " + _PRODUCT_HELP)
    if len(refs_out) > maximum:
        raise ValueError(f"At most {maximum} products in one call ({len(refs_out)} given).")
    return ",".join(refs_out)


def resolve_bulk_products(value):
    return resolve_products(value, MAX_BULK_PRODUCTS, 1)


def resolve_compare_products(value):
    return resolve_products(value, MAX_COMPARE_PRODUCTS, MIN_COMPARE_PRODUCTS)


def split_products(joined):
    return [p for p in (joined or "").split(",") if p]


def _category_id(text):
    parts = [p.strip() for p in re.split(r"[,/]", text.strip().lower()) if p.strip()]
    if not parts or len(parts) > MAX_CATEGORY_DEPTH or not all(_CATEGORY_PART_RE.match(p) for p in parts):
        return None
    return ",".join(parts)


_LINK_RE = re.compile(r"^(https?://|//|/[^/]|(www\.|m\.|dl\.)?flipkart\.com/)", re.I)


def resolve_category(value):
    """'tyy,4io' / 'tyy/4io' / a category link carrying sid= -> 'tyy,4io'.
    Raises ValueError otherwise (a link without sid names no category)."""
    value = (value or "").strip()
    if _LINK_RE.match(value) and ("?" in value or not _category_id(value)):
        parsed = _site_url(value)
        category = _category_id(_query_value(parsed, "sid") or "") if parsed else None
        if category:
            return category
        raise ValueError("That link carries no category id (sid=...). " + _CATEGORY_HELP)
    category = _category_id(value)
    if not category:
        raise ValueError(_CATEGORY_HELP)
    return category


def category_id_of(link_or_id):
    """The category id inside one of the site's own links or ids
    ('tyy/4io', '/mobiles/pr?sid=tyy,4io&q=x') -> 'tyy,4io'; None when there
    is none. For values the site returns, never for user input."""
    if not link_or_id or not isinstance(link_or_id, str):
        return None
    if "sid=" in link_or_id:
        sid = parse_qs(urlparse(link_or_id).query).get("sid")
        return _category_id(sid[0]) if sid else None
    return _category_id(link_or_id)


# The site reads the id of a page link and not its slug, so the paths this
# package builds carry a one-letter placeholder slug (each form answered the
# same page as the full link, 2026-11-19).
def category_uri(category):
    return f"/x/pr?sid={category}"


def category_link(category, site_uri=None):
    """'tyy,4io' -> a link that opens the category's list on the site: the
    site's own path when one of its links is at hand (/mobiles/pr), else
    the placeholder slug."""
    if not category:
        return None
    if isinstance(site_uri, str) and site_uri.startswith("/"):
        path = site_uri.split("?", 1)[0]
        if path.endswith("/pr"):
            return f"{SITE}{path}?sid={category}"
    return SITE + category_uri(category)


def product_uri(ref):
    """The page path of a resolved product ref: the pid, or the item id
    when the input named no pid."""
    return f"/x/p/{ref}" if is_item_id(ref) else f"/x/p/x?pid={ref}"


def product_link(pid):
    return f"{SITE}/x/p/x?pid={pid}" if pid else None


def reviews_uri(pid, sort_token=None):
    uri = f"/x/product-reviews/x?pid={pid}"
    return uri + (f"&sortOrder={sort_token}" if sort_token else "")


def absolute(path):
    """A site path or link -> an absolute https link; None for junk."""
    if not path or not isinstance(path, str):
        return None
    if path.startswith("//"):
        return "https:" + path
    if path.startswith("http://"):
        return "https://" + path[len("http://"):]
    if path.startswith("https://"):
        return path
    return SITE + path if path.startswith("/") else None


def clean_product_link(path):
    """The site's product link without its tracking parameters:
    /<slug>/p/<item id>?pid=<pid>. Anything that is not a product link comes
    back absolute and otherwise untouched."""
    link = absolute(path)
    if not link:
        return None
    parsed = urlparse(link)
    if "/p/" not in parsed.path:
        return link
    pid = _query_value(parsed, "pid")
    return f"{SITE}{parsed.path}" + (f"?pid={pid}" if pid else "")


def pid_of_link(path):
    """The pid inside one of the site's own product links; None when it
    carries none."""
    if not path or not isinstance(path, str) or "pid=" not in path:
        return None
    pid = (parse_qs(urlparse(path).query).get("pid") or [""])[0].upper()
    return pid if PID_RE.match(pid) else None


def item_id_of_link(path):
    """The item id inside one of the site's own product links."""
    if not path or not isinstance(path, str):
        return None
    match = re.search(r"/p/(itm[0-9a-z]+)", path)
    return match.group(1) if match else None


def image(template):
    """One of the site's picture templates ({@width}/{@height}, q={@quality})
    -> a link, at the size the site's own product data uses."""
    if not template or not isinstance(template, str):
        return None
    link = (template.replace("{@width}", str(IMAGE_WIDTH)).replace("{@height}", str(IMAGE_HEIGHT))
            .replace("{@quality}", str(IMAGE_QUALITY)))
    return absolute(link)


# ---- filters -------------------------------------------------------------------------

def facet_token(facet, value):
    """The token one checkbox of a list's filters sends, as the site's own
    answers print it: facets.<id>%5B%5D=<value, form-encoded>."""
    return f"facets.{facet}%5B%5D={quote_plus(str(value))}"


def price_tokens(minimum=None, maximum=None):
    low = "Min" if minimum is None else str(int(minimum))
    high = "Max" if maximum is None else str(int(maximum))
    return [f"facets.price_range.from={low}", f"facets.price_range.to={high}"]


def rating_token(stars):
    return facet_token(FACET_RATING, f"{int(stars)}★ & above")


def discount_token(percent):
    return facet_token(FACET_DISCOUNT, f"{int(percent)}% or more")


F_ASSURED_TOKEN = facet_token(FACET_F_ASSURED, "F-Assured")
# A list either hides out-of-stock products and offers "Include Out of Stock"
# (a laptop search) or shows them and offers "Exclude Out of Stock" (the
# Mobiles category); the other one of the two is not among its filters.
INCLUDE_OUT_OF_STOCK = "Include Out of Stock"
EXCLUDE_OUT_OF_STOCK = "Exclude Out of Stock"


def availability_token(include):
    return facet_token(FACET_AVAILABILITY, INCLUDE_OUT_OF_STOCK if include else EXCLUDE_OUT_OF_STOCK)


def filter_query(tokens):
    """The filter part of a list link: each token rides its own p[] param,
    encoded once more, as the site's filter links do."""
    return "".join("&p%5B%5D=" + quote(token, safe="") for token in tokens)


def parse_filters(value):
    """'ram_capacity:16 GB, processor:Core i5' -> [(facet id, value)] over
    the filters a result page returns (a filter's `id`, a value's `name`).
    Raises ValueError for a pair it cannot read or a filter a named param
    owns."""
    pairs = []
    for part in re.split(r",(?=\s*[A-Za-z][A-Za-z0-9_]*\s*:)", value or ""):
        part = part.strip()
        if not part:
            continue
        facet, sep, facet_value = part.partition(":")
        facet, facet_value = facet.strip().lower(), facet_value.strip()
        if not sep or not facet_value or not _FACET_ID_RE.match(facet):
            raise ValueError("Write each filter as id:value, comma-separated (ram_capacity:16 GB, processor:Core i5); "
                             "the ids and values are in the `filters` of a result page.")
        if facet in NAMED_FACETS:
            raise ValueError(f"The `{facet}` filter has its own param: {NAMED_FACETS[facet]}.")
        if (facet, facet_value) not in pairs:
            pairs.append((facet, facet_value))
    if len(pairs) > MAX_FILTERS:
        raise ValueError(f"At most {MAX_FILTERS} filters in one call.")
    return pairs


def parse_brands(value):
    """'HP, Dell' -> ['HP', 'Dell'] (the site matches a brand whatever its case)."""
    brands = []
    for part in (value or "").split(","):
        part = part.strip()
        if part and part.lower() not in [b.lower() for b in brands]:
            brands.append(part)
    if len(brands) > MAX_BRANDS:
        raise ValueError(f"At most {MAX_BRANDS} brands in one call.")
    return brands

"""The /flipkart/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces as well as
on the answers, so endpoints that read the same thing pay one fetch:

  flipkart.list      one parsed result page, keyed on the site's own page
                     link: products/search, categories/products and
                     categories/list all read it (a category's first page
                     also carries the categories under it)
  flipkart.product   one parsed product page; products/details answers
                     it, and every other product endpoint asks it for the
                     pid when the caller's link names only an item id

The product page is the one call the site rate limits (flipkart/fetch.py),
so nothing else is built on it: reviews, offers, variants, bulk and compare
each have a call of their own that takes the pid.
"""
import math

import config
from cache import cached_call
from flipkart import cache_config as ttl
from flipkart import parsers
from flipkart import refs
from flipkart.fetch import (FlipkartBadRequest, FlipkartNotFound, FlipkartUpstreamError, fetch_compare, fetch_list,
                            fetch_product, fetch_reviews, fetch_sellers, fetch_summary, fetch_suggestions,
                            fetch_swatch, list_uri)
from scraper_utils import fanout

_SORT_NAMES = {token: name for name, token in refs.SORTS.items()}
_REVIEW_SORT_NAMES = {token: name for name, token in refs.REVIEW_SORTS.items()}


# ---- result pages (shared) -----------------------------------------------------------

def _fetch_list_page(uri, page):
    return parsers.parse_list(fetch_list(uri, page))


def _list_page(uri, page):
    """One parsed result page (cached on the site's own page link)."""
    return cached_call("flipkart.list", {"uri": uri, "page": page}, _fetch_list_page, ttl.LISTING_CACHE)


def _filter_tokens(min_price, max_price, brand, min_rating, min_discount, f_assured, include_out_of_stock, filters):
    """(the tokens the site's filter links send, the filter ids asked for)."""
    tokens, asked = [], []
    for name in brand or []:
        tokens.append(refs.facet_token(refs.FACET_BRAND, name))
        asked.append(refs.FACET_BRAND)
    if min_price is not None or max_price is not None:
        tokens += refs.price_tokens(min_price, max_price)
        asked.append(refs.FACET_PRICE)
    if min_rating:
        tokens.append(refs.rating_token(min_rating))
        asked.append(refs.FACET_RATING)
    if min_discount:
        tokens.append(refs.discount_token(min_discount))
        asked.append(refs.FACET_DISCOUNT)
    if f_assured:
        tokens.append(refs.F_ASSURED_TOKEN)
        asked.append(refs.FACET_F_ASSURED)
    if include_out_of_stock is not None:
        tokens.append(refs.availability_token(include_out_of_stock))
        asked.append(refs.FACET_AVAILABILITY)
    for facet, value in filters or []:
        tokens.append(refs.facet_token(facet, value))
        asked.append(facet)
    return tokens, sorted(set(asked))


def _pagination(parsed, page):
    """The pagination block of a result page. The site's own page count
    runs past what it serves, so the page count here stops at the last page
    that holds products (the first 1,000 of the list)."""
    total, first, last = parsed["total_count"], parsed["first_position"], parsed["last_position"]
    if parsed["is_empty_search"]:
        return {"page": page, "items_per_page": None, "total_pages": 0, "total_count": 0}
    if not total or not first or not last:           # a page past the end: the site says nothing about the list
        return {"page": page, "items_per_page": None, "has_next": False, "total_pages": None, "total_count": None}
    if page > 1 and first > 1:
        per_page = (first - 1) // (page - 1)
    else:
        per_page = last - first + 1
    if per_page <= 0:
        return {"page": page, "items_per_page": None, "has_next": bool(parsed["has_more"]), "total_pages": None,
                "total_count": total}
    pages = min(math.ceil(total / per_page), max(refs.LIST_CAP // per_page, 1))
    return {"page": page, "items_per_page": per_page, "total_pages": pages, "total_count": total}


def _category_of(parsed, category=None):
    """{id, name, link} of the category a result page belongs to."""
    path = parsed["parent_categories"]
    wanted = category or parsed["category_id"]
    match = next((c for c in path if c["id"] == wanted), None)
    if match:
        return dict(match)
    if wanted:
        return {"id": wanted, "name": None, "link": refs.category_link(wanted)}
    return None


def _already_so(parsed, include):
    """True when a list already shows out-of-stock products the way the
    caller asked: it then offers only the opposite switch, and the site
    leaves the one that was sent unapplied."""
    offered = [value["name"] for item in parsed["filters"] if item["id"] == refs.FACET_AVAILABILITY
               for value in item["values"] or []]
    opposite = refs.EXCLUDE_OUT_OF_STOCK if include else refs.INCLUDE_OUT_OF_STOCK
    return offered == [opposite]


def _listing(query, category, page, sort, min_price, max_price, brand, min_rating, min_discount, f_assured,
             include_out_of_stock, filters):
    sort = sort or refs.SORTS["relevance"]
    tokens, asked = _filter_tokens(min_price, max_price, brand, min_rating, min_discount, f_assured,
                                   include_out_of_stock, filters)
    uri = list_uri(query, category, None if sort == refs.SORTS["relevance"] else sort, refs.filter_query(tokens))
    parsed = _list_page(uri, page)
    if not parsed["is_known"]:
        raise FlipkartNotFound(f"category {category} not found" if category else "that list was not found")
    if asked and parsed["products"]:
        ignored = [facet for facet in asked if facet not in parsed["applied_filter_ids"]
                   and not (facet == refs.FACET_AVAILABILITY and _already_so(parsed, include_out_of_stock))]
        if ignored:
            names = ", ".join(refs.NAMED_FACETS.get(facet, facet) for facet in ignored)
            raise FlipkartBadRequest(f"Flipkart has no such filter for this list: {names}. "
                                     "The `filters` of a result page name the ones it has.")
    return {
        "query": query,
        "category": _category_of(parsed, category),
        "category_path": parsed["parent_categories"] or None,
        "sort": _SORT_NAMES.get(sort, sort),
        "title": parsed["title"],
        "view": parsed["view"],
        "message": parsed["message"],
        "products": parsed["products"],
        "categories": parsed["categories"] or None,
        "filters": parsed["filters"] or None,
        "pagination": _pagination(parsed, page),
    }


# ---- products/search, categories/products --------------------------------------------

def products_search(query, category=None, page=1, sort=None, min_price=None, max_price=None, brand=None,
                    min_rating=None, min_discount=None, f_assured=None, include_out_of_stock=None, filters=None):
    """A keyword search, optionally inside one category."""
    return _listing(query, category, page, sort, min_price, max_price, brand, min_rating, min_discount, f_assured,
                    include_out_of_stock, filters)


def categories_products(category, page=1, sort=None, min_price=None, max_price=None, brand=None, min_rating=None,
                        min_discount=None, f_assured=None, include_out_of_stock=None, filters=None):
    """The products of one category."""
    answer = _listing(None, category, page, sort, min_price, max_price, brand, min_rating, min_discount, f_assured,
                      include_out_of_stock, filters)
    answer.pop("query")
    return answer


# ---- categories/list -----------------------------------------------------------------

def _categories_list(category):
    parsed = _list_page(list_uri(None, category), 1)
    if not parsed["is_known"]:
        raise FlipkartNotFound(f"category {category} not found")
    path = parsed["parent_categories"]
    own = _category_of(parsed, category) if category else None
    return {
        "category": own,
        "parents": [c for c in path if not own or c["id"] != own["id"]] or None,
        "categories": parsed["categories"],
    }


def categories_list(category=None):
    """The top categories, or the categories under one."""
    return cached_call("flipkart.categories", {"category": category}, _categories_list, ttl.CATEGORIES_CACHE)


# ---- the product record (shared) -----------------------------------------------------

def _summary_card(pid):
    products, _ = parsers.parse_summary(fetch_summary([pid]), [pid])
    return products[0] if products else None


def _fetch_product_record(product):
    record = parsers.parse_product(fetch_product(product))
    if record is None or not record.get("id"):
        raise FlipkartNotFound(f"product {product} not found")
    # Asked by pid alone, the page echoes the link it was asked with: the
    # product's own link, item id and subtitle come from its card.
    card = fanout.soft(lambda: _summary_card(record["id"]), None, (FlipkartUpstreamError,))() or {}
    for key in ("item_id", "link", "share_link"):
        if card.get(key) and (not record.get(key) or "/x/p/" in str(record.get(key))):
            record[key] = card[key]
    if not record.get("link"):
        record["link"] = refs.product_link(record["id"])
    record["subtitle"] = card.get("subtitle")
    record["category"] = card.get("category")
    record["key_specs"] = card.get("key_specs") or None
    return record


def _record(product):
    return cached_call("flipkart.product", {"product": product}, _fetch_product_record, ttl.PRODUCT_CACHE)


def _pid(product):
    """The pid of a resolved product ref: itself, or the one its page names
    when the caller's link carried only an item id."""
    return _record(product)["id"] if refs.is_item_id(product) else product


_DETAILS_ORDER = ("id", "item_id", "listing_id", "title", "short_title", "subtitle", "brand", "brand_link", "link",
                  "share_link", "category_id", "category", "breadcrumbs", "description", "highlights", "key_specs",
                  "key_attributes", "images", "videos", "images_count", "videos_count", "pricing", "rating",
                  "questions_count", "answers_count", "offers_count")


def products_details(product):
    """One product in full: everything its page shows."""
    record = _record(product)
    ordered = {key: record.get(key) for key in _DETAILS_ORDER}
    ordered.update({key: value for key, value in record.items() if key not in ordered})
    return ordered


# ---- products/reviews ----------------------------------------------------------------

def _products_reviews(product, page, sort):
    parsed = parsers.parse_reviews(fetch_reviews(product, sort, page))
    return {
        "product_id": parsed["product_id"] or product,
        "sort": _REVIEW_SORT_NAMES.get(sort, sort),
        "rating": parsed["rating"],
        "reviews": parsed["reviews"],
        # The site publishes how many reviews a product has, never how many
        # it will serve (at most 20 pages per sort order), so no total here.
        "pagination": {"page": page, "items_per_page": refs.REVIEWS_PER_PAGE,
                       "has_next": bool(parsed["has_more"]) and page < refs.MAX_REVIEWS_PAGE,
                       "total_pages": None, "total_count": None},
    }


def products_reviews(product, page=1, sort=None):
    data = {"product": _pid(product), "page": page, "sort": sort or refs.REVIEW_SORTS["most_helpful"]}
    return cached_call("flipkart.reviews", data, _products_reviews, ttl.REVIEWS_CACHE)


# ---- products/offers -----------------------------------------------------------------

def _products_offers(product, pincode):
    parsed = parsers.parse_offers(fetch_sellers(product, pincode), with_business=config.FLIPKART_SELLER_BUSINESS_DETAILS)
    if not parsed["product"] and not parsed["offers"]:
        raise FlipkartNotFound(f"product {product} not found")
    return {"product": parsed["product"], "pincode": pincode, "offers": parsed["offers"]}


def products_offers(product, pincode=None):
    data = {"product": _pid(product), "pincode": pincode}
    return cached_call("flipkart.offers", data, _products_offers, ttl.OFFERS_CACHE)


# ---- products/bulk -------------------------------------------------------------------

def _products_bulk(products):
    pids = refs.split_products(products)
    rows, missing = parsers.parse_summary(fetch_summary(pids), pids)
    if not rows:
        raise FlipkartNotFound("none of these products was found: " + ", ".join(pids[:5]) + (" ..." if len(pids) > 5 else ""))
    return {"products": rows, "not_found": missing or None}


def products_bulk(products):
    pids = []
    for ref in refs.split_products(products):
        pid = _pid(ref)
        if pid not in pids:
            pids.append(pid)
    return cached_call("flipkart.bulk", {"products": ",".join(pids)}, _products_bulk, ttl.BULK_CACHE)


# ---- products/variants ---------------------------------------------------------------

def _products_variants(product):
    parsed = parsers.parse_variants(fetch_swatch(product), product)
    if parsed is None:
        # No variants and an unknown product answer alike; the card tells them apart.
        if _summary_card(product) is None:
            raise FlipkartNotFound(f"product {product} not found")
        parsed = {"attributes": [], "variants": []}
    return {"product_id": product, **parsed}


def products_variants(product):
    return cached_call("flipkart.variants", {"product": _pid(product)}, _products_variants, ttl.VARIANTS_CACHE)


# ---- products/compare ----------------------------------------------------------------

def _products_compare(products):
    pids = refs.split_products(products)
    return parsers.parse_compare(fetch_compare(pids), pids)


def products_compare(products):
    pids = []
    for ref in refs.split_products(products):
        pid = _pid(ref)
        if pid not in pids:
            pids.append(pid)
    if len(pids) < refs.MIN_COMPARE_PRODUCTS:
        raise FlipkartBadRequest("Give at least 2 different products to compare.")
    return cached_call("flipkart.compare", {"products": ",".join(pids)}, _products_compare, ttl.COMPARE_CACHE)


# ---- search/suggestions --------------------------------------------------------------

def _search_suggestions(query):
    return {"query": query, "suggestions": parsers.parse_suggestions(fetch_suggestions(query))}


def search_suggestions(**data):
    return cached_call("flipkart.suggestions", data, _search_suggestions, ttl.SUGGESTIONS_CACHE)

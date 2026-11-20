"""Raw JSON -> clean dicts for every /flipkart/* endpoint. Pure functions,
no I/O; every function takes the RESPONSE object of one API answer
(flipkart/fetch.py) and tolerates missing parts.

Fixtures (flipkart/fixtures/, captured 2026-11-19, raw and unedited):
  search_laptop.json                       a search, list view: 24 cards, 9 of them sponsored, 30 filters
  search_laptop_brand_hp.json              the same search with the brand filter applied
  search_past_the_cap.json                 page 50 of it: past the 1,000 products the site serves
  search_no_results.json                   a search that matches nothing (the EMPTY_SEARCH widget)
  categories_root.json                     the empty search: grid view, 40 cards, the 45 top categories
  category_mobiles.json                    a leaf category (tyy,4io)
  category_digital_products.json           a parent category (kym) with its 3 children
  category_unknown.json                    a category id the site does not know
  product_MOBHQV9YCUG4ZQZK.json            a phone: ratings, variants, seller, 100+ specifications
  product_COMHRZ9YFGRPYRMY_sparse.json     a laptop without ratings, breadcrumb or variants
  product_TSHHR7ZTTY2XHUCF_fashion.json    a T-shirt: description, sizes, key attributes
  product_unknown.json                     the empty shell the site answers for an unknown pid
  reviews_MOBHQV9YCUG4ZQZK.json            10 reviews, most helpful first
  reviews_MOBHQV9YCUG4ZQZK_page_15_partial.json   a late page: 3 reviews
  reviews_none.json                        a product without reviews
  reviews_past_end.json                    page 400: no reviews, no more pages
  sellers_ACCGEEJX6BSRRG7V.json            a pen drive two sellers offer
  sellers_ACCGEEJX6BSRRG7V_pincode_560001.json    the same for a pincode: one seller, a delivery date
  summary_two_products.json                the cards of two pids
  summary_unknown_and_known.json           an unknown pid is left out
  summary_unknown.json                     nothing known: {}
  variants_MOBHQV9YCUG4ZQZK.json           5 colours x 2 storages
  variants_none.json                       a product without variants
  compare_two_phones.json                  two phones side by side
  compare_fashion_no_features.json         a T-shirt: the summary without any comparable feature
  suggestions_iphone.json / suggestions_none.json
  error_*.json                             the API's error bodies (fetch.py reads them)

Lists (search, category) arrive as "slots", each holding one widget:
PRODUCT_SUMMARY (the cards), FILTERS, FILTER_SORT_OPTIONS (total, sort
options, breadcrumbs), PAGINATION_BAR, EMPTY_SEARCH. The product page is a
tree of named screen components (label_0, rpd_specifications_grid_layout_1,
...): the name before the number says what a component is, the number
varies from product to product, so everything here is found by name.

Prices are whole rupees. Pictures are templates ({@width}/{@height},
q={@quality}) filled by refs.image. Review dates are relative on the site
("3 months ago") and are passed on as written.
"""
import re
from datetime import datetime, timezone
from urllib.parse import unquote_plus

from flipkart import refs
from scraper_utils.text import clean, multiline
from scraper_utils.values import as_dict, as_list, g, number, to_int
from scraper_utils.values import rating as _stars

CURRENCY = "INR"
_ZERO_WIDTH_RE = re.compile(r"[​‌‍﻿]")
_PERCENT_RE = re.compile(r"^[^\d]{0,2}(\d{1,3})\s*%$")
_SCORE_RE = re.compile(r"^\d(\.\d+)?$")
_TENURE_RE = re.compile(r"(\d+)\+?\s*years?\s+with\s+Flipkart", re.I)
_SELLER_PREFIX_RE = re.compile(r"^(Fulfilled by|Seller:|Sold by)\s*", re.I)
_UNITS = {"k": 1_000, "l": 100_000, "lakh": 100_000, "cr": 10_000_000, "crore": 10_000_000}
_SHORT_COUNT_RE = re.compile(r"^([\d,]+(?:\.\d+)?)\s*(k|l|lakh|cr|crore)?\+?$", re.I)


# ---- small helpers -------------------------------------------------------------------

def _text(value):
    """A clean one-line string; None for blanks and for the site's 'NA'."""
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if isinstance(v, (str, int, float)) and str(v).strip())
    if not isinstance(value, str):
        return None
    out = clean(_ZERO_WIDTH_RE.sub("", value))
    return None if out in (None, "NA", "N/A") else out


def _long_text(value):
    if isinstance(value, list):
        value = "\n".join(str(v) for v in value if isinstance(v, str))
    if not isinstance(value, str):
        return None
    out = multiline(_ZERO_WIDTH_RE.sub("", value))
    return None if out in (None, "NA", "N/A") else out


def _amount(price):
    """{value, decimalValue, currency} -> rupees as a number; None when absent."""
    price = as_dict(price)
    amount = number(price.get("decimalValue"))
    if amount is None:
        amount = number(price.get("value"))
    return amount if amount is not None and amount >= 0 else None


def _iso_from_ms(epoch_ms):
    """Epoch milliseconds -> 'YYYY-MM-DDTHH:MM:SSZ'; None for junk."""
    ms = number(epoch_ms)
    if not ms or ms <= 0:
        return None
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return None


def _breakup(counts):
    """[n1, n2, n3, n4, n5] (1 to 5 stars) -> [{stars, count}], 5 first."""
    counts = as_list(counts)
    if len(counts) != 5 or not any(counts):
        return None
    return [{"stars": stars, "count": to_int(counts[stars - 1])} for stars in (5, 4, 3, 2, 1)]


def _rating(value):
    """The site's RatingValue -> {average, count, review_count, breakup}."""
    value = as_dict(value)
    count = to_int(value.get("count") if value.get("count") is not None else value.get("ratingCount"))
    return {
        "average": _stars(value.get("average")),
        "count": count,
        "review_count": to_int(value.get("reviewCount")),
        "breakup": _breakup(value.get("breakup") or value.get("histogram") or value.get("ratingHistogram")),
    }


def _short_count(text):
    """'1.8L+' / '25K' / '1,234' -> the number it stands for (lakh and
    crore included); None when it is not a count."""
    match = _SHORT_COUNT_RE.match((text or "").strip())
    if not match:
        return None
    base = number(match.group(1))
    if base is None:
        return None
    return int(round(base * _UNITS.get((match.group(2) or "").lower(), 1)))


def _images(items):
    out = []
    for item in as_list(items):
        link = refs.image(item.get("url") if isinstance(item, dict) else item)
        if link and link not in out:
            out.append(link)
    return out


# ---- a product card (search, category, bulk) -----------------------------------------

def _price_rows(prices):
    rows = []
    for price in as_list(prices):
        if not isinstance(price, dict):
            continue
        rows.append({"name": _text(price.get("name")), "type": _text(price.get("priceType")),
                     "amount": _amount(price), "discount_percent": to_int(price.get("discount"))})
    return rows or None


def parse_pricing(pricing):
    """The site's ListingPriceValue -> {price, mrp, ...} in rupees."""
    pricing = as_dict(pricing)
    final = as_dict(pricing.get("finalPrice"))
    mrp = pricing.get("mrp")
    rows = _price_rows(pricing.get("prices"))
    mrp = _amount(mrp) if isinstance(mrp, dict) else number(mrp)
    if mrp is None:
        mrp = next((row["amount"] for row in rows or [] if row["type"] == "MRP"), None)
    return {
        "price": _amount(final),
        "mrp": mrp,
        "discount_percent": to_int(pricing.get("totalDiscount")),
        "discount_amount": number(pricing.get("discountAmount")),
        "currency": final.get("currency") or CURRENCY,
        "delivery_charge": _amount(pricing.get("deliveryCharge")),
        "price_type": _text(pricing.get("listingPriceType")),
        "savings_text": _text(pricing.get("finalSavingsText")),
        # plusPriceInfo is a line of text under the price, not a price ("1 year warranty by Samsung")
        "note": " ".join(_snippet_texts([pricing.get("plusPriceInfo")])) or None,
        "prices": rows,
    }


def _snippet_texts(snippets):
    out = []
    for snippet in as_list(snippets):
        for part in as_list(as_dict(snippet).get("data")):
            text = _text(g(part, "value", "text", default=None))
            if text and text not in out:
                out.append(text)
    return out


def _offer_tags(tags):
    out = []
    for tag in as_list(tags):
        if not isinstance(tag, dict):
            continue
        out.append({"name": _text(tag.get("offerTag")), "type": _text(tag.get("offerType")),
                    "amount": _amount(tag.get("detailTag"))})
    return out or None


def _card_videos(videos):
    out = []
    for video in as_list(videos):
        video = as_dict(video)
        video_id, provider = _text(video.get("videoId")), (_text(video.get("videoProvider")) or "").lower()
        if not video_id:
            continue
        link = f"https://www.youtube.com/watch?v={video_id}" if provider == "youtube" else refs.absolute(video.get("url"))
        out.append({"id": video_id, "provider": provider or None, "link": link})
    return out or None


def parse_card(value, card=None):
    """One ProductSummaryValue (and the card around it in a list) -> a product row."""
    value, card = as_dict(value), as_dict(card)
    titles = as_dict(value.get("titles"))
    analytics = as_dict(value.get("analyticsData"))
    availability = as_dict(value.get("availability"))
    state = _text(availability.get("displayState"))
    base_url = value.get("baseUrl")
    tags = [as_dict(t).get("type") for t in as_list(value.get("productCardTagDetails"))]
    return {
        "id": _text(value.get("id")),
        "item_id": (_text(value.get("itemId")) or "").lower() or refs.item_id_of_link(base_url),
        "listing_id": _text(value.get("listingId")),
        "title": _text(titles.get("title")),
        "subtitle": _text(titles.get("subtitle")),
        "brand": _text(value.get("productBrand")) or _text(titles.get("superTitle")),
        "link": refs.clean_product_link(base_url),
        "share_link": refs.absolute(value.get("smartUrl")),
        "category": {
            "vertical": _text(value.get("vertical")),
            "name": _text(analytics.get("category")),
            "sub_category": _text(analytics.get("subCategory")),
            "super_category": _text(analytics.get("superCategory")),
            "product_type": _text(analytics.get("vertical")),
        },
        "pricing": parse_pricing(value.get("pricing")),
        "rating": _rating(value.get("rating")) if value.get("rating") else None,
        "key_specs": [t for t in (_text(s) for s in as_list(value.get("keySpecs"))) if t],
        "more_specs": [t for t in (_text(s) for s in as_list(value.get("minKeySpecs"))) if t] or None,
        "images": _images(g(value, "media", "images", default=None)),
        "videos": _card_videos(g(value, "media", "videos", default=None)),
        "availability": state.lower() if state else None,
        "is_in_stock": (state == "IN_STOCK") if state else None,
        "is_f_assured": "F_ASSURED" in tags,
        "is_sponsored": bool(card.get("adInfo")) if card else None,
        "warranty_summary": _text(value.get("warrantySummary")),
        "max_order_quantity": to_int(value.get("maxOrderQuantityAllowed")) or None,
        "badge": _text(g(card, "spotlight", "value", "text", default=None)),
        "exclusive_tag": _text(value.get("exclusiveTag")),
        "sale_tag": _text(value.get("primarySaleTag")),
        "tags": (_snippet_texts(card.get("snippets")) + [t for t in (_text(x) for x in as_list(value.get("tags"))) if t]) or None,
        "offer_tags": _offer_tags(value.get("offerTags")),
        "pricing_notes": [t for t in (_text(x) for x in as_list(value.get("pricingAid"))) if t] or None,
    }


# ---- a list page (search, category) --------------------------------------------------

def _widgets(raw, kind):
    return [as_dict(slot.get("widget")) for slot in as_list(as_dict(raw).get("slots"))
            if isinstance(slot, dict) and as_dict(slot.get("widget")).get("type") == kind]


def _widget_data(raw, kind):
    widgets = _widgets(raw, kind)
    return as_dict(widgets[0].get("data")) if widgets else {}


def _facet_value(token):
    """'facets.brand%5B%5D=Core+i9' -> 'Core i9': what the filter param takes."""
    if not isinstance(token, str) or "=" not in token:
        return None
    return unquote_plus(token.split("=", 1)[1]) or None


def _facet_values(facet):
    seen, out = set(), []
    for group in as_list(facet.get("values")):
        group = as_dict(group)
        inner = group.get("values") if group.get("type") != "range" else None
        for value in as_list(inner):
            value = as_dict(value)
            token = g(value, "resource", "params", default=None)
            if not token or token in seen:
                continue
            seen.add(token)
            out.append({"name": _text(value.get("title")), "value": _facet_value(token),
                        "count": to_int(value.get("count")),
                        "is_selected": bool(g(value, "resource", "selected", default=False))})
    return out


def _price_facet(facet):
    for group in as_list(facet.get("values")):
        group = as_dict(group)
        if group.get("type") != "range":
            continue
        steps = [to_int(v.get("key")) for v in as_list(group.get("values"))
                 if isinstance(v, dict) and str(v.get("key")).isdigit()]
        selected = as_dict(group.get("selectedRange"))
        low, high = g(selected, "from", "key", default=None), g(selected, "to", "key", default=None)
        return {"steps": steps,
                "selected_min": to_int(low) if str(low).isdigit() else None,
                "selected_max": to_int(high) if str(high).isdigit() else None,
                "is_selected": bool(g(group, "resource", "selected", default=False))}
    return None


def _filters(facet_response):
    out = []
    for facet in as_list(as_dict(facet_response).get("facets")):
        facet = as_dict(facet)
        facet_id = _text(facet.get("id"))
        if not facet_id:
            continue
        if facet_id == refs.FACET_PRICE:
            out.append({"id": facet_id, "name": "Price", "type": "range", "param": refs.NAMED_FACETS[facet_id],
                        "range": _price_facet(facet), "values": None})
            continue
        out.append({"id": facet_id, "name": _text(facet.get("title")), "type": "choice",
                    "param": refs.NAMED_FACETS.get(facet_id, "filters"), "range": None,
                    "values": _facet_values(facet)})
    return out


def _category_rows(rows, with_children=True):
    out = []
    for row in as_list(rows):
        row = as_dict(row)
        category = refs.category_id_of(row.get("id")) or refs.category_id_of(row.get("uri"))
        if not category:                     # a wrapper that only groups children
            out.extend(_category_rows(row.get("child"), with_children))
            continue
        item = {"id": category, "name": _text(row.get("title")), "link": refs.category_link(category, row.get("uri")),
                "product_count": to_int(row.get("totalProduct")) or None}
        if with_children:
            item["children"] = _category_rows(row.get("child")) or None
        out.append(item)
    return out


def _breadcrumbs(crumbs):
    out = []
    for crumb in as_list(crumbs):
        crumb = as_dict(crumb)
        name, url = _text(crumb.get("title")), crumb.get("url")
        if not name or url == "/":
            continue
        category = refs.category_id_of(url)
        out.append({"name": name, "category_id": category,
                    "link": refs.category_link(category, url) if category else refs.absolute(url)})
    return out


def _sort_options(options):
    out = []
    for option in as_list(options):
        token = g(option, "action", "params", "value", default=None)
        if token:
            out.append({"value": token, "name": _text(g(option, "value", "title", default=None)),
                        "is_selected": bool(g(option, "value", "selected", default=False))})
    return out


_PLACEHOLDER_TITLES = ("search browse page desktop",)


def _page_title(value):
    title = _text(value)
    return None if title and title.lower() in _PLACEHOLDER_TITLES else title


def parse_list(raw):
    """One result page of a search or a category.

    `is_known` is False when the answer carries no filters at all: the site's
    answer for a category id it does not know (a page past the end of a real
    list still carries the filters)."""
    raw = as_dict(raw)
    page_data = as_dict(raw.get("pageData"))
    header = _widget_data(raw, "FILTER_SORT_OPTIONS")
    facet_response = as_dict(g(_widget_data(raw, "FILTERS"), "filters", "facetResponse", default=None))
    empty = _widget_data(raw, "EMPTY_SEARCH")
    products = []
    for widget in _widgets(raw, "PRODUCT_SUMMARY"):
        for card in as_list(g(widget, "data", "products", default=None)):
            value = g(card, "productInfo", "value", default=None)
            if isinstance(value, dict) and value.get("id"):
                products.append(parse_card(value, card))
    for position, product in enumerate(products, 1):
        product["position"] = position
    start, end = to_int(header.get("productStartIndex")), to_int(header.get("productEndIndex"))
    applied = as_dict(facet_response.get("filtersApplied"))
    snippet = as_dict(g(page_data, "pageContext", "snippetContext", default=None))
    parents = _category_rows(facet_response.get("parentMetaInfoList"), with_children=False)
    for parent in parents:
        parent.pop("product_count", None)
    return {
        "title": _text(header.get("title")) or _page_title(page_data.get("pageTitle")),
        "query": _text(header.get("query")) or _text(empty.get("query")),
        "total_count": to_int(header.get("totalProducts")),
        "first_position": start,
        "last_position": end,
        "view": _text(snippet.get("layout")),
        "has_more": bool(page_data.get("hasMorePages")),
        "is_known": bool(facet_response) or bool(empty) or bool(products),
        "is_empty_search": bool(empty),
        "message": _text(" ".join(t for t in (empty.get("title"), empty.get("subTitle")) if t)) if empty else None,
        "category_id": refs.category_id_of(snippet.get("storePath")),
        "parent_categories": parents,
        "categories": _category_rows(facet_response.get("storeMetaInfoList")),
        "breadcrumbs": _breadcrumbs(header.get("breadCrumbs")),
        "sort_options": _sort_options(header.get("sortOptions")),
        "filters": _filters(facet_response),
        "applied_filter_ids": sorted({f.get("id") for f in as_list(applied.get("selectedFacets"))
                                      if isinstance(f, dict) and f.get("id")}),
        "products": products,
    }


# ---- the product page: a tree of named components ------------------------------------

_SKIP_KEYS = {"tracking", "trackingData", "widgetTracking", "omnitureData", "customTrackingEvents"}


def _is_named(key, prefix):
    if key == prefix:
        return True
    return key.startswith(prefix + "_") and key[len(prefix) + 1:].isdigit()


def _find(node, prefix):
    """Every component named `prefix` (or `prefix_<n>`) in the tree, in
    document order; a component found inside another one is listed too."""
    out = []

    def walk(item):
        if isinstance(item, dict):
            for key, value in item.items():
                if key in _SKIP_KEYS:
                    continue
                if _is_named(key, prefix):
                    out.append(value)
                walk(value)
        elif isinstance(item, list):
            for value in item:
                walk(value)
    walk(node)
    return out


def _inner(component):
    """The content of a component: its `value` object."""
    component = as_dict(component)
    value = component.get("value")
    return value if isinstance(value, dict) else component


def _label_text(component):
    """The text of one label component (a string or a list of strings); a
    label with one text per state gives the first."""
    inner = _inner(component)
    for key in ("text", "prependingText"):
        if inner.get(key):
            return inner.get(key)
    for state in inner.values():
        text = g(state, "value", "text", default=None) if isinstance(state, dict) else None
        if text:
            return text
    return None


def _labels(component):
    """The texts of a component's own labels, by label number."""
    labels = []
    for key, value in _inner(component).items():
        if _is_named(key, "label") and key != "label":
            text = _text(_label_text(value))
            if text:
                labels.append((int(key.rsplit("_", 1)[1]), text))
    return [text for _, text in sorted(labels)]


def _label(component, index):
    """The clean text of label_<index> of a component; None when absent."""
    return _text(_label_text(_inner(component).get(f"label_{index}")))


def _items(component, prefixes=("gridData", "horizontalListData", "scrollToListData", "multiMediaViewData")):
    """The rows of a component that holds a list (its first list child)."""
    for key, value in _inner(component).items():
        if any(_is_named(key, prefix) for prefix in prefixes):
            rows = value.get("value") if isinstance(value, dict) else value
            if isinstance(rows, list):
                return rows
    return []


def _all_texts(node):
    """Every text leaf of a tree, in document order, repeats dropped."""
    out = []

    def walk(item, key=None):
        if isinstance(item, dict):
            for k, v in item.items():
                if k not in _SKIP_KEYS:
                    walk(v, k)
        elif isinstance(item, list):
            for v in item:
                walk(v, key)
        elif isinstance(item, str) and key in ("text", "prependingText"):
            text = _text(item)
            if text and text not in out:
                out.append(text)
    walk(node)
    return out


def _first_url(node):
    def walk(item):
        if isinstance(item, dict):
            url = g(item, "action", "url", default=None)
            if isinstance(url, str) and url:
                return url
            for key, value in item.items():
                if key in _SKIP_KEYS:
                    continue
                found = walk(value)
                if found:
                    return found
        elif isinstance(item, list):
            for value in item:
                found = walk(value)
                if found:
                    return found
        return None
    return walk(node)


def _first_image(node):
    def walk(item):
        if isinstance(item, dict):
            url = item.get("dynamicImageUrl")
            if isinstance(url, str) and url:
                return url
            for key, value in item.items():
                if key in _SKIP_KEYS or key == "action":
                    continue
                found = walk(value)
                if found:
                    return found
        elif isinstance(item, list):
            for value in item:
                found = walk(value)
                if found:
                    return found
        return None
    return walk(node)


def _page_widgets(raw):
    """{widgetName: [the widget's component tree, ...]} of a product page."""
    out = {}
    for slot in as_list(as_dict(raw).get("slots")):
        widget = as_dict(as_dict(slot).get("widget"))
        name = widget.get("widgetName")
        if name:
            out.setdefault(name, []).append(as_dict(as_dict(widget.get("data")).get("dlsData")))
    return out


def _trees(widgets, *names, prefix=None):
    out = []
    for name, trees in widgets.items():
        if name in names or (prefix and name.startswith(prefix)):
            out.extend(trees)
    return out


_NO_VALUE = ("none", "na", "n/a", "-")


def _name_value_rows(rows):
    """[{name, value}] of a grid's rows. A row the site fills with a
    placeholder ("None", "NA") keeps its name and gets a null value."""
    out = []
    for row in rows:
        labels = _inner(row)
        raw_value = _label_text(labels.get("label_1"))
        name, value = _label(row, 0), _text(raw_value)
        if value and value.lower() in _NO_VALUE:
            value = None
        if name and (value or raw_value):
            out.append({"name": name, "value": value})
    return out


def _specifications(trees):
    for tree in trees:
        groups = []
        for layout in _find(tree, "rpd_specifications_grid_layout"):
            for item in _items(layout):
                rows = []
                for grid in _find(item, "rpd_grid"):
                    rows.extend(_name_value_rows(_items(grid)))
                if rows:
                    groups.append({"name": _label(item, 0), "specifications": rows})
            if groups:
                return groups
    return None


def _description(trees):
    for tree in trees:
        for item in _find(tree, "rpd_description_item"):
            text = _long_text(_label_text(_inner(item).get("label_0")))
            if text:
                return text
    return None


def _warranty(trees):
    for tree in trees:
        for item in _find(tree, "rpd_warranty_item"):
            name, value = _label(item, 0), _label(item, 1)
            if value:
                return value if not name or "warranty" in name.lower() else f"{name}: {value}"
    return None


_MAKER_KEYS = (("generic name", "generic_name"), ("country of origin", "country_of_origin"),
               ("manufacturer", "manufacturer"), ("importer", "importer"), ("packer", "packer"))


def _manufacturing(trees):
    for tree in trees:
        for layout in _find(tree, "rpd_manufacture_layout"):
            rows = _name_value_rows(_find(layout, "default_fk_pp_rpd_header_body"))
            if not rows:
                continue
            out = {key: None for _, key in _MAKER_KEYS}
            other = []
            for row in rows:
                key = next((key for words, key in _MAKER_KEYS if words in row["name"].lower()), None)
                if key and out[key] is None:
                    out[key] = row["value"]
                elif not key:
                    other.append(row)
            out["other"] = other or None
            return out
    return None


def _highlights(trees):
    out = []
    for tree in trees:
        for listing in _find(tree, "product-highlight-list"):
            for item in _items(listing):
                for card in _find(item, "highlight-card"):
                    text = _label(card, 0)
                    if text and text not in out:
                        out.append(text)
    return out or None


def _key_attributes(trees):
    for tree in trees:
        for grid in _find(tree, "product-details-grid"):
            rows = _name_value_rows(_items(grid))
            if rows:
                return rows
    return None


def _gallery(trees):
    out = []
    for tree in trees:
        for viewer in _find(tree, "multiMediaViewData"):
            for item in (viewer.get("value") if isinstance(viewer, dict) else viewer) or []:
                link = refs.image(_first_image(item))
                if link and link not in out:
                    out.append(link)
    return out


_YOUTUBE_ID_RE = re.compile(r"youtube\.com/embed/([A-Za-z0-9_-]{6,})")


def _videos(trees):
    """The videos of the gallery (the site embeds YouTube), as the cards list them."""
    out = []
    for tree in trees:
        for player in _find(tree, "fkYoutubeData"):
            url = g(_inner(player), "selected", "value", "url", default=None) or _inner(player).get("url")
            match = _YOUTUBE_ID_RE.search(url) if isinstance(url, str) else None
            if match and not any(v["id"] == match.group(1) for v in out):
                out.append({"id": match.group(1), "provider": "youtube",
                            "link": f"https://www.youtube.com/watch?v={match.group(1)}"})
    return out or None


def _share_link(trees):
    for tree in trees:
        for share in _find(tree, "default_fk_pp_multimedia_share"):
            url = g(_inner(share), "box_0", "action", "params", "data", "url", default=None)
            if isinstance(url, str) and url.startswith("http"):
                return url.split("&_refId=")[0].split("?_refId=")[0]
    return None


def _crumbs(trees):
    out = []
    for tree in trees:
        for row in _items(tree, ("horizontalListData",)):
            url = _first_url(row)
            name = next(iter(_labels(row)[::-1]), None)
            names = [t for t in _labels(row) if t != "/"]
            name = names[0] if names else None
            if not name or not url or url == "/":
                continue
            category = refs.category_id_of(url)
            link = refs.category_link(category, url) if category else refs.absolute(url)
            if not any(c["link"] == link for c in out):
                out.append({"name": name, "category_id": category, "link": link})
        if out:
            return out
    return out


def _seller(trees, seller_id):
    out = {"id": seller_id, "name": None, "rating": None, "years_on_flipkart": None, "products_sold": None,
           "products_sold_text": None, "quality_score_percent": None, "speed_score_percent": None}
    for tree in trees:
        for title in _find(tree, "default_fk_pp_atlas_seller_details_seller_title"):
            labels = _labels(title)
            out["name"] = out["name"] or _label(title, 0)
            for text in labels:
                if out["rating"] is None and _SCORE_RE.match(text):
                    out["rating"] = number(text)
                tenure = _TENURE_RE.search(text)
                if tenure and out["years_on_flipkart"] is None:
                    out["years_on_flipkart"] = int(tenure.group(1))
        for score in _find(tree, "default_fk_pp_atlas_seller_details_score"):
            value, name = _label(score, 0), (_label(score, 1) or "").lower()
            if not value:
                continue
            if "sold" in name and out["products_sold_text"] is None:
                out["products_sold_text"], out["products_sold"] = value, _short_count(value)
            elif "quality" in name and out["quality_score_percent"] is None:
                out["quality_score_percent"] = to_int(value.rstrip("%"))
            elif "speed" in name and out["speed_score_percent"] is None:
                out["speed_score_percent"] = to_int(value.rstrip("%"))
    if out["name"] is None or out["rating"] is None or out["years_on_flipkart"] is None:
        for tree in trees:
            for key in ("default_fk_pp_delivery_widget_seller", "default_fk_pp_delivery_widget_seller_v2"):
                for block in _find(tree, key):
                    for text in _labels(block):
                        if out["name"] is None and _SELLER_PREFIX_RE.match(text):
                            out["name"] = _SELLER_PREFIX_RE.sub("", text) or None
                        elif out["rating"] is None and _SCORE_RE.match(text):
                            out["rating"] = number(text)
                        tenure = _TENURE_RE.search(text)
                        if tenure and out["years_on_flipkart"] is None:
                            out["years_on_flipkart"] = int(tenure.group(1))
    return out if (out["id"] or out["name"]) else None


def _policies(trees):
    out = []
    for tree in trees:
        grids = [tree] + _find(tree, "default_fk_pp_trust_shield_bottomsheet_flipkart_promises_policies")
        for grid in grids:
            for row in _items(grid, ("gridData",)):
                text = _label(row, 0)
                if text and text not in out:
                    out.append(text)
    return out or None


def _variant_options(trees, current):
    """The other variants a product page links to (its colour, storage and
    size pickers): one row per pid, or per label for a picker without links."""
    out = []
    for tree in trees:
        for holder in _find(tree, "horizontalListData") + _find(tree, "scrollToListData"):
            for row in (holder.get("value") if isinstance(holder, dict) else holder) or []:
                url = _first_url(row)
                pid = refs.pid_of_link(url)
                labels = [t for t in _labels(row) if not _PERCENT_RE.match(t) and not t.startswith("₹")
                          and not re.match(r"^[\d,]+$", t)]
                label = labels[0] if labels else None
                picture = refs.image(_first_image(row))
                if not pid and not label:
                    continue
                known = next((o for o in out if (pid and o["id"] == pid) or (not pid and not o["id"] and o["label"] == label)), None)
                if known:
                    known["label"] = known["label"] or label
                    known["image"] = known["image"] or picture
                    continue
                out.append({"id": pid, "label": label, "link": refs.clean_product_link(url) if pid else None,
                            "image": picture, "is_selected": (pid == current) if pid else None})
    return out or None


def _size_chart_link(trees):
    for tree in trees:
        for header in _find(tree, "selector-header"):
            for box in _find(header, "box"):
                url = g(box, "action", "params", "url", default=None) or g(box, "action", "url", default=None)
                if isinstance(url, str) and "sizechart" in url:
                    return refs.absolute(url)
    return None


def _discount_percent(trees):
    for tree in trees:
        for block in _find(tree, "price_description"):
            for text in _all_texts(block):
                match = _PERCENT_RE.match(text)
                if match:
                    return int(match.group(1))
    return None


def _aspects(parameters):
    out = []
    for item in as_list(parameters):
        item = as_dict(item)
        name, value = _text(item.get("parameter")), item.get("rating")
        if not name:
            continue
        score = number(value)
        out.append({"name": name, "rating": score, "sentiment": None if score is not None else (_text(value) or "").lower() or None})
    return out or None


def parse_product(raw):
    """A product page -> the product in full; None for the empty shell the
    site answers when it does not know the pid (no listing, a blank title)."""
    raw = as_dict(raw)
    page_data = as_dict(raw.get("pageData"))
    context = as_dict(page_data.get("pageContext"))
    psi = as_dict(g(context, "fdpEventTracking", "events", "psi", default=None))
    widgets = _page_widgets(raw)
    title_trees = _trees(widgets, "ATLAS_PRODUCT_TITLE")
    title = brand = brand_link = None
    for tree in title_trees:
        for block in _find(tree, "customEllipsisData"):
            title = title or _text(_inner(block).get("prependingText"))
        labels = [t for t in _labels(tree) if t.lower() != "visit store"]
        brand = brand or (labels[0] if labels else None)
        url = _first_url(tree)
        brand_link = brand_link or (refs.absolute(url) if url and "/store/" in url else None)
    pid = _text(context.get("productId")) or _text(psi.get("fsn"))
    listing = as_dict(psi.get("pls"))
    listing_id = _text(context.get("listingId")) or _text(listing.get("listingId"))
    if not listing_id and not title:
        return None
    brand = brand or _text(psi.get("bd"))
    if title and brand and not title.lower().startswith(brand.lower()):
        full_title = f"{brand} {title}"
    else:
        full_title = title
    seo = as_dict(g(page_data, "seoData", "seo", default=None))
    canonical = seo.get("canonical") if isinstance(seo.get("canonical"), str) else None
    item_id = refs.item_id_of_link(canonical)
    variants = _variant_options(_trees(widgets, prefix="ATLAS_SWATCH") + _trees(widgets, "ATLAS_COMPOSED_SWATCH"), pid)
    own = next((v["link"] for v in variants or [] if v["id"] == pid and v["link"]), None)
    if canonical and item_id:
        link = canonical.split("?")[0] + (f"?pid={pid}" if pid else "")
    else:                       # asked by pid alone: the page echoes the link it was asked with
        link, item_id = own, refs.item_id_of_link(own)
    ratings = as_dict(psi.get("pr"))
    price = as_dict(psi.get("ppd"))
    media = as_dict(psi.get("pas"))
    policy = as_dict(psi.get("pi"))
    flags = as_dict(psi.get("ma"))
    details = _trees(widgets, prefix="ATLAS_RICH_PRODUCT_DETAILS")
    state = _text(listing.get("availabilityStatus"))
    counts = [to_int(as_dict(c).get("ratingCount")) for c in sorted(
        (c for c in as_list(ratings.get("individualRatingsCount")) if isinstance(c, dict)),
        key=lambda c: to_int(c.get("ratingValue")) or 0)]
    rating_count = to_int(ratings.get("ratingsCount"))
    selling, final, mrp = number(price.get("fsp")), number(price.get("finalPrice")), number(price.get("mrp"))
    member = number(price.get("xtraSaverPrice"))
    return {
        "id": pid,
        "item_id": item_id,
        "listing_id": listing_id,
        "title": full_title,
        "short_title": title,
        "brand": brand,
        "brand_link": brand_link,
        "link": link,
        "share_link": _share_link(_trees(widgets, prefix="ATLAS_MULTIMEDIA")),
        "category_id": refs.category_id_of(g(context, "actionContext", "storePath", default=None)),
        "breadcrumbs": _crumbs(_trees(widgets, "ATLAS_BREADCRUMB")) or None,
        "description": _description(details),
        "highlights": _highlights(_trees(widgets, "ATLAS_PRODUCT_HIGHLIGHTS")),
        "key_attributes": _key_attributes(_trees(widgets, "ATLAS_PRODUCT_DETAILS")),
        "images": _gallery(_trees(widgets, prefix="ATLAS_MULTIMEDIA")),
        "videos": _videos(_trees(widgets, prefix="ATLAS_MULTIMEDIA")),
        "images_count": to_int(media.get("imagesCount")),
        "videos_count": to_int(media.get("videosCount")),
        "pricing": {
            "price": final,
            "mrp": mrp,
            "selling_price": selling,
            "discount_percent": _discount_percent(_trees(widgets, prefix="ATLAS_PRODUCT_PRICING_SUMMARY")),
            "currency": CURRENCY,
            "is_special_price": bool(price.get("isSpecialPrice")) if price else None,
            "member_price": member if member else None,
        } if price else None,
        "rating": {
            "average": _stars(ratings.get("rating")),
            "count": rating_count,
            "review_count": to_int(ratings.get("reviewsCount")),
            "breakup": _breakup(counts),
            "aspects": _aspects(ratings.get("parameterRating")),
        } if rating_count else None,
        "questions_count": to_int(media.get("questionsCount")),
        "answers_count": to_int(media.get("answersCount")),
        "offers_count": to_int(g(psi, "os", "offerCount", default=None)),
        "availability": state.lower() if state else None,
        "is_in_stock": bool(listing.get("isAvailable")) if listing else None,
        "is_buyable": (not g(psi, "nb", "isNonBuyable", default=False)) if psi else None,
        "is_pre_order": bool(listing.get("isPreBook")) if listing else None,
        "is_f_assured": bool(listing.get("isFA")) if listing else None,
        "is_fulfilled_by_flipkart": bool(listing.get("isFBF")) if listing else None,
        "has_gst_invoice": bool(listing.get("isGSTBillingAvailable")) if listing else None,
        "is_cod_available": bool(policy.get("isCODAvailable")) if policy else None,
        "has_no_cost_emi": bool(policy.get("isNoCostEmi")) if policy else None,
        "has_video": bool(flags.get("isVideoAvailable")) if flags else None,
        "return_policy": _text(policy.get("returnPolicy")),
        "policies": _policies(_trees(widgets, "ATLAS_PRODUCT_POLICIES", "ATLAS_TS_OUR_PROMISES")),
        "warranty_summary": _warranty(details),
        "specifications": _specifications(details),
        "manufacturing": _manufacturing(details),
        "seller": _seller(_trees(widgets, "ATLAS_DELIVERY", "ATLAS_DELIVERY_V2"), _text(listing.get("sellerId"))),
        "selected_variant": [{"name": _text(a.get("attributeName")), "value": _text(a.get("attributeValue"))}
                             for a in as_list(psi.get("swa")) if isinstance(a, dict)] or None,
        "variants": variants,
        "size_chart_link": _size_chart_link(_trees(widgets, prefix="ATLAS_SWATCH")),
    }


# ---- reviews -------------------------------------------------------------------------

def _review(component):
    value = as_dict(as_dict(component).get("value"))
    if not value.get("id"):
        return None
    location = as_dict(value.get("location"))
    url = value.get("url")
    variant = re.match(r"^/reviews/([A-Z0-9]{16})", url or "")
    properties = as_dict(value.get("reviewPropertyMap"))
    return {
        "id": _text(value.get("id")),
        "rating": to_int(value.get("rating")),
        "title": _text(value.get("title")),
        "text": _long_text(value.get("text")),
        "author": _text(value.get("author")),
        "is_verified_buyer": bool(value.get("certifiedBuyer") or properties.get("VERIFIED_PURCHASE") or properties.get("CERTIFIED_BUYER")),
        "posted_ago": _text(value.get("created")),
        "location": {"city": _text(location.get("city")), "state": _text(location.get("state"))} if location else None,
        "helpful_count": to_int(g(value, "upvote", "value", "count", default=value.get("helpfulCount"))),
        "unhelpful_count": to_int(g(value, "downvote", "value", "count", default=None)),
        "images": _images([g(i, "value", "imageURL", default=None) for i in as_list(value.get("images"))]),
        "reviewed_product_id": variant.group(1) if variant else None,
        "language": _text(g(component, "tracking", "reviewLanguage", default=None)),
        "link": refs.absolute(url),
    }


def parse_reviews(raw):
    """One page of a product's reviews, with the rating summary the page shows."""
    raw = as_dict(raw)
    page_data = as_dict(raw.get("pageData"))
    context = as_dict(page_data.get("pageContext"))
    reviews = []
    for kind in ("REVIEWS", "ASPECT_REVIEWS"):
        for widget in _widgets(raw, kind):
            for component in as_list(g(widget, "data", "renderableComponents", default=None)):
                review = _review(component)
                if review and not any(r["id"] == review["id"] for r in reviews):
                    reviews.append(review)
    summary = as_dict(g(_widget_data(raw, "RATING"), "rating", "value", default=None))
    feedback = {str(as_dict(f).get("feedbackPolarity")).lower(): to_int(as_dict(f).get("percent"))
                for f in as_list(summary.get("histogramFeedbackList"))}
    aspects = [_text(g(tab, "value", "name", default=None)) for tab in as_list(_widget_data(raw, "ASPECT_CARDS").get("aspectTabs"))
               if g(tab, "value", "id", default=None) != "overall"]
    rating = _rating(summary) if summary else None
    if rating:
        rating["positive_percent"] = feedback.get("positive")
        rating["negative_percent"] = feedback.get("negative")
        rating["aspects"] = [a for a in aspects if a] or None
        rating["review_images_count"] = next((to_int(g(c, "value", "additionalImageCount", default=None))
                                              for w in _widgets(raw, "REVIEW_IMAGES")
                                              for c in as_list(g(w, "data", "renderableComponents", default=None))
                                              if g(c, "value", "additionalImageCount", default=None)), None)
    return {
        "product_id": _text(context.get("productId")),
        "sort": (_text(context.get("sortOrder")) or "").lower() or None,
        "has_more": bool(page_data.get("hasMorePages")),
        "rating": rating,
        "reviews": reviews,
    }


# ---- offers (every seller of a product) ----------------------------------------------

def _callouts(offer):
    out = {"offers_count": None, "return_policy": None, "notes": []}
    for callout in as_list(offer.get("callOuts")) + as_list(offer.get("callOutsV2")):
        value = as_dict(as_dict(callout).get("value"))
        kind = value.get("type")
        if kind == "OfferCallout":
            out["offers_count"] = to_int(value.get("count"))
        elif kind == "ReturnsCallout":
            out["return_policy"] = {"name": _text(value.get("displayText")), "code": _text(value.get("calloutId")),
                                    "days": to_int(value.get("count")), "link": refs.absolute(value.get("pageLink"))}
        elif kind == "GenericCallout" and _text(value.get("title")):
            out["notes"].append(_text(value.get("title")))
    return out


def _delivery_option(option):
    option = as_dict(option)
    if not option:
        return None
    return {"text": _text(option.get("text")),
            "delivery_by": _iso_from_ms(option.get("deliveryTimeStamp")), "speed": _text(option.get("speed")),
            "charge": _amount(option.get("charge")), "is_faster": bool(option.get("fasterDelivery"))}


def _emi_plans(emi):
    out = []
    for plan in as_list(as_dict(emi).get("details")):
        plan = as_dict(plan)
        tenures = [{"months": to_int(t.get("tenure")), "installment": number(t.get("installment")),
                    "interest_rate": number(t.get("interestRate")), "bank_interest": number(t.get("bankInterest")),
                    "total_cost": number(t.get("totalCost"))}
                   for t in as_list(plan.get("tenures")) if isinstance(t, dict)]
        out.append({"bank": _text(plan.get("bankName")), "bank_code": _text(plan.get("bankCode")),
                    "type": _text(plan.get("emiType")), "tenures": tenures})
    return out or None


def _listing_offers(info):
    out = []
    for offer in as_list(as_dict(info).get("offers")):
        offer = as_dict(offer)
        out.append({"id": _text(offer.get("id")), "title": _text(offer.get("title")),
                    "description": _text(offer.get("description")), "type": _text(offer.get("identifier")),
                    "applies_to": _text(offer.get("appliedOn")),
                    "tags": [t for t in (_text(x) for x in as_list(offer.get("tags"))) if t] or None,
                    "link": refs.absolute(offer.get("offerBrowseUrl"))})
    return out or None


def _seller_business(info):
    """The seller's registered business as the offers answer carries it.
    The site's own pages do not show it (2026-11-19), so it is passed on
    only when the caller of parse_offers asks (config decides). The contact
    person's name in the same record is never passed on."""
    profile, address = as_dict(info.get("sellerProfileInfo")), as_dict(info.get("sellerPickupAddresses"))
    if not profile and not address:
        return None
    lines = [t for t in (_text(address.get("address_line1")), _text(address.get("address_line2")), _text(address.get("landmark"))) if t]
    pincode = _text(str(address.get("pincode") or profile.get("pincode") or ""))
    return {"name": _text(profile.get("business_name")), "address": ", ".join(lines) or None,
            "city": _text(address.get("city")) or _text(profile.get("city")), "state": _text(address.get("state")),
            "pincode": pincode}


def _since(info):
    """The day the seller went live on the site -> 'YYYY-MM-DD'."""
    for item in as_list(g(info, "sellerMetadata", "instance_list", default=None)):
        if as_dict(item).get("key") == "FIRST_LIVE_DATE":
            match = re.match(r"^(\d{4}-\d{2}-\d{2})", str(as_dict(item).get("value") or ""))
            return match.group(1) if match else None
    return None


def _offer(row, with_business=False):
    row = as_dict(row)
    offer = as_dict(row.get("value"))
    if not offer:
        return None
    seller = as_dict(g(offer, "sellerInfo", "value", default=None))
    seller_info = as_dict(g(offer, "npsListing", "seller_info", default=None))
    scores = as_dict(seller_info.get("ratingDetails"))
    meta = as_dict(offer.get("metadata"))
    listing = as_dict(offer.get("npsListing"))
    attributes = as_dict(listing.get("attributes"))
    callouts = _callouts(offer)
    delivery = as_dict(offer.get("deliveryInfo"))
    messages = [t for t in (_text(as_dict(m).get("text")) for m in as_list(offer.get("deliveryMessages"))) if t]
    fee = as_dict(listing.get("customer_logistics_fee"))
    protect = as_dict(g(listing, "pnp_detail_listing_info_v2", "fees", "PROTECT_PROMISE_FEE", default=None))
    return {
        "listing_id": _text(offer.get("listingId")),
        "is_default": bool(meta.get("selected") if "selected" in meta else offer.get("selected")),
        "seller": {
            "id": _text(seller.get("id")),
            "name": _text(seller.get("name")),
            "rating": _stars(g(seller, "rating", "average", default=None)),
            "product_quality_score": number(scores.get("product_quality_score")),
            "service_quality_score": number(scores.get("speed_and_reliablity_score")),
            "quality_score_percent": number(scores.get("pqs_percent")),
            "speed_score_percent": number(scores.get("sqs_percent")),
            "products_sold": to_int(scores.get("total_quantity")),
            "on_flipkart_since": _since(seller_info),
            "is_new": bool(seller.get("newSeller")),
            "is_dormant": bool(seller.get("dormantSeller")),
            **({"business": _seller_business(seller_info)} if with_business else {}),
        },
        "pricing": parse_pricing(g(offer, "pricing", "value", default=None)),
        "delivery": {
            "message": messages[0] if messages else None,
            "is_free": bool(meta.get("freeDeliveryAvailable")) if "freeDeliveryAvailable" in meta else None,
            "logistics_fee": number(fee.get("amount")),
            "primary": _delivery_option(delivery.get("primaryOption")),
            "options": [o for o in (_delivery_option(x) for x in as_list(delivery.get("regularOptions"))) if o] or None,
        },
        "is_cod_available": bool(meta.get("codAvailable")) if "codAvailable" in meta else None,
        "is_f_assured": bool(meta.get("faAvailable")) if "faAvailable" in meta else None,
        "is_exchange_available": bool(meta.get("prexoAvailable")) if "prexoAvailable" in meta else None,
        "has_gst_invoice": bool(listing.get("is_gst_sellable")) if "is_gst_sellable" in listing else None,
        "listing_tier": _text(listing.get("listing_tier")),
        "fulfilment": [t for t in (_text(x) for x in as_list(listing.get("active_service_profiles"))) if t] or None,
        "return_policy": callouts["return_policy"] or ({"name": None, "code": _text(attributes.get("return_policy")), "days": None, "link": None}
                                                     if attributes.get("return_policy") else None),
        "payment_modes": [t for t in (_text(x) for x in as_list(g(offer, "paymentInfo", "paymentModes", default=None))) if t] or None,
        "cod_note": _text(as_list(offer.get("codInfo"))),
        "notes": callouts["notes"] or None,
        "offers_count": callouts["offers_count"],
        "offers": _listing_offers(offer.get("offerInfo")),
        "offer_tags": [t for t in (_text(g(x, "value", "text", default=None)) for x in as_list(offer.get("offerTags"))) if t] or None,
        "protect_promise_fee": number(protect.get("fee")),
        "minimum_order_quantity": to_int(listing.get("minimum_order_quantity")),
        "country_of_origin": [t for t in (_text(x) for x in as_list(listing.get("country_of_origin"))) if t] or None,
        "manufacturer": _text(as_list(listing.get("manufacturer_details"))),
        "importer": _text(as_list(listing.get("importer_details"))),
        "packer": _text(as_list(listing.get("packer_details"))),
        "emi_plans": _emi_plans(offer.get("emiInfo")),
    }


def parse_offers(raw, with_business=False):
    """The sellers answer -> the product in brief and every seller's offer.
    `with_business` adds each seller's registered business name and address,
    which the answer carries and the site's pages do not show."""
    raw = as_dict(raw)
    data = as_dict(raw.get("data"))
    context = as_dict(raw.get("pageContext"))
    summary = as_dict(g(data, "product_summary_1", "data", 0, "value", default=None))
    url = g(data, "product_summary_1", "data", 0, "action", "url", default=None)
    rating_source = as_dict(context.get("rating")) or as_dict(summary.get("rating"))
    rating = _rating(rating_source) if rating_source else None
    if rating:
        rating["aspects"] = [{"name": _text(a.get("name")), "rating": _stars(a.get("average")),
                              "count": to_int(a.get("ratingCount")), "review_count": to_int(a.get("reviewCount"))}
                             for a in as_list(rating_source.get("aspectRating")) if isinstance(a, dict)] or None
    pricing = as_dict(summary.get("pricing")) or as_dict(context.get("pricing"))
    analytics = as_dict(context.get("analyticsData"))
    offers = [o for o in (_offer(row, with_business) for row in as_list(g(data, "product_seller_detail_1", "data", default=None))) if o]
    pid = _text(context.get("productId")) or refs.pid_of_link(url)
    return {
        "product": {
            "id": pid,
            "item_id": (_text(context.get("itemId")) or "").lower() or refs.item_id_of_link(url),
            "title": _text(summary.get("title")),
            "subtitle": _text(summary.get("subTitle")),
            "brand": _text(summary.get("productBrand")) or _text(context.get("brand")),
            "link": refs.clean_product_link(url) or refs.product_link(pid),
            "image": refs.image(summary.get("imageUrl") or context.get("imageUrl")),
            "category": {"name": _text(analytics.get("category")), "sub_category": _text(analytics.get("subCategory")),
                         "super_category": _text(analytics.get("superCategory")), "product_type": _text(analytics.get("vertical"))} if analytics else None,
            "pricing": {"price": _amount(pricing.get("finalPrice")), "mrp": number(pricing.get("mrp")),
                        "discount_percent": to_int(pricing.get("totalDiscount")), "currency": CURRENCY} if pricing else None,
            "rating": rating,
            "is_f_assured": bool(summary.get("flipkartAdvantage")) if "flipkartAdvantage" in summary else None,
            "sellers_count": to_int(summary.get("sellerCount")),
        } if (summary or context.get("productId")) else None,
        "offers": offers,
    }


# ---- bulk (the summary call) ---------------------------------------------------------

def parse_summary(raw, pids):
    """{pid: card} -> the rows in the order asked, and the pids the site left out."""
    raw = as_dict(raw)
    products, missing = [], []
    for pid in pids:
        value = g(raw, pid, "value", default=None)
        if isinstance(value, dict) and value.get("id"):
            row = parse_card(value)
            row.pop("is_sponsored", None)
            products.append(row)
        else:
            missing.append(pid)
    return products, missing


# ---- variants (the swatch call) ------------------------------------------------------

def parse_variants(raw, pid):
    """The swatch of one product -> its attributes and every variant; None
    when the site returns none (a product without variants, or unknown)."""
    swatch = as_dict(as_dict(raw).get(pid))
    if not swatch and len(as_dict(raw)) == 1:
        swatch = as_dict(next(iter(as_dict(raw).values())))
    if not swatch:
        return None
    options = as_list(swatch.get("attributeOptions"))
    attributes = []
    for index, attribute in enumerate(as_list(swatch.get("attributes"))):
        attribute = as_dict(attribute)
        values = as_list(options[index]) if index < len(options) else []
        attributes.append({"id": _text(attribute.get("id")), "name": _text(attribute.get("text")),
                           "options": [{"value": _text(as_dict(o).get("value")), "image": refs.image(as_dict(o).get("imageUrl"))}
                                       for o in values if isinstance(o, dict)]})
    variants = []
    for variant_id, variant in as_dict(swatch.get("products")).items():
        variant = as_dict(variant)
        chosen = []
        for index, option_index in enumerate(as_list(variant.get("attributeIndexes"))):
            if index < len(attributes) and isinstance(option_index, int) and 0 <= option_index < len(attributes[index]["options"]):
                chosen.append({"name": attributes[index]["name"], "value": attributes[index]["options"][option_index]["value"]})
        url = variant.get("productUrl")
        titles = as_dict(variant.get("titles"))
        variants.append({
            "id": variant_id,
            "item_id": refs.item_id_of_link(url),
            "listing_id": _text(variant.get("listingId")),
            "title": _text(titles.get("title")),
            "brand": _text(titles.get("superTitle")),
            "link": refs.clean_product_link(url) or refs.product_link(variant_id),
            "share_link": refs.absolute(variant.get("smartUrl")),
            "attributes": chosen,
            "is_selected": variant_id == pid,
            "is_available": bool(variant.get("available")) if "available" in variant else None,
            "pricing": parse_pricing(variant.get("pricing")) if variant.get("pricing") else None,
            "images": _images(variant.get("images")),
        })
    return {"attributes": attributes, "variants": variants}


# ---- compare -------------------------------------------------------------------------

def _summary_value(summary, key, pid):
    return g(summary, key, "values", pid, "value", default=None)


def parse_compare(raw, pids):
    """The site's comparison -> one block per product and the feature table."""
    raw = as_dict(raw)
    summary = as_dict(raw.get("compareSummary"))
    links = as_dict(raw.get("productUrls"))
    analytics = as_dict(raw.get("analyticsData"))
    products = []
    for pid in pids:
        pricing = as_dict(_summary_value(summary, "productPricingSummary", pid))
        reviews = as_dict(_summary_value(summary, "productReviews", pid))
        highlights = as_dict(_summary_value(summary, "highlights", pid))
        seller = as_dict(_summary_value(summary, "sellerSummary", pid))
        variant = as_dict(_summary_value(summary, "variant", pid))
        exchange = as_dict(_summary_value(summary, "prexoOffer", pid))
        delivery = as_dict(_summary_value(summary, "deliveryInfo", pid))
        state = _text(as_dict(_summary_value(summary, "productState", pid)).get("productDisplayState"))
        kind = as_dict(analytics.get(pid))
        assured = _summary_value(summary, "isFlipkartAdvantage", pid)
        top_reviews = [r for r in (_review({"value": x}) for x in as_list(reviews.get("reviews"))) if r]
        option_names = {a.get("id"): _text(a.get("text")) for a in as_list(variant.get("attributes")) if isinstance(a, dict)}
        products.append({
            "id": pid,
            "item_id": refs.item_id_of_link(links.get(pid)),
            "title": _text(as_dict(_summary_value(summary, "titles", pid)).get("title")),
            "link": refs.clean_product_link(links.get(pid)) or refs.product_link(pid),
            "category": {"name": _text(kind.get("category")), "sub_category": _text(kind.get("subCategory")),
                         "super_category": _text(kind.get("superCategory")), "product_type": _text(kind.get("vertical"))} if kind else None,
            "images": _images(as_dict(_summary_value(summary, "images", pid)).get("imagesInfoList")),
            "pricing": {"price": _amount(pricing.get("finalPrice")), "mrp": number(pricing.get("mrp")),
                        "selling_price": number(pricing.get("fsp")), "discount_percent": to_int(pricing.get("totalDiscount")),
                        "currency": CURRENCY, "price_type": _text(g(pricing, "finalPrice", "priceType", default=None)),
                        "exchange_price": number(exchange.get("prexoPrice")) if exchange.get("prexoAvailable") else None} if pricing else None,
            "rating": {"average": _stars(reviews.get("averageRating")), "count": to_int(reviews.get("ratingCount")),
                       "review_count": to_int(reviews.get("reviewCount")),
                       "breakup": _breakup(reviews.get("ratingHistogram"))} if reviews else None,
            "availability": state.lower() if state else None,
            "is_in_stock": (state == "IN_STOCK") if state else None,
            "is_f_assured": bool(assured) if isinstance(assured, bool) else None,
            "key_specs": [t for t in (_text(s) for s in as_list(highlights.get("keySpecs"))) if t] or None,
            "return_policy": _text(highlights.get("returnPolicy")),
            "warranty_summary": _text(highlights.get("warrantySummary")),
            "seller": {"name": _text(seller.get("preferredSellerName")), "rating": _stars(seller.get("preferredSellerRating")),
                       "listing_id": _text(seller.get("preferredListing")),
                       "sellers_count": to_int(seller.get("availableSellerCount"))} if seller else None,
            "delivery": _delivery_option(delivery.get("primaryOption")),
            "variant_options": [{"id": key, "name": option_names.get(key), "values": [t for t in (_text(v) for v in as_list(values)) if t]}
                                for key, values in as_dict(variant.get("attributeOptions")).items()] or None,
            "top_reviews": top_reviews or None,
        })
    features = []
    for group in as_list(raw.get("comparableFeatureList")):
        group = as_dict(group)
        for feature in as_list(group.get("featureList")):
            feature = as_dict(feature)
            values = as_dict(feature.get("values"))
            features.append({
                "group": _text(group.get("title")),
                "name": _text(feature.get("featureName")),
                "is_different": bool(g(feature, "properties", "isDifferent", default=False)),
                "values": [{"product_id": pid, "value": _text(as_dict(values.get(pid)).get("value")) if isinstance(as_dict(values.get(pid)).get("value"), (str, list)) else (
                    str(as_dict(values.get(pid)).get("value")) if as_dict(values.get(pid)).get("value") is not None else None)} for pid in pids],
            })
    return {"title": _text(raw.get("pageTitle")), "vertical": _text(raw.get("vertical")), "products": products, "features": features}


# ---- suggestions ---------------------------------------------------------------------

def parse_suggestions(raw):
    out = []
    for item in as_list(as_dict(raw).get("suggestions")):
        component = as_dict(g(item, "data", "component", default=None))
        value = as_dict(component.get("value"))
        text = _text(value.get("title")) or _text(value.get("query"))
        if not text:
            continue
        url = g(component, "action", "url", default=None)
        store = _text(value.get("store"))
        category = refs.category_id_of(url) if url and "sid=" in url else None
        link = refs.absolute(url.split("&as=")[0]) if isinstance(url, str) else None
        out.append({
            "text": text,
            "type": (_text(value.get("type")) or "").lower() or None,
            "category": re.sub(r"^in\s+", "", store) if store else None,
            "category_id": category,
            "image": refs.image(value.get("imageUrl")),
            "link": link,
        })
    return out

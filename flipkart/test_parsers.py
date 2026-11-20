"""Offline tests for flipkart/parsers.py against the raw captures in
fixtures/ (taken 2026-11-19, untrimmed), plus the transport's reading of
the site's error bodies and the endpoint functions' own rules (the page
count of a list, a filter the site ignored).

    python -m pytest flipkart/test_parsers.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flipkart import api, fetch, parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
IPHONE, LAPTOP, TSHIRT, PEN_DRIVE = "MOBHQV9YCUG4ZQZK", "COMHRZ9YFGRPYRMY", "TSHHR7ZTTY2XHUCF", "ACCGEEJX6BSRRG7V"


def raw(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


def response(name):
    return json.loads(raw(name))["RESPONSE"]


def by_id(rows, pid):
    return next(r for r in rows if r["id"] == pid)


def keys_are_snake_case(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            assert key == key.lower() and " " not in key and "-" not in key, f"{path}.{key}"
            keys_are_snake_case(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            keys_are_snake_case(item, path + "[]")


# ---- result pages --------------------------------------------------------------------

def test_search_page():
    page = parsers.parse_list(response("search_laptop.json"))
    assert page["title"] == "Laptops" and page["query"] == "laptop" and page["view"] == "list"
    assert page["total_count"] == 1194 and (page["first_position"], page["last_position"]) == (1, 24)
    assert page["has_more"] is True and page["is_known"] is True and page["is_empty_search"] is False
    assert page["category_id"] == "6bo,b5g"
    assert page["parent_categories"] == [
        {"id": "6bo", "name": "Computers", "link": "https://www.flipkart.com/computers/pr?sid=6bo"},
        {"id": "6bo,b5g", "name": "Laptops", "link": "https://www.flipkart.com/laptops/pr?sid=6bo,b5g"}]
    assert len(page["products"]) == 24
    assert [p["position"] for p in page["products"]] == list(range(1, 25))
    assert [o["value"] for o in page["sort_options"]] == ["relevance", "popularity", "price_asc", "price_desc", "recency_desc"]
    keys_are_snake_case(page)


def test_search_card():
    page = parsers.parse_list(response("search_laptop.json"))
    card = by_id(page["products"], LAPTOP)
    assert card["item_id"] == "itm399e2aba177fa" and card["listing_id"] == "LSTCOMHRZ9YFGRPYRMYDP696S"
    assert card["title"].startswith("Neopticon AI Smartbook Intel Celeron Dual Core N4500")
    assert card["subtitle"] == "14.1 inch, Gray, 1.4 kg, With MS Office" and card["brand"] == "Neopticon"
    assert card["link"] == ("https://www.flipkart.com/neopticon-ai-smartbook-intel-celeron-dual-core-n4500-8-gb-256-gb-ssd-"
                            "windows-11-home-bbn45825614ip-notebook/p/itm399e2aba177fa?pid=COMHRZ9YFGRPYRMY")
    assert card["share_link"].startswith("https://dl.flipkart.com/dl/neopticon-ai-smartbook")
    assert card["category"] == {"vertical": "computer", "name": "Laptops", "sub_category": "Laptop",
                                "super_category": "LaptopAndDesktop", "product_type": "Laptop"}
    pricing = card["pricing"]
    assert (pricing["price"], pricing["mrp"], pricing["discount_percent"], pricing["discount_amount"]) == (28990, 50000, 42, 21010)
    assert pricing["currency"] == "INR" and pricing["delivery_charge"] == 0 and pricing["price_type"] == "REGULAR"
    assert pricing["prices"] == [
        {"name": "Selling Price", "type": "FSP", "amount": 50000, "discount_percent": 42},
        {"name": "Special Price", "type": "SPECIAL_PRICE", "amount": 28990, "discount_percent": None}]
    assert card["rating"] == {"average": None, "count": 0, "review_count": 0, "breakup": None}     # nobody rated it yet
    assert card["key_specs"][0] == "Intel Celeron Dual Core Processor" and len(card["key_specs"]) == 5
    assert card["more_specs"] == ["Intel Graphics UHD GFX", "35.81 cm (14.1 inch) Full HD Display", "Microsoft Office", "Notebook"]
    assert len(card["images"]) == 5
    assert card["images"][0].startswith("https://rukminim1.flixcart.com/image/1500/1500/xif0q/computer/")
    assert card["images"][0].endswith("?q=70") and "{@" not in card["images"][0]
    assert card["availability"] == "in_stock" and card["is_in_stock"] is True
    assert card["is_f_assured"] is True and card["is_sponsored"] is False
    assert card["warranty_summary"] == "1 Year Onsite Service" and card["max_order_quantity"] == 5
    assert pricing["note"] is None and pricing["savings_text"] is None


def test_search_marks_the_sponsored_cards_and_their_badges():
    page = parsers.parse_list(response("search_laptop.json"))
    assert sum(1 for p in page["products"] if p["is_sponsored"]) == 9
    samsung = page["products"][1]
    assert samsung["id"] == "COMGZUYDGFJGHZR4" and samsung["rating"]["average"] == 4.4
    assert samsung["rating"]["count"] == 22555 and samsung["rating"]["review_count"] == 2331
    assert [b["stars"] for b in samsung["rating"]["breakup"]] == [5, 4, 3, 2, 1]
    assert sum(b["count"] for b in samsung["rating"]["breakup"]) == 22555
    assert any(p["tags"] == ["Only few left", "Bank Offer"] for p in page["products"])
    assert any(p["exclusive_tag"] == "#JustHere" for p in page["products"])
    assert any(p["videos"] and p["videos"][0]["provider"] == "youtube" and p["videos"][0]["link"].startswith("https://www.youtube.com/watch?v=")
               for p in page["products"])


def test_search_filters():
    page = parsers.parse_list(response("search_laptop.json"))
    filters = {f["id"]: f for f in page["filters"]}
    assert len(filters) == 30 and page["applied_filter_ids"] == []
    brand = filters["brand"]
    assert brand["name"] == "Brand" and brand["type"] == "choice" and brand["param"] == "brand"
    assert brand["values"][0] == {"name": "HP", "value": "HP", "count": 355, "is_selected": False}
    assert filters["processor"]["param"] == "filters"
    assert {"name": "Core i9", "value": "Core i9", "count": 1, "is_selected": False} in filters["processor"]["values"]
    assert len(filters["processor"]["values"]) == 64                 # its two groups (most common, the rest) joined
    assert filters["rating"]["param"] == "min_rating" and filters["rating"]["values"][0]["value"] == "4★ & above"
    price = filters["price_range"]
    assert price["type"] == "range" and price["name"] == "Price" and price["values"] is None
    assert price["range"] == {"steps": [20000, 40000, 50000, 60000, 75000], "selected_min": None, "selected_max": None,
                              "is_selected": False}
    # every value is what the site's own filter link sends
    for item in page["filters"]:
        for value in item["values"] or []:
            assert value["value"] and "%" not in value["value"].replace("% or more", "")


def test_search_with_a_filter_applied_says_so():
    page = parsers.parse_list(response("search_laptop_brand_hp.json"))
    assert page["applied_filter_ids"] == ["brand"] and page["total_count"] == 333
    brand = next(f for f in page["filters"] if f["id"] == "brand")
    assert [v["name"] for v in brand["values"] if v["is_selected"]] == ["HP"]
    assert {p["brand"] for p in page["products"]} == {"HP"}


def test_a_page_past_the_cap_is_an_empty_page_of_a_known_list():
    page = parsers.parse_list(response("search_past_the_cap.json"))
    assert page["products"] == [] and page["total_count"] is None and page["title"] is None
    assert page["is_known"] is True and page["has_more"] is False and len(page["filters"]) == 30
    assert api._pagination(page, 50) == {"page": 50, "items_per_page": None, "has_next": False, "total_pages": None,
                                         "total_count": None}


def test_a_search_without_results():
    page = parsers.parse_list(response("search_no_results.json"))
    assert page["is_empty_search"] is True and page["is_known"] is True and page["products"] == []
    assert page["query"] == "@@@@" and page["filters"] == []
    assert page["message"] == "Sorry, no results found! Please check your spelling or search again with a different word"
    assert api._pagination(page, 1) == {"page": 1, "items_per_page": None, "total_pages": 0, "total_count": 0}


def test_the_empty_search_lists_the_top_categories_in_grid_view():
    page = parsers.parse_list(response("categories_root.json"))
    assert page["view"] == "grid" and len(page["products"]) == 40 and page["title"] == "All Categories"
    assert len(page["categories"]) == 45 and page["parent_categories"] == []
    assert page["categories"][0] == {"id": "clo", "name": "Clothing and Accessories",
                                     "link": "https://www.flipkart.com/clothing-and-accessories/pr?sid=clo",
                                     "product_count": 320018, "children": None}
    assert {"tyy", "6bo", "bks"} <= {c["id"] for c in page["categories"]}
    assert api._pagination(page, 1) == {"page": 1, "items_per_page": 40, "total_pages": 25, "total_count": 234428}


def test_a_leaf_category():
    page = parsers.parse_list(response("category_mobiles.json"))
    assert page["title"] == "Mobiles" and page["query"] is None and page["category_id"] == "tyy,4io"
    assert page["categories"] == [] and [c["id"] for c in page["parent_categories"]] == ["tyy", "tyy,4io"]
    assert page["total_count"] == 8102 and len(page["products"]) == 24 and len(page["filters"]) == 26
    # the site says 338 pages; it serves 1,000 products, so 41
    assert api._pagination(page, 1) == {"page": 1, "items_per_page": 24, "total_pages": 41, "total_count": 8102}
    assert api._category_of(page, "tyy,4io") == {"id": "tyy,4io", "name": "Mobiles",
                                                 "link": "https://www.flipkart.com/mobiles/pr?sid=tyy,4io"}
    assert any(p["pricing"]["note"] == "1 year warranty by Samsung" for p in page["products"])


def test_a_parent_category_lists_its_children():
    page = parsers.parse_list(response("category_digital_products.json"))
    assert page["title"] == "Digital Products" and page["category_id"] == "kym"
    assert page["categories"] == [
        {"id": "kym,rr0", "name": "Cloud Storage", "link": "https://www.flipkart.com/digital-products/cloud-storage/pr?sid=kym,rr0",
         "product_count": 2, "children": None},
        {"id": "kym,go7", "name": "Office Software", "link": "https://www.flipkart.com/digital-products/office-software/pr?sid=kym,go7",
         "product_count": 9, "children": None},
        {"id": "kym,8yh", "name": "Gaming", "link": "https://www.flipkart.com/digital-products/gaming/pr?sid=kym,8yh",
         "product_count": 70, "children": None}]
    assert any(p["badge"] == "Trending" for p in page["products"])


def test_an_unknown_category_is_not_a_known_list():
    page = parsers.parse_list(response("category_unknown.json"))
    assert page["is_known"] is False and page["products"] == [] and page["filters"] == [] and page["title"] is None


@pytest.mark.parametrize("page, first, last, total, expected", [
    (2, 25, 48, 1194, (24, 41)),          # list view: 24 a page, 1,000 served
    (25, 961, 1000, 18839, (40, 25)),     # grid view: 40 a page
    (1, 1, 13, 13, (13, 1)),              # a short list
    (3, 49, 55, 55, (24, 3)),
])
def test_page_count_follows_what_the_site_serves(page, first, last, total, expected):
    parsed = {"total_count": total, "first_position": first, "last_position": last, "is_empty_search": False, "has_more": True}
    block = api._pagination(parsed, page)
    assert (block["items_per_page"], block["total_pages"]) == expected and block["total_count"] == total


def test_filter_tokens_are_the_sites_own():
    assert api._filter_tokens(None, None, None, None, None, None, None, None) == ([], [])
    assert api._filter_tokens(None, None, None, None, None, None, False, None) == (
        ["facets.availability%5B%5D=Exclude+Out+of+Stock"], ["availability"])
    tokens, asked = api._filter_tokens(40000, None, ["HP", "Dell"], 4, 30, True, True, [["ram_capacity", "16 GB"]])
    assert tokens == ["facets.brand%5B%5D=HP", "facets.brand%5B%5D=Dell", "facets.price_range.from=40000",
                      "facets.price_range.to=Max", "facets.rating%5B%5D=4%E2%98%85+%26+above",
                      "facets.discount_range_v1%5B%5D=30%25+or+more", "facets.fulfilled_by%5B%5D=F-Assured",
                      "facets.availability%5B%5D=Include+Out+of+Stock", "facets.ram_capacity%5B%5D=16+GB"]
    assert asked == ["availability", "brand", "discount_range_v1", "fulfilled_by", "price_range", "ram_capacity", "rating"]
    # exactly the tokens the site prints for its own checkboxes
    raw_tokens = {v["resource"]["params"] for slot in response("search_laptop.json")["slots"]
                  if (slot.get("widget") or {}).get("type") == "FILTERS"
                  for facet in slot["widget"]["data"]["filters"]["facetResponse"]["facets"]
                  for group in facet["values"] if group.get("type") != "range" for v in group["values"]}
    assert {"facets.brand%5B%5D=HP", "facets.rating%5B%5D=4%E2%98%85+%26+above",
            "facets.discount_range_v1%5B%5D=30%25+or+more", "facets.fulfilled_by%5B%5D=F-Assured",
            "facets.availability%5B%5D=Include+Out+of+Stock", "facets.ram_capacity%5B%5D=16+GB"} <= raw_tokens
    assert fetch.list_uri("laptop", None, "price_asc", refs.filter_query(tokens[:1])) == \
        "/search?q=laptop&sort=price_asc&p%5B%5D=facets.brand%255B%255D%3DHP"
    assert fetch.list_uri(None, "tyy,4io") == "/x/pr?sid=tyy,4io"
    assert fetch.list_uri("samsung phone", "tyy,4io") == "/x/pr?sid=tyy,4io&q=samsung+phone"
    assert fetch.list_uri(None, None) == "/search?q="


def test_a_filter_the_site_ignored_is_a_bad_request(monkeypatch):
    page = parsers.parse_list(response("search_laptop.json"))          # nothing applied in this answer
    monkeypatch.setattr(api, "_list_page", lambda uri, number: page)
    with pytest.raises(fetch.FlipkartBadRequest) as e:
        api.products_search("laptop", filters=[["no_such_filter", "x"]])
    assert "no_such_filter" in str(e.value) and "`filters`" in str(e.value)
    applied = parsers.parse_list(response("search_laptop_brand_hp.json"))
    monkeypatch.setattr(api, "_list_page", lambda uri, number: applied)
    answer = api.products_search("laptop", brand=["HP"])
    assert answer["sort"] == "relevance" and answer["category"]["id"] == "6bo,b5g"
    assert answer["pagination"] == {"page": 1, "items_per_page": 24, "total_pages": 14, "total_count": 333}
    assert list(answer)[:3] == ["query", "category", "category_path"]


def test_out_of_stock_switch_follows_the_lists_own_default(monkeypatch):
    # Mobiles shows out-of-stock products by default and offers only "Exclude Out of Stock":
    # asking to include them is already so, asking for a filter it lacks is refused.
    mobiles = parsers.parse_list(response("category_mobiles.json"))
    monkeypatch.setattr(api, "_list_page", lambda uri, number: mobiles)
    assert api._already_so(mobiles, True) is True and api._already_so(mobiles, False) is False
    assert len(api.categories_products("tyy,4io", include_out_of_stock=True)["products"]) == 24
    with pytest.raises(fetch.FlipkartBadRequest) as e:
        api.categories_products("tyy,4io", include_out_of_stock=False)      # sent, and this answer does not echo it
    assert "include_out_of_stock" in str(e.value)
    laptops = parsers.parse_list(response("search_laptop.json"))            # hides them, offers "Include Out of Stock"
    assert api._already_so(laptops, False) is True and api._already_so(laptops, True) is False


def test_unknown_category_is_not_found(monkeypatch):
    monkeypatch.setattr(api, "_list_page", lambda uri, number: parsers.parse_list(response("category_unknown.json")))
    with pytest.raises(fetch.FlipkartNotFound) as e:
        api.categories_products("zzz,zzz")
    assert str(e.value) == "category zzz,zzz not found"


# ---- the product page ----------------------------------------------------------------

def test_product_page():
    product = parsers.parse_product(response("product_MOBHQV9YCUG4ZQZK.json"))
    assert product["id"] == IPHONE and product["item_id"] == "itmc61b40459dd98"
    assert product["listing_id"] == "LSTMOBHQV9YCUG4ZQZKUTWGGY"
    assert product["title"] == "Apple iPhone 17 (Black, 256 GB)" and product["short_title"] == "iPhone 17 (Black, 256 GB)"
    assert product["brand"] == "Apple"
    assert product["link"] == "https://www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK"
    assert product["share_link"].startswith("https://dl.flipkart.com/dl/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=")
    assert product["category_id"] == "tyy,4io"
    assert product["breadcrumbs"] == [
        {"name": "Mobiles & Accessories", "category_id": "tyy", "link": "https://www.flipkart.com/mobiles-accessories/pr?sid=tyy"},
        {"name": "Mobiles", "category_id": "tyy,4io", "link": "https://www.flipkart.com/mobiles/pr?sid=tyy,4io"},
        {"name": "APPLE Mobiles", "category_id": "tyy,4io", "link": "https://www.flipkart.com/mobiles/apple~brand/pr?sid=tyy,4io"}]
    assert product["description"] is None                       # the site prints "NA" for this one
    assert product["highlights"][:2] == ["256 GB ROM", "A19 Chip, 6 Core Processor | Hexa Core | 4.26 GHz Clock Speed"]
    assert len(product["images"]) == 11 and product["images_count"] == 11 and product["videos_count"] == 1
    assert product["images"][0] == "https://rukminim1.flixcart.com/image/1500/1500/xif0q/mobile/2/p/o/-original-imahqvad9pbyujab.jpeg?q=70"
    assert product["videos"] == [{"id": "h5b_E95zFXY", "provider": "youtube",
                                  "link": "https://www.youtube.com/watch?v=h5b_E95zFXY"}]
    assert product["pricing"] == {"price": 89100, "mrp": 99900, "selling_price": 89100, "discount_percent": 11,
                                  "currency": "INR", "is_special_price": True, "member_price": None}
    keys_are_snake_case(product)


def test_product_rating_and_aspects():
    rating = parsers.parse_product(response("product_MOBHQV9YCUG4ZQZK.json"))["rating"]
    assert (rating["average"], rating["count"], rating["review_count"]) == (4.6, 50542, 3108)
    assert rating["breakup"] == [{"stars": 5, "count": 39996}, {"stars": 4, "count": 6637}, {"stars": 3, "count": 1333},
                                 {"stars": 2, "count": 501}, {"stars": 1, "count": 2075}]
    assert rating["aspects"][0] == {"name": "Camera", "rating": 4.7, "sentiment": None}
    assert [a["name"] for a in rating["aspects"]] == ["Camera", "Battery", "Display", "Design", "Performance",
                                                      "Build Quality", "Value for Money"]


def test_product_specifications_and_maker():
    product = parsers.parse_product(response("product_MOBHQV9YCUG4ZQZK.json"))
    groups = {g["name"]: g["specifications"] for g in product["specifications"]}
    assert len(groups) == 11 and sum(len(rows) for rows in groups.values()) == 107
    assert groups["Battery & Power Features"] == [{"name": "Battery Type", "value": "Lithium Ion"}]
    assert {"name": "Width", "value": "71.5 mm (7.15 cm)"} in groups["Dimensions"]
    assert {"name": "Model Number", "value": "MG6J4HN/A"} in groups["General"]
    assert product["warranty_summary"] == "Apple One (1) Year Limited Warranty"
    assert product["manufacturing"] == {
        "generic_name": "Mobiles", "country_of_origin": "India",
        "manufacturer": "Apple Inc. or Apple India Private Limited",
        "importer": "Apple Inc. or Apple India Private Limited",
        "packer": "Apple Inc. or Apple India Private Limited", "other": None}


def test_product_seller_flags_and_variants():
    product = parsers.parse_product(response("product_MOBHQV9YCUG4ZQZK.json"))
    assert product["seller"] == {"id": "cefe51c4e5b94709", "name": "GRAHGOODS RETAIL", "rating": 4.8,
                                 "years_on_flipkart": 6, "products_sold": 180000, "products_sold_text": "1.8L+",
                                 "quality_score_percent": 96, "speed_score_percent": 98}
    assert product["availability"] == "in_stock" and product["is_in_stock"] is True and product["is_buyable"] is True
    assert product["is_f_assured"] is True and product["is_fulfilled_by_flipkart"] is True
    assert product["has_gst_invoice"] is True and product["is_cod_available"] is True and product["has_no_cost_emi"] is False
    assert product["has_video"] is True and product["is_pre_order"] is False
    assert product["return_policy"] == "7_day_replacement_service_centre_action"
    assert product["policies"] == ["7-day brand support", "Cash on Delivery", "Flipkart Assured"]
    assert product["selected_variant"] == [{"name": "color", "value": "Black"}, {"name": "storage+ram", "value": "256 GB"}]
    variants = product["variants"]
    assert len(variants) == 6 and len({v["id"] for v in variants}) == 6
    assert [v["id"] for v in variants if v["is_selected"]] == [IPHONE]
    assert by_id(variants, IPHONE)["label"] == "256 GB" and by_id(variants, "MOBHQV9YHPHJH6AG")["label"] == "512 GB"
    assert by_id(variants, "MOBHQV9YDG7CGRAM")["link"] == \
        "https://www.flipkart.com/apple-iphone-17-lavender-256-gb/p/itm5c650337c09ee?pid=MOBHQV9YDG7CGRAM"
    assert product["size_chart_link"] is None and product["key_attributes"] is None


def test_sparse_product_page():
    product = parsers.parse_product(response("product_COMHRZ9YFGRPYRMY_sparse.json"))
    assert product["id"] == LAPTOP and product["listing_id"] == "LSTCOMHRZ9YFGRPYRMYDP696S"
    assert product["rating"] is None and product["breadcrumbs"] is None
    assert product["variants"] is None and product["selected_variant"] is None and product["videos"] is None
    # asked by pid alone, the page names no link of its own: api takes it from the product's card
    assert product["link"] is None and product["item_id"] is None
    assert product["title"].startswith("Neopticon AI Smartbook") and product["short_title"] == product["title"]
    assert product["brand"] == "Neopticon" and product["brand_link"] == "https://www.flipkart.com/store/neopticon"
    assert product["description"].startswith("The Neopticon AI Smart Book pairs dependable everyday performance")
    assert product["pricing"]["price"] == 28990 and product["pricing"]["mrp"] == 50000 and product["pricing"]["discount_percent"] == 42
    assert len(product["specifications"]) == 9 and sum(len(g["specifications"]) for g in product["specifications"]) == 46
    assert product["seller"]["name"] == "RetailNet" and product["seller"]["years_on_flipkart"] == 10
    assert product["seller"]["products_sold"] == 8530000 and product["seller"]["products_sold_text"] == "85.3L+"
    assert product["category_id"] == "6bo,b5g" and product["return_policy"] == "7_day_replacement_laptop"


def test_fashion_product_page():
    product = parsers.parse_product(response("product_TSHHR7ZTTY2XHUCF_fashion.json"))
    assert product["id"] == TSHIRT and product["brand"] == "Crazycracks"
    assert product["title"] == "Crazycracks Pack of 3 Men Printed Round Neck Polyester Multicolor T-Shirt"
    # the page's own size picker links the product, so its link and item id are known
    assert product["item_id"] == "itm1ed21f1da45d5"
    assert product["link"] == ("https://www.flipkart.com/crazycracks-printed-men-round-neck-multicolor-t-shirt/p/"
                               "itm1ed21f1da45d5?pid=TSHHR7ZTTY2XHUCF")
    assert product["key_attributes"] == [{"name": "Sleeve", "value": "Sleeveless"}, {"name": "Fabric", "value": "Polyester"},
                                         {"name": "Neck Type", "value": "Round Neck"}, {"name": "Pattern", "value": "Printed"}]
    assert product["highlights"] is None
    assert product["description"].startswith("Give your casual outfit an uber-cool update")
    assert product["size_chart_link"] == "https://www.flipkart.com/rv/sizechart?pid=TSHHR7ZTTY2XHUCF"
    assert [b["category_id"] for b in product["breadcrumbs"]][:4] == ["clo", "clo,ash", "clo,ash,ank", "clo,ash,ank,edy"]
    assert product["rating"]["count"] == 4 and product["rating"]["review_count"] == 0
    # fashion aspects come as a sentiment, not a score
    assert product["rating"]["aspects"][0] == {"name": "Colour", "rating": None, "sentiment": "positive"}
    assert product["warranty_summary"] is None and product["manufacturing"]["manufacturer"] == "Ritika Fashion"
    general = product["specifications"][0]["specifications"]
    assert {"name": "Detail Placement", "value": None} in general            # the site prints "None" there
    assert {"name": "Reversible", "value": "No"} in general
    assert "10-Day Return" in product["policies"] and "Cancellation upto 24hrs" in product["policies"]
    sizes = [v["label"] for v in product["variants"] if v["label"]]
    assert sizes == ["M", "L", "XL", "XXL"] or set(sizes) >= {"M", "L"}
    assert product["seller"]["name"] == "RITIKAFASHION3" and product["seller"]["products_sold"] == 1100


def test_unknown_product_is_the_empty_shell():
    assert parsers.parse_product(response("product_unknown.json")) is None
    assert parsers.parse_product({}) is None and parsers.parse_product(None) is None


def test_details_fills_the_link_from_the_card(monkeypatch):
    monkeypatch.setattr(api, "fetch_product", lambda ref: response("product_COMHRZ9YFGRPYRMY_sparse.json"))
    monkeypatch.setattr(api, "fetch_summary", lambda pids: response("summary_two_products.json"))
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl: fn(**data))
    answer = api.products_details(LAPTOP)
    assert list(answer)[:6] == ["id", "item_id", "listing_id", "title", "short_title", "subtitle"]
    assert answer["item_id"] == "itm399e2aba177fa" and answer["subtitle"] == "14.1 inch, Gray, 1.4 kg, With MS Office"
    assert answer["link"].endswith("/p/itm399e2aba177fa?pid=COMHRZ9YFGRPYRMY") and "/x/p/" not in answer["link"]
    assert answer["category"]["name"] == "Laptops" and answer["key_specs"][0] == "Intel Celeron Dual Core Processor"
    monkeypatch.setattr(api, "fetch_product", lambda ref: response("product_unknown.json"))
    with pytest.raises(fetch.FlipkartNotFound) as e:
        api.products_details("MOBZZZZZZZZZZZZZ")
    assert str(e.value) == "product MOBZZZZZZZZZZZZZ not found"


# ---- reviews -------------------------------------------------------------------------

def test_reviews_page():
    page = parsers.parse_reviews(response("reviews_MOBHQV9YCUG4ZQZK.json"))
    assert page["product_id"] == IPHONE and page["sort"] == "most_helpful" and page["has_more"] is True
    assert len(page["reviews"]) == 10 and len({r["id"] for r in page["reviews"]}) == 10
    review = page["reviews"][0]
    assert review == {
        "id": "65ab273c-5a20-40c9-affe-7f8247aa626c", "rating": 5, "title": "Simply awesome",
        "text": "The value for money phone. You will never regret it. Just go for it without any hesitation.",
        "author": "Manas Ranjan Sahoo", "is_verified_buyer": True, "posted_ago": "3 months ago",
        "location": {"city": "Kendujhar District", "state": "Odisha"},
        "helpful_count": 15, "unhelpful_count": 0, "images": review["images"],
        "reviewed_product_id": "MOBHFN6YWTXZD8SG", "language": "en",
        "link": "https://www.flipkart.com/reviews/MOBHFN6YWTXZD8SG:596?reviewId=65ab273c-5a20-40c9-affe-7f8247aa626c"}
    assert len(review["images"]) == 5 and review["images"][0].startswith("https://rukminim1.flixcart.com/blobio/1500/1500/imr/")
    assert page["rating"] == {
        "average": 4.6, "count": 50542, "review_count": 3108,
        "breakup": [{"stars": 5, "count": 39996}, {"stars": 4, "count": 6637}, {"stars": 3, "count": 1333},
                    {"stars": 2, "count": 501}, {"stars": 1, "count": 2075}],
        "positive_percent": 95, "negative_percent": 5,
        "aspects": ["Camera", "Battery", "Display", "Design", "Performance", "Build Quality", "Value for Money"],
        "review_images_count": 1557}
    keys_are_snake_case(page)


def test_a_late_reviews_page_is_short():
    page = parsers.parse_reviews(response("reviews_MOBHQV9YCUG4ZQZK_page_15_partial.json"))
    assert len(page["reviews"]) == 3 and page["has_more"] is True
    assert all(r["id"] and r["rating"] in (1, 2, 3, 4, 5) for r in page["reviews"])


def test_reviews_of_a_product_without_any():
    page = parsers.parse_reviews(response("reviews_none.json"))
    assert page["reviews"] == [] and page["has_more"] is False and page["product_id"] == LAPTOP
    assert page["rating"] is None or page["rating"]["count"] in (0, None)


def test_reviews_past_the_end():
    page = parsers.parse_reviews(response("reviews_past_end.json"))
    assert page["reviews"] == [] and page["has_more"] is False and page["rating"]["count"] == 50542


def test_reviews_endpoint_pagination(monkeypatch):
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl: fn(**data))
    monkeypatch.setattr(api, "fetch_reviews", lambda pid, sort, page: response("reviews_MOBHQV9YCUG4ZQZK.json"))
    answer = api.products_reviews(IPHONE, page=1)
    assert answer["sort"] == "most_helpful" and answer["product_id"] == IPHONE
    assert answer["pagination"] == {"page": 1, "items_per_page": 10, "has_next": True, "total_pages": None, "total_count": None}
    # the 20th page is the last the site serves, whatever it says
    assert api.products_reviews(IPHONE, page=20, sort="MOST_RECENT")["pagination"]["has_next"] is False


# ---- offers --------------------------------------------------------------------------

def test_offers_of_two_sellers():
    answer = parsers.parse_offers(response("sellers_ACCGEEJX6BSRRG7V.json"))
    product = answer["product"]
    assert product["id"] == PEN_DRIVE and product["item_id"] == "itmcb353694f6d00" and product["brand"] == "SanDisk"
    assert product["title"].startswith("SanDisk Ultra Shift USB 3.0 64 GB Pen Drive") and product["subtitle"] == "Black"
    assert product["pricing"] == {"price": 947, "mrp": 4100, "discount_percent": 76, "currency": "INR"}
    assert product["sellers_count"] == 2 and product["rating"]["count"] == 22915
    assert product["rating"]["aspects"][0] == {"name": "Capacity", "rating": 4.1, "count": 318, "review_count": 80}
    assert [o["seller"]["name"] for o in answer["offers"]] == ["CORSECA", "RetailNet"]
    first = answer["offers"][0]
    assert first["listing_id"] == "LSTACCGEEJX6BSRRG7VC7HQGW" and first["is_default"] is True
    assert first["seller"] == {"id": "0f68f429dbc14f6c", "name": "CORSECA", "rating": 4.6, "product_quality_score": 4.5,
                               "service_quality_score": 4.9, "quality_score_percent": 90, "speed_score_percent": 98,
                               "products_sold": 443073, "on_flipkart_since": "2020-03-13", "is_new": False, "is_dormant": False}
    assert (first["pricing"]["price"], first["pricing"]["mrp"], first["pricing"]["discount_percent"]) == (947, 4100, 76)
    assert first["pricing"]["savings_text"] == "Overall you save ₹3153 (76%) on this product"
    assert first["delivery"]["message"] == "Usually delivered in 3 days Enter pincode for exact delivery dates/charges"
    assert first["delivery"]["primary"]["delivery_by"] == "2026-11-22T18:29:59Z" and first["delivery"]["is_free"] is True
    assert first["is_cod_available"] is True and first["is_f_assured"] is True and first["has_gst_invoice"] is True
    assert first["return_policy"] == {"name": "7 Days Replacement Policy", "code": "7_day_replacement", "days": 7,
                                      "link": "https://www.flipkart.com/pages/7_day_replacement"}
    assert first["payment_modes"] == ["Debit/Credit Card", "Net banking", "COD"]
    assert first["offers_count"] == 35 and len(first["offers"]) == 35
    assert first["offers"][0]["title"] == "Buy 3-4 items save 3%; Buy 5 or more save 5%" and first["offers"][0]["tags"] == ["Combo Offer"]
    assert first["country_of_origin"] == ["IN", "CN", "MY"] and first["minimum_order_quantity"] == 1
    assert answer["offers"][1]["is_default"] is False and answer["offers"][1]["seller"]["id"] == "d591418b408940a0"
    keys_are_snake_case(answer)


def test_offers_leave_out_what_the_site_does_not_show():
    text = raw("sellers_ACCGEEJX6BSRRG7V.json")
    assert "Damson Technologies" in text and "sellerPickupAddresses" in text         # the raw answer carries them
    hidden = json.dumps(parsers.parse_offers(response("sellers_ACCGEEJX6BSRRG7V.json")))
    assert "Damson" not in hidden and "business" not in hidden and "sunrice park" not in hidden
    shown = parsers.parse_offers(response("sellers_ACCGEEJX6BSRRG7V.json"), with_business=True)
    business = shown["offers"][0]["seller"]["business"]
    assert business["name"] == "Damson Technologies Pvt. Ltd." and business["city"] == "AHMEDABAD" and business["pincode"] == "380054"
    assert "goenka" not in json.dumps(shown).lower()          # the contact person is never passed on


def test_offers_for_a_pincode():
    answer = parsers.parse_offers(response("sellers_ACCGEEJX6BSRRG7V_pincode_560001.json"))
    assert [o["seller"]["name"] for o in answer["offers"]] == ["CORSECA"]
    delivery = answer["offers"][0]["delivery"]["primary"]
    assert delivery == {"text": "Delivery by 24 Nov, Tuesday", "delivery_by": "2026-11-24T18:29:59Z", "speed": "Delivery",
                        "charge": 0, "is_faster": True}


def test_offers_of_nothing():
    assert parsers.parse_offers({}) == {"product": None, "offers": []}


# ---- bulk ----------------------------------------------------------------------------

def test_summary_rows_keep_the_order_asked():
    rows, missing = parsers.parse_summary(response("summary_two_products.json"), [IPHONE, LAPTOP])
    assert [r["id"] for r in rows] == [IPHONE, LAPTOP] and missing == []
    phone = rows[0]
    assert phone["title"] == "Apple iPhone 17 (Black, 256 GB)" and phone["brand"] == "Apple"
    assert phone["link"] == "https://www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK"
    assert phone["pricing"]["price"] == 89100 and phone["pricing"]["mrp"] == 99900 and phone["pricing"]["discount_percent"] == 10
    assert phone["is_in_stock"] is True and "is_sponsored" not in phone and phone["rating"] is None
    assert phone["offer_tags"][0] == {"name": "Exchange Offer", "type": "PREXO", "amount": 53750}
    assert phone["sale_tag"] == "ON OFFER" and phone["pricing_notes"] == ["Exchange available"]
    keys_are_snake_case(rows)


def test_summary_leaves_unknown_ids_out():
    rows, missing = parsers.parse_summary(response("summary_unknown_and_known.json"), ["MOBZZZZZZZZZZZZZ", IPHONE])
    assert [r["id"] for r in rows] == [IPHONE] and missing == ["MOBZZZZZZZZZZZZZ"]
    assert parsers.parse_summary(response("summary_unknown.json"), ["MOBZZZZZZZZZZZZZ"]) == ([], ["MOBZZZZZZZZZZZZZ"])


# ---- variants ------------------------------------------------------------------------

def test_variants():
    answer = parsers.parse_variants(response("variants_MOBHQV9YCUG4ZQZK.json")["productSwatchDetails"], IPHONE)
    assert [a["name"] for a in answer["attributes"]] == ["Color"]
    assert [o["value"] for o in answer["attributes"][0]["options"]] == ["Black", "Lavender", "Mist Blue", "Sage", "White"]
    assert len(answer["variants"]) == 10 and [v["id"] for v in answer["variants"] if v["is_selected"]] == [IPHONE]
    lavender = by_id(answer["variants"], "MOBHQV9YDG7CGRAM")
    assert lavender["title"] == "Apple iPhone 17 (Lavender, 256 GB)" and lavender["brand"] == "Apple"
    assert lavender["item_id"] == "itm5c650337c09ee" and lavender["listing_id"] == "LSTMOBHQV9YDG7CGRAMOQWOKL"
    assert lavender["attributes"] == [{"name": "Color", "value": "Lavender"}] and lavender["is_available"] is True
    assert lavender["pricing"]["price"] == 89100 and lavender["pricing"]["mrp"] == 99900
    assert lavender["link"] == "https://www.flipkart.com/apple-iphone-17-lavender-256-gb/p/itm5c650337c09ee?pid=MOBHQV9YDG7CGRAM"
    assert len(lavender["images"]) == 11
    keys_are_snake_case(answer)


def test_no_variants():
    assert parsers.parse_variants(response("variants_none.json")["productSwatchDetails"], LAPTOP) is None


# ---- compare -------------------------------------------------------------------------

def test_compare_two_phones():
    answer = parsers.parse_compare(response("compare_two_phones.json"), [IPHONE, "MOBHQCH6FPTX5FZ2"])
    assert answer["title"] == "Compare Apple iPhone 17 (Black, 256 GB) vs others" and answer["vertical"] == "mobile"
    phone = answer["products"][0]
    assert phone["id"] == IPHONE and phone["title"] == "Apple iPhone 17 (Black, 256 GB)"
    assert phone["pricing"] == {"price": 89100, "mrp": 99900, "selling_price": 99900, "discount_percent": 10,
                                "currency": "INR", "price_type": "SPECIAL_PRICE", "exchange_price": 35350}
    assert phone["rating"]["average"] == 4.6 and phone["rating"]["count"] == 50542
    assert phone["seller"] == {"name": "GRAHGOODS RETAIL", "rating": 4.8, "listing_id": "LSTMOBHQV9YCUG4ZQZKUTWGGY",
                               "sellers_count": 1}
    assert phone["return_policy"] == "7 Days Replacement Policy" and phone["is_in_stock"] is True
    assert {"id": "storage", "name": "Storage", "values": ["256 GB", "512 GB"]} in phone["variant_options"]
    assert len(answer["features"]) == 23
    sim = answer["features"][0]
    assert sim == {"group": "General Features", "name": "SIM Type", "is_different": False,
                   "values": [{"product_id": IPHONE, "value": "Dual Sim"}, {"product_id": "MOBHQCH6FPTX5FZ2", "value": "Dual Sim"}]}
    keys_are_snake_case(answer)


def test_compare_without_comparable_features():
    answer = parsers.parse_compare(response("compare_fashion_no_features.json"), [TSHIRT])
    assert answer["features"] == [] and answer["products"][0]["id"] == TSHIRT
    assert answer["products"][0]["pricing"]["price"] == 285


# ---- suggestions ---------------------------------------------------------------------

def test_suggestions():
    rows = parsers.parse_suggestions(response("suggestions_iphone.json"))
    assert len(rows) == 10
    assert rows[0] == {"text": "iphone 15", "type": "query_store", "category": "Mobiles", "category_id": "tyy,4io",
                       "image": rows[0]["image"], "link": "https://www.flipkart.com/search?q=iphone+15&sid=tyy,4io"}
    assert rows[0]["image"].startswith("https://rukminim1.flixcart.com/image/1500/1500/")
    plain = next(r for r in rows if r["type"] == "query")
    assert plain["category"] is None and plain["category_id"] is None and plain["link"].startswith("https://www.flipkart.com/search?q=")
    assert parsers.parse_suggestions(response("suggestions_none.json")) == []


# ---- the transport's reading of the site's answers -----------------------------------

class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text

    def json(self):
        return json.loads(self.text)


def test_classify_reads_the_sites_error_bodies():
    with pytest.raises(fetch.FlipkartNotFound) as e:
        fetch._classify(_Resp(500, raw("error_reviews_unknown.json")), "reviews of MOBZZZZZZZZZZZZZ page 1")
    assert "not found" in str(e.value)
    with pytest.raises(fetch.FlipkartNotFound):
        fetch._classify(_Resp(404, '{"ERROR_MESSAGE":"Url not found!!","STATUS_CODE":404,"RESPONSE":null}'), "list")
    with pytest.raises(fetch.FlipkartBadRequest) as e:
        fetch._classify(_Resp(400, raw("error_compare_two_kinds.json")), "comparison")
    assert str(e.value) == "Selected products cannot be compared because they belong to different verticals"
    for status in (401, 403, 429):
        with pytest.raises(fetch.FlipkartBlocked) as e:
            fetch._classify(_Resp(status, "<html><body><h1>429 Too Many Requests</h1></body></html>"), "product X")
        assert e.value.status == status
    # the sellers call's bare 500 stays an upstream error: fetch_sellers settles it with a summary call
    with pytest.raises(fetch.FlipkartUpstreamError) as e:
        fetch._classify(_Resp(500, raw("error_sellers_unknown.json")), "sellers of X")
    assert not isinstance(e.value, (fetch.FlipkartNotFound, fetch.FlipkartBlocked)) and e.value.status == 500
    assert fetch._classify(_Resp(200, "{}"), "anything") is None


def test_response_needs_the_envelope():
    assert fetch._response(_Resp(200, raw("summary_unknown.json")), "summary") == {}
    with pytest.raises(fetch.FlipkartBlocked):
        fetch._response(_Resp(200, "<html>hello</html>"), "list")
    with pytest.raises(fetch.FlipkartUpstreamError):
        fetch._response(_Resp(200, '{"RESPONSE": null}'), "list")


def test_compare_unknown_ids_is_not_found(monkeypatch):
    def refuse(url, body, label, **kw):
        raise fetch.FlipkartBadRequest(json.loads(raw("error_compare_unknown.json"))["ERROR_MESSAGE"])
    monkeypatch.setattr(fetch, "_post", refuse)
    with pytest.raises(fetch.FlipkartNotFound):
        fetch.fetch_compare([IPHONE, "MOBZZZZZZZZZZZZZ"])


def test_client_headers_are_the_pages_own():
    desktop, mobile = fetch.DESKTOP_HEADERS, fetch.MOBILE_HEADERS
    assert set(desktop) == {"accept", "content-type", "origin", "referer", "sec-fetch-dest", "sec-fetch-mode",
                            "sec-fetch-site", "x-user-agent"}
    assert desktop["origin"] == "https://www.flipkart.com" and desktop["referer"] == "https://www.flipkart.com/"
    assert desktop["x-user-agent"].startswith("Mozilla/5.0 (") and desktop["x-user-agent"].endswith(" FKUA/website/42/website/Desktop")
    assert mobile["x-user-agent"].endswith(" FKUA/msite/0.0.4/msite/Mobile")
    assert "accept-language" not in desktop and "user-agent" not in desktop and "cookie" not in desktop


def test_product_page_has_its_own_longer_retry(monkeypatch):
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 5:
            raise fetch.FlipkartBlocked("HTTP 429 for product X", 429)
        return "ok"
    monkeypatch.setattr(fetch.config, "FLIPKART_PRODUCT_MAX_RETRIES", 6)
    monkeypatch.setattr(fetch.config, "FLIPKART_PRODUCT_RETRY_BACKOFF", 0)
    monkeypatch.setattr(fetch, "_drop_session", lambda: None)
    assert fetch._retrying_product(flaky) == "ok" and len(calls) == 5
    calls.clear()
    monkeypatch.setattr(fetch.config, "FLIPKART_PRODUCT_MAX_RETRIES", 2)
    with pytest.raises(fetch.FlipkartBlocked):
        fetch._retrying_product(flaky)
    assert len(calls) == 2

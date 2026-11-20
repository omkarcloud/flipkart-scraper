"""Offline tests for the /flipkart/* request schemas and the reference
resolvers.

    python -m pytest flipkart/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flipkart import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

IPHONE = "MOBHQV9YCUG4ZQZK"
PRODUCT_LINK = "https://www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK"
CATEGORY_LINK = "https://www.flipkart.com/mobiles/pr?sid=tyy,4io"


def errors_of(schema, query):
    data, error = load_query(schema, query)
    assert data is None, f"expected a refusal, got {data}"
    return error["errors"]


def loaded(schema, query):
    data, error = load_query(schema, query)
    assert error is None, error
    return data


# ---- refs: products ------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    (IPHONE, IPHONE),
    (" mobhqv9ycug4zqzk ", IPHONE),
    ("itmc61b40459dd98", "itmc61b40459dd98"),
    ("ITMC61B40459DD98", "itmc61b40459dd98"),           # an item id can have 16 characters, like a pid
    (PRODUCT_LINK, IPHONE),
    (PRODUCT_LINK + "&lid=LSTMOBHQV9YCUG4ZQZKUTWGGY&marketplace=FLIPKART&q=iphone", IPHONE),
    ("https://www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98", "itmc61b40459dd98"),
    ("www.flipkart.com/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK", IPHONE),
    ("flipkart.com/x/product-reviews/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK", IPHONE),
    ("https://www.flipkart.com/x/product-reviews/itmc61b40459dd98", "itmc61b40459dd98"),
    ("/sellers?pid=MOBHQV9YCUG4ZQZK", IPHONE),
    ("https://dl.flipkart.com/dl/x/p/itm399e2aba177fa?pid=COMHRZ9YFGRPYRMY", "COMHRZ9YFGRPYRMY"),
    ("//www.flipkart.com/x/p/x?pid=COMHRZ9YFGRPYRMY", "COMHRZ9YFGRPYRMY"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", [
    "", "iphone 17", "MOBHQV9YCUG4ZQZ", "MOBHQV9YCUG4ZQZKX1", CATEGORY_LINK, "https://www.flipkart.com/",
    "https://www.flipkart.com/search?q=iphone",
])
def test_resolve_product_rejects(value):
    with pytest.raises(ValueError) as e:
        refs.resolve_product(value)
    assert "product id (MOBHQV9YCUG4ZQZK)" in str(e.value)


def test_resolve_product_names_a_foreign_link():
    with pytest.raises(ValueError) as e:
        refs.resolve_product("https://www.amazon.in/dp/B0CHX1W1XY?pid=MOBHQV9YCUG4ZQZK")
    assert str(e.value).startswith("Not a flipkart.com link")


def test_resolve_products():
    joined = refs.resolve_bulk_products(f"{IPHONE}, {PRODUCT_LINK}&x=a,b COMHRZ9YFGRPYRMY\nitmc61b40459dd98")
    assert joined == f"{IPHONE},COMHRZ9YFGRPYRMY,itmc61b40459dd98"
    assert refs.split_products(joined) == [IPHONE, "COMHRZ9YFGRPYRMY", "itmc61b40459dd98"]
    with pytest.raises(ValueError) as e:
        refs.resolve_bulk_products(",".join(f"MOB{n:013d}" for n in range(101)))
    assert str(e.value) == "At most 100 products in one call (101 given)."
    with pytest.raises(ValueError) as e:
        refs.resolve_compare_products(IPHONE)
    assert str(e.value).startswith("Give at least 2 products")
    with pytest.raises(ValueError) as e:
        refs.resolve_compare_products(",".join(f"MOB{n:013d}" for n in range(5)))
    assert str(e.value) == "At most 4 products in one call (5 given)."


# ---- refs: categories ----------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("tyy,4io", "tyy,4io"),
    ("tyy/4io", "tyy,4io"),
    (" TYY , 4IO ", "tyy,4io"),
    ("tyy", "tyy"),
    ("clo,ash,ank,edy", "clo,ash,ank,edy"),
    (CATEGORY_LINK, "tyy,4io"),
    (CATEGORY_LINK + "&q=samsung&sort=price_asc", "tyy,4io"),
    ("/mobiles/pr?sid=tyy%2C4io", "tyy,4io"),
    ("www.flipkart.com/mobiles/apple~brand/pr?sid=tyy,4io&marketplace=FLIPKART", "tyy,4io"),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


@pytest.mark.parametrize("value, message", [
    ("mobiles", "Must be a Flipkart category id"),
    ("", "Must be a Flipkart category id"),
    ("tyy,4io,mobiles", "Must be a Flipkart category id"),
    ("https://www.flipkart.com/mobiles/pr", "carries no category id"),
    (PRODUCT_LINK, "carries no category id"),
    ("https://www.amazon.in/s?sid=tyy", "Not a flipkart.com link"),
])
def test_resolve_category_rejects(value, message):
    with pytest.raises(ValueError) as e:
        refs.resolve_category(value)
    assert message in str(e.value)


def test_links_and_pictures():
    assert refs.clean_product_link("/apple-iphone-17-black-256-gb/p/itmc61b40459dd98?pid=MOBHQV9YCUG4ZQZK&lid=L&fm=x") == PRODUCT_LINK
    assert refs.pid_of_link("/a/p/itmx?pid=mobhqv9ycug4zqzk&x=1") == IPHONE and refs.pid_of_link("/a/p/itmx") is None
    assert refs.item_id_of_link(PRODUCT_LINK) == "itmc61b40459dd98"
    assert refs.category_id_of("tyy/4io") == "tyy,4io" and refs.category_id_of("/mobiles/pr?sid=tyy,4io&q=x") == "tyy,4io"
    assert refs.category_id_of("/") is None and refs.category_id_of(None) is None
    assert refs.category_link("tyy,4io", "/mobiles/pr?sid=tyy,4io&q=x") == CATEGORY_LINK
    assert refs.category_link("tyy,4io") == "https://www.flipkart.com/x/pr?sid=tyy,4io"
    assert refs.image("https://rukminim1.flixcart.com/image/{@width}/{@height}/a/b.jpeg?q={@quality}") == \
        "https://rukminim1.flixcart.com/image/1500/1500/a/b.jpeg?q=70"
    assert refs.image(None) is None and refs.absolute("http://www.flipkart.com/x") == "https://www.flipkart.com/x"
    assert refs.product_uri(IPHONE) == "/x/p/x?pid=MOBHQV9YCUG4ZQZK" and refs.product_uri("itmc61b40459dd98") == "/x/p/itmc61b40459dd98"
    assert refs.reviews_uri(IPHONE, "MOST_RECENT") == "/x/product-reviews/x?pid=MOBHQV9YCUG4ZQZK&sortOrder=MOST_RECENT"


def test_filter_pairs():
    assert refs.parse_filters("ram_capacity:16 GB, processor:Core i5") == [("ram_capacity", "16 GB"), ("processor", "Core i5")]
    assert refs.parse_filters("usage:Everyday Use, Office, Student") == [("usage", "Everyday Use, Office, Student")]
    assert refs.parse_filters("RAM_Capacity : 16 GB,ram_capacity:16 GB") == [("ram_capacity", "16 GB")]
    for bad in ("16 GB", "ram capacity:16 GB", "ram_capacity:", ":16 GB"):
        with pytest.raises(ValueError) as e:
            refs.parse_filters(bad)
        assert "id:value" in str(e.value)
    with pytest.raises(ValueError) as e:
        refs.parse_filters("brand:HP")
    assert str(e.value) == "The `brand` filter has its own param: brand."
    with pytest.raises(ValueError) as e:
        refs.parse_filters("price_range:1")
    assert "min_price / max_price" in str(e.value)


# ---- products/search -----------------------------------------------------------------

def test_search_defaults():
    data = loaded(schemas.ProductsSearchSchema, {"query": " gaming   laptop "})
    assert data == {"query": "gaming laptop", "category": None, "page": 1, "sort": "relevance", "min_price": None,
                    "max_price": None, "brand": None, "min_rating": None, "min_discount": None, "f_assured": None,
                    "include_out_of_stock": None, "filters": None}


def test_search_takes_every_filter():
    data = loaded(schemas.ProductsSearchSchema, {
        "query": "laptop", "category": CATEGORY_LINK, "page": "41", "sort": "PRICE_ASC", "min_price": "40000",
        "max_price": "60000.5", "brand": "HP, dell,hp", "min_rating": "4", "min_discount": "30", "f_assured": "true",
        "include_out_of_stock": "0", "filters": "ram_capacity:16 GB, processor:Core i5"})
    assert data["category"] == "tyy,4io" and data["page"] == 41 and data["sort"] == "price_asc"
    assert data["min_price"] == 40000 and data["max_price"] == 60000.5 and data["brand"] == ["HP", "dell"]
    assert data["min_rating"] == 4 and data["min_discount"] == 30 and data["f_assured"] is True
    assert data["include_out_of_stock"] is False       # false is an answer of its own: leave them out
    assert data["filters"] == [["ram_capacity", "16 GB"], ["processor", "Core i5"]]


@pytest.mark.parametrize("query, field, message", [
    ({}, "query", "Missing data for required field."),
    ({"query": "laptop", "page": "42"}, "page", "Must be greater than or equal to 1 and less than or equal to 41."),
    ({"query": "laptop", "page": "0"}, "page", "Must be greater than or equal to 1 and less than or equal to 41."),
    ({"query": "laptop", "sort": "cheapest"}, "sort", "Must be one of: relevance, popularity, price_asc, price_desc, recency_desc."),
    ({"query": "laptop", "min_rating": "5"}, "min_rating", "Must be one of: 4, 3, 2, 1."),
    ({"query": "laptop", "min_discount": "25"}, "min_discount", "Must be one of: 50, 40, 30, 20, 10."),
    ({"query": "laptop", "min_price": "-1"}, "min_price", "Must be greater than or equal to 0."),
    ({"query": "laptop", "min_price": "500", "max_price": "100"}, "min_price", "min_price is above max_price."),
    ({"query": "laptop", "f_assured": "maybe"}, "f_assured", "Must be true or false."),
    ({"query": "laptop", "filters": "brand:HP"}, "filters", "The `brand` filter has its own param: brand."),
    ({"query": "laptop", "category": "mobiles"}, "category", "Must be a Flipkart category id (tyy,4io)"),
    ({"query": "laptop", "url": "https://www.flipkart.com/search?q=x"}, "url", "Unknown field."),
])
def test_search_rejects(query, field, message):
    errors = errors_of(schemas.ProductsSearchSchema, query)
    assert field in errors and any(message in m for m in errors[field]), errors


# ---- categories ----------------------------------------------------------------------

def test_category_routes():
    assert loaded(schemas.CategoriesProductsSchema, {"category": "tyy/4io", "sort": "popularity"})["category"] == "tyy,4io"
    assert "query" not in loaded(schemas.CategoriesProductsSchema, {"category": "tyy"})
    assert errors_of(schemas.CategoriesProductsSchema, {})["category"] == ["Missing data for required field."]
    assert "Unknown field." in errors_of(schemas.CategoriesProductsSchema, {"category": "tyy", "query": "x"})["query"]
    assert loaded(schemas.CategoriesListSchema, {}) == {"category": None}
    assert loaded(schemas.CategoriesListSchema, {"category": CATEGORY_LINK}) == {"category": "tyy,4io"}
    assert "category id (tyy,4io)" in errors_of(schemas.CategoriesListSchema, {"category": "electronics"})["category"][0]


# ---- product routes ------------------------------------------------------------------

def test_product_takes_an_id_or_a_link():
    assert loaded(schemas.ProductSchema, {"product": PRODUCT_LINK}) == {"product": IPHONE}
    assert loaded(schemas.ProductSchema, {"product": "itmc61b40459dd98"}) == {"product": "itmc61b40459dd98"}
    assert errors_of(schemas.ProductSchema, {})["product"] == ["Missing data for required field."]
    assert "product id (MOBHQV9YCUG4ZQZK)" in errors_of(schemas.ProductSchema, {"product": "iphone 17"})["product"][0]
    assert "Unknown field." in errors_of(schemas.ProductSchema, {"product": IPHONE, "id": IPHONE})["id"]


def test_reviews_schema():
    assert loaded(schemas.ProductsReviewsSchema, {"product": IPHONE}) == {"product": IPHONE, "page": 1, "sort": "MOST_HELPFUL"}
    data = loaded(schemas.ProductsReviewsSchema, {"product": IPHONE, "page": "20", "sort": "Negative_First"})
    assert data["page"] == 20 and data["sort"] == "NEGATIVE_FIRST"
    errors = errors_of(schemas.ProductsReviewsSchema, {"product": IPHONE, "page": "21", "sort": "newest"})
    assert errors["page"] == ["Must be greater than or equal to 1 and less than or equal to 20."]
    assert errors["sort"] == ["Must be one of: most_helpful, most_recent, positive_first, negative_first."]


def test_offers_schema():
    assert loaded(schemas.ProductsOffersSchema, {"product": IPHONE}) == {"product": IPHONE, "pincode": None}
    assert loaded(schemas.ProductsOffersSchema, {"product": IPHONE, "pincode": " 560001 "})["pincode"] == "560001"
    for bad in ("56000", "5600011", "abcdef", "060001"):
        assert errors_of(schemas.ProductsOffersSchema, {"product": IPHONE, "pincode": bad})["pincode"] == \
            ["An Indian pincode has 6 digits (560001)."]


def test_bulk_and_compare_schemas():
    assert loaded(schemas.ProductsBulkSchema, {"products": f"{IPHONE},{PRODUCT_LINK}, COMHRZ9YFGRPYRMY"}) == \
        {"products": f"{IPHONE},COMHRZ9YFGRPYRMY"}
    assert errors_of(schemas.ProductsBulkSchema, {})["products"] == ["Missing data for required field."]
    assert "product id (MOBHQV9YCUG4ZQZK)" in errors_of(schemas.ProductsBulkSchema, {"products": "iphone"})["products"][0]
    assert loaded(schemas.ProductsCompareSchema, {"products": f"{IPHONE},MOBHQCH6FPTX5FZ2"}) == \
        {"products": f"{IPHONE},MOBHQCH6FPTX5FZ2"}
    assert errors_of(schemas.ProductsCompareSchema, {"products": IPHONE})["products"][0].startswith("Give at least 2 products")
    five = ",".join(f"MOB{n:013d}" for n in range(5))
    assert errors_of(schemas.ProductsCompareSchema, {"products": five})["products"] == ["At most 4 products in one call (5 given)."]


def test_suggestions_schema():
    assert loaded(schemas.SearchSuggestionsSchema, {"query": " iph "}) == {"query": "iph"}
    assert errors_of(schemas.SearchSuggestionsSchema, {})["query"] == ["Missing data for required field."]
    assert "query" in errors_of(schemas.SearchSuggestionsSchema, {"query": "x" * 101})


# ---- empty params (a form that sends every field) ------------------------------------

VALID = {"query": "laptop", "product": IPHONE, "products": f"{IPHONE},MOBHQCH6FPTX5FZ2", "category": "tyy,4io"}
ALL = [schemas.ProductsSearchSchema, schemas.CategoriesProductsSchema, schemas.CategoriesListSchema, schemas.ProductSchema,
       schemas.ProductsReviewsSchema, schemas.ProductsOffersSchema, schemas.ProductsBulkSchema,
       schemas.ProductsCompareSchema, schemas.SearchSuggestionsSchema]


@pytest.mark.parametrize("schema_cls", ALL, ids=lambda c: c.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema_cls):
    fields = {field.data_key or name: field for name, field in schema_cls().fields.items()}
    base = {key: VALID[key] for key, field in fields.items() if field.required}
    expected = loaded(schema_cls, base)
    for key, field in fields.items():
        data, error = load_query(schema_cls, dict(base, **{key: ""}))      # raises (= bottle 500) on a crash
        if field.required:
            assert data is None and key in error["errors"]
        else:
            assert error is None and data == expected, key
    everything = {key: "  " for key in fields if key not in base}
    assert load_query(schema_cls, dict(base, **everything)) == (expected, None)


def test_an_empty_switch_is_not_false():
    data = loaded(schemas.ProductsSearchSchema, {"query": "laptop", "include_out_of_stock": "", "f_assured": "",
                                                 "page": "", "sort": "", "min_price": "", "min_rating": ""})
    assert data["include_out_of_stock"] is None and data["f_assured"] is None      # the list's own default, not "leave them out"
    assert (data["page"], data["sort"], data["min_price"], data["min_rating"]) == (1, "relevance", None, None)
    assert loaded(schemas.ProductsReviewsSchema, {"product": IPHONE, "page": "", "sort": ""}) == \
        {"product": IPHONE, "page": 1, "sort": "MOST_HELPFUL"}
    # a filled value is still checked, and an empty param no schema knows is still refused
    assert loaded(schemas.ProductsSearchSchema, {"query": "laptop", "include_out_of_stock": "false"})["include_out_of_stock"] is False
    assert "page" in errors_of(schemas.ProductsSearchSchema, {"query": "laptop", "page": "abc"})
    assert errors_of(schemas.ProductsSearchSchema, {"query": "laptop", "url": ""})["url"] == ["Unknown field."]


def test_every_field_is_described():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and name.endswith("Schema") and not name.startswith("_") \
                and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"

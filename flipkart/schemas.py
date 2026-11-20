"""Marshmallow request schemas for every /flipkart/* route.

ONE param per input (never a sibling `url` / `id` pair):

    product    a product id (MOBHQV9YCUG4ZQZK) OR a flipkart.com product
               link; a link that carries no pid is read by its item id
    products   several of those, comma-separated
    category   a category id (tyy,4io) OR a flipkart.com category link

The two listing routes (products/search, categories/products) share sort,
the filters every list has (price, brand, rating, discount, F-Assured, out
of stock) and `filters`, which takes the category's own filters as
"id:value" pairs from the `filters` a result page returns. The site serves
the first 1,000 products of a list (24 or 40 a page), so `page` stops at
41; reviews come 10 a page, 20 pages per sort order.
"""
from marshmallow import ValidationError, fields, pre_load, validate, validates_schema

from schema_fields import BaseSchema, ChoiceField, Flag, PageField, Price, QueryField, RefField, StrippedString
from flipkart import refs
from scraper_utils.schema import max_length as _max_length

MAX_FILTER_TEXT = 600
MAX_BRAND_TEXT = 300
MAX_SUGGESTION_QUERY = 100


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class BulkProductsField(RefField):
    """'MOBHQV9YCUG4ZQZK, <link>, ...' -> the refs joined by commas, in
    order, repeats dropped (up to 100)."""
    resolver = staticmethod(refs.resolve_bulk_products)


class CompareProductsField(RefField):
    """2 to 4 products, comma-separated."""
    resolver = staticmethod(refs.resolve_compare_products)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class PincodeField(StrippedString):
    """An Indian pincode, 6 digits."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        if not refs.PINCODE_RE.match(value):
            raise ValidationError("An Indian pincode has 6 digits (560001).")
        return value


class BrandsField(StrippedString):
    """'HP, Dell' -> ['HP', 'Dell']."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        kwargs.setdefault("validate", _max_length(MAX_BRAND_TEXT))
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        try:
            return refs.parse_brands(value) or None
        except ValueError as e:
            raise ValidationError(str(e))


class FiltersField(StrippedString):
    """'ram_capacity:16 GB, processor:Core i5' -> [[facet id, value], ...]."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("load_default", None)
        kwargs.setdefault("validate", _max_length(MAX_FILTER_TEXT))
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        if value is None:
            return None
        try:
            return [list(pair) for pair in refs.parse_filters(value)] or None
        except ValueError as e:
            raise ValidationError(str(e))


class OneOfInt(fields.Integer):
    """An optional whole number out of a fixed set."""

    def __init__(self, choices, **kwargs):
        kwargs.setdefault("load_default", None)
        kwargs.setdefault("validate", validate.OneOf(
            list(choices), error="Must be one of: " + ", ".join(str(c) for c in choices) + "."))
        super().__init__(strict=False, **kwargs)


class _Schema(BaseSchema):
    """What every /flipkart/* schema shares."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`page=`, `include_out_of_stock=`: a
        form that sends every field) is the absent param. Left in,
        `include_out_of_stock=` and `f_assured=` loaded as false, so the
        list was asked without its out-of-stock products (or refused for a
        switch it lacks), and `page=`, `min_price=`, `min_rating=` were
        refused as "not a valid integer" / "number". A required param sent
        empty is still refused, and so is a param no schema knows."""
        optional = {field.data_key or name for name, field in self.fields.items() if not field.required}
        return {key: value for key, value in data.items()
                if not (key in optional and isinstance(value, str) and not value.strip())}


class _ListingSchema(_Schema):
    """What the two listing routes share."""
    page = PageField(max_page=refs.MAX_LIST_PAGE, metadata={
        "description": "page of results, 1 to 41: Flipkart serves the first 1,000 products of a list (24 a page in "
                       "list view, 40 in grid view) and an empty page after them"})
    sort = ChoiceField(refs.SORTS, load_default=refs.SORTS["relevance"], metadata={
        "description": "relevance (default), popularity, price_asc, price_desc or recency_desc (newest first)"})
    min_price = Price(metadata={"description": "lowest price, in rupees"})
    max_price = Price(metadata={"description": "highest price, in rupees"})
    brand = BrandsField(metadata={
        "description": "one brand or several, comma-separated (HP, Dell); the names are in the `brand` filter of a result page"})
    min_rating = OneOfInt(refs.MIN_RATINGS, metadata={
        "description": "only products rated this many stars or more: 4, 3, 2 or 1"})
    min_discount = OneOfInt(refs.MIN_DISCOUNTS, metadata={
        "description": "only products discounted this many percent or more: 50, 40, 30, 20 or 10"})
    f_assured = Flag(metadata={"description": "true = only F-Assured products"})
    include_out_of_stock = Flag(metadata={
        "description": "true = also list products that are out of stock, false = leave them out; without it, the "
                       "list's own default (a search usually hides them, some categories show them)"})
    filters = FiltersField(metadata={
        "description": "the list's own filters as id:value pairs, comma-separated (ram_capacity:16 GB, processor:Core i5); "
                       "the ids and values are in the `filters` of a result page"})

    @validates_schema
    def _price_range(self, data, **kwargs):
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            raise ValidationError("min_price is above max_price.", "min_price")


class ProductsSearchSchema(_ListingSchema):
    query = QueryField(metadata={"description": "what to search for (laptop, iphone 17, running shoes)"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "search inside one category: a category id (tyy,4io) or a flipkart.com category link"})


class CategoriesProductsSchema(_ListingSchema):
    category = CategoryRefField(metadata={
        "description": "a category id (tyy,4io) or a flipkart.com category link; /flipkart/categories/list has the ids"})


class CategoriesListSchema(_Schema):
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "a category id (tyy) or a flipkart.com category link, to list the categories under it; "
                       "without it, the top categories"})


class ProductSchema(_Schema):
    product = ProductRefField(metadata={
        "description": "a Flipkart product id (MOBHQV9YCUG4ZQZK) or a flipkart.com product link"})


class ProductsReviewsSchema(ProductSchema):
    page = PageField(max_page=refs.MAX_REVIEWS_PAGE, metadata={
        "description": "page of reviews, 1 to 20: Flipkart serves 10 a page and 200 per sort order"})
    sort = ChoiceField(refs.REVIEW_SORTS, load_default=refs.REVIEW_SORTS["most_helpful"], metadata={
        "description": "most_helpful (default), most_recent, positive_first or negative_first"})


class ProductsOffersSchema(ProductSchema):
    pincode = PincodeField(metadata={
        "description": "a 6-digit Indian pincode: only the sellers that deliver there, with their delivery dates"})


class ProductsBulkSchema(_Schema):
    products = BulkProductsField(metadata={
        "description": "up to 100 product ids or flipkart.com product links, comma-separated"})


class ProductsCompareSchema(_Schema):
    products = CompareProductsField(metadata={
        "description": "2 to 4 product ids or flipkart.com product links of one kind (four phones), comma-separated"})


class SearchSuggestionsSchema(_Schema):
    query = QueryField(max_length=MAX_SUGGESTION_QUERY, metadata={
        "description": "the text typed so far (iph, running sh)"})

"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from flipkart import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # everything on the product page: price, ratings, specs, images, seller, variants
    save("products_details.json", run(schemas.ProductSchema, api.products_details, product='NKCHG828UGZNG9XV'))

    # Flipkart's live search-box suggestions, with category, image and link
    save("search_suggestions.json", run(schemas.SearchSuggestionsSchema, api.search_suggestions, query='iphone'))

    # a page of products (24 or 40) with price, rating, specs and images, plus the list's own filters
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='raspberry pi'))

"""Cache TTL per /flipkart/* surface (cache.py, keyed on the validated
params). Flipkart reprices through the day (sale prices, "Only few left"),
so nothing that carries a price is kept for long.
"""
from datetime import timedelta

# products/search, categories/products: prices and the sponsored slots
# change through the day; the order of a list far less
LISTING_CACHE = timedelta(minutes=30)
# the product page behind products/details (and behind every endpoint asked
# with a link that names no pid): price and stock move, the specifications do
# not; the page call is also the one the site rate limits
PRODUCT_CACHE = timedelta(hours=1)
# products/offers: what a buyer checks right before buying
OFFERS_CACHE = timedelta(minutes=15)
# products/bulk: the price-watch call, asked again and again for the same ids
BULK_CACHE = timedelta(minutes=15)
# products/variants: prices per variant
VARIANTS_CACHE = timedelta(hours=1)
# products/compare: prices and the feature table
COMPARE_CACHE = timedelta(hours=1)
# products/reviews: a popular product gains a few reviews a day
REVIEWS_CACHE = timedelta(hours=6)
# search/suggestions: the suggestion index follows what people search for
SUGGESTIONS_CACHE = timedelta(hours=12)
# categories/list: the category tree moves with merchandising changes
CATEGORIES_CACHE = timedelta(hours=24)

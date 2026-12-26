# 🚀 Flipkart Scraper

Flipkart Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Flipkart data for free.

## ✨ What Can I Get?

- 🛍️ **Full details on 150M+ products** — price & MRP, discount, ratings, specs, highlights, every image, seller, variants & return policy
- 🔎 **Search 80+ categories with 5 sort orders** — price, brand, rating, discount, F-Assured & stock filters, plus each list's own filters and live autocomplete
- 🏪 **Every seller's offer from 1.4M+ sellers** — price, seller rating & scores, delivery date for your pincode, returns & bank offers
- ⭐ **Reviews, variants & 100 products per call** — reviews with photos & helpful votes, every colour and storage variant, specs compared side by side

## 🛍️ Example: A Full Flipkart Product

```json
{
  "id": "NKCHG828UGZNG9XV",
  "title": "JewelryMiguel Invisible Necklace For Women Cubic Zirconia Gold-plated Plated Alloy Necklace",
  "brand": "JewelryMiguel",
  "link": "https://www.flipkart.com/jewelrymiguel-invisible-necklace-women-cubic-zirconia-gold-plated-plated-alloy/p/itm3d33c65122cc0?pid=NKCHG828UGZNG9XV",
  "breadcrumbs": [
    { "name": "Jewellery", "category_id": "mcr", "link": "https://www.flipkart.com/jewellery/pr?sid=mcr" },
    { "name": "Necklaces", "category_id": "mcr,96v,0vq,izm", "link": "https://www.flipkart.com/necklaces-chains/necklaces/pr?sid=mcr,96v,0vq,izm" }
  ],
  "description": "This invisible necklace for women is designed for those who prefer jewellery that looks elegant without being heavy.",
  "key_attributes": [{ "name": "Color", "value": "Gold" }, { "name": "Occasion", "value": "Wedding & Engagement, Party, Love" }],
  "images": ["https://rukminim1.flixcart.com/image/1500/1500/xif0q/necklace-chain/f/n/i/1-5-small-ful-goldmoti-inv-hgv-necklace-jewelrymiguel-original-imahg828ykgw7p2u.jpeg?q=70"],
  "pricing": { "price": 130, "mrp": 999, "discount_percent": 87, "currency": "INR" },
  "rating": {
    "average": 4.0, "count": 2972, "review_count": 200,
    "breakup": [{ "stars": 5, "count": 1431 }, { "stars": 4, "count": 717 }],
    "aspects": [{ "name": "Design", "rating": 4.1 }, { "name": "Value for Money", "rating": 3.9 }]
  },
  "availability": "in_stock",
  "policies": ["Cancellation upto 24hrs", "10-Day Return", "Cash on Delivery"],
  "specifications": [
    { "name": "Body and design features", "specifications": [{ "name": "Base material", "value": "Alloy" }, { "name": "Gemstone", "value": "Cubic Zirconia" }] }
  ],
  "seller": { "name": "Rudrakavach", "rating": 4, "years_on_flipkart": 6, "products_sold": 17600, "quality_score_percent": 76, "speed_score_percent": 90 },
  "selected_variant": [{ "name": "color", "value": "Gold" }]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Flipkart Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/flipkart-scraper
cd flipkart-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=NKCHG828UGZNG9XV"
```

```json
{
  "id": "NKCHG828UGZNG9XV",
  "item_id": "itm3d33c65122cc0",
  "title": "JewelryMiguel Invisible Necklace For Women Cubic Zirconia Gold-plated Plated Alloy Necklace",
  "brand": "JewelryMiguel",
  "link": "https://www.flipkart.com/jewelrymiguel-invisible-necklace-women-cubic-zirconia-gold-plated-plated-alloy/p/itm3d33c65122cc0?pid=NKCHG828UGZNG9XV",
  "category_id": "mcr,96v,0vq,izm",
  "key_attributes": [{ "name": "Color", "value": "Gold" }, { "name": "Occasion", "value": "Wedding & Engagement, Party, Love" }],
  "images_count": 5,
  "pricing": { "price": 130, "mrp": 999, "selling_price": 130, "discount_percent": 87, "currency": "INR" },
  "rating": { "average": 4.0, "count": 2979, "review_count": 200 },
  "availability": "in_stock",
  "is_in_stock": true,
  "is_cod_available": true,
  "return_policy": "10_day_returns_lifestyle",
  "policies": ["Cancellation upto 24hrs", "10-Day Return", "Cash on Delivery"],
  "seller": { "id": "3b8db7653751426e", "name": "Rudrakavach", "rating": 4, "years_on_flipkart": 6, "products_sold": 17600 },
  "selected_variant": [{ "name": "color", "value": "Gold" }]
}
```

All 10 endpoints are now live at `http://localhost:8000`.

Flipkart's own JSON API answers home and cloud IPs alike, so there is nothing to set up. Flipkart rate limits its product page (about 4 of 10 tries get HTTP 429), and the scraper simply retries it for you.

## 📚 Endpoints

10 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | Everything on a product page in a single call |
| Search Suggestions | `/search/suggestions` | Flipkart's live autocomplete for anything shoppers type |
| Search Products | `/products/search` | 24–40 products per page with 5 sort orders and rich filters |
| Product Reviews | `/products/reviews` | Reviews with photos, verified-buyer flags and helpful votes |
| Product Offers | `/products/offers` | Every seller's price, rating, delivery date and bank offers |
| Product Variants | `/products/variants` | Every colour and storage variant with its own price and stock |
| Compare Products | `/products/compare` | 2–4 products side by side, spec by spec |
| Bulk Products | `/products/bulk` | Prices, specs and images for up to 100 products in one call |
| Categories | `/categories/list` | Every top category and its subcategories, with product counts |
| Category Products | `/categories/products` | Any category's products with 5 sort orders and its own filters |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/flipkart-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=flipkart-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/flipkart-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=flipkart-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://flipkart-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"product": "NKCHG828UGZNG9XV"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Flipkart Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/flipkart-scraper-github-whatsapp)

[![Ask Us by Email about Flipkart Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Flipkart%20Scraper%20API&body=I%20need%20help%20using%20the%20Flipkart%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/flipkart-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/flipkart-scraper)

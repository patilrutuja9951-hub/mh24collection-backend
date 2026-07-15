# store app — conventions for future work

## Image pipeline

Product images are automatically optimized on save — nothing extra is needed when adding a product through `/admin/`.

- `Product.save()` (in `models.py`) detects a new or changed `image` and, if it isn't already `.webp`, converts it via `image_utils.convert_image_to_webp()`. A `Product.image_thumbnail` (~400px) is generated the same way on every image change, regardless of whether the main image needed conversion.
- `image_utils.convert_image_to_webp(image_file, max_dimension, quality)` is a pure function (no model coupling): resizes preserving aspect ratio, re-encodes to WebP in memory (`io.BytesIO`, no temp files), and returns `None` on any unreadable/corrupt input instead of raising — a bad upload must never block a save.
- Conversion only re-runs when `image` actually changes (tracked via a snapshot taken in `Product.__init__`), so editing unrelated fields (price, stock, etc.) doesn't reprocess the image every time.
- **Backfilling existing products**: `python manage.py convert_product_images` runs the same conversion against every `Product` whose image isn't already `.webp`/thumbnail-less. Safe to re-run — it skips rows that are already converted.
- The API (`views.py`'s `product_list`/`product_detail`) returns both `image` (full size, ~1200px max) and `image_thumbnail` (~400px, falls back to `image` if no thumbnail exists yet). The frontend's `products.js`/`product-card.js`/`product-detail.js` (related products) prefer `image_thumbnail` for grid/card rendering; the PDP's main gallery image uses the full `image`.
- **Known limitation**: the image write happens before `super().save()`, so if the surrounding transaction rolls back after that point, the written file isn't cleaned up. Not an issue at this project's scale; would need a post-commit hook to fully close that gap.

## Static vs. media assets

- `frontend/static/images/` — hand-placed, hand-optimized assets (hero banners, category tiles, logo, favicons, the local per-product-name fallback images used when a product has no uploaded photo). These are **not** touched by the pipeline above; if you add one, convert/resize it yourself before committing (see `frontend/static/js/products.js`'s `localProductImageMap` for how fallback images are keyed by product name).
- `backend/media/products/` and `backend/media/products/thumbnails/` — admin-uploaded product photos, fully managed by the pipeline above.

## Accessibility conventions established this pass

- Every page has exactly one `<main id="main-content" tabindex="-1">` and a `.skip-link` as the first element in `<body>` (`href="#main-content"`) — the `tabindex="-1"` is required for keyboard focus (not just scroll) to land there when the link is activated.
- Small icon-only controls get their visual size untouched but an expanded *clickable* hit area via a `::after` pseudo-element with a negative `inset` (see the "TOUCH TARGETS" section in `style.css`) — this is the pattern to reuse for any new icon-only button rather than enlarging the icon itself.
- Dynamically-created inline form-error elements (`.form-error`, see `auth.js`/`checkout.js`/`editprofile.js`) get `role="alert"` at creation so screen readers announce them the moment they appear.
- Decorative icons (icons sitting inside an already-labeled control, or purely cosmetic ones like the profile placeholder avatar) get `aria-hidden="true"`.

## Upload workflow for future developers

1. Add/edit a product in `/admin/` and upload an image in any common format (PNG/JPEG/etc.) — no need to pre-convert it.
2. On save, it's automatically resized, converted to WebP, and a thumbnail is generated. Check the product's image URL in the admin to confirm.
3. If bulk-importing products outside the admin (e.g. a new version of `populate_products`), images assigned via `product.image = ...; product.save()` go through the same pipeline automatically — no special-casing needed.

from django.core.management.base import BaseCommand

from store.models import Product


class Command(BaseCommand):
    help = "Backfills WebP conversion + thumbnails for products uploaded before the automatic pipeline existed."

    def handle(self, *args, **options):
        candidates = Product.objects.exclude(image="").exclude(image__isnull=True)
        converted = 0
        skipped = 0

        for product in candidates:
            if product.image.name.lower().endswith(".webp") and product.image_thumbnail:
                skipped += 1
                continue

            # Force save() to treat this image as "changed" so the
            # conversion in Product.save() actually runs, even though
            # nothing else about the row is different.
            product._original_image_name = None
            product.save()
            converted += 1
            self.stdout.write(f"Converted: {product.name} ({product.image.name})")

        self.stdout.write(self.style.SUCCESS(
            f"Done. Converted {converted} product image(s), skipped {skipped} already-optimized."
        ))

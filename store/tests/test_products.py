import io
import shutil
import tempfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image

from store.models import Category, Product

_TMP_MEDIA_ROOT = tempfile.mkdtemp(prefix="mh24_test_media_")


@override_settings(MEDIA_ROOT=_TMP_MEDIA_ROOT)
class ProductImagePipelineTests(TestCase):
    """Formalizes the manual verification done earlier this session: an
    uploaded product image is automatically converted to WebP with a
    thumbnail, without needing to pre-convert anything by hand."""

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_TMP_MEDIA_ROOT, ignore_errors=True)

    def _make_upload(self, name="test_upload.png", size=(800, 800)):
        img = Image.new("RGB", size, (120, 40, 40))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        buf.seek(0)
        return SimpleUploadedFile(name, buf.read(), content_type="image/png")

    def test_uploaded_image_is_converted_to_webp_with_thumbnail(self):
        category = Category.objects.create(name="Men", slug="men")
        product = Product.objects.create(
            name="Pipeline Test Tee", price=Decimal("499.00"), category=category,
            image=self._make_upload(),
        )

        self.assertTrue(product.image.name.lower().endswith(".webp"))
        self.assertTrue(product.image_thumbnail)
        self.assertTrue(product.image_thumbnail.name.lower().endswith(".webp"))

    def test_corrupt_upload_does_not_crash_save(self):
        category = Category.objects.create(name="Women", slug="women")
        bad_file = SimpleUploadedFile("bad.png", b"not a real image", content_type="image/png")

        # Must not raise — a bad upload should degrade gracefully, not
        # block the save.
        product = Product.objects.create(
            name="Corrupt Upload Tee", price=Decimal("399.00"), category=category, image=bad_file,
        )
        self.assertEqual(product.image.name, "products/bad.png")
        self.assertFalse(product.image_thumbnail)

    def test_already_webp_image_is_not_reconverted(self):
        category = Category.objects.create(name="Oversized", slug="oversized")
        img = Image.new("RGB", (400, 400), (10, 10, 10))
        buf = io.BytesIO()
        img.save(buf, "WEBP")
        buf.seek(0)
        webp_upload = SimpleUploadedFile("already.webp", buf.read(), content_type="image/webp")

        product = Product.objects.create(
            name="Already WebP Tee", price=Decimal("299.00"), category=category, image=webp_upload,
        )
        self.assertEqual(product.image.name, "products/already.webp")
        # Thumbnail is still generated even though the main image was skipped.
        self.assertTrue(product.image_thumbnail)


class ProductListFilterTests(TestCase):
    def setUp(self):
        self.men = Category.objects.create(name="Men", slug="men")
        self.women = Category.objects.create(name="Women", slug="women")
        Product.objects.create(name="Graphic Hoodie", price=Decimal("999.00"), category=self.men, stock=5)
        Product.objects.create(name="Floral Dress", price=Decimal("899.00"), category=self.women, stock=5)

    def test_search_filters_by_name(self):
        res = self.client.get("/api/products/?search=Hoodie")
        data = res.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "Graphic Hoodie")

    def test_category_filter(self):
        res = self.client.get("/api/products/?category=Women")
        data = res.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["name"], "Floral Dress")

    def test_search_with_no_matches_returns_empty_list(self):
        res = self.client.get("/api/products/?search=zzzznotarealproductzzzz")
        self.assertEqual(res.json(), [])


class ProductListQueryCountTests(TestCase):
    """Proves product_list uses select_related("category") — the query
    count must stay flat as the number of products grows, not scale
    linearly with an extra per-row Category query (the N+1 the audit
    found)."""

    def _make_products(self, count):
        category = Category.objects.create(name="Men", slug="men")
        for i in range(count):
            Product.objects.create(name=f"Tee {i}", price=Decimal("499.00"), category=category, stock=5)

    def test_query_count_does_not_scale_with_product_count(self):
        self._make_products(3)
        with self.assertNumQueries(1):
            list(self.client.get("/api/products/").json())

        Category.objects.all().delete()
        Product.objects.all().delete()
        self._make_products(15)
        with self.assertNumQueries(1):
            list(self.client.get("/api/products/").json())

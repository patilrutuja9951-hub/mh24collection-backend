from django.conf import settings
from django.db import models
from django.utils.text import slugify

from .image_utils import THUMBNAIL_DIMENSION, convert_image_to_webp


class Category(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True, blank=True)

    def save(self, *args, **kwargs):
        # auto-generate slug if not provided
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)

    sizes = models.CharField(max_length=100, blank=True, default="S,M,L,XL")
    colors = models.CharField(max_length=200, blank=True, default="Black")
    stock = models.PositiveIntegerField(default=0)
    rating = models.DecimalField(max_digits=3, decimal_places=1, default=4.5)

    # image handling — main image is auto-converted to WebP on save() below;
    # image_thumbnail is a smaller derivative for listing/card use.
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    image_thumbnail = models.ImageField(upload_to='products/thumbnails/', blank=True, null=True)

    category = models.ForeignKey(
        Category,
        on_delete=models.CASCADE,
        related_name="products"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Snapshot at load/instantiation time so save() can tell whether
        # `image` was actually changed on this instance (vs. an unrelated
        # field update on an existing row) before re-running conversion.
        self._original_image_name = self.image.name if self.image else None

    def save(self, *args, **kwargs):
        is_new_or_changed = self.pk is None or self.image.name != self._original_image_name

        if self.image and is_new_or_changed:
            # Skip re-encoding the main image if it's already WebP — but
            # the thumbnail always (re)derives from whatever `self.image`
            # currently is, since a thumbnail's max_dimension is unrelated
            # to whether the main image needed format conversion.
            if not self.image.name.lower().endswith(".webp"):
                converted = convert_image_to_webp(self.image)
                if converted is not None:
                    content, filename = converted
                    self.image.save(filename, content, save=False)

            thumb = convert_image_to_webp(self.image, max_dimension=THUMBNAIL_DIMENSION)
            if thumb is not None:
                thumb_content, thumb_filename = thumb
                self.image_thumbnail.save(thumb_filename, thumb_content, save=False)

        super().save(*args, **kwargs)
        self._original_image_name = self.image.name if self.image else None

    def discount_percent(self):
        if self.original_price and self.original_price > self.price:
            return round((1 - (self.price / self.original_price)) * 100)
        return 0

    def image_url(self):
        """
        Safe image URL getter (prevents admin 500 crashes if image is missing)
        """
        try:
            if self.image and hasattr(self.image, 'url'):
                return self.image.url
        except Exception:
            pass
        return ""

    def __str__(self):
        return self.name if self.name else "Unnamed Product"


class UserProfile(models.Model):
    """Extra account fields Django's built-in User doesn't have.
    Created lazily (get_or_create) from the profile API views."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile"
    )
    phone = models.CharField(max_length=30, blank=True, default="")
    address = models.TextField(blank=True, default="")

    def __str__(self):
        return f"Profile: {self.user.email}"


class ShippingAddress(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="shipping_addresses"
    )
    full_name = models.CharField(max_length=255)
    email = models.EmailField()
    phone = models.CharField(max_length=30)
    address = models.TextField()
    city = models.CharField(max_length=255)
    pincode = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.full_name} — {self.city} {self.pincode}"


class Order(models.Model):
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("paid", "Paid"),
        ("packed", "Packed"),
        ("shipped", "Shipped"),
        ("out_for_delivery", "Out for delivery"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
        ("returned", "Returned"),
    ]
    PAYMENT_STATUS_CHOICES = [
        ("pending", "Pending"),
        ("paid", "Paid"),
        ("failed", "Failed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="orders"
    )
    shipping_address = models.ForeignKey(
        ShippingAddress,
        on_delete=models.PROTECT,
        related_name="orders"
    )

    # Server-computed at order-creation time — never trust a client-sent price.
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount_total = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    tax = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default="pending")
    payment_method = models.CharField(max_length=50, blank=True, default="")

    razorpay_order_id = models.CharField(max_length=100, blank=True, default="")
    razorpay_payment_id = models.CharField(max_length=100, blank=True, default="")
    razorpay_signature = models.CharField(max_length=255, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def order_number(self):
        """Customer-facing id (e.g. "MH000042") — the existing track-orders
        UI already prompts for an "MH..." style id, so this keeps that
        convention instead of exposing the raw numeric primary key."""
        return f"MH{self.id:06d}"

    def __str__(self):
        return f"Order #{self.id} ({self.status})"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="order_items"
    )

    # Immutable snapshot — populated once at order-creation time and never
    # re-read from Product afterward, so a later price/name/image change
    # (or the product being deleted) never rewrites history.
    product_name = models.CharField(max_length=255)
    product_image = models.CharField(max_length=500, blank=True, default="")
    sku = models.CharField(max_length=50, blank=True, default="")
    size = models.CharField(max_length=20, blank=True, default="")
    color = models.CharField(max_length=50, blank=True, default="")
    price_paid = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def line_total(self):
        return self.price_paid * self.quantity

    def __str__(self):
        return f"{self.product_name} x{self.quantity} (Order #{self.order_id})"
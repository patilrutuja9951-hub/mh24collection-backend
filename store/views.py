import logging
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login, logout
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
import json

from .models import Category, Order, OrderItem, Product, ShippingAddress, UserProfile
from .throttling import rate_limit

try:
    import razorpay
except ImportError:  # pragma: no cover - package is in requirements.txt
    razorpay = None

logger = logging.getLogger(__name__)

SHIPPING_FEE = Decimal("50.00")

# Signs/verifies the guest order-cancellation token — a stateless proof
# that whoever's calling payment_failed_view either owns the order (via
# session) or was handed this exact token when the order was created.
CANCEL_TOKEN_SALT = "store.order-cancel-token"
CANCEL_TOKEN_MAX_AGE = 60 * 60 * 24 * 7  # 7 days — long enough to cover an abandoned checkout


class GatewayNotConfigured(Exception):
    """Raised (and caught) inside the order-create transaction so the whole
    thing — including the stock decrement — rolls back cleanly if Razorpay
    keys haven't been supplied yet."""


def _clean_image_url(request, image_field):
    """Shared by product_list/product_detail/order snapshots — strips the
    stray trailing %20 some uploaded filenames carry and resolves to an
    absolute URL."""
    if not image_field:
        return None
    url = image_field.url
    while url.endswith('%20'):
        url = url[:-3]
    url = url.strip()
    return request.build_absolute_uri(url) if url else None


def _razorpay_client():
    if not razorpay or not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        return None
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def _serialize_order(order):
    return {
        "id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "status_display": order.get_status_display(),
        "payment_status": order.payment_status,
        "payment_method": order.payment_method,
        "created_at": order.created_at.isoformat(),
        "name": order.shipping_address.full_name,
        "email": order.shipping_address.email,
        "city": order.shipping_address.city,
        "subtotal": str(order.subtotal),
        "discount_total": str(order.discount_total),
        "shipping_fee": str(order.shipping_fee),
        "tax": str(order.tax),
        "total": str(order.total),
        "items": [
            {
                "name": item.product_name,
                "image": item.product_image,
                "sku": item.sku,
                "size": item.size,
                "color": item.color,
                "price": str(item.price_paid),
                "quantity": item.quantity,
            }
            for item in order.items.all()
        ],
    }


# ================= HOME =================
def home(request):
    return JsonResponse({"message": "Backend is running 🚀"})


# ================= CSRF =================
@ensure_csrf_cookie
def csrf_view(request):
    """The frontend calls this once on page load so the csrftoken cookie
    exists before the first POST — otherwise there's nothing to echo back
    on a completely fresh visit."""
    return JsonResponse({"detail": "CSRF cookie set"})


# ================= SIGNUP =================
@rate_limit("signup", limit=5, window_seconds=3600)
def signup_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "Invalid request body"}, status=400)

    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not name or not email or not password:
        return JsonResponse({"error": "Missing fields"}, status=400)

    if len(password) < 8:
        return JsonResponse({"error": "Password must be at least 8 characters"}, status=400)

    if User.objects.filter(username=email).exists():
        return JsonResponse({"error": "User already exists"}, status=400)

    user = User.objects.create_user(
        username=email,
        email=email,
        password=password,
        first_name=name
    )
    login(request, user)

    return JsonResponse({
        "message": "Signup success",
        "user": {"name": user.first_name, "email": user.email},
    })


# ================= LOGIN =================
@rate_limit("login", limit=10, window_seconds=900)
def login_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "Invalid request body"}, status=400)

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = authenticate(username=email, password=password)

    if not user:
        return JsonResponse({"error": "Invalid email or password"}, status=401)

    login(request, user)

    return JsonResponse({
        "message": "Login success",
        "user": {
            "name": user.first_name,
            "email": user.email
        }
    })


# ================= LOGOUT =================
def logout_view(request):
    logout(request)
    return JsonResponse({"message": "Logged out"})


# ================= CURRENT USER =================
def me_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Not authenticated"}, status=401)

    profile = UserProfile.objects.filter(user=request.user).first()
    return JsonResponse({
        "name": request.user.first_name,
        "email": request.user.email,
        "phone": profile.phone if profile else "",
        "address": profile.address if profile else "",
    })


# ================= UPDATE PROFILE =================
def update_profile_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Not authenticated"}, status=401)
    if request.method != "PATCH":
        return JsonResponse({"error": "Only PATCH allowed"}, status=405)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "Invalid request body"}, status=400)

    name = (data.get("name") or "").strip()
    if not name:
        return JsonResponse({"error": "Name is required"}, status=400)

    user = request.user
    user.first_name = name
    user.save(update_fields=["first_name"])

    profile, _ = UserProfile.objects.get_or_create(user=user)
    if "phone" in data:
        profile.phone = (data.get("phone") or "").strip()
    if "address" in data:
        profile.address = (data.get("address") or "").strip()
    profile.save()

    return JsonResponse({
        "message": "Profile updated",
        "name": user.first_name,
        "email": user.email,
        "phone": profile.phone,
        "address": profile.address,
    })


# ================= PRODUCTS API =================
def product_list(request):
    category = request.GET.get("category")
    search = request.GET.get("search", "")

    products = Product.objects.select_related("category").all()

    if category:
        products = products.filter(category__name__iexact=category)

    if search:
        products = products.filter(
            Q(name__icontains=search) | Q(description__icontains=search)
        )

    data = []

    for p in products:
        data.append({
            "id": p.id,
            "name": p.name,
            "price": str(p.price),
            "original_price": str(p.original_price) if p.original_price else None,
            "discount_percent": p.discount_percent(),
            "description": p.description,
            "image": _clean_image_url(request, p.image),
            "image_thumbnail": _clean_image_url(request, p.image_thumbnail) or _clean_image_url(request, p.image),
            "category": p.category.name if p.category else None,
            "sizes": [s.strip() for s in p.sizes.split(",") if s.strip()],
            "colors": [c.strip() for c in p.colors.split(",") if c.strip()],
            "stock": p.stock,
            "in_stock": p.stock > 0,
            "rating": str(p.rating),
        })

    return JsonResponse(data, safe=False)


# ================= PRODUCT DETAIL =================
def product_detail(request, product_id):
    try:
        product = Product.objects.get(id=product_id)

        return JsonResponse({
            "id": product.id,
            "name": product.name,
            "price": str(product.price),
            "original_price": str(product.original_price) if product.original_price else None,
            "discount_percent": product.discount_percent(),
            "description": product.description,
            "image": _clean_image_url(request, product.image),
            "image_thumbnail": _clean_image_url(request, product.image_thumbnail) or _clean_image_url(request, product.image),
            "category": product.category.name if product.category else None,
            "sizes": [s.strip() for s in product.sizes.split(",") if s.strip()],
            "colors": [c.strip() for c in product.colors.split(",") if c.strip()],
            "stock": product.stock,
            "in_stock": product.stock > 0,
            "rating": str(product.rating),
        })
    except Product.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)


# ================= CATEGORIES =================
def categories_list(request):
    categories = Category.objects.all()
    data = [{"id": c.id, "name": c.name, "slug": c.slug} for c in categories]
    return JsonResponse(data, safe=False)


# ================= CREATE ORDER =================
def create_order_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "Invalid request body"}, status=400)

    items_in = data.get("items") or []
    shipping_in = data.get("shipping") or {}
    payment_method = data.get("payment_method", "razorpay")

    if not items_in:
        return JsonResponse({"error": "Cart is empty"}, status=400)

    required_shipping = ["full_name", "email", "phone", "address", "city", "pincode"]
    missing = [f for f in required_shipping if not str(shipping_in.get(f, "")).strip()]
    if missing:
        return JsonResponse({"error": f"Missing shipping fields: {', '.join(missing)}"}, status=400)

    try:
        with transaction.atomic():
            subtotal = Decimal("0")
            item_rows = []

            for raw_item in items_in:
                product_id = raw_item.get("product_id")
                try:
                    qty = int(raw_item.get("qty", 1))
                except (TypeError, ValueError):
                    qty = 0
                if qty < 1:
                    return JsonResponse({"error": "Invalid quantity"}, status=400)

                try:
                    # select_for_update locks the row for the rest of this
                    # transaction so two concurrent checkouts can't both
                    # succeed against stock that only covers one of them.
                    product = Product.objects.select_for_update().get(id=product_id)
                except Product.DoesNotExist:
                    return JsonResponse({"error": f"Product {product_id} not found"}, status=404)

                if product.stock < qty:
                    return JsonResponse({
                        "error": f'Not enough stock for "{product.name}" — only {product.stock} left.'
                    }, status=409)

                # Price is read from the Product row right now, server-side —
                # whatever price the client sent is never used.
                price = product.price
                subtotal += price * qty

                item_rows.append({
                    "product": product,
                    "product_name": product.name,
                    "product_image": _clean_image_url(request, product.image) or "",
                    "sku": f"MH24-{product.id:05d}",
                    "size": str(raw_item.get("size", "")),
                    "color": str(raw_item.get("color", "")),
                    "price_paid": price,
                    "quantity": qty,
                })

                product.stock -= qty
                product.save(update_fields=["stock"])

            shipping_fee = SHIPPING_FEE
            tax = Decimal("0")
            total = subtotal + shipping_fee + tax

            shipping_address = ShippingAddress.objects.create(
                user=request.user if request.user.is_authenticated else None,
                full_name=str(shipping_in["full_name"]).strip(),
                email=str(shipping_in["email"]).strip().lower(),
                phone=str(shipping_in["phone"]).strip(),
                address=str(shipping_in["address"]).strip(),
                city=str(shipping_in["city"]).strip(),
                pincode=str(shipping_in["pincode"]).strip(),
            )

            order = Order.objects.create(
                user=request.user if request.user.is_authenticated else None,
                shipping_address=shipping_address,
                subtotal=subtotal,
                discount_total=Decimal("0"),
                shipping_fee=shipping_fee,
                tax=tax,
                total=total,
                payment_method=payment_method,
            )

            for row in item_rows:
                OrderItem.objects.create(order=order, **row)

            # Guest checkouts have no session to prove ownership with —
            # this signed token is handed to the client once, here, and
            # must be presented back to cancel the order later (see
            # payment_failed_view). Authenticated users don't need it
            # (their session is the proof) but it's harmless to include.
            cancel_token = TimestampSigner(salt=CANCEL_TOKEN_SALT).sign(str(order.id))

            if payment_method == "cod":
                return JsonResponse({
                    "order_id": order.id,
                    "order_number": order.order_number,
                    "cod": True,
                    "total": str(total),
                    "cancel_token": cancel_token,
                })

            client = _razorpay_client()
            if not client:
                raise GatewayNotConfigured()

            razorpay_order = client.order.create({
                "amount": int(total * 100),  # paise
                "currency": "INR",
                "receipt": f"order_{order.id}",
                "payment_capture": 1,
            })
            order.razorpay_order_id = razorpay_order["id"]
            order.save(update_fields=["razorpay_order_id"])

            return JsonResponse({
                "order_id": order.id,
                "order_number": order.order_number,
                "razorpay_order_id": razorpay_order["id"],
                "razorpay_key_id": settings.RAZORPAY_KEY_ID,
                "total": str(total),
                "cancel_token": cancel_token,
            })

    except GatewayNotConfigured:
        return JsonResponse({"error": "Payment gateway not configured"}, status=503)


# ================= VERIFY PAYMENT =================
def verify_payment_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "Invalid request body"}, status=400)

    order_id = data.get("order_id")
    razorpay_order_id = (data.get("razorpay_order_id") or "").strip()
    razorpay_payment_id = (data.get("razorpay_payment_id") or "").strip()
    razorpay_signature = (data.get("razorpay_signature") or "").strip()

    # Defensive validation — missing/empty IDs are rejected before we ever
    # touch the database or the Razorpay client.
    if not order_id:
        return JsonResponse({"error": "order_id is required"}, status=400)
    if not razorpay_order_id:
        return JsonResponse({"error": "razorpay_order_id is required"}, status=400)
    if not razorpay_payment_id:
        return JsonResponse({"error": "razorpay_payment_id is required"}, status=400)
    if not razorpay_signature:
        return JsonResponse({"error": "razorpay_signature is required"}, status=400)

    try:
        order = Order.objects.get(id=order_id)
    except (Order.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"error": "Order not found"}, status=404)

    # Idempotency — a duplicate verification call for an order already
    # marked paid succeeds without re-verifying or re-writing anything.
    if order.payment_status == "paid":
        return JsonResponse({"message": "Payment verified", "order_id": order.id, "status": order.status})

    # The core fix: a genuine Razorpay signature is only proof that *some*
    # payment happened for *some* razorpay_order_id — it says nothing about
    # which of our internal Orders that should apply to. Without this
    # check, a real signature from a cheap order could be replayed here
    # against a different, unpaid order's internal id to mark it paid for
    # free. Reject before ever calling verify_payment_signature.
    if razorpay_order_id != order.razorpay_order_id:
        logger.warning(
            "Payment verification rejected: razorpay_order_id mismatch for order %s (submitted=%r, expected=%r)",
            order.id, razorpay_order_id, order.razorpay_order_id,
        )
        return JsonResponse({"error": "Payment verification failed"}, status=400)

    client = _razorpay_client()
    if not client:
        return JsonResponse({"error": "Payment gateway not configured"}, status=503)

    try:
        # Server-side signature verification — the frontend's "payment
        # succeeded" callback is never trusted on its own.
        client.utility.verify_payment_signature({
            "razorpay_order_id": razorpay_order_id,
            "razorpay_payment_id": razorpay_payment_id,
            "razorpay_signature": razorpay_signature,
        })
    except razorpay.errors.SignatureVerificationError:
        logger.warning("Payment verification failed signature check for order %s", order.id)
        return JsonResponse({"error": "Payment verification failed"}, status=400)

    order.payment_status = "paid"
    order.status = "paid"
    order.razorpay_payment_id = razorpay_payment_id
    order.razorpay_signature = razorpay_signature
    order.save(update_fields=["payment_status", "status", "razorpay_payment_id", "razorpay_signature"])

    return JsonResponse({"message": "Payment verified", "order_id": order.id, "status": order.status})


# ================= PAYMENT FAILED / CANCELLED =================
def _cancel_token_matches(order, token):
    if not token:
        return False
    try:
        unsigned = TimestampSigner(salt=CANCEL_TOKEN_SALT).unsign(token, max_age=CANCEL_TOKEN_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return False
    return unsigned == str(order.id)


def payment_failed_view(request, order_id):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    try:
        order = Order.objects.get(id=order_id)
    except Order.DoesNotExist:
        return JsonResponse({"error": "Order not found"}, status=404)

    try:
        data = json.loads(request.body) if request.body else {}
    except json.JSONDecodeError:
        data = {}
    cancel_token = data.get("cancel_token", "")

    is_owner = request.user.is_authenticated and order.user_id == request.user.id
    if not is_owner and not _cancel_token_matches(order, cancel_token):
        logger.warning("Unauthorized cancellation attempt for order %s", order.id)
        return JsonResponse({"error": "Not authorized to cancel this order"}, status=403)

    if order.payment_status == "paid":
        return JsonResponse({"error": "Order is already paid"}, status=400)

    # Idempotency — repeated cancellation requests (a retried client call,
    # a duplicated webhook, etc.) must not restore stock more than once.
    if order.status == "cancelled":
        return JsonResponse({"message": "Order already cancelled"})

    with transaction.atomic():
        for item in order.items.select_related("product"):
            if item.product_id:
                Product.objects.filter(id=item.product_id).update(stock=F("stock") + item.quantity)
        order.status = "cancelled"
        order.payment_status = "failed"
        order.save(update_fields=["status", "payment_status"])

    return JsonResponse({"message": "Order cancelled, stock restored"})


# ================= RAZORPAY WEBHOOK =================
@csrf_exempt  # Requests come from Razorpay's servers, not a browser — there
              # is no session/CSRF token to send. Verified instead via the
              # webhook's own HMAC signature below, which the CSRF token
              # would not add any protection over.
def razorpay_webhook_view(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=400)

    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET
    signature = request.headers.get("X-Razorpay-Signature", "")
    body = request.body

    client = _razorpay_client()
    if not client or not webhook_secret:
        return JsonResponse({"error": "Webhook not configured"}, status=503)

    try:
        client.utility.verify_webhook_signature(body.decode("utf-8"), signature, webhook_secret)
    except razorpay.errors.SignatureVerificationError:
        return JsonResponse({"error": "Invalid signature"}, status=400)

    payload = json.loads(body)
    event = payload.get("event")
    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    razorpay_order_id = payment_entity.get("order_id")

    if razorpay_order_id:
        try:
            order = Order.objects.get(razorpay_order_id=razorpay_order_id)
            if event == "payment.captured":
                order.payment_status = "paid"
                order.status = "paid"
                order.razorpay_payment_id = payment_entity.get("id", "")
                order.save(update_fields=["payment_status", "status", "razorpay_payment_id"])
            elif event == "payment.failed":
                order.payment_status = "failed"
                order.save(update_fields=["payment_status"])
        except Order.DoesNotExist:
            pass

    return JsonResponse({"message": "ok"})


# ================= TRACK ORDER =================
@rate_limit("track_order", limit=20, window_seconds=3600)
def track_order_view(request):
    raw_id = request.GET.get("order_id", "")
    email = (request.GET.get("email") or "").strip().lower()
    digits = "".join(ch for ch in raw_id if ch.isdigit())

    if not digits or not email:
        return JsonResponse({"error": "Order ID and email are required"}, status=400)

    try:
        order = Order.objects.select_related("shipping_address").prefetch_related("items").get(
            id=int(digits), shipping_address__email__iexact=email
        )
    except Order.DoesNotExist:
        return JsonResponse({"error": "Order not found. Please check your details."}, status=404)

    return JsonResponse(_serialize_order(order))


# ================= MY ORDERS =================
def my_orders_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Not authenticated"}, status=401)

    orders = (
        Order.objects.filter(user=request.user)
        .select_related("shipping_address")
        .prefetch_related("items")
        .order_by("-created_at")
    )
    return JsonResponse([_serialize_order(o) for o in orders], safe=False)

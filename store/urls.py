from django.urls import path
from .views import (
    signup_view,
    login_view,
    logout_view,
    csrf_view,
    me_view,
    update_profile_view,
    product_list,
    product_detail,
    categories_list,
    create_order_view,
    verify_payment_view,
    payment_failed_view,
    razorpay_webhook_view,
    track_order_view,
    my_orders_view,
)

urlpatterns = [
    # AUTH
    path('csrf/', csrf_view),
    path('signup/', signup_view),
    path('login/', login_view),
    path('logout/', logout_view),
    path('me/', me_view),
    path('profile/', update_profile_view),

    # PRODUCTS
    path('products/', product_list),
    path('products/<int:product_id>/', product_detail),  # FIXED: was 'product/'

    # CATEGORIES
    path('categories/', categories_list),

    # ORDERS / PAYMENT
    path('orders/create/', create_order_view),
    path('orders/verify-payment/', verify_payment_view),
    path('orders/<int:order_id>/payment-failed/', payment_failed_view),
    path('orders/track/', track_order_view),
    path('orders/mine/', my_orders_view),
    path('razorpay/webhook/', razorpay_webhook_view),
]

from django.contrib import admin
from .models import (
    Product, Category, UserProfile, ShippingAddress, Order, OrderItem,
)


class ProductAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'price', 'original_price', 'stock', 'rating')
    list_filter = ()


class CategoryAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'phone')


class ShippingAddressAdmin(admin.ModelAdmin):
    list_display = ('id', 'full_name', 'email', 'city', 'pincode', 'user')


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ('product', 'product_name', 'product_image', 'sku', 'size', 'color', 'price_paid', 'quantity')


class OrderAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'status', 'payment_status', 'total', 'created_at')
    list_filter = ('status', 'payment_status')
    inlines = [OrderItemInline]


admin.site.register(Product, ProductAdmin)
admin.site.register(Category, CategoryAdmin)
admin.site.register(UserProfile, UserProfileAdmin)
admin.site.register(ShippingAddress, ShippingAddressAdmin)
admin.site.register(Order, OrderAdmin)

from django.core.management.base import BaseCommand, CommandError
from store.models import Category, Product


class Command(BaseCommand):
    help = 'Populate database with sample products (dev/demo seed data only — never run automatically in production)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force', action='store_true',
            help='Required to actually delete existing products/categories and reseed. '
                 'Without this flag, the command refuses to run if the catalog is non-empty.',
        )
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report what would be deleted/created without making any changes.',
        )

    def handle(self, *args, **options):
        existing_products = Product.objects.count()
        existing_categories = Category.objects.count()

        if options['dry_run']:
            self.stdout.write(
                f"Dry run: would delete {existing_products} product(s) and "
                f"{existing_categories} categor{'y' if existing_categories == 1 else 'ies'}, "
                f"then create 4 categories and the sample catalog."
            )
            return

        if (existing_products or existing_categories) and not options['force']:
            raise CommandError(
                f"Refusing to run: {existing_products} product(s) and {existing_categories} "
                f"categor{'y' if existing_categories == 1 else 'ies'} already exist. "
                f"This command deletes ALL of them before reseeding. "
                f"Re-run with --force if you're certain (e.g. a fresh dev database), "
                f"or --dry-run to preview first."
            )

        # Clear existing data
        Product.objects.all().delete()
        Category.objects.all().delete()

        # Create categories
        men = Category.objects.create(name="Men", slug="men")
        women = Category.objects.create(name="Women", slug="women")
        oversized = Category.objects.create(name="Oversized", slug="oversized")
        unisex = Category.objects.create(name="Unisex", slug="unisex")

        # Create sample products based on current database entries
        products_data = [
            {
                "name": "STREETSTYLE LEATHER JACKET",
                "description": "Bold leather jacket built for streetwear confidence.",
                "price": "2299.00",
                "original_price": "2799.00",
                "sizes": "S,M,L,XL",
                "colors": "Brown,Black",
                "stock": 12,
                "rating": "4.6",
                "image": "images/leatherjacket.png",
                "category": men,
            },
            {
                "name": "OVERSIZED BLACK TEE",
                "description": "Relaxed oversized black tee for everyday street style.",
                "price": "899.00",
                "sizes": "S,M,L,XL,XXL",
                "colors": "Black",
                "stock": 40,
                "rating": "4.3",
                "image": "images/blacktee1.png",
                "category": men,
            },
            {
                "name": "URBAN CARGO PANTS",
                "description": "Utility cargo pants with a modern streetwear fit.",
                "price": "1499.00",
                "sizes": "S,M,L,XL",
                "colors": "Black,Olive",
                "stock": 25,
                "rating": "4.4",
                "image": "images/cargo.png",
                "category": men,
            },
            {
                "name": "MINIMAL WHITE TEE",
                "description": "Clean white tee that pairs easily with any outfit.",
                "price": "799.00",
                "sizes": "S,M,L,XL,XXL",
                "colors": "White",
                "stock": 50,
                "rating": "4.2",
                "image": "images/whitetee.png",
                "category": men,
            },
            {
                "name": "STREET HOODIE",
                "description": "Comfortable street hoodie designed for cool weather.",
                "price": "1299.00",
                "original_price": "1499.00",
                "sizes": "S,M,L,XL",
                "colors": "Black",
                "stock": 30,
                "rating": "4.5",
                "image": "images/hoodie.png",
                "category": men,
            },
            {
                "name": "CHIC BOW TOP",
                "description": "Elegant women's top with a statement bow detail.",
                "price": "999.00",
                "sizes": "XS,S,M,L",
                "colors": "Pink,White",
                "stock": 15,
                "rating": "4.1",
                "image": "images/rmbow_top.png",
                "category": women,
            },
            {
                "name": "SUMMER BREEZE DRESS",
                "description": "Lightweight dress perfect for warm-weather style.",
                "price": "1599.00",
                "original_price": "1899.00",
                "sizes": "XS,S,M,L,XL",
                "colors": "Beige",
                "stock": 10,
                "rating": "4.7",
                "image": "images/summerbg.png",
                "category": women,
            },
            {
                "name": "RED LEATHER STREET JACKET",
                "description": "Statement red jacket for bold urban looks.",
                "price": "2399.00",
                "sizes": "S,M,L",
                "colors": "Red",
                "stock": 8,
                "rating": "4.5",
                "image": "images/red-removebg-preview.png",
                "category": women,
            },
            {
                "name": "OVERSIZED GRAPHIC TEE",
                "description": "Graphic oversized tee for relaxed street style.",
                "price": "999.00",
                "sizes": "S,M,L,XL,XXL",
                "colors": "Beige,Black",
                "stock": 35,
                "rating": "4.4",
                "image": "images/graphictee.png",
                "category": oversized,
            },
            {
                "name": "LOOSE FIT SHIRT",
                "description": "Loose-fitting shirt made for everyday comfort.",
                "price": "1199.00",
                "sizes": "S,M,L,XL",
                "colors": "White,Beige",
                "stock": 20,
                "rating": "4.0",
                "image": "images/loose_shirt.png",
                "category": oversized,
            },
            {
                "name": "BLACK CO-ORD SET",
                "description": "Zip-neck sweatshirt and matching wide trousers, cut for an easy oversized fit.",
                "price": "2199.00",
                "sizes": "S,M,L,XL",
                "colors": "Black",
                "stock": 18,
                "rating": "4.5",
                "image": "images/black_coord_set.png",
                "category": unisex,
            },
            {
                "name": "GREY CO-ORD SET",
                "description": "Zip-neck sweatshirt and matching wide trousers, cut for an easy oversized fit.",
                "price": "2199.00",
                "sizes": "S,M,L,XL",
                "colors": "Grey",
                "stock": 16,
                "rating": "4.4",
                "image": "images/grey_coord_set.png",
                "category": unisex,
            },
            {
                "name": "WIDE LEG DENIM JEANS",
                "description": "Washed wide-leg denim with a relaxed, oversized drape.",
                "price": "1799.00",
                "sizes": "S,M,L,XL",
                "colors": "Blue",
                "stock": 22,
                "rating": "4.3",
                "image": "images/denim_jeans.png",
                "category": women,
            },
            {
                "name": "WASHED GRAPHIC TEE",
                "description": "Acid-washed oversized tee with a bold front print.",
                "price": "1099.00",
                "sizes": "S,M,L,XL,XXL",
                "colors": "Grey",
                "stock": 28,
                "rating": "4.2",
                "image": "images/graphic_tshirt_2.png",
                "category": oversized,
            },
            {
                "name": "TRENDY GRAPHIC TEE",
                "description": "Oversized black tee with a bold front-and-back illustrated print for a standout streetwear look.",
                "price": "1199.00",
                "sizes": "S,M,L,XL,XXL",
                "colors": "Black",
                "stock": 25,
                "rating": "4.3",
                "image": "images/trendy_tshirt.png",
                "category": oversized,
            },
        ]

        for product_data in products_data:
            Product.objects.create(**product_data)

        self.stdout.write(
            self.style.SUCCESS('Successfully populated database with sample products!')
        )

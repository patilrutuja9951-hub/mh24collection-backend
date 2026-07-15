import secrets
import string

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

User = get_user_model()


def generate_secure_password(length=20):
    """Random password guaranteed to pass this project's own
    AUTH_PASSWORD_VALIDATORS (length/common-password/numeric/similarity),
    rather than just assuming a random string is acceptable."""
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        try:
            validate_password(password)
        except ValidationError:
            continue
        return password


class Command(BaseCommand):
    help = (
        "Safely resets (or creates) the site's Django admin superuser without "
        "touching any other data — products, categories, orders, other users, "
        "and media are never read or modified. Idempotent: running this "
        "multiple times never creates a duplicate superuser."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--username", default="admin",
            help="Target superuser username (default: admin).",
        )
        parser.add_argument(
            "--email", default="",
            help="Email to set on the superuser. Leave unset to keep the "
                 "existing email (or blank, for a newly created superuser).",
        )
        parser.add_argument(
            "--password", default="",
            help="Password to set. If omitted, a secure random password is "
                 "generated and printed once. Never logged elsewhere.",
        )
        parser.add_argument(
            "--dry-run", action="store_true",
            help="Report what would happen without making any changes.",
        )

    def handle(self, *args, **options):
        target_username = options["username"]
        email = options["email"]
        explicit_password = options["password"]
        dry_run = options["dry_run"]

        existing = list(User.objects.filter(is_superuser=True).order_by("id"))

        if len(existing) > 1:
            self.stdout.write(self.style.WARNING(
                f"Found {len(existing)} existing superusers — updating only "
                f"one (matching --username if present, else the oldest) "
                f"rather than creating another, to avoid duplicates."
            ))
            user = next((u for u in existing if u.username == target_username), existing[0])
        elif existing:
            user = existing[0]
        else:
            user = None

        if dry_run:
            if user:
                self.stdout.write(
                    f"Dry run: would reset password for existing superuser "
                    f"'{user.username}' (id={user.id})"
                    + (f" and rename it to '{target_username}'" if user.username != target_username else "")
                    + ", ensuring is_staff=True and is_superuser=True."
                )
            else:
                self.stdout.write(
                    f"Dry run: no superuser exists — would create '{target_username}'."
                )
            return

        password = explicit_password or generate_secure_password()

        with transaction.atomic():
            if user is None:
                user = User(username=target_username)
                created = True
            else:
                created = False
                if user.username != target_username:
                    if User.objects.filter(username=target_username).exclude(pk=user.pk).exists():
                        raise CommandError(
                            f"Cannot rename superuser '{user.username}' to "
                            f"'{target_username}' — that username is already "
                            f"taken by a different account."
                        )
                    user.username = target_username

            if email:
                user.email = email

            user.is_staff = True
            user.is_superuser = True
            user.is_active = True
            user.set_password(password)
            user.save()

        if created:
            self.stdout.write(self.style.SUCCESS(f"Created new superuser '{user.username}'."))
        else:
            self.stdout.write(self.style.SUCCESS(f"Reset credentials for superuser '{user.username}'."))

        if not explicit_password:
            self.stdout.write(self.style.WARNING(
                f"New password (shown once, not logged anywhere): {password}"
            ))

        self.stdout.write(f"Username: {user.username}")

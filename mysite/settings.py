import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR.parent / 'frontend'

# ======================
# SECURITY
# ======================

# DEBUG is forced by environment rather than read from .env directly:
# true unless running on Render. Resolved before SECRET_KEY below, since
# that logic branches on it.
DEBUG = not os.environ.get('RENDER')

# Required from the environment in production — never a hardcoded value in
# a tracked file (a previous version of this project committed a real key
# directly in render.yaml; treat that key as permanently compromised).
# A dev-only fallback is allowed, but only when DEBUG=True; if DEBUG=False
# and no SECRET_KEY is supplied, fail loudly at startup rather than
# silently running production with a known, guessable key.
_secret_key_from_env = config('SECRET_KEY', default='')

if _secret_key_from_env:
    SECRET_KEY = _secret_key_from_env
elif DEBUG:
    SECRET_KEY = 'django-insecure-local-dev-only-do-not-use-in-production'
else:
    raise ImproperlyConfigured(
        "SECRET_KEY environment variable is required when DEBUG=False. "
        "Generate one with: python -c \"from django.core.management.utils "
        "import get_random_secret_key; print(get_random_secret_key())\""
    )

ALLOWED_HOSTS = config(
    'ALLOWED_HOSTS',
    default='localhost,127.0.0.1,testserver,0.0.0.0,*',
    cast=Csv()
)

SECURE_PROXY_SSL_HEADER = (
    'HTTP_X_FORWARDED_PROTO',
    'https'
)

# Production-only hardening — every setting below is gated on `not DEBUG`
# so local development (and this project's own test runs, which always
# have DEBUG=True) are completely unaffected. Never force HTTPS locally.
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000  # 1 year — the standard HSTS preload minimum
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_REFERRER_POLICY = 'same-origin'

    # The frontend and backend are deployed as two separate Render services
    # (different origins), so every session/CSRF cookie is cross-site from
    # the browser's perspective. Django's default SameSite=Lax is silently
    # dropped by the browser on cross-site fetch/XHR requests — CORS and
    # CSRF_TRUSTED_ORIGINS below don't change that, since SameSite is a
    # separate cookie-level browser policy, not a CORS setting. Without
    # this, the csrftoken/sessionid cookies never make it back to the
    # backend on POST requests, and CsrfViewMiddleware rejects them with a
    # 403 — exactly the login/signup/checkout failures this fixes.
    # SameSite=None requires Secure=True (already set above) or browsers
    # reject the cookie outright.
    SESSION_COOKIE_SAMESITE = 'None'
    CSRF_COOKIE_SAMESITE = 'None'

# manage.py test only — swaps in a fast, insecure hasher so the many
# authenticate()/create_user() calls across the suite don't each pay
# PBKDF2's deliberately-expensive cost. Production and dev runs are
# unaffected; this never runs outside the test runner.
import sys
if 'test' in sys.argv:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']

# ======================
# APPS
# ======================

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # CORS
    'corsheaders',

    # REST API
    'rest_framework',

    # Your app
    'store',
]

# ======================
# MIDDLEWARE
# ======================

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',

    'django.middleware.security.SecurityMiddleware',

    'whitenoise.middleware.WhiteNoiseMiddleware',

    'django.contrib.sessions.middleware.SessionMiddleware',

    'django.middleware.common.CommonMiddleware',

    'django.middleware.csrf.CsrfViewMiddleware',

    'django.contrib.auth.middleware.AuthenticationMiddleware',

    'django.contrib.messages.middleware.MessageMiddleware',

    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

# ======================
# CORS
# ======================

CORS_ALLOW_ALL_ORIGINS = DEBUG

CORS_ALLOWED_ORIGINS = [
    "https://mh24collection-frontend.onrender.com",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
]

# Pages opened directly from disk (double-clicked .html files) send
# Origin: null. CORS_ALLOW_ALL_ORIGINS doesn't cover it once credentials
# are enabled (the middleware must echo a real origin, not "*", and it
# won't echo "null" unless it's explicitly allow-listed here).
if DEBUG:
    CORS_ALLOWED_ORIGINS.append("null")

CORS_ALLOW_CREDENTIALS = True

# ======================
# CSRF
# ======================

# Same origins CORS already trusts — a cross-origin POST (e.g. a
# separately-hosted frontend) must also pass Django's own CSRF origin
# check, which is independent of the CORS middleware above.
CSRF_TRUSTED_ORIGINS = [
    "https://mh24collection-frontend.onrender.com",
    "http://localhost:5500",
    "http://127.0.0.1:5500",
]

# ======================
# PAYMENTS (Razorpay)
# ======================

# Left blank by default: the order-create endpoint checks for these and
# returns a clear "payment gateway not configured" error instead of
# crashing if a real test/live key pair hasn't been supplied yet.
RAZORPAY_KEY_ID = config('RAZORPAY_KEY_ID', default='')
RAZORPAY_KEY_SECRET = config('RAZORPAY_KEY_SECRET', default='')
# Separate secret (from the Razorpay dashboard's Webhooks section, not the
# API key pair above) used only to verify incoming webhook payloads.
RAZORPAY_WEBHOOK_SECRET = config('RAZORPAY_WEBHOOK_SECRET', default='')

# ======================
# URLS
# ======================

ROOT_URLCONF = 'mysite.urls'

# ======================
# TEMPLATES
# ======================

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# ======================
# WSGI
# ======================

WSGI_APPLICATION = 'mysite.wsgi.application'

# ======================
# DATABASE
# ======================

# If DATABASE_URL is set (a managed Postgres instance in production), use
# it; otherwise fall back to the existing local SQLite file — local dev
# and this project's own test runs are completely unaffected either way.
_database_url = config('DATABASE_URL', default='')

if _database_url:
    import dj_database_url
    DATABASES = {
        'default': dj_database_url.config(
            default=_database_url,
            conn_max_age=600,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# ======================
# PASSWORD VALIDATION
# ======================

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'
    },
]

# ======================
# LANGUAGE / TIME
# ======================

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'UTC'

USE_I18N = True

USE_TZ = True

# ======================
# STATIC FILES
# ======================

STATIC_URL = '/static/'

STATIC_ROOT = BASE_DIR / 'staticfiles'

STATICFILES_DIRS = [
    FRONTEND_DIR / 'static',
]

STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

# ======================
# MEDIA FILES
# ======================

# If AWS_STORAGE_BUCKET_NAME is set (durable object storage in production),
# route uploads there via django-storages; otherwise keep today's local
# filesystem behavior. No provider/bucket/region is ever hardcoded — all of
# it comes from the environment, so this same code works for any
# S3-compatible provider (AWS, DigitalOcean Spaces, Backblaze B2, etc.).
AWS_STORAGE_BUCKET_NAME = config('AWS_STORAGE_BUCKET_NAME', default='')

if AWS_STORAGE_BUCKET_NAME:
    AWS_ACCESS_KEY_ID = config('AWS_ACCESS_KEY_ID', default='')
    AWS_SECRET_ACCESS_KEY = config('AWS_SECRET_ACCESS_KEY', default='')
    AWS_S3_REGION_NAME = config('AWS_S3_REGION_NAME', default='')
    AWS_S3_ENDPOINT_URL = config('AWS_S3_ENDPOINT_URL', default='')  # override for non-AWS S3-compatible providers
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = False

    STORAGES = {
        'default': {
            'BACKEND': 'storages.backends.s3boto3.S3Boto3Storage',
        },
        'staticfiles': {
            'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
        },
    }
    MEDIA_URL = f'https://{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com/'
else:
    MEDIA_URL = '/media/'
    MEDIA_ROOT = BASE_DIR / 'media'

# ======================
# DEFAULT AUTO FIELD
# ======================

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ======================
# REST FRAMEWORK
# ======================

REST_FRAMEWORK = {
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ]
}

# ======================
# LOGGING
# ======================

# root stays at WARNING regardless of DEBUG — third-party libraries (Pillow,
# urllib3, etc.) log per-operation detail at DEBUG that has buried real
# output and made test runs take minutes instead of seconds. Django's own
# logger gets full DEBUG in dev only; django.request already logs 4xx as
# WARNING and 5xx as ERROR by default, which is what we want in both envs.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'WARNING',
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'DEBUG' if DEBUG else 'INFO',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}
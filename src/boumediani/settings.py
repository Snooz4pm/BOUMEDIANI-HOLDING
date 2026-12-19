import os
import secrets
from pathlib import Path
from ipaddress import ip_network


BASE_DIR = Path(__file__).resolve().parents[2]

environment_file = BASE_DIR / ".env"
if environment_file.exists():
    for line in environment_file.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if entry and not entry.startswith("#") and "=" in entry:
            name, value = entry.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))

if os.environ.get("BOUMEDIANI_CLOUDFLARE_WORKER") == "1":
    from workers import env as worker_env
else:
    worker_env = None


def _env(name, default=None):
    if worker_env is not None:
        value = getattr(worker_env, name, None)
        if value is not None:
            return value
    return os.environ.get(name, default)


DEBUG = _env("DJANGO_DEBUG", "True").lower() in {"true", "1", "yes"}
SECRET_KEY = _env("DJANGO_SECRET_KEY") or (
    secrets.token_urlsafe(64) if DEBUG else ""
)
if not SECRET_KEY:
    raise RuntimeError("DJANGO_SECRET_KEY must be configured when DJANGO_DEBUG is false.")

vercel_url = (os.getenv("VERCEL_URL") or "").strip()
ALLOWED_HOSTS = [
    host.strip()
    for host in [
        *_env("DJANGO_ALLOWED_HOSTS", "").split(","),
        ".vercel.app",
        "boumedianiholding.tech",
        "www.boumedianiholding.tech",
        vercel_url,
        "localhost",
        "127.0.0.1",
    ]
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in [
        *_env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(","),
        "https://*.vercel.app",
        "https://boumedianiholding.tech",
        "https://www.boumedianiholding.tech",
        f"https://{vercel_url}" if vercel_url else "",
    ]
    if origin.strip()
]
TRUSTED_PROXIES = [
    ip_network(cidr.strip(), strict=False)
    for cidr in _env("DJANGO_TRUSTED_PROXIES", "").split(",")
    if cidr.strip()
]

INSTALLED_APPS = [
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "sitecore",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "sitecore.middleware.AppwriteAvailabilityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "sitecore.auth.AppwriteAuthMiddleware",
    "sitecore.middleware.SiteLanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "sitecore.middleware.AdminLoginRateLimitMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "boumediani.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "src" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "boumediani.wsgi.application"

# Django does not persist application records or sessions.
DATABASES = {"default": {"ENGINE": "django.db.backends.dummy"}}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Casablanca"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = None if os.getenv("VERCEL") == "1" else BASE_DIR / "staticfiles"
WHITENOISE_USE_FINDERS = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedStaticFilesStorage"
        )
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/admin/login/"
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024

APPWRITE_ENDPOINT = _env("APPWRITE_ENDPOINT", "").rstrip("/")
APPWRITE_PROJECT_ID = _env("APPWRITE_PROJECT_ID", "")
APPWRITE_API_KEY = _env("APPWRITE_API_KEY", "")
APPWRITE_DATABASE_ID = _env("APPWRITE_DATABASE_ID", "boumediani")
APPWRITE_TABLE_ID = _env("APPWRITE_TABLE_ID", "records")
APPWRITE_BUCKET_ID = _env("APPWRITE_BUCKET_ID", "property-images")

EMAIL_HOST = _env("EMAIL_HOST", "")
EMAIL_PORT = int(_env("EMAIL_PORT", "587"))
EMAIL_USE_TLS = _env("EMAIL_USE_TLS", "True").lower() in {"true", "1", "yes"}
EMAIL_HOST_USER = _env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = _env("EMAIL_HOST_PASSWORD", "")
DEFAULT_FROM_EMAIL = _env("DEFAULT_FROM_EMAIL", "")
NOTIFICATION_EMAIL = _env("NOTIFICATION_EMAIL", "")

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31_536_000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    if _env("DJANGO_TRUST_PROXY_SSL_HEADER", "False").lower() in {
        "true",
        "1",
        "yes",
    }:
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

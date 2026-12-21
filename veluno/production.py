from .settings import *

SECRET_KEY = os.getenv("VELUNO_KEY") or SECRET_KEY
if os.getenv("VELUNO_HOSTS"):
    ALLOWED_HOSTS = os.environ["VELUNO_HOSTS"].split(",")
DEBUG = False
if not os.getenv("DATABASE_URL"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["PGDATABASE"],
            "USER": os.environ["PGUSER"],
            "PASSWORD": os.environ["PGPASSWORD"],
            "HOST": os.environ["PGHOST"],
            "PORT": os.getenv("PGPORT", "5432"),
            "OPTIONS": {"sslmode": "verify-full"},
        }
    }
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_REDIRECT_EXEMPT = [r"^health/ready/$"]
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
STATIC_ROOT = "collected"
if not os.getenv("SMTP_HOST"):
    if not os.getenv("RENDER"):
        raise RuntimeError("Configure SMTP_HOST")
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
if "whitenoise.middleware.WhiteNoiseMiddleware" not in MIDDLEWARE:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
if os.getenv("VELUNO_TRUST_PROXY") == "1" or os.getenv("RENDER"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_AGE = 28800
ADMIN_MFA = True
STRICT_PAYROLL = True
QUEUE_NOTICES = True
DEFAULT_FROM_EMAIL = os.getenv("VELUNO_FROM", "noreply@veluno.local")

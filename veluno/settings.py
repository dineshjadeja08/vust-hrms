import os, secrets

SECRET_KEY = os.getenv("VELUNO_KEY") or secrets.token_hex(40)
DEBUG = os.getenv("VELUNO_LOCAL") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
INSTALLED_APPS = [
    "django.contrib." + x
    for x in ("auth", "contenttypes", "sessions", "messages", "staticfiles")
] + ["veluno"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "veluno.urls"
TEMPLATES = [
    dict(
        BACKEND="django.template.backends.django.DjangoTemplates",
        APP_DIRS=True,
        OPTIONS={
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    )
]
STATIC_URL = "/static/"
DATABASES = {
    "default": dict(ENGINE="django.db.backends.sqlite3", NAME="preview.sqlite3")
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"
TIME_ZONE = "Asia/Kolkata"
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
AUTH_PASSWORD_VALIDATORS = [
    dict(NAME="django.contrib.auth.password_validation." + v)
    for v in [
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    ]
]
DEFAULT_FROM_EMAIL = os.getenv("VELUNO_FROM", "hello@veluno.invalid")
if os.getenv("SMTP_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["SMTP_HOST"]
    EMAIL_PORT = int(os.getenv("SMTP_PORT", "587"))
    EMAIL_USE_TLS = True
    EMAIL_HOST_USER = os.environ["SMTP_USER"]
    EMAIL_HOST_PASSWORD = os.environ["SMTP_PASSWORD"]

MIDDLEWARE.append("veluno.guard.Gate")
EMAIL_TIMEOUT = 10

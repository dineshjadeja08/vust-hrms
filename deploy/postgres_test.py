from veluno.settings import *

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "USER": "postgres",
        "PASSWORD": "ephemeral",
        "NAME": "postgres",
    }
}

#!/bin/sh
set -eu
python manage.py makemigrations --check --dry-run
python manage.py test
export VELUNO_KEY="$(python -c 'import secrets;print(secrets.token_urlsafe(64))')" VELUNO_HOSTS=localhost PGUSER=test PGDATABASE=test PGPASSWORD=test PGHOST=localhost SMTP_HOST=localhost SMTP_USER=test SMTP_PASSWORD=test VELUNO_FROM=test@example.invalid DJANGO_SETTINGS_MODULE=veluno.production
python manage.py check --deploy --fail-level WARNING
python manage.py collectstatic --noinput

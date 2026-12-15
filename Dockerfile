FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt && useradd -m veluno
COPY --chown=veluno:veluno . .
USER veluno
ENV DJANGO_SETTINGS_MODULE=veluno.production
CMD ["sh","-c","python manage.py collectstatic --noinput && exec gunicorn veluno.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 45 --access-logfile -"]

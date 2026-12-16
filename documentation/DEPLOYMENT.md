# Deployment Checklist

- Set a strong random `SECRET_KEY` via environment variables.
- Set `DEBUG = False` and populate `ALLOWED_HOSTS`.
- Serve static files via `collectstatic` and WhiteNoise or a reverse proxy.
- Migrate from SQLite to PostgreSQL for concurrent production workloads.
- Enable HTTPS (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`).

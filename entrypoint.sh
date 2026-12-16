#!/bin/sh
set -eu
cd /app
mkdir -p database media
python manage.py makemigrations accounts academics operations
python manage.py migrate
exec "$@"

#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
mkdir -p database
python manage.py makemigrations accounts academics operations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

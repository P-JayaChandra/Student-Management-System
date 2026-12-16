# Frequently Asked Questions

## Why do I get a missing table error on first run?
Generate and apply migrations first:
`python manage.py makemigrations accounts academics operations && python manage.py migrate`

## How do I seed demo data?
Run `python scripts/seed_demo.py` after applying migrations.

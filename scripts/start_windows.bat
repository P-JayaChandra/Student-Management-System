@echo off
cd /d %~dp0\..
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if not exist database mkdir database
python manage.py makemigrations accounts academics operations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver

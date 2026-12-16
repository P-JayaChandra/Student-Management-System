.PHONY: install migrate run test check docker-up docker-down

install:
	python -m pip install -r ASMS/requirements.txt

migrate:
	cd ASMS && python manage.py makemigrations accounts academics operations
	cd ASMS && python manage.py migrate

run:
	cd ASMS && python manage.py runserver

test:
	cd ASMS && python manage.py test

check:
	cd ASMS && python manage.py check

docker-up:
	docker compose up --build

docker-down:
	docker compose down

.PHONY: install up down migrate run test lint

install:
	pip install -e ".[dev]"

up:
	docker compose up -d

down:
	docker compose down

migrate:
	alembic upgrade head

run:
	uvicorn larder.main:app --reload --host $${APP_HOST:-0.0.0.0} --port $${APP_PORT:-8000}

test:
	pytest

lint:
	ruff check .
	mypy .

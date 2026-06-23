.PHONY: install up down migrate run ingest test lint

install:
	pip install -e ".[dev]"

up:
	docker compose up -d

down:
	docker compose down

migrate:
	alembic upgrade head

run:
	uvicorn app.main:app --reload --host $${APP_HOST:-0.0.0.0} --port $${APP_PORT:-8000}

ingest:
	python -m scripts.run_ingestion_manually

test:
	pytest

lint:
	ruff check .
	mypy .

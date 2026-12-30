.PHONY: setup backend-setup frontend-setup backend frontend sandbox test lint dev

setup: backend-setup frontend-setup

backend-setup:
	cd backend && uv sync --extra dev --extra rag --extra ml
	uv run --project backend python scripts/ingest_corpus.py --docs corpus --reset

frontend-setup:
	cd frontend && npm install

sandbox:
	docker build -t mentor-sandbox:latest sandbox

backend:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

frontend:
	cd frontend && npm run dev

test:
	cd backend && uv run pytest -q

lint:
	cd backend && uv run ruff check app tests

dev:
	@echo "Run 'make backend' and 'make frontend' in two terminals (plus 'make sandbox' once)."

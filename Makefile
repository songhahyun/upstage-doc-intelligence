.PHONY: backend-install backend-dev frontend-install frontend-dev test lint typecheck

backend-install:
	cd backend && pip install -e ".[dev]"

backend-dev:
	cd backend && uvicorn docflow.main:app --reload --port 8000

frontend-install:
	cd frontend && npm install

frontend-dev:
	cd frontend && npm run dev

test:
	cd backend && pytest

lint:
	cd backend && ruff check src tests

typecheck:
	cd frontend && npm run typecheck

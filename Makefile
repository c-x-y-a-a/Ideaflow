.PHONY: help setup setup-backend install-frontend dev-backend dev-frontend typecheck docker-up docker-down clean

help:
	@echo "Ideaflow development commands:"
	@echo "  make setup            Install backend and frontend dependencies"
	@echo "  make setup-backend    Install backend dependencies only"
	@echo "  make install-frontend Install frontend dependencies only"
	@echo "  make dev-backend      Start backend on http://localhost:8001"
	@echo "  make dev-frontend     Start frontend dev server"
	@echo "  make typecheck        Run frontend TypeScript typecheck"
	@echo "  make docker-up        Start Docker Compose deployment"
	@echo "  make docker-down      Stop Docker Compose deployment"
	@echo "  make clean            Remove generated local artifacts"

setup:
	powershell -ExecutionPolicy Bypass -File ./setup.ps1

setup-backend:
	cd backend && uv sync --frozen

install-frontend:
	cd frontend && corepack pnpm install --frozen-lockfile

dev-backend:
	cd backend && ./.venv/Scripts/python.exe -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload

dev-frontend:
	cd frontend && corepack pnpm dev

typecheck:
	cd frontend && corepack pnpm typecheck

docker-up:
	docker compose -f docker/docker-compose.yaml up -d --build

docker-down:
	docker compose -f docker/docker-compose.yaml down

clean:
	powershell -NoProfile -Command "Remove-Item -Recurse -Force ./.env, ./config.yaml, ./backend/.venv, ./backend/.deer-flow, ./frontend/.env, ./frontend/node_modules, ./frontend/.next, ./frontend/tsconfig.tsbuildinfo -ErrorAction SilentlyContinue"

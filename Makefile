.PHONY: install lint format test run stop docker-clean docker-clean-all

UV_CACHE_DIR ?= .uv-cache
UV_PYTHON_INSTALL_DIR ?= .uv-python
export UV_CACHE_DIR UV_PYTHON_INSTALL_DIR

GOBIN := $(abspath .tools/bin)
export GOBIN

GO_EXE := $(if $(filter Windows_NT,$(OS)),.exe,)
GOLANGCI_LINT := ../../.tools/bin/golangci-lint$(GO_EXE)

install:
	uv sync --locked
	cd frontend && npm ci
	go install github.com/golangci/golangci-lint/v2/cmd/golangci-lint@v2.8.0

lint:
	uv run ruff check backend tests swagger
	uv run ruff format --check backend tests swagger
	cd backend/auth-service && uv run --project ../.. mypy app models services tests
	cd backend/recommendation-service && uv run --project ../.. mypy app main.py tests
	uv run mypy swagger tests
	cd backend/product-catalog-service && "$(GOLANGCI_LINT)" run ./...
	cd frontend && npm run lint

format:
	uv run ruff check --fix backend tests swagger
	uv run ruff format backend tests swagger
	cd backend/product-catalog-service && "$(GOLANGCI_LINT)" run --fix ./...
	cd frontend && npm run format

test:
	uv run python tests/run_tests.py

run:
	docker compose up --build

stop:
	docker compose down

docker-clean:
	docker compose down --volumes --remove-orphans

docker-clean-all:
	-docker stop $$(docker ps -a -q)
	-docker rm $$(docker ps -a -q)
	-docker rmi $$(docker images -q)
	docker system prune -a --volumes -f

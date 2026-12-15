.PHONY: help deps lint check test live schema build version
.DEFAULT_GOAL := help

help: ## Display help message
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[0;36m%-12s\033[0m %s\n", $$1, $$2}'

deps: ## Install dependencies
	uv sync

lint: ## Format the code and fix what can be fixed
	uv run ruff format
	uv run ruff check --fix

check: ## Check formatting, lint and types
	uv run ruff format --check
	uv run ruff check
	uv run mypy

test: ## Run the test suite, which has to cover every line and branch
	uv run pytest --cov

live: ## Test against a development store, with SHOP and TOKEN set
	uv run pytest tests_live

schema: ## Check every query and input type against the schema Shopify publishes
	uv run python scripts/check_schema.py

build: ## Build the package, then check it installs and imports
	rm -rf dist
	uv build --no-sources
	uv run --isolated --no-project --with dist/*.whl python -c "import shopify_admin_client"

version: ## Set the version, e.g. make version VERSION=0.2.0
	uv version $(VERSION) --frozen

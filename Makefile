# Shortcuts, like npm scripts. Run `make help` to list them.
# Local targets use the active venv; docker-* targets need Docker Desktop.

export PYTHONPATH := src
IMAGE  := briefcam-automation:local
DRUN   := docker run --rm --platform linux/amd64 --user "$(shell id -u):$(shell id -g)" -v "$(CURDIR)/artifacts:/app/artifacts"
INPUT  := examples/azure_resources.json

.DEFAULT_GOAL := help
.PHONY: help ui ui-headed api unit all lint app cli cli-execute site docker-build docker-ui docker-api docker-unit docker-cli docker-cli-execute

help: ## List the shortcuts
	@grep -E "^[a-z-]+:.*##" $(MAKEFILE_LIST) | awk -F":.*## " '{printf "  make %-20s %s\n", $$1, $$2}'

ui: ## UI tests, headless
	pytest -m ui --env test
ui-headed: ## UI tests, visible Chrome
	pytest -m ui --headed
api: ## API tests (needs internet)
	pytest -m api --env test
unit: ## Unit tests (no network, no browser)
	pytest -m unit
all: ## Every test, headless
	pytest --env test
lint: ## ruff check and format check
	ruff check . && ruff format --check .
app: ## The Task 1 app (seed 42)
	python -m briefcam_automation.main --env test --seed 42
cli: ## Cleanup CLI, report only
	python -m tools.cleanup.cli --input $(INPUT)
cli-execute: ## Cleanup CLI, simulated delete (exit 1 is expected)
	python -m tools.cleanup.cli --input $(INPUT) --execute
site: ## Build the Pages site and open it
	python -m tools.pages.build_site --artifacts artifacts --output site --pytest-exit-code 0 && open site/index.html

docker-build: ## Build the Docker image
	docker build --platform linux/amd64 --build-arg VCS_REF="$$(git rev-parse HEAD)" -t $(IMAGE) .
docker-ui: ## UI tests in Docker
	mkdir -p artifacts && $(DRUN) $(IMAGE) -m ui
docker-api: ## API tests in Docker
	mkdir -p artifacts && $(DRUN) $(IMAGE) -m api
docker-unit: ## Unit tests in Docker
	mkdir -p artifacts && $(DRUN) $(IMAGE) -m unit
docker-cli: ## Cleanup CLI in Docker, report only
	mkdir -p artifacts && $(DRUN) --entrypoint python $(IMAGE) -m tools.cleanup.cli --input $(INPUT)
docker-cli-execute: ## Cleanup CLI in Docker, simulated delete
	mkdir -p artifacts && $(DRUN) --entrypoint python $(IMAGE) -m tools.cleanup.cli --input $(INPUT) --execute

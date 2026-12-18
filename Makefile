COMMANDS := setup preflight start stop restart status logs doctor discover deploy backup rollback
.PHONY: help $(COMMANDS) validate test build

help:
	@echo 'Available commands: $(COMMANDS) validate test build'

$(COMMANDS):
	@./setup.sh $@

validate:
	docker compose -f infrastructure/docker-compose.yml config -q
	.venv/bin/python -m yamllint infrastructure modules integrations .github
	scripts/check-ha.sh

test:
	.venv/bin/python -m pytest

build:
	.venv/bin/python -m scripts.release

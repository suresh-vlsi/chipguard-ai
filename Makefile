# CHIPGUARD AI — all core workflows are free and local.
IMAGE ?= chipguard-ai:latest
RUN = docker run --rm --add-host=host.docker.internal:host-gateway -e OLLAMA_HOST=http://host.docker.internal:11434 -v $(PWD)/runs:/app/runs -v $(PWD)/designs:/app/designs $(IMAGE)
DESIGN ?= designs/sync_fifo
BUG ?= fifo_write_when_full

.PHONY: help test docker-build docker-doctor docker-smoke docker-bench-replay docker-bench docker-fix docker-fix-replay shell

help:
	@echo "make test                  Python unit tests"
	@echo "make docker-build          build free local EDA toolchain image"
	@echo "make docker-doctor         check Verilator / compiler"
	@echo "make docker-smoke          validate golden RTL and injected bugs"
	@echo "make docker-bench-replay   deterministic offline benchmark (no AI/API)"
	@echo "make docker-fix-replay     offline recorded-agent demo for one known bug"
	@echo "make docker-bench          live local Ollama agent benchmark (Ollama required)"
	@echo "make docker-fix            live local Ollama agent repair (Ollama required)"

test:
	PYTHONPATH=src python3 -m unittest discover -s tests -t . -v

docker-build:
	docker build -t $(IMAGE) .

docker-doctor:
	$(RUN) doctor

docker-smoke:
	$(RUN) smoke

docker-bench-replay:
	$(RUN) bench --backend replay

docker-bench:
	$(RUN) bench --backend ollama

docker-fix:
	$(RUN) fix $(DESIGN) --bug $(BUG) --backend ollama

docker-fix-replay:
	$(RUN) fix $(DESIGN) --bug $(BUG) --backend replay

shell:
	docker run --rm -it --entrypoint bash -v $(PWD)/runs:/app/runs $(IMAGE)

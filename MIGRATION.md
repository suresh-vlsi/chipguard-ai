# Sentinel RTL → CHIPGUARD AI migration

This release preserves the original RTL designs, testbenches, SVA properties, injected
bug catalog, replay fixtures, verification pipeline, patch guardrails and tests.

Branding/package changes:
- Python package: `sentinel` → `chipguard`
- CLI: `sentinel` → `chipguard`
- Distribution: `sentinel-rtl` → `chipguard-ai`
- Docker image: `chipguard-ai:latest`
- Environment: `SENTINEL_*` → `CHIPGUARD_*`

Cost changes:
- Removed the paid Anthropic backend and SDK dependency.
- Default live-model backend is local Ollama.
- Replay mode runs without any LLM or API key.
- Core Python package has no third-party runtime dependencies.

The replay backend is deterministic and must not be presented as live autonomous AI.
Ollama is the free local inference option; model quality and speed depend on the user's
own computer. The project requires free EDA tooling (Verilator, compiler toolchain).

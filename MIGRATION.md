# Sentinel RTL → CHIPGUARD AI migration

This release preserves the original RTL designs, testbenches, SVA properties, injected
bug catalog, replay fixtures, verification pipeline, patch guardrails and tests.

Branding/package changes:
- Python package: `sentinel` → `chipguard`
- CLI: `sentinel` → `chipguard`
- Distribution: `sentinel-rtl` → `chipguard-ai`
- Docker image: `chipguard-ai:latest`
- Environment: `SENTINEL_*` → `CHIPGUARD_*`

Implementation changes:
- Removed the previous hosted-model provider integration.
- Added Ollama as an optional local model backend.
- Retained deterministic replay for repeatable integration testing.
- Core Python package uses the standard library at runtime.

The replay backend is deterministic and must not be presented as live autonomous AI.
Ollama model quality and speed depend on the user's local compute environment. The
project uses Verilator and a supported compiler toolchain for RTL validation.

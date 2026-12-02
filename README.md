# CHIPGUARD AI

## Autonomous RTL Verification, Debugging & Self-Repair

**Find RTL bugs. Explain failures. Validate repairs.**

CHIPGUARD AI is an engineering platform for SystemVerilog RTL verification, simulation-evidence analysis, failure diagnosis, guarded patch generation, and regression-based repair validation.

It is derived from the CHIPGUARD RTL prototype and retains its verification-first architecture and design corpus. The project has been rebranded as CHIPGUARD AI.

**Project Links**

- **Website:** https://suresh-vlsi.github.io/chipguard-ai/
- **Source Code:** https://github.com/suresh-vlsi/chipguard-ai
- **Latest Release:** https://github.com/suresh-vlsi/chipguard-ai/releases/tag/v1.0.0
- **Interactive Demo:** https://precipitation-skating-market-operator.trycloudflare.com

---

## Interactive Dashboard

![CHIPGUARD AI Dashboard](assets/CHIPGUARD_AI_Dashboard.png)

The interactive dashboard provides scenario exploration, backend selection, verification pipeline visualization, execution status, and simulation log access.

## Execution Modes

CHIPGUARD AI supports two execution modes:

- **Replay mode:** Deterministic recorded agent decisions for repeatable workflow demonstrations and integration testing. It exercises RTL simulation, patch guardrails, and independent re-verification; it is not live model reasoning.
- **Ollama mode:** Optional local model inference using a supported coding model. Model performance depends on the selected model and available compute resources.

## Included Designs

| Design | Verification focus | Injected bugs |
|---|---|---:|
| `sync_fifo` | Occupancy, full/empty, read/write scoreboard | 3 |
| `rr_arbiter` | One-hot grants, fairness, reset/pointer behavior | 3 |
| `stream_reg` | Ready/valid protocol, data retention | 2 |

The project includes SystemVerilog testbenches, SVA checkers, injected faulty variants, recorded replay decisions, Python orchestration, patch guardrails, waveform parsing, and benchmark reporting.

## System Architecture

```mermaid
flowchart TD
    A["SystemVerilog RTL + Testbench + SVA"]
    B["Verilator Lint & Compilation"]
    C["Multi-Seed Simulation"]
    D["Evidence Collection"]
    E["Failure Diagnosis"]
    F["Deterministic Replay / Optional Ollama"]
    G["Guarded RTL Patch Generation"]
    H["Independent Regression Validation"]
    I["Verified Repair Report"]

    A --> B --> C --> D --> E
    E --> F --> G --> H --> I
    H -->|Validation fails| E
```

### Verification Pipeline

1. **Verify** — Lint, compile and simulate over multiple seeds.
2. **Collect Evidence** — Parse SVA/scoreboard failures and extract waveform excerpts.
3. **Diagnose** — Investigate specifications, RTL, checkers and waveform evidence.
4. **Generate Guarded Patch** — Propose minimal search/replace edits.
5. **Validate** — Lint, rebuild and re-simulate the candidate on a larger seed set.
6. **Report** — Generate Markdown/JSON reports, diffs and agent traces.

## Software Stack

- Python 3.11+
- Verilator 5+
- GCC / G++ and Make
- Docker Engine/Desktop (optional; native WSL setup is supported)
- Ollama (optional, for live local AI)
- Qwen2.5-Coder 3B model (optional; local model download)

No Python runtime dependencies are required by the core package beyond the standard library. Packaging uses setuptools.

## Option A — Deterministic Replay Setup

### Install prerequisites

On Ubuntu / WSL:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip verilator make g++
```

### Install CHIPGUARD AI

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### Run tests and diagnostics

```bash
make test
chipguard doctor
chipguard list
chipguard smoke
```

### Run a known bug through the recorded replay backend

```bash
chipguard fix designs/sync_fifo --bug fifo_write_when_full --backend replay
```

### Run the full replay benchmark

```bash
chipguard bench --backend replay
```

Replay fixtures exist only for the catalogued bugs. Replay is an offline integration test and not an AI model evaluation.

## Option B — Local Model-Assisted Workflow with Ollama

1. Install Ollama from https://ollama.com/.
2. Pull a coding model:

```bash
ollama pull qwen2.5-coder:3b
```

3. Ensure the Ollama service is running.
4. In WSL, set the host if Ollama runs on Windows and WSL cannot reach localhost:

```bash
export OLLAMA_HOST=http://localhost:11434
```

5. Run a known catalogued bug:

```bash
chipguard fix designs/sync_fifo --bug fifo_write_when_full --backend ollama
```

Or run the full benchmark:

```bash
chipguard bench --backend ollama
```

Model performance depends on available memory and the selected model. A small model may need more iterations or may fail to produce a valid repair. Every proposed patch must still pass CHIPGUARD's guardrails and independent regression validation.

## Docker Workflow

Docker is optional. It packages Verilator and the CHIPGUARD CLI into a reproducible local environment:

```bash
make docker-build
make docker-doctor
make docker-smoke
make docker-bench-replay
```

For local Ollama inference from Docker, the compose file points to `host.docker.internal:11434`. Confirm the Ollama host is reachable from the container. Native WSL execution is often simpler for the first Ollama integration.

## CLI Reference

```bash
chipguard doctor
chipguard list
chipguard verify designs/sync_fifo
chipguard smoke
chipguard fix designs/sync_fifo --bug fifo_write_when_full --backend replay
chipguard fix designs/sync_fifo --bug fifo_write_when_full --backend ollama
chipguard bench --backend replay
chipguard bench --backend ollama
```

## Safety and Evaluation

The agent does not directly overwrite the original golden RTL. Candidate patches are staged separately and validated before being marked fixed. Review all generated patches before adopting them in a real design.

The smoke test checks that golden RTL passes and injected faulty variants are detected. The benchmark distinguishes functional checker failures from compile/build failures.

The demonstrated smoke suite covers three golden RTL designs and eight injected bug scenarios. Report measured results from your own environment; do not claim a detection or repair rate before running the acceptance flow.

## Browser Dashboard

The EDA-style dashboard is implemented with Python's standard library and the existing CHIPGUARD CLI.

Start the dashboard:

```bash
source .venv/bin/activate
export CHIPGUARD_DEMO_PASSWORD='use-a-long-unique-password'
python dashboard/server.py
```

Open:

```text
http://127.0.0.1:8501
```

The dashboard offers only the eight catalogued design/bug combinations; it does not accept arbitrary shell commands, user RTL uploads, or arbitrary file paths.

Use **Replay** for a deterministic offline demonstration. Use **Ollama** only after the local Ollama service and model are ready. Replay is not live model reasoning.

The server binds to `127.0.0.1` by default. Do not change it to `0.0.0.0` for a public demo.

See [dashboard/README.md](dashboard/README.md) for temporary Cloudflare sharing and the permanent GitHub Pages site workflow.

## Known Limitations

- Verilator is a 2-state simulator; X-propagation testing needs a 4-state simulator.
- Current repair validation is simulation-based; formal equivalence/SymbiYosys integration is a future extension.
- Replay mode uses recorded model decisions and must not be described as autonomous AI.
- Ollama inference performance is limited by available local compute resources.

---

## Creator

**Created by KUSUMURU SURESH KUMAR**

**CHIPGUARD AI — Find RTL bugs. Explain failures. Validate repairs.**

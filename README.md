# CHIPGUARD AI
## Autonomous RTL Verification, Debugging & Self-Repair

CHIPGUARD AI is a local-first engineering project for verifying SystemVerilog RTL,
collecting simulation evidence, diagnosing failures, proposing guarded patches, and
re-running regression tests.

It is derived from the CHIPGUARD RTL prototype and retains its verification-first
architecture and design corpus. The project has been rebranded as CHIPGUARD AI.

## Cost policy: no paid services required

The complete core workflow can be run without paid APIs, cloud credits, subscriptions,
or an API key.

Two execution modes are provided:

- **Replay mode**: deterministic recorded agent decisions; fully offline after setup.
  This exercises real RTL simulation, patch guardrails, and re-verification, but does
  not represent live model reasoning.
- **Ollama mode**: optional local model inference using Ollama on your own computer.
  Ollama software and supported models are free to use; inference consumes local RAM,
  CPU/GPU and electricity. No hosted model API is called.

The Anthropic/Claude backend and its SDK dependency have been removed from the
supported implementation. No API key is needed.

## Included designs

| Design | Verification focus | Injected bugs |
|---|---|---:|
| `sync_fifo` | occupancy, full/empty, read/write scoreboard | 3 |
| `rr_arbiter` | one-hot grants, fairness, reset/pointer behavior | 3 |
| `stream_reg` | ready/valid protocol, data retention | 2 |

The project includes SystemVerilog testbenches, SVA checkers, injected faulty variants,
recorded replay decisions, Python orchestration, patch guardrails, waveform parsing,
and benchmark reporting.

## Free software stack

- Python 3.11+
- Verilator 5+
- GCC / G++ and Make
- Docker Engine/Desktop (optional; native WSL setup is supported)
- Ollama (optional, for live local AI)
- Qwen2.5-Coder 3B model (optional; local model download)

No Python runtime dependencies are required by the core package beyond the standard
library. Packaging uses setuptools.

## Option A — deterministic offline setup (no LLM required)

On Ubuntu / WSL:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip verilator make g++
```

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
make test
chipguard doctor
chipguard list
chipguard smoke
```

Run a known bug through the recorded replay backend:

```bash
chipguard fix designs/sync_fifo --bug fifo_write_when_full --backend replay
```

Run the full replay benchmark:

```bash
chipguard bench --backend replay
```

Replay fixtures exist only for the catalogued bugs. Replay is an offline integration
test and not an AI model evaluation.

## Option B — free local AI with Ollama

1. Install Ollama from https://ollama.com/ .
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

Model performance depends on available memory and the selected model. A small model
may need more iterations or may fail to produce a valid repair. Every proposed patch
must still pass CHIPGUARD's guardrails and independent regression validation.

## Docker workflow

Docker is optional. It packages Verilator and the CHIPGUARD CLI into a reproducible
local environment:

```bash
make docker-build
make docker-doctor
make docker-smoke
make docker-bench-replay
```

For local Ollama inference from Docker, the compose file points to
`host.docker.internal:11434`. Confirm the Ollama host is reachable from the container.
Native WSL execution is often simpler for the first Ollama integration.

## CLI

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

## Architecture

1. **Verifier** — lint, compile and simulate over multiple seeds.
2. **Evidence collector** — parse SVA/scoreboard failures and extract waveform excerpts.
3. **Debugger agent** — investigate spec, RTL, checkers and waveform evidence.
4. **Fixer agent** — propose minimal search/replace edits.
5. **Patch guardrails** — reject protected-file edits and suspicious patches.
6. **Validator** — lint, rebuild and re-simulate the candidate on a larger seed set.
7. **Reporter** — write Markdown/JSON reports, diffs and agent traces.

## Safety and evaluation

The agent does not directly overwrite the original golden RTL. Candidate patches are
staged separately and validated before being marked fixed. Review all generated patches
before adopting them in a real design.

The smoke test checks that golden RTL passes and injected faulty variants are detected.
The benchmark distinguishes functional checker failures from compile/build failures.
Report measured results from your own environment; do not claim a detection or repair
rate before running the acceptance flow.

## Known limitations

- Verilator is a 2-state simulator; X-propagation testing needs a 4-state simulator.
- Current repair validation is simulation-based; formal equivalence/SymbiYosys integration
  is a future extension.
- Replay mode uses recorded model decisions and must not be described as autonomous AI.
- Ollama inference is local and free but is limited by local compute resources.

## Browser dashboard (free, no extra Python packages)

The EDA-style dashboard is implemented with Python's standard library and the existing CHIPGUARD CLI:

```bash
source .venv/bin/activate
export CHIPGUARD_DEMO_PASSWORD='use-a-long-unique-password'
python dashboard/server.py
```

Open `http://127.0.0.1:8501`. The dashboard offers only the eight catalogued design/bug combinations; it does not accept arbitrary shell commands, user RTL uploads, or arbitrary file paths. Use **Replay** for a deterministic offline demonstration. Use **Ollama** only after the local Ollama service and model are ready. Replay is not live model reasoning.

The server binds to `127.0.0.1` by default. Do not change it to `0.0.0.0` for a public demo. See [dashboard/README.md](dashboard/README.md) for temporary Cloudflare sharing and the permanent GitHub Pages site workflow.

#!/usr/bin/env python3
"""CHIPGUARD AI demo dashboard. Standard-library only; localhost by default."""
from __future__ import annotations
import base64, json, os, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).resolve().parent / "index.html"
HOST = os.environ.get("CHIPGUARD_DEMO_HOST", "127.0.0.1")
PORT = int(os.environ.get("CHIPGUARD_DEMO_PORT", "8501"))
PASSWORD = os.environ.get("CHIPGUARD_DEMO_PASSWORD", "")
ALLOW_OLLAMA = os.environ.get("CHIPGUARD_DEMO_ALLOW_OLLAMA", "0") == "1"
CASES = {
    "sync_fifo/fifo_write_when_full": ("sync_fifo", "fifo_write_when_full", "Replay", "FIFO accepts a write while full"),
    "sync_fifo/fifo_full_off_by_one": ("sync_fifo", "fifo_full_off_by_one", "Replay", "FIFO full flag off by one"),
    "sync_fifo/fifo_simul_rdwr_count": ("sync_fifo", "fifo_simul_rdwr_count", "Replay", "Simultaneous read/write count update"),
    "rr_arbiter/arb_fixed_priority": ("rr_arbiter", "arb_fixed_priority", "Replay", "Arbiter loses round-robin fairness"),
    "rr_arbiter/arb_multi_grant": ("rr_arbiter", "arb_multi_grant", "Replay", "Arbiter issues multiple grants"),
    "rr_arbiter/arb_reset_pointer": ("rr_arbiter", "arb_reset_pointer", "Replay", "Arbiter reset pointer fault"),
    "stream_reg/stream_ready_always": ("stream_reg", "stream_ready_always", "Replay", "Ready asserted while downstream is stalled"),
    "stream_reg/stream_valid_sticky": ("stream_reg", "stream_valid_sticky", "Replay", "Valid remains asserted incorrectly"),
}
state = {"running": False, "started": None, "finished": None, "exit_code": None, "case": None, "backend": None, "log": [], "run_dir": None}
lock = threading.Lock()


def add_log(line: str) -> None:
    with lock:
        state["log"].append(line.rstrip("\n"))
        state["log"] = state["log"][-600:]


def execute(case_id: str, backend: str) -> None:
    design, bug, _, _ = CASES[case_id]
    argv = ["chipguard", "fix", f"designs/{design}", "--bug", bug, "--backend", backend]
    add_log("$ " + " ".join(argv))
    try:
        proc = subprocess.Popen(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1, env=os.environ.copy())
        assert proc.stdout is not None
        for line in proc.stdout:
            add_log(line)
        code = proc.wait(timeout=240)
        run_dir = None
        for line in reversed(state["log"]):
            if line.strip().startswith("report:"):
                run_dir = line.split("report:", 1)[1].strip().rsplit("/report.md", 1)[0]
                break
        with lock:
            state.update(running=False, finished=time.time(), exit_code=code, run_dir=run_dir)
        add_log(f"[dashboard] Process finished with exit code {code}.")
    except Exception as exc:
        add_log(f"[dashboard] ERROR: {type(exc).__name__}: {exc}")
        with lock:
            state.update(running=False, finished=time.time(), exit_code=99)


class Handler(BaseHTTPRequestHandler):
    server_version = "CHIPGUARD-Demo/1.0"
    def log_message(self, fmt, *args):
        # Avoid writing request details to the terminal; only process logs are shown.
        pass

    def authorized(self) -> bool:
        if not PASSWORD:
            return True
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header.split(" ", 1)[1]).decode()
            return decoded == f"demo:{PASSWORD}"
        except Exception:
            return False

    def send_json(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if not self.authorized():
            self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="CHIPGUARD AI Demo"')
            self.send_header("Content-Length", "0"); self.end_headers(); return
        path = urlparse(self.path).path
        if path == "/":
            body = WEB.read_bytes(); self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        elif path == "/api/status":
            with lock: self.send_json({k: v for k, v in state.items() if k != "log"})
        elif path == "/api/logs":
            with lock: self.send_json({"log": state["log"]})
        elif path == "/api/catalog":
            self.send_json({"cases": [{"id": k, "design": v[0], "bug": v[1], "backend": v[2], "title": v[3]} for k,v in CASES.items()], "backends": ["replay", "ollama"] if ALLOW_OLLAMA else ["replay"]})
        else: self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if not self.authorized():
            self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="CHIPGUARD AI Demo"')
            self.send_header("Content-Length", "0"); self.end_headers(); return
        if urlparse(self.path).path != "/api/run": self.send_json({"error":"not found"},404); return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 4096: raise ValueError("request too large")
            payload = json.loads(self.rfile.read(size) or b"{}")
            case_id = payload.get("case")
            backend = payload.get("backend", "replay")
            if case_id not in CASES: raise ValueError("Select a catalogued demo case")
            if backend not in (["replay", "ollama"] if ALLOW_OLLAMA else ["replay"]): raise ValueError("Ollama is disabled for this demo server; use Replay")
            if backend == "ollama" and not os.environ.get("OLLAMA_HOST"):
                # CLI defaults to localhost; no secret is needed.
                pass
            with lock:
                if state["running"]: self.send_json({"error":"A run is already in progress"},409); return
                state.update(running=True, started=time.time(), finished=None, exit_code=None,
                             case=case_id, backend=backend, log=[], run_dir=None)
            threading.Thread(target=execute, args=(case_id, backend), daemon=True).start()
            self.send_json({"accepted": True})
        except Exception as exc: self.send_json({"error": str(exc)},400)


def main():
    if not PASSWORD:
        raise SystemExit("Set CHIPGUARD_DEMO_PASSWORD before starting the dashboard (required for safe sharing).")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"CHIPGUARD AI dashboard: http://{HOST}:{PORT}")
    print("Only preloaded design/bug identifiers are accepted. Ctrl+C to stop.")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == "__main__": main()

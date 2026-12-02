#!/usr/bin/env python3
"""CHIPGUARD AI demo dashboard. Standard-library only; localhost by default."""
from __future__ import annotations
import base64, json, os, re, subprocess, threading, time, uuid, zipfile, io
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from email.parser import BytesParser
from email.policy import default

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).resolve().parent / "index.html"
HOST = os.environ.get("CHIPGUARD_DEMO_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("CHIPGUARD_DEMO_PORT", "8501")))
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
state = {"running": False, "started": None, "finished": None, "exit_code": None, "case": None, "backend": None, "log": [], "run_dir": None, "custom": False}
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


MAX_UPLOAD = 5 * 1024 * 1024
SAFE_MODULE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")


def parse_upload(content_type: str, body: bytes) -> dict[str, list[tuple[str, bytes]]]:
    msg = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii", "strict") + b"\r\nMIME-Version: 1.0\r\n\r\n" + body
    )
    if not msg.is_multipart():
        raise ValueError("Expected multipart form upload")
    fields: dict[str, list[tuple[str, bytes]]] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        if not name:
            continue
        data = part.get_payload(decode=True) or b""
        # Text inputs are stored under their field name; uploaded files retain a sanitized basename.
        fields.setdefault(name, []).append((Path(filename).name if filename else name, data))
    return fields


def _save_group(fields, key, folder, allowed, required=False):
    items = fields.get(key, [])
    if required and not items:
        raise ValueError(f"Upload at least one {key.replace('_files', '').replace('_', ' ')} file")
    names=[]
    for original, data in items:
        name = Path(original).name
        if not name or name in (".", "..") or Path(name).suffix.lower() not in allowed:
            raise ValueError(f"Unsupported file for {key}: {name}")
        if len(data) > 1024 * 1024:
            raise ValueError(f"File too large: {name} (1 MB maximum per file)")
        # Unique filenames prevent collisions and path traversal.
        target_name = f"{len(names)+1}_{name}"
        target = folder / target_name
        target.write_bytes(data)
        names.append(target_name)
    return names


def create_custom_design(fields):
    def one(name, default=""):
        values=fields.get(name, [])
        return values[0][1].decode("utf-8").strip() if values else default
    top, tb_top = one("top"), one("tb_top")
    if not SAFE_MODULE.fullmatch(top) or not SAFE_MODULE.fullmatch(tb_top):
        raise ValueError("Enter valid Verilog module names for top and testbench top")
    clk = one("clk_period_ns", "10")
    if not clk.isdigit() or not 1 <= int(clk) <= 1000:
        raise ValueError("Clock period must be an integer from 1 to 1000 ns")
    ident=uuid.uuid4().hex[:12]
    root=ROOT / "runs" / "custom_uploads" / ident / "design"
    (root / "rtl").mkdir(parents=True, exist_ok=True)
    (root / "tb").mkdir(parents=True, exist_ok=True)
    (root / "sva").mkdir(parents=True, exist_ok=True)
    rtl=_save_group(fields,"rtl_files",root/"rtl",{".v",".sv"},True)
    tb=_save_group(fields,"tb_files",root/"tb",{".v",".sv"},True)
    sva=_save_group(fields,"sva_files",root/"sva",{".sv",".sva"})
    if "spec_file" in fields:
        spec_items=fields["spec_file"]
        if len(spec_items)>1: raise ValueError("Upload only one specification file")
        spec_name, spec_data=spec_items[0]
        if Path(spec_name).suffix.lower() not in {".md",".txt"}: raise ValueError("Specification must be .md or .txt")
        if len(spec_data)>256*1024: raise ValueError("Specification exceeds 256 KB")
        (root/"spec.md").write_bytes(spec_data)
        spec='spec.md'
    else: spec=None
    # A deterministic, generated TOML descriptor; uploaded paths never enter it.
    q=lambda x: json.dumps(x)
    lines=[f'name = {q("custom_"+ident)}',f'top = {q(top)}',f'tb_top = {q(tb_top)}',f'clk_period_ns = {int(clk)}',
           'rtl = ['+', '.join(q("rtl/"+x) for x in rtl)+']',
           'tb = ['+', '.join(q("tb/"+x) for x in tb)+']',
           'sva = ['+', '.join(q("sva/"+x) for x in sva)+']']
    if spec: lines.append(f'spec = {q(spec)}')
    (root/"design.toml").write_text("\n".join(lines)+"\n", encoding="utf-8")
    return ident, root


def execute_custom(ident: str, design_root: Path) -> None:
    argv=["chipguard","fix",str(design_root),"--backend","sarvam"]
    add_log("$ chipguard fix <uploaded-design> --backend sarvam")
    try:
        worker_env=os.environ.copy()
        worker_env["CHIPGUARD_SIMULATOR"]="remote"
        worker_env.setdefault("CHIPGUARD_WORKER_URL","http://host.docker.internal:8765")
        proc=subprocess.Popen(argv,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,env=worker_env)
        assert proc.stdout is not None
        for line in proc.stdout: add_log(line)
        code=proc.wait(timeout=1800)
        run_dir=None
        for line in reversed(state["log"]):
            if line.strip().startswith("report:"):
                candidate=line.split("report:",1)[1].strip().rsplit("/report.md",1)[0]
                run_dir=str((ROOT/candidate).resolve()) if not Path(candidate).is_absolute() else candidate
                break
        with lock: state.update(running=False,finished=time.time(),exit_code=code,run_dir=run_dir,custom=True)
        add_log(f"[dashboard] Custom RTL run finished with exit code {code}.")
    except Exception as exc:
        add_log(f"[dashboard] ERROR: {type(exc).__name__}: {exc}")
        with lock: state.update(running=False,finished=time.time(),exit_code=99,custom=True)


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
        if urlparse(self.path).path == "/health":
            self.send_json({"status": "healthy", "service": "chipguard-ai"})
            return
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
        elif path == "/api/artifact":
            with lock: run_dir=state.get("run_dir")
            name=urlparse(self.path).query
            if not run_dir or name not in ("report.md","fix.patch","fixed.zip"):
                self.send_json({"error":"artifact not available"},404); return
            base=Path(run_dir).resolve()
            if name=="fixed.zip":
                fixed=base/"fixed"
                if not fixed.is_dir(): self.send_json({"error":"validated RTL is not available"},404); return
                buf=io.BytesIO()
                with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
                    for f in fixed.rglob("*"):
                        if f.is_file(): z.write(f,f.relative_to(fixed))
                data=buf.getvalue(); filename="chipguard-fixed-rtl.zip"; ctype="application/zip"
            else:
                f=(base/name).resolve()
                if f.parent!=base or not f.is_file(): self.send_json({"error":"artifact not available"},404); return
                data=f.read_bytes(); filename=name; ctype="text/markdown; charset=utf-8" if name.endswith(".md") else "text/plain; charset=utf-8"
            self.send_response(200); self.send_header("Content-Type",ctype); self.send_header("Content-Disposition",f'attachment; filename="{filename}"'); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
        else: self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if not self.authorized():
            self.send_response(401); self.send_header("WWW-Authenticate", 'Basic realm="CHIPGUARD AI Demo"')
            self.send_header("Content-Length", "0"); self.end_headers(); return
        route=urlparse(self.path).path
        if route == "/api/custom-run":
            try:
                size=int(self.headers.get("Content-Length","0"))
                if size<=0 or size>MAX_UPLOAD: raise ValueError("Upload must be smaller than 5 MB total")
                body=self.rfile.read(size)
                fields=parse_upload(self.headers.get("Content-Type",""),body)
                # The dashboard host must explicitly opt in. This prototype is for trusted/local uploads only.
                if os.environ.get("CHIPGUARD_ENABLE_CUSTOM_UPLOAD","0")!="1":
                    raise ValueError("Custom RTL upload is disabled on this server")
                if not os.environ.get("SARVAM_API_KEY"):
                    raise ValueError("Cloud repair is not configured: SARVAM_API_KEY is missing")
                ident,design_root=create_custom_design(fields)
                with lock:
                    if state["running"]: raise ValueError("A run is already in progress")
                    state.update(running=True,started=time.time(),finished=None,exit_code=None,case="custom/"+ident,backend="sarvam",log=[],run_dir=None,custom=True)
                threading.Thread(target=execute_custom,args=(ident,design_root),daemon=True).start()
                self.send_json({"accepted":True,"id":ident})
            except Exception as exc: self.send_json({"error":str(exc)},400)
            return
        if route != "/api/run": self.send_json({"error":"not found"},404); return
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

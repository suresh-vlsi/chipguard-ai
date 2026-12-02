"""Remote Docker-isolated Verilator simulator."""
from __future__ import annotations
import base64, hashlib, json, os, time, urllib.error, urllib.request, uuid
from pathlib import Path
from typing import Any
from .sim import Simulator
from ..models import BuildResult, DesignSpec, Failure, LintResult, SimResult
from .log_parser import parse_lint, parse_sim_log

class RemoteDockerSimulator(Simulator):
    name="verilator (isolated Docker worker)"
    def __init__(self, url: str|None=None, token: str|None=None, timeout_s: int=300):
        self.url=(url or os.environ.get("CHIPGUARD_WORKER_URL","http://127.0.0.1:8765")).rstrip("/")
        self.token=token or os.environ.get("CHIPGUARD_WORKER_TOKEN","")
        self.timeout_s=timeout_s
        self._jobs: dict[str,str]={}
        if not self.token: raise RuntimeError("CHIPGUARD_WORKER_TOKEN is required for remote simulation")

    def _key(self, workdir: Path) -> str:
        return hashlib.sha256(str(workdir.resolve()).encode()).hexdigest()[:20]

    def _files(self, design: DesignSpec, rtl_files: list[Path]) -> tuple[dict[str,list[str]],list[dict[str,str]]]:
        groups={"rtl":[],"tb":[],"sva":[]}; payload=[]
        def add(group, name, path):
            raw=Path(path).read_bytes()
            if len(raw)>1024*1024: raise RuntimeError(f"source too large: {name}")
            safe=f"{len(groups[group])+1}_{Path(name).name}"
            groups[group].append(safe)
            payload.append({"path":f"{group}/{safe}","data":base64.b64encode(raw).decode("ascii")})
        for rel,path in zip(design.rtl,rtl_files): add("rtl",rel,path)
        for rel in design.tb: add("tb",rel,design.root/rel)
        for rel in design.sva: add("sva",rel,design.root/rel)
        if not groups["rtl"] or not groups["tb"]: raise RuntimeError("RTL and testbench sources are required")
        return groups,payload

    def _call(self, op, design, rtl_files, workdir, seed=1):
        groups,files=self._files(design,rtl_files)
        key=self._key(workdir)
        job=self._jobs.setdefault(key,uuid.uuid4().hex[:20])
        body=json.dumps({"job_id":job,"work_key":key,"operation":op,"seed":int(seed),
            "design":{"top":design.top,"tb_top":design.tb_top,**groups},"files":files}).encode()
        req=urllib.request.Request(self.url+"/v1/sim",data=body,headers={
            "Content-Type":"application/json","Authorization":"Bearer "+self.token},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=self.timeout_s+90) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail=e.read().decode(errors="replace")[:1500]
            raise RuntimeError(f"isolated worker HTTP {e.code}: {detail}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"cannot reach isolated worker at {self.url}: {e.reason}") from e

    def lint(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> LintResult:
        r=self._call("lint",design,rtl_files,workdir)
        errors,warnings=parse_lint(r.get("output",""))
        if r.get("returncode") and not errors: errors=[r.get("output","worker lint failed")[-1000:]]
        return LintResult(not errors,errors,warnings,r.get("output",""))

    def build(self, design: DesignSpec, rtl_files: list[Path], workdir: Path) -> BuildResult:
        self._cached_sources=self._files(design,rtl_files)
        r=self._call("build",design,rtl_files,workdir)
        ok=bool(r.get("build_ok"))
        fails=[] if ok else [Failure("compile","compile_error",None,r.get("output","isolated build failed")[-1500:])]
        return BuildResult(ok,r.get("output",""),Path("remote-simv") if ok else None,fails,workdir)

    def run(self, build: BuildResult, design: DesignSpec, seed: int, workdir: Path) -> SimResult:
        if not build.workdir: raise RuntimeError("remote build workdir missing")
        # Use the original RTL inputs, already staged by build, and avoid needing local Verilator.
        r=self._call("run",design,[build.workdir.parent / "unused"]*0,build.workdir,seed) if False else None
        # _call requires source paths; cache exact files from build stage.
        cached=getattr(self,"_cached_sources",None)
        if not cached: raise RuntimeError("remote simulator lost source cache between build and run")
        groups, files = cached
        key=self._key(build.workdir); job=self._jobs[key]
        body=json.dumps({"job_id":job,"work_key":key,"operation":"run","seed":int(seed),
            "design":{"top":design.top,"tb_top":design.tb_top,**groups},"files":files}).encode()
        req=urllib.request.Request(self.url+"/v1/sim",data=body,headers={
            "Content-Type":"application/json","Authorization":"Bearer "+self.token},method="POST")
        try:
            with urllib.request.urlopen(req,timeout=self.timeout_s+90) as resp: r=json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError("isolated worker run failed: "+e.read().decode(errors="replace")[:1200]) from e
        out=r.get("output",""); fails,saw=parse_sim_log(out)
        rc=int(r.get("returncode",1))
        if rc==124: fails.append(Failure("timeout","timeout",None,"simulation exceeded worker timeout"))
        elif rc and not fails: fails.append(Failure("tb","nonzero_exit",None,f"simulator exited {rc}: {out[-300:]}"))
        if not saw and not fails: fails.append(Failure("tb","no_pass_marker",None,"run ended without [TB_PASS]"))
        return SimResult(seed,True,rc==0 and saw and not fails,fails,out,None,0.0)

    def _cache_build_sources(self, design, rtl_files):
        self._cached_sources=self._files(design,rtl_files)

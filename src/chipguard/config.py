"""Loading design descriptors (design.toml), bug descriptors and agent config (TOML, stdlib only)."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .models import DesignSpec


def load_design(path: str | Path) -> DesignSpec:
    root = Path(path).resolve()
    if root.is_file():
        root = root.parent
    data = tomllib.loads((root / "design.toml").read_text())
    return DesignSpec(
        name=data["name"], root=root, top=data["top"], tb_top=data["tb_top"],
        clk_period_ns=int(data.get("clk_period_ns", 10)), rtl=list(data["rtl"]),
        tb=list(data.get("tb", [])), sva=list(data.get("sva", [])), spec_file=data.get("spec"))


@dataclass
class BugInfo:
    id: str
    title: str
    category: str
    file: str
    lines: tuple[int, int]
    dir: Path

    @property
    def replay_path(self) -> Path:
        return self.dir / "replay.json"


def list_bugs(design: DesignSpec) -> list[BugInfo]:
    out: list[BugInfo] = []
    bdir = design.root / "bugs"
    if not bdir.is_dir():
        return out
    for d in sorted(p for p in bdir.iterdir() if p.is_dir() and (p / "bug.toml").exists()):
        t = tomllib.loads((d / "bug.toml").read_text())
        out.append(BugInfo(t["id"], t["title"], t["category"], t["file"], tuple(t["lines"]), d))
    return out


def find_design_dirs(designs_root: str | Path) -> list[Path]:
    r = Path(designs_root)
    return sorted(p for p in r.iterdir() if p.is_dir() and (p / "design.toml").exists())


@dataclass
class AgentConfig:
    backend: str = "ollama"              # ollama (local model) | replay (offline deterministic)
    model: str = "qwen2.5-coder:3b"
    max_tokens: int = 4096
    max_tool_steps: int = 10
    max_iterations: int = 3               # repair attempts
    detect_seeds: list[int] = field(default_factory=lambda: [1, 2, 3])
    validate_seeds: list[int] = field(default_factory=lambda: [1, 2, 3, 4, 5, 6, 7, 8])
    max_patch_lines: int = 40
    sim_timeout_s: int = 300
    waveform_cycles_before: int = 8
    runs_dir: str = "runs"


def load_agent_config(path: Optional[str | Path] = None) -> AgentConfig:
    cfg = AgentConfig()
    candidates = [Path(path)] if path else [Path("config/agent.toml")]
    for p in candidates:
        if p.exists():
            data = tomllib.loads(p.read_text())
            for k, v in data.items():
                if hasattr(cfg, k):
                    setattr(cfg, k, v)
    cfg.model = os.environ.get("CHIPGUARD_MODEL", cfg.model)
    cfg.backend = os.environ.get("CHIPGUARD_BACKEND", cfg.backend)
    return cfg

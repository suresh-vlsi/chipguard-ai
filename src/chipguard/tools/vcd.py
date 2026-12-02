"""Minimal VCD reader + cycle-table excerpt used to give the debugger agent waveform evidence."""
from __future__ import annotations

import fnmatch
from bisect import bisect_left
from pathlib import Path
from typing import Optional

_UNIT_PS = {"s": 10**12, "ms": 10**9, "us": 10**6, "ns": 1000, "ps": 1, "fs": 0.001}


class VCD:
    def __init__(self) -> None:
        self.ps_per_tick: float = 1.0
        self.widths: dict[str, int] = {}
        self.changes: dict[str, list[tuple[int, str]]] = {}   # full name -> [(tick, value)]

    @classmethod
    def parse(cls, path: str | Path) -> "VCD":
        v = cls()
        idmap: dict[str, list[str]] = {}
        scope: list[str] = []
        tick = 0
        in_defs = True
        pending_ts = False
        with open(path, "r", errors="replace") as fh:
            for raw in fh:
                line = raw.strip()
                if not line:
                    continue
                if in_defs:
                    if pending_ts:
                        parts = line.replace("$end", "").split()
                        if parts:
                            num = "".join(c for c in "".join(parts) if c.isdigit())
                            unit = "".join(c for c in "".join(parts) if c.isalpha())
                            v.ps_per_tick = int(num or 1) * _UNIT_PS.get(unit, 1)
                        pending_ts = False
                        continue
                    if line.startswith("$timescale"):
                        body = line[len("$timescale"):].replace("$end", "").split()
                        if body:
                            s = "".join(body)
                            num = "".join(c for c in s if c.isdigit())
                            unit = "".join(c for c in s if c.isalpha())
                            v.ps_per_tick = int(num or 1) * _UNIT_PS.get(unit, 1)
                        else:
                            pending_ts = True
                    elif line.startswith("$scope"):
                        scope.append(line.split()[2])
                    elif line.startswith("$upscope"):
                        scope.pop()
                    elif line.startswith("$var"):
                        p = line.split()
                        width, ident, name = int(p[2]), p[3], p[4]
                        full = ".".join(scope + [name])
                        idmap.setdefault(ident, []).append(full)
                        v.widths[full] = width
                        v.changes.setdefault(full, [])
                    elif line.startswith("$enddefinitions"):
                        in_defs = False
                    continue
                if line[0] == "#":
                    tick = int(line[1:])
                elif line[0] in "01xXzZ":
                    for n in idmap.get(line[1:], []):
                        v.changes[n].append((tick, line[0].lower()))
                elif line[0] in "bB":
                    val, _, ident = line[1:].partition(" ")
                    for n in idmap.get(ident.strip(), []):
                        v.changes[n].append((tick, val.lower()))
                # $dumpvars etc. markers are ignored
        return v

    def to_ticks(self, t_ns: float) -> int:
        return int(round(t_ns * 1000 / self.ps_per_tick))

    def value_before(self, name: str, tick: int) -> Optional[str]:
        """Value held strictly before ``tick`` (i.e. what a flop samples at that edge)."""
        ch = self.changes.get(name)
        if not ch:
            return None
        i = bisect_left(ch, (tick, ""))
        return ch[i - 1][1] if i > 0 else None


def _fmt(val: Optional[str], width: int) -> str:
    if val is None:
        return "-"
    if width == 1:
        return val
    if set(val) <= {"0", "1"}:
        return f"{int(val, 2):x}"
    return val


def excerpt(vcd: VCD, fail_time_ns: float, clk_period_ns: int, tb_top: str,
            cycles_before: int = 8, cycles_after: int = 1, max_signals: int = 24,
            include: Optional[list[str]] = None) -> str:
    """Pre-edge sampled signal table around the failing clock edge (hex, one row per cycle)."""
    names = [n for n in vcd.changes if n.startswith(tb_top + ".") and "clk" not in n.split(".")[-1]]
    if include:
        names = [n for n in names if any(fnmatch.fnmatch(n, p) for p in include)]
    # prefer shallow signals (tb level and dut level), drop the checker's internals
    names = sorted((n for n in names if n.count(".") <= 2 and ".chk." not in n), key=lambda n: (n.count("."), n))
    seen, cols = set(), []
    for n in names:
        short = n.split(".")[-1]
        if short in seen:
            continue
        seen.add(short)
        cols.append(n)
    cols = cols[:max_signals]
    if not cols:
        return "(no signals found in waveform)"
    header = ["cycle", "t_ns"] + [c.split(".")[-1] for c in cols]
    rows = [header]
    for k in range(-cycles_before, cycles_after + 1):
        t_ns = fail_time_ns + k * clk_period_ns
        if t_ns < 0:
            continue
        tick = vcd.to_ticks(t_ns)
        row = [("FAIL" if k == 0 else f"{k:+d}"), str(int(t_ns))]
        row += [_fmt(vcd.value_before(c, tick), vcd.widths.get(c, 1)) for c in cols]
        rows.append(row)
    widths = [max(len(r[i]) for r in rows) for i in range(len(header))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]
    return ("Signals sampled just BEFORE each rising edge (what flops/assertions see). Values in hex.\n"
            + "\n".join(lines))

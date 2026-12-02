"""A stand-in Simulator for unit tests: 'passes' iff the RTL equals the golden RTL, otherwise emits the same
marker lines the real testbenches print (so the real log parser, VCD reader and pipeline are exercised)."""
from __future__ import annotations

from pathlib import Path

from chipguard.bench import normalize
from chipguard.models import BuildResult, DesignSpec, LintResult, SimResult
from chipguard.tools.log_parser import parse_sim_log
from chipguard.tools.sim import Simulator

VCD = """$timescale 1ps $end
$scope module {tb} $end
$var wire 1 ! clk $end
$var wire 1 " full $end
$var wire 5 # count [4:0] $end
$scope module dut $end
$var wire 5 $ count_i [4:0] $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
0!
0"
b00000 #
b00000 $
#5000
1!
#10000
0!
b00001 #
b00001 $
#15000
1!
1"
"""


class FakeSim(Simulator):
    name = "fake"

    def __init__(self, design: DesignSpec) -> None:
        self.golden = {r: normalize((design.root / r).read_text()) for r in design.rtl}
        self.design = design
        self.builds = 0

    def lint(self, design, rtl_files, workdir):
        return LintResult(True, [], [])

    def build(self, design, rtl_files, workdir):
        self.builds += 1
        texts = {Path(p).name: normalize(Path(p).read_text()) for p in rtl_files}
        same = all(texts[Path(r).name] == self.golden[r] for r in design.rtl)
        b = BuildResult(True, "", Path("fake"), [], workdir)
        b.log = "OK" if same else "BAD"
        return b

    def run(self, build, design, seed, workdir):
        sdir = Path(workdir) / f"seed{seed}"
        sdir.mkdir(parents=True, exist_ok=True)
        if build.log == "OK":
            out = f"[TB_PASS] seed={seed} fake\n"
        else:
            out = ("[SVA_FAIL] name=a_fake_check t=15 scope=tb.chk msg=full=1 occupancy=3\n"
                   "[TB_FAIL] kind=data_mismatch t=95 msg=read 0x1 expected 0x2\n"
                   f"[TB_DONE] seed={seed}\n")
        (sdir / "wave.vcd").write_text(VCD.format(tb=design.tb_top))
        fails, saw = parse_sim_log(out)
        return SimResult(seed, True, saw and not fails, fails, out, sdir / "wave.vcd", 0.0)

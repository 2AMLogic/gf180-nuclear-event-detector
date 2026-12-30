"""Generate the 10 nF reset-margin bench (issue #118): python3 sim/tb_flag_reset/generate.py.

The row 4 fixture (``sim/tb_flag``) plus two measuring aids:

- *Drive-cut switch.* Open (1e15 ohm) until a chosen instant, then clamps the
  detector's RCMP to ground. Cutting at successive offsets from the latch
  crossover (Q = QB) finds the latch's switching requirement: the earliest cut
  from which every later cut still releases.
- *Breakpoint source.* An isolated pulse source whose edges force the solver to
  take short steps around reset without touching any detector node.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sim import bench_common as bc  # noqa: E402
from sim.tb_flag import generate as flag  # noqa: E402

HERE = Path(__file__).resolve().parent
BENCH = "tb_flag_reset"
TOTAL_PF = 10000
STOP = 20e-3
# Drive cut relative to the detector's latch crossover, seconds.
CUTS = (-1e-6, -100e-9, -20e-9, -5e-9, 0.0, 5e-9)
# (name, breakpoint spacing in seconds, reltol): runs resolved around reset.
FINE = (("f2", 2e-9, "1e-4"), ("f05", 0.5e-9, "1e-4"), ("g2", 2e-9, "1e-3"))
# The row 4 grid's own settings (ngspice default reltol) at its two steps.
GRID = (("g5u", "5u"), ("g1u", "1u"))
BEFORE, AFTER = 0.5e-6, 6e-6  # resolved window around the crossover
OFFSETS = (-1e-6, -200e-9, -50e-9, -10e-9, -2e-9, 0, 0.5e-9, 1e-9, 2e-9, 5e-9, 20e-9,
           50e-9, 100e-9, 150e-9, 200e-9, 300e-9, 500e-9, 1e-6, 5e-6)
SIGNALS = (("rcmp", "v(xdut.rcmp)"), ("q", "v(xdut.q)"), ("qb", "v(xdut.qb)"),
           ("cset", "v(pin_c)"), ("flag", "v(flag)"))
STABILITY = 0.2  # allowed relative change between the 2 ns and 0.5 ns runs


def fragment(detector=None):
    detector = bc.detector_text() if detector is None else detector
    return "\n".join([
        flag.fragment(detector).rstrip("\n"),
        "* ---- issue #118: breakpoint source and RCMP drive-cut switch ----",
        # Idle period of 2 s: ngspice forces short steps for a short period even before TD.
        "vbp bp 0 PULSE(0 1 1 1n 1n 1n 2)", "rbp bp 0 1k",
        "vcut cut 0 PULSE(0 1 1 0.1n 0.1n 1 2)",
        "scut xdut.rcmp 0 cut 0 swcut",
        ".model swcut sw vt=0.5 vh=0 ron=10 roff=1e15",
    ]) + "\n"


def dump(tag, anchor):
    """Print the five signals at fixed offsets from ``anchor`` into the log."""
    lines = []
    for index, offset in enumerate(OFFSETS):
        lines.append(f"let tp = {anchor} + ({offset:.10g})")
        lines.append(f"echo WAVE {tag} offset_s={offset:g}")
        for name, expr in SIGNALS:
            lines.append(f"meas tran w_{name}_{index} find {expr} at=$&tp")
    return lines


def fine_run(tag, spacing, reltol):
    quarter = f"{spacing / 4:.6g}"
    return [
        f"option reltol={reltol}",
        f"let bp_start = const.tx0 - {BEFORE:g}",
        f"let t_stop = const.tx0 + {AFTER:g}",
        f"alter @vbp[pulse] = [ 0 1 $&bp_start {quarter} {quarter} {quarter} {spacing:.6g} ]",
        "tran 5u $&t_stop 0 5u",
        "let d = v(xdut.qb) - v(xdut.q)",
        "meas tran tx when d=0 rise=1 td=1m",
        "let count = length(time)",
        "let sample = vector(count)",
        "let ix = vecmin(sample + count*((time lt tx) or (d lt 0)))",
        "let vx = v(xdut.rcmp)[ix]",
        # Drive ends when RCMP falls below half its level at the crossover.
        "let ioff = vecmin(sample + count*((time le tx) or (v(xdut.rcmp) gt 0.5*vx)))",
        "let drive_ns = 1e9*(time[ioff] - tx)",
        "let iset = vecmin(sample + count*((time lt tx) or (v(xdut.q) gt 0.1*v(vdd))"
        " or (v(xdut.qb) lt 0.9*v(vdd))))",
        "let settle_ns = 1e9*(time[iset] - tx)",
        "let after = time ge time[ioff]",
        "let q_after = vecmax(after*v(xdut.q)/v(vdd))",
        "let qb_after = vecmin((1-after) + after*v(xdut.qb)/v(vdd))",
        "let last = count - 1",
        "let flag_end = v(flag)[last]/v(vdd)[last]",
        f"let const.tx_{tag} = tx",
        f"let const.vx_{tag} = vx/v(vdd)[ix]",
        f"let const.drive_{tag} = drive_ns",
        f"let const.settle_{tag} = settle_ns",
        f"let const.q_after_{tag} = q_after",
        f"let const.qb_after_{tag} = qb_after",
        f"let const.flag_end_{tag} = flag_end",
        *dump(tag, f"const.tx_{tag}"),
    ]


def analyses():
    # The row 4 bench's own preamble (operating point, pin estimates, receiver
    # load, release of the DC holds). The initial solution of the transients
    # does not converge in reasonable time without it.
    lines = ["set csnumprec=15", *flag.analyses(runs=())]
    lines += [
        f"alter cext = {flag.external_pf(TOTAL_PF):.10g}p",
        "save v(flag) v(vdd) v(pin_c) v(xdut.trig) v(xdut.q) v(xdut.qb) v(xdut.rcmp)",
    ]
    for tag, step in GRID:  # as the row 4 grid ran them, reltol 1e-3
        lines += [
            "option reltol=1e-3",
            f"tran {step} {STOP:g} 0 {step}",
            "meas tran flag19 find v(flag) at=19m",
            "meas tran q19 find v(xdut.q) at=19m",
            "meas tran qb19 find v(xdut.qb) at=19m",
            "meas tran vdd19 find v(vdd) at=19m",
            f"let const.flag19_{tag} = flag19/vdd19",
            f"let const.q19_{tag} = q19/vdd19",
            f"let const.qb19_{tag} = qb19/vdd19",
            "meas tran trc when v(xdut.rcmp)=1 rise=1 td=1m",
            f"let const.trc_{tag} = trc",
            *dump(tag, f"const.trc_{tag}"),
        ]
    lines += [
        "option reltol=1e-4",
        f"tran 5u {STOP:g} 0 5u",
        "let d = v(xdut.qb) - v(xdut.q)",
        "meas tran tx when d=0 rise=1 td=1m",
        "let const.tx0 = tx",
    ]
    for run in FINE:
        lines += fine_run(*run)
    # Switching requirement: cut the drive at each offset from the 2 ns run's
    # crossover, with that run's own breakpoints and tolerance.
    for k, cut in enumerate(CUTS):
        lines += [
            "option reltol=1e-4",
            f"let bp_start = const.tx0 - {BEFORE:g}",
            f"let t_stop = const.tx0 + {AFTER:g}",
            "alter @vbp[pulse] = [ 0 1 $&bp_start 0.5n 0.5n 0.5n 2n ]",
            f"let tc = const.tx_f2 + ({cut:.10g})",
            "alter @vcut[pulse] = [ 0 1 $&tc 0.1n 0.1n 1 2 ]",
            "tran 5u $&t_stop 0 5u",
            "let last = length(time) - 1",
            f"let const.rep{k} = (v(xdut.q)[last] lt 0.1*v(vdd)[last])"
            " and (v(xdut.qb)[last] gt 0.9*v(vdd)[last])",
        ]
    # Requirement: earliest cut from which every later cut also releases.
    lines.append("let const.req_ns = 1e9")
    lines.append("let const.all_after = 1")
    for k, cut in reversed(list(enumerate(CUTS))):
        lines += [f"let const.all_after = const.all_after*const.rep{k}",
                  "if const.all_after gt 0", f"  let const.req_ns = {cut * 1e9:.10g}", "end"]
    lines += [
        "let const.margin_ns = const.drive_f2 - const.req_ns",
        "let const.margin_fine_ns = const.drive_f05 - const.req_ns",
        "let const.slack_ns = const.drive_f2 - const.settle_f2",
        "let const.drive_change = abs(const.drive_f05 - const.drive_f2)/const.drive_f2",
    ]
    return lines


def manifest():
    names = ["req_ns", "margin_ns", "margin_fine_ns", "slack_ns", "drive_change"]
    names += [f"rep{k}" for k in range(len(CUTS))]
    for tag, _ in GRID:
        names += [f"{n}_{tag}" for n in ("flag19", "q19", "qb19", "trc")]
    for tag, _, _ in FINE:
        names += [f"{n}_{tag}" for n in
                  ("tx", "vx", "drive", "settle", "q_after", "qb_after", "flag_end")]
    checks = {
        "rep0": {"max": 0},  # cut 1 us early: the check must see a failed reset
        "margin_ns": {"min_exclusive": 0}, "margin_fine_ns": {"min_exclusive": 0},
        "slack_ns": {"min_exclusive": 0}, "drive_change": {"max": STABILITY},
    }
    for tag, _, _ in FINE:
        checks[f"q_after_{tag}"] = {"max": 0.1}
        checks[f"qb_after_{tag}"] = {"min": 0.9}
        checks[f"flag_end_{tag}"] = {"min": 0.7}
    return {
        "name": BENCH, "description": "Latch reset drive against switching requirement, 10 nF.",
        "claim": "At 10 nF the timer's reset drive outlasts the latch's switching and settling "
                 "needs, with the reset resolved by 2 ns and 0.5 ns breakpoints (issue #118).",
        "netlist": f"{BENCH}.spice", "netlist_provenance": "schematic (embedded derived detector)",
        "nominal_supply_v": 5, "supply_tolerance": 0.1, "temperatures_c": [-40, 27, 125],
        "corners": ["mos"], "options": ["method=gear"], "analyses": analyses(),
        "measure": {n: f"const.{n}" for n in names}, "checks": checks,
        "evidence": {"notes": [
            "Crossover is Q = QB after 1 ms. Reset drive is the time from crossover until RCMP "
            "falls below half its crossover level. Settled is Q <= 0.1 VDD and QB >= 0.9 VDD.",
            "Switching requirement is the earliest instant, relative to the crossover, at which "
            "clamping RCMP to ground still leaves the latch released, with every later cut also "
            "releasing. It is an upper bound on the listed cut ladder (rep0..rep5). A negative "
            "value means drive can be removed before the crossover. rep0 cuts 1 us early and "
            "must not release.",
            "Runs g5u and g1u repeat the row 4 grid's reltol 1e-3 settings on this circuit. The "
            "cut switch and breakpoint source may change the solver's step sequence, so which points "
            "stick can differ from the row 4 grid; they are not graded here.",
            "Waveforms of RCMP, Q, QB, CSET and FLAG through reset are the w_* lines of each log.",
        ]},
    }


def files(detector=None):
    return {
        HERE / "testbench" / f"{BENCH}.spice": fragment(detector),
        HERE / "testbench" / "tb.json": json.dumps(manifest(), indent=2) + "\n",
    }


if __name__ == "__main__":
    raise SystemExit(bc.run_generator(BENCH, files()))

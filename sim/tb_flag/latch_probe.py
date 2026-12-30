"""Reproduce the unreleased-flag points of the #105 grids: python3 -m sim.tb_flag.latch_probe.

One ngspice process per retained deck (two circuits at two PVT points). Each
reruns the 10 nF transient at a few chosen maximum steps, once with the grid's
solver options and once with reltol tightened to 1e-4, and reports the latch
and FLAG voltages late in the run.
"""

import platform
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from sim.harness import runner, toolchain
from sim.harness.pdk import find_pdk

HERE = Path(__file__).resolve().parent
BASELINE, TRIMMED = "20261229-195907-9794d00", "20261229-195907-f11758b"
# (grid record, PVT point, maximum steps at which the 10 nF transient is rerun)
CASES = (
    (BASELINE, "ff_-40c_4.50v", ("5u", "5.467u", "5.801u")),
    (TRIMMED, "ff_-40c_4.50v", ("5u",)),
    (BASELINE, "ff_125c_5.00v", ("1u", "1.074u")),
    (TRIMMED, "ff_125c_5.00v", ("1u", "1.074u")),
)
RELTOL = ("1e-3", "1e-4")  # ngspice default (the grid), then tightened


def deck_for(record, point, steps, pdk):
    """The retained grid deck up to its first 10 nF transient, plus the reruns."""
    text = (HERE / "corners" / record / f"{point}.spice").read_text()
    text = text.replace("$PDK_ROOT", str(pdk.path.parent))
    head, found, _ = text.partition("  tran 5u 0.02 0 5u\n")
    if not found:
        raise SystemExit(f"{record}/{point}: no 10 nF transient in the retained deck")
    head = head.replace("save v(flag) ", "save v(flag) v(xdut.qb) ")
    body = []
    for reltol in RELTOL:
        body.append(f"  option reltol={reltol}")
        for step in steps:
            body += [
                f"  tran {step} 0.02 0 {step}",
                f"  echo CASE {step} {reltol}",
                "  meas tran q find v(xdut.q) at=19m",
                "  meas tran qb find v(xdut.qb) at=19m",
                "  meas tran flag find v(flag) at=19m",
            ]
    return head + "\n".join(body + ["quit", ".endc", ".end", ""])


def run(record, point, steps, pdk):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "frozen").mkdir()
        for source in (HERE / "corners" / record / "frozen").iterdir():
            shutil.copyfile(source, work / "frozen" / source.name)
        (work / "probe.spice").write_text(deck_for(record, point, steps, pdk))
        done = subprocess.run(["ngspice", "-b", "probe.spice"], cwd=work,
                              capture_output=True, text=True, timeout=600)
    rows = []
    for line in done.stdout.splitlines():
        if line.startswith("CASE "):
            rows.append(line.split()[1:])
        elif rows and (m := re.match(r"(q|qb|flag)\s*=\s*(\S+)", line)):
            rows[-1].append(float(m[2]))
    if len(rows) != len(steps) * len(RELTOL) or any(len(row) != 5 for row in rows):
        raise SystemExit(f"{record}/{point}: incomplete probe\n{done.stdout[-2000:]}{done.stderr[-2000:]}")
    return rows


def main():
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        raise SystemExit(toolchain.format_drifts(drifts))
    print("# Flag latch left at its balance point in the 10 nF transient\n")
    print(f"- PDK `{pdk.variant}`, `{pdk.version}`")
    print(f"- Engine `{engine}`")
    print(f"- Baseline decks: grid record `{BASELINE}`; trimmed decks: `{TRIMMED}`")
    print("- Voltages are read at 19 ms. The programmed pulse ends before 13 ms.\n")
    print("| Circuit | PVT point | Max step | reltol | Q (V) | QB (V) | FLAG (V) | Released |")
    print("|---|---|---|---|---:|---:|---:|---|")
    for record, point, steps in CASES:
        label = "baseline" if record == BASELINE else "trimmed"
        for step, reltol, q, qb, flag in run(record, point, steps, pdk):
            vdd = float(point.rsplit("_", 1)[1].rstrip("v"))
            print(f"| {label} | `{point}` | {step} | {reltol} | {q:.5f} | {qb:.5f} | {flag:.5f} | "
                  f"{'yes' if flag >= 0.7 * vdd else 'NO'} |")


if __name__ == "__main__":
    main()

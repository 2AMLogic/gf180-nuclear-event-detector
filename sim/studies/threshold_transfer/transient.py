#!/usr/bin/env python3
"""Single-point transient comparisons for the #94 change (a study, not a row verdict).

``response``: a current step (1 ns edge) at a multiple of each netlist's own DC
rising trip, timed to TRIG and to FLAG crossing 0.3 VDD. ``powerup``: VDD ramps
from 0 V with no photocurrent; FLAG / VDD is read at twice the ramp time.
Run from the repository root with one or more detector netlists::

    python3 sim/studies/threshold_transfer/transient.py OLD.spice NEW.spice
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from sim.harness.corners import CORNERS  # noqa: E402
from sim.harness.pdk import find_pdk  # noqa: E402
from sim.probes.threshold_transfer import sweep  # noqa: E402

RESPONSE_POINTS = (("tt", 27, 5.0), ("ss", 125, 4.5), ("ss", -40, 4.5), ("fs", 125, 5.5))
RAMP_POINTS = (("tt", 27, 5.0), ("ss", -40, 4.5), ("ff", 125, 5.5), ("fs", 125, 5.5),
               ("sf", -40, 4.5))
SETTINGS = (100e3, 1e3)
OVERDRIVES = (1.25, 1.5, 3.0)


def run(netlist: str, point: tuple, r_set: float, supply: str, iph: str, control: str,
        extra: str = "") -> str:
    process, temp, _ = point
    spice = find_pdk().path / "libs.tech" / "ngspice"
    libs = "\n".join(f".lib {spice / 'sm141064.ngspice'} {s}" for s in CORNERS[process].sections)
    deck = f"""threshold transfer transient
.include {spice / 'design.ngspice'}
{libs}
.temp {temp}
{netlist}
Vdd vdd 0 {supply}
Rset rset 0 {r_set}
Vtest test 0 0
Ct cset 0 100p
Rpu vdd flag 10k
Cl flag 0 10p
XDUT vdd 0 sense rset test cset flag gf180_nuclear_event_detector
Iph sense 0 {iph}
{extra}
.control
set num_threads=1
{control}
.endc
.end
"""
    with tempfile.TemporaryDirectory() as work:
        Path(work, "deck.spice").write_text(deck)
        return subprocess.run(["ngspice", "-b", "deck.spice"], cwd=work, capture_output=True,
                              text=True, env=dict(os.environ, OMP_NUM_THREADS="1")).stdout


def measured(out: str, name: str):
    match = re.search(rf"^{name}\s*=\s*(\S+)", out, re.M)
    return float(match.group(1)) if match else None


def response(netlist: str, point: tuple, r_set: float) -> str:
    vdd = point[2]
    trip = sweep(netlist, *point, r_set)["up"]["iph"]
    cells = [f"{trip * r_set:.3f}"]
    for k in OVERDRIVES:
        out = run(netlist, point, r_set, str(vdd),
                  f"PWL(0 0 5u 0 5.001u {k * trip} 25u {k * trip})",
                  "tran 2n 9u 0 2n\n"
                  f"meas tran t1 when v(xdut.trig)={vdd / 2} rise=1 td=5u\n"
                  f"meas tran t2 when v(flag)={0.3 * vdd} fall=1 td=5u",
                  ".ic v(xdut.q)=0")
        times = [measured(out, n) for n in ("t1", "t2")]
        cells.append(" / ".join("none" if t is None else f"{(t - 5e-6) * 1e9:.0f}"
                                for t in times))
    return " | ".join(cells)


def powerup(netlist: str, point: tuple, r_set: float, ramp: float) -> str:
    vdd = point[2]
    out = run(netlist, point, r_set, f"PWL(0 0 {ramp} {vdd})", "0",
              f"tran {ramp / 200} {2 * ramp} uic\nmeas tran f find v(flag) at={1.998 * ramp}")
    value = measured(out, "f")
    return "none" if value is None else f"{value / vdd:.3f}"


def main(paths: list[str]) -> int:
    nets = [Path(p).read_text() for p in paths]
    tags = [hashlib.sha256(n.encode()).hexdigest()[:8] for n in nets]
    print("### Response: I_rise/I_set, then TRIG / FLAG delay in ns at each overdrive\n")
    print("| Setting | Point | Netlist | trip | " + " | ".join(f"x{k:g}" for k in OVERDRIVES) + " |")
    print("|---" * (4 + len(OVERDRIVES)) + "|")
    for r_set in SETTINGS:
        for point in RESPONSE_POINTS:
            for tag, net in zip(tags, nets):
                print(f"| {1e6 / r_set:g} uA | {point[0]} {point[1]} C {point[2]} V | {tag} | "
                      f"{response(net, point, r_set)} |", flush=True)
    print("\n### Power-up: FLAG / VDD after a 1 ms and a 100 ms ramp\n")
    print("| Setting | Point | Netlist | 1 ms | 100 ms |\n|---|---|---|---|---|")
    for r_set in SETTINGS:
        for point in RAMP_POINTS:
            for tag, net in zip(tags, nets):
                print(f"| {1e6 / r_set:g} uA | {point[0]} {point[1]} C {point[2]} V | {tag} | "
                      f"{powerup(net, point, r_set, 1e-3)} | {powerup(net, point, r_set, 0.1)} |",
                      flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

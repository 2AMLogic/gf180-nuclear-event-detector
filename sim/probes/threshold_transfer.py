#!/usr/bin/env python3
"""Where the row 2 current-transfer and hysteresis shortfalls come from (issue #94).

Single-point DC sweeps (one ngspice run each, not a grid). A 0 V ammeter is put
in series with the drain of each mirror device, and every current is read next
to the rising and the falling trip. Run from the repository root::

    python3 sim/probes/threshold_transfer.py [detector.spice]

The default netlist is ``design/gf180_nuclear_event_detector.spice``. The one
before the #94 change is ``git show f9f34c0:design/gf180_nuclear_event_detector.spice``.

With I_R = V_R / R_set, and at the trip I(MNOUT) = I(MPOUT) - I(MHSW)::

    f  = I(MPIN) / (Iph + I(MIB))     input branch
    pm = 5 I(MPSEN) / I(MPIN)         PMOS sense mirror, ideal 1
    nm = I(MNOUT) / I(MNIN)           NMOS mirror, ideal 1
    b  = 5 I(MIBC) / I(MIB)           bias cancel, ideal 1
    r  = 5 I(MPOUT) / I_R             reference copy, ideal 1
    h  = 5 I(MHSW) / I_R              hysteresis current, design 0.35 before #94

    M_global = r / (nm pm f) - (I(MIB) / I_R) (1 - b / (pm f))

"gain from x" is the change in M_global when that one term is set to 1.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sim.harness.corners import CORNERS  # noqa: E402
from sim.harness.pdk import find_pdk  # noqa: E402

METERED = ("MPIN", "MPSEN", "MIB", "MIBC", "MNIN", "MNOUT", "MPOUT", "MHSW")
#: tt nominal and the binding points of record 20261229-004958-243a650.
POINTS = (("tt", 27, 5.0), ("fs", 125, 5.5), ("ss", 125, 5.5))
SETTINGS = (100e3, 1e3)


def metered(netlist: str) -> str:
    """The netlist with ``V<name>`` in series with each metered drain."""
    out, pending = [], []
    for line in netlist.splitlines():
        words = line.split()
        if not line.startswith("+"):
            out += pending
            pending = []
        if words and words[0].startswith("X") and words[0][1:] in METERED:
            name, drain = words[0][1:], words[1]
            words[1] = f"d_{name}"
            out.append(" ".join(words))
            pending = [f"V{name} {drain} d_{name} 0"]
            continue
        out.append(line)
    return "\n".join(out + pending)


def sweep(netlist: str, process: str, temp: float, vdd: float, r_set: float) -> dict:
    """``{"up"|"dn": readings}`` next to the TRIG edge of each sweep."""
    pdk = find_pdk()
    spice = pdk.path / "libs.tech" / "ngspice"
    i_set = 1.0 / r_set
    libs = "\n".join(f".lib {spice / 'sm141064.ngspice'} {s}" for s in CORNERS[process].sections)
    currents = [f"i(v.xdut.v{n.lower()})" for n in METERED]
    probes = " ".join(["v(xdut.trig)", "v(rset)", *currents])
    deck = f"""threshold transfer probe
.include {spice / 'design.ngspice'}
{libs}
.temp {temp}
{metered(netlist)}
Vdd vdd 0 {vdd}
Rset rset 0 {r_set}
Vtest test 0 0
Ct cset 0 100p
Rpu vdd flag 10k
Cl flag 0 10p
XDUT vdd 0 sense rset test cset flag gf180_nuclear_event_detector
Iph sense 0 0
.control
set num_threads=1
save v(xdut.trig) v(rset) {' '.join(currents)}
dc Iph {0.3 * i_set} {1.3 * i_set} {0.0005 * i_set}
wrdata up.dat {probes}
dc Iph {1.3 * i_set} {0.3 * i_set} {-0.0005 * i_set}
wrdata dn.dat {probes}
.endc
.end
"""
    names = ("trig", "rset", *METERED)
    result = {}
    with tempfile.TemporaryDirectory() as work:
        Path(work, "deck.spice").write_text(deck)
        run = subprocess.run(["ngspice", "-b", "deck.spice"], cwd=work, capture_output=True,
                             text=True, env=dict(os.environ, OMP_NUM_THREADS="1"))
        for tag in ("up", "dn"):
            path = Path(work, f"{tag}.dat")
            if not path.is_file():
                raise RuntimeError(run.stdout[-2000:] + run.stderr[-2000:])
            rows = [[float(x) for x in line.split()] for line in path.read_text().splitlines()]
            for a, b in zip(rows, rows[1:]):
                if (a[1] - vdd / 2) * (b[1] - vdd / 2) < 0:
                    frac = (vdd / 2 - a[1]) / (b[1] - a[1])
                    reading = {n: abs(a[2 * i + 1]) for i, n in enumerate(names)}
                    reading["iph"] = a[0] + frac * (b[0] - a[0])
                    result[tag] = reading
                    break
            else:
                raise RuntimeError(f"no TRIG edge on the {tag} sweep")
    return result


def factors(x: dict, r_set: float) -> dict:
    i_r = x["rset"] / r_set
    return {"f": x["MPIN"] / (x["iph"] + x["MIB"]), "pm": 5 * x["MPSEN"] / x["MPIN"],
            "nm": x["MNOUT"] / x["MNIN"], "b": 5 * x["MIBC"] / x["MIB"],
            "r": 5 * x["MPOUT"] / i_r, "h": 5 * x["MHSW"] / i_r, "ib": x["MIB"] / i_r}


def m_global(k: dict) -> float:
    return k["r"] / (k["nm"] * k["pm"] * k["f"]) - k["ib"] * (1 - k["b"] / (k["pm"] * k["f"]))


def main(argv: list[str]) -> int:
    path = Path(argv[0]) if argv else ROOT / "design" / "gf180_nuclear_event_detector.spice"
    netlist = path.read_text()
    print(f"netlist SHA-256 {hashlib.sha256(netlist.encode()).hexdigest()}\n")
    print("| Setting | Point | M_global | from terms | pm | nm | b | r | "
          "gain from pm=1 | nm=1 | b=1 | r=1 | hyst/I_set | h | V_R | hyst at pm=nm=1 |")
    print("|---" * 16 + "|")
    for r_set in SETTINGS:
        for point in POINTS:
            s = sweep(netlist, *point, r_set)
            up, dn = factors(s["up"], r_set), factors(s["dn"], r_set)
            base = m_global(up)
            gain = [m_global(dict(up, **{key: 1.0})) - base for key in ("pm", "nm", "b", "r")]
            hyst = (s["up"]["iph"] - s["dn"]["iph"]) * r_set
            ideal_dn = dict(dn, pm=1.0, nm=1.0, r=dn["r"] - dn["h"])
            ideal = (m_global(dict(up, pm=1.0, nm=1.0)) * s["up"]["rset"]
                     - m_global(ideal_dn) * s["dn"]["rset"])
            print(f"| {1.0 / r_set * 1e6:g} uA | {point[0]} {point[1]} C {point[2]} V | "
                  f"{s['up']['iph'] / (s['up']['rset'] / r_set):.4f} | {base:.4f} | "
                  f"{up['pm']:.4f} | {up['nm']:.4f} | {up['b']:.4f} | {up['r']:.4f} | "
                  + " | ".join(f"{g:+.4f}" for g in gain)
                  + f" | {hyst:.4f} | {dn['h']:.4f} | {s['dn']['rset']:.4f} | {ideal:.4f} |")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

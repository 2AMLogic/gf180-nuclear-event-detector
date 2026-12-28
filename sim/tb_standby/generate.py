"""Generate ``sim/tb_standby/`` -- the standby-current bench (records 0007, 0008).

    python3 sim/tb_standby/generate.py            rewrite tb.json and the fragment
    python3 sim/tb_standby/generate.py --stdout   print both
    python3 sim/tb_standby/generate.py --check    exit 0 if current, 1 if stale

The bench embeds the derived detector subcircuit (sim/bench_common.py) once
per programmed setting. Every PVT deck checks the inactive state of those
instances side by side after a transient settling window. Record 0008 defines
inactive as zero photocurrent, TEST at zero and FLAG released, with the one-shot latch started from its reset
state (``.ic``) the way a power-up leaves it. The record 0004 output fixture
hangs on FLAG.

Electrical terms only (spec/decisions/0010-claims.md).
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bench_common as bc  # noqa: E402

BENCH = "tb_standby"
HERE = Path(__file__).resolve().parent

#: Target-spec row 7 / record 0008: the budget at the minimum setting, and
#: the active threshold range (record 0002) the setting sweep covers.
BUDGET_UA = 500.0
ISET_MIN_UA = 10.0
R_MAX_OHMS = 1e5      # 100 kOhm sets 10 uA
R_MIN_OHMS = 1e3      # 1 kOhm sets 1 mA

# The original 17-point sweep found its minimum at 1 kOhm on every PVT
# point and a >1 mV SENSE shift between 56.2k and 42.2k on 18 points.
# Bisect each of those intervals twice in log(R), retaining every old sample.
COARSE_INTERVALS = 16
REFINE_INTERVALS = {2, 15}

#: Record 0004's output fixture: the pull-up on the supply side of the
#: ammeter, so the measured supply current is the block's own.
PULLUP_OHMS = "10k"
FLAG_LOAD = "10p"

#: V_IH of record 0004: a released FLAG sits at or above 0.7 VDD.
VIH_RATIO = 0.7


def _fmt_res(ohms: float) -> str:
    """``100k``, ``56.2k``, ``1k``: three significant digits, SPICE suffix."""
    if ohms >= 1000.0:
        return f"{float(f'{ohms / 1000.0:.3g}'):.10g}" + "k"
    return f"{float(f'{ohms:.3g}'):.10g}"


def setting_table() -> list[tuple[str, float, float]]:
    """``[(R_set text, R_set in ohms, nominal I_set in uA)]``, 100 kOhm first.

    The resistor is the nominal external value and the setting is the
    nominal 1.0 V reference across it (record 0002), so I_set follows the
    resistor value the netlist actually instantiates.
    """
    out = []
    decades = math.log10(R_MAX_OHMS / R_MIN_OHMS)
    positions = [float(k) for k in range(COARSE_INTERVALS + 1)]
    for k in REFINE_INTERVALS:
        positions.extend(k + step / 4 for step in (1, 2, 3))
    for k in sorted(positions):
        text = _fmt_res(R_MAX_OHMS / 10 ** (k * decades / COARSE_INTERVALS))
        rounded = float(text.rstrip("k")) * (1000.0 if text.endswith("k") else 1.0)
        out.append((text, rounded, 1.0 / rounded * 1e6))
    return out


def _tag(iset: float) -> str:
    """Measurement-name tag of a setting: its nominal current in uA."""
    return f"i{iset:.0f}"


def measures() -> dict[str, str]:
    """Read final samples and retain excursions over the settling window."""
    out: dict[str, str] = {}
    for i, (_text, _ohms, iset) in enumerate(setting_table()):
        t = _tag(iset)
        out[f"ivdd_{t}"] = f"ivddend{i}*1e6"
        out[f"ileak_{t}"] = f"-leakend{i}*1e6"
        out[f"vsense_{t}"] = f"senseend{i}"
        out[f"vrset_{t}"] = f"rsetend{i}"
        out[f"vsenser_{t}"] = f"senseend{i}/vddend{i}"
        out[f"vflagr_{t}"] = f"flaglow{i}/vddend{i}"
        out[f"ipp_ua_{t}"] = f"ipp{i}*1e6"
        out[f"vpp_mv_{t}"] = f"vspan{i}*1e3"
        out[f"settled_{t}"] = f"settled{i}"
        out[f"margin_{t}"] = f"margin{i}"
        out[f"budgetmiss_{t}"] = (
            f"(settled{i} gt 0) and (flaglow{i} ge {VIH_RATIO}*vddend{i}) "
            f"and (margin{i} lt 0)"
        )
    return out


# Start the DC solve at the low rail. Continue to the requested rail over
# 200 us so the feedback loops track it before the settling window.
START_RAIL = 4.5
T_RAMP_END = "201u"
T_STOP = "500u"
WINDOW_START = "450u"


def analyses() -> list[str]:
    """Start the transient from its DC solution with the latch initialized low.

    CSET has only a capacitor to ground. The circuit establishes its own
    inactive bias. Test peak-to-peak variation over the final 50 us, which
    catches both continued relaxation and oscillation.
    """
    lines = []
    table = setting_table()
    for i in range(len(table)):
        lines.append(
            f"save i(vv{i}) v(vdd{i}) v(sense{i}) v(rset{i}) v(flag{i}) "
            f"v(x{i}.vref) v(cset{i}) @d.x{i}.dsense[id] @d.x{i}.dsense[capcur]"
        )
    lines.append(f"tran 0.5u {T_STOP}")
    window = f"from={WINDOW_START} to={T_STOP}"
    for i, (_text, _ohms, iset) in enumerate(table):
        lines.append(f"let leak{i} = @d.x{i}.dsense[id] - @d.x{i}.dsense[capcur]")
        for name, vector in (("ivdd", f"i(vv{i})"), ("sense", f"v(sense{i})"),
                             ("rset", f"v(rset{i})"), ("vdd", f"v(vdd{i})"),
                             ("leak", f"leak{i}")):
            lines.append(f"let {name}end{i} = {vector}[length({vector})-1]")
        lines.append(f"meas tran ipp{i} pp i(vv{i}) {window}")
        spans = []
        for node in (f"sense{i}", f"rset{i}", f"x{i}.vref", f"cset{i}", f"flag{i}"):
            span = "span" + node.replace(".", "")
            lines.append(f"meas tran {span} pp v({node}) {window}")
            spans.append(span)
        lines.append(f"let vspan{i} = {spans[0]}")
        for span in spans[1:]:
            lines.append(f"let vspan{i} = (vspan{i} gt {span}) ? vspan{i} : {span}")
        lines.extend([
            f"let settled{i} = (ipp{i} le 0.5u) and (vspan{i} le 1m)",
            f"meas tran flaglow{i} min v(flag{i}) {window}",
            f"let margin{i} = {BUDGET_UA:g} + ({iset:.6g} - {ISET_MIN_UA:g}) - ivddend{i}*1e6",
        ])
    return lines


def checks() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for text, _ohms, iset in setting_table():
        t = _tag(iset)
        out[f"settled_{t}"] = {
            "description": (
                f"Initialization at {text}: over the final 50 us I_VDD spans at most "
                "0.5 uA and SENSE, R_SET, VREF, CSET and FLAG each span at most 1 mV."
            ),
            "min": 1,
        }
        out[f"budgetmiss_{t}"] = {
            "description": (
                f"Record 0008 signed margin at R_set {text} (I_set {iset:.4g} uA): "
                f"{BUDGET_UA:g} uA + (I_set - {ISET_MIN_UA:g} uA) - I_VDD, with I_VDD the "
                "block's total supply current in the inactive state (no photocurrent, "
                "TEST at 0 V, FLAG released) through vv, the ammeter in the supply pin; "
                "the pull-up hangs on the supply side of it. The junction's dark leakage "
                "is inside I_VDD by construction and reported separately as ileak. A "
                "negative margin on a settled, released sample sets budgetmiss to 1."
            ),
            "max": 0,
        }
        out[f"vflagr_{t}"] = {
            "description": (
                f"FLAG at R_set {text} is released: at or above V_IH = {VIH_RATIO:g} x VDD "
                "(record 0004) with the 10 kOhm pull-up, which is record 0008's condition "
                "for the inactive state being measured."
            ),
            "min": VIH_RATIO,
        }
        out[f"vsenser_{t}"] = {
            "description": (
                f"Sensing-junction reverse bias at R_set {text}: 0 < V(SENSE) <= VDD "
                "(record 0001), as the ratio to this point's supply so one bound holds "
                "at 4.5 V and 5.5 V alike (record 0007: the inactive state at both rail "
                "extremes)."
            ),
            "min_exclusive": 0,
            "max": 1,
        }
    # The negative-control hook for the harness selftest (sim/smoke.sh step 2):
    # these floors must hold with the real corner sections and MUST break when
    # every family is forced to typical. Sized from the first fleet run
    # (record under sim/tb_standby/records/).
    out["ivdd_i100"] = {
        "description": (
            "Negative-control floor on the 100 uA setting's supply current: the "
            "weakest (temperature, supply) slice must still move across the five "
            "process corners (the reference branch follows the resistor sheet and the "
            "MOS corners), and must collapse to zero when the selftest forces every "
            "family to typical."
        ),
        "min_spread_pct_by_axis": {"process": 5},
    }
    out["vsense_i100"] = {
        "description": (
            "Quiescent sensing-junction reverse bias in volts (100 uA setting): one "
            "voltage at a grid point, the same for every setting to within the "
            "regulation error. Record 0007's inactive state at both rail extremes is "
            "read from its grid minimum and maximum. The process floor is the "
            "negative-control hook: the regulated bias sits one gate-source voltage "
            "below the rail and follows the MOS corners, and must collapse to zero "
            "when the selftest forces every family to typical."
        ),
        "min_spread_pct_by_axis": {"process": 0.1},
    }
    return out


def fragment(detector: str) -> str:
    lines = bc.header(
        BENCH,
        f"One detector per programmed setting ({len(setting_table())} R_set values, 100 kOhm to 1 kOhm), "
        "all solved in one deck per PVT grid point. Inactive state (record 0008): no "
        "photocurrent, TEST at 0 V, FLAG released into the record 0004 fixture "
        "(10 kOhm to the supply, 10 pF at the pin). The one-shot latch is put into "
        "its reset state by initial conditions on Q and QB. A 10 pF capacitor "
        "on CSET lets the circuit find its own timer voltage. Measurements check "
        "settling after releasing the initial conditions. vv is the supply ammeter with the pull-up on "
        "the supply side of it. The harness owns .include/.lib/.temp/.control/.end and "
        "the definitions of vdd_val/vdd_nom/temp_c; this fragment supplies only the "
        "circuit.",
        detector,
    )
    lines.append(detector.rstrip("\n"))
    ics: list[str] = []
    for i, (text, _ohms, iset) in enumerate(setting_table()):
        lines += [
            "",
            f"* ---- setting {text}: R_set = {text}, nominal I_set = 1.0 V / R_set = {iset:.4g} uA ----",
            f"vs{i} vsrc{i} 0 PWL(0 {START_RAIL} 1u {START_RAIL} {T_RAMP_END} {{vdd_val}})",
            f"vv{i} vsrc{i} vdd{i} 0",
            f"x{i} vdd{i} 0 sense{i} rset{i} test{i} cset{i} flag{i} {bc.SUBCKT}",
            f"rset{i} rset{i} 0 {text}",
            f"vtest{i} test{i} 0 0",
            f"ccset{i} cset{i} 0 10p",
            f"rpu{i} vsrc{i} flag{i} {PULLUP_OHMS}",
            f"cflag{i} flag{i} 0 {FLAG_LOAD}",
        ]
        ics += [f"v(x{i}.q)=0", f"v(x{i}.qb)={START_RAIL}"]
    lines += ["", "* Start with Q low and QB high, then let the latch and timer evolve."]
    for directive in (".ic ", ".nodeset "):
        lines.append(directive + " ".join(ics[:6]))
        for start in range(6, len(ics), 6):
            lines.append("+ " + " ".join(ics[start:start + 6]))
    for i in range(len(setting_table())):
        lines.append(f".nodeset v(rset{i})=1 v(x{i}.vref)=1 v(sense{i})={START_RAIL - 1:g}")
    lines.append("")
    return "\n".join(lines)


def manifest() -> dict:
    return {
        "name": BENCH,
        "description": (
            "Standby current (target-spec row 7, record 0008) and the inactive state at "
            "both rail extremes (row 8, record 0007): one detector per programmed "
            f"setting, {len(setting_table())} R_set values from 100 kOhm to 1 kOhm (the active "
            "threshold range of record 0002, including locally refined settings), "
            "initialized by a DC solve and verified over a settling window with no photocurrent, "
            "TEST at 0 V and FLAG released. Measures total inactive VDD current, the "
            "sensing junction's dark leakage and reverse bias, the FLAG level, and the "
            "signed margin to the active limit at every setting."
        ),
        "claim": (
            "BLOCK CLAIM under verification (rows 7 and 8), graded by this record's "
            "status: at every sampled setting in the active threshold range and every point of "
            "the default grid, total inactive VDD current including sensing-junction "
            "dark leakage is at most 500 uA + (I_set - 10 uA); FLAG is released (at or "
            "above 0.7 x VDD) and the junction reverse-biased (0 < V(SENSE) <= VDD), at "
            "4.5 V and 5.5 V alike. A pass covers the simulated operating point only: "
            "it is not silicon evidence, and the conditional pplus_u well-bias "
            "qualification record 0007 requires is not established by it."
        ),
        "netlist": f"{BENCH}.spice",
        "netlist_provenance": (
            "schematic (the derived detector subcircuit embedded verbatim by "
            f"sim/{BENCH}/generate.py with this bench's fixture; never taken through "
            "layout)"
        ),
        "nominal_supply_v": 5.0,
        "supply_tolerance": 0.1,
        "temperatures_c": [-40, 27, 125],
        "corners": ["mos"],
        "analyses": analyses(),
        "options": ["method=gear"],
        "measure": measures(),
        "checks": checks(),
        "evidence": {
            "notes": [
                "The 17 original settings are retained. Three logarithmic interior settings "
                "refine each of the 56.2k to 42.2k and 1.33k to 1k intervals, around "
                "the observed bias change and the smallest sampled margin, respectively.",
                "Each open interval between measured settings remains unverified. "
                "There is no established upper bound on its interior supply current.",
                "With TEST inactive and zero photocurrent, the transient starts from a DC "
                "solve at the 4.5 V rail with the latch initialized in reset. The supply "
                "ramps to the requested point between 1 us and 201 us, then remains "
                "constant to 500 us. A settled, released point "
                "can be graded for budget. Raw endpoint margins from other samples "
                "are diagnostic only. The final 50 us allow at most 1 mV peak-to-peak "
                "node variation and 0.5 uA supply-current variation (0.1% of the "
                "minimum budget). The FLAG minimum must also meet its release threshold.",
                "ileak reports the sensing junction's conduction current after subtracting "
                "its displacement current. With ngspice's default "
                "gmin the per-junction floor current (gmin x V, a few pA here) is "
                "indistinguishable from leakage at the cold slices; at 125 C the "
                "modelled leakage stands above it.",
            ],
        },
    }


def files() -> dict[Path, str]:
    detector = bc.detector_text()
    return {
        HERE / "testbench" / "tb.json": json.dumps(manifest(), indent=2) + "\n",
        HERE / "testbench" / f"{BENCH}.spice": fragment(detector),
    }


def main() -> int:
    return bc.run_generator(BENCH, files())


if __name__ == "__main__":
    raise SystemExit(main())

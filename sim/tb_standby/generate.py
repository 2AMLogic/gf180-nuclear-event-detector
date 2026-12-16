"""Generate ``sim/tb_standby/`` -- the standby-current bench (records 0007, 0008).

    python3 sim/tb_standby/generate.py            rewrite tb.json and the fragment
    python3 sim/tb_standby/generate.py --stdout   print both
    python3 sim/tb_standby/generate.py --check    exit 0 if current, 1 if stale

The bench embeds the derived detector subcircuit (sim/bench_common.py) once
per programmed setting and solves one DC operating point per PVT grid point
with every setting simulated side by side, so the setting axis costs no extra
simulation. Inactive means record 0008's definition: no photocurrent, TEST
at zero and FLAG released, with the one-shot latch started from its reset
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

#: Both endpoints of the active range plus 15 interior settings, log-spaced
#: eight points per decade: fine enough to sit next to every bias transition
#: a setting can switch.
SETTINGS = 17
PER_DECADE = 8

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
    for k in range(SETTINGS):
        text = _fmt_res(R_MAX_OHMS / 10 ** (k * decades / (SETTINGS - 1)))
        rounded = float(text.rstrip("k")) * (1000.0 if text.endswith("k") else 1.0)
        out.append((text, rounded, 1.0 / rounded * 1e6))
    return out


def _tag(iset: float) -> str:
    """Measurement-name tag of a setting: its nominal current in uA."""
    return f"i{iset:.0f}"


def measures() -> dict[str, str]:
    """Measurement name -> ngspice expression, per setting. Currents in uA.

    ``margin`` is record 0008's signed margin, ``B + (I_set - I_set,min) -
    I_VDD``, evaluated in the simulator so the manifest's ``min: 0`` is the
    row's own "a negative margin fails".
    """
    out: dict[str, str] = {}

    def end(expr: str) -> str:  # the last time point of expr
        return f"{expr}[length({expr})-1]"

    for i, (_text, _ohms, iset) in enumerate(setting_table()):
        t = _tag(iset)
        out[f"ivdd_{t}"] = f"{end(f'i(vv{i})')}*1e6"
        out[f"ileak_{t}"] = f"op1.ileak{i}*1e6"
        out[f"vsense_{t}"] = end(f"v(sense{i})")
        out[f"vsenser_{t}"] = f"{end(f'v(sense{i})')}/{end(f'v(vdd{i})')}"
        out[f"vflagr_{t}"] = f"{end(f'v(flag{i})')}/{end(f'v(vdd{i})')}"
        out[f"margin_{t}"] = (
            f"{BUDGET_UA:g} + ({iset:.6g} - {ISET_MIN_UA:g}) - {end(f'i(vv{i})')}*1e6"
        )
    return out


#: The transient that reaches the inactive state: its operating point starts
#: with every CSET pin at VDD (the block's own timer comparator then demands
#: reset, which a DC solver cannot refuse), the pin then steps to 0 V and the
#: circuit relaxes into the inactive state, which is stable.
T_HOLD = "20n"
T_EDGE = "1n"
T_FALL = "21n"
T_STOP = "1u"


def analyses() -> list[str]:
    """One transient per deck whose settled end is the inactive state.

    A one-shot latch has a metastable DC solution (both cross-coupled nodes
    at one mid voltage) that a DC solver reaches as readily as either stable
    state -- observed on the first bring-up at two settings, and again from
    the reset state itself once the forced reset was released -- and neither
    ``.ic`` nor ``.nodeset`` holds a node through an ``op`` on this ngspice.
    So the deck does not end on a DC solve. ``tran`` first finds the
    operating point with every CSET pin at VDD, where the block's own timer
    comparator demands reset and the latch is held in it by a device that is
    hard on; the pin then steps to 0 V, the level the closed reset switch
    holds it at, and the circuit relaxes for a microsecond. Every current
    and voltage is read at the last time point, where it has stopped moving;
    the junction quantities are read from an ``op`` solved first, with the
    pin still at VDD, where the sense node already sits at its inactive bias.
    Gear integration (the manifest's ``options``) damps the ringing a stiff
    loop at the top setting showed under trapezoidal integration on the
    first bring-up.
    """
    return [
        "op",
        *(f"let ileak{i} = -@d.x{i}.dsense[id]" for i in range(SETTINGS)),
        f"tran 0.5n {T_STOP}",
    ]


def checks() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for text, _ohms, iset in setting_table():
        t = _tag(iset)
        out[f"margin_{t}"] = {
            "description": (
                f"Record 0008 signed margin at R_set {text} (I_set {iset:.4g} uA): "
                f"{BUDGET_UA:g} uA + (I_set - {ISET_MIN_UA:g} uA) - I_VDD, with I_VDD the "
                "block's total supply current in the inactive state (no photocurrent, "
                "TEST at 0 V, FLAG released) through vv, the ammeter in the supply pin; "
                "the pull-up hangs on the supply side of it. The junction's dark leakage "
                "is inside I_VDD by construction and reported separately as ileak. A "
                "negative margin anywhere on the grid fails the active limit."
            ),
            "min": 0,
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
            "min": 0,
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
        "One detector per programmed setting (17 R_set values, 100 kOhm to 1 kOhm), "
        "all solved in one deck per PVT grid point. Inactive state (record 0008): no "
        "photocurrent, TEST at 0 V, FLAG released into the record 0004 fixture "
        "(10 kOhm to the supply, 10 pF at the pin). The one-shot latch is put into "
        "its reset state through the block's own reset path: vc holds each CSET pin "
        "at VDD for the first operating point (the timer comparator then demands "
        "reset) and the manifest's analyses release it to 0 V -- the level the closed "
        "reset switch holds the timing node at -- for the second, which is the state "
        "measured; a DC solver alone reaches the latch's metastable point as readily "
        "as a stable one. vv is the 0 V ammeter in each supply pin; the pull-up is on "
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
            f"vs{i} vsrc{i} 0 {{vdd_val}}",
            f"vv{i} vsrc{i} vdd{i} 0",
            f"x{i} vdd{i} 0 sense{i} rset{i} test{i} cset{i} flag{i} {bc.SUBCKT}",
            f"rset{i} rset{i} 0 {text}",
            f"vtest{i} test{i} 0 0",
            (f"vc{i} cset{i} 0 PWL(0 {{vdd_val}} {T_HOLD} {{vdd_val}} "
             f"{T_FALL} 0 {T_STOP} 0)"),
            f"rpu{i} vsrc{i} flag{i} {PULLUP_OHMS}",
            f"cflag{i} flag{i} 0 {FLAG_LOAD}",
        ]
        ics += [f"v(x{i}.q)=0", f"v(x{i}.qb)={{vdd_val}}"]
    lines += ["", "* one-shot latch reset in every instance (Q low, FLAG released): the"]
    lines += ["* start of the solve, beside the vc-driven reset the analyses perform"]
    for directive in (".ic ", ".nodeset "):
        lines.append(directive + " ".join(ics[:6]))
        for start in range(6, len(ics), 6):
            lines.append("+ " + " ".join(ics[start:start + 6]))
    lines.append("")
    return "\n".join(lines)


def manifest() -> dict:
    return {
        "name": BENCH,
        "description": (
            "Standby current (target-spec row 7, record 0008) and the inactive state at "
            "both rail extremes (row 8, record 0007): one detector per programmed "
            "setting, 17 R_set values log-spaced from 100 kOhm to 1 kOhm (the active "
            "threshold range of record 0002, both endpoints and 15 interior settings), "
            "solved in one DC operating point per PVT grid point with no photocurrent, "
            "TEST at 0 V and FLAG released. Measures total inactive VDD current, the "
            "sensing junction's dark leakage and reverse bias, the FLAG level, and the "
            "signed margin to the active limit at every setting."
        ),
        "claim": (
            "BLOCK CLAIM under verification (rows 7 and 8), graded by this record's "
            "status: at every setting in the active threshold range and every point of "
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
                "Setting axis: R_set nominal 100 kOhm to 1 kOhm, 17 values eight per "
                "decade; I_set is the nominal 1.0 V reference across the nominal "
                "resistor (record 0002), so the limit rises one-for-one with the "
                "setting (record 0008).",
                "The margin is graded at the sampled settings only. Between neighbours "
                "it is bounded from the circuit's behaviour where the sampled supply "
                "current is monotone in the setting, and reported as unverified where "
                "it is not (summarize.py, this experiment's per-point table).",
                "The one-shot latch has a metastable DC solution that a DC solver reaches "
                "as readily as either stable state (observed at two settings on the first "
                "bring-up), and .ic does not hold a node through an op. Each deck therefore "
                "solves twice: CSET held at VDD, which makes the block's own timer "
                "comparator demand reset, then CSET released to 0 V, the level the closed "
                "reset switch holds it at. The second solution is the inactive state a "
                "power-up leaves (design/README.md); the FLAG check confirms it.",
                "ileak is the sensing junction's own current. With ngspice's default "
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

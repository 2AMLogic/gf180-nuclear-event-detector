"""Generate ``sim/tb_sense_bias/`` -- the sensing-bias bench (record 0001).

    python3 sim/tb_sense_bias/generate.py            rewrite tb.json and the fragment
    python3 sim/tb_sense_bias/generate.py --stdout   print both
    python3 sim/tb_sense_bias/generate.py --check    exit 0 if current, 1 if stale

One detector per pulse in the sweep, all simulated in one deck per PVT grid
point. Each instance is programmed to one peak of the active threshold range
(record 0002) and driven at its SENSE pin by record 0001's photocurrent model:
a current source in parallel with the sensing junction, positive from SENSE
to ground, ``exp(-t/tau_decay) - exp(-t/tau_rise)`` after onset, scaled to the
requested peak. Both ends of both time-constant ranges are covered: rise
0.1 ns and 1 ns, decay 5 ns and 1 us (four shapes per peak).

Electrical terms only (spec/decisions/0010-claims.md).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bench_common as bc  # noqa: E402

BENCH = "tb_sense_bias"
HERE = Path(__file__).resolve().parent

#: Pulse peaks: the endpoints and the geometric centre of the active
#: threshold range (record 0002), each programmed by its own R_set
#: (I_set = 1.0 V / R_set).
PEAKS = (("p10", "10u", "100k"), ("p100", "100u", "10k"), ("p1000", "1m", "1k"))

#: Record 0001's pulse shapes, both ends of each time-constant range:
#: (tag, tau_rise, tau_decay).
SHAPES = (
    ("s0", "0.1n", "5n"),
    ("s1", "0.1n", "1u"),
    ("s2", "1n", "5n"),
    ("s3", "1n", "1u"),
)

#: Record 0004's output fixture, and the active reset used before each pulse.
PULLUP_OHMS = "10k"
FLAG_LOAD = "10p"
T_HOLD = "20n"
T_FALL = "21n"

#: Onset of every photocurrent pulse, after the reset release has settled,
#: and the end of the observation: onset plus three decay time constants of
#: the slowest shape, by which 95 % of its charge has been delivered.
T_BASELINE = "299.999n"  # 1 ps before onset; also a PWL breakpoint
T_ONSET = "300n"
T_WINDOW = "3u"
T_STOP = "3.3u"   # T_ONSET + T_WINDOW

#: The transfer criterion (record 0001's "the current reaches the mirror
#: input"): at least this share of the photocurrent charge delivered in the
#: window must be supplied through the mirror-input device.
TRANSFER_MIN = 0.9


def instances() -> list[tuple[str, str, str, str, str, str, str]]:
    """``[(tag, peak tag, peak, R_set, shape tag, tau_rise, tau_decay)]``."""
    return [
        (f"{ptag}_{stag}", ptag, peak, rset, stag, tr, td)
        for ptag, peak, rset in PEAKS
        for stag, tr, td in SHAPES
    ]


def references() -> list[tuple[int, str, str]]:
    """``[(instance index, peak tag, R_set)]``: one detector per setting that
    gets no photocurrent. It sees the same supply, reset and bias history as
    the pulsed instances, so its mirror-input charge is the part of ``qmir``
    that the photocurrent did not cause."""
    first = len(instances())
    return [(first + k, ptag, rset) for k, (ptag, _peak, rset) in enumerate(PEAKS)]


def analyses() -> list[str]:
    lines = ["op"]
    lines += [
        f"let vs{i} = v(sense{i})" for i in range(len(instances()))
    ]
    lines += [
        f"let vsr{i} = v(sense{i})/v(vdd{i})" for i in range(len(instances()))
    ]
    lines += [
        f"let cj{i} = @d.x{i}.dsense[cd]" for i in range(len(instances()))
    ]
    saved = []
    for i in range(len(instances())):
        saved += [
            f"v(sense{i})", f"v(vdd{i})", f"v(flag{i})", f"i(vph{i})",
            f"@m.x{i}.xmpin.m0[id]", f"@m.x{i}.xmpsen.m0[id]",
            f"v(x{i}.cmpp)", f"v(x{i}.cmpn)", f"v(x{i}.trig)",
        ]
    for i, _ptag, _rset in references():
        saved.append(f"@m.x{i}.xmpin.m0[id]")
    lines.append("save " + " ".join(saved))
    lines.append(f"tran 1n {T_STOP}")
    for i in range(len(instances())):
        lines.extend(pulse_measurements(i))
    for i, _ptag, _rset in references():
        lines.extend(mirror_charge(i))
    return lines


def mirror_charge(i: int) -> list[str]:
    """Mirror-input charge above its pre-pulse level over the window."""
    return [
        f"let mirror{i} = @m.x{i}.xmpin.m0[id]",
        f"meas tran baseline{i} find mirror{i} at={T_BASELINE}",
        f"let excess{i} = mirror{i} - baseline{i}",
        f"meas tran qmirror{i} integ excess{i} from={T_ONSET} to={T_STOP}",
    ]


def pulse_measurements(i: int) -> list[str]:
    """Windowed extrema and integrals on the original adaptive time grid."""
    window = f"from={T_ONSET} to={T_STOP}"
    return [
        f"let mirror{i} = @m.x{i}.xmpin.m0[id]",
        f"meas tran baseline{i} find mirror{i} at={T_BASELINE}",
        f"let excess{i} = mirror{i} - baseline{i}",
        f"meas tran photopeak{i} max i(vph{i}) {window}",
        f"meas tran mirrorpeak{i} max mirror{i} {window}",
        f"meas tran qphoto{i} integ i(vph{i}) {window}",
        f"meas tran qmirror{i} integ excess{i} {window}",
        f"meas tran senselo{i} min v(sense{i}) {window}",
        f"meas tran sensehi{i} max v(sense{i}) {window}",
        f"meas tran cmpphi{i} max v(x{i}.cmpp) {window}",
        f"meas tran cmpnlo{i} min v(x{i}.cmpn) {window}",
        f"meas tran trighi{i} max v(x{i}.trig) {window}",
        f"meas tran flaglo{i} min v(flag{i}) {window}",
    ]


def measures() -> dict[str, str]:
    out: dict[str, str] = {}
    ref = {ptag: i for i, ptag, _rset in references()}
    for i, (tag, ptag, *_) in enumerate(instances()):
        out[f"tqn_{tag}"] = f"(qmirror{i}-qmirror{ref[ptag]})/qphoto{i}"
        out[f"vsense_{tag}"] = f"op1.vs{i}"
        out[f"vsenser_{tag}"] = f"op1.vsr{i}"
        out[f"cj_{tag}"] = f"op1.cj{i}*1e12"
        out[f"ipk_{tag}"] = f"photopeak{i}*1e6"
        out[f"impk_{tag}"] = f"mirrorpeak{i}*1e6"
        out[f"tpk_{tag}"] = f"mirrorpeak{i}/photopeak{i}"
        out[f"qph_{tag}"] = f"qphoto{i}*1e15"
        out[f"qmir_{tag}"] = f"qmirror{i}*1e15"
        out[f"tq_{tag}"] = f"qmirror{i}/qphoto{i}"
        out[f"vmin_{tag}"] = f"senselo{i}"
        out[f"vmaxr_{tag}"] = f"sensehi{i}/v(vdd{i})[0]"
        out[f"cmpp_{tag}"] = f"cmpphi{i}"
        out[f"cmpn_{tag}"] = f"cmpnlo{i}"
        out[f"trig_{tag}"] = f"trighi{i}"
        out[f"flagr_{tag}"] = f"flaglo{i}/v(vdd{i})[0]"
    return out


def _shape_legend() -> str:
    return "; ".join(f"{stag}: rise {tr}, decay {td}" for stag, tr, td in SHAPES)


def checks() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for tag, ptag, peak, _rset, stag, _tr, _td in instances():
        where = f"peak {peak} at R_set of the {ptag[1:]} uA setting, shape {stag}"
        out[f"vsenser_{tag}"] = {
            "description": (
                f"Quiescent sensing-junction reverse bias, {where}: 0 < V(SENSE) <= VDD "
                "(record 0001), as the ratio to this point's supply. The bias in volts "
                "is vsense."
            ),
            "min_exclusive": 0,
            "max": 1,
        }
        out[f"vmin_{tag}"] = {
            "description": (
                f"Through the pulse, {where}: V(SENSE) stays above 0 V, so "
                "the junction is never driven out of reverse bias by the photocurrent "
                "(record 0001: report the minimum bias)."
            ),
            "min_exclusive": 0,
        }
        out[f"vmaxr_{tag}"] = {
            "description": (
                f"Through the pulse, {where}: V(SENSE) never above VDD, as the ratio to "
                "this point's supply."
            ),
            "max": 1,
        }
        out[f"tq_{tag}"] = {
            "description": (
                f"Transfer criterion, {where}: the charge supplied through the "
                "mirror-input device in the observation window (its current less its "
                "pre-pulse level, integrated; qmir) is at least "
                f"{TRANSFER_MIN:.0%} of the photocurrent charge delivered in the same "
                "window (qph). This is record 0001's 'the current reaches the mirror "
                "input': the photocurrent draws on the sensing node, and only the mirror "
                "input can replenish it -- a mirror input that does not respond leaves "
                "the charge drawn from the junction capacitance and qmir near zero. The "
                "peak ratio tpk is reported, not graded: how fast the mirror follows "
                "the edge is the response-time row's question (record 0003)."
            ),
            "min": TRANSFER_MIN,
        }
    for tag, ptag, peak, _rset, stag, _tr, _td in instances():
        out[f"tqn_{tag}"] = {
            "description": (
                f"Net transfer, peak {peak}, shape {stag}: tq with the mirror-input "
                "charge of the same setting's no-pulse detector subtracted from qmir, so "
                "that a drift of the pre-pulse level cannot count as transferred charge. "
                "Graded at the same limit as tq, and in addition to it."
            ),
            "min": TRANSFER_MIN,
        }
    # The negative-control hook for the harness selftest: sized from the
    # first fleet run (record under sim/tb_sense_bias/records/).
    out["vsense_p10_s0"] = {
        "description": (
            "Quiescent sensing-junction reverse bias in volts (10 uA setting, shape s0): "
            "record 0001's reverse-bias range is read from this measurement's grid "
            "minimum and maximum. The process floor is the negative-control hook: the "
            "regulated input's bias follows the MOS corners and must collapse to zero "
            "when the selftest forces every family to typical."
        ),
        "min_spread_pct_by_axis": {"process": 0.02},
    }
    out["cj_p10_s0"] = {
        "description": (
            "Sensing-junction capacitance at the quiescent bias (pF; 10 uA setting, "
            "shape s0), the sense-node capacitance record 0003's pole estimate leans "
            "on. The process floor is the negative-control hook for the diode family: "
            "the diode_ss / diode_ff sections scale the junction, and the floor must "
            "collapse to zero when the selftest forces that family to typical."
        ),
        "min_spread_pct_by_axis": {"process": 2},
    }
    return out


def fragment(detector: str) -> str:
    lines = bc.header(
        BENCH,
        "One detector per pulse in the sweep (3 peaks of the active threshold range x "
        "4 pulse shapes), all simulated in one deck per PVT grid point. Each instance "
        "is programmed by its own R_set and driven at its SENSE pin by record 0001's "
        "photocurrent model: bph, a current source in parallel with the sensing "
        "junction, positive from SENSE to ground, exp(-t/tau_decay) - exp(-t/tau_rise) "
        "after onset, scaled to the requested peak; vph is the 0 V ammeter in that "
        "path. vc puts the one-shot latch into reset through the block's own timer "
        "comparator for the operating point and the first 20 ns, then releases the "
        "timing pin. FLAG carries the record 0004 fixture. The harness "
        "owns .include/.lib/.temp/.control/.end and the definitions of "
        "vdd_val/vdd_nom/temp_c; this fragment supplies only the circuit.",
        detector,
    )
    lines.append(detector.rstrip("\n"))
    ics: list[str] = []
    lines += ["", f".param t0={T_ONSET}"]
    for i, (tag, _ptag, peak, rset, _stag, tr, td) in enumerate(instances()):
        lines += [
            "",
            f"* ---- {tag}: peak {peak} (R_set {rset}), rise {tr}, decay {td} ----",
            f".param ipk{i}={peak} tr{i}={tr} td{i}={td}",
            f".param tpk{i}='td{i}*tr{i}*ln(td{i}/tr{i})/(td{i}-tr{i})'",
            f".param kk{i}='exp(-tpk{i}/td{i})-exp(-tpk{i}/tr{i})'",
            f"vs{i} vsrc{i} 0 {{vdd_val}}",
            f"vv{i} vsrc{i} vdd{i} 0",
            f"x{i} vdd{i} 0 sense{i} rset{i} test{i} cset{i} flag{i} {bc.SUBCKT}",
            f"vph{i} sense{i} ph{i} 0",
            f"bph{i} ph{i} 0 I='time<t0 ? 0 : ipk{i}/kk{i}*(exp(-(time-t0)/td{i})-exp(-(time-t0)/tr{i}))'",
            f"rset{i} rset{i} 0 {rset}",
            f"vtest{i} test{i} 0 0",
            f"vc{i} cset{i} 0 PWL(0 {{vdd_val}} {T_HOLD} {{vdd_val}} {T_FALL} 0 {T_BASELINE} 0 {T_ONSET} 0 {T_STOP} 0)",
            f"rpu{i} vsrc{i} flag{i} {PULLUP_OHMS}",
            f"cflag{i} flag{i} 0 {FLAG_LOAD}",
        ]
        ics += [f"v(x{i}.q)=0", f"v(x{i}.qb)={{vdd_val}}"]
    for i, ptag, rset in references():
        lines += [
            "",
            f"* ---- no-pulse reference for {ptag} (R_set {rset}) ----",
            f"vs{i} vsrc{i} 0 {{vdd_val}}",
            f"vv{i} vsrc{i} vdd{i} 0",
            f"x{i} vdd{i} 0 sense{i} rset{i} test{i} cset{i} flag{i} {bc.SUBCKT}",
            f"rset{i} rset{i} 0 {rset}",
            f"vtest{i} test{i} 0 0",
            f"vc{i} cset{i} 0 PWL(0 {{vdd_val}} {T_HOLD} {{vdd_val}} {T_FALL} 0 {T_BASELINE} 0 {T_ONSET} 0 {T_STOP} 0)",
            f"rpu{i} vsrc{i} flag{i} {PULLUP_OHMS}",
            f"cflag{i} flag{i} 0 {FLAG_LOAD}",
        ]
        ics += [f"v(x{i}.q)=0", f"v(x{i}.qb)={{vdd_val}}"]
    lines += ["", "* one-shot latch reset in every instance (Q low): the start of the"]
    lines += ["* solve, beside the vc-driven reset the analyses perform"]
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
            "Sensing element (target-spec row 1, record 0001): the quiescent "
            "sensing-junction reverse bias and junction capacitance at every grid "
            "point, and record 0001's modelled photocurrent pulse applied in parallel "
            "with the junction -- peaks 10 uA, 100 uA and 1 mA (the active threshold "
            "range of record 0002, each at its own R_set), rise 0.1 ns and 1 ns, decay "
            "5 ns and 1 us (both ends of each specified range) -- with the pulse current "
            "measured at the mirror input and the response at the comparator input. "
            f"Shapes: {_shape_legend()}."
        ),
        "claim": (
            "BLOCK CLAIM under verification (row 1), graded by this record's status: "
            "at every grid point the junction is reverse-biased within 0 < V(SENSE) <= "
            "VDD, quiescent and through every pulse, and at least 90 % of each pulse's "
            "photocurrent charge in the observation window is supplied through the "
            "mirror input, as integrated (tq) and net of a no-pulse detector (tqn). "
            "The peak transfer ratio and the comparator response are "
            "recorded, not graded here (rows 2 and 3 grade them). A pass covers the "
            "simulated model: the diode model has no collection-efficiency term, and "
            "the junction area is checked against the layout by LVS at the layout "
            "stage."
        ),
        "netlist": f"{BENCH}.spice",
        "netlist_provenance": (
            "schematic (the derived detector subcircuit embedded verbatim by "
            f"sim/{BENCH}/generate.py with this bench's stimulus and fixture; never "
            "taken through layout)"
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
                "Pulse model (record 0001): current source in parallel with the sensing "
                "junction, positive from SENSE to ground; exp(-t/tau_decay) - "
                "exp(-t/tau_rise) after onset at 300 ns, scaled so its peak equals the "
                "requested one.",
                f"Observation window: onset to {T_WINDOW} later (three decay time constants "
                "of the slowest shape; 95 % of its charge). Both charges in the transfer "
                "criterion are integrated over the same window from the simulated "
                "waveforms. The mirror baseline is sampled 1 ps before onset.",
                "tqn subtracts from qmir the same quantity measured on a detector of the "
                "same setting that gets no photocurrent; it is graded beside tq at the "
                "same limit.",
                "The one-shot latch is put into reset through the block's own path before "
                "the pulse (CSET held at VDD, then released to 0 V); the timing pin stays "
                "at 0 V, so a latch set by the pulse does not time out inside the window.",
                "Gear integration (manifest options): the trapezoidal rule rang in a "
                "stiff loop at the top setting on the first bring-up.",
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

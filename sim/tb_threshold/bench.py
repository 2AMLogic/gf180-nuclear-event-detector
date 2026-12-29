"""tb_threshold: requests, accuracy checker and record writer (target-spec row 2).

Standard library only. ``klt sim`` does the simulating::

    python3 sim/tb_threshold/bench.py requests          # rewrite testbench/*.request.json
    python3 sim/tb_threshold/bench.py requests --check  # exit 1 if stale
    python3 sim/tb_threshold/bench.py record <record-id>  # grade corners/<record-id>/*.report.json

See ``sim/README.md`` for the ``klt sim`` commands that produce the reports.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from sim.harness.corners import CORNERS  # noqa: E402

PROCESSES = ("tt", "ff", "ss", "fs", "sf")
TEMPERATURES_C = (-40, 27, 125)
SUPPLIES_V = (4.5, 5.0, 5.5)

#: label -> (R_set ohms, programmed I_set amperes). I_set = 1.0 V / R_set.
SETTINGS = {"u10": (100e3, 10e-6), "m1": (1e3, 1e-3)}
SETTING_NAMES = {"u10": "10 uA (100 kOhm)", "m1": "1 mA (1 kOhm)"}
#: Sweep step and top, as fractions of I_set. "fine" is graded; "coarse" is
#: the four-times-larger step that shows the trip does not depend on the sweep.
STEPS = {"coarse": 0.002, "fine": 0.0005}
SWEEP_TOP = 3.0

ACCURACY = (0.75, 1.25)          # I_rise / I_set
HYSTERESIS_MIN = 0.30            # (I_rise - I_fall) / I_set
VR_BAND = (0.90, 1.10)           # V_R / 1.0 V
MGLOBAL_BAND = (0.92, 1.08)      # I_rise / (V_R / R_set)
SWEEP_TOL = STEPS["coarse"]      # |coarse - fine| / I_set
CONTROL_TOL = 0.005              # |I_rise / I_set - 1| for the unskewed control
CONTROL_SKEW = 1.5

MODEL_LIB = "libs.tech/ngspice/sm141064.ngspice"
PARAM_FILE = "libs.tech/ngspice/design.ngspice"


def check_accuracy(i_rise, i_set, band=ACCURACY) -> bool:
    """The one accuracy checker: grid points and the negative control use it.

    A missing trip (``None``) is a failure.
    """
    if i_rise is None:
        return False
    return band[0] <= i_rise / i_set <= band[1]


def _num(x: float) -> str:
    return f"{x:.6g}"


def _sweep_steps(prefix: str, r_set: float, i_set: float, size: str, alter: dict) -> list[dict]:
    step = STEPS[size] * i_set
    top = SWEEP_TOP * i_set

    def card(name, body, unit):
        return {"name": name, "spice": f".meas dc {name} {body}", "unit": unit}

    up = {
        "name": f"{prefix}_{size}_up",
        "analysis": {"kind": "dc", "args": f"Iph 0 {_num(top)} {_num(step)}"},
        "alter": alter,
        "measurements": [
            card("irise", "when v(ntrig)=0.5 rise=1", "A"),
            card("vr", "find v(rset) when v(ntrig)=0.5 rise=1", "V"),
            card("start", "find v(ntrig) at=0", "V"),
        ],
    }
    down = {
        "name": f"{prefix}_{size}_dn",
        "analysis": {"kind": "dc", "args": f"Iph {_num(top)} 0 {_num(-step)}"},
        "alter": alter,
        "measurements": [card("ifall", "when v(ntrig)=0.5 fall=1", "A")],
    }
    return [up, down]


def _pvt_corners() -> dict:
    return {
        "process": [CORNERS[name].as_bundle() for name in PROCESSES],
        "temperature_c": list(TEMPERATURES_C),
        "supply_v": {"vdd": list(SUPPLIES_V)},
    }


def grid_request() -> dict:
    steps = []
    for label, (r_set, i_set) in SETTINGS.items():
        for size in STEPS:
            steps += _sweep_steps(label, r_set, i_set, size, {"Rset": r_set})
    # The detector's internal reference is probed on each rising grid sweep.
    for step in steps:
        if step["name"].endswith("_up"):
            step["measurements"].append(
                {"name": "vref", "unit": "V",
                 "spice": ".meas dc vref find v(xdut.vref) when v(ntrig)=0.5 rise=1"})
    return {
        "netlist": "tb_threshold.spice",
        "engine": "ngspice",
        "models": {"pdk": "gf180mcuD", "lib": MODEL_LIB, "param_file": PARAM_FILE},
        "corners": _pvt_corners(),
        "analysis_steps": steps,
        "options": {"timeout_s": 1200, "keep_artifacts": True},
        "batch": {"job_timeout_s": 3600, "capacity_wait_s": 600},
    }


def control_request() -> dict:
    steps = []
    for label, (r_set, i_set) in SETTINGS.items():
        for kind, k in (("nominal", 1.0), ("skewed", 1.0 / CONTROL_SKEW)):
            up = _sweep_steps(f"{label}_{kind}", r_set, i_set, "fine",
                              {"Rset": r_set, "Vk": k})[0]
            up["measurements"] = up["measurements"][:1]
            steps.append(up)
    return {"netlist": "control_fixture.spice", "engine": "ngspice", "analysis_steps": steps}


def crosscheck_request() -> dict:
    def card(name, body):
        return {"name": name, "spice": f".meas tran {name} {body}", "unit": "s"}

    steps = []
    for label, cap in (("c100p", 100e-12), ("c1n", 1e-9)):
        steps.append({
            "name": label,
            "analysis": {"kind": "tran", "args": "5u 20.04m"},
            "alter": {"Ct": cap},
            "reset": True,   # each capacitor starts from its own power-up state
            "measurements": [
                card("trig_up", "when v(ntrig)=0.5 rise=1"),
                card("trig_dn", "when v(ntrig)=0.5 fall=last"),
                # td skips the power-up transient; flag_idle shows the state before the trip.
                {"name": "flag_idle", "unit": "V",
                 "spice": ".meas tran flag_idle find v(nflag) at=2.5m"},
                card("flag_on", "when v(nflag)=0.3 fall=1 td=2.5m"),
                card("flag_off", "when v(nflag)=0.3 rise=1 td=2.5m"),
            ],
        })
    return {
        "netlist": "tb_crosscheck.spice",
        "engine": "ngspice",
        "models": {"pdk": "gf180mcuD", "lib": MODEL_LIB, "param_file": PARAM_FILE},
        "corners": {"process": [CORNERS["tt"].as_bundle()], "temperature_c": [27]},
        "analysis_steps": steps,
        "options": {"timeout_s": 1800},
    }


REQUESTS = {
    "grid.request.json": grid_request,
    "control.request.json": control_request,
    "crosscheck.request.json": crosscheck_request,
}


def crosscheck_current(t: float) -> float:
    """Photocurrent of the cross-check PWL (tb_crosscheck.spice) at time ``t``."""
    pts = ((0, 0), (20e-6, 0), (10.02e-3, 30e-6), (10.03e-3, 30e-6), (20.03e-3, 0), (20.04e-3, 0))
    for n in range(len(pts) - 1):
        (t0, i0), (t1, i1) = pts[n], pts[n + 1]
        if t0 <= t <= t1:
            return i0 + (i1 - i0) * (t - t0) / (t1 - t0)
    raise ValueError(f"time {t} outside the stimulus")


def values(corner: dict) -> dict:
    """``{"step.name": value-or-None}`` for one report corner."""
    return {m["name"]: m.get("value") for m in corner["measurements"]}


def point_of(corner: dict) -> tuple:
    supply = corner["supply_v"]
    if isinstance(supply, dict):
        supply = supply["vdd"]
    return corner["process"], corner["temperature_c"], float(supply)


def _sub(a, b):
    return None if a is None or b is None else a - b


def _div(a, b):
    return None if a is None or b is None or b == 0 else a / b


def derive(v: dict, label: str) -> dict:
    """Factors and pass/fail for one setting at one point, all as ratios."""
    r_set, i_set = SETTINGS[label]
    get = lambda name: v.get(f"{label}_{name}")  # noqa: E731
    i_rise, i_fall = get("fine_up.irise"), get("fine_dn.ifall")
    vr, vref = get("fine_up.vr"), get("fine_up.vref")
    rise = _div(i_rise, i_set)
    fall = _div(i_fall, i_set)
    hyst = _sub(rise, fall)
    mglobal = _div(i_rise, _div(vr, r_set))
    shift = []
    for coarse, fine in (("coarse_up.irise", i_rise), ("coarse_dn.ifall", i_fall)):
        shift.append(_div(_sub(get(coarse), fine), i_set))
    # A sweep must start below the trip: otherwise the rising edge is not one.
    starts = [get(f"{s}_up.start") for s in STEPS]
    failures = []
    # An explicit null crossing is a completed sweep with no edge. An absent
    # key is missing evidence, accounted for in the row's errors.
    for size in STEPS:
        for probe, miss in (("up.irise", "did not trip"), ("dn.ifall", "did not release")):
            name = f"{label}_{size}_{probe}"
            if name in v and v[name] is None:
                failures.append(miss if size == "fine" else f"coarse sweep {miss}")
    if any(s is not None and s >= 0.5 for s in starts):
        failures.append("sweep did not start untripped")
    if i_rise is not None and not check_accuracy(i_rise, i_set):
        failures.append("accuracy")
    if hyst is not None and hyst < HYSTERESIS_MIN:
        failures.append("hysteresis")
    if vr is not None and not VR_BAND[0] <= vr <= VR_BAND[1]:
        failures.append("V_R factor")
    if mglobal is not None and not MGLOBAL_BAND[0] <= mglobal <= MGLOBAL_BAND[1]:
        failures.append("M_global factor")
    if any(s is not None and abs(s) > SWEEP_TOL for s in shift):
        failures.append("sweep dependence")
    return {"i_rise": i_rise, "i_fall": i_fall, "vr": vr, "vref": vref, "rise": rise,
            "fall": fall, "hyst": hyst, "mglobal": mglobal, "shift": shift,
            "failures": failures}


#: limit name -> (derived key, bound, +1 for a floor / -1 for a ceiling)
LIMITS = (
    ("I_rise / I_set >= 0.75", "rise", ACCURACY[0], 1),
    ("I_rise / I_set <= 1.25", "rise", ACCURACY[1], -1),
    ("(I_rise - I_fall) / I_set >= 0.30", "hyst", HYSTERESIS_MIN, 1),
    ("V_R / 1.0 V >= 0.90", "vr", VR_BAND[0], 1),
    ("V_R / 1.0 V <= 1.10", "vr", VR_BAND[1], -1),
    ("M_global >= 0.92", "mglobal", MGLOBAL_BAND[0], 1),
    ("M_global <= 1.08", "mglobal", MGLOBAL_BAND[1], -1),
)


def worst(rows: list[tuple[tuple, dict]], key: str, bound: float, sense: int):
    """``(margin, value, [points])`` with the smallest margin; ties all listed.

    A point with no value has no margin and is returned as ``(None, None, ...)``.
    """
    missing = [p for p, d in rows if d[key] is None]
    if missing:
        return None, None, missing
    margins = [(sense * (d[key] - bound), d[key], p) for p, d in rows]
    low = min(m[0] for m in margins)
    tied = [(m, v, p) for m, v, p in margins if m - low <= 1e-6]
    return low, tied[0][1], [p for _, _, p in tied]


def _fmt(x, digits=4):
    return "none" if x is None else f"{x:.{digits}f}"


def _cond(point):
    return f"{point[1]:g} C / {point[2]:.1f} V"


def _expected_points() -> set:
    return {(p, t, v) for p in PROCESSES for t in TEMPERATURES_C for v in SUPPLIES_V}


def _read_sweep(step, outcomes):
    """Read one completed DC sweep and identify missing results for its requested probes."""
    prefix = step["name"] + "."
    probes = {m["name"]: outcomes.get(prefix + m["name"], {}) for m in step["measurements"]}
    readings = {name: m["value"] for name, m in probes.items()
                if m.get("value") is not None and m.get("status", "pass") == "pass"}
    missing = probes.keys() - readings.keys()
    no_value = {name for name, m in probes.items()
                if m.get("status") == "error" and "value" in m and m["value"] is None}
    edge = "irise" if "irise" in probes else "ifall"
    if edge in no_value and not ({"vr", "vref"} & readings.keys()):
        # A successful FIND proves a crossing even if WHEN failed. Without a crossing,
        # KLT reports no value for both the WHEN and its dependent FINDs.
        readings[edge] = None
        missing -= no_value & {edge, "vr", "vref"}
    return ({prefix + name: value for name, value in readings.items()},
            [f"measurement {prefix}{name}" for name in sorted(missing)])


def _grade_corner(corner, steps):
    """Grade measured limits and collect simulation/coverage errors separately per setting."""
    diagnostics = {d["code"] for d in corner.get("diagnostics", []) if d.get("severity") == "error"}
    outcomes = {m["name"]: m for m in corner.get("measurements", [])}
    step_status = {s["name"]: s["status"] for s in corner.get("steps", [])}
    errors = diagnostics.copy()
    if any(m.get("status") == "error" for m in outcomes.values()):
        errors.discard("measurement")  # resolved from each requested probe in _read_sweep
    if "error" in step_status.values():
        errors.discard("step_failed")  # other steps may still supply measured values
    if not corner:
        errors.add("missing corner")
    elif corner.get("status") == "error" and not diagnostics:
        errors.add("unclassified")
    elif corner.get("status") == "inconclusive":
        errors.add("inconclusive")
    if errors:
        return {label: dict(derive({}, label), errors=sorted(errors)) for label in SETTINGS}

    readings = {}
    probe_errors = {label: [] for label in SETTINGS}
    for step in steps:
        name = step["name"]
        label = name.split("_", 1)[0]
        if step_status.get(name) != "ok":
            probe_errors[label].append(f"incomplete sweep {name}")
            continue
        measured, missing = _read_sweep(step, outcomes)
        readings.update(measured)
        probe_errors[label].extend(missing)
    return {label: dict(derive(readings, label), errors=probe_errors[label]) for label in SETTINGS}


def grade_grid(report: dict) -> dict:
    """Grade all 45 expected points, including a coverage error for each missing corner."""
    seen = {point_of(c): c for c in report["corners"]}
    unexpected = set(seen) - _expected_points()
    if unexpected or len(seen) != len(report["corners"]):
        raise ValueError(f"report corners are not the grid: {sorted(unexpected)}")
    order = sorted(_expected_points(),
                   key=lambda p: (PROCESSES.index(p[0]), p[1], p[2]))
    steps = grid_request()["analysis_steps"]
    graded = {label: [] for label in SETTINGS}
    for point in order:
        for label, result in _grade_corner(seen.get(point, {}), steps).items():
            graded[label].append((point, result))
    return graded


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record(record_id: str) -> str:
    run = HERE / "corners" / record_id
    load = lambda name: json.loads((run / f"{name}.report.json").read_text())  # noqa: E731
    grid, control, cross = load("grid"), load("control"), load("crosscheck")
    env = grid["environment"]
    remote = env.get("remote") or {}
    if not remote.get("job_id"):
        raise ValueError("grid report names no batch job; it is not a fleet run")
    graded = grade_grid(grid)
    failed = sum(1 for rows in graded.values() for _, d in rows if d["failures"])

    errors = {}
    for rows in graded.values():
        for point, d in rows:
            if d["errors"]:
                errors.setdefault(point, set()).update(d["errors"])
    cross_job = (cross["environment"].get("remote") or {}).get("job_id")
    cross_where = f"batch job `{cross_job}`" if cross_job else "local"
    ctl = values(control["corners"][0])
    ctl_rows, ctl_ok = [], True
    for label, (_, i_set) in SETTINGS.items():
        for kind in ("nominal", "skewed"):
            i_rise = ctl.get(f"{label}_{kind}_fine_up.irise")
            ratio = _div(i_rise, i_set)
            verdict = check_accuracy(i_rise, i_set)
            if kind == "nominal":
                expect = verdict and abs(ratio - 1) <= CONTROL_TOL
            else:
                expect = (not verdict and ratio is not None
                          and abs(ratio - CONTROL_SKEW) <= CONTROL_TOL * CONTROL_SKEW)
            ctl_ok &= expect
            ctl_rows.append(f"| {SETTING_NAMES[label]} | {kind} | {_fmt(ratio)} | "
                            f"{'pass' if verdict else 'FAIL'} | {'yes' if expect else 'NO'} |")

    out = [
        f"# {record_id}", "",
        f"**Status**: {'error' if errors else 'fail' if failed or not ctl_ok else 'pass'}",
        "**Experiment**: tb_threshold (target-spec row 2, record 0002), deterministic grid only", "",
        "**Claim**: DC rising and falling trips of the captured schematic netlist at the two",
        "programmed endpoints over the 45-point grid, both statistical switches off.",
        "**Row 2 is not verified by this record**: the >= 300-sample statistical part",
        "(fixed-corner mismatch and joint population, and the M_local factor) is still open.",
        "", "## Run", "",
        f"- Batch job: `{remote['job_id']}` (`klt sim`, backend `batch`; report "
        f"`corners/{record_id}/grid.report.json`)",
        f"- {'Requested matrix' if errors else 'Matrix'}: "
        f"{', '.join(PROCESSES)} x {', '.join(map(str, TEMPERATURES_C))} C x "
        f"{', '.join(f'{v:.1f}' for v in SUPPLIES_V)} V = 45 points; both settings at every point",
        f"- Detector netlist SHA-256: `{sha256(ROOT / 'design' / 'gf180_nuclear_event_detector.spice')}`",
        f"- Bench netlist SHA-256: `{sha256(HERE / 'testbench' / 'tb_threshold.spice')}`",
        f"- Snapshot of both: `netlist-snapshots/{record_id}.spice`",
        f"- PDK: gf180mcuD, {json.loads((ROOT / 'sim' / 'toolchain.json').read_text())['pdk_version']}",
        f"- klt report status: `{grid.get('status')}` (limits are graded here, not by klt)",
        f"- Simulation errors: **{len(errors)} of 45 units**"
        + "".join(f"; {p[0]} {_cond(p)} ({', '.join(sorted(c))})" for p, c in errors.items()),
        f"- Points with at least one miss, over both settings: **{failed} of 90**",
        "", "## Method", "",
        "- Photocurrent `Iph` is forced from `SENSE` to ground and swept as a DC sweep,",
        f"  0 to {SWEEP_TOP:g} x I_set and back. A DC sweep is the quasi-static limit: it has no",
        "  sweep rate. The up sweep starts untripped, the down sweep starts tripped.",
        f"  The sweep top is {SWEEP_TOP:g} x I_set: "
        + ("in a row without errors, " if errors else "")
        + "a `none` I_rise means no trip up to that current,",
        "  not that the circuit never trips.",
        f"- Graded step: {STEPS['fine']} x I_set. Each sweep is repeated with a step of",
        f"  {STEPS['coarse']} x I_set; the trips must agree within {SWEEP_TOL} x I_set.",
        "- **Trip observation node: `TRIG`** (`xdut.trig`, crossing VDD/2), the output of the",
        "  hysteretic comparator. `TRIG` only drives the latch gates, the hysteresis switch and",
        "  the comparator's own inverter; the latch and timer (`Q`, `QB`, `CSET`, `FLAG`) do not",
        "  feed back to it. The timing capacitor is open in DC. The transient cross-check below",
        "  shows it directly. `V_R` is the `R_SET` pin and `V_ref` the node `xdut.vref`, both",
        "  read at the rising trip.",
        "- `M_global = I_rise / (V_R / R_set)`. Deterministic run, so `M_local = 1` by",
        "  construction and is not measured. `I_rise / I_set` is the product of `M_global` and",
        "  `V_R / 1.0 V`; the two are graded against separate allocations (+/- 8 % and",
        "  +/- 10 %), so a point can meet row 2 accuracy and still miss a factor allocation.",
        "", "## Binding point per limit", "",
        "Margin is in ratio units; a negative margin is a miss. All tied points are listed.", "",
        "| Setting | Limit | Worst value | Margin | Binding point(s) |",
        "|---|---|---|---|---|",
    ]
    for label, rows in graded.items():
        for name, key, bound, sense in LIMITS:
            margin, value, points = worst(rows, key, bound, sense)
            where = ", ".join(f"{p[0]} {_cond(p)}" for p in points[:4])
            if len(points) > 4:
                where += f", and {len(points) - 4} more"
            out.append(f"| {SETTING_NAMES[label]} | {name} | {_fmt(value)} | {_fmt(margin)} | {where} |")

    out += ["", "## Worst supply and temperature per limit and process corner", "",
            "For the later statistical run. `value @ temperature / supply`.", ""]
    for label, rows in graded.items():
        out += [f"### {SETTING_NAMES[label]}", "",
                "| Limit | " + " | ".join(PROCESSES) + " |",
                "|---|" + "---|" * len(PROCESSES)]
        for name, key, bound, sense in LIMITS:
            cells = []
            for proc in PROCESSES:
                _, value, points = worst([r for r in rows if r[0][0] == proc], key, bound, sense)
                cells.append(f"{_fmt(value)} @ " + "; ".join(_cond(p) for p in points[:3])
                             + (f" (+{len(points) - 3} tied)" if len(points) > 3 else ""))
            out.append(f"| {name} | " + " | ".join(cells) + " |")
        out.append("")

    out += ["## All points", ""]
    for label, rows in graded.items():
        out += [f"### {SETTING_NAMES[label]}", "",
                "`I` columns are amperes. Ratios are to I_set. `shift` is coarse minus fine "
                "(rise, fall), in I_set.", "",
                "| Point | I_rise | I_fall | I_rise/I_set | hyst/I_set | V_R (V) | V_ref (V) | "
                "M_global | shift | Misses |" + (" Errors |" if errors else ""),
                "|---|---|---|---|---|---|---|---|---|---|" + ("---|" if errors else "")]
        for point, d in rows:
            amps = lambda x: "none" if x is None else f"{x:.5e}"  # noqa: E731
            out.append(
                f"| {point[0]} {_cond(point)} | {amps(d['i_rise'])} | {amps(d['i_fall'])} | "
                f"{_fmt(d['rise'])} | {_fmt(d['hyst'])} | {_fmt(d['vr'])} | {_fmt(d['vref'])} | "
                f"{_fmt(d['mglobal'])} | {_fmt(d['shift'][0])}, {_fmt(d['shift'][1])} | "
                f"{', '.join(d['failures']) or '-'} |"
                + (f" {', '.join(d['errors']) or '-'} |" if errors else ""))
        out.append("")

    nominal = dict(graded["u10"])[("tt", 27, 5.0)], dict(graded["m1"])[("tt", 27, 5.0)]
    out += [
        "## Negative control (record 0002), 5 V, 27 C", "",
        "The captured detector does not itself trip at I_set: at this condition it measures "
        f"{_fmt(nominal[0]['rise'])} x I_set at 10 uA and {_fmt(nominal[1]['rise'])} x I_set at 1 mA",
        f"(tolerance for 'equals I_set': {CONTROL_TOL}). The control therefore uses the bench fixture",
        "`testbench/control_fixture.spice` (ideal mirror and comparator), with the same sweep,",
        "measurement and `check_accuracy` function (band 0.75 to 1.25) as the grid.", "",
        "| Setting | Fixture | I_rise / I_set | check_accuracy | As required |",
        "|---|---|---|---|---|",
        *ctl_rows, "",
        f"Control verdict: **{'holds' if ctl_ok else 'DOES NOT HOLD'}**.", "",
        f"## Transient cross-check (tt, 27 C, 5 V, 10 uA), single unit, {cross_where}", "",
        "A 10 ms up and 10 ms down triangle of 0 to 30 uA. Currents are the stimulus value",
        "at each crossing.", "",
        "| Timing capacitor | TRIG rise | TRIG fall | FLAG assert | FLAG release |",
        "|---|---|---|---|---|",
    ]
    cv = values(cross["corners"][0])
    for label, name in (("c100p", "100 pF"), ("c1n", "1 nF")):
        cells = []
        for meas in ("trig_up", "trig_dn", "flag_on", "flag_off"):
            t = cv.get(f"{label}.{meas}")
            cells.append("none" if t is None else
                         f"{crosscheck_current(t) * 1e6:.3f} uA at {t * 1e3:.4f} ms")
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    out += ["", "`TRIG` follows the current in both directions. `FLAG` release moves with the",
            "timing capacitor, so `FLAG` is not used to observe either trip.", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    req = sub.add_parser("requests")
    req.add_argument("--check", action="store_true")
    rec = sub.add_parser("record")
    rec.add_argument("record_id")
    args = parser.parse_args(argv)

    if args.command == "requests":
        stale = []
        for name, build in REQUESTS.items():
            path = HERE / "testbench" / name
            text = json.dumps(build(), indent=2) + "\n"
            if args.check:
                if not path.is_file() or path.read_text() != text:
                    stale.append(name)
            else:
                path.write_text(text)
        if stale:
            print("stale: " + ", ".join(stale))
        return 1 if stale else 0

    target = HERE / "records" / f"{args.record_id}.md"
    snapshot = HERE / "netlist-snapshots" / f"{args.record_id}.spice"
    if target.exists() or snapshot.exists():
        print(f"refusing to overwrite record {args.record_id}", file=sys.stderr)
        return 1
    text = record(args.record_id)
    target.parent.mkdir(exist_ok=True)
    snapshot.parent.mkdir(exist_ok=True)
    snapshot.write_text(
        (ROOT / "design" / "gf180_nuclear_event_detector.spice").read_text()
        + (HERE / "testbench" / "tb_threshold.spice").read_text())
    target.write_text(text)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())

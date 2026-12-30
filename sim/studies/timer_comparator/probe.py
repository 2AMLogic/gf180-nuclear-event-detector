"""Replay the receiver, TEST, standby and startup checks for the timer sizing study.

python3 -m sim.studies.timer_comparator.probe [--jobs N] [--record NEW.json]

The design and receiver are captured once. Candidate schematics, derived
detectors, frozen fixtures, decks and logs are left in the printed workspace.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

from design import derive_netlist
from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint, build_grid, resolve_corners, supply_points
from sim.harness.pdk import find_pdk
from sim.tb_bit import generate as bit
from sim.tb_bit.grade import case_rows, current_budgets, grade
from sim.tb_flag import generate as flag, residual_probe as residual
from sim.tb_immunity import powerup
from sim.tb_standby import generate as standby, summarize as standby_report

BASELINE = "17ba477f8e32d89e129b9d4b3dbd1273f08e22909d8d81adbb42977317e5dacc"
SIZING = {
    "XMOTM:l": 0.05, "XMOTP:l": 0.05, "XMOTNM:l": 0.1, "XMOTNP:l": 0.1,
    "XMOTT:w": 32, "XMOT2N:w": 0.2, "XMOT2P:w": 4,
}
# Fixed nominal CSET pin estimate (pF), feedback length (um), start-up pull-up length scale.
# Round the nominal pin estimates to the nearest fF; one external part per endpoint per circuit.
VARIANTS = {
    "baseline": (flag.CSET_PIN, None, 1),
    "resized": (0.106, None, 1),
    "feedback": (0.108, 15, 1),
    "weaker_feedback": (0.109, 25, 1),
    "stronger_pullup": (0.109, 15, 0.5),
}
# Include the two historical 10 nF release misses in the shorter screens.
SCREEN = [*residual.STAGE_POINTS.values(), PvtPoint(CORNERS["ff"], -40, 4.5),
          PvtPoint(CORNERS["ff"], 125, 5.0)]
# Matched controls and counterexamples from the exploratory power-up sweep.
# Use both of the power-up bench's step limits for each.
STARTUPS = {
    "1ms_10uA_tt_27c_5.00v", "1ms_10uA_ff_-40c_4.50v", "1ms_1mA_fs_-40c_5.00v",
    "1ms_10uA_ff_27c_5.50v", "1ms_1mA_ff_-40c_4.50v",
    "1ms_10uA_ss_125c_5.50v",  # Existing hot power-up miss on the baseline.
}


def candidate(source, name):
    """Change symbol dimensions and optionally add weak RCMP-to-OT1 positive feedback."""
    if name == "baseline":
        return source
    _, feedback_length, pullup_scale = VARIANTS[name]
    schematic = residual.scaled_schematic(source, {**SIZING, "XMTPU:l": pullup_scale})
    if feedback_length is not None:
        card = Path(__file__).with_name("feedback.sch.inc").read_text()
        card = card.replace("L=15u", f"L={feedback_length}u")
        anchor = "C {symbols/pfet_06v0.sym} 1820 4840 0 0 {name=MOT2P\n"
        if schematic.count(anchor) != 1:
            raise ValueError("timer schematic no longer matches the trial")
        schematic = schematic.replace(anchor, card + "\n" + anchor)
    return schematic


def run_fixture(work, manifest, fragment, points, pdk, jobs):
    """Freeze the actual generator outputs and require a complete acquisition."""
    src = work / "testbench"
    src.mkdir(parents=True)
    (src / manifest["netlist"]).write_text(fragment)
    (src / "tb.json").write_text(json.dumps(manifest, indent=2) + "\n")
    tb = testbench.load(src)
    testbench.freeze(tb, work / "frozen")
    results = runner.run_grid(tb, pdk, points, work, jobs=jobs, num_threads=1, timeout_s=3400)
    for r in results:
        if r.status != "ok":
            raise RuntimeError(f"{r.log_path}: {r.status} {r.message}")
    return tb, results


def startup(unit, work, pdk):
    """Run powerup.py's discharged, no-stimulus deck and its two electrical checks."""
    dest = work / unit["id"]
    dest.mkdir()
    # The fleet resolves $PDK_ROOT. Use exactly the same sections of the pinned local install.
    deck = powerup.deck(unit, pdk.variant, pdk.model_lib_rel, pdk.design_include_rel)
    deck = deck.replace(f"$PDK_ROOT/{pdk.variant}/", f"{pdk.path}/")
    os.link(work / "detector.spice", dest / "detector.spice")
    (dest / "deck.spice").write_text(deck)
    result = subprocess.run(["ngspice", "-b", "deck.spice"], cwd=dest,
                            capture_output=True, text=True, timeout=powerup.UNIT_TIMEOUT_S)
    raw = result.stdout + "\n" + result.stderr
    path = dest / "ngspice.log"
    path.write_text(raw)
    end = powerup.RAMPS[unit["ramp"]] + powerup.POST_RAMP_S
    graded = powerup.grade("pass" if result.returncode == 0 else "error", raw, end)
    if graded["verdict"] == "error":
        raise RuntimeError(f"{path}: {graded['reason']}")
    return {**graded, "max_step_s": unit["step"]}, path


def test_pulses(work, net, pin_pf, pdk, jobs, raw_logs):
    """Compare row 5 native and low-overdrive TEST at both stage-probe points."""
    points = list(residual.STAGE_POINTS.values())
    spreads, accuracies = {}, {}
    stages = {}
    for stage in ("normal", "stress"):
        tb, results = run_fixture(
            work / stage, bit.manifest(stage, spreads, accuracies, pin_pf=pin_pf),
            bit.fragment(stage, net, pin_pf=pin_pf), points, pdk, jobs,
        )
        rows = case_rows(stage, points, results)
        if stage == "normal":
            budgets = current_budgets(rows)
            spreads = {setting: b["stress_s"] for setting, b in budgets.items()}
            accuracies = {setting: b["stress_a"] for setting, b in budgets.items()}
        for row in rows:
            grade(row, budgets)
            if row["errors"]:
                raise ValueError(f"invalid row 5 fixture: {row}")
        stages[stage] = {"manifest_sha256": tb.manifest_sha256,
                         "fragment_sha256": tb.netlist_sha256, "cases": rows}
        for result in results:
            raw_logs[f"{work.name}-bit-{stage}-{result.point.corner_id}"] = result.log_path
    return {"budgets": budgets, "stages": stages}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="append JSON and compressed simulator logs")
    parser.add_argument("--jobs", type=int, default=1, help="parallel single-threaded PVT points")
    args = parser.parse_args(argv)
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    source, schematic, detector = residual.capture_inputs()
    if flag.bc.sha256(detector) != BASELINE:
        parser.error("replay at the recorded revision of the trimmed detector")
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drift = toolchain.check(pdk.version, engine, platform.python_version())
    if drift:
        parser.error(toolchain.format_drifts(drift))
    logs = residual.prepare_record(args.record) if args.record else None
    build = flag.HERE / "_build"
    build.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="timer-tradeoff-", dir=build))
    print(f"Trial schematics, decks and logs: {work}", flush=True)
    evidence = {
        "scope": "Bench-only timer candidates. Full row 4 grid for the 15 um feedback trial.",
        "git": report.git_provenance(flag.HERE.parents[1]),
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "baseline_detector_sha256": BASELINE, "source_manifest_sha256": source.manifest_sha256,
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine, "num_threads": 1,
        "receiver_runs": flag.RUNS, "variants": {},
    }
    grid = build_grid(resolve_corners(source.corners), source.temperatures_c,
                      supply_points(source.nominal_supply_v, source.supply_tolerance))
    units = [u for u in powerup.units() if u["kind"] in ("p", "f") and u["id"][2:] in STARTUPS]
    if {u["id"] for u in units} != {f"{step}_{case}" for step in ("p", "f") for case in STARTUPS}:
        raise ValueError("the power-up bench no longer contains the selected step pairs")
    raw_logs = {}
    for name, (pin_pf, _, _) in VARIANTS.items():
        dest = work / name
        dest.mkdir()
        sch = candidate(schematic, name)
        net = derive_netlist.derive(sch, flag.bc.SUBCKT)
        (dest / "detector.sch").write_text(sch)
        (dest / "detector.spice").write_text(net)
        points = grid if name == "feedback" else SCREEN
        print(f"{name}: {len(points)} receiver points, {len(units)} startup transients", flush=True)
        tb, results = run_fixture(dest / "receiver", flag.manifest(pin_pf=pin_pf),
                                  flag.fragment(net, pin_pf=pin_pf), points, pdk, args.jobs)
        data = evidence["variants"][name] = {
            "schematic_sha256": flag.bc.sha256(sch), "detector_sha256": flag.bc.sha256(net),
            "receiver": {
                "nominal_pin_pf": pin_pf,
                "external_pf": {tag: flag.external_pf(total, pin_pf) for tag, total, *_ in flag.RUNS},
                "fragment_sha256": tb.netlist_sha256, "manifest_sha256": tb.manifest_sha256,
                "measurements": {r.point.corner_id: r.measurements for r in results},
                "failures": report.evaluate_checks(tb.checks, results, {}),
            },
            "startup": {},
        }
        for r in results:
            raw_logs[f"{name}-{r.point.corner_id}"] = r.log_path
        if name in ("baseline", "feedback"):
            data["bit"] = test_pulses(dest, net, pin_pf, pdk, args.jobs, raw_logs)
            tb, results = run_fixture(dest / "standby", standby.manifest(), standby.fragment(net),
                                      grid, pdk, args.jobs)
            analysis = report.analyze_grid(tb, grid, results)
            data["standby"] = {
                "fragment_sha256": tb.netlist_sha256, "manifest_sha256": tb.manifest_sha256,
                "failures": analysis["failures"],
                "margin_table": standby_report.summarize({}, results, tb),
            }
            for r in results:
                raw_logs[f"{name}-standby-{r.point.corner_id}"] = r.log_path
        for unit in units:
            grade, path = startup(unit, dest, pdk)
            data["startup"][unit["id"]] = grade
            raw_logs[f"{name}-{unit['id']}"] = path
    evidence["completed_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    if args.record:
        residual.publish_record(args.record, logs, evidence, raw_logs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

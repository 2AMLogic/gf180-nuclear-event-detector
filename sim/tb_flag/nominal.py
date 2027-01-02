"""Run the unmodified design and decision 0004's R_int control at tt, 5 V, 27 C.

python3 -m sim.tb_flag.nominal [--record NEW.json]
The editable design is never the control fixture. Only the two resistor
lengths in scratch copies change; loads, receiver, and grading stay fixed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import re
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint
from sim.harness.pdk import find_pdk
from sim.tb_flag import generate as g

# Calibrated once on the named detector. The control must fail if a new
# capture no longer gives the required widths with these trims.
TRIMS = {"nominal_fixture": 1.01815, "raised_fixture": 1.42558}
CONTROL_RUN = (next(run for run in g.RUNS if run[0] == "long"),)
TARGET_TOLERANCE = 0.001  # in units of the fixed 10 ms nominal


def trimmed(fragment, scale):
    """Scale the series pair's two body lengths in a bench-only copy."""
    for instance in ("XRPINT", "XRNINT"):
        pattern = rf"^({instance} .*? r_length=)([0-9.]+)u(?=\s)"
        fragment, count = re.subn(
            pattern, lambda m: m[1] + f"{float(m[2])*scale:.8g}u", fragment, flags=re.MULTILINE
        )
        if count != 1:
            raise ValueError(f"expected one timing resistor {instance}, found {count}")
    return f"* Control fixture with timing resistor lengths scaled by {scale:g}\n" + fragment


def control_passes(cases):
    nominal, raised = (cases[key] for key in TRIMS)
    if any(c["simulator_status"] != "ok" for c in (nominal, raised)):
        return False
    a, b = nominal["measurements"], raised["measurements"]
    failures = {(f["measurement"], f["kind"]) for f in raised["failures"]}
    return (
        not nominal["failures"]
        and failures == {("wratio_long", "max"), ("resistive_long", "max")}
        and b["rint_mohm"] > a["rint_mohm"]
        and abs(a["wratio_long"] - 1.00) <= TARGET_TOLERANCE
        and abs(b["wratio_long"] - 1.40) <= TARGET_TOLERANCE
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="create a new JSON evidence file")
    args = parser.parse_args(argv)
    try:
        tb = testbench.load(g.HERE)
        detector = g.bc.detector_text()
    except (OSError, ValueError, g.bc.DetectorError) as exc:
        parser.error(str(exc))
    expected = g.files(detector)
    for path, captured in (
        (tb.directory / testbench.MANIFEST_NAME, tb.captured_manifest()),
        (tb.netlist, tb.captured_netlist()),
    ):
        if captured != expected[path].encode("utf-8"):
            parser.error(f"stale input: {path}")

    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        parser.error(toolchain.format_drifts(drifts))

    (g.HERE / "_build").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="nominal-", dir=g.HERE / "_build"))
    print(f"Decks and raw logs: {work}", file=sys.stderr)
    point = PvtPoint(CORNERS["tt"], 27, 5.0)
    control = g.manifest(CONTROL_RUN)
    control_manifest = (json.dumps(control, indent=2) + "\n").encode("utf-8")
    git = report.git_provenance(g.HERE.parents[1])
    cases = {}
    for name, scale in (("design", 1.0), *TRIMS.items()):
        run_dir = work / name
        bench = tb
        if name != "design":
            bench = replace(
                tb,
                netlist_bytes=trimmed(tb.captured_netlist().decode("utf-8"), scale).encode("utf-8"),
                manifest_bytes=control_manifest,
                analyses=tuple(control["analyses"]), measure=control["measure"], checks=control["checks"],
            )
        testbench.freeze(bench, run_dir / "frozen")
        result = runner.run_point(bench, pdk, point, run_dir, num_threads=1)
        failures = report.evaluate_checks(bench.checks, [result], {})
        cases[name] = {
            "resistor_length_scale": scale,
            "fragment_sha256": bench.netlist_sha256,
            "simulator_status": result.status,
            "diagnostic": result.message,
            "measurements": result.measurements,
            "failures": failures,
            "verdict": ("error" if result.status != "ok" else "fail" if failures else "pass"),
        }
    passed = control_passes(cases)
    evidence = {
        "scope": "One nominal design point and two 10 nF resistor-control fixtures.",
        "git": git,
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "point": point.as_dict(),
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine,
        "detector_sha256": g.bc.sha256(detector),
        "manifest_sha256": tb.manifest_sha256,
        "width_checker": tb.checks["wratio_long"],
        "control_target_tolerance": TARGET_TOLERANCE,
        "cases": cases,
        "negative_control_passed": passed,
    }
    text = json.dumps(evidence, indent=2, allow_nan=False) + "\n"
    if args.record:
        args.record.parent.mkdir(parents=True, exist_ok=True)
        with args.record.open("x", encoding="utf-8") as fp:
            fp.write(text)
    print(text, end="")
    return 0 if passed and cases["design"]["simulator_status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())

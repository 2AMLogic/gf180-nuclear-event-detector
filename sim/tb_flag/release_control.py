"""Negative control for the row 4 release checker (issues #118, #154).

python3 -m sim.tb_flag.release_control [--record NEW.json]

Four cases at one PVT point, one ngspice process each, all graded by the
manifest's own checks (receiver thresholds and width limits unchanged):

- ``bench``: the committed fixture. FLAG must release at 10 nF and stay at or
  above 0.7 VDD to the 20 ms observation end.
- ``timer_clamped``: 500 kOhm from CSET to ground holds the 1 uA timing ramp
  below the 1 V reference, so FLAG asserts and can never release. Independent
  of any solver setting.
- ``late_reassert``: a switch pulls FLAG low at 15 ms, after a good release,
  and holds it there. Independent of any solver setting.
- ``default_reltol``: the 10 nF run at ngspice's default reltol 1e-3. Reported,
  not required.

The verdict is the first three: the bench is accepted by ``released_long`` and
each injected fault asserts and is rejected by it. A case that did not
simulate, did not assert or stopped before 20 ms is ungraded and meets neither
requirement. A failure of another check is not a rejection.

``default_reltol`` takes no part in the verdict. Whether that run leaves the
latch at its balance point depends on the solver's step sequence, which any
change to the circuit moves: it stuck on the detector before the latch
pull-down RQPD and releases on the one with it (issue #154). Its outcome,
measurements and failures are recorded beside the others.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint
from sim.harness.pdk import find_pdk
from sim.tb_flag import generate as g

POINT = ("ff", -40, 4.5)
CLAMP = "rclamp cset 0 500k"
REASSERT = ("vlate late 0 PWL(0 0 15m 0 15.001m 1)\n"
            "slate flag 0 late 0 swlate\n"
            ".model swlate sw vt=0.5 vh=0 ron=10 roff=1e15")
# The 10 pF run precedes the 10 nF one, as in the grid.
RUNS = tuple(run for run in g.RUNS if run[0] in ("short", "long"))
RELEASED, REJECTED, UNGRADED = "released", "rejected", "ungraded"
# name: (extra netlist line, reltol of the 10 nF run, outcome the verdict
# requires; None for a reported observation)
CASES = {"bench": (None, g.LONG_RELTOL, RELEASED),
         "timer_clamped": (CLAMP, g.LONG_RELTOL, REJECTED),
         "late_reassert": (REASSERT, g.LONG_RELTOL, REJECTED),
         "default_reltol": (None, "1e-3", None)}


def outcome(case):
    """How ``released_long`` graded one case's 10 nF trace.

    ``released``: it simulated, FLAG asserted, the run reached its 20 ms end
    and the check passed. ``rejected``: the same, and the check's own limit
    refused the measured value. ``ungraded``: anything else, such as a
    simulator error, a missing measurement, no assertion or a short run.
    Failures of the remaining checks (``residual_short`` among them) do not
    change the outcome and stay in the case's failure list.
    """
    measured = case["measurements"]
    if (case["simulator_status"] != "ok"
            or any(f"{name}_long" not in measured for name in ("asserted", "released", "lasttime"))
            or measured["asserted_long"] < 0):
        return UNGRADED
    failed = {failure["measurement"] for failure in case["failures"]}
    if "lasttime_long" in failed:
        return UNGRADED
    return REJECTED if "released_long" in failed else RELEASED


def control_passes(cases):
    """The bench is accepted and every injected fault is rejected."""
    return all(outcome(cases[name]) == required
               for name, (_, _, required) in CASES.items() if required is not None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="create a new JSON evidence file")
    args = parser.parse_args(argv)
    try:
        tb = testbench.load(g.HERE)
        detector = g.bc.detector_text()
    except (OSError, ValueError, g.bc.DetectorError) as exc:
        parser.error(str(exc))
    # The record names the detector, the bench manifest and its release check, so
    # both captured files must be the ones derived from the committed detector.
    expected = g.files(detector)
    for path, captured in (
        (tb.directory / testbench.MANIFEST_NAME, tb.captured_manifest()),
        (tb.netlist, tb.captured_netlist()),
    ):
        if captured != expected[path].encode("utf-8"):
            parser.error(f"stale input: {path}")
    fragment = tb.captured_netlist().decode("utf-8")
    pdk = find_pdk()
    engine = runner.ngspice_version()
    python = platform.python_version()
    drifts = toolchain.check(pdk.version, engine, python)
    if drifts:
        parser.error(toolchain.format_drifts(drifts))
    (g.HERE / "_build").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="release-", dir=g.HERE / "_build"))
    print(f"Decks and raw logs: {work}", file=sys.stderr)
    point = PvtPoint(CORNERS[POINT[0]], POINT[1], POINT[2])
    cases = {}
    for name, (extra, reltol, required) in CASES.items():
        manifest = g.manifest(RUNS, long_reltol=reltol)
        text = fragment if extra is None else f"{fragment}{extra}\n"
        bench = replace(
            tb, netlist_bytes=text.encode("utf-8"),
            manifest_bytes=(json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
            analyses=tuple(manifest["analyses"]), measure=manifest["measure"],
            checks=manifest["checks"],
        )
        testbench.freeze(bench, work / name / "frozen")
        result = runner.run_point(bench, pdk, point, work / name, num_threads=1, timeout_s=3000)
        case = {
            "extra_netlist_line": extra,
            "long_reltol": reltol,
            "fragment_sha256": bench.netlist_sha256,
            "manifest_sha256": bench.manifest_sha256,
            "simulator_status": result.status,
            "diagnostic": result.message,
            "measurements": result.measurements,
            "failures": report.evaluate_checks(bench.checks, [result], {}),
        }
        cases[name] = {**case, "required_outcome": required, "outcome": outcome(case)}
        print(f"{name}: {cases[name]['outcome']} "
              f"({'required ' + required if required else 'reported, not required'})",
              file=sys.stderr)
    passed = control_passes(cases)
    evidence = {
        "scope": "Release-checker negative control at one PVT point.",
        "git": report.git_provenance(g.HERE.parents[1]),
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "point": point.as_dict(),
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine, "python": python,
        "detector_sha256": g.bc.sha256(detector),
        "fixture_sha256": tb.netlist_sha256,
        "bench_manifest_sha256": tb.manifest_sha256,
        "runs": [{"tag": tag, "total_pf": total, "max_step": step, "stop_s": stop}
                 for tag, total, step, stop in RUNS],
        "solver_options": list(tb.options),
        "bench_long_reltol": g.LONG_RELTOL,
        "release_checker": tb.checks["released_long"],
        "cases": cases,
        "negative_control_passed": passed,
    }
    text = json.dumps(evidence, indent=2, allow_nan=False) + "\n"
    if args.record:
        with args.record.open("x", encoding="utf-8") as fp:
            fp.write(text)
    print(text, end="")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

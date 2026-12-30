"""Negative control for the row 4 release checker (issue #118).

python3 -m sim.tb_flag.release_control [--record NEW.json]

Three cases at one PVT point, one ngspice process each, all graded by the
manifest's own checks (receiver thresholds and width limits unchanged):

- ``bench``: the committed fixture. FLAG must release at 10 nF.
- ``timer_clamped``: 500 kOhm from CSET to ground holds the 1 uA timing ramp
  below the 1 V reference, so FLAG asserts and can never release. Independent
  of any solver setting.
- ``late_reassert``: a switch pulls FLAG low at 15 ms, after a good release,
  and holds it there. Independent of any solver setting.
- ``default_reltol``: the 10 nF run at ngspice's default reltol 1e-3, the
  retained failing condition at this point.

The last three must assert and be rejected by ``released_long``.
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
from unittest.mock import patch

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
# name: (extra netlist line, reltol of the 10 nF run)
CASES = {"bench": (None, g.LONG_RELTOL), "timer_clamped": (CLAMP, g.LONG_RELTOL),
         "late_reassert": (REASSERT, g.LONG_RELTOL),
         "default_reltol": (None, "1e-3")}


def rejected(case):
    """True when the trace asserted and the release check refused it."""
    failed = {failure["measurement"] for failure in case["failures"]}
    return (case["simulator_status"] == "ok" and case["measurements"]["asserted_long"] >= 0
            and "released_long" in failed)


def control_passes(cases):
    bench = cases["bench"]
    failed = {failure["measurement"] for failure in bench["failures"]}
    return (bench["simulator_status"] == "ok" and bench["measurements"]["asserted_long"] >= 0
            and "released_long" not in failed
            and rejected(cases["timer_clamped"]) and rejected(cases["late_reassert"])
            and rejected(cases["default_reltol"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="create a new JSON evidence file")
    args = parser.parse_args(argv)
    tb = testbench.load(g.HERE)
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        parser.error(toolchain.format_drifts(drifts))
    (g.HERE / "_build").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="release-", dir=g.HERE / "_build"))
    print(f"Decks and raw logs: {work}", file=sys.stderr)
    point = PvtPoint(CORNERS[POINT[0]], POINT[1], POINT[2])
    fragment = tb.captured_netlist().decode("utf-8")
    cases = {}
    for name, (extra, reltol) in CASES.items():
        with patch.object(g, "LONG_RELTOL", reltol):
            manifest = g.manifest(RUNS)
        text = fragment if extra is None else f"{fragment}{extra}\n"
        bench = replace(
            tb, netlist_bytes=text.encode("utf-8"),
            manifest_bytes=(json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
            analyses=tuple(manifest["analyses"]), measure=manifest["measure"],
            checks=manifest["checks"],
        )
        testbench.freeze(bench, work / name / "frozen")
        result = runner.run_point(bench, pdk, point, work / name, num_threads=1, timeout_s=3000)
        cases[name] = {
            "extra_netlist_line": extra,
            "long_reltol": reltol,
            "fragment_sha256": bench.netlist_sha256,
            "simulator_status": result.status,
            "diagnostic": result.message,
            "measurements": result.measurements,
            "failures": report.evaluate_checks(bench.checks, [result], {}),
        }
    passed = control_passes(cases)
    evidence = {
        "scope": "Release-checker negative control at one PVT point.",
        "git": report.git_provenance(g.HERE.parents[1]),
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "point": point.as_dict(),
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine,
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

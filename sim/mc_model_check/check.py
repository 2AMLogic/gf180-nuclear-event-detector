"""Grade the variation-source model check (spec/target-spec.md, Statistical
verification) from ``klt sim`` Monte Carlo reports.

This is a check of the model setup. It says nothing about the detector.

``klt yield`` grades each sample against a min/max limit, so it cannot express
"this voltage must differ between seeds"; this checker does that instead.

Usage, from the repository root::

    python3 -m sim.mc_model_check.check RECORD_DIR

``RECORD_DIR`` holds ``both_off.json``, ``global_only.json``,
``mismatch_only.json``, ``both_on.json`` and ``replay.json`` (a second run of
the ``both_on`` request). Exit 0 pass, 1 a failed requirement, 2 unreadable
input.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

from .generate import CASES, HERE, PDK_STAMP_SHA256, SEEDS, TEMPERATURE_C, request

# One tolerance for "repeats", "agrees" and "varies". It applies to v_gate1,
# v_gate2, v_gate_diff and v_res, in volts.
TOLERANCE_V = 1e-6

VOLTAGES = ("v_gate1", "v_gate2", "v_gate_diff", "v_res")

# case -> requirements. "repeats"/"varies": peak-to-peak range over the seeds
# is at most / above the tolerance. "agrees": |matched-pair difference| is at
# most the tolerance in every sample. The first three rows are the spec's; the
# both_on row is a sanity check on the joint setup.
REQUIREMENTS = {
    "both_off": [("repeats", name) for name in VOLTAGES] + [("agrees", "v_gate_diff")],
    "global_only": [
        ("varies", "v_gate1"),
        ("varies", "v_gate2"),
        ("varies", "v_res"),
        ("agrees", "v_gate_diff"),
    ],
    "mismatch_only": [("varies", "v_gate_diff")],
    "both_on": [("varies", name) for name in VOLTAGES],
}


class InputError(Exception):
    """A report is missing or is not the run this checker grades."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(report: dict, case: str) -> None:
    """Refuse a report that is not a fleet run of the committed ``case`` request.

    The report does not name the model sections; they are fixed by the
    committed request, which the tests hold to ``generate.py``.
    """
    env = report.get("environment") or {}
    if env.get("netlist_sha256") != _sha256(HERE / f"{case}.spice"):
        raise InputError(f"netlist digest is not that of {case}.spice")
    closure = {entry.get("sha256") for entry in env.get("netlist_closure") or []}
    if _sha256(HERE / "circuit.spice") not in closure:
        raise InputError("netlist closure does not hold the committed circuit.spice")
    wanted = request(case)["monte_carlo"]
    seen = env.get("monte_carlo") or {}
    for key, value in wanted.items():
        if seen.get(key) != value:
            raise InputError(f"monte_carlo.{key} is {seen.get(key)!r}, not {value!r}")
    worker = (env.get("remote") or {}).get("worker_environment") or {}
    pdk = worker.get("pdk") or {}
    if pdk.get("stamp_scheme") != "sources-sha256":
        raise InputError(
            f"worker PDK stamp scheme is {pdk.get('stamp_scheme')!r} "
            f"(capture {worker.get('capture')!r}), not 'sources-sha256'"
        )
    stamp = pdk.get("stamp_sha256")
    if stamp != PDK_STAMP_SHA256:
        raise InputError(f"worker PDK stamp {stamp!r} is not the pinned revision")
    for corner in report.get("corners") or []:
        where = (corner.get("process"), corner.get("temperature_c"))
        if where != ("joint", TEMPERATURE_C):
            raise InputError(f"corner {where} is not the requested one")


def check_same_setup(reports: dict[str, dict]) -> None:
    """All runs read the same model files, and the replay is a second job."""
    for key in ("models_lib_sha256", "models_param_file_sha256"):
        seen = {(r["environment"]).get(key) for r in reports.values()}
        if len(seen) != 1 or None in seen:
            raise InputError(f"{key} differs between runs or is missing: {seen}")
    jobs = [
        reports[name]["environment"]["remote"].get("job_id")
        for name in ("both_on", "replay")
    ]
    if None in jobs or jobs[0] == jobs[1]:
        raise InputError(f"replay is not a second job: job ids {jobs}")


def samples(report: dict) -> dict[int, dict[str, float]]:
    """``{seed: {measurement: value}}``; refuses anything incomplete."""
    out: dict[int, dict[str, float]] = {}
    for corner in report.get("corners") or []:
        draw = corner.get("monte_carlo") or {}
        seed = draw.get("seed")
        if not isinstance(seed, int):
            raise InputError(f"corner row is not a Monte Carlo sample: seed {seed!r}")
        if corner.get("status") != "pass":
            raise InputError(f"seed {seed}: corner status {corner.get('status')!r}")
        values = {m["name"]: m["value"] for m in corner["measurements"]}
        for name in (*VOLTAGES, "sw_global", "sw_mismatch"):
            value = values.get(name)
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                raise InputError(f"seed {seed}: {name} is {value!r}")
        if seed in out:
            raise InputError(f"seed {seed} appears twice")
        out[seed] = values
    if sorted(out) != SEEDS:
        raise InputError(f"seeds {sorted(out)} are not the fixed list {SEEDS}")
    return out


def observed(run: dict[int, dict[str, float]]) -> dict[str, tuple[float, float]]:
    """``{voltage: (min, max)}`` over the seeds."""
    return {
        name: (min(v[name] for v in run.values()), max(v[name] for v in run.values()))
        for name in VOLTAGES
    }


def grade(case: str, run: dict[int, dict[str, float]]) -> list[str]:
    """Failures of the ``case`` voltage requirements on ``run``; empty = pass."""
    ranges = observed(run)
    failures = []
    for kind, name in REQUIREMENTS[case]:
        low, high = ranges[name]
        if kind == "repeats" and not high - low <= TOLERANCE_V:
            failures.append(f"{case}: {name} must repeat, range {high - low:.3g} V")
        elif kind == "varies" and not high - low > TOLERANCE_V:
            failures.append(f"{case}: {name} must vary, range {high - low:.3g} V")
        elif kind == "agrees":
            worst = max(abs(low), abs(high))
            if not worst <= TOLERANCE_V:
                failures.append(f"{case}: {name} must be zero, reached {worst:.3g} V")
    return failures


def grade_switches(case: str, run: dict[int, dict[str, float]]) -> list[str]:
    """The switch values ngspice evaluated must be the ones the case declares."""
    failures = []
    for name, wanted in zip(("sw_global", "sw_mismatch"), CASES[case]):
        seen = sorted({v[name] for v in run.values()})
        if not all(abs(value - wanted) <= TOLERANCE_V for value in seen):
            failures.append(f"{case}: {name} evaluated to {seen}, not {wanted}")
    return failures


def replay_deviation(first: dict, second: dict) -> float:
    """Largest voltage difference between two runs, seed by seed."""
    return max(abs(first[s][n] - second[s][n]) for s in first for n in VOLTAGES)


def check(runs: dict[str, dict]) -> list[str]:
    """All failures over ``{case: samples}`` plus ``runs["replay"]``."""
    failures = []
    for case in CASES:
        failures += grade_switches(case, runs[case]) + grade(case, runs[case])
    failures += grade_switches("both_on", runs["replay"])
    deviation = replay_deviation(runs["both_on"], runs["replay"])
    if not deviation <= TOLERANCE_V:
        failures.append(f"replay: deviates by {deviation:.3g} V from both_on")
    return failures


def load(record_dir: Path) -> dict[str, dict]:
    runs = {}
    reports = {}
    for case in (*CASES, "replay"):
        path = record_dir / f"{case}.json"
        try:
            reports[case] = json.loads(path.read_text())
            bind(reports[case], "both_on" if case == "replay" else case)
            runs[case] = samples(reports[case])
        except (OSError, ValueError, KeyError, InputError) as exc:
            raise InputError(f"{path}: {exc}") from exc
    check_same_setup(reports)
    return runs


def resistor_has_local_term(runs: dict[str, dict]) -> bool:
    low, high = observed(runs["mismatch_only"])["v_res"]
    return high - low > TOLERANCE_V


def summary(runs: dict[str, dict]) -> str:
    lines = [
        "| case | quantity | min (V) | max (V) | max - min (V) |",
        "|---|---|---|---|---|",
    ]
    for case, run in runs.items():
        for name, (low, high) in observed(run).items():
            lines.append(f"| {case} | {name} | {low:.9f} | {high:.9f} | {high - low:.3g} |")
    off = max(high - low for low, high in observed(runs["both_off"]).values())
    lines += [
        "",
        f"Tolerance: {TOLERANCE_V:g} V. Largest range with both switches off: {off:.3g} V.",
        "Largest replay deviation: "
        f"{replay_deviation(runs['both_on'], runs['replay']):.3g} V.",
    ]
    if not resistor_has_local_term(runs):
        lines.append(
            "Resistor local variation: NONE (v_res repeats with mismatch only). "
            "It is not covered; see spec/decisions/0004-flag-output.md."
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python3 -m sim.mc_model_check.check RECORD_DIR", file=sys.stderr)
        return 2
    try:
        runs = load(Path(argv[0]))
    except InputError as exc:
        print(f"UNREADABLE: {exc}", file=sys.stderr)
        return 2
    print(summary(runs))
    failures = check(runs)
    for failure in failures:
        print(f"FAIL: {failure}")
    print("\nResult: " + ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

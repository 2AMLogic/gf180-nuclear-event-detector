"""Run the two acquisition grids and matched nominal fixtures for decision 0005."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import tempfile
from collections import Counter
from pathlib import Path

from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint, build_grid
from sim.harness.fleet import FleetError, run_grid_fleet
from sim.harness.pdk import find_pdk
from sim.tb_bit import generate as g
from sim.tb_bit.grade import case_rows, current_budgets, grade, status

NOMINAL = PvtPoint(CORNERS["tt"], 27, 5.0)
WIDTH_PROBE = PvtPoint(CORNERS["ss"], 125, 5.5)


def dump(path, value):
    with path.open("x", encoding="utf-8") as out:
        json.dump(value, out, indent=2, allow_nan=False)
        out.write("\n")


def simulate(stage, detector, points, root, scratch, pdk, fleet, budgets=None):
    """Freeze and execute exactly one generated fixture per PVT point."""
    inputs = scratch / stage
    inputs.mkdir()
    spreads = {k: b["stress_s"] for k, b in (budgets or {}).items()}
    accuracies = {k: b["stress_a"] for k, b in (budgets or {}).items()}
    dump(inputs / "tb.json", g.manifest(stage, spreads, accuracies))
    (inputs / "tb_bit.spice").write_text(g.fragment(stage, detector))
    tb = testbench.load(inputs)
    dest = root / stage
    testbench.freeze(tb, dest / "frozen")
    provenance = {"manifest_sha256": tb.manifest_sha256, "fragment_sha256": tb.netlist_sha256}
    print(f"{stage}: {len(points)} point(s)", flush=True)
    if fleet:
        acquisition = run_grid_fleet(
            tb, pdk, points, dest, max_workers=8, max_units_per_job=8, timeout_s=900
        )
        provenance["fleet"] = acquisition.provenance
        results = acquisition.results
    else:
        results = [runner.run_point(tb, pdk, point, dest, num_threads=1) for point in points]
    provenance["units"] = {
        r.point.corner_id: {"simulator_status": r.status, "seconds": r.seconds, "diagnostic": r.message}
        for r in results
    }
    return case_rows(stage, points, results), provenance


def description(row):
    return f"{row['stage']} / {row['point']} / {row['setting']} / {row['case']}"


def counts(rows):
    totals = Counter(map(status, rows))
    return ", ".join(f"{totals[label]} {label}" for label in ("pass", "fail", "error"))


def fmt(value, scale=1):
    return "—" if value is None else f"{value * scale:.6g}"


def render(record, record_id):
    rows = record["rows"]
    normal_and_stress = [r for r in rows if r["stage"] in ("normal", "stress")]
    lines = [
        f"# Built-in TEST · {record_id}",
        "",
        f"**{record['scope']}** · **{record['verdict'].upper()}**",
        "",
        (
            f"Detector SHA-256 `{record['detector_sha256']}`. "
            f"PDK `{record['pdk']}` (`{record['variant']}`)."
        ),
        f"Commit `{record['git']['commit']}`. Engine {record['engine']}.",
        (
            f"[Frozen inputs, decks and logs](../corners/{record_id}/) · "
            f"[All measured values, signed margins, hashes and job identities](../corners/{record_id}/result.json)."
        ),
        "",
        (
            "The 0–VDD TEST edges take 2 ns. Baseline TEST is active from 2 to 7 µs. "
            "The delivered current is the mean at 5.75–6.75 µs. The stress clamp also bounds "
            "the positive peak during turn-on. Both statistical switches are zero."
        ),
        "",
        (
            "The target budget a = s = 0.25 gives k ≥ 2.083333, rounded to 2.1. "
            "The design uses k = 2.8. The measured floor uses the independent worst absolute "
            "threshold error and current deviation at each programming endpoint."
        ),
        "",
        "| Setting | Signed deviation range | s | a | Measured k floor | k margin | Stress s / a | All normal currents and trips measured |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for setting, b in record["budgets"].items():
        lines.append(
            f"| {setting} | {fmt(b['min_dev'])} to {fmt(b['max_dev'])} | "
            f"{fmt(b['s'])} | {fmt(b['a'])} | {fmt(b['k_floor'])} | "
            f"{fmt(b['floor_margin'])} | {fmt(b['stress_s'])} / {fmt(b['stress_a'])} | {'yes' if b['complete'] else 'partial'} |"
        )
    for stage, meta in record["stages"].items():
        group = [r for r in rows if r["stage"] == stage]
        lines.append(f"\n- {stage} ({len(group)} cases) — {counts(group)}.")
        if meta.get("fleet"):
            lines.append(
                f"  Fleet job(s) `{meta['fleet']['job_id']}`, {meta['fleet']['engine_version']}."
            )
    lines.extend(
        ["", "## Limiting cases", "", "| Check | Worst signed margin | Case |", "|---|---:|---|"]
    )
    worst = {}
    for row in normal_and_stress:
        for check, margin in row["margins"].items():
            if check not in worst or margin < worst[check][0]:
                worst[check] = (margin, row)
    for label, (margin, row) in worst.items():
        lines.append(f"| {label} | {margin:+.6g} | {description(row)} |")
    timed = [r for r in normal_and_stress if "step_ns" in r]
    if timed:
        lines.extend(
            [
                "",
                (
                    f"Largest solver step through the 200 ns response interval was "
                    f"{max(r['step_ns'] for r in timed):.4g} ns."
                ),
            ]
        )
    lines.extend(
        [
            "",
            "## Normal and stressed receiver measurements",
            "",
            (
                "u10 = 10 µA / 100 kΩ, m1 = 1 mA / 1 kΩ. Short and long are 10 pF and 10 nF. "
                "Limits are ≥1.25 × rising trip, ≤200 ns delay, ≤1 V low, release to ≥0.7 VDD "
                "and widths of 7–13 µs or 7–13 ms. A dash marks an unavailable crossing."
            ),
            "",
            (
                "| Case | I inj (µA) | I inj / set | Signed deviation¹ | I rise (µA) | "
                "I inj / rise | Delay (ns) | Width (µs) | Low (V) | Released | Result |"
            ),
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in normal_and_stress:
        captured = row.get("bracket_ns", -1) > 0
        fields = [
            description(row),
            fmt(row.get("inj"), 1e6),
            fmt(row.get("k_delivered")),
            fmt(row.get("deviation")),
            fmt(row.get("rise"), 1e6),
            fmt(row.get("overdrive")),
            fmt(row["delay_ns"] if captured else None),
            fmt(row.get("width_us") or None),
            fmt(row["vol"] if captured else None),
            fmt(row.get("released")),
            ", ".join(row["errors"] + row["misses"]) or "pass",
        ]
        lines.append("| " + " | ".join(fields) + " |")
    lines += [
        "",
        "¹ Relative to k = 2.8. Only native TEST contributes to the spread.",
        "",
        "## Nominal stimulus observations",
        "",
        (
            "The 10 pF fixture sees TEST at 2–2.1, 32–33 and 62–94 µs in one transient. "
            "Pulses count all falling VIL crossings through 30, 60 and 120 µs respectively. "
            "The disconnected injection branch uses the same 2–7 µs TEST stimulus as the connected baseline."
        ),
        "",
        (
            "| Setting / case | TEST 50% (µs) | FLAG falls | First delay (ns) | "
            "First width (µs) | FLAG / VDD at TEST release | Released to VIH | Peak abs branch current (µA) | Initial / fixture checks |"
        ),
        "|---|---:|---:|---:|---:|---:|---|---:|---|",
    ]
    for row in rows:
        if row["stage"] not in ("characterize", "disconnected"):
            continue
        fields = [
            f"{row['setting']} / {row['case'] if row['stage'] == 'characterize' else 'disconnected'}",
            fmt(row.get("edge"), 1e6),
            fmt(row.get("pulses")),
            fmt(row.get("delay_ns") if row.get("bracket_ns", -1) > 0 else None),
            fmt(row.get("width_us") or None),
            fmt(row.get("flag_at_off")),
            fmt(row.get("released") if row.get("pulses") else None),
            fmt(row.get("absmax"), 1e6),
            ", ".join(row["errors"] + row["misses"]) or "pass",
        ]
        lines.append("| " + " | ".join(fields) + " |")
    lines += [
        "",
        (
            "Row 5 still needs joint-population TEST at the row 2 conditions (#110) and "
            "inactive TEST under the row 6 immunity stimuli. Startup is tracked in #100. "
            "The earlier row 4 slow-corner width misses (#96, #105) used detector "
            "`71382243…d7287`."
        ),
        "",
    ]
    return "\n".join(lines)


def run(mode, save_record):
    fleet = mode == "grid"
    detector = g.bc.detector_text()
    if any(path.read_bytes() != text.encode() for path, text in g.files(detector).items()):
        raise ValueError("stale native fixture: run python3 sim/tb_bit/generate.py")
    pdk = find_pdk()
    pins = toolchain.load_pins()
    engine = "worker versions listed per stage" if fleet else runner.ngspice_version()
    host_pins = dict(pins)
    if fleet:
        host_pins.pop("ngspice_min_major", None)  # checked by fleet.check_provenance
    drift = toolchain.check(pdk.version, engine, platform.python_version(), host_pins)
    if drift:
        raise ValueError(toolchain.format_drifts(drift))
    git = report.git_provenance(g.ROOT)
    build = g.HERE / "_build"
    build.mkdir(exist_ok=True)
    scratch = Path(tempfile.mkdtemp(dir=build))
    if save_record:
        record_id, dest = report.reserve_record_id(g.ROOT, g.HERE, git=git)
    else:
        record_id, dest = "scratch", scratch / "results"
    print(f"Evidence directory {dest}", flush=True)
    grid = (
        build_grid(list(CORNERS.values()), [-40, 27, 125], [4.5, 5.0, 5.5])
        if fleet
        else [NOMINAL, WIDTH_PROBE]
    )
    stages = {}
    rows, stages["normal"] = simulate("normal", detector, grid, dest, scratch, pdk, fleet)
    budgets = current_budgets(rows)
    for row in rows:
        grade(row, budgets)
    connected = {(r["point"], r["setting"]): r for r in rows if r["case"] == "short"}
    for stage in ("stress", "characterize", "disconnected"):
        points = grid if stage == "stress" else [NOMINAL]
        cases, stages[stage] = simulate(stage, detector, points, dest, scratch, pdk, fleet, budgets)
        for row in cases:
            grade(row, budgets, connected.get((row["point"], row["setting"])))
        rows.extend(cases)
    states = {status(row) for row in rows}
    verdict = "error" if "error" in states else "fail" if "fail" in states else "pass"
    record = {
        "scope": "45-point deterministic fleet grid"
        if fleet
        else "Two-point local probe (tt / 27 °C / 5 V and ss / 125 °C / 5.5 V)",
        "verdict": verdict,
        "git": git,
        "detector_sha256": g.bc.sha256(detector),
        "engine": engine,
        "pdk": pdk.version,
        "variant": pdk.variant,
        "pins": pins,
        "bench_sha256": {
            name: hashlib.sha256((g.HERE / name).read_bytes()).hexdigest()
            for name in ("generate.py", "grade.py", "run.py")
        },
        "stages": stages,
        "budgets": budgets,
        "rows": rows,
    }
    dump(dest / "result.json", record)
    if save_record:
        directory = g.HERE / "records"
        directory.mkdir(exist_ok=True)
        path = directory / f"{record_id}.md"
        with path.open("x") as out:
            out.write(render(record, record_id))
        report.finalize_bundle(dest)
        print(path)
    print(f"{record['scope']}: {verdict} ({counts(rows)})")
    return int(verdict != "pass")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["probe", "grid"])
    parser.add_argument(
        "--record", action="store_true", help="append a record and retain its inputs and logs"
    )
    args = parser.parse_args()
    try:
        return run(args.mode, args.record)
    except (FleetError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"tb_bit: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

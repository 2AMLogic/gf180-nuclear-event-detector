"""Prepare, run and grade the row 3 batch grid, or exercise one nominal PVT point."""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import platform
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from sim.harness import runner, testbench, toolchain
from sim.harness.report import format_record_id, git_provenance
from sim.harness.pdk import find_pdk
from sim.tb_response import decks, measure
from sim.tb_response.provenance import digest, unit_passed, worker_coverage

OP_BENCH = testbench.Testbench(decks.HERE, "tb_response", decks.bc.DETECTOR,
                               measure={k: k for k in decks.OP_VALUES})


def request(cases, nominal):
    return {
        "backend": "local" if nominal else "batch",
        "models": {"pdk": "gf180mcuD"},
        "decks": [{"id": c.id, "deck": f"decks/{c.id}.spice", "outputs": ["wave.txt"],
                   "timeout_s": 120} for c in cases],
        "options": {"max_workers": 8},
        "batch": {"job_timeout_s": 3480, "max_units_per_job": 72,
                  "max_concurrent_jobs": 4, "capacity_wait_s": 600},
    }


def prepare(work, cases, detector, pdk, nominal):
    # A new directory is also the boundary between attempts. A partial
    # preparation cannot silently inherit logs or a report from an earlier run.
    work.mkdir(parents=True, exist_ok=False)
    (work / "decks").mkdir()
    for case in cases:
        (work / "decks" / f"{case.id}.spice").write_text(decks.deck(case, detector, pdk))
    (work / "request.json").write_text(json.dumps(request(cases, nominal), indent=2) + "\n")


def verify_inputs(work, cases, detector, pdk, nominal):
    if json.loads((work / "request.json").read_bytes()) != request(cases, nominal):
        raise ValueError("request differs from current matrix")
    for case in cases:
        path = work / "decks" / f"{case.id}.spice"
        if path.read_bytes() != decks.deck(case, detector, pdk).encode():
            raise ValueError(f"{case.id}: prepared deck differs from the current design or trip")


def simulate(work, pdk, nominal, resume=False):
    args = ["klt", "sim", "request.json", "--backend", "local" if nominal else "batch",
            "--format", "json", "--report-out", "report.json", "-o", "out"]
    if not nominal:
        args += ["--wait-for-capacity", "600"]
    if resume:
        # KLT replaces report.json on each attempt, including partial runs.
        previous = work / "report.json"
        if previous.is_file():
            raw = previous.read_bytes()
            if json.loads(raw).get("units"):
                origins = work / "origin-reports"
                origins.mkdir(exist_ok=True)
                (origins / f"{digest(raw)}.json").write_bytes(raw)
        args.append("--resume")
    # On a local nominal run ngspice resolves the same $PDK_ROOT includes as a worker.
    env = os.environ.copy()
    if nominal:
        env["PDK_ROOT"] = str(pdk.path.parent)
    with (work / "klt.stdout").open("w") as f:
        subprocess.run(args, cwd=work, env=env, stdout=f, check=True)


def read_case(case, work, unit):
    uid = case.id
    if not unit_passed(unit):
        raise ValueError(f"{uid}: incomplete klt unit")
    deck_sha = digest((work / "decks" / f"{uid}.spice").read_bytes())
    directory = work / "out" / uid
    completion = json.loads((directory / "unit.json").read_bytes())
    if (deck_sha != unit["deck_sha256"] or deck_sha != completion["key"]["deck_sha256"]
            or completion["result"]["id"] != uid):
        raise ValueError(f"{uid}: worker deck differs from the prepared deck")
    wave = (directory / "wave.txt").read_bytes()
    wave_sha = digest(wave)
    worker_sha = (unit.get("output_sha256") or {}).get("wave.txt")
    if completion["output_sha256"]["wave.txt"] != wave_sha or (worker_sha and worker_sha != wave_sha):
        raise ValueError(f"{uid}: waveform differs from the completion record")
    streams = []
    for name in ("stdout", "stderr"):
        data = (directory / f"{name}.bin").read_bytes()
        for source in (unit, completion):
            expected = source.get(f"{name}_sha256")
            if expected and expected != digest(data):
                raise ValueError(f"{uid}: {name} checksum mismatch")
        streams.append(data.decode(errors="replace"))
    result = runner.classify_output(OP_BENCH, case.point, "\n".join(streams), unit["exit_code"],
                                    unit["duration_s"], deck=unit["deck"], log="stdout.bin",
                                    deck_path=None, log_path=None)
    if result.status != "ok":
        raise ValueError(f"{uid}: {result.message}")
    rows = [list(map(float, line.split())) for line in wave.splitlines()]
    return dict(measure.grade(case, rows, result.measurements),
                deck_sha256=deck_sha, wave_sha256=wave_sha)


def summarize(cases, rows):
    primary = [c for c in cases if c.kind == "primary"]
    counts = Counter(rows[c.id]["verdict"] for c in primary)
    controls = {c.id: rows[c.id]["verdict"] for c in cases if c.kind == "control"}
    disagreements = {}
    for c in primary:
        a = rows[c.id]
        b = rows[c.id.removesuffix("_primary") + "_half"]
        if (a["verdict"], a["reason"]) != (b["verdict"], b["reason"]):
            disagreements[c.id] = [a["verdict"] + " " + a["reason"], b["verdict"] + " " + b["reason"]]

    captured = [rows[c.id] for c in primary if rows[c.id]["verdict"] in ("on time", "late")]
    worst = max(captured, key=lambda r: r["delay_s"], default=None)
    # Exercise the exact same checker with a valid 10 us output arriving 1 ns late.
    fixture = dict(idle_min_v=5.0, asserted_s=201e-9, released_to_vih_s=10.4e-6,
                   pulse_low_v=0.1, width_s=10e-6)
    checker, _ = measure.verdict(fixture, 0.0, 5.0)
    state = "pass" if counts["on time"] == len(primary) else "fail"
    if disagreements or "false flag" in controls.values() or checker != "late":
        state = "inconclusive"
    slowest = None
    if worst and worst["stage_intervals_s"]:
        slowest = max(worst["stage_intervals_s"], key=worst["stage_intervals_s"].get)
    passing_settings = []
    for setting, (_, iset) in decks.threshold.SETTINGS.items():
        ids = [c.id for c in primary if c.setting == setting]
        if ids and all(rows[uid]["verdict"] == "on time" and uid not in disagreements for uid in ids):
            passing_settings.append(iset)
    return {
        "status": state, "corner_count": len({c.point for c in primary}),
        "primary_verdicts": dict(counts), "controls": controls, "201ns_checker_fixture": checker,
        "half_step_disagreements": disagreements,
        "worst_valid_capture": None if worst is None else {
            k: worst[k] for k in ("point", "setting", "shape", "delay_s", "stage_intervals_s")},
        "slowest_measured_stage_at_worst_capture": slowest,
        "lowest_passing_setting_a": min(passing_settings, default=None),
    }


def collect(work, cases, detector, pdk, threshold_id, nominal):
    verify_inputs(work, cases, detector, pdk, nominal)
    report_raw = (work / "report.json").read_bytes()
    report = json.loads(report_raw)
    expected_backend = "local" if nominal else "batch"
    if report["backend"] != expected_backend or report["mode"] != "decks" or report["status"] != "pass":
        raise ValueError("incomplete run or wrong klt backend")
    units = {u["id"]: u for u in report["units"]}
    if len(units) != len(report["units"]) or set(units) != {c.id for c in cases}:
        raise ValueError("unit IDs do not match the requested grid")
    environment = report["environment"]
    if nominal:
        provenance = {"runner": "klt sim local, single PVT point",
                      "engine_version": environment["engine_version"], "pdk": pdk.version}
    else:
        paths = sorted((work / "origin-reports").glob("*.json"))
        jobs = worker_coverage(report, digest(report_raw), (p.read_bytes() for p in paths), pdk)
        provenance = {"runner": "klt sim deck list, backend batch", "jobs": jobs}
    rows = {case.id: read_case(case, work, units[case.id]) for case in cases}
    return {
        "scope": "nominal smoke" if nominal else "row 3 deterministic 45-corner grid",
        "summary": summarize(cases, rows),
        "threshold_record": threshold_id, "detector_sha256": decks.bc.sha256(detector),
        "threshold_report_sha256": digest((decks.threshold.HERE / "corners" / threshold_id /
                                           "grid.report.json").read_bytes()),
        "request_sha256": digest((work / "request.json").read_bytes()),
        "klt_report_sha256": digest(report_raw),
        "nominal_supply_v": decks.NOMINAL_SUPPLY_V, "supply_tolerance": decks.SUPPLY_TOLERANCE,
        "sense_diagnostics": {
            "routing_estimate_f": decks.ROUTING_F,
            "routing_basis": "Pre-layout allowance of 50 um at an assumed 0.2 fF/um to ground.",
            "csense_f": "Diagonal nodal capacitance at DC I_rise, including junctions, devices and routing.",
            "geff_s": "Common-gate driving-point conductance at 1 kHz replaces diode-connected gm.",
            "charge_margin_c": "Integral above trip minus (C_sense / g_eff) * 0.25 * I_rise.",
            "landmarks_s": "SENSE and PG fall through their DC trip voltages, TRIG and Q rise "
                           "through VDD/2, FLAG falls through 0.3 VDD.",
        },
        "limits": {"delay_s": decks.LIMIT, "nominal_width_s": decks.NOMINAL_WIDTH,
                   "width_fraction": measure.WIDTH_LIMIT, "pulse_low_max_v": 1.0},
        "toolchain": dict(provenance, klt_version=environment["klt_version"]),
        "cases": rows,
    }


def publish(work, parent, record_id, record):
    """Publish the result, klt report and representative raw traces together."""
    parent.mkdir(parents=True, exist_ok=True)
    target = parent / record_id
    if target.exists():
        raise FileExistsError(f"record already exists: {target}")
    # Rename a complete, nonempty directory on the same filesystem. A racing
    # collector cannot replace another complete record or leave a partial one.
    with tempfile.TemporaryDirectory(dir=parent) as scratch:
        stage = Path(scratch) / "record"
        stage.mkdir()
        witnesses = {}
        worst = record["summary"]["worst_valid_capture"]
        for uid, row in record["cases"].items():
            if row["kind"] != "primary":
                continue
            if worst and all(row[k] == worst[k] for k in ("point", "shape", "setting")):
                witnesses["worst_valid_capture"] = uid
            if row["verdict"] == "not captured":
                witnesses.setdefault(row["reason"], uid)
        record["waveform_witnesses"] = witnesses
        for uid in set(witnesses.values()):
            data = (work / "out" / uid / "wave.txt").read_bytes()
            if digest(data) != record["cases"][uid]["wave_sha256"]:
                raise ValueError(f"{uid}: witness waveform changed since collection")
            (stage / f"{uid}.txt.gz").write_bytes(gzip.compress(data, mtime=0))
        report = (work / "report.json").read_bytes()
        if digest(report) != record["klt_report_sha256"]:
            raise ValueError("klt report changed since collection")
        (stage / "klt.report.json.gz").write_bytes(gzip.compress(report, mtime=0))
        required = {job["report_sha256"] for job in record["toolchain"]["jobs"]}
        required.discard(record["klt_report_sha256"])
        for path in (work / "origin-reports").glob("*.json"):
            raw = path.read_bytes()
            sha = digest(raw)
            if sha in required:
                (stage / f"klt.{sha}.json.gz").write_bytes(gzip.compress(raw, mtime=0))
                required.remove(sha)
        if required:
            raise ValueError("originating worker reports changed since collection")
        (stage / "result.json").write_text(json.dumps(record, indent=2, allow_nan=False) + "\n")
        stage.rename(target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "submit", "resume", "record", "nominal"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--threshold-record", default=decks.DEFAULT_THRESHOLD)
    parser.add_argument("--detector", type=Path, default=decks.bc.DETECTOR,
                        help="detector netlist to exercise (defaults to the current design)")
    args = parser.parse_args(argv)
    nominal = args.command == "nominal"
    try:
        work = args.work.resolve()
        detector = args.detector.read_bytes().decode("utf-8")
        pdk = find_pdk()
        drifts = toolchain.check(pdk.version, runner.ngspice_version(), platform.python_version())
        if drifts:
            raise ValueError(toolchain.format_drifts(drifts))
        cases = list(decks.cases(decks.threshold_trips(args.threshold_record, detector), nominal))
        if args.command in ("prepare", "nominal"):
            prepare(work, cases, detector, pdk, nominal)
            print(f"Prepared {len(cases)} units in {work}", flush=True)
        if args.command in ("submit", "resume", "nominal"):
            verify_inputs(work, cases, detector, pdk, nominal)
            simulate(work, pdk, nominal, resume=args.command == "resume")
        if args.command in ("record", "nominal"):
            record = collect(work, cases, detector, pdk, args.threshold_record, nominal)
            now = dt.datetime.now(dt.timezone.utc)
            record["recorded_utc"] = now.isoformat()
            record["git"] = git_provenance(decks.HERE)
            record_id = format_record_id(record["git"]["short"], now)
            if nominal:
                path = work / "nominal.json"
                with path.open("x") as f:
                    json.dump(record, f, indent=2, allow_nan=False)
                    f.write("\n")
            else:
                path = publish(work, decks.HERE / "records", record_id, record)
            print(path)
            print(json.dumps(record["summary"], indent=2))
            return 0 if record["summary"]["status"] == "pass" else 3
    except (OSError, KeyError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"tb_response: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

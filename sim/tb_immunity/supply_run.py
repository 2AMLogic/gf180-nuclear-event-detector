"""Prepare, submit and record the settled-rail immunity grid. See README.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from sim.harness import fleet, report, runner, toolchain
from sim.harness.pdk import find_pdk
from sim.tb_immunity import powerup
from sim.tb_immunity.supply import (
    Case,
    checks,
    cuts,
    deck,
    evaluate,
    is_nominal,
    large_ripple_controls,
    primary_cases,
    worst_ripple,
)
from sim.tb_response.provenance import attributed_jobs, digest as sha, retained_origins, unit_passed


# The first release whose batch collector copies each unit's completion digests
# into report rows when the worker's report omits them.
MIN_FLEET_KLT = (0, 10, 16)


def check_fleet_klt(banner):
    """Refuse to submit a grid that this klt could not collect with evidence."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", banner)
    if not match or tuple(map(int, match.groups())) < MIN_FLEET_KLT:
        need = ".".join(map(str, MIN_FLEET_KLT))
        raise ValueError(f"fleet runs need klt >= {need}, found {banner.strip()!r}")


def dump(path, value):
    path.write_text(json.dumps(value, indent=1, allow_nan=False) + "\n", encoding="utf-8")


def prepare(work, cases, pdk):
    """Never mix a new stimulus or detector with an existing submission."""
    decks = work / "decks"
    decks.mkdir(parents=True, exist_ok=False)
    (decks / "detector.spice").write_bytes(powerup.DETECTOR.read_bytes())
    entries = []
    for case in cases:
        path = decks / (case.uid + ".spice")
        with path.open("x") as f:
            f.write(deck(case, pdk))
        entries.append({"id": case.uid, "deck": str(path.relative_to(work)), "outputs": ["wave.txt"]})
    dump(
        work / "request.json",
        {
            "backend": "batch",
            "models": {"pdk": pdk.variant},
            "decks": entries,
            "options": {"timeout_s": 120, "max_workers": powerup.MAX_WORKERS},
            "batch": {"job_timeout_s": powerup.JOB_TIMEOUT_S},
        },
    )


def check_worker_hash(filename, expected, evidence, others=()):
    """Require a digest from ``evidence``; no digest anywhere may disagree."""
    stamps = [m[filename] for m in evidence if m and filename in m]
    every = stamps + [m[filename] for m in others if m and filename in m]
    if not stamps or any(stamp != expected for stamp in every):
        raise ValueError(f"{filename}: missing or mismatched worker hash")


def missing_row_hashes(row):
    """Fleet evidence a report row lacks. Only the row is tied to the executing job."""
    present = {
        "detector.spice": (row.get("include_sha256") or {}).get("detector.spice"),
        "wave.txt": (row.get("output_sha256") or {}).get("wave.txt"),
        "stdout": row.get("stdout_sha256"),
        "stderr": row.get("stderr_sha256"),
    }
    return [name for name, stamp in present.items() if not stamp]


def read_unit(work, case, pdk, row, detector_sha, local):
    uid = case.uid
    expected = sha(deck(case, pdk).encode())
    if sha((work / "decks" / f"{uid}.spice").read_bytes()) != expected or row.get("deck_sha256") != expected:
        raise ValueError("staged or executed deck differs from the requested case")

    out = work / "out"
    path = fleet._unit_file(out, uid, "unit.json")
    receipt, key, completed = {}, {}, {}
    stamps = {"deck_sha256": expected}
    if path.is_file():
        raw = path.read_bytes()
        receipt = json.loads(raw)
        key, completed = receipt.get("key", {}), receipt.get("result", {})
        if (key.get("deck_sha256") != expected or completed.get("id") != uid
                or completed.get("deck_sha256", expected) != expected):
            raise ValueError("completion receipt belongs to a different unit or deck")
        stamps["receipt_sha256"] = sha(raw)

    wave = fleet._unit_file(out, uid, "wave.txt").read_bytes()
    wave_sha = sha(wave)
    # Older local KLT versions stamp includes and outputs only in the receipt.
    # It is evidence only for a successful run that produced these exact bytes.
    # A fleet receipt on disk may be from any attempt, so it can only conflict.
    attests = (local and unit_passed(completed)
               and (receipt.get("output_sha256") or {}).get("wave.txt") == wave_sha)
    includes = [row.get("include_sha256")]
    outputs = [row.get("output_sha256")]
    receipt_outputs = [receipt.get("output_sha256"), completed.get("output_sha256")]
    if attests:
        includes.append(key.get("includes"))
        outputs += receipt_outputs
    check_worker_hash("detector.spice", detector_sha, includes)
    check_worker_hash("wave.txt", wave_sha, outputs, receipt_outputs)
    # The logs carry diagnostics and the pulse control's measured trip current.
    # read_stage requires both row digests on the fleet; this checks them.
    log, _ = fleet._unit_output(out, row, completed, collected_hashes=stamps)
    return dict(evaluate(case, row["status"], log, wave), **stamps, wave_sha256=wave_sha)


def read_stage(work, cases, pdk, local=False):
    raw = (work / "report.json").read_bytes()
    payload = json.loads(raw)
    rows = {r["id"]: r for r in payload["units"]}
    if len(rows) != len(payload["units"]) or rows.keys() - {c.uid for c in cases}:
        raise ValueError(f"{work}: duplicate or unexpected unit")
    report_sha = sha(raw)
    job_errors = fleet._job_failures(payload, rows)
    if local:
        provenance = {"local": payload["environment"], "pdk": pdk.version}
    else:
        eligible = {uid for uid, row in rows.items() if unit_passed(row)} - job_errors.keys()
        for uid in sorted(eligible):
            missing = missing_row_hashes(rows[uid])
            if missing:
                eligible.remove(uid)
                job_errors[uid] = (f"report row has no worker SHA-256 for {', '.join(missing)}; "
                                   "see README.md for the required klt versions")
        jobs = []
        if eligible:
            origins = (p.read_bytes() for p in sorted((work / "origin-reports").glob("*.json")))
            jobs = attributed_jobs(payload, report_sha, origins, pdk, eligible)
            covered = {uid for job in jobs for uid in job["unit_ids"]}
            job_errors.update(dict.fromkeys(eligible - covered, "missing verified originating worker report"))
        provenance = {
            "pdk": pdk.version, "variant": pdk.variant,
            "engines": sorted({job["engine_version"].split()[0] for job in jobs}),
            "jobs": jobs, "report_sha256": report_sha,
            "klt_version": payload.get("environment", {}).get("klt_version"),
        }

    detector_sha = sha(powerup.DETECTOR.read_bytes())
    if sha((work / "decks/detector.spice").read_bytes()) != detector_sha:
        raise ValueError(f"{work}: detector differs from this checkout")

    results = {}
    for c in cases:
        row = rows.get(c.uid, {})
        status = job_errors.get(c.uid) or row.get("status", "missing unit")
        if status == "pass" and not unit_passed(row):
            status = "incomplete simulator run or waveform output"
        if status != "pass":
            results[c.uid] = {"verdict": "error", "reason": status, "diagnostics": row.get("diagnostics")}
            continue
        try:
            results[c.uid] = read_unit(work, c, pdk, row, detector_sha, local)
        except (OSError, ValueError, KeyError, fleet.FleetError) as exc:
            results[c.uid] = {"verdict": "error", "reason": str(exc)}
    return results, provenance


def bracket(cases, results, axis):
    """Tightest sampled pass beneath the first observed miss on one cut."""
    values = sorted((getattr(c, axis), results[c.uid]["verdict"]) for c in cases)
    high = next((v for v, verdict in values if verdict == "fail"), None)
    low = max(
        (v for v, verdict in values if verdict == "pass" and (high is None or v < high)), default=None
    )
    return low, high


def fmt(x):
    return "—" if x is None else f"{x:.6g}"


def describe_bracket(bounds, scale=1):
    low, high = bounds
    return f"{fmt(None if low is None else low * scale)} / {fmt(None if high is None else high * scale)}"


def convergence(cases, extra, results):
    worst = worst_ripple(cases, results)
    if not worst:
        return "No valid primary ripple measurement."
    fine = next(c for c in extra if c.kind == "fine")
    primary, repeat = results[worst.uid], results[fine.uid]
    match = repeat["verdict"] == primary["verdict"]
    if not match:
        primary["graded_verdict"] = "error"
        primary["reason"] = "fine step did not reproduce the primary verdict"
    return (
        f"Minimum FLAG/VDD at `{worst.uid}`. Maximum step {worst.tmax:.6g} s, "
        f"ratio {fmt(primary['min_ratio'])} ({primary['verdict']}). At {fine.tmax:.6g} s, "
        f"ratio {fmt(repeat.get('min_ratio'))} ({repeat['verdict']}). "
        f"Verdict reproduced: **{'yes' if match else 'no'}**."
    )


def control_results(cases, results):
    lines, passed = [], True
    for pulse in (c for c in cases if c.kind == "pulse"):
        r = results[pulse.uid]
        baseline = Case(pulse.point, pulse.setting, "ripple", pulse.hz)
        good = (
            r["verdict"] == "fail"
            and results[baseline.uid]["verdict"] == "pass"
            and r["before_pulse_min"] >= powerup.RECEIVER_RATIO
            and r["during_pulse_min"] <= 0.3
            and r["trig_high"]
            and r["latch_set"]
            and r["delivered_a"] > r["trip_a"]
        )
        passed &= good
        lines.append(
            f"- {pulse.setting}, {pulse.hz:g} Hz · measured rising trip "
            f"{fmt(r.get('trip_a'))} A, applied {fmt(r.get('delivered_a'))} A. "
            f"Minimum FLAG/VDD before/during pulse {fmt(r.get('before_pulse_min'))} / "
            f"{fmt(r.get('during_pulse_min'))}. Quiet companion {results[baseline.uid]['verdict']}. "
            f"Pulse control **{'pass' if good else 'error'}**."
        )
    large = [c for c in cases if c.kind == "large"]
    tripped = [c for c in large if results[c.uid]["verdict"] == "fail"]
    valid = sum(results[c.uid]["verdict"] != "error" for c in large)
    if tripped:
        lines.append(
            f"- Larger-ripple control · {len(tripped)} of {valid} completed trials produced a receiver "
            f"failure, including `{tripped[0].uid}`."
        )
        return lines, passed
    lines.append(
        f"- No false flag observed in {valid} completed larger-ripple trials of {len(large)} scheduled "
        "(0.5 and 1 V peak at the five target frequencies, tt / 27 °C / 5 V, 10 µA)."
    )
    forced = next(c for c in cases if c.kind == "forced")
    fault = results[forced.uid]
    baseline = Case(forced.point, forced.setting, "ripple", forced.hz)
    detected = fault["verdict"] == "fail" and results[baseline.uid]["verdict"] == "pass"
    lines.append(
        f"- Delayed 10 Ω shunt at FLAG · minimum FLAG/VDD {fmt(fault.get('min_ratio'))}. "
        f"Quiet companion {results[baseline.uid]['verdict']}, "
        f"fault checker **{fault['verdict']}**, detection **{'pass' if detected else 'error'}**."
    )
    return lines, passed and detected


def ceiling_table(cases, extra, results):
    lines = []
    for _, first, weak in cuts(cases, results):
        related = [
            c
            for c in cases + extra
            if c.point == weak.point
            and c.setting == weak.setting
            and c.kind in ("frequency", "amplitude", "ripple", "large")
        ]
        freq = bracket([c for c in related if c.amp == first.amp], results, "hz")
        amp = bracket([c for c in related if c.hz == weak.hz], results, "amp")
        cj = results[weak.uid]["pre_cj_f"] * 1e15
        lines.append(
            f"| {weak.point.corner_id} / {weak.setting} | {weak.amp:g} | "
            f"{describe_bracket(freq, 1e-6)} | {describe_bracket(freq, weak.amp * 1e-6)} | "
            f"{weak.hz / 1e6:g} | {describe_bracket(amp)} | "
            f"{describe_bracket(amp, weak.hz * 1e-6)} | {cj:.5g} | {2.1 * 113 / cj:.5g} |"
        )
    if not lines:
        return ["No receiver failure observed in the available ripple measurements."]
    return [
        (
            "Each cut reports the highest sampled pass below the first sampled fail. The first cut "
            "holds the indicated amplitude. The second holds the worst sampled frequency for that "
            "amplitude, PVT and setting (minimum FLAG/VDD). A dash denotes an unmeasured bound. "
            "Products are V·MHz. The 0006 cap is 2.1 V·MHz × 113 fF / measured quiet Cj. "
            "The 0.25 V trials grade row 6. Larger sines are diagnostic controls."
        ),
        "",
        (
            "| PVT / setting | Fixed V peak | Frequency pass / fail (MHz) | f × V | Fixed MHz | "
            "Amplitude pass / fail (V) | f × V | Cj (fF) | 0006 cap |"
        ),
        "|---|---:|---|---|---:|---|---|---:|---:|",
        *lines,
    ]


def render(cases, extra, results, detector_sha, scope):
    fine_note = convergence(cases, extra, results)
    controls_text, controls_ok = control_results(cases + extra, results)
    lines = [
        f"# Supply-step and ripple immunity · {scope}",
        "",
        f"Detector SHA-256 `{detector_sha}`. TEST held at 0 V (decision 0005).",
        (
            "Each run starts at the grid rail with the latch released. The 10 kΩ / 10 pF "
            "FLAG load, 10 nF at CSET and internal DSENSE are present throughout."
        ),
        "",
        (
            "A step moves by ±0.5 V at 10 V/µs, clamps at 4.25/5.75 V, and holds for 2 µs. "
            "A 0.25 V-peak sine runs for whole cycles covering at least four periods and 20 µs. "
            "The five frequencies are 1 kHz, 10 kHz, 100 kHz, 1 MHz and 10 MHz."
        ),
        "",
    ]
    if scope == "nominal fixture check":
        lines += ["Single PVT point at tt, 27 °C, 5 V.", ""]
    else:
        lines += [
            (
                "Schematic simulation, 5 MOS bundles × 3 temperatures × 3 supplies. "
                "Both programming endpoints are exercised at each point."
            ),
            "",
        ]
    grades = []
    for label, kinds in (("Supply step", {"up", "down"}), ("Sine ripple", {"ripple"})):
        group = [results[c.uid] for c in cases if c.kind in kinds]
        totals = Counter(r.get("graded_verdict", r["verdict"]) for r in group)
        grade = "error" if totals["error"] else "fail" if totals["fail"] else "pass"
        grades.append(grade)
        lines.append(
            f"- {label} **{grade}** · {totals['pass']} pass, "
            f"{totals['fail']} fail, {totals['error']} error of {len(group)}."
        )
    incomplete = "error" in grades or any(r["verdict"] == "error" for r in results.values())
    verdict = "error" if not controls_ok or incomplete else ("fail" if "fail" in grades else "pass")
    lines.insert(2, f"**Status**: {verdict}\n")
    lines += [
        "",
        "## Limiting ripple and time-step check",
        "",
        fine_note,
        "",
        "## Controls",
        "",
        *controls_text,
        "",
        "## Measured ripple ceilings",
        "",
        *ceiling_table(cases, extra, results),
    ]
    lines += [
        "",
        "## Per-case measurements",
        "",
        (
            "VIH is 0.7 × instantaneous VDD. Q and TRIG count a logic excursion above "
            "0.5 × instantaneous VDD. Peak input disturbance is the maximum absolute "
            "DSENSE displacement current (ngspice capcur) over the stimulus divided by "
            "the programmed threshold current. FLAG/VDD grades all supply coupling paths."
        ),
        "",
        (
            "| Case (Hz, V peak or step direction, setting, PVT) | FLAG/VDD min | Q set | TRIG high | "
            "Rail min / max (V) | Edge min / max (V/µs) | Peak DSENSE (µA) | Peak / Iset | Verdict |"
        ),
        "|---|---:|---|---|---|---|---:|---:|---|",
    ]
    for c in cases + extra:
        r = results[c.uid]
        peak = r.get("peak_junction_a")
        outcome = r.get("graded_verdict", r["verdict"])
        lines.append(
            f"| `{c.uid}` | {fmt(r.get('min_ratio'))} | {r.get('latch_set', '—')} | "
            f"{r.get('trig_high', '—')} | {fmt(r.get('rail_min_v'))} / {fmt(r.get('rail_max_v'))} | "
            f"{fmt(r.get('min_edge_v_us'))} / {fmt(r.get('max_edge_v_us'))} | "
            f"{fmt(peak * 1e6 if peak is not None else None)} | {fmt(r.get('peak_over_iset'))} | "
            f"{outcome}{' · ' + r['reason'] if r.get('reason') else ''} |"
        )
    return verdict, "\n".join(lines) + "\n"


def archive(bundle, stages, witnesses, results, detector_sha):
    """Retain the source reports, decks, logs, receipts and selected graded traces."""
    def write_checked(z, path, name, expected):
        if expected is None:  # Keep available diagnostics for errored cases.
            if path.is_file():
                z.write(path, name)
            return
        raw = path.read_bytes()
        if sha(raw) != expected:
            raise ValueError(f"{path}: file changed since collection")
        z.writestr(name, raw)

    with ZipFile(bundle / "evidence.zip", "x", compression=ZIP_DEFLATED) as z:
        for stage, (work, cases, provenance) in stages.items():
            prefix = f"reports/{stage}"
            final_sha = provenance["report_sha256"]
            write_checked(z, work / "report.json", f"{prefix}/report.json", final_sha)
            for digest, raw in retained_origins(work, provenance["jobs"], final_sha):
                z.writestr(f"{prefix}/origin-reports/{digest}.json", raw)
            for c in cases:
                uid = c.uid
                result = results[uid]
                path = work / "decks" / f"{uid}.spice"
                write_checked(z, path, f"{uid}/{path.name}", result.get("deck_sha256"))
                if "receipt_sha256" in result:
                    path = fleet._unit_file(work / "out", uid, "unit.json")
                    write_checked(z, path, f"{uid}/unit.json", result["receipt_sha256"])
                for stream in ("stdout", "stderr"):
                    log = fleet._unit_file(work / "out", uid, stream + ".bin")
                    write_checked(z, log, f"{uid}/{stream}.log", result.get(f"{stream}_sha256"))
                if uid in witnesses and "wave_sha256" in result:
                    wave = fleet._unit_file(work / "out", uid, "wave.txt")
                    write_checked(z, wave, f"{uid}/wave.txt", result["wave_sha256"])
        write_checked(z, stages["primary"][0] / "decks/detector.spice", "detector.spice", detector_sha)


def local_submit(work, pdk):
    command = [
        "klt",
        "sim",
        str(work / "request.json"),
        "--backend",
        "local",
        "-o",
        str(work / "out"),
        "--report-out",
        str(work / "report.json"),
        "--format",
        "json",
    ]
    with (work / "klt.stdout").open("w") as out:
        subprocess.run(
            command, stdout=out, env={**os.environ, "PDK_ROOT": str(pdk.path.parent)}, check=True
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "submit", "checks", "record", "nominal"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--resume", action="store_true", help="submit: resume the existing klt run")
    args = parser.parse_args()
    work = args.work.resolve()
    pdk = find_pdk()
    cases = primary_cases()
    local = args.command == "nominal"
    if args.resume and args.command != "submit":
        parser.error("--resume applies to submit")
    pins = toolchain.load_pins()
    engine = ""
    if local:
        engine = runner.ngspice_version()
    else:
        pins.pop("ngspice_min_major", None)  # Provenance checks each fleet worker.
    drift = toolchain.check(pdk.version, engine, sys.version.split()[0], pins)
    if drift:
        raise ValueError(toolchain.format_drifts(drift))
    if not local:
        check_fleet_klt(subprocess.check_output(["klt", "--version"], text=True))
    if args.command == "submit":
        return powerup.submit(work, resume=args.resume)
    if local:
        cases = [c for c in cases if is_nominal(c)]
    cases += large_ripple_controls(cases)
    if args.command == "prepare" or local:
        prepare(work, cases, pdk)
        if not local:
            return 0
        local_submit(work, pdk)
    results, primary_jobs = read_stage(work, cases, pdk, local)
    if not local and not primary_jobs["jobs"]:
        raise ValueError(f"{work}: no primary unit has verified fleet evidence; inspect the KLT report")
    extra = checks(cases, results)
    second = work / "checks"
    if args.command == "checks" or local:
        prepare(second, extra, pdk)
        if not local:
            return 0
        local_submit(second, pdk)
    repeats, check_jobs = read_stage(second, extra, pdk, local)
    results.update(repeats)
    jobs = {"primary": primary_jobs, "checks": check_jobs}
    detector_sha = sha(powerup.DETECTOR.read_bytes())
    git = report.git_provenance(powerup.REPO)
    scope = "nominal fixture check" if local else "45-corner grid"
    verdict, md = render(cases, extra, results, detector_sha, scope)
    if local:
        bundle, path = work, work / "summary.md"
    else:
        rid, bundle = report.reserve_record_id(powerup.REPO, powerup.HERE, git=git)
        path = powerup.HERE / "records" / (rid + ".md")
        md += (
            f"\n[KLT reports, decks, simulator logs and selected full traces](../corners/{rid}/evidence.zip) · "
            f"[All measured values, worker identities and hashes](../corners/{rid}/results.json)\n"
        )
        worst = worst_ripple(cases, results)
        witnesses = {c.uid for c in cases + extra if c.kind in ("fine", "forced", "pulse")}
        if worst:
            witnesses.add(worst.uid)
        witnesses.update(
            c.uid for c in cases if c.kind == "large" and results[c.uid]["verdict"] == "fail"
        )
        stages = {"primary": (work, cases, primary_jobs), "checks": (second, extra, check_jobs)}
        archive(bundle, stages, witnesses, results, detector_sha)
    dump(
        bundle / "results.json",
        {
            "status": verdict,
            "scope": scope,
            "git": git,
            "fleet": jobs,
            "detector_sha256": detector_sha,
            "results": results,
        },
    )
    with path.open("x", encoding="utf-8") as f:
        f.write(md)
    if not local:
        report.finalize_bundle(bundle)
    print(f"{verdict}: {path}")
    return {"pass": 0, "fail": 3, "error": 4}[verdict]


if __name__ == "__main__":
    sys.exit(main())

"""Tie each graded deck and waveform to a batch job that executed it."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from sim.harness import fleet
from sim.mc_model_check.generate import pdk_stamp


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save_origin_report(work: Path):
    """KLT replaces report.json on resume, even after a partial submission."""
    previous = work / "report.json"
    if previous.is_file():
        raw = previous.read_bytes()
        if json.loads(raw).get("units"):
            origins = work / "origin-reports"
            origins.mkdir(exist_ok=True)
            (origins / f"{digest(raw)}.json").write_bytes(raw)


def retained_origins(work, jobs, final_sha):
    """Yield the exact earlier reports used in collection, independent of scratch filenames."""
    needed = {job["report_sha256"] for job in jobs} - {final_sha}
    for path in sorted((work / "origin-reports").glob("*.json")):
        if not needed:
            break
        raw = path.read_bytes()
        sha = digest(raw)
        if sha in needed:
            needed.remove(sha)
            yield sha, raw
    if needed:
        raise ValueError("originating worker reports changed since collection")


def cached_ids(report):
    resume = report["environment"].get("resume") or {}
    ids = set(resume.get("resumed_ids", []))
    if resume.get("resumed_units", len(ids)) != len(ids):
        raise ValueError("inconsistent KLT resume counts")
    # unverified_files refers to inputs resolved only on the original worker.
    return ids | {u["id"] for u in report["units"] if u.get("resumed") or u.get("unverified_files")}


def unit_passed(unit):
    return (unit.get("status") == "pass" and unit.get("exit_code") == 0
            and unit.get("timed_out") is False and unit.get("missing_outputs") == []
            and "wave.txt" in (unit.get("outputs") or []))


def executed_jobs(report):
    """Yield passes attributable to completed jobs, including good shards of a partial run."""
    env = report["environment"]
    units = {u["id"]: u for u in report["units"]}
    if len(units) != len(report["units"]):
        raise ValueError("duplicate KLT unit IDs in worker report")
    cached = cached_ids(report)
    remote = env.get("remote") or {}
    if "shards" in remote:
        # KLT can retain the original shard, unit IDs and verified results
        # across capacity retries. Disk-resumed model files still need their source.
        shards = remote["shards"]
        unattributed = {uid for uid in cached if units[uid].get("unverified_files")}
    else:
        shards = [{"state": "collected", "remote": remote, "unit_ids": list(units)}]
        unattributed = cached
    seen = set()
    for shard in shards:
        job = shard.get("remote") or {}
        if shard.get("state") != "collected" or job.get("state") != "done":
            continue
        ids = shard["unit_ids"]
        if len(set(ids)) != len(ids) or seen.intersection(ids) or not set(ids) <= units.keys():
            raise ValueError("ambiguous or unknown unit ID in KLT shard membership")
        seen.update(ids)
        executed = {uid: units[uid] for uid in ids
                    if uid not in unattributed and unit_passed(units[uid])}
        if not executed:
            continue
        job_id = job.get("job_id")
        if not job_id or shard.get("job_id", job_id) != job_id:
            raise ValueError("missing or inconsistent worker job ID")
        # A split report's top-level engine version belongs to just one shard.
        job_env = dict(env, remote=job)
        if "shards" in remote:
            job_env["engine_host"] = None
            job_env["max_workers"] = shard.get("max_workers")
        yield job_env, executed


def unit_hashes(unit):
    deck = unit.get("deck_sha256")
    wave = (unit.get("output_sha256") or {}).get("wave.txt")
    if not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in (deck, wave)):
        raise ValueError(f"{unit['id']}: missing worker deck or waveform SHA-256")
    return deck, wave


def attributed_jobs(report, report_sha, origins, pdk, eligible_ids):
    """Bind eligible units to their actual workers, including origins of disk resumes."""
    units = {u["id"]: u for u in report["units"]}
    cached = cached_ids(report)
    bindings = {}
    jobs = []

    def bind(source, sha, eligible):
        if source.get("backend") != "batch" or source.get("mode") != "decks":
            raise ValueError("expected a batch deck report for worker provenance")
        for env, rows in executed_jobs(source):
            matched = sorted(eligible.intersection(rows))
            if not matched:
                continue
            facts = fleet.check_provenance({"environment": env}, pdk)
            if facts["worker_pdk_stamp_sha256"] != pdk_stamp(pdk.version):
                raise ValueError(f"{facts['job_id']}: worker PDK stamp digest differs from pin")
            owned = []
            for uid in matched:
                if unit_hashes(rows[uid]) != unit_hashes(units[uid]):
                    raise ValueError(f"{uid}: deck or waveform differs from worker {facts['job_id']}")
                for field in ("include_sha256", "stdout_sha256", "stderr_sha256"):
                    if rows[uid].get(field) != units[uid].get(field):
                        raise ValueError(f"{uid}: {field} differs from worker {facts['job_id']}")
                if uid in bindings and bindings[uid] != facts["job_id"]:
                    raise ValueError(f"{uid}: conflicting originating worker jobs")
                if uid not in bindings:
                    bindings[uid] = facts["job_id"]
                    owned.append(uid)
            if owned:
                jobs.append(dict(facts, pool_diagnostic=env["remote"].get("pool_diagnostic"),
                                 report_sha256=sha, unit_ids=owned))

    bind(report, report_sha, eligible_ids)
    for raw in origins:
        bind(json.loads(raw), digest(raw), cached & eligible_ids)
    if len({job["engine_version"] for job in jobs}) > 1:
        raise ValueError("worker jobs differ in engine version")
    return jobs


def worker_coverage(report, report_sha, origins, pdk):
    """Map every final unit to its source job, checked against the exact graded bytes.

    An earlier report can supply evidence only for cached units. Its overall
    run may have failed on other shards, but its *originating job* must have
    succeeded. Disk-cached rows cannot vouch for a previous worker.
    """
    remote = report["environment"].get("remote") or {}
    states = [remote.get("state")]
    for shard in remote.get("shards", []):
        states.extend((shard.get("state"), (shard.get("remote") or {}).get("state")))
    if {"timeout", "cancelled", "failed"}.intersection(states):
        raise ValueError("final KLT report contains a failed fleet job")
    units = {u["id"] for u in report["units"]}
    jobs = attributed_jobs(report, report_sha, origins, pdk, units)
    missing = units.difference(uid for job in jobs for uid in job["unit_ids"])
    if missing:
        raise ValueError(f"missing verified originating worker reports for {len(missing)} of "
                         f"{len(units)} units (first: {min(missing)})")
    if not jobs:
        raise ValueError("no verified worker jobs")
    return jobs

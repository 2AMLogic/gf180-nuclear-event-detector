"""Off-host deck execution: the SPICE batch fleet through ``klt sim``.

BLOCK EXTENSION (this repository). The generic core runs every PVT point as a
local ``ngspice -b`` subprocess (:func:`runner.run_point`). A dispatch worker
is not a simulation box: a multi-point grid belongs on the batch fleet. This
module is that route. It composes each point's deck with the core's own
:func:`runner.compose_deck`, submits the whole grid as one ``klt sim``
*deck-list* request (``--backend batch``, the documented entry point for a
harness that renders its own decks -- klayout-tools ``docs/cli/sim.md``,
"Driving ``klt sim`` from a block harness"), and judges each returned unit
with the same :func:`runner.classify_output` the local path uses, so a
point's status means the same thing wherever it ran.

What is and is not the harness's after a fleet run:

- The decks are the harness's own composition with exactly three kinds of
  line made portable: the PDK ``.include`` / ``.lib`` targets become
  ``$PDK_ROOT/<variant>/...`` (resolved on the worker from its own install)
  and the frozen fragment's absolute path becomes ``frozen/<name>``, its
  path relative to the decks, which klt stages into every unit from the
  frozen copy itself. Any other difference, or any absolute target left
  behind, is refused before upload. The retained deck is byte-identical to
  the one the worker ran: the report's per-unit ``deck_sha256`` is checked
  against it. Supplied worker stream digests are checked against the raw
  bytes before parsing. Legacy output without digests is identified in the
  evidence.
- Evidence is what the worker says it ran. The report's worker-observed PDK
  stamp must equal the PDK revision the harness resolved locally (itself
  held to ``sim/toolchain.json`` by the caller's pin preflight), and its
  scope must be ``executed`` -- the stamp stands for the model files the
  engine executed. A ``models_staged`` worker, or one whose scope is only
  ``image`` (a unit that executed one of its own declared inputs), has no
  stamp that stands for what ran. Otherwise nothing is a result:
  :class:`FleetError` with code ``provenance``. The worker's engine version
  is returned for the record's environment.
- ``klt sim``'s own gate (``--require-pdk-match``) is deliberately not used:
  a deck-list unit that includes a file of its own reports
  ``pdk_stamp_not_comparable`` under that gate, and this harness's decks all
  include the frozen fragment. The comparison stays advisory in the report
  and is enforced here on the same stamp instead.

What stays beside the points' logs: the request as submitted, klt's report
(job, instance, the worker's engine and PDK stamp, every unit's deck digest,
duration and diagnostic), its stderr transcript, and each unit's completion
record. The collected unit trees are not kept -- their streams are the
points' ``.log`` files and their deck is the retained ``.spice``.

A capacity refusal (``error.code`` ``batch_no_capacity`` or
``batch_concurrency_cap`` in klt's exit-1 error envelope, after
``--wait-for-capacity`` ran out; klt saves the envelope to ``--report-out``
as well as stderr) is :class:`FleetError` with that code and starts no
instance: it is transient, and the caller reports it rather than falling
back to a local grid. A grid split across jobs carries a refused shard's
code in each of its units' diagnostics, caught the same way; its other jobs
may have run, and a full retry of that blocking command runs them again.

A launch klt could not confirm (``batch_launch_unknown``) is the opposite
case: the job may still start, so submitting the grid again can pay for it
twice. It outranks a refusal of another job of the same grid, and names the
jobs to check. A missing or incomplete map for a split grid leaves the same
uncertainty.

A refusal that leaves another job of the same submission confirmed
(``launched`` in klt's shard map) is not transient either: that job is paid
for and may be running, so the same command submitted again would run its
units twice. It is ``partial_launch``, and names each confirmed job, the
record that holds it and how to check, cancel or complete it.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import toolchain
from .corners import PvtPoint, check_unique_artifact_ids
from .pdk import Pdk
from .runner import PointResult, absolute_path, classify_output, compose_deck
from .testbench import Testbench

KLT = "klt"

#: How long a launch refused for fleet capacity is retried with backoff
#: before the run gives up (the operator rule for every batch submit).
DEFAULT_CAPACITY_WAIT_S = 600

#: Per-unit wall-clock budget handed to the worker unless the caller sets one.
DEFAULT_UNIT_TIMEOUT_S = 300

#: Stated whole-job wall bound of each job of a split grid: the fleet's
#: default job ceiling. With an explicit job_timeout_s, KLT uses this wall
#: budget even when the sum of the concurrent units' timeouts exceeds it.
SPLIT_JOB_TIMEOUT_S = 3600

#: ``klt sim`` exit codes that carry the JSON report on stdout: a sweep that
#: completed (0), one whose declared limit failed (3; a deck list is never
#: graded, so it does not produce it) and one not to be trusted as a verdict
#: (4). Exit 1 writes no report: the JSON error envelope is the last document
#: on stderr, and ``--report-out`` then holds the same envelope. Exit 2 is
#: argparse's usage diagnostic.
REPORT_EXIT_CODES = (0, 3, 4)

#: ``error.code`` of a launch the fleet refused for capacity -- the codes klt
#: retries itself (its ``RETRYABLE_LAUNCH_CODES``): a Spot shortage and the
#: shared fleet's instance cap. Transient: that launch computed nothing.
CAPACITY_REFUSAL_CODES = frozenset({"batch_no_capacity", "batch_concurrency_cap"})

#: ``error.code`` of a launch whose outcome klt does not know (its
#: ``LAUNCH_UNKNOWN``): the job may still start. Never transient. Also the
#: harness's code for a failed submission whose shard map cannot be read.
LAUNCH_UNKNOWN_CODE = "batch_launch_unknown"

#: The harness's own code for a capacity refusal beside a confirmed launch of
#: the same command: a job is live, so submitting again would pay for it twice.
#: Never transient.
PARTIAL_LAUNCH_CODE = "partial_launch"

#: Directory (under the root that holds ``frozen/``) for the report, klt's
#: transcript and the units' completion records.
FLEET_DIRNAME = "fleet"

#: klt collects each unit's tree here before its streams are normalized into
#: the points' logs; removed afterwards.
COLLECT_DIRNAME = "out"

# Terminal states from KLT's batch contract that invalidate a job's verdict.
_FAILED_JOB_STATES = ("failed", "timeout", "cancelled")
# `klt sim` exits that mean "complete report, a unit or limit did not pass".
_VERDICT_EXIT_CODES = ("3", "4")
# A blocking run can also record a shard held back by a runner version refusal.
_SHARD_STATES = ("pending", "submitted", "launching", "launched", "collected")

_ENGINE_RE = re.compile(r"ngspice-(\d+)\s*:\s*(.+)")


class FleetError(RuntimeError):
    """The grid did not run on the fleet, or what ran is not usable evidence.

    ``code`` is a capacity refusal (``batch_no_capacity`` or
    ``batch_concurrency_cap``; transient: the launch was refused and
    computed nothing), ``batch_launch_unknown`` (a launch is unconfirmed and
    its job may still start), ``partial_launch`` (a launch was refused for
    capacity after another of the same command was confirmed),
    ``no_report`` (klt exited without a report), ``deck`` (a
    composed deck could not be made portable, or the worker ran another
    deck), ``units`` (the unit list or collected files do not match the
    submitted grid) or ``provenance`` (the worker's PDK or collected
    evidence could not be verified); any other code is klt's own
    ``error.code``. ``envelope`` is klt's parsed exit-1 error document when
    there is one. ``resume`` is the klt command that starts only the shards a
    refused split ``--submit-only`` did not, when its map accounts for all.
    ``grid`` is the caller's name for the grid, if its command has several.
    """

    def __init__(self, code: str, message: str, envelope: dict | None = None,
                 resume: str = ""):
        super().__init__(message)
        self.code = code
        self.envelope = envelope
        self.resume = resume
        self.grid = ""


@dataclass
class FleetRun:
    """One submitted grid: its judged points and where they ran."""

    results: list[PointResult]
    report_path: Path | None = None
    provenance: dict = field(default_factory=dict)


def portable_deck(deck_text: str, tb: Testbench, pdk: Pdk, fragment_ref: str,
                  sections: int) -> str:
    """``deck_text`` (from :func:`runner.compose_deck`) with every target the
    worker must resolve itself.

    Exactly three substitutions, each counted: the design include (once), the
    model library (once per corner section) and the frozen fragment (once,
    to ``fragment_ref`` -- its path relative to the deck). A deck that still
    names an absolute path in an ``.include`` / ``.lib`` target afterwards is
    refused: klt would reject it before launch, or the worker would look for
    a path it does not have.
    """
    root = f"$PDK_ROOT/{pdk.variant}"

    def swap(text: str, old: str, new: str, expected: int, what: str) -> str:
        found = text.count(old)
        if found != expected:
            raise FleetError(
                "deck",
                f"{what}: expected {expected} occurrence(s) of {old!r} in the composed "
                f"deck, found {found}; refusing to submit a deck whose targets are "
                "not the ones compose_deck emitted",
            )
        return text.replace(old, new)

    if pdk.design_include is not None:
        deck_text = swap(
            deck_text, f'"{absolute_path(pdk.design_include)}"',
            f'"{root}/{pdk.design_include_rel}"', 1, "design include",
        )
    deck_text = swap(
        deck_text, f'"{absolute_path(pdk.model_lib)}"',
        f'"{root}/{pdk.model_lib_rel}"', sections, "model library",
    )
    deck_text = swap(
        deck_text, f'"{absolute_path(tb.include_path)}"',
        f'"{fragment_ref}"', 1, "frozen fragment include",
    )
    for lineno, line in enumerate(deck_text.splitlines(), start=1):
        fields = line.strip().split()
        if fields and fields[0].lower() in (".include", ".inc", ".lib", ".library") \
                and len(fields) > 1:
            target = fields[1].strip("\"'")
            if target.startswith(("/", "~/")) or ".." in target.split("/"):
                raise FleetError(
                    "deck",
                    f"line {lineno} names an include target the worker cannot stage "
                    f"from the deck's directory: {line.strip()}",
                )
    return deck_text


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _engine_version_line(report: dict) -> str:
    """The worker's engine banner in the shape :func:`runner.ngspice_version`
    returns locally (``ngspice-47 : Circuit level simulation program``), else
    the report's bare version, else ``unknown``."""
    simulator = (_remote(report).get("worker_environment") or {}).get("simulator") or {}
    for line in str(simulator.get("version_banner") or "").splitlines():
        match = _ENGINE_RE.search(line)
        if match:
            return f"ngspice-{match.group(1)} : {match.group(2).strip()}"
    environment = report.get("environment") or {}
    version = environment.get("engine_version") if environment.get("engine_host") == "worker" else None
    return f"ngspice-{version}" if version else "unknown"


def _remote(report: dict) -> dict:
    return (report.get("environment") or {}).get("remote") or {}


def _worker_pdk(report: dict) -> dict:
    return (_remote(report).get("worker_environment") or {}).get("pdk") or {}


@dataclass
class _ShardMap:
    """What klt's shard map says became of each job of a split grid.

    ``jobs`` is by row state: job ID -> ``shard N (job ID)``. klt returns a
    refused shard to ``submitted`` and marks a confirmed one ``launched``, so
    after it exits ``launching`` means the paid launch has no known outcome --
    also when the launch failed under another code. ``problem`` says why the
    map does not account for every shard; the rows it does account for stay in
    ``jobs``. Both are empty for an unsplit grid without a map.
    """

    jobs: dict[str, dict[str, str]] = field(default_factory=dict)
    problem: str = ""

    def labels(self, *states: str) -> list[str]:
        return [label for state in states for label in self.jobs.get(state, {}).values()]


def _read_shard_map(path: Path, *, deck_ids: list[str], expected: int | None,
                    blocking: bool) -> _ShardMap:
    """Check the plan as well as individual rows, retaining every readable job.

    A request with a unit cap or a blocking report tells us the shard count
    independently of the map. Without a cap klt can still split the grid.
    """
    found = _ShardMap()
    try:
        document = json.loads(path.read_bytes())
        rows = document["shards"]
        if not isinstance(rows, list) or not rows:
            raise ValueError("no list of shards")
    except FileNotFoundError:
        if expected is not None and expected > 1:
            found.problem = f"it is missing for a grid of {expected} shards"
        return found
    except (OSError, ValueError, KeyError, TypeError) as exc:
        found.problem = f"it cannot be read ({type(exc).__name__}: {exc})"
        return found
    problems = []
    hosts, slices = document.get("hosts"), document.get("deck_slices")
    if type(hosts) is not int or hosts != len(rows) or (expected is not None and expected != len(rows)):
        problems.append("the shard count does not match the plan")
    if (not isinstance(slices, list) or len(slices) != len(rows)
            or not all(isinstance(group, list) and group for group in slices)
            or [unit for group in slices for unit in group] != deck_ids):
        problems.append("the shard slices do not cover the requested decks in order")
    if not blocking and document.get("blocking_run"):
        problems.append("the map belongs to a blocking run")
    indices, jobs = set(), set()
    for row in rows:
        row = row if isinstance(row, dict) else {}
        index = row.get("index")
        if type(index) is int:
            indices.add(index)
        else:
            index = "?"
        # klt itself reads a row with no state as an older map's launched shard.
        state = row.get("state", "launched")
        try:
            job = _job_id(row)
        except FleetError:
            problems.append(f"shard {index} (no valid job ID, state {row.get('state')!r})")
            continue
        if job in jobs:
            problems.append(f"duplicate job ID {job}")
        jobs.add(job)
        reason = row.get("runner_version_refusal")
        held_back = blocking and state == "failed" and isinstance(reason, str) and reason.strip()
        if state not in _SHARD_STATES and not held_back:
            problems.append(f"shard {index} (job {job}, state {state!r})")
            continue
        found.jobs.setdefault(state, {})[job] = f"shard {index} (job {job})"
    if indices != set(range(len(rows))):
        problems.append("shard indices must cover the plan exactly once")
    found.problem = "; ".join(problems)
    return found


def launched_jobs(labels: list[str], request_path: Path, record: Path) -> str:
    """Confirmed jobs by shard or grid, the record klt or the harness keeps of
    them, and the commands that reach them with the request they belong to."""
    command = f"klt sim {shlex.quote(str(request_path))}"
    return (f"{', '.join(labels)}, recorded in {record}: check each job with "
            f"`{command} --job-status <job>`, cancel it with `{command} --cancel <job>`")


def partial_launch(refusal: FleetError, launched: str, rest: str = "") -> FleetError:
    """A capacity refusal beside a confirmed launch of the same command.

    ``launched`` is :func:`launched_jobs` for what is live; ``rest`` says what
    was not started and how to start only that. The refusal's own code stays
    in the message, but the failure is not transient: nothing here advises
    submitting the command again.
    """
    return FleetError(
        PARTIAL_LAUNCH_CODE,
        f"launched: {launched}. Refused for fleet capacity ({refusal.code}){rest}. A "
        "launched job is paid for and may be running, so this command submitted again "
        "would run its units a second time: a full submission is safe only once every "
        f"launched job is cancelled. {refusal}",
        refusal.envelope, refusal.resume,
    )


def _unconfirmed_launch(what: str, request_path: Path, envelope: dict | None = None) -> FleetError:
    """``what`` names the jobs by outcome, and the shard map if it is unclear."""
    command = f"klt sim {shlex.quote(str(request_path))}"
    return FleetError(
        LAUNCH_UNKNOWN_CODE,
        f"{what} Check each unconfirmed or launched job with `{command} --job-status <job>`. "
        "Collect them with --attach-from once every job of this command is launched, or "
        f"cancel each with `{command} --cancel <job>`: until then a full retry can pay for "
        "its units twice.",
        envelope,
    )


def _check_launches(report: dict, request_path: Path, shard_map: Path) -> None:
    """Refuse a report with a job that was never confirmed to launch.

    klt copies a failed launch's code and message into the diagnostics of each
    of that job's units, and leaves a launch with no known outcome
    ``launching`` in ``shard_map``. An unconfirmed launch comes first: its job
    may still start, so the grid must not read as a transient refusal whatever
    became of the other jobs. A map that does not account for every shard
    could hide one, so beside a refusal it counts as one.
    Otherwise a job refused for capacity makes the grid a capacity refusal,
    even when other jobs ran; the message then says that a full retry runs
    those again. Either way it names each job by its own outcome, and only a
    collected job ``ran``.
    """
    rows = report.get("units")
    found = [
        (row.get("id"), diagnostic.get("code"), str(diagnostic.get("message") or "").strip())
        for row in (rows if isinstance(rows, list) else []) if isinstance(row, dict)
        for diagnostic in row.get("diagnostics") or [] if isinstance(diagnostic, dict)
    ]
    unconfirmed = [row for row in found if row[1] == LAUNCH_UNKNOWN_CODE]
    refused = [row for row in found if row[1] in CAPACITY_REFUSAL_CODES]
    if not unconfirmed and not refused:
        return
    shards = _remote(report).get("shards") or []
    mapped = _read_shard_map(
        shard_map, deck_ids=[unit for shard in shards for unit in shard.get("unit_ids") or []],
        expected=len(shards), blocking=True)
    launching = mapped.jobs.get("launching", {})
    jobs: dict[str, list[str]] = {"unconfirmed": [], "refused": [], "ran": [], "failed": []}
    for shard in shards:
        mine = [row for row in found if row[0] in (shard.get("unit_ids") or [])]
        if shard.get("job_id") in launching or any(row in unconfirmed for row in mine):
            outcome = "unconfirmed"
            unconfirmed.extend(mine)
        elif any(row in refused for row in mine):
            outcome = "refused"
        else:
            outcome = "ran" if shard.get("state") == "collected" else "failed"
        jobs[outcome].append(f"shard {shard.get('index')} (job {shard.get('job_id')})")
    outcomes = "; ".join(
        f"{outcome}: {', '.join(labels) or 'none'}"
        for outcome, labels in jobs.items() if labels or outcome == "ran"
    )
    if jobs["unconfirmed"] or unconfirmed or mapped.problem:
        reasons = dict.fromkeys(message for _, _, message in unconfirmed if message)
        raise _unconfirmed_launch(
            " ".join((f"{outcomes}.", *_map_problem(mapped, shard_map), *reasons)), request_path)
    codes = list(dict.fromkeys(code for _, code, _ in refused))
    raise FleetError(
        codes[0],
        f"{len(refused)} unit(s) refused for fleet capacity ({', '.join(codes)}); {outcomes}"
        + (". A full retry pays for every job that ran again" if jobs["ran"] else ""),
    )


def _map_problem(mapped: _ShardMap, shard_map: Path) -> list[str]:
    if not mapped.problem:
        return []
    return [f"What was launched is not established by the shard map {shard_map}: "
            f"{mapped.problem}. Check the fleet's jobs against the original request."]


def _submission_details(exc: FleetError, transcript_path: Path, mapped: _ShardMap) -> str:
    """Keep klt's retry advice in the transcript, outside the command-wide decision.

    Only use names from the error to help locate jobs. They cannot establish
    launch state or make a map safe to resume.
    """
    details = f"See {transcript_path} for the klt error ({exc.code})."
    if mapped.problem:
        # Split errors list unfinished shards only in prose.
        labels = re.findall(r"\bshard [0-9]+ \(job [A-Za-z0-9_-]+\)", str(exc))
        known = set(mapped.labels(*mapped.jobs))
        missing = [label for label in labels if label not in known]
        if missing:
            details += f" Also named by klt: {', '.join(missing)}."
    if exc.code == LAUNCH_UNKNOWN_CODE:
        try:
            job = _job_id((exc.envelope or {}).get("error"))
        except FleetError:
            # A diagnostic without the structured job_id can still name it.
            match = re.search(r"\bJob ([A-Za-z0-9_-]+) may still start", str(exc))
            job = match[1] if match else None
        if job and job not in mapped.jobs.get("launching", {}):
            details += f" Job {job} may still start."
    return details


def _failed_submission(exc: FleetError, request: dict, request_path: Path, shard_map: Path,
                       transcript_path: Path, resume: str) -> FleetError:
    """What a ``klt sim`` that exited without a report left behind.

    A split submission has one code for all of its shards, and klt's message
    names only the unfinished ones; the map says what became of each. An
    unconfirmed launch, or a map that could hide one, comes before a refusal.
    Any failure names the jobs that are live. ``resume`` is klt's own
    submission on this map, if the command was detached: it starts only the
    shards that were not.
    """
    ids = [deck["id"] for deck in request["decks"]]
    cap = request["batch"].get("max_units_per_job")
    expected = (len(ids) + cap - 1) // cap if cap else None
    mapped = _read_shard_map(shard_map, deck_ids=ids, expected=expected, blocking=not resume)
    capacity = exc.code in CAPACITY_REFUSAL_CODES
    unknown = exc.code == LAUNCH_UNKNOWN_CODE
    if not mapped.jobs and not mapped.problem:
        # klt can also split on its own job ceiling, without an explicit cap.
        if shard_map.name in str(exc):
            mapped.problem = "the map klt reported is missing"
        elif not resume or not (capacity or unknown):
            return exc

    details = _submission_details(exc, transcript_path, mapped)
    launched, launching = mapped.labels("launched", "collected"), mapped.labels("launching")
    held = mapped.labels("submitted", "pending", "failed")
    if not unknown and not capacity:
        if not exc.envelope and not mapped.jobs:
            return exc
        if launched or launching:
            live = launched_jobs(launched + launching, request_path, shard_map)
            details += f" Launched or unconfirmed jobs of this grid: {live}."
        return FleetError(exc.code, details, exc.envelope)
    if launching or mapped.problem or unknown:
        outcomes = "; ".join(
            f"{outcome}: {', '.join(labels)}" for outcome, labels in
            (("unconfirmed", launching), ("launched", launched), ("not started", held)) if labels)
        return _unconfirmed_launch(" ".join((
            *([f"{outcomes} (shard map {shard_map})."] if outcomes else []),
            *_map_problem(mapped, shard_map), details)), request_path, exc.envelope)
    if not held:
        resume = ""
    if not launched:
        if held:
            details = f"Not started: {', '.join(held)}. {details}"
        return FleetError(exc.code, details, exc.envelope, resume)
    return partial_launch(FleetError(exc.code, details, exc.envelope, resume),
                          launched_jobs(launched, request_path, shard_map),
                          f"; not started: {', '.join(held)}" if held else "")


def _unit_failure_accounts_for(state: str, job: dict, rows: list[dict]) -> bool:
    """Whether errored units explain a job's ``failed`` label.

    ``klt sim`` exits 3 or 4 after writing a complete report with a unit that
    did not pass; the provider records that job as ``failed``. A split report
    also labels such a shard ``failed`` while its own job may read ``done``.
    Those units are already failed individually, so the others keep their
    grades. A timeout or cancellation is never explained this way, nor is a
    failure with no unit to account for it.
    """
    if state != "failed" or all(row.get("status") == "pass" for row in rows):
        return False
    if job.get("state") == "done":
        return True
    return job.get("state") == "failed" and str(job.get("exit_code")).strip() in _VERDICT_EXIT_CODES


def _job_failures(report: dict, units: dict[str, dict]) -> dict[str, str]:
    """Keep the terminal job result even if a passing worker report was recovered.

    A failure that the job's own errored units account for invalidates nothing
    further (:func:`_unit_failure_accounts_for`). For split grids, a collected
    shard can still have failed on the worker. One failed unit or shard can
    explain a generic report-level error; without an attributable source, that
    error covers the whole grid.
    """
    remote = _remote(report)
    state = remote.get("state")
    if state in _FAILED_JOB_STATES and not _unit_failure_accounts_for(state, remote, list(units.values())):
        return dict.fromkeys(units, f"fleet job {remote.get('job_id')} finished with state {state!r}")

    failed = {}
    for shard in remote.get("shards") or []:
        job_remote = shard.get("remote") or {}
        state = job_remote.get("state")
        if state not in _FAILED_JOB_STATES:
            state = shard.get("state")
        if state not in _FAILED_JOB_STATES:
            continue
        job = shard.get("job_id") or shard.get("index")
        ids = shard.get("unit_ids")
        if not ids:
            return dict.fromkeys(units, f"fleet job {job} listed no unit IDs; "
                                 f"the affected points for state {state!r} cannot be isolated")
        if _unit_failure_accounts_for(state, job_remote, [units[i] for i in ids if i in units]):
            continue
        failed.update(dict.fromkeys(ids, f"fleet job {job} finished with state {state!r}"))
    if not failed and report.get("status") == "error" and all(
        unit.get("status") == "pass" for unit in units.values()
    ):
        return dict.fromkeys(units, "the fleet report failed with no identified unit or shard failure")
    return failed


def check_provenance(report: dict, pdk: Pdk, *, allow_drift: bool = False,
                     pins: dict | None = None) -> dict:
    """The run's fleet provenance, after establishing what the worker ran.

    Raises :class:`FleetError` (``provenance``) unless the report carries a
    worker-observed PDK stamp whose scope is ``executed``, for the harness's
    own variant at the harness's own resolved revision -- the revision the
    local pin preflight already holds to ``sim/toolchain.json``.

    A grid split across jobs (``environment.remote.shards[]``) must satisfy
    this for every job, and every job must have run the same engine and
    stamp; ``job_id`` then lists them all.
    """
    remote = _remote(report)
    if "shards" in remote:
        return _split_provenance(report, pdk, allow_drift=allow_drift, pins=pins)
    worker = _worker_pdk(report)
    stamp = worker.get("stamp_text")
    problems = []
    if not worker or not stamp:
        problems.append("the report carries no worker-observed PDK stamp")
    else:
        if worker.get("models_staged") or worker.get("stamp_scope") != "executed":
            problems.append(
                "the worker's PDK stamp does not stand for the executed models "
                f"(stamp_scope {worker.get('stamp_scope')!r}, models_staged "
                f"{worker.get('models_staged')!r}; expected scope 'executed')"
            )
        if worker.get("variant") != pdk.variant:
            problems.append(
                f"the worker ran variant {worker.get('variant')!r}, the harness "
                f"resolved {pdk.variant!r}"
            )
        if stamp != pdk.version:
            problems.append(
                f"the worker's PDK revision is {stamp!r}, the pinned install is "
                f"{pdk.version!r}"
            )
    if problems:
        raise FleetError(
            "provenance",
            "the fleet run is not evidence of the pinned toolchain: " + "; ".join(problems),
        )
    engine = _engine_version_line(report)
    pins = toolchain.load_pins() if pins is None else pins
    drifts = toolchain.check(stamp, engine, sys.version.split()[0], pins)
    if drifts and not allow_drift:
        raise FleetError("toolchain_drift", "; ".join(map(str, drifts)))
    environment = report.get("environment") or {}
    return {
        "runner": "klt sim deck list, backend batch",
        "job_id": remote.get("job_id"),
        "provider": remote.get("provider"),
        "instance_type": remote.get("instance_type"),
        "region": remote.get("region"),
        "spot": remote.get("spot"),
        "max_workers": environment.get("max_workers"),
        "klt_version": environment.get("klt_version"),
        "runner_klt_version": remote.get("runner_klt_version"),
        "engine_version": engine,
        "toolchain": toolchain.summary(drifts, pins, allowed=allow_drift),
        "worker_pdk_variant": worker.get("variant"),
        "worker_pdk_root": worker.get("root"),
        "worker_pdk_stamp_sha256": worker.get("stamp_sha256"),
        "worker_pdk_stamp_text": stamp,
        "remote_elapsed_seconds": remote.get("elapsed_seconds"),
    }


def _split_provenance(report: dict, pdk: Pdk, *, allow_drift: bool,
                      pins: dict | None) -> dict:
    shards = _remote(report).get("shards")
    if not isinstance(shards, list) or not shards:
        raise FleetError("provenance", "split report lists no jobs")
    jobs = []
    for shard in shards:
        remote = shard.get("remote") if isinstance(shard, dict) else None
        if not remote:
            raise FleetError("provenance", "a job of the split grid reports no worker facts")
        # engine_version/engine_host of the merged report are not this job's.
        one = {"environment": {**report["environment"], "engine_host": None,
                               "remote": {"job_id": shard.get("job_id"), **remote}}}
        jobs.append(check_provenance(one, pdk, allow_drift=allow_drift, pins=pins))
    for key in ("engine_version", "worker_pdk_stamp_sha256", "instance_type"):
        values = {str(job[key]) for job in jobs}
        if key != "instance_type" and len(values) != 1:
            raise FleetError("provenance", f"jobs of the split grid differ in {key}: {values}")
    merged = dict(jobs[0])
    for key in ("job_id", "instance_type"):
        merged[key] = ", ".join(dict.fromkeys(str(job[key]) for job in jobs))
    elapsed = [j["remote_elapsed_seconds"] for j in jobs if j["remote_elapsed_seconds"]]
    merged["remote_elapsed_seconds"] = max(elapsed, default=None)
    return merged


def _unit_file(outdir: Path, unit_id: str, filename: str) -> Path:
    """Locate a klt artifact under its submitted unit, rejecting redirected paths."""
    try:
        expected = outdir.parent.resolve() / outdir.name / unit_id / filename
        resolved = expected.resolve()
    except (OSError, RuntimeError) as exc:
        raise FleetError("units", f"unit {unit_id}: cannot resolve {filename}") from exc
    if resolved != expected:
        raise FleetError("units", f"unit {unit_id}: redirected {filename} in collection")
    return expected


def _unit_output(outdir: Path, unit: dict, completion: dict, *,
                 collected_hashes: dict | None = None) -> tuple[str, int]:
    """Read and verify the worker streams. A publisher can retain hashes of these exact bytes."""
    unit_id = unit["id"]
    streams = []
    unhashed = 0
    for key in ("stdout", "stderr"):
        rel = unit.get(key)
        digest_key = f"{key}_sha256"
        digests = [digest for digest in (unit.get(digest_key), completion.get(digest_key)) if digest is not None]
        required = unit.get("status") == "pass" or bool(digests)
        if rel is None and not required:
            continue
        filename = f"{key}.bin"
        if rel != f"{unit_id}/{filename}":
            raise FleetError("units", f"unit {unit_id}: expected {key} at {unit_id}/{filename}")
        path = _unit_file(outdir, unit_id, filename)
        if not path.is_file():
            if required:
                raise FleetError("units", f"unit {unit_id}: missing collected {filename}")
            continue
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise FleetError("units", f"unit {unit_id}: cannot read collected {filename}: {exc}") from exc
        if digests or collected_hashes is not None:
            digest = _sha256(data)
            if any(expected != digest for expected in digests):
                raise FleetError("provenance", f"unit {unit_id}: collected {key} sha256 does not match the worker")
            if collected_hashes is not None:
                collected_hashes[digest_key] = digest
        if not digests:
            unhashed += 1
        streams.append(data.decode("utf-8", errors="replace"))
    return "\n".join(streams), unhashed


def _keep_unit_records(outdir: Path, kept: Path, ids: list[str], saved_map: Path) -> None:
    """Keep each unit's completion record in this grid's directory and drop the
    rest of the collected trees (their streams are the points' logs, their
    deck the retained ``.spice``)."""
    for unit_id in ids:
        record = _unit_file(outdir, unit_id, "unit.json")
        if record.is_file():
            kept.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(record, kept / f"{unit_id}.json")
    shard_map = _unit_file(outdir, "", "batch-shards.json")
    if shard_map.is_file():
        saved_map.parent.mkdir(exist_ok=True)
        shutil.copyfile(shard_map, saved_map)
    shutil.rmtree(outdir, ignore_errors=True)


def _reported_units(report: dict, expected: set[str]) -> dict[str, dict]:
    """Match each submitted deck to exactly one reported unit before grading."""
    rows = report.get("units")
    if not isinstance(rows, list):
        raise FleetError("units", "fleet report must contain a list of units")
    units = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise FleetError("units", "fleet unit has no valid id")
        unit_id = row["id"]
        if unit_id not in expected:
            raise FleetError("units", f"unexpected fleet unit id {unit_id!r}")
        if unit_id in units:
            raise FleetError("units", f"duplicate fleet unit id {unit_id!r}")
        units[unit_id] = row
    missing = expected.difference(units)
    if missing:
        raise FleetError("units", f"missing fleet units: {', '.join(sorted(missing))}")
    return units


@dataclass
class FleetSubmission:
    """A launch receipt. Only a collected FleetRun contains measurements."""

    job_ids: list[str]
    receipt_path: Path
    request_path: Path


def _job_id(row: dict) -> str:
    value = row.get("job_id") if isinstance(row, dict) else None
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value):
        raise FleetError("receipt", "missing or invalid fleet job ID")
    return value


def _submission(receipt: dict, path: Path, shard_map: Path,
                request_path: Path) -> FleetSubmission:
    if not isinstance(receipt, dict) or receipt.get("status") != "submitted":
        raise FleetError("receipt", "klt did not return a submission receipt")
    if receipt.get("sharded") is True:
        shards = receipt.get("shards")
        if not isinstance(shards, list) or not shards or not shard_map.is_file():
            raise FleetError("receipt", "split submit returned no shards or durable shard map")
        ids = [_job_id(row) for row in shards]
    else:
        ids = [_job_id(receipt)]
    return FleetSubmission(ids, path, request_path)


def _attach_target(source: Path, root: Path, request_path: Path, tb: Testbench,
                   prefix: str) -> str:
    """Use the saved identity only with the request and bench that produced it."""
    try:
        for name in (tb.netlist.name, "tb.json"):
            if (source / "frozen" / name).read_bytes() != (root / "frozen" / name).read_bytes():
                raise FleetError("attach", f"frozen {name} differs from the submission")
        if json.loads((source / request_path.name).read_bytes()) != json.loads(request_path.read_bytes()):
            raise FleetError("attach", f"{request_path.name} differs; repeat the submitted grid and batch options")
        # KLT updates shard states during attach. Give this collection its own
        # map so an interrupted collection can be repeated from the original.
        fleet_dir = source / FLEET_DIRNAME
        original_out = fleet_dir / f"{prefix}{COLLECT_DIRNAME}"
        saved_map = Path(f"{prefix}attach") / "batch-shards.json"
        shard_map = original_out / "batch-shards.json"
        if not shard_map.is_file():
            shard_map = fleet_dir / saved_map
        if shard_map.is_file():
            target = root / FLEET_DIRNAME / saved_map
            target.parent.mkdir()
            shutil.copyfile(shard_map, target)
            return str(target)
        receipt = fleet_dir / f"{prefix}submission.json"
        if receipt.is_file():
            return _submission(json.loads(receipt.read_bytes()), receipt, shard_map,
                               request_path).job_ids[0]
        # The client may have stopped after KLT saved its receipt but before
        # the harness received stdout. Older blocking jobs can also have one.
        native_receipt = original_out / "batch-receipt.json"
        if native_receipt.is_file():
            return _job_id(json.loads(native_receipt.read_bytes()))
        # A finished, unsplit blocking run retained its job ID in the report.
        saved_report = fleet_dir / f"{prefix}report.json"
        if saved_report.is_file():
            report = json.loads(saved_report.read_bytes())
            if not isinstance(report, dict) or report.get("mode") != "decks":
                raise FleetError("attach", f"{saved_report} is not a deck-list report")
            remote = _remote(report)
            if not remote.get("shards"):
                return _job_id(remote)
        raise FleetError("attach", f"{source}: no saved job receipt or shard map for {request_path.name}")
    except (OSError, ValueError) as exc:
        raise FleetError("attach", f"cannot read the submission in {source}: {exc}") from exc


def _verify_attached_unit(outdir: Path, unit_id: str, digest: str,
                          fragment_ref: str, fragment_hash: str) -> dict:
    """Bind the executed fragment bytes and return the worker's recorded result."""
    path = _unit_file(outdir, unit_id, "unit.json")
    try:
        record = json.loads(path.read_bytes())
        key = record["key"]
        result = record["result"]
        if (result["id"] != unit_id or key["deck_sha256"] != digest
                or key["includes"] != {fragment_ref: fragment_hash} or key["inputs"] != {}):
            raise ValueError("unit, deck or included fragment differs")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FleetError("provenance", f"cannot verify attached unit {unit_id}: {exc}") from exc
    return result


def _is_error_envelope(document) -> bool:
    """Whether a parsed ``klt sim`` document is its exit-1 error envelope
    (``{"schema_version": 1, "error": {...}}``) and not a report."""
    return isinstance(document, dict) and isinstance(document.get("error"), dict)


def _transcript_envelope(transcript: str) -> dict | None:
    """klt's error envelope if its stderr ends in one: the last JSON document
    on a line of its own that has an ``error`` object."""
    envelope = None
    for start in re.finditer(r"(?m)^\{", transcript):
        try:
            document, _ = json.JSONDecoder().raw_decode(transcript[start.start():])
        except ValueError:
            continue
        if _is_error_envelope(document):
            envelope = document
    return envelope


def _without_report(returncode: int, transcript: str, envelope: dict | None) -> FleetError:
    """``klt sim`` exited without a report. Its envelope's ``error.code`` is
    the failure's code -- a capacity refusal stays one wherever klt saved
    the envelope -- and its message the reason; without an envelope the
    transcript's tail is all there is."""
    error = (envelope or {}).get("error") or {}
    code = str(error.get("code") or "no_report")
    reason = str(error.get("message") or "").strip() or transcript.strip()[-2000:]
    return FleetError(code, f"klt sim exited {returncode} without a report: {reason}", envelope)


def _invoke_klt(argv: list[str], transcript_path: Path, report_path: Path | None) -> dict:
    """Keep launch diagnostics live on disk so an interrupted client can recover.

    A terminal error writes the same envelope to ``--report-out`` and to
    stderr; whichever is read, the failure is reported under klt's own
    ``error.code`` rather than as a report that does not parse.
    """
    with transcript_path.open("w") as log:
        try:
            proc = subprocess.run(argv, stdout=subprocess.PIPE, stderr=log, text=True, check=False)
        except OSError as exc:
            raise FleetError("no_report", f"could not start klt sim: {exc}") from exc
    data = None
    if proc.returncode in REPORT_EXIT_CODES and proc.stdout.strip():
        data = proc.stdout
    elif report_path is not None and report_path.is_file() and report_path.stat().st_size:
        data = report_path.read_text()
    if data is None:
        transcript = transcript_path.read_text(errors="replace")
        raise _without_report(proc.returncode, transcript, _transcript_envelope(transcript))
    try:
        response = json.loads(data)
    except ValueError as exc:
        raise FleetError("no_report", f"klt sim response is not JSON: {exc}") from exc
    if not isinstance(response, dict):
        raise FleetError("no_report", "klt response is not an object")
    if _is_error_envelope(response):
        raise _without_report(proc.returncode, transcript_path.read_text(errors="replace"), response)
    if report_path is None and proc.returncode:
        raise FleetError("receipt", f"klt submit exited {proc.returncode}; see {transcript_path}")
    return response


def run_grid_fleet(
    tb: Testbench,
    pdk: Pdk,
    points: list[PvtPoint],
    workdir: Path,
    log_dir: Path | None = None,
    timeout_s: int = DEFAULT_UNIT_TIMEOUT_S,
    capacity_wait_s: int = DEFAULT_CAPACITY_WAIT_S,
    max_workers: int | None = None,
    deck_prefix: str = "",
    extra_subckts=None,
    klt: str = KLT,
    allow_drift: bool = False,
    max_units_per_job: int | None = None,
    submit_only: bool = False,
    attach_from: Path | None = None,
) -> FleetRun | FleetSubmission:
    """Run every PVT point as one ``klt sim`` deck-list job on the batch fleet.

    The decks are written next to the frozen fragment's ``frozen/`` directory
    (the root the caller froze into: a recorded run's evidence bundle, or a
    scratch workspace), so each deck's ``.include "frozen/<name>"`` resolves
    on this host to the frozen copy klt then stages into its unit;
    ``deck_prefix`` keeps two grids sharing that root (a selftest's normal and
    sabotaged runs) from colliding. ``log_dir`` -- where each point's raw
    output lands as ``<corner-id>.log`` with the deck that ran beside it as
    ``<corner-id>.spice`` -- is ``workdir`` unless given, the same contract as
    :func:`runner.run_point`.

    With ``submit_only``, return a launch receipt in the scratch workspace.
    With ``attach_from``, validate and reuse the original decks and job
    identity, then grade the worker output in this invocation's own workspace.

    The frozen fragment (``tb.include_path``, set by :func:`testbench.freeze`)
    must already exist. Results come back in ``points`` order. Raises
    :class:`FleetError` when the grid did not run (capacity refusal, no
    report, unusable provenance); a unit that ran and failed is a ``failed``
    point, as it is locally.
    """
    if submit_only and attach_from is not None:
        raise FleetError("attach", "choose either submission or collection")
    check_unique_artifact_ids(points)
    workdir = absolute_path(workdir)
    log_dir = workdir if log_dir is None else absolute_path(log_dir)
    fragment = absolute_path(tb.include_path)
    root = fragment.parent.parent
    fragment_ref = fragment.relative_to(root).as_posix()
    if attach_from is not None and attach_from.resolve() == root.resolve():
        raise FleetError("attach", "collection needs a fresh destination outside the submission workspace")

    fleet_dir = root / FLEET_DIRNAME
    outdir = fleet_dir / f"{deck_prefix}{COLLECT_DIRNAME}"
    report_path = fleet_dir / f"{deck_prefix}report.json"
    transcript_path = fleet_dir / f"{deck_prefix}klt-stderr.txt"
    request_path = root / f"{deck_prefix}fleet-request.json"
    fleet_dir.mkdir(parents=True, exist_ok=True)

    def render_deck(point: PvtPoint, num_threads: int) -> bytes:
        return portable_deck(
            compose_deck(tb, pdk, point, num_threads=num_threads, extra_subckts=extra_subckts),
            tb, pdk, fragment_ref, len(point.corner.sections),
        ).encode("utf-8")

    deck_bytes: dict[str, bytes] = {}
    decks: list[dict] = []
    for point in points:
        name = f"{deck_prefix}{point.corner_id}.spice"
        # Units on a worker run side by side, so give new decks one thread each.
        deck = render_deck(point, 1)
        if attach_from is not None:
            source = attach_from / name
            try:
                submitted_deck = source.read_bytes()
            except OSError as exc:
                raise FleetError("attach", f"cannot read submitted deck {source}: {exc}") from exc
            # Older submissions used ngspice's default thread count.
            if submitted_deck != deck and submitted_deck != render_deck(point, 0):
                raise FleetError("attach", f"submitted deck {source} differs from the composed deck")
            deck = submitted_deck
        (root / name).write_bytes(deck)
        deck_bytes[point.corner_id] = deck
        decks.append(
            {"id": point.corner_id, "deck": name, "outputs": [], "timeout_s": timeout_s}
        )
    request: dict = {
        "backend": "batch",
        "models": {"pdk": pdk.variant},
        "decks": decks,
        "batch": {"capacity_wait_s": capacity_wait_s},
    }
    if max_units_per_job:
        request["batch"]["max_units_per_job"] = max_units_per_job
        request["batch"]["job_timeout_s"] = SPLIT_JOB_TIMEOUT_S
    if max_workers:
        request["options"] = {"max_workers": max_workers}
    request_path.write_text(json.dumps(request, indent=2) + "\n")

    argv = [klt, "sim", str(request_path), "--backend", "batch", "--format", "json", "-o", str(outdir)]
    shard_map = outdir / "batch-shards.json"
    if attach_from is not None:
        target = _attach_target(attach_from, root, request_path, tb, deck_prefix)
        argv.extend(["--attach", target])
        if target.endswith(".json"):
            shard_map = Path(target)
    else:
        argv.extend(["--wait-for-capacity", str(capacity_wait_s)])
    if submit_only:
        argv.append("--submit-only")
    else:
        argv.extend(["--report-out", str(report_path)])
    try:
        report = _invoke_klt(argv, transcript_path, None if submit_only else report_path)
    except FleetError as exc:
        # klt's own submission reuses this map; the harness's starts a new one.
        failure = _failed_submission(
            exc, request, request_path, shard_map, transcript_path,
            shlex.join(argv) if submit_only else "")
        if failure is exc:
            raise
        raise failure from exc
    if submit_only:
        receipt = fleet_dir / f"{deck_prefix}submission.json"
        receipt.write_text(json.dumps(report, indent=2) + "\n")
        return _submission(report, receipt, shard_map, request_path)
    if report.get("mode") != "decks":
        raise FleetError("no_report", f"not a deck-list report: {report.get('mode')!r}")

    _check_launches(report, request_path, shard_map)
    if attach_from is not None and _remote(report).get("unfinished_shards"):
        raise FleetError("attach", "the shard map still has unfinished jobs; see the retained fleet report")
    provenance = check_provenance(report, pdk, allow_drift=allow_drift)
    provenance["capacity_wait_s"] = capacity_wait_s
    if attach_from is not None:
        provenance["collection"] = "attached"

    units = _reported_units(report, set(deck_bytes))
    job_failed = _job_failures(report, units)
    log_dir.mkdir(parents=True, exist_ok=True)
    results: list[PointResult] = []
    fragment_hash = tb.netlist_sha256
    unhashed_streams = 0
    for point in points:
        deck = deck_bytes[point.corner_id]
        kept_deck = log_dir / f"{point.corner_id}.spice"
        if kept_deck != root / f"{deck_prefix}{point.corner_id}.spice":
            kept_deck.write_bytes(deck)
        log_path = log_dir / f"{point.corner_id}.log"
        unit = units[point.corner_id]
        digest = unit.get("deck_sha256")
        if unit.get("status") == "pass" and not digest:
            raise FleetError("deck", f"unit {point.corner_id}: missing deck_sha256")
        expected_digest = _sha256(deck)
        if digest and digest != expected_digest:
            raise FleetError(
                "deck",
                f"unit {point.corner_id}: the worker ran deck sha256 "
                f"{unit['deck_sha256']}, the harness composed "
                f"{expected_digest}",
            )
        completion = {}
        if attach_from is not None:
            completion = _verify_attached_unit(outdir, point.corner_id, expected_digest,
                                               fragment_ref, fragment_hash)
        output, unhashed = _unit_output(outdir, unit, completion)
        unhashed_streams += unhashed
        if unit.get("timed_out"):
            output += f"\nTIMEOUT after {timeout_s}s on the fleet worker\n"
        log_path.write_text(output)
        result = classify_output(
            tb, point, output, unit.get("exit_code"),
            float(unit.get("duration_s") or 0.0),
            deck=kept_deck.name, log=log_path.name,
            deck_path=kept_deck, log_path=log_path,
        )
        diagnostics = "; ".join(
            f"{d.get('code')}: {d.get('message', '')}".strip(": ")
            for d in (unit.get("diagnostics") or [])
        )
        if unit.get("status") != "pass" and result.status == "ok":
            result.status = "failed"
            result.message = f"klt sim unit {unit.get('status')}: {diagnostics}"
        elif diagnostics and result.message:
            result.message += f"; klt sim: {diagnostics}"
        # Measurements stay on the result for diagnosis; the status does not pass.
        if point.corner_id in job_failed:
            if result.status == "ok":
                result.status = "failed"
            result.message = "; ".join(filter(None, [result.message, job_failed[point.corner_id]]))
        results.append(result)
    provenance["unhashed_streams"] = unhashed_streams
    _keep_unit_records(outdir, fleet_dir / f"{deck_prefix}units", list(units),
                       fleet_dir / f"{deck_prefix}attach" / "batch-shards.json")
    return FleetRun(results=results, report_path=report_path, provenance=provenance)


def fleet_lines(run: FleetRun, base: Path) -> list[str]:
    """The fleet provenance as Markdown evidence bullets for a record.

    ``base`` is the experiment directory: file references are relative to
    it, never absolute host paths.
    """
    p = run.provenance

    def ref(path: Path | None) -> str:
        if path is None:
            return "(not kept)"
        try:
            return absolute_path(path).relative_to(absolute_path(base)).as_posix()
        except ValueError:
            return path.name

    lines = [
        f"- **Simulation host**: batch fleet, `klt sim` deck list (job `{p.get('job_id')}`, "
        f"{p.get('instance_type')}, {p.get('provider')})",
        f"- **Worker engine**: {p.get('engine_version')}",
        f"- **Worker PDK stamp**: `{p.get('worker_pdk_stamp_text')}` "
        f"(sha256 `{p.get('worker_pdk_stamp_sha256')}`, variant {p.get('worker_pdk_variant')}, "
        "scope of the executed models, equal to the pinned install)",
    ]
    if p.get("collection") == "attached":
        lines.append("- **Collection**: attached to previously submitted jobs. The record start time, "
                     "wall time and Git revision describe collection and grading.")
    if p.get("unhashed_streams"):
        lines.append(f"- **Worker stream digests**: {p['unhashed_streams']} collected streams had no worker digest.")
    if run.report_path is not None:
        lines.append(
            f"- **Fleet report**: `{ref(run.report_path)}` -- every unit's deck sha256, "
            "duration and diagnostic; decks as submitted are the retained per-point "
            "`.spice` files"
        )
    return lines

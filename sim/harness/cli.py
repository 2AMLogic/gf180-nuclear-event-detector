"""Command-line entry point wiring the generic core together.

GENERIC CORE. Three subcommands, each a thin driver over the modules next to
this file:

    list      discover(sim/) and print every experiment with a testbench
    run       load a testbench, select its corners (--corners if given, else
              the manifest's ``corners``, else corners.DEFAULT_CORNER_SET),
              resolve the PDK, check toolchain pins, build the PVT grid, run
              it, and (unless --no-write) write an append-only Markdown
              record. Selection is validated before anything is written, and
              a recorded run that is a subset of the mandated PVT matrix is
              refused unless --subset-reason gives a nonblank reason. A
              recorded run first reserves its record id by creating
              corners/<record-id>/, so each point's raw log and composed deck
              land in a bundle no other run shares; a bundle whose record was
              never written keeps an INCOMPLETE marker instead of being
              deleted
    selftest  run a testbench's selected corners (same selection rule as
              ``run``; needs >= 2 distinct corners) twice -- once normally,
              once sabotaged (corners.sabotage) -- and fail if the sabotaged
              run's per-axis sensitivity does not collapse, or if a
              measurement's declared process spread floor does not hold
              normally and break when sabotaged (the per-family negative
              control). Each grid is evaluated by the same
              report.analyze_grid a recorded run reads, and one whose
              results do not reconcile with its requested points is refused
              before any sensitivity is judged. This is the
              harness's own negative control; see corners.sabotage's
              docstring for what it catches. Runs the same toolchain pin
              preflight as ``run`` (after corner/PDK resolution, before any
              workspace or grid); --allow-toolchain-drift overrides drift
              with a printed warning but never malformed pins.

Both ``run`` and ``selftest`` take ``--backend local|batch`` (default
local, the generic core's one ``ngspice -b`` per point). ``batch`` runs the
same composed decks as one ``klt sim`` deck-list job on the SPICE batch
fleet (fleet.py, this repository's block extension) and judges the returned
units by the same rule; the points' logs and decks land in the same places
either way, and a record names the fleet job, the worker's engine and its
PDK stamp.

Scratch workspaces: every ``run`` / ``selftest`` invocation simulates in its
own freshly created directory under the scratch parent -- ``--workdir`` when
given (relative paths resolve against the caller's cwd), else
``sim/<slug>/_build/`` (run) or ``sim/<slug>/_selftest/`` (selftest). Two
concurrent invocations of the same experiment therefore never share a deck,
log or simulator output file, while per-point filenames inside one
invocation's workspace stay ``<corner-id>.*``. Workspaces are kept after the
run (its location is printed) so failed runs stay diagnosable; nothing a
record links to lives there, so a workspace no run is using can be deleted
at any time.

EXTENSION POINT: a block wanting additional CLI flags (e.g.
``--allow-toolchain-drift``'s sibling for a block-specific override, or a
flag surfacing an extension corner set by name) should add a subparser here
that imports and calls into this module's functions rather than duplicating
them -- see gf180-sar-adc's harness/cli.py, which is this file's fuller,
block-specific descendant.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import hashlib
import importlib.util
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import HARNESS_VERSION, selftest_summary
from . import toolchain as toolchain_mod
from .fleet import (
    CAPACITY_REFUSAL_CODES, LAUNCH_UNKNOWN_CODE, PARTIAL_LAUNCH_CODE, FleetError,
    FleetSubmission, fleet_lines, launched_jobs, partial_launch, run_grid_fleet,
)
from .corners import (
    Corner,
    CornerSelectionError,
    DuplicateArtifactError,
    build_grid,
    check_unique_artifact_ids,
    parse_corner_list,
    resolve_corners,
    sabotage,
    select_corner_names,
    supply_points,
)
from .pdk import Pdk, PdkConfigError, PdkNotFound, find_pdk
from .report import (
    RECORDS_DIR,
    RecordExists,
    analyze_grid,
    build_record,
    describe_failure,
    finalize_bundle,
    git_provenance,
    mark_incomplete,
    matrix_conformance,
    record_exists,
    reserve_record_id,
    write_netlist_snapshot,
    write_record,
)
from .runner import NgspiceMissing, absolute_path, ngspice_version, run_grid
from .testbench import discover, freeze, load

SIM_DIR = Path(__file__).resolve().parent.parent


def cmd_list(args: argparse.Namespace) -> int:
    experiments = discover(SIM_DIR)
    if not experiments:
        print("no experiments with a testbench/tb.json under sim/ yet")
        return 0
    for path in experiments:
        print(path.name)
    return 0


def _resolve_pdk() -> Pdk | None:
    try:
        return find_pdk(SIM_DIR)
    except (PdkNotFound, PdkConfigError) as exc:
        print(str(exc), file=sys.stderr)
        return None


def _select_corners(args: argparse.Namespace, tb) -> list[Corner] | None:
    """Resolve the run's corner selection, or print why not and return None.

    ``--corners`` (when given) overrides the manifest; otherwise the
    testbench manifest's ``corners`` is used (which itself defaults to
    corners.DEFAULT_CORNER_SET when the manifest omits it). Called before
    PDK resolution, simulator launch, or any evidence write, so a bad
    selection costs nothing.
    """
    try:
        cli_names = parse_corner_list(args.corners) if args.corners is not None else None
        return resolve_corners(select_corner_names(cli_names, tb.corners))
    except CornerSelectionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None


def _allocate_workspace(parent: Path | str, kind: str) -> Path | None:
    """Create this invocation's exclusive scratch workspace under ``parent``.

    ``parent`` is ``--workdir`` (or the experiment's default scratch root);
    it is created if missing and made absolute against the caller's cwd.
    The workspace itself is ``<parent>/<kind>-<UTC timestamp>-<random>/``,
    created atomically by :func:`tempfile.mkdtemp`, so concurrent
    invocations sharing a parent each get a directory no other run writes
    to. Called once per invocation, before any record is reserved or
    simulator worker started; returns ``None`` (after printing why) if the
    workspace cannot be created.
    """
    parent = absolute_path(parent)
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    try:
        parent.mkdir(parents=True, exist_ok=True)
        workspace = Path(tempfile.mkdtemp(prefix=f"{kind}-{stamp}-", dir=parent))
    except OSError as exc:
        print(f"error: could not create a scratch workspace under {parent}: {exc}",
              file=sys.stderr)
        return None
    print(f"scratch workspace: {workspace}", flush=True)
    return workspace


#: Subdirectory (of the evidence bundle or scratch workspace) holding the
#: run's frozen copy of the manifest and netlist fragment.
FROZEN_DIRNAME = "frozen"


def _freeze_inputs(tb, destination: Path) -> bool:
    """Freeze ``tb``'s captured inputs into ``destination``; False (after
    printing why) if that fails. Nothing has been simulated yet."""
    try:
        freeze(tb, destination)
    except OSError as exc:
        print(f"error: could not freeze testbench inputs into {destination}: {exc}",
              file=sys.stderr)
        return False
    return True


def _subset_reason_ok(matrix: dict, reason: str) -> bool:
    """May this *recorded* run proceed, given its matrix coverage?

    ``matrix`` is the report.matrix_conformance result for the selected
    points. A run covering the full mandated PVT matrix needs no justification. A subset is only recorded with a nonblank
    ``--subset-reason``; otherwise print the gaps and return False. Called
    after point selection and before any workspace is allocated, bundle
    reserved, or simulator worker launched. The reason documents an
    intentional limitation -- the record still says "Subset of the mandated
    PVT matrix" with its gaps; it is not upgraded to full-matrix evidence.
    Disposable runs (--no-write / --sabotage) never reach this check.
    """
    if matrix["full"] or reason.strip():
        return True
    print("error: this run is a subset of the mandated PVT matrix ("
          + "; ".join(matrix["missing"]) + "); a recorded subset needs "
          "--subset-reason \"<why>\" (or explore it with --no-write)", file=sys.stderr)
    return False


def _supersedes_ok(tb, supersedes: str) -> bool:
    """Does a *recorded* run's ``--supersedes`` name a prior record?

    ``supersedes`` is the append-only evidence trail's only link from a
    correction to the record it replaces, and a record cannot be edited
    once written, so a dangling reference would be permanent. Blank means
    "no supersession". Otherwise the (already stripped) value must name a
    finished Markdown record of this same experiment
    (report.record_exists: ``records/<id>.md`` only -- a snapshot or bundle
    alone does not count, and a malformed id never reaches a path join).
    On failure print the nearest existing ids and return False; nothing is
    auto-corrected. Called before any workspace is allocated, bundle
    reserved, or simulator worker launched. Disposable runs (--no-write /
    --sabotage) never reach this check.
    """
    if not supersedes or record_exists(tb.experiment_dir, supersedes):
        return True
    records_dir = tb.experiment_dir / RECORDS_DIR
    known = sorted(p.stem for p in records_dir.glob("*.md")) if records_dir.is_dir() else []
    if not known:
        hint = "this experiment has no records yet"
    else:
        near = difflib.get_close_matches(supersedes, known, n=3)
        hint = ("nearest existing records: " + ", ".join(near)) if near else \
            ("no similar record id; most recent: " + ", ".join(known[-3:]))
    print(f"error: --supersedes {supersedes!r} does not name an existing record in "
          f"{records_dir} ({hint}); nothing was simulated", file=sys.stderr)
    return False


def _toolchain_preflight(
    pdk, allow_drift: bool, warn_on_override: bool = False, *, batch: bool = False
) -> "int | tuple[str, dict]":
    """Shared pin preflight for ``run`` and ``selftest``.

    Returns ``(ngspice_version, toolchain_summary)`` when simulation may
    proceed, else the exit code to return (diagnostic already printed).
    Malformed pins are never bypassable; drift is refused unless
    ``allow_drift``. Absent pin files keep the unpinned semantics.
    ``warn_on_override`` prints the drift when it is overridden (for
    commands with no saved Environment section to record it in).
    """
    try:
        ngspice = "worker pending" if batch else ngspice_version()
    except NgspiceMissing as exc:
        print(str(exc), file=sys.stderr)
        return 1

    try:  # a malformed pin file must not read as a satisfied toolchain
        pins = toolchain_mod.load_pins(SIM_DIR)
    except toolchain_mod.PinsError as exc:
        print(f"error: invalid toolchain pins: {exc}\n"
              "Fix sim/toolchain.json (or remove the bad key); nothing was simulated.",
              file=sys.stderr)
        return 1
    host_pins = dict(pins)
    if batch:
        host_pins.pop("ngspice_min_major", None)
    drifts = toolchain_mod.check(pdk.version, ngspice, sys.version.split()[0], host_pins)
    if drifts and not allow_drift:
        print(toolchain_mod.format_drifts(drifts), file=sys.stderr)
        return 3
    if drifts and warn_on_override:
        print("warning: --allow-toolchain-drift given; proceeding on a toolchain that "
              "does not match sim/toolchain.json. This result is qualified by the "
              "drift below.", file=sys.stderr)
        for drift in drifts:
            print(f"  - {drift}", file=sys.stderr)
    return ngspice, toolchain_mod.summary(drifts, pins, allowed=allow_drift)


#: Exit code of ``run`` / ``selftest`` when the batch fleet refused the
#: launch for capacity (klt's ``batch_no_capacity`` or
#: ``batch_concurrency_cap``, see ``fleet.CAPACITY_REFUSAL_CODES``):
#: transient, and the local grid is never fallen back to. Under
#: ``--submit-only`` it means the command launched nothing: a refusal beside a
#: confirmed launch is ``fleet.PARTIAL_LAUNCH_CODE`` and exits 1. A blocking
#: command also exits with it when a job was refused after others ran (another
#: shard, or a selftest's other grid), so a full retry can pay for those again.
EXIT_FLEET_CAPACITY = 4


def _execute(args, tb, pdk, points, workdir, log_dir=None, deck_prefix=""):
    """Run the grid on the selected backend.

    Returns ``(results, FleetRun | None)``, or ``(None, FleetError)`` when
    the fleet did not run it, or ``(None, FleetSubmission)`` after launch.
    ``FleetError.code`` says whether a failure is transient (a capacity
    refusal, ``CAPACITY_REFUSAL_CODES``) or a failure to establish what ran.
    """
    if getattr(args, "backend", "local") != "batch":
        local: dict = {"jobs": args.jobs}
        if log_dir is not None:
            local["log_dir"] = log_dir
        if hasattr(args, "num_threads"):
            local["num_threads"] = args.num_threads
        return run_grid(tb, pdk, points, workdir, **local), None
    try:
        run = run_grid_fleet(
            tb, pdk, points, workdir, log_dir=log_dir, deck_prefix=deck_prefix,
            timeout_s=args.unit_timeout, capacity_wait_s=args.capacity_wait,
            max_workers=args.max_workers, allow_drift=args.allow_toolchain_drift,
            max_units_per_job=getattr(args, "max_units_per_job", None),
            submit_only=getattr(args, "submit_only", False), attach_from=getattr(args, "attach_from", None),
        )
    except FleetError as exc:
        exc.grid = deck_prefix.rstrip("-")
        return None, exc
    if isinstance(run, FleetSubmission):
        label = deck_prefix.rstrip("-") or "grid"
        print(f"submitted {label} jobs: {', '.join(run.job_ids)} (receipt {run.receipt_path})", flush=True)
        return None, run
    p = run.provenance
    print(f"fleet: job {p.get('job_id')} on {p.get('instance_type')}: worker "
          f"{p.get('engine_version')}, worker PDK stamp {p.get('worker_pdk_stamp_text')}")
    for drift in p["toolchain"]["drift"]:
        print(f"warning: allowed worker toolchain drift: {drift}", file=sys.stderr)
    return run.results, run


def _fleet_failure(*failures: FleetError, launched: str = "") -> int:
    """Print why the fleet produced no result and return the exit code.

    The grids of one command fail independently, and the exit code speaks for
    all of them: a capacity refusal is the transient exit only if nothing else
    went wrong. An unconfirmed launch comes first, since its job may still
    start; a refusal beside another failure is named without the advice to
    resubmit, which would be wrong there.

    ``launched`` names the grids of the same command whose launch was
    confirmed (``fleet.launched_jobs``; a selftest's other grid under
    ``--submit-only``). Beside one, a refusal is a partial launch, and any
    other failure says which jobs are live as well.

    How to complete and collect the workspace is said last and only if every
    grid not launched can be completed: --attach-from starts no job, so
    completing one grid is no use while another has no way to start.
    """
    refused = [exc for exc in failures if exc.code in CAPACITY_REFUSAL_CODES]
    lasting = [exc for exc in failures if exc.code not in CAPACITY_REFUSAL_CODES]
    lasting.sort(key=lambda exc: exc.code != LAUNCH_UNKNOWN_CODE)
    if not lasting and not launched:
        return _report_fleet_failure(failures[0])
    if launched and not lasting:
        lasting = [partial_launch(exc, launched,
                                  ": another grid of this command, which started no job")
                   for exc in refused]
        refused, launched = [], ""
    rc = [_report_fleet_failure(exc) for exc in lasting][0]
    for exc in refused:
        print(f"error: the {exc.grid or 'other'} grid of this command was refused for fleet "
              f"capacity ({exc.code}). This workspace cannot be collected with --attach-from "
              f"while a job of either grid is not launched. {exc}", file=sys.stderr)
    if launched:
        print(f"Also launched by this command: {launched}.", file=sys.stderr)
    if all(exc.resume for exc in failures):
        print("To complete this submission instead, start only the shards not started: repeat "
              "klt's own submission on the same request and output directory, which launches no "
              f"job twice: {' and '.join(f'`{exc.resume}`' for exc in failures)}. Once "
              f"{'both have' if len(failures) > 1 else 'it has'} succeeded, collect this "
              "workspace with --attach-from.", file=sys.stderr)
    return rc


def _report_fleet_failure(exc: FleetError) -> int:
    if exc.code in CAPACITY_REFUSAL_CODES:
        print("error: the batch fleet refused a launch for capacity after the "
              f"wait budget ({exc.code}); no result was recorded. Transient: "
              f"resubmit later, or raise --capacity-wait. {exc}", file=sys.stderr)
        return EXIT_FLEET_CAPACITY
    if exc.code == LAUNCH_UNKNOWN_CODE:
        print(f"error: a batch fleet launch is unconfirmed ({exc.code}); no result was "
              "recorded. Its job may still start: collect or cancel it before "
              f"submitting this grid again. {exc}", file=sys.stderr)
        return 1
    if exc.code == PARTIAL_LAUNCH_CODE:
        print("error: the batch fleet refused a launch for capacity, but another launch "
              f"of this command is confirmed ({exc.code}); no result was recorded. {exc}",
              file=sys.stderr)
        return 1
    print(f"error: the grid did not run on the batch fleet ({exc.code}): {exc}",
          file=sys.stderr)
    return 3 if exc.code == "toolchain_drift" else 1


def _load_summarizer(tb):
    """The experiment's optional ``summarize.py`` (block extension).

    A per-experiment hook for evidence the generic record has no section
    for: a ``summarize(record, results, tb) -> list[str]`` function whose
    Markdown bullets are appended to the record's Evidence section, computed
    from the very results the record's verdict was read from. Returns
    ``(callable, sha256 of the module file)`` or ``(None, "")``.
    """
    path = tb.experiment_dir / "summarize.py"
    if not path.is_file():
        return None, ""
    spec = importlib.util.spec_from_file_location(f"_summary_{tb.experiment}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, "summarize", None)
    if not callable(fn):
        raise ValueError(f"{path}: defines no callable summarize(record, results, tb)")
    return fn, hashlib.sha256(path.read_bytes()).hexdigest()


def cmd_run(args: argparse.Namespace) -> int:
    try:
        tb = load(args.experiment)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    corners = _select_corners(args, tb)
    if corners is None:
        return 2

    pdk = _resolve_pdk()
    if pdk is None:
        return 1

    pre = _toolchain_preflight(pdk, args.allow_toolchain_drift, batch=args.backend == "batch")
    if isinstance(pre, int):
        return pre
    ngspice, tc_summary = pre

    if args.sabotage:
        corners = sabotage(corners)
        args.no_write = True  # a sabotaged run must never enter the evidence tree

    temperatures = tb.temperatures_c
    supplies = supply_points(tb.nominal_supply_v, tb.supply_tolerance)
    points = build_grid(corners, temperatures, supplies)
    try:  # before any record/bundle is reserved or worker launched
        check_unique_artifact_ids(points)
    except DuplicateArtifactError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    # A recorded run judges its requested coverage once: admission reads this
    # matrix and the saved record carries the same one.
    matrix = None
    if not args.no_write:
        matrix = matrix_conformance(tb, points)
        if not _subset_reason_ok(matrix, getattr(args, "subset_reason", "")):
            return 2
    args.supersedes = (args.supersedes or "").strip()
    if not args.no_write and not _supersedes_ok(tb, args.supersedes):
        return 2

    started = _dt.datetime.now(_dt.timezone.utc)
    git = git_provenance(SIM_DIR.parent)

    # This invocation's own scratch workspace (see the module docstring),
    # allocated before any record is reserved so a failure here leaves
    # nothing behind that looks like evidence.
    workdir = _allocate_workspace(
        args.workdir or tb.experiment_dir / "_build",
        "sabotage" if args.sabotage else "nowrite" if args.no_write else "run",
    )
    if workdir is None:
        return 1
    if args.no_write or getattr(args, "submit_only", False):
        # Disposable run: decks, logs and the frozen inputs stay in the
        # workspace, nothing is reserved or recorded.
        if not _freeze_inputs(tb, workdir / FROZEN_DIRNAME):
            return 1
        return _simulate_and_record(
            args, tb, pdk, points, workdir, None,
            started, git, ngspice, tc_summary, record_id=None,
        )

    # Recorded run: reserve the record id -- and with it the evidence bundle
    # corners/<record-id>/ -- *before* simulating, so every raw log and deck
    # lands in a directory this run alone owns and no later run overwrites.
    try:
        record_id, bundle = reserve_record_id(SIM_DIR.parent, tb.experiment_dir, started, git)
    except OSError as exc:
        print(f"error: could not reserve an evidence bundle: {exc}", file=sys.stderr)
        return 1
    try:
        # Freeze before any point launches: every deck includes this copy,
        # and the bundle keeps the exact inputs beside the evidence.
        if not _freeze_inputs(tb, bundle / FROZEN_DIRNAME):
            mark_incomplete(bundle, "could not freeze testbench inputs")
            return 1
        rc = _simulate_and_record(
            args, tb, pdk, points, workdir, bundle, started, git, ngspice, tc_summary,
            record_id=record_id, matrix=matrix,
        )
    except BaseException as exc:
        # Interrupted or crashed: keep the diagnostics, say plainly that this
        # bundle has no finished record, and let the exception propagate.
        mark_incomplete(bundle, f"run aborted: {type(exc).__name__}: {exc}")
        raise
    if rc is None:
        mark_incomplete(bundle, "record could not be written (see stderr of that run)")
        return 1
    return rc


def _simulate_and_record(
    args, tb, pdk, points, workdir, log_dir, started, git, ngspice, tc_summary, record_id,
    matrix: dict | None = None,
) -> int | None:
    """Run the grid and, for a recorded run (``record_id`` set), write its
    snapshot and record. Returns the exit code, or ``None`` if a reserved
    record could not be written. ``matrix`` is the preflight's
    matrix_conformance result for these ``tb`` and ``points``, stored in the
    record as is."""
    results, fleet = _execute(args, tb, pdk, points, workdir, log_dir=log_dir)
    if isinstance(fleet, FleetSubmission):
        return 0
    if results is None:
        if log_dir is not None:
            mark_incomplete(log_dir, (
                f"fleet launch unconfirmed: {fleet.code}: {fleet}"
                if fleet.code == LAUNCH_UNKNOWN_CODE
                else f"fleet launch partial: {fleet.code}: {fleet}"
                if fleet.code == PARTIAL_LAUNCH_CODE
                else f"fleet run did not happen: {fleet.code}"))
        return _fleet_failure(fleet)

    # One evaluation of the finished grid: the diagnostics printed below
    # and, on a recorded run, the record's verdict (build_record's
    # ``analysis=``) both read it, so what is printed is what was saved.
    analysis = analyze_grid(tb, points, results)

    n_ok = analysis["n_ok"]
    print(f"{n_ok}/{len(results)} points ok")

    for failure in analysis["failures"]:
        print(f"FAIL: {describe_failure(failure)}", file=sys.stderr)

    _print_reconciliation(analysis["reconciliation"])

    if record_id is None:
        print("--no-write (or --sabotage): nothing recorded")
        print(f"decks and logs: {workdir}")
        ok = (
            analysis["reconciliation"]["complete"]
            and not analysis["failures"]
            and n_ok == len(results)
        )
        return 0 if ok else 1

    wall_seconds = (_dt.datetime.now(_dt.timezone.utc) - started).total_seconds()
    # The engine that simulated the points: the worker's, on the fleet.
    engine = fleet.provenance["engine_version"] if fleet is not None else ngspice
    if fleet is not None:
        tc_summary = fleet.provenance["toolchain"]
    record = build_record(
        tb, pdk, points, results, engine, SIM_DIR.parent, record_id,
        started.isoformat(), wall_seconds, claim=args.claim or tb.claim,
        supersedes=args.supersedes or "", subset_reason=getattr(args, "subset_reason", ""),
        git=git, toolchain=tc_summary, evidence_dir=log_dir,
        analysis=analysis, matrix=matrix,
    )
    if fleet is not None:
        record["environment"]["fleet"] = dict(fleet.provenance)
        record["_evidence_lines"] = [
            *(record.get("_evidence_lines") or []), *fleet_lines(fleet, tb.experiment_dir),
        ]
    summarizer, summarizer_sha = _load_summarizer(tb)
    if summarizer is not None:
        try:
            extra = summarizer(dict(record), list(results), tb)
        except Exception as exc:  # a broken hook must not mint a half record
            mark_incomplete(log_dir, f"summarize.py failed: {type(exc).__name__}: {exc}")
            print(f"error: {tb.experiment_dir / 'summarize.py'}: {exc}", file=sys.stderr)
            return None
        record["_evidence_lines"] = [
            *(record.get("_evidence_lines") or []),
            f"- **Per-point summary**: `summarize.py` sha256 `{summarizer_sha}`",
            *extra,
        ]
    try:
        write_netlist_snapshot(tb, tb.experiment_dir, record_id)
        path = write_record(record, tb.experiment_dir)
        if log_dir is not None:
            finalize_bundle(log_dir)
    except RecordExists as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None
    print(f"wrote {path}")
    print(f"raw logs and decks: {log_dir}")
    # The exit status is the record's verdict, so the two cannot disagree.
    return 0 if record["status"] in PASSING_STATUSES else 1


#: Record verdicts a recorded `run` exits 0 for (``error`` / ``fail`` exit 1).
PASSING_STATUSES = frozenset({"pass", "characterized"})


def _print_reconciliation(reconciliation: dict) -> None:
    """Explain, on stderr, why a result set does not match its grid."""
    if reconciliation["complete"]:
        return
    print(f"ERROR: results do not reconcile with the requested grid "
          f"({reconciliation['results']} result(s) for "
          f"{reconciliation['requested']} requested point(s))", file=sys.stderr)
    for problem in reconciliation["problems"]:
        print(f"  - {problem}", file=sys.stderr)
    for kind in ("missing", "duplicate", "unexpected"):
        samples = reconciliation.get(f"{kind}_samples") or []
        if samples:
            shown = ", ".join(
                f"{s['corner']}/{s['temp_c']:g}C/{s['vdd']:g}V" for s in samples)
            more = reconciliation[kind] - len(samples)
            print(f"    {kind}: {shown}" + (f" (+{more} more)" if more > 0 else ""),
                  file=sys.stderr)


def _grid_incomplete(analysis: dict, results, measure_names) -> str | None:
    """Why a selftest grid cannot support a sensitivity verdict, or None.

    ``analysis`` is the grid's :func:`report.analyze_grid` evaluation. A grid
    is usable only if its results reconcile with the requested points --
    exactly one per point, none for a point never requested
    (``analysis["reconciliation"]``, the check a recorded run's verdict
    rests on, so a result list with a duplicated and a missing point is
    refused here however long it is) -- and every result is status ``ok``
    (``analysis["n_ok"]``) with no ``missing`` and every requested
    measurement present (``axis_sensitivity`` silently drops anything
    else).
    """
    reconciliation = analysis["reconciliation"]
    if not reconciliation["complete"]:
        return (
            f"results do not reconcile with the requested grid "
            f"({reconciliation['results']} results for "
            f"{reconciliation['requested']} requested points): "
            + ", ".join(reconciliation["problems"])
        )
    n_ok = analysis["n_ok"]
    if n_ok != len(results):
        status = next(r.status for r in results if r.status != "ok")
        return f"{len(results) - n_ok}/{len(results)} points did not succeed (status {status})"
    for r in results:
        absent = sorted({*r.missing, *(n for n in measure_names if n not in r.measurements)})
        if absent:
            return f"point is missing measurements: {', '.join(absent)}"
    return None


def _process_floor_names(tb) -> list[str]:
    """Measurements whose ``checks`` declare a ``process`` axis floor
    (``min_spread_pct_by_axis``) -- the per-measure contract the negative
    control must prove both halves of: the floor holds normally and breaks
    when every family is sabotaged to typical."""
    return [
        name
        for name, spec in (tb.checks or {}).items()
        if "process" in (spec.get("min_spread_pct_by_axis") or {})
    ]


def _axis_floor_failures(analysis: dict, axis="process"):
    """The ``min_spread_pct_by_axis`` failures for ``axis`` only, read from
    the grid's :func:`report.analyze_grid` evaluation -- so the selftest's
    verdict on a floor is the very one a recorded ``run`` would enforce on
    the same numbers."""
    return [
        f
        for f in analysis["failures"]
        if f.get("kind") == "min_spread_pct_by_axis" and f.get("axis") == axis
    ]


def cmd_selftest(args: argparse.Namespace) -> int:
    """Negative-control self-test: sabotaged corners must fail sensitivity."""
    try:
        tb = load(args.experiment)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Same selection contract as `run`: --corners, else the manifest, else
    # the generic default -- so the negative control exercises the corners
    # the testbench actually records evidence with.
    normal = _select_corners(args, tb)
    if normal is None:
        return 2
    if len({corner.sections for corner in normal}) < 2:
        names = ", ".join(corner.name for corner in normal)
        print(f"error: selftest needs at least two corners with different model sections "
              f"to show corner switching takes effect; selection resolves to: {names}",
              file=sys.stderr)
        return 2

    pdk = _resolve_pdk()
    if pdk is None:
        return 1

    # Same pin preflight as `run`, before any workspace or grid launch.
    pre = _toolchain_preflight(
        pdk, args.allow_toolchain_drift, warn_on_override=True, batch=args.backend == "batch"
    )
    if isinstance(pre, int):
        return pre

    sabotaged = sabotage(normal)
    temperatures = tb.temperatures_c
    supplies = supply_points(tb.nominal_supply_v, tb.supply_tolerance)

    normal_points = build_grid(normal, temperatures, supplies)
    sabotaged_points = build_grid(sabotaged, temperatures, supplies)

    # One exclusive workspace per invocation, with the two grids as children,
    # so concurrent selftests never share a deck.
    workdir = _allocate_workspace(args.workdir or tb.experiment_dir / "_selftest", "selftest")
    if workdir is None:
        return 1
    if not _freeze_inputs(tb, workdir / FROZEN_DIRNAME):
        return 1
    # Locally each grid has its own scratch subdirectory. On the fleet both
    # grids' decks sit beside the one frozen fragment this selftest froze
    # into workdir/frozen, so there only the logs are split, by subdirectory
    # and deck prefix.
    def _grid(grid_points, name):
        if getattr(args, "backend", "local") == "batch":
            return _execute(
                args, tb, pdk, grid_points, workdir, log_dir=workdir / name,
                deck_prefix=f"{name}-",
            )
        return run_grid(tb, pdk, grid_points, workdir / name, jobs=args.jobs), None

    # The two grids are independent; on the fleet they are submitted together.
    with ThreadPoolExecutor(2 if args.backend == "batch" else 1) as pool:
        (normal_results, normal_fleet), (sabotaged_results, sabotaged_fleet) = pool.map(
            _grid, (normal_points, sabotaged_points), ("normal", "sabotaged")
        )
    grids = (("normal", normal_fleet), ("sabotaged", sabotaged_fleet))
    failures = [o for _, o in grids if isinstance(o, FleetError)]
    if failures:
        # Under --submit-only the other grid may be launched already.
        return _fleet_failure(*failures, launched="; ".join(
            launched_jobs([f"{name} grid (job {', '.join(o.job_ids)})"],
                          o.request_path, o.receipt_path)
            for name, o in grids if isinstance(o, FleetSubmission)))
    if isinstance(normal_fleet, FleetSubmission) and isinstance(sabotaged_fleet, FleetSubmission):
        return 0

    # One evaluation of each finished grid -- the same analyze_grid a
    # recorded run reads. The completeness check, the sensitivity verdict
    # and the process-floor checks below all read these two dicts.
    normal_analysis = analyze_grid(tb, normal_points, normal_results)
    sabotaged_analysis = analyze_grid(tb, sabotaged_points, sabotaged_results)

    measure_names = list(tb.measure)
    # Simulator failure is not a collapsed sensitivity: both grids must be
    # complete and successful before process movement is judged. Scratch
    # dirs are kept for diagnosis.
    for label, analysis, results in (
        ("normal", normal_analysis, normal_results),
        ("sabotaged", sabotaged_analysis, sabotaged_results),
    ):
        problem = _grid_incomplete(analysis, results, measure_names)
        if problem:
            print(f"FAIL: {label} grid incomplete or failed — {problem}; "
                  f"diagnostics kept in {workdir}", file=sys.stderr)
            return 1
    normal_sensitivity = normal_analysis["sensitivity"]
    sabotaged_sensitivity = sabotaged_analysis["sensitivity"]

    process_moved_normally = any(
        (normal_sensitivity.get(name) or {}).get("process", {}).get("max_pct") not in (None, 0)
        for name in measure_names
    )
    process_moved_sabotaged = any(
        (sabotaged_sensitivity.get(name) or {}).get("process", {}).get("max_pct") not in (None, 0)
        for name in measure_names
    )

    # Sabotage keeps corner names, so a verifiable process comparison still
    # shows >= 2 levels; a measure with a zero mean has no defined spread, so
    # at least one measure must yield a measured (possibly zero) spread.
    sab_process = [(sabotaged_sensitivity.get(n) or {}).get("process", {}) for n in measure_names]
    if any(p.get("levels", 0) < 2 for p in sab_process) or all(
        p.get("max_pct") is None for p in sab_process
    ):
        print("FAIL: sabotaged grid has no measurable process comparison "
              "(fewer than two process levels or no defined spread)", file=sys.stderr)
        return 1
    if not process_moved_normally:
        print("FAIL: process corner had no measurable effect even without sabotage — "
              "the corner sweep may not be taking effect at all", file=sys.stderr)
        return 1
    if process_moved_sabotaged:
        print("FAIL: sabotaged run still shows process-corner sensitivity — corner "
              "switching is not taking effect (every corner simulated as typical)",
              file=sys.stderr)
        return 1

    # Per-measure negative control: every measurement that declares a process
    # spread floor must MEET it normally (per family -- a floor on a diode or
    # resistor measure is what proves that family's sections are really being
    # switched, which the any-measure checks above cannot see) and must FAIL
    # it when sabotaged. The failures come from the same analyze_grid
    # evaluation a recorded run uses, so the floors mean the same thing
    # here as they do in evidence.
    floor_names = _process_floor_names(tb)
    if floor_names:
        normal_floors = _axis_floor_failures(normal_analysis)
        for failure in normal_floors:
            print(f"FAIL: normal run misses its own process floor — "
                  f"{describe_failure(failure)}", file=sys.stderr)
            return 1
        for name in floor_names:
            stats = sabotaged_sensitivity[name]["process"]
            if stats["undefined_slices"] or stats["max_pct"] is None:
                print(f"FAIL: sabotaged process spread for {name} is undefined",
                      file=sys.stderr)
                return 1
        sabotaged_floors = _axis_floor_failures(sabotaged_analysis)
        unbroken = [
            name for name in floor_names
            if name not in {f.get("measurement") for f in sabotaged_floors}
        ]
        if unbroken:
            print(f"FAIL: sabotaged run still passes the process floor for "
                  f"{', '.join(unbroken)} — that family's corner sections are "
                  f"not taking effect", file=sys.stderr)
            return 1
    evidence = selftest_summary.render(
        workdir, tb, normal_analysis, sabotaged_analysis,
        (("Normal", normal_fleet), ("Sabotaged", sabotaged_fleet)),
    )
    (workdir / selftest_summary.FILENAME).write_text(evidence)
    print("ok: corner switching demonstrably changes the simulated result")
    return 0


def _int_at_least(minimum: int):
    """argparse type: an integer >= minimum, else a usage error (exit 2)."""
    def parse(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid integer value: {text!r}") from None
        if value < minimum:
            raise argparse.ArgumentTypeError(f"must be >= {minimum} (got {value})")
        return value
    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sim-harness", description=__doc__)
    parser.add_argument("--version", action="version", version=f"sim-harness-core {HARNESS_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list experiments with a testbench")
    p_list.set_defaults(func=cmd_list)

    p_run = sub.add_parser("run", help="run a testbench's PVT grid")
    p_run.add_argument("experiment", help="sim/<experiment-slug>/ (or its testbench/ dir)")
    p_run.add_argument("--corners", default=None,
                       help="comma-separated corner or corner-set names; overrides the "
                            "manifest's 'corners' (default: the manifest's selection)")
    p_run.add_argument("--jobs", type=_int_at_least(1), default=1)
    p_run.add_argument("--num-threads", type=_int_at_least(0), default=0)
    p_run.add_argument("--workdir", default="",
                       help="parent directory for this run's own scratch workspace "
                            "(default: sim/<slug>/_build/)")
    p_run.add_argument("--claim", default="")
    p_run.add_argument("--supersedes", default="")
    p_run.add_argument("--subset-reason", default="",
                       help="why this recorded run covers only part of the mandated PVT "
                            "matrix; required (nonblank) for a recorded subset, recorded "
                            "verbatim beside the subset warning; not needed for a "
                            "full-matrix, --no-write or --sabotage run")
    p_run.add_argument("--no-write", action="store_true", help="simulate but write no record")
    p_run.add_argument("--sabotage", action="store_true",
                        help="force every corner to typical (implies --no-write)")
    p_run.add_argument("--allow-toolchain-drift", action="store_true")
    _backend_arguments(p_run)
    p_run.set_defaults(func=cmd_run)

    p_selftest = sub.add_parser("selftest", help="negative-control corner-switching self-test")
    p_selftest.add_argument("experiment")
    p_selftest.add_argument("--corners", default=None,
                            help="comma-separated corner or corner-set names; overrides the "
                                 "manifest's 'corners' (default: the manifest's selection)")
    p_selftest.add_argument("--jobs", type=_int_at_least(1), default=1)
    p_selftest.add_argument("--workdir", default="",
                            help="parent directory for this selftest's own scratch "
                                 "workspace (default: sim/<slug>/_selftest/)")
    p_selftest.add_argument("--allow-toolchain-drift", action="store_true",
                            help="proceed despite toolchain drift (printed as a warning; "
                                 "malformed pins still fail)")
    _backend_arguments(p_selftest)
    p_selftest.set_defaults(func=cmd_selftest)

    return parser


def _backend_arguments(sub: argparse.ArgumentParser) -> None:
    """The executor selection shared by ``run`` and ``selftest``."""
    sub.add_argument("--backend", choices=("local", "batch"), default="local",
                     help="local: one ngspice -b per point here (default). batch: the "
                          "same decks as one klt sim deck-list job on the SPICE batch "
                          "fleet; a capacity refusal that launched nothing is transient "
                          "(exit 4) and never falls back")
    execution = sub.add_mutually_exclusive_group()
    execution.add_argument("--submit-only", action="store_true",
                           help="batch only: save the launch receipts in scratch and return before collection")
    execution.add_argument("--attach-from", type=Path, metavar="WORKSPACE",
                           help="batch only: collect the jobs in a previous workspace with the same bench and options")
    sub.add_argument("--unit-timeout", type=_int_at_least(1), default=300,
                     help="batch only: per-point wall-clock budget on the worker (s)")
    sub.add_argument("--capacity-wait", type=_int_at_least(0), default=600,
                     help="batch only: how long a launch refused for fleet capacity is "
                          "retried with backoff (s), the operator rule for every submit")
    sub.add_argument("--max-units-per-job", type=_int_at_least(1), default=None,
                     help="batch only: split the grid into concurrent fleet jobs of at "
                          "most this many points")
    sub.add_argument("--max-workers", type=_int_at_least(1), default=None,
                     help="batch only: worker-pool size to request; the worker clamps it "
                          "to its own bound and the report records the pool that ran")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (getattr(args, "submit_only", False) or getattr(args, "attach_from", None)) and args.backend != "batch":
        parser.error("--submit-only and --attach-from require --backend batch")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

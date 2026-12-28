"""Repository-owned signoff checks: append-only records and the DR-0010 claims scan.

Two PDK-free checks. ``.github/workflows/signoff.yml`` runs both on every pull
request and every push to ``main``; ``npm run lint`` runs both locally; and the
T1 item 10 attestation (``signoff/item-10-inventory.json``) runs both as audit
commands under ``klt signoff --attest 10``. Standard library only: neither
needs a simulator, a PDK or ``klt``.

``records`` -- append-only evidence
-----------------------------------
Every tracked path with a ``records/`` directory component, at any depth, is
recorded evidence and immutable once committed (CLAUDE.md; sim/README.md,
"Records are append-only evidence"). The check compares two Git trees and
fails when a protected path present at the base is missing, modified,
mode-changed or type-changed at the head. Added record files are accepted: a
correction is a new record. A rename or move is a deletion of the original and
is rejected; a copy that keeps the original is an addition and passes. Edits
to paths outside a ``records/`` directory are free.

``claims`` -- DR-0010 prohibited-claims text check
---------------------------------------------------
``spec/decisions/0010-claims.md`` (Verification) requires an automated,
repository-wide text check on every change, over the full scope of
target-spec row 10: every tracked file in the working tree (the ``git grep``
scope), every commit message in the change's revision range, and the pull
request title and body. A violation is one of two things:

* a prohibited *figure*: a number followed by an ionizing-exposure unit of the
  rad, gray, sievert, roentgen or rem family, with its optional silicon
  qualifier, or by coulomb per kilogram;
* a prohibited *citation*: a military specification designation.

A sentence that only states the prohibition carries neither, and is not a
violation: the decision record's own distinction, kept mechanical. Binary
files (a NUL byte in their first 8 KiB) and symlinks are not scanned;
untracked files are not part of a change until they are added.

Comparison revisions
--------------------
In CI (``GITHUB_ACTIONS`` or ``CI`` set) the event decides, and nothing is
ever skipped. Revisions and PR metadata travel as environment values, never
interpolated into a script:

  ``pull_request``   records: the first parent of the checked-out PR merge
                     commit to that merge commit. HEAD must have exactly two
                     parents: the second is the PR head SHA, the first is the
                     event's base SHA or a descendant of it (the base branch
                     may move before the test merge is computed).
                     claims: messages from merge-base(base, head) to PR head.
                     The PR title and body are read from the event payload at
                     ``GITHUB_EVENT_PATH``, falling back to ``SIGNOFF_PR_TITLE``
                     / ``SIGNOFF_PR_BODY``.
  ``push``           the event's ``before`` .. ``after``. There is no PR
                     metadata on a push.
  anything else      unsupported: exit 2.

Locally:

  ``--base REV [--head REV]``       the given revisions, compared directly;
  ``--base REV --merge-base``       from merge-base(base, head) to head;
  (neither)                         records: origin/main to its merge with HEAD.
                                    claims: merge-base(origin/main, HEAD) .. HEAD.
                                    Without a comparison baseline, ``records``
                                    prints SKIP and ``claims`` scans the tree only.
  ``--pr-title-file`` / ``--pr-body-file``
                                    PR metadata to scan; or ``SIGNOFF_PR_TITLE``
                                    / ``SIGNOFF_PR_BODY``.

Usage, from the repository root::

    python3 signoff/check.py records [--base REV] [--head REV] [--merge-base]
    python3 signoff/check.py claims [--base REV] [--head REV] [--merge-base]
        [--pr-title-file FILE] [--pr-body-file FILE]

Exit 0 pass, 1 a violation, 2 a required input could not be read.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from bisect import bisect_right
from collections import namedtuple
from itertools import groupby
from pathlib import Path

PROG = "signoff/check.py"

ENV_EVENT = "SIGNOFF_EVENT"
ENV_PR_BASE = "SIGNOFF_PR_BASE_SHA"
ENV_PR_HEAD = "SIGNOFF_PR_HEAD_SHA"
ENV_PUSH_BEFORE = "SIGNOFF_PUSH_BEFORE"
ENV_PUSH_AFTER = "SIGNOFF_PUSH_AFTER"
ENV_PR_TITLE = "SIGNOFF_PR_TITLE"
ENV_PR_BODY = "SIGNOFF_PR_BODY"

SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
ZERO_RE = re.compile(r"^0+$")
RECORDS_DIR_RE = re.compile(r"(?:^|/)records/")

_NUMBER = r"[+-]?\d+(?:[.,]\d+)*"
_POWER = (
    r"(?:\s*\^\s*\{?\d+\}?|\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]+|\s*[eE][+-]?\d+"
    r"|\s*[×xX*·]\s*10(?:\s*\^\s*\{?\d+\}?|\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]+)?)?"
)
_EXPOSURE_UNIT = (
    r"(?:[cmunµμkMGT]?(?:rads?|Gy|Sv|rems?)"
    r"|(?:(?:centi|milli|micro|nano|kilo|mega|giga|tera)-?)?(?:rad|gray|sievert|roentgen|röntgen|rem)s?"
    r"|(?-i:[cmunµμkMGT]R|(?P<bare_r>R))(?!\w)"
    r"|C/kg|coulombs?\s+per\s+kilogram)(?:\s*\(\s*Si\s*\))?"
)
EXPOSURE_FIGURE_RE = re.compile(
    rf"(?<!\w){_NUMBER}{_POWER}\s*{_EXPOSURE_UNIT}(?![A-Za-z])", re.IGNORECASE
)
_COMPONENT = r"(?:jumpers?|resistors?|shunts?|links?|R\d+)"
_COMPONENT_BEFORE = re.compile(rf"\b{_COMPONENT}\s*(?:[=:]\s*)?$", re.IGNORECASE)
_COMPONENT_AFTER = re.compile(rf"(?:\s+|-){_COMPONENT}\b", re.IGNORECASE)
MILITARY_SPEC_RE = re.compile(
    r"\bMIL[-\s]?(?:STD|PRF|DTL|SPECS?|HDBK)[-\s]?\d{1,6}[A-Z]*\b"
    r"|\bMIL-[A-Z]{1,4}-\d{1,6}[A-Z]*\b",
    re.IGNORECASE,
)
RULES = (
    ("ionizing-exposure figure", EXPOSURE_FIGURE_RE),
    ("military specification designation", MILITARY_SPEC_RE),
)

BINARY_SNIFF_BYTES = 8192

Hit = namedtuple("Hit", ["location", "kind", "match", "line"])
Revisions = namedtuple("Revisions", ["base", "head", "prefix"])


class BaselineError(Exception):
    """A required input could not be read (exit 2)."""


def is_resistor_value(match: re.Match) -> bool:
    """A bare R beside a component name or designator denotes resistance."""
    if match.lastgroup != "bare_r" or match.end("bare_r") != match.end():
        return False
    return bool(
        _COMPONENT_AFTER.match(match.string, match.end())
        or _COMPONENT_BEFORE.search(match.string, 0, match.start())
    )


def find_violations(text: str, locate) -> list[Hit]:
    """Every prohibited figure or designation in ``text``.

    Matches can span wrapped lines within a paragraph. ``locate(lineno)``
    names the first line of a match for the report (``path:line``,
    ``commit <sha> (<subject>): line <n>``, ``pull-request title:<n>``).
    """
    hits: list[Hit] = []
    numbered_lines = enumerate(text.splitlines(), start=1)
    for blank, group in groupby(numbered_lines, key=lambda row: not row[1].strip()):
        if blank:
            continue
        line_numbers, lines = zip(*group)
        paragraph = "\n".join(lines)
        line_ends = [newline.start() for newline in re.finditer("\n", paragraph)]
        matches = (
            (match.start(), kind, match.group(0))
            for kind, pattern in RULES
            for match in pattern.finditer(paragraph)
            if not is_resistor_value(match)
        )
        for start, kind, matched in sorted(matches):
            line_index = bisect_right(line_ends, start)
            hits.append(Hit(locate(line_numbers[line_index]), kind, matched, lines[line_index]))
    return hits


def is_record(path: str) -> bool:
    """True when ``path`` (repository-relative) sits under a ``records/`` directory."""
    return bool(RECORDS_DIR_RE.search(path))


def git(repo: Path, *args: str, allow_no_match: bool = False) -> subprocess.CompletedProcess:
    command = ["git", *args]
    try:
        proc = subprocess.run(command, cwd=repo, capture_output=True, check=False)
    except OSError as exc:
        raise BaselineError(f"cannot run {shlex.join(command)}: {exc}") from exc
    if proc.returncode and not (allow_no_match and proc.returncode == 1):
        detail = os.fsdecode(proc.stderr).strip()
        raise BaselineError(f"{shlex.join(command)} exited {proc.returncode}: {detail}")
    return proc


def resolve(repo: Path, rev: str) -> str | None:
    """Resolve ``rev`` to a commit SHA, or None when it is not available."""
    if not rev or rev.startswith("-"):
        return None
    proc = git(
        repo,
        "rev-parse",
        "--verify",
        "--quiet",
        "--end-of-options",
        rev + "^{commit}",
        allow_no_match=True,
    )
    if proc.returncode != 0:
        return None
    return os.fsdecode(proc.stdout).strip()


def merge_base(repo: Path, a: str, b: str) -> str | None:
    proc = git(repo, "merge-base", a, b, allow_no_match=True)
    if proc.returncode != 0:
        return None
    return os.fsdecode(proc.stdout).strip().splitlines()[0]


def is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    proc = git(repo, "merge-base", "--is-ancestor", ancestor, descendant, allow_no_match=True)
    return proc.returncode == 0


def is_shallow(repo: Path) -> bool:
    proc = git(repo, "rev-parse", "--is-shallow-repository")
    return os.fsdecode(proc.stdout).strip() == "true"


def in_ci(env: dict[str, str]) -> bool:
    for key in ("GITHUB_ACTIONS", "CI"):
        value = env.get(key, "").strip().lower()
        if value and value not in ("0", "false", "no"):
            return True
    return False


def event_name(env: dict[str, str]) -> str:
    return env.get(ENV_EVENT, "").strip() or env.get("GITHUB_EVENT_NAME", "").strip()


def event_payload(env: dict[str, str]) -> dict:
    path = env.get("GITHUB_EVENT_PATH", "")
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise BaselineError(f"cannot read GITHUB_EVENT_PATH {path!r}: {exc}") from exc
    return data if isinstance(data, dict) else {}


def _dig(data: dict, *keys: str) -> str | None:
    cur: object = data
    for key in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur if isinstance(cur, str) else None


def _need_sha(repo: Path, label: str, value: str | None, source: str) -> str:
    if not value:
        raise BaselineError(
            f"{label} is missing (expected from {source}); the Signoff workflow must "
            "pass it -- see .github/workflows/signoff.yml. Refusing to skip in CI"
        )
    if not SHA_RE.match(value):
        raise BaselineError(f"{label} {value!r} is not a full commit SHA")
    if ZERO_RE.match(value):
        raise BaselineError(
            f"{label} is the all-zero SHA; there is no previous commit to compare "
            "against. This workflow only runs on an existing main branch, so this "
            "is unsupported -- refusing to skip in CI"
        )
    sha = resolve(repo, value)
    if sha is None:
        hint = (
            " (the clone is shallow: use actions/checkout fetch-depth: 0)"
            if is_shallow(repo)
            else ""
        )
        raise BaselineError(
            f"{label} {value} is not available in this clone{hint}; fetch it "
            f"explicitly (git fetch origin {value}) before running this check"
        )
    return sha


def ci_revisions(repo: Path, env: dict[str, str], command: str) -> Revisions:
    """The comparison revisions for a CI run; never skips."""
    event = event_name(env)
    if not event:
        raise BaselineError(
            f"running in CI but no event name ({ENV_EVENT} / GITHUB_EVENT_NAME); refusing to skip"
        )
    payload = event_payload(env)
    if event == "pull_request":
        base = _need_sha(
            repo,
            "pull request base SHA",
            env.get(ENV_PR_BASE, "").strip() or _dig(payload, "pull_request", "base", "sha"),
            f"{ENV_PR_BASE} or pull_request.base.sha",
        )
        head = _need_sha(
            repo,
            "pull request head SHA",
            env.get(ENV_PR_HEAD, "").strip() or _dig(payload, "pull_request", "head", "sha"),
            f"{ENV_PR_HEAD} or pull_request.head.sha",
        )
        if command == "records":
            # actions/checkout checks out GitHub's test merge on pull_request.
            lineage = git(repo, "rev-list", "--parents", "-1", "HEAD").stdout
            merge, *parents = lineage.decode().split()
            # The base branch may have moved past the event's base SHA by the
            # time the test merge was computed, so compare from the merge's own
            # first parent once it is shown to descend from that SHA.
            if len(parents) != 2 or parents[1] != head or not is_ancestor(repo, base, parents[0]):
                raise BaselineError(
                    f"expected the PR merge of {base} (or a descendant of it) and {head} "
                    f"at HEAD, found {merge} with parents [{', '.join(parents)}]"
                )
            return Revisions(parents[0], merge, "")
        mb = merge_base(repo, base, head)
        if mb is None:
            hint = " (the clone is shallow: use fetch-depth: 0)" if is_shallow(repo) else ""
            raise BaselineError(f"no merge base between PR base {base} and PR head {head}{hint}")
        return Revisions(mb, head, f"merge-base({base[:12]}, {head[:12]}) = ")
    if event == "push":
        before = _need_sha(
            repo,
            "push before SHA",
            env.get(ENV_PUSH_BEFORE, "").strip() or _dig(payload, "before"),
            f"{ENV_PUSH_BEFORE} or event.before",
        )
        after = _need_sha(
            repo,
            "push after SHA",
            env.get(ENV_PUSH_AFTER, "").strip() or _dig(payload, "after"),
            f"{ENV_PUSH_AFTER} or event.after",
        )
        return Revisions(before, after, "")
    raise BaselineError(
        f"unsupported CI event {event!r}: only pull_request and push are supported; refusing to skip"
    )


def local_revisions(repo: Path, args: argparse.Namespace) -> tuple[Revisions | None, str]:
    """The comparison revisions for a local run, or (None, why there is nothing to compare)."""
    head_rev = args.head or "HEAD"
    head = resolve(repo, head_rev)
    if head is None:
        raise BaselineError(f"--head {head_rev!r} does not resolve to a commit")
    if args.base:
        base = resolve(repo, args.base)
        if base is None:
            raise BaselineError(f"--base {args.base!r} does not resolve to a commit")
        if args.merge_base:
            mb = merge_base(repo, base, head)
            if mb is None:
                raise BaselineError(f"no merge base between {args.base!r} and {head_rev!r}")
            return Revisions(mb, head, f"merge-base({args.base}, {head_rev}) = "), ""
        return Revisions(base, head, ""), ""
    upstream = resolve(repo, "origin/main")
    if upstream is None:
        return None, "origin/main is not available (pass --base REV to compare explicitly)"
    if upstream == head:
        return None, f"{head_rev} equals origin/main; nothing to compare"
    mb = merge_base(repo, upstream, head)
    if mb is None:
        return None, f"origin/main and {head_rev} share no history"
    if args.command == "records":
        if mb == upstream:
            return Revisions(upstream, head, ""), ""
        tree = git(repo, "merge-tree", "--write-tree", upstream, head).stdout.decode().strip()
        return Revisions(upstream, tree, "proposed merge tree: "), ""
    return Revisions(mb, head, f"merge-base(origin/main, {head_rev}) = "), ""


def determine_revisions(
    repo: Path, args: argparse.Namespace, env: dict[str, str]
) -> tuple[Revisions | None, str]:
    """Explicit revisions win; then the CI event; then the local default."""
    if args.base or args.head:
        return local_revisions(repo, args)
    if in_ci(env):
        return ci_revisions(repo, env, args.command), ""
    return local_revisions(repo, args)


def describe(revs: Revisions, sep: str) -> str:
    return f"{revs.prefix}{revs.base[:12]}{sep}{revs.head[:12]}"


def ls_tree(repo: Path, commit: str) -> dict[str, tuple[str, str, str]]:
    """``{path: (mode, type, object id)}`` for every non-tree entry of ``commit``."""
    entries: dict[str, tuple[str, str, str]] = {}
    for record in git(repo, "ls-tree", "-r", "-z", "--full-tree", commit).stdout.split(b"\0"):
        if not record:
            continue
        meta, _, raw_path = record.partition(b"\t")
        mode, otype, oid = meta.decode().split(" ")
        entries[os.fsdecode(raw_path)] = (mode, otype, oid)
    return entries


def compare_trees(repo: Path, base: str, head: str) -> tuple[list[str], int, int]:
    """(violations, records in the base, records added) between two trees."""
    old = ls_tree(repo, base)
    new = ls_tree(repo, head)
    by_oid: dict[str, list[str]] = {}
    for path, (_, _, oid) in new.items():
        by_oid.setdefault(oid, []).append(path)

    violations: list[str] = []
    protected = 0
    for path in sorted(old):
        if not is_record(path):
            continue
        protected += 1
        omode, otype, ooid = old[path]
        if path in new:
            nmode, ntype, noid = new[path]
            if otype != ntype:
                violations.append(f"type changed ({otype} -> {ntype}): {path}")
            elif omode != nmode:
                violations.append(f"mode changed ({omode} -> {nmode}): {path}")
            elif ooid != noid:
                violations.append(f"modified: {path}")
            continue
        if any(p.startswith(path + "/") for p in new):
            violations.append(f"type changed (file -> directory): {path}")
            continue
        moved = [p for p in by_oid.get(ooid, []) if p not in old]
        if moved:
            where = ", ".join(sorted(moved)[:3])
            violations.append(f"deleted (renamed/moved; same bytes now at {where}): {path}")
        else:
            violations.append(f"deleted: {path}")
    added = sum(1 for p in new if p not in old and is_record(p))
    return violations, protected, added


def tracked_files(repo: Path) -> list[str]:
    out = git(repo, "ls-files", "-z").stdout
    return [os.fsdecode(p) for p in out.split(b"\0") if p]


def scan_tree(repo: Path) -> tuple[list[Hit], dict[str, int]]:
    """Scan every tracked file in the working tree; return the hits and the file counts."""
    counts = {"tracked": 0, "scanned": 0, "binary": 0, "skipped": 0}
    hits: list[Hit] = []
    for path in tracked_files(repo):
        counts["tracked"] += 1
        full = repo / path
        try:
            info = os.lstat(full)
            if not stat.S_ISREG(info.st_mode):
                counts["skipped"] += 1
                continue
            data = full.read_bytes()
        except OSError as exc:
            raise BaselineError(f"cannot scan tracked path {path!r}: {exc}") from exc
        if b"\0" in data[:BINARY_SNIFF_BYTES]:
            counts["binary"] += 1
            continue
        counts["scanned"] += 1
        hits.extend(
            find_violations(data.decode("utf-8", errors="replace"), lambda n, p=path: f"{p}:{n}")
        )
    return hits, counts


def commit_messages(repo: Path, base: str, head: str) -> list[tuple[str, str, str]]:
    """``[(sha, subject, whole message)]`` for every commit in ``base..head``."""
    out = git(repo, "log", "--format=%H%x1f%s%x1f%B%x1e", f"{base}..{head}").stdout
    messages: list[tuple[str, str, str]] = []
    for record in out.decode("utf-8", errors="replace").split("\x1e"):
        if not record.strip():
            continue
        fields = record.lstrip("\n").split("\x1f")
        sha = fields[0].strip()
        subject = fields[1] if len(fields) > 1 else ""
        body = fields[2] if len(fields) > 2 else ""
        messages.append((sha, subject.strip(), body))
    return messages


def _read_metadata_file(path: str, flag: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise BaselineError(f"cannot read {flag} {path!r}: {exc}") from exc


def _metadata_report(title: str | None, body: str | None) -> str:
    parts = []
    if title is not None:
        parts.append(f"pull-request title: scanned ({len(title)} chars)")
    if body is not None:
        parts.append(f"pull-request body: scanned ({len(body)} chars)")
    return "; ".join(parts) if parts else "not supplied"


def pr_metadata(
    args: argparse.Namespace, env: dict[str, str]
) -> tuple[str | None, str | None, str]:
    """(title, body, report line) for the pull request under review, when there is one.

    In CI the event payload is read first: it carries the title and body exactly
    as the forge holds them, a multi-line body included. The ``SIGNOFF_PR_*``
    variables are the fallback for a runner that provides no payload.
    """
    ci = in_ci(env)
    if ci and event_name(env) == "push":
        return None, None, "not applicable (push event)"
    title = env.get(ENV_PR_TITLE)
    body = env.get(ENV_PR_BODY)
    if ci:
        pr = event_payload(env).get("pull_request")
        if isinstance(pr, dict):
            title = pr.get("title", title)
            if "body" in pr:
                # GitHub uses null for a PR without a description.
                body = "" if pr["body"] is None else pr["body"]
    if args.pr_title_file:
        title = _read_metadata_file(args.pr_title_file, "--pr-title-file")
    if args.pr_body_file:
        body = _read_metadata_file(args.pr_body_file, "--pr-body-file")
    if ci and not isinstance(title, str):
        raise BaselineError(
            "running in CI on a pull request but the pull request title is missing "
            f"(expected from the event payload or {ENV_PR_TITLE}); refusing to skip"
        )
    if ci and not isinstance(body, str):
        raise BaselineError(
            "running in CI on a pull request but the pull request body is missing or invalid "
            f"(expected from the event payload or {ENV_PR_BODY}); refusing to skip"
        )
    return title, body, _metadata_report(title, body)


def command_line(argv: list[str]) -> str:
    return f"python3 {PROG} " + " ".join(shlex.quote(arg) for arg in argv)


def run_records(repo: Path, args: argparse.Namespace, argv: list[str], env: dict[str, str]) -> int:
    print(f"append-only records [{'ci' if in_ci(env) else 'local'}] command: {command_line(argv)}")
    revs, reason = determine_revisions(repo, args, env)
    if revs is None:
        print(f"SKIP (local-only): append-only records check not run -- {reason}")
        return 0
    base, head = revs.base, revs.head
    print(f"  revisions: {describe(revs, ' -> ')}")
    violations, protected, added = compare_trees(repo, base, head)
    if violations:
        print(
            f"FAIL: {len(violations)} committed record(s) changed between {base[:12]} and {head[:12]}:"
        )
        for violation in violations:
            print(f"  {violation}")
        print(
            "Records are append-only evidence: restore the original bytes and record a "
            "correction as a NEW record (sim/README.md, 'Records are append-only evidence')."
        )
        return 1
    print(f"OK: {protected} record(s) in base unchanged; {added} record(s) added")
    return 0


def run_claims(repo: Path, args: argparse.Namespace, argv: list[str], env: dict[str, str]) -> int:
    print(f"DR-0010 claims check [{'ci' if in_ci(env) else 'local'}] command: {command_line(argv)}")
    head = os.fsdecode(git(repo, "rev-parse", "HEAD").stdout).strip()
    status = git(repo, "status", "--porcelain", "--untracked-files=no").stdout
    dirty = len([line for line in status.splitlines() if line.strip()])
    tree_state = (
        "working tree matches HEAD" if dirty == 0 else f"{dirty} tracked file(s) differ from HEAD"
    )
    hits, counts = scan_tree(repo)
    skipped = f", {counts['skipped']} skipped" if counts["skipped"] else ""
    print(
        f"  tree:     HEAD {head[:12]} ({tree_state}); {counts['tracked']} tracked files: "
        f"{counts['scanned']} text scanned, {counts['binary']} binary skipped{skipped}"
    )
    revs, reason = determine_revisions(repo, args, env)
    if revs is None:
        print(f"  commits:  SKIP (local-only): no commit messages scanned -- {reason}")
    else:
        messages = commit_messages(repo, revs.base, revs.head)
        for sha, subject, body in messages:
            hits.extend(
                find_violations(
                    body, lambda n, s=sha, sub=subject: f"commit {s[:12]} ({sub}): line {n}"
                )
            )
        plural = "commit" if len(messages) == 1 else "commits"
        print(f"  commits:  {describe(revs, '..')} ({len(messages)} {plural})")
    title, body, report = pr_metadata(args, env)
    print(f"  PR metadata: {report}")
    if title is not None:
        hits.extend(find_violations(title, lambda n: f"pull-request title:{n}"))
    if body is not None:
        hits.extend(find_violations(body, lambda n: f"pull-request body:{n}"))
    if hits:
        print(f"  result:   FAIL ({len(hits)})")
        for hit in hits:
            print(f"  {hit.location}: {hit.kind} {hit.match!r} | {hit.line.strip()[:120]}")
        print(
            "  spec/decisions/0010-claims.md: electrical terms only. State the prohibition "
            "in words; a figure or a designation is a violation."
        )
        return 1
    print("  result:   PASS")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=PROG, description=__doc__.split("\n\n")[0])
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        (
            "records",
            "fail when a committed record under any records/ directory is edited, deleted or moved",
        ),
        (
            "claims",
            "fail on a prohibited figure or designation in tracked text, commit messages or PR metadata",
        ),
    ):
        sub = subparsers.add_parser(name, help=help_text)
        sub.add_argument("--repo", default=".", help="repository path (default: cwd)")
        sub.add_argument("--base", help="baseline revision (explicit; a bad ref fails)")
        sub.add_argument("--head", help="head revision (default HEAD)")
        sub.add_argument(
            "--merge-base",
            action="store_true",
            help="with --base: compare from merge-base(base, head) to head",
        )
        if name == "claims":
            sub.add_argument("--pr-title-file", help="file holding the pull request title to scan")
            sub.add_argument("--pr-body-file", help="file holding the pull request body to scan")
    return parser


def main(argv: list[str] | None = None, env: dict[str, str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    environment = dict(os.environ) if env is None else env
    repo = Path(args.repo).resolve()
    try:
        top = git(repo, "rev-parse", "--show-toplevel")
        repo = Path(os.fsdecode(top.stdout).strip())
        if args.command == "records":
            return run_records(repo, args, argv, environment)
        return run_claims(repo, args, argv, environment)
    except BaselineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

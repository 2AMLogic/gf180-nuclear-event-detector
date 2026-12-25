"""Tests for ``signoff/check.py``: the append-only records check and the DR-0010 claims check.

Every seeded violation lives in a scratch Git repository under a temporary
directory, so the committed tree stays clean. The repository-wide claims scan
covers this file too, which is why the seeded strings are assembled at run
time by the ``_figure`` and ``_designation`` helpers instead of being written
out: a literal violation here would fail the very check these tests exercise.

Each check is driven through ``check.main`` with an explicit environment, so
the scratch-repository cases keep their local or CI mode even when this suite
itself runs inside GitHub Actions, where the job-level ``SIGNOFF_*``
variables are set.
"""

from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_check_module():
    """Load ``signoff/check.py`` by path, the way ``python3 signoff/check.py`` runs it."""
    spec = importlib.util.spec_from_file_location(
        "signoff_check", REPO_ROOT / "signoff" / "check.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check = _load_check_module()

GIT_IDENTITY = (
    "-c",
    "user.name=signoff-tests",
    "-c",
    "user.email=signoff-tests@example.invalid",
    "-c",
    "commit.gpgsign=false",
)

#: Decision record 0010's own wording of the prohibition: no figure, no
#: designation, so the scan must let it through.
PROHIBITION_STATEMENT = (
    "This specification states no ionizing-exposure figure of any kind. "
    "Nothing here is designed to a military specification, and none is cited; "
    "make no hardness, dose or dose-rate claim."
)

CLEAN_PR_TITLE = "feat: add the sense bias testbench"
CLEAN_PR_BODY = "Electrical terms only: photocurrent, response time, voltage.\n"


def _figure(number: str, unit: str) -> str:
    """A seeded ionizing-exposure figure: a number followed by an exposure unit."""
    return f"{number} {unit}"


def _designation(family: str, number: str) -> str:
    """A seeded military specification designation."""
    return f"MIL-{family}-{number}"


def _lax_designation() -> str:
    """The same designation as a careless author types it: lower case, no hyphen."""
    return "mil-" + "std " + "750"


def _locate(source: str):
    """A line locator for a bare string, shaped like the check's own locations."""
    return lambda lineno: f"{source}:{lineno}"


class ScratchRepo:
    """A scratch Git repository on a ``main`` branch."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", *GIT_IDENTITY, *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout

    @property
    def head(self) -> str:
        return self.git("rev-parse", "HEAD").strip()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def commit(self, message: str, *paths: str) -> str:
        """Stage ``paths`` (additions, edits and deletions alike) and commit them."""
        self.git("add", "-A", "--", *paths)
        return self.commit_staged(message)

    def commit_staged(self, message: str) -> str:
        """Commit whatever is already staged (after ``git mv`` or ``update-index``)."""
        self.git("commit", "-q", "-m", message)
        return self.head


def run_check(argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str, str]:
    """Run ``check.main``; return its exit status, stdout and stderr."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = check.main(argv, {} if env is None else env)
    return status, out.getvalue(), err.getvalue()


def ci_env(event: str, **values: str) -> dict[str, str]:
    env = {"GITHUB_ACTIONS": "true", "SIGNOFF_EVENT": event}
    env.update(values)
    return env


class ScratchRepoTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scratch = Path(tmp.name)

    def repo(self, name: str) -> ScratchRepo:
        return ScratchRepo(self.scratch / name)

    def pr_file(self, name: str, text: str) -> str:
        path = self.scratch / f"pr-{name}.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)


class ViolationPatternTests(unittest.TestCase):
    def test_figures_and_designations_are_violations(self) -> None:
        seeds = [
            _figure("300", "krad(Si)"),
            _figure("1", "Mrad"),
            _figure("0.5", "mGy"),
            _figure("1", "cGy"),
            _figure("1", "centigray"),
            _figure("2", "centigrays"),
            _figure("5", "rad/s"),
            _figure("2", "Sv"),
            _figure("1e-4", "C/kg"),
            _figure("10^6", "rad"),
            _figure("3.5×10^3", "Gy"),
            _figure("1", "gray"),
            _figure("2", "grays"),
            _figure("1", "sievert"),
            _figure("2", "sieverts"),
            _figure("2", "rads"),
            _figure("2", "milligrays"),
            _figure("1", "roentgen"),
            _figure("2", "roentgens"),
            _figure("2", "röntgens"),
            _figure("2", "milliroentgens"),
            _figure("1", "R"),
            _figure("2", "mR"),
            _figure("2", "mR").replace(" ", ""),
            _figure("1", "rem"),
            _figure("2", "rems"),
            _figure("1", "millirem"),
            _figure("2", "millirems"),
            _figure("2", "milli-rem"),
            _figure("2", "mrem"),
            _figure("2", "microrems"),
            _figure("1", "coulomb per kilogram"),
            _figure("2", "coulombs per kilogram"),
            _designation("STD", "883"),
            _designation("SPEC", "123"),
            _designation("PRF", "38534"),
            _designation("M", "38510"),
            _lax_designation(),
        ]
        for seed in seeds:
            with self.subTest(seed=seed):
                self.assertEqual(len(check.find_violations(seed, _locate("seed"))), 1)

    def test_prohibition_statements_and_lookalikes_are_not_violations(self) -> None:
        clean = [
            PROHIBITION_STATEMENT,
            "Make no hardness, dose or dose-rate claim.",
            "cites no military specification",
            "No mil-spec is cited.",
            "No MIL-STD is cited.",
            "phase margin is 60 degrees at 1 kHz",
            "the rad input sets the bias",
            "the output settles in " + _figure("5", "radians"),
            "a 1 mil-diameter bond wire",
            "radiator R2 runs hot",
            "grade 1 devices from 0 to 70 C",
            "After revision 2 remaining references to rem were removed.",
            "Route pin 2 R1 first.",
            'export WT12R="worktree"',
        ]
        for text in clean:
            with self.subTest(text=text):
                self.assertEqual(check.find_violations(text, _locate("clean")), [])

    def test_whitespace_only_line_separates_paragraphs(self) -> None:
        text = "Read section 2\r\n \t\r\nRem is an exposure unit."
        self.assertEqual(check.find_violations(text, _locate("clean")), [])


class ClaimsCheckTests(ScratchRepoTestCase):
    def claims_repo(self) -> ScratchRepo:
        """A repository whose only commit is clean, ready for a second commit."""
        repo = self.repo("claims")
        repo.write("README.md", "A laboratory detector circuit.\n")
        repo.write("spec/decisions/0010-claims.md", PROHIBITION_STATEMENT + "\n")
        repo.write("design/README.md", "Design sources land here.\n")
        repo.commit(
            "docs: state the claims discipline",
            "README.md",
            "spec/decisions/0010-claims.md",
            "design/README.md",
        )
        return repo

    def claims(self, repo: ScratchRepo, base: str, head: str, *extra: str) -> tuple[int, str, str]:
        argv = ["claims", "--repo", str(repo.root), "--base", base, "--head", head, *extra]
        return run_check(argv)

    def test_clean_tree_prohibition_statements_and_clean_range_pass(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write(
            "sim/sense_bias/notes.md",
            "Thresholds in photocurrent: 10 uA to 1 mA. " + PROHIBITION_STATEMENT + "\n",
        )
        head = repo.commit("feat: record the threshold range", "sim/sense_bias/notes.md")
        title_file = self.pr_file("title", CLEAN_PR_TITLE)
        body_file = self.pr_file("body", CLEAN_PR_BODY)

        status, out, err = self.claims(
            repo, base, head, "--pr-title-file", title_file, "--pr-body-file", body_file
        )

        self.assertEqual(status, 0, out + err)
        self.assertEqual(err, "")
        self.assertIn("command: python3 signoff/check.py claims", out)
        self.assertIn(f"{base[:12]}..{head[:12]} (1 commit)", out)
        self.assertIn("pull-request title: scanned", out)
        self.assertIn("pull-request body: scanned", out)
        self.assertIn("result:   PASS", out)

    def test_tracked_text_outside_documentation_directories_is_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write(
            "design/tb_sense_bias.spice", "* qualified to " + _figure("300", "krad(Si)") + "\n"
        )
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")

        status, out, _err = self.claims(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn("result:   FAIL (1)", out)
        self.assertIn("design/tb_sense_bias.spice:1: ionizing-exposure figure", out)

    def test_resistor_notation_and_roentgen_exposure_in_a_tracked_note(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        path = "measurements/assembly.md"
        assembly = (
            "Fit a 0R jumper at R1 for the continuity check.\n"
            "R2 = 10R.\n"
        )
        repo.write(path, assembly)
        head = repo.commit("Document the assembly check", path)
        status, out, err = self.claims(repo, base, head)
        self.assertEqual(status, 0, out + err)

        exposure = _figure("0", "R").replace(" ", "")
        repo.write(path, assembly + f"The dosimeter reported {exposure} at R1.\n")
        head = repo.commit("Record the reading", path)
        status, out, err = self.claims(repo, base, head)
        self.assertEqual(status, 1, out + err)
        self.assertIn("result:   FAIL (1)", out)
        self.assertIn(f"{path}:3: ionizing-exposure figure {exposure!r}", out)

    def test_tracked_text_with_a_designation_is_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("measurements/raw.txt", "screened to " + _designation("STD", "883") + "\n")
        head = repo.commit("feat: add raw measurements", "measurements/raw.txt")

        status, out, _err = self.claims(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn("measurements/raw.txt:1: military specification designation", out)

    def test_wrapped_claim_is_reported_at_its_first_line_in_each_source(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        path = "measurements/notes.md"
        claim = "The reported reading was " + _figure("2\n", "grays") + ".\n"
        repo.write(path, "Measurement notes\n\n" + claim)
        subject = "docs: add measurement notes"
        head = repo.commit(f"{subject}\n\n{claim}", path)
        body_file = self.pr_file("body", CLEAN_PR_BODY + claim)

        status, out, _err = self.claims(repo, base, head, "--pr-body-file", body_file)

        self.assertEqual(status, 1, out)
        self.assertIn("result:   FAIL (3)", out)
        for location in (
            f"{path}:3",
            f"commit {head[:12]} ({subject}): line 3",
            "pull-request body:2",
        ):
            self.assertIn(f"{location}: ionizing-exposure figure", out)

    def test_commit_message_in_range_is_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        message = "feat: add the bench\n\nScreened to " + _designation("STD", "883") + ".\n"
        head = repo.commit(message, "design/tb_sense_bias.spice")

        status, out, _err = self.claims(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn(
            f"commit {head[:12]} (feat: add the bench): line 3: military specification designation",
            out,
        )

    def test_commit_message_at_the_base_is_outside_the_range(self) -> None:
        repo = self.claims_repo()
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        dirty = repo.commit(
            "feat: screen to " + _designation("STD", "883"), "design/tb_sense_bias.spice"
        )
        repo.write("design/tb_sense_bias.spice", "* bench, described\n")
        head = repo.commit("docs: describe the bench", "design/tb_sense_bias.spice")

        status, out, _err = self.claims(repo, dirty, head)

        self.assertEqual(status, 0, out)
        self.assertIn("(1 commit)", out)

    def test_pr_title_and_body_are_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        cases = {
            "title": (
                "feat: screen to " + _figure("1", "Mrad"),
                CLEAN_PR_BODY,
                "pull-request title:1: ionizing-exposure figure",
            ),
            "body": (
                CLEAN_PR_TITLE,
                CLEAN_PR_BODY + "Runs at " + _figure("300", "krad(Si)") + "\n",
                "pull-request body:2: ionizing-exposure figure",
            ),
        }
        for name, (title, body, expected) in cases.items():
            with self.subTest(case=name):
                status, out, _err = self.claims(
                    repo,
                    base,
                    head,
                    "--pr-title-file",
                    self.pr_file(f"title-{name}", title),
                    "--pr-body-file",
                    self.pr_file(f"body-{name}", body),
                )
                self.assertEqual(status, 1, out)
                self.assertIn(expected, out)

    def test_untracked_and_binary_files_are_not_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        repo.write("design/scratch.spice", "* " + _figure("300", "krad(Si)") + "\n")
        repo.write("layout/blob.bin", "prefix\0" + _figure("300", "krad(Si)") + "\n")
        head = repo.commit(
            "feat: add the sense bias bench", "design/tb_sense_bias.spice", "layout/blob.bin"
        )

        status, out, _err = self.claims(repo, base, head)

        self.assertEqual(status, 0, out)
        self.assertIn("4 text scanned", out)
        self.assertIn("1 binary skipped", out)

    def test_ci_pull_request_reads_revisions_and_metadata_from_the_event(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        payload = self.scratch / "event.json"
        payload.write_text(
            json.dumps(
                {
                    "pull_request": {
                        "title": CLEAN_PR_TITLE,
                        "body": "Runs at " + _figure("300", "krad(Si)"),
                    }
                }
            ),
            encoding="utf-8",
        )
        env = ci_env(
            "pull_request",
            SIGNOFF_PR_BASE_SHA=base,
            SIGNOFF_PR_HEAD_SHA=head,
            GITHUB_EVENT_PATH=str(payload),
        )

        status, out, _err = run_check(["claims", "--repo", str(repo.root)], env)

        self.assertEqual(status, 1, out)
        self.assertIn("[ci]", out)
        self.assertIn(f"merge-base({base[:12]}, {head[:12]}) = {base[:12]}..{head[:12]}", out)
        self.assertIn("pull-request body:1: ionizing-exposure figure", out)

    def test_ci_distinguishes_absent_and_empty_bodies(self) -> None:
        repo = self.claims_repo()
        payload = self.scratch / "event.json"
        env = ci_env(
            "pull_request",
            SIGNOFF_PR_BASE_SHA=repo.head,
            SIGNOFF_PR_HEAD_SHA=repo.head,
            GITHUB_EVENT_PATH=str(payload),
        )
        for fields, fallback, expected in (
            ({}, {}, 2),
            ({}, {"SIGNOFF_PR_BODY": ""}, 0),
            ({"body": ""}, {}, 0),
            ({"body": None}, {"SIGNOFF_PR_BODY": _figure("1", "Gy")}, 0),
        ):
            with self.subTest(fields=fields, fallback=fallback):
                pull_request = {"title": CLEAN_PR_TITLE, **fields}
                payload.write_text(json.dumps({"pull_request": pull_request}), encoding="utf-8")
                status, out, err = run_check(["claims", "--repo", str(repo.root)], env | fallback)
                self.assertEqual(status, expected, out + err)
                if expected:
                    self.assertIn("pull request body", err)
                else:
                    self.assertIn("pull-request body: scanned (0 chars)", out)

    def test_ci_pull_request_prefers_the_event_payload_over_the_environment(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        payload = self.scratch / "event.json"
        payload.write_text(
            json.dumps(
                {
                    "pull_request": {
                        "title": "feat: screen to " + _figure("1", "Mrad"),
                        "body": "Line one.\nLine two, at " + _figure("300", "krad(Si)") + ".\n",
                    }
                }
            ),
            encoding="utf-8",
        )
        env = ci_env(
            "pull_request",
            SIGNOFF_PR_BASE_SHA=base,
            SIGNOFF_PR_HEAD_SHA=head,
            GITHUB_EVENT_PATH=str(payload),
            SIGNOFF_PR_TITLE=CLEAN_PR_TITLE,
            SIGNOFF_PR_BODY=CLEAN_PR_BODY,
        )

        status, out, _err = run_check(["claims", "--repo", str(repo.root)], env)

        self.assertEqual(status, 1, out)
        self.assertIn("pull-request title:1: ionizing-exposure figure", out)
        self.assertIn("pull-request body:2: ionizing-exposure figure", out)

    def test_ci_pull_request_falls_back_to_the_environment_without_a_payload(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        env = ci_env(
            "pull_request",
            SIGNOFF_PR_BASE_SHA=base,
            SIGNOFF_PR_HEAD_SHA=head,
            SIGNOFF_PR_TITLE=CLEAN_PR_TITLE,
            SIGNOFF_PR_BODY="Runs at " + _figure("300", "krad(Si)") + "\n",
        )

        status, out, _err = run_check(["claims", "--repo", str(repo.root)], env)

        self.assertEqual(status, 1, out)
        self.assertIn("pull-request body:1: ionizing-exposure figure", out)

    def test_ci_pull_request_without_metadata_fails_closed(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        env = ci_env("pull_request", SIGNOFF_PR_BASE_SHA=base, SIGNOFF_PR_HEAD_SHA=head)

        status, out, err = run_check(["claims", "--repo", str(repo.root)], env)

        self.assertEqual(status, 2, out)
        self.assertIn("pull request title", err)

    def test_ci_push_scans_before_to_after_without_pr_metadata(self) -> None:
        repo = self.claims_repo()
        before = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        after = repo.commit("feat: screen to " + _figure("1", "Mrad"), "design/tb_sense_bias.spice")
        env = ci_env("push", SIGNOFF_PUSH_BEFORE=before, SIGNOFF_PUSH_AFTER=after)

        status, out, _err = run_check(["claims", "--repo", str(repo.root)], env)

        self.assertEqual(status, 1, out)
        self.assertIn(f"{before[:12]}..{after[:12]} (1 commit)", out)
        self.assertIn(f"commit {after[:12]}", out)
        self.assertIn("PR metadata: not applicable (push event)", out)

    def test_ci_failures_are_closed(self) -> None:
        repo = self.claims_repo()
        argv = ["claims", "--repo", str(repo.root)]
        cases = {
            "push all-zero before": ci_env(
                "push", SIGNOFF_PUSH_BEFORE="0" * 40, SIGNOFF_PUSH_AFTER=repo.head
            ),
            "pull_request without revisions": ci_env("pull_request"),
            "push without revisions": ci_env("push"),
            "unsupported event": ci_env("workflow_dispatch"),
        }
        for name, env in cases.items():
            with self.subTest(case=name):
                status, _out, err = run_check(argv, env)
                self.assertEqual(status, 2, err)

    def test_local_without_origin_main_scans_the_tree_and_skips_the_range(self) -> None:
        repo = self.claims_repo()
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        argv = ["claims", "--repo", str(repo.root)]

        status, out, err = run_check(argv)

        self.assertEqual(status, 0, out + err)
        self.assertIn("commits:  SKIP (local-only)", out)
        self.assertIn("PR metadata: not supplied", out)
        self.assertIn("result:   PASS", out)

        repo.write("design/tb_sense_bias.spice", "* " + _figure("300", "krad(Si)") + "\n")
        repo.commit("feat: screen", "design/tb_sense_bias.spice")
        status, out, _err = run_check(argv)
        self.assertEqual(status, 1, out)

    def test_local_pr_metadata_from_the_environment_is_scanned(self) -> None:
        repo = self.claims_repo()
        base = repo.head
        repo.write("design/tb_sense_bias.spice", "* bench\n")
        head = repo.commit("feat: add the sense bias bench", "design/tb_sense_bias.spice")
        env = {
            "SIGNOFF_PR_TITLE": "feat: screen to " + _designation("STD", "883"),
            "SIGNOFF_PR_BODY": CLEAN_PR_BODY,
        }

        status, out, _err = run_check(
            ["claims", "--repo", str(repo.root), "--base", base, "--head", head], env
        )

        self.assertEqual(status, 1, out)
        self.assertIn("pull-request title:1: military specification designation", out)


class RecordsCheckTests(ScratchRepoTestCase):
    RECORD = "sim/smoke/records/20261119-060107-1052939.md"

    def records_repo(self) -> ScratchRepo:
        repo = self.repo("records")
        repo.write("README.md", "# scratch\n")
        repo.write("sim/smoke/testbench/tb.spice", "* bench\n")
        repo.write(self.RECORD, "# record one\n")
        repo.write("sim/smoke-5v/records/20261122-215100-2915fb6.md", "# record two\n")
        repo.write("measurements/records/post-layout/area.md", "# area\n")
        repo.commit("feat: add the harness smoke records", "README.md", "sim", "measurements")
        return repo

    def records(self, repo: ScratchRepo, base: str, head: str) -> tuple[int, str, str]:
        argv = ["records", "--repo", str(repo.root), "--base", base, "--head", head]
        return run_check(argv)

    def test_appended_record_is_accepted(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.write("sim/smoke/records/20261201-000000-0000000.md", "# a later record\n")
        head = repo.commit("feat: append a smoke record", "sim/smoke/records")

        status, out, err = self.records(repo, base, head)

        self.assertEqual(status, 0, out + err)
        self.assertEqual(err, "")
        self.assertIn("command: python3 signoff/check.py records", out)
        self.assertIn(f"{base[:12]} -> {head[:12]}", out)
        self.assertIn("OK: 3 record(s) in base unchanged; 1 record(s) added", out)

    def test_modified_record_is_rejected(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.write(self.RECORD, "# record one, edited\n")
        head = repo.commit("fix: tidy a record", self.RECORD)

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn("FAIL: 1 committed record(s) changed", out)
        self.assertIn(f"modified: {self.RECORD}", out)

    def test_deleted_record_is_rejected(self) -> None:
        repo = self.records_repo()
        base = repo.head
        (repo.root / self.RECORD).unlink()
        head = repo.commit("chore: drop a record", self.RECORD)

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn(f"deleted: {self.RECORD}", out)

    def test_renamed_or_moved_record_is_rejected(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.git("mv", self.RECORD, "sim/smoke/records/renamed.md")
        head = repo.commit_staged("chore: rename a record")

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn(
            f"deleted (renamed/moved; same bytes now at sim/smoke/records/renamed.md): {self.RECORD}",
            out,
        )

    def test_copy_that_keeps_the_original_is_an_addition(self) -> None:
        repo = self.records_repo()
        base = repo.head
        original = (repo.root / self.RECORD).read_text(encoding="utf-8")
        repo.write("sim/smoke/records/copy.md", original)
        head = repo.commit("feat: copy a record", "sim/smoke/records")

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 0, out)
        self.assertIn("3 record(s) in base unchanged; 1 record(s) added", out)

    def test_mode_change_of_a_record_is_rejected(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.git("update-index", "--chmod=+x", self.RECORD)
        head = repo.commit_staged("chore: chmod a record")

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 1, out)
        self.assertIn(f"mode changed (100644 -> 100755): {self.RECORD}", out)

    def test_records_at_any_depth_are_protected_and_other_edits_are_free(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.write("sim/smoke/testbench/tb.spice", "* bench, edited freely\n")
        repo.write("measurements/README.md", "edits outside a records directory are free\n")
        repo.write("design/records/deep/run/a.md", "# deep record\n")
        head = repo.commit(
            "feat: edit other paths and add a deep record",
            "sim/smoke/testbench",
            "measurements/README.md",
            "design/records",
        )

        status, out, _err = self.records(repo, base, head)

        self.assertEqual(status, 0, out)
        self.assertIn("3 record(s) in base unchanged; 1 record(s) added", out)

        repo.write("design/records/deep/run/a.md", "# deep record, edited\n")
        edited = repo.commit("fix: edit the deep record", "design/records")
        status, out, _err = self.records(repo, head, edited)
        self.assertEqual(status, 1, out)
        self.assertIn("modified: design/records/deep/run/a.md", out)

    def test_edit_follows_a_target_rename_into_records(self) -> None:
        repo = self.records_repo()
        draft = "measurements/run.txt"
        archive = "measurements/records/run.txt"
        repo.write(draft, "first reading\n")
        repo.commit("Add a draft measurement", draft)
        repo.git("checkout", "-q", "-b", "feature")
        repo.write(draft, "edited reading\n")
        head = repo.commit("Edit the draft", draft)
        repo.git("checkout", "-q", "main")
        repo.git("mv", draft, archive)
        main_tip = repo.commit_staged("Archive the original measurement")
        env = ci_env("pull_request", SIGNOFF_PR_BASE_SHA=main_tip, SIGNOFF_PR_HEAD_SHA=head)
        repo.git("merge", "-q", "--no-ff", "--no-edit", head)
        merged = repo.head

        argv = ["records", "--repo", str(repo.root)]
        status, out, err = run_check(argv, env)
        self.assertEqual(status, 1, out + err)
        self.assertIn(f"{main_tip[:12]} -> {merged[:12]}", out)
        self.assertIn(f"modified: {archive}", out)

        repo.git("update-ref", "refs/remotes/origin/main", main_tip)
        repo.git("checkout", "-q", "feature")
        status, out, err = run_check(argv)
        self.assertEqual(status, 1, out + err)
        self.assertIn(f"modified: {archive}", out)

    def test_merge_preserves_target_only_record_and_scans_only_pr_messages(self) -> None:
        repo = self.records_repo()
        fork = repo.head
        repo.git("checkout", "-q", "-b", "feature")
        repo.write("README.md", "Feature notes.\n")
        head = repo.commit("Write feature notes", "README.md")
        repo.git("checkout", "-q", "main")
        repo.write("measurements/records/latest.txt", "A new record on main.\n")
        base = repo.commit("Archive a measurement", "measurements")
        repo.git("merge", "-q", "--no-ff", "-m", "Test merge", head)
        env = ci_env(
            "pull_request",
            SIGNOFF_PR_BASE_SHA=base,
            SIGNOFF_PR_HEAD_SHA=head,
            SIGNOFF_PR_TITLE=CLEAN_PR_TITLE,
            SIGNOFF_PR_BODY=CLEAN_PR_BODY,
        )

        status, out, err = run_check(["records", "--repo", str(repo.root)], env)
        self.assertEqual(status, 0, out + err)
        self.assertIn("4 record(s) in base unchanged; 0 record(s) added", out)
        status, out, err = run_check(["claims", "--repo", str(repo.root)], env)
        self.assertEqual(status, 0, out + err)
        self.assertIn(f"{fork[:12]}..{head[:12]} (1 commit)", out)

        # A checkout of the PR head alone omits the target's new record.
        repo.git("checkout", "-q", "feature")
        status, out, err = run_check(["records", "--repo", str(repo.root)], env)
        self.assertEqual(status, 2, out + err)
        self.assertIn("merge", err)

    def moved_base_repo(self) -> tuple[ScratchRepo, str, str, str]:
        """(repo, event base, newer main tip, PR head), with HEAD on ``main``."""
        repo = self.records_repo()
        repo.git("checkout", "-q", "-b", "feature")
        repo.write("README.md", "Feature notes.\n")
        head = repo.commit("Write feature notes", "README.md")
        repo.git("checkout", "-q", "main")
        event_base = repo.head
        repo.write("measurements/records/latest.txt", "A new record on main.\n")
        tip = repo.commit("Archive a measurement", "measurements")
        return repo, event_base, tip, head

    def pr_records(self, repo: ScratchRepo, base: str, head: str) -> tuple[int, str, str]:
        env = ci_env("pull_request", SIGNOFF_PR_BASE_SHA=base, SIGNOFF_PR_HEAD_SHA=head)
        return run_check(["records", "--repo", str(repo.root)], env)

    def test_ci_merge_on_a_moved_base_compares_from_the_first_parent(self) -> None:
        repo, event_base, tip, head = self.moved_base_repo()
        repo.git("merge", "-q", "--no-ff", "--no-edit", head)

        status, out, err = self.pr_records(repo, event_base, head)

        self.assertEqual(status, 0, out + err)
        self.assertIn(f"{tip[:12]} -> {repo.head[:12]}", out)
        self.assertIn("4 record(s) in base unchanged; 0 record(s) added", out)

    def test_ci_merge_protects_records_added_after_the_event_base(self) -> None:
        record = "measurements/records/latest.txt"
        for change in ("modified", "deleted"):
            with self.subTest(change=change):
                self.scratch = self.scratch / change
                repo, event_base, _tip, head = self.moved_base_repo()
                repo.git("merge", "-q", "--no-ff", "--no-commit", head)
                if change == "modified":
                    repo.write(record, "rewritten\n")
                else:
                    (repo.root / record).unlink()
                repo.git("add", "-A", "--", record)
                repo.commit_staged("Merge, altering a record")

                status, out, err = self.pr_records(repo, event_base, head)

                self.assertEqual(status, 1, out + err)
                self.assertIn(f"{change}: {record}", out)

    def test_ci_merge_with_the_wrong_lineage_fails_closed(self) -> None:
        repo, event_base, tip, head = self.moved_base_repo()
        repo.git("merge", "-q", "--no-ff", "--no-edit", head)
        unrelated = repo.git("commit-tree", "-m", "unrelated", f"{tip}^{{tree}}").strip()
        cases = {
            "second parent is not the PR head": (event_base, event_base),
            "first parent does not descend from the base": (unrelated, head),
            "first parent is older than the base": (repo.head, head),
        }
        for name, (base, pr_head) in cases.items():
            with self.subTest(name):
                status, out, err = self.pr_records(repo, base, pr_head)
                self.assertEqual(status, 2, out + err)
                self.assertIn("expected the PR merge", err)

        extra = repo.git("commit-tree", "-m", "extra", f"{tip}^{{tree}}").strip()
        octopus = repo.git(
            "commit-tree", "-p", tip, "-p", head, "-p", extra, "-m", "octopus", "HEAD^{tree}"
        ).strip()
        repo.git("reset", "-q", "--hard", octopus)
        status, out, err = self.pr_records(repo, event_base, head)
        self.assertEqual(status, 2, out + err)
        self.assertIn("expected the PR merge", err)

    def test_ci_without_revisions_fails_closed(self) -> None:
        repo = self.records_repo()

        status, out, err = run_check(["records", "--repo", str(repo.root)], ci_env("pull_request"))

        self.assertEqual(status, 2, out)
        self.assertIn("Refusing to skip in CI", err)

    def test_local_default_compares_origin_main_with_a_fast_forward(self) -> None:
        repo = self.records_repo()
        base = repo.head
        repo.git("checkout", "-q", "-b", "feature")
        repo.write("sim/smoke/records/new.md", "# new record\n")
        head = repo.commit("feat: append a record", "sim/smoke/records")
        repo.git("update-ref", "refs/remotes/origin/main", base)

        status, out, err = run_check(["records", "--repo", str(repo.root)])

        self.assertEqual(status, 0, out + err)
        self.assertIn(f"{base[:12]} -> {head[:12]}", out)
        self.assertIn("3 record(s) in base unchanged; 1 record(s) added", out)

    def test_local_without_origin_main_skips_visibly(self) -> None:
        repo = self.records_repo()

        status, out, err = run_check(["records", "--repo", str(repo.root)])

        self.assertEqual(status, 0, out + err)
        self.assertIn("SKIP (local-only): append-only records check not run", out)


class IncompleteScanTests(ScratchRepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fixture = self.repo("incomplete")
        self.note = self.fixture.write("note.md", "Tracked text.\n")
        self.fixture.commit("Add note", "note.md")

    def run_scan(self, command: str) -> tuple[int, str, str]:
        return run_check([command, "--repo", str(self.fixture.root), "--base", "HEAD"])

    def test_missing_tracked_file_is_an_error(self) -> None:
        self.note.unlink()
        status, out, err = self.run_scan("claims")
        self.assertEqual(status, 2, out + err)
        self.assertIn("note.md", err)

    def test_unreadable_tracked_file_is_an_error(self) -> None:
        with patch.object(Path, "read_bytes", side_effect=PermissionError("permission denied")):
            status, out, err = self.run_scan("claims")
        self.assertEqual(status, 2, out + err)
        self.assertIn("note.md", err)
        self.assertIn("permission denied", err)

    def test_git_read_failures_report_the_command(self) -> None:
        real_run = subprocess.run
        for command, subcommand in (
            ("records", "ls-tree"),
            ("claims", "ls-files"),
            ("claims", "log"),
            ("claims", "status"),
        ):
            with self.subTest(subcommand=subcommand):

                def fail_read(args, failing_command=subcommand, **kwargs):
                    if args[:2] == ["git", failing_command]:
                        return subprocess.CompletedProcess(args, 128, b"", b"read failed")
                    return real_run(args, **kwargs)

                with patch.object(subprocess, "run", side_effect=fail_read):
                    status, out, err = self.run_scan(command)
                self.assertEqual(status, 2, out + err)
                self.assertIn(f"git {subcommand}", err)
                self.assertIn("read failed", err)


class RepositoryTests(unittest.TestCase):
    def test_committed_tree_passes_the_claims_check(self) -> None:
        argv = ["claims", "--repo", str(REPO_ROOT), "--base", "HEAD", "--head", "HEAD"]

        status, out, err = run_check(argv, {})

        self.assertEqual(status, 0, out + err)
        self.assertIn("result:   PASS", out)


if __name__ == "__main__":
    unittest.main()

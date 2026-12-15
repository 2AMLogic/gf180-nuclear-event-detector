from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIGNOFF_DIR = REPO_ROOT / "signoff"
MANIFEST_PATH = SIGNOFF_DIR / "block-manifest.json"
REPORT_PATH = SIGNOFF_DIR / "signoff-report.json"
README_PATH = SIGNOFF_DIR / "README.md"
INVENTORY_PATH = SIGNOFF_DIR / "item-10-inventory.json"
ENVELOPE_PATH = SIGNOFF_DIR / "item-10-repo-hygiene.json"
#: Paths a Loom or Repo-Skills resync rewrites, or the living status surface:
#: never hygiene evidence (klayout-tools docs/cli/signoff.md, item 10).
NOT_HYGIENE = (
    ".loom/",
    ".claude/",
    ".agents/",
    ".gitignore",
    "CLAUDE.md",
    "STATUS.md",
    "AGENTS.md",
)


def _run_klt(*args: str) -> subprocess.CompletedProcess[str]:
    klt = shutil.which("klt")
    if klt is None:
        raise AssertionError("klt executable must be available on PATH")
    return subprocess.run(
        [klt, *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _sha256(path: Path) -> str:
    """``sha256:<hex>`` of a file's raw bytes, the grader's own pin format."""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _t1_item(report: dict, item_id: int) -> dict:
    return next(
        item
        for item in report["items"]
        if item["tier"] == "T1" and item["id"] == item_id
    )


class SignoffBaselineTests(unittest.TestCase):
    def test_manifest_cites_the_item_10_attestation_only(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["block"], "gf180-nuclear-event-detector")
        self.assertEqual(manifest["kind"], "analog")
        self.assertEqual(list(manifest["evidence"]), ["10"])
        self.assertNotIn("disclosed_evidence", manifest)
        entry = manifest["evidence"]["10"]
        self.assertEqual(entry["file"], "signoff/item-10-repo-hygiene.json")
        self.assertEqual(entry["content_hash"], _sha256(INVENTORY_PATH))

    def test_committed_report_grades_only_item_10_met_and_matches_readme_pin(
        self,
    ) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(report["block"], "gf180-nuclear-event-detector")
        self.assertEqual(report["kind"], "analog")
        self.assertIsNone(report["tier"])
        self.assertEqual(report["t1_item_count"], 11)
        self.assertEqual(report["t1_met_count"], 1)
        self.assertEqual(report["unmet_reason_counts"], {"no_evidence": 10})

        t1_items = [item for item in report["items"] if item["tier"] == "T1"]
        self.assertEqual([item["id"] for item in t1_items], list(range(1, 12)))
        for item in t1_items:
            with self.subTest(item_id=item["id"]):
                if item["id"] == 10:
                    self.assertEqual(item["status"], "met")
                    self.assertIsNone(item["reason"])
                    self.assertIsNotNone(item["citation"])
                    continue
                self.assertEqual(item["status"], "unmet")
                self.assertEqual(item["reason"], "no_evidence")
                self.assertIsNone(item["citation"])

        higher_tiers = [item for item in report["items"] if item["tier"] != "T1"]
        self.assertEqual([item["tier"] for item in higher_tiers], ["T2", "T3", "T4"])
        for item in higher_tiers:
            with self.subTest(tier=item["tier"]):
                self.assertEqual(item["status"], "unmet")
                self.assertEqual(item["reason"], "tier_not_supported")

        build = report["build"]
        git_commit = build["git_commit"]
        ruleset_id = build["grading_ruleset_id"]
        self.assertRegex(git_commit, r"^[0-9a-f]{40}$")
        self.assertRegex(ruleset_id, r"^sha256:[0-9a-f]{64}$")

        readme = README_PATH.read_text(encoding="utf-8")
        self.assertIn(git_commit, readme)
        self.assertIn(ruleset_id, readme)

    def test_item_10_citation_is_anchored_to_the_attested_inventory(self) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        item = _t1_item(report, 10)
        citation = item["citation"]
        self.assertEqual(citation["file"], "signoff/item-10-repo-hygiene.json")
        self.assertEqual(citation["check_status"], "pass")
        self.assertTrue(citation["input_verified"])
        binding = citation["artifact_binding"]
        self.assertEqual(binding["t1_item"], 10)
        self.assertEqual(
            binding["path"],
            {"path": "signoff/item-10-inventory.json", "scope": "repo"},
        )
        self.assertEqual(binding["content_hash"], _sha256(INVENTORY_PATH))
        self.assertTrue(binding["input_verified"])
        self.assertEqual(binding["attestation"]["producer"], "klt signoff --attest")
        envelope = json.loads(ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            binding["attestation"]["check_count"],
            len(envelope["attestation"]["checks"]),
        )
        self.assertEqual(
            binding["attestation"]["passed_count"],
            len(envelope["attestation"]["checks"]),
        )

    def test_item_10_inventory_lists_only_repo_owned_hygiene_and_loop_free_checks(
        self,
    ) -> None:
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["schema_version"], 1)
        self.assertEqual(inventory["kind"], "t1-attestation-inventory")
        self.assertEqual(inventory["t1_item"], 10)

        paths = [
            entry["path"] if isinstance(entry, dict) else entry
            for entry in inventory["hygiene"]
        ]
        self.assertEqual(len(paths), len(set(paths)))
        tracked = set(
            subprocess.run(
                ["git", "ls-files"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.splitlines()
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(path, tracked, "hygiene evidence must be a tracked file")
                self.assertFalse(
                    path.startswith(NOT_HYGIENE),
                    "a resync-managed or living file is not hygiene evidence",
                )
        for required in ("README.md", "LICENSE", ".github/workflows/signoff.yml"):
            self.assertIn(required, paths)
        for entry in inventory["hygiene"]:
            if isinstance(entry, dict) and entry["path"].endswith(".yml"):
                self.assertEqual(entry["attest"], "yaml")

        names = [check["name"] for check in inventory["checks"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(names)
        for check in inventory["checks"]:
            with self.subTest(check=check["name"]):
                self.assertFalse(
                    "klt" in check["argv"],
                    "an audit command that re-grades the report citing this "
                    "attestation would be circular",
                )
                self.assertNotIn("signoff-report.json", check["argv"])

    def test_grading_command_exits_3_with_only_item_10_met(self) -> None:
        proc = _run_klt(
            "signoff",
            "--manifest",
            "signoff/block-manifest.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(proc.stderr, "")
        fresh = json.loads(proc.stdout)
        self.assertIsNone(fresh["tier"])
        self.assertEqual(fresh["t1_item_count"], 11)
        self.assertEqual(fresh["t1_met_count"], 1)
        self.assertEqual(fresh["unmet_reason_counts"], {"no_evidence": 10})
        self.assertEqual(_t1_item(fresh, 10)["status"], "met")

    def test_committed_report_passes_freshness_check(self) -> None:
        proc = _run_klt(
            "signoff",
            "--manifest",
            "signoff/block-manifest.json",
            "--check",
            "signoff/signoff-report.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "match")
        self.assertEqual(verdict["drift"], [])

    def test_deliberately_stale_report_fails_freshness_check(self) -> None:
        committed = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            for item_id in (5, 10):
                with self.subTest(mutated_item_id=item_id):
                    stale = copy.deepcopy(committed)
                    if item_id == 5:
                        stale["t1_met_count"] = 2
                        for item in stale["items"]:
                            if item["tier"] == "T1" and item["id"] == item_id:
                                item["status"] = "met"
                                item["reason"] = None
                                break
                    else:
                        stale["t1_met_count"] = 0
                        stale["unmet_reason_counts"] = {"no_evidence": 11}
                        for item in stale["items"]:
                            if item["tier"] == "T1" and item["id"] == item_id:
                                item["status"] = "unmet"
                                item["reason"] = "no_evidence"
                                item["citation"] = None
                                break
                    stale_path = Path(tmp) / f"stale-item-{item_id}.json"
                    stale_path.write_text(
                        json.dumps(stale, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    proc = _run_klt(
                        "signoff",
                        "--manifest",
                        "signoff/block-manifest.json",
                        "--check",
                        str(stale_path),
                        "--format",
                        "json",
                    )
                    self.assertEqual(proc.returncode, 3, proc.stderr)
                    verdict = json.loads(proc.stdout)
                    self.assertEqual(verdict["status"], "drifted")
                    drifted_fields = {entry["field"] for entry in verdict["drift"]}
                    self.assertIn("t1_met_count", drifted_fields)
                    self.assertTrue(
                        any(
                            re.fullmatch(r"items\.\d+\.status", field)
                            for field in drifted_fields
                        ),
                        drifted_fields,
                    )

    def test_item_10_envelope_is_a_fresh_passing_attestation(self) -> None:
        envelope = json.loads(ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(envelope["kind"], "generic")
        self.assertEqual(envelope["t1_item"], 10)
        self.assertEqual(envelope["status"], "pass")
        self.assertEqual(
            envelope["provenance"]["input"]["content_hash"], _sha256(INVENTORY_PATH)
        )
        proc = _run_klt(
            "signoff",
            "--attest",
            "10",
            "--inventory",
            "signoff/item-10-inventory.json",
            "--check",
            "signoff/item-10-repo-hygiene.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "match")
        self.assertEqual(verdict["fresh_status"], "pass")
        self.assertEqual(verdict["drift"], [])

    def test_tampered_item_10_envelope_fails_its_check(self) -> None:
        committed = json.loads(ENVELOPE_PATH.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tampered = copy.deepcopy(committed)
            last = tampered["attestation"]["checks"][-1]
            self.assertTrue(last["passed"])
            last["passed"] = False
            tampered_path = Path(tmp) / "tampered-item-10.json"
            tampered_path.write_text(
                json.dumps(tampered, indent=2) + "\n",
                encoding="utf-8",
            )
            proc = _run_klt(
                "signoff",
                "--attest",
                "10",
                "--inventory",
                "signoff/item-10-inventory.json",
                "--check",
                str(tampered_path),
                "--format",
                "json",
            )
            self.assertEqual(proc.returncode, 3, proc.stderr)
            verdict = json.loads(proc.stdout)
            self.assertEqual(verdict["status"], "drifted")
            self.assertEqual(
                [entry["committed"] for entry in verdict["drift"]],
                [False],
            )

    def test_harness_coverage_alone_leaves_circuit_layout_and_corners_unmet(
        self,
    ) -> None:
        smoke_record = "sim/smoke-5v/records/20261122-215100-2915fb6.md"
        smoke_tb = "sim/smoke-5v/testbench/tb.json"
        for rel in (smoke_record, smoke_tb):
            self.assertTrue(
                (REPO_ROOT / rel).is_file(),
                f"cited harness fixture is missing: {rel}",
            )
        harness_command = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "sim/tests",
        ]
        harness_run = subprocess.run(
            harness_command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            harness_run.returncode,
            0,
            "harness command must succeed so the grader withholds credit "
            f"for design reasons, not command failure:\n{harness_run.stderr}",
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            generic_pass = tmp_dir / "harness-smoke-generic.json"
            generic_pass.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "kind": "generic",
                        "status": "pass",
                        "summary": "Passing harness smoke check, not design evidence",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            file_manifest = tmp_dir / "manifest-harness-files.json"
            file_manifest.write_text(
                json.dumps(
                    {
                        "block": "gf180-nuclear-event-detector",
                        "kind": "analog",
                        "evidence": {
                            "1": smoke_record,
                            "2": smoke_tb,
                            "3": str(generic_pass),
                            "4": str(generic_pass),
                            "5": str(generic_pass),
                            "6": str(generic_pass),
                            "7": str(generic_pass),
                            "9": str(generic_pass),
                            "10": str(generic_pass),
                            "11": str(generic_pass),
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc_files = _run_klt(
                "signoff",
                "--manifest",
                str(file_manifest),
                "--format",
                "json",
            )
            self.assertEqual(proc_files.returncode, 3, proc_files.stderr)
            res_files = json.loads(proc_files.stdout)
            self.assertIsNone(res_files["tier"])
            self.assertEqual(res_files["t1_met_count"], 0)
            by_id = {
                item["id"]: item for item in res_files["items"] if item["tier"] == "T1"
            }
            for item_id in (1, 2, 3, 4, 5, 6, 7, 9, 10, 11):
                self.assertEqual(by_id[item_id]["status"], "unmet")
            # The cited smoke files were read and declined as design evidence;
            # a missing file would surface as a different reason.
            self.assertEqual(by_id[1]["reason"], "unreadable_evidence")
            self.assertEqual(by_id[2]["reason"], "unrecognized_envelope")

            cmd_manifest = tmp_dir / "manifest-harness-cmd.json"
            cmd_manifest.write_text(
                json.dumps(
                    {
                        "block": "gf180-nuclear-event-detector",
                        "kind": "analog",
                        "evidence": {
                            "1": {"command": harness_command},
                            "5": {"command": harness_command},
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc_cmd = _run_klt(
                "signoff",
                "--manifest",
                str(cmd_manifest),
                "--format",
                "json",
            )
            self.assertEqual(proc_cmd.returncode, 3, proc_cmd.stderr)
            res_cmd = json.loads(proc_cmd.stdout)
            self.assertIsNone(res_cmd["tier"])
            self.assertEqual(res_cmd["t1_met_count"], 0)
            cmd_by_id = {
                item["id"]: item for item in res_cmd["items"] if item["tier"] == "T1"
            }
            for item_id in (1, 5):
                self.assertEqual(cmd_by_id[item_id]["status"], "unmet")
                self.assertNotEqual(cmd_by_id[item_id]["reason"], "command_failed")
                self.assertEqual(cmd_by_id[item_id]["reason"], "unreadable_evidence")


if __name__ == "__main__":
    unittest.main()

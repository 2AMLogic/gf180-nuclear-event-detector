from __future__ import annotations

import copy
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


class SignoffBaselineTests(unittest.TestCase):
    def test_manifest_declares_analog_block_without_evidence(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["block"], "gf180-nuclear-event-detector")
        self.assertEqual(manifest["kind"], "analog")
        self.assertEqual(manifest["evidence"], {})
        self.assertNotIn("disclosed_evidence", manifest)

    def test_committed_report_keeps_all_t1_items_unmet_and_matches_readme_pin(
        self,
    ) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(report["block"], "gf180-nuclear-event-detector")
        self.assertEqual(report["kind"], "analog")
        self.assertIsNone(report["tier"])
        self.assertEqual(report["t1_item_count"], 11)
        self.assertEqual(report["t1_met_count"], 0)
        self.assertEqual(report["unmet_reason_counts"], {"no_evidence": 11})

        t1_items = [item for item in report["items"] if item["tier"] == "T1"]
        self.assertEqual([item["id"] for item in t1_items], list(range(1, 12)))
        for item in t1_items:
            with self.subTest(item_id=item["id"]):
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

    def test_grading_command_exits_3_with_all_t1_unmet(self) -> None:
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
        self.assertEqual(fresh["t1_met_count"], 0)
        self.assertEqual(fresh["unmet_reason_counts"], {"no_evidence": 11})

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
                    stale["t1_met_count"] = 1
                    for item in stale["items"]:
                        if item["tier"] == "T1" and item["id"] == item_id:
                            item["status"] = "met"
                            item["reason"] = None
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

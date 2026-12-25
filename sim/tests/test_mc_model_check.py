"""The variation-source model check: its committed inputs, record and checker.

No simulator or PDK needed: the tests read the committed ``klt sim`` reports.
"""

from __future__ import annotations

import copy
import hashlib
import unittest
from pathlib import Path

from sim.harness import pdk
from sim.mc_model_check import check, generate

RECORDS = sorted(p for p in (generate.HERE / "records").glob("*") if p.is_dir())


class CommittedInputs(unittest.TestCase):
    def test_requests_and_netlists_match_the_generator(self):
        for name, text in generate.files().items():
            with self.subTest(name=name):
                self.assertEqual((generate.HERE / name).read_text(), text)


class PdkStamp(unittest.TestCase):
    def test_final_newline_is_not_hashed(self):
        bare = hashlib.sha256(generate.PDK_VERSION.encode()).hexdigest()
        self.assertEqual(generate.pdk_stamp(generate.PDK_VERSION + "\n"), bare)
        self.assertEqual(generate.PDK_STAMP_SHA256, bare)

    def test_pin_matches_the_installed_pdk(self):
        try:
            found = pdk.find_pdk()
        except pdk.PdkNotFound:
            self.skipTest("no PDK installed")
        if found.version != generate.PDK_VERSION:
            self.skipTest(f"installed PDK is {found.version}, not the pin")
        sources = (found.path / "SOURCES").read_text()
        self.assertEqual(generate.pdk_stamp(sources), generate.PDK_STAMP_SHA256)


class LatestRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # A missing record is absent evidence, not a broken tree. A record
        # that is present but does not load or grade fails below.
        if not RECORDS:
            raise unittest.SkipTest("no record committed yet")
        cls.runs = check.load(RECORDS[-1])

    def test_passes(self):
        self.assertEqual(check.check(self.runs), [])

    def test_negative_control_both_off_as_global_only(self):
        failures = check.grade("global_only", self.runs["both_off"])
        self.assertTrue(any("v_gate1 must vary" in f for f in failures))
        self.assertTrue(any("v_res must vary" in f for f in failures))

    def test_negative_control_both_off_as_mismatch_only(self):
        failures = check.grade("mismatch_only", self.runs["both_off"])
        self.assertTrue(any("v_gate_diff must vary" in f for f in failures))

    def test_whole_check_fails_on_substituted_results(self):
        for case in ("global_only", "mismatch_only"):
            with self.subTest(case=case):
                runs = dict(self.runs, **{case: self.runs["both_off"]})
                self.assertNotEqual(check.check(runs), [])

    def test_replay_drift_fails(self):
        runs = dict(self.runs, replay=copy.deepcopy(self.runs["replay"]))
        runs["replay"][generate.SEEDS[0]]["v_res"] += 10 * check.TOLERANCE_V
        self.assertTrue(any("replay" in f for f in check.check(runs)))

    def test_resistor_is_reported_as_not_covered_locally(self):
        self.assertFalse(check.resistor_has_local_term(self.runs))
        self.assertIn("0004-flag-output", check.summary(self.runs))


def fleet_report(case: str, job_id: str = "job-a") -> dict:
    """The fields ``check.bind`` reads, as a matching fleet report has them."""
    return {
        "environment": {
            "netlist_sha256": check._sha256(generate.HERE / f"{case}.spice"),
            "netlist_closure": [
                {"sha256": check._sha256(generate.HERE / "circuit.spice")}
            ],
            "monte_carlo": dict(generate.request(case)["monte_carlo"]),
            "models_lib_sha256": "lib",
            "models_param_file_sha256": "param",
            "remote": {
                "job_id": job_id,
                "worker_environment": {
                    "pdk": {
                        "stamp_scheme": "sources-sha256",
                        "stamp_sha256": generate.PDK_STAMP_SHA256,
                    }
                },
            },
        },
        "corners": [{"process": "joint", "temperature_c": generate.TEMPERATURE_C}],
    }


class Binding(unittest.TestCase):
    def test_matching_report_is_accepted(self):
        check.bind(fleet_report("global_only"), "global_only")

    def test_report_of_another_case_is_refused(self):
        with self.assertRaisesRegex(check.InputError, "netlist digest"):
            check.bind(fleet_report("both_off"), "global_only")

    def test_other_pdk_revision_is_refused(self):
        report = fleet_report("both_on")
        pdk = report["environment"]["remote"]["worker_environment"]["pdk"]
        pdk["stamp_sha256"] = "0" * 64
        with self.assertRaisesRegex(check.InputError, "PDK stamp"):
            check.bind(report, "both_on")

    def test_other_stamp_scheme_is_refused(self):
        report = fleet_report("both_on")
        pdk_block = report["environment"]["remote"]["worker_environment"]["pdk"]
        pdk_block["stamp_scheme"] = "store-version-sha256"
        with self.assertRaisesRegex(check.InputError, "stamp scheme"):
            check.bind(report, "both_on")

    def test_other_seed_mode_is_refused(self):
        report = fleet_report("both_on")
        report["environment"]["monte_carlo"]["seed_mode"] = "derived"
        with self.assertRaisesRegex(check.InputError, "seed_mode"):
            check.bind(report, "both_on")

    def test_copied_report_is_not_a_replay(self):
        reports = {
            "both_on": fleet_report("both_on"),
            "replay": fleet_report("both_on"),
        }
        with self.assertRaisesRegex(check.InputError, "second job"):
            check.check_same_setup(reports)


class IncompleteReports(unittest.TestCase):
    def test_empty_report_is_refused(self):
        with self.assertRaises(check.InputError):
            check.samples({"corners": []})

    def test_row_without_a_seed_is_refused(self):
        row = {"monte_carlo": None, "status": "pass", "measurements": []}
        with self.assertRaisesRegex(check.InputError, "not a Monte Carlo sample"):
            check.samples({"corners": [row]})

    def test_missing_record_is_refused(self):
        with self.assertRaises(check.InputError):
            check.load(Path(generate.HERE / "records" / "absent"))


if __name__ == "__main__":
    unittest.main()

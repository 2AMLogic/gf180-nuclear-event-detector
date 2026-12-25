"""The variation-source model check: its committed inputs, record and checker.

No simulator or PDK needed: the tests read the committed ``klt sim`` reports.
"""

from __future__ import annotations

import copy
import unittest
from pathlib import Path

from sim.mc_model_check import check, generate

RECORDS = sorted(p for p in (generate.HERE / "records").glob("*") if p.is_dir())


class CommittedInputs(unittest.TestCase):
    def test_requests_and_netlists_match_the_generator(self):
        for name, text in generate.files().items():
            with self.subTest(name=name):
                self.assertEqual((generate.HERE / name).read_text(), text)


class LatestRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert RECORDS, "no committed record"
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


class IncompleteReports(unittest.TestCase):
    def test_empty_report_is_refused(self):
        with self.assertRaises(check.InputError):
            check.samples({"corners": []})

    def test_missing_record_is_refused(self):
        with self.assertRaises(check.InputError):
            check.load(Path(generate.HERE / "records" / "absent"))


if __name__ == "__main__":
    unittest.main()

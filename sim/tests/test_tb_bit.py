"""Invariants of decision 0005's two-pass measurement and grading."""

import unittest

from sim.tb_bit import generate as g
from sim.tb_bit.grade import case_rows, current_budgets, grade, status
from sim.tb_bit.run import NOMINAL


class TestBit(unittest.TestCase):
    def test_trial_pin_budget_reaches_both_timing_endpoints(self):
        # At 0.108 pF on the pin, the pad and fixture leave 6.426 pF external.
        source = g.bc.detector_text()
        for stage in ("normal", "stress"):
            with self.subTest(stage=stage):
                self.assertIn("cext cset 0 6.426p", g.fragment(stage, source, pin_pf=0.108))
                limits = dict.fromkeys(g.SETTINGS, 0.25)
                lines = g.manifest(stage, limits, limits, pin_pf=0.108)["analyses"]
                parts = [line for line in lines if line.startswith("alter cext=")]
                self.assertEqual(parts, ["alter cext=6.426p", "alter cext=9996.426p"] * 2)

    def test_only_the_10_nf_transients_tighten_the_solver_tolerance(self):
        """At the default reltol a 10 nF reset can stick numerically (#118, #141)."""
        limits = {"u10": 0.25, "m1": 0.25}
        for stage in ("normal", "stress", "characterize", "disconnected"):
            reltol, seen = "1e-3", []
            for line in g.manifest(stage, limits, limits)["analyses"]:
                if line.startswith("option reltol="):
                    reltol = line.split("=")[1]
                elif line.startswith(("tran ", "dc ")):
                    long = line.startswith("tran 1u 0.02 ")
                    seen.append(long)
                    self.assertEqual(reltol, "1e-4" if long else "1e-3", (stage, line))
            self.assertEqual(sum(seen), 2 if stage in ("normal", "stress") else 0)

    def test_native_capture_and_open_branch(self):
        for path, content in g.files().items():
            self.assertEqual(path.read_text(), content)
        source = g.bc.detector_text()
        connected = g.fragment("normal", source).splitlines()[1:]
        disconnected = g.fragment("disconnected", source).splitlines()[1:]
        self.assertEqual(
            [line.replace("XMTSW native TEST", "XMTSW open_drain TEST") for line in connected],
            disconnected,
        )

    def test_independent_extrema_and_upper_target(self):
        def observation(trip, deviation):
            return {
                "setting": "u10",
                "iset": 10e-6,
                "rise": trip * 10e-6,
                "deviation": deviation,
                "inj": 28e-6 * (1 + deviation),
            }

        b = current_budgets([observation(0.7, 0.01), observation(1, -0.45)])["u10"]
        self.assertAlmostEqual(b["stress_a"], 0.3)
        self.assertAlmostEqual(b["stress_s"], 0.45)
        self.assertAlmostEqual(b["k_floor"], 1.25 * 1.3 / 0.55)
        self.assertLess(b["floor_margin"], 0)
        self.assertIsNone(current_budgets([observation(1, -1)])["u10"]["k_floor"])

    def test_missing_unit_is_not_a_no_capture(self):
        rows = case_rows("normal", [NOMINAL], [])
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(status(r) == "error" and not r["misses"] for r in rows))

    def receiver(self, stage="stress", **changes):
        row = {
            "stage": stage,
            "case": "short",
            "setting": "u10",
            "iset": 10e-6,
            "k_delivered": 2.1,
            "peak": 21e-6,
            "rise": 12.5e-6,
            "overdrive": 1.68,
            "flag_pf": 10,
            "edge": 2.001e-6,
            "vhigh": 1,
            "step_ns": 2,
            "initial": 1.5,
            "qmax": 0,
            "qbmin": 1,
            "trigbefore": -1.5,
            "pulses": 1,
            "triggered": 1,
            "delay_ns": 200,
            "width_us": 13,
            "bracket_ns": 1,
            "vol": 1,
            "released": 1,
            "errors": [],
            "misses": [],
            "margins": {},
        }
        row.update(changes)
        grade(row, {"u10": {"stress_s": 0.25, "stress_a": 0.25}})
        return row

    def test_limit_endpoints_and_failures(self):
        self.assertEqual(status(self.receiver()), "pass")
        row = self.receiver(qmax=0.5, overdrive=1.22, delay_ns=201, width_us=13.001, released=0)
        self.assertEqual(
            set(row["misses"]),
            {"initial Q", "overdrive", "delay ns", "maximum width us", "missing release"},
        )
        row = self.receiver(pulses=0, triggered=0, bracket_ns=-1, width_us=0, released=0)
        self.assertIn("no capture", row["misses"])
        self.assertIn("incomplete width", row["misses"])
        self.assertEqual(status(row), "fail")

    def test_unrealized_stress_is_a_fixture_error(self):
        # A correct average cannot qualify a fast edge with an easy overdrive.
        row = self.receiver(peak=30e-6, rise=10e-6)
        self.assertEqual(
            set(row["errors"]), {"low-current stress calibration", "upper-trip stress calibration"}
        )


if __name__ == "__main__":
    unittest.main()

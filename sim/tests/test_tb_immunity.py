"""PDK-free regressions for the ``tb_immunity`` power-up bench and checker."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "sim" / "tb_immunity"))

import powerup  # noqa: E402

END = 0.0115


def _log(ovmax=-0.7, rmin=0.999, tlast=END, extra=""):
    return (f"ovmax               =  {ovmax} at=  1.0e-02\n"
            f"rmin                =  {rmin} at=  1.0e-02\n"
            "vddmin              =  0.0 at=  0.0\n"
            "vddmax              =  5.0 at=  1.0e-03\n"
            f"vrefend = 1.01\ntlast = {tlast}\n{extra}")


class CheckerTest(unittest.TestCase):
    def verdict(self, text, status="pass"):
        return powerup.grade(status, text, END)["verdict"]

    def test_released_latch_passes(self):
        self.assertEqual(self.verdict(_log()), "pass")

    def test_either_condition_alone_fails(self):
        self.assertEqual(self.verdict(_log(ovmax=0.001)), "fail")
        self.assertEqual(self.verdict(_log(rmin=0.69)), "fail")

    def test_unfinished_point_is_an_error_never_a_pass(self):
        for text, status in (
            (_log(), "timeout"),
            (_log(tlast=0.005), "pass"),
            (_log(extra="doAnalyses: TRAN:  Timestep too small\n"), "pass"),
            (_log(extra="Error: measure  rmin  (AT) : out of interval\n"), "pass"),
            (_log().replace("rmin", "other"), "pass"),
            (_log(ovmax="1e999"), "pass"),
            ("", "pass"),
        ):
            with self.subTest(text=text, status=status):
                self.assertEqual(self.verdict(text, status), "error")


class DeckTest(unittest.TestCase):
    def test_grid_ramps_settings_and_controls(self):
        units = powerup.units()
        self.assertEqual(len({u["id"] for u in units}), len(units))
        for kind in ("p", "f"):
            mine = [u for u in units if u["kind"] == kind]
            self.assertEqual(len(mine), 45 * 2 * 2)
        self.assertEqual(len([u for u in units if u["kind"] == "c"]), 4)

    def test_observation_is_at_least_10ms_after_the_ramp(self):
        self.assertGreaterEqual(powerup.POST_RAMP_S, 10e-3)
        unit = powerup.units()[0]
        text = powerup.deck(unit, "gf180mcuD", "m.ngspice", "d.ngspice")
        tran = next(line for line in text.splitlines() if line.startswith("tran "))
        self.assertEqual(tran.split()[2], "0.0115")
        self.assertTrue(tran.endswith(" uic"))

    def test_control_netlists_only_add_the_forcing_resistor(self):
        text = powerup.DETECTOR.read_text()
        for rail in powerup.CONTROLS.values():
            forced = powerup.forced_netlist(text, rail)
            self.assertEqual(forced.replace(f"RFORCE Q {rail} 10\n", ""), text)
            self.assertNotEqual(forced, text)


class WaveformTest(unittest.TestCase):
    ROWS = [
        # t, vdd, q, vref, cset, flag, vth
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.7],
        [1.0, 2.0, 0.0, 1.0, 0.0, 2.0, 0.7],
        [2.0, 3.0, 3.0, 1.2, 0.0, 0.0, 0.7],
        [3.0, 5.0, 0.0, 1.0, 0.0, 5.0, 0.7],
        [4.0, 5.0, 0.0, 1.0, 0.0, 5.0, 0.7],
    ]

    def test_event_times(self):
        facts = powerup.wave_facts(self.ROWS)
        self.assertEqual((facts["t_assert"], facts["vdd_assert"]), (2.0, 3.0))
        self.assertEqual(facts["t_release"], 3.0)
        self.assertEqual(facts["t_settle"], 3.0)
        self.assertEqual(facts["vdd_edge_v_per_s"], 2.0)

    def test_decimation_keeps_a_one_sample_glitch(self):
        rows = [[i * 1e-3] + [0.0] * 6 for i in range(1000)]
        rows[500] = [0.5, 0.0, 5.0, 0.0, 0.0, 0.0, 0.0]
        kept = powerup.decimate(rows)
        self.assertIn(rows[500], kept)
        self.assertIn(rows[499], kept)
        self.assertLess(len(kept), 120)


if __name__ == "__main__":
    unittest.main()

"""Row 4 generation, signed budgets and receiver crossings."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from sim.harness import runner, testbench
from sim.harness.corners import build_grid, resolve_corners, supply_points
from sim.tb_flag import generate, nominal


class FlagBench(unittest.TestCase):
    def test_generated_bench_and_full_grid(self):
        for path, content in generate.files().items():
            self.assertEqual(path.read_text(), content, path.name)
        tb = testbench.load(generate.HERE)
        self.assertIn(generate.bc.detector_text(), tb.netlist.read_text())
        points = build_grid(resolve_corners(tb.corners), tb.temperatures_c,
                            supply_points(tb.nominal_supply_v, tb.supply_tolerance))
        self.assertEqual(len(points), 45)
        for tag in ("short", "long", "fine"):
            self.assertEqual(tb.checks[f"wratio_{tag}"], {"min": .70, "max": 1.30})
            for name, limit in (("resistive", 24), ("capacitive", 4), ("residual", 2)):
                self.assertEqual(tb.checks[f"{name}_{tag}"], {"min": -limit, "max": limit})

    def test_trim_changes_only_the_two_timing_resistors(self):
        source = generate.fragment()
        trimmed = nominal.trimmed(source, 1.4).splitlines()[1:]
        changed = [a.split()[0] for a, b in zip(source.splitlines(), trimmed) if a != b]
        self.assertEqual(len(trimmed), len(source.splitlines()))
        self.assertEqual(changed, ["XRPINT", "XRNINT"])


@unittest.skipUnless(shutil.which("ngspice"), "requires ngspice")
class Receiver(unittest.TestCase):
    def measure(self, flag, vdd="5"):
        with tempfile.TemporaryDirectory() as tmp:
            deck = Path(tmp) / "receiver.spice"
            deck.write_text("\n".join([
                "* Row 4 receiver regression", f"vdd vdd 0 {vdd}", f"vf flag 0 PWL({flag})",
                ".control", "set numdgt=10", "tran 5n 12u", *generate.receiver("12u"),
                "let m_width = width", "let m_vol = vol", "let m_released = released",
                "print m_width m_vol m_released", ".endc", ".end",
            ]) + "\n")
            run = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertNotIn("Error:", run.stderr)
            return runner.parse_measurements(run.stdout)

    def test_first_contiguous_pulse_cannot_borrow_a_later_low_or_release(self):
        m = self.measure("0 5 3u 5 4u 0.8 5u 0.8 6u 2 7u 2 8u 0.1 9u 0.1 10u 5")
        # Falling and rising 1.5 V crossings are 3.83333 us and 5.58333 us.
        self.assertAlmostEqual(m["width"] * 1e6, 1.75, places=4)
        self.assertAlmostEqual(m["vol"], 0.8)
        self.assertEqual(m["released"], 0)

    def test_missing_edges_remain_electrical_misses(self):
        for flag in ("0 5 3u 5 4u 2 5u 2 6u 5", "0 5 3u 5 4u 0",
                     "0 0 3u 0 4u 5 5u 5 6u 0 7u 0 8u 5"):
            with self.subTest(flag=flag):
                m = self.measure(flag)
                self.assertEqual(m["width"], 0)
                self.assertEqual(m["released"], 0)

    def test_levels_follow_the_supply_at_the_crossing(self):
        # VDD falls to 4 V before release. 1.2 V defines the end of the low
        # pulse; its return to 3 V clears the new 2.8 V high threshold.
        m = self.measure("0 5 3u 5 4u 0 6u 0 7u 3", "PWL(0 5 4u 5 5u 4)")
        self.assertAlmostEqual(m["width"] * 1e6, 6.4 - 3.7, places=4)
        self.assertEqual(m["released"], 1)

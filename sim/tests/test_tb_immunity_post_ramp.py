"""PDK-free regressions for the post-ramp latch response fixture."""

import json
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1] / "tb_immunity" / "post_ramp"
_INCLUDE = re.compile(r'^\s*\.inc(?:lude)?\s+"([^"]+)"', re.MULTILINE)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.request = json.loads((HERE / "request.json").read_text(encoding="utf-8"))
        self.decks = {entry["id"]: (HERE / entry["deck"]).read_text(encoding="utf-8")
                      for entry in self.request["decks"]}

    def test_request_runs_both_points_and_the_control_on_the_fleet(self):
        self.assertEqual(self.request["backend"], "batch")
        self.assertEqual(sorted(self.decks), ["ss", "tt", "tt_no_pulse"])
        for point, temp, supply in (("tt", "27", "5.0"), ("ss", "-40", "5.5")):
            self.assertIn(f".temp {temp}\n", self.decks[point])
            self.assertIn(f".param VFINAL={supply}\n", self.decks[point])
        self.assertIn('sm141064.ngspice" typical\n', self.decks["tt"])
        self.assertIn('sm141064.ngspice" ss\n', self.decks["ss"])

    def test_every_include_is_stageable_beside_the_deck(self):
        # klt sim refuses an include loaded from above the deck's directory.
        for text in (*self.decks.values(), (HERE / "pulse.inc").read_text(encoding="utf-8")):
            for target in _INCLUDE.findall(text):
                if not target.startswith("$PDK_ROOT/"):
                    self.assertIn(target, ("pulse.inc", "detector.spice"))

    def test_control_is_the_typical_deck_without_photocurrent(self):
        def body(text):
            return [line for line in text.splitlines() if not line.startswith("*")]

        graded, control = body(self.decks["tt"]), body(self.decks["tt_no_pulse"])
        self.assertIn(".param KPULSE=2", graded)
        self.assertEqual([line.replace("KPULSE=2", "KPULSE=0") for line in graded], control)

    def test_both_settings_are_pulsed_above_the_trip_and_checked(self):
        fixture = (HERE / "pulse.inc").read_text(encoding="utf-8")
        self.assertIn("Xlo vdd flag_lo loaded_detector rset=100k iph={KPULSE*10u}", fixture)
        self.assertIn("Xhi vdd flag_hi loaded_detector rset=1k iph={KPULSE*1m}", fixture)
        self.assertIn("Vdd vdd 0 PWL(0 0 100m {VFINAL})", fixture)
        self.assertIn("foreach setting lo hi", fixture)
        for check in ("before_min < 0.7 or final_min < 0.7", "assert_ns <= 0 or assert_ns > 1010",
                      "release_ms <= 0.00101 or release_ms >= 23"):
            self.assertIn(check, fixture)


if __name__ == "__main__":
    unittest.main()

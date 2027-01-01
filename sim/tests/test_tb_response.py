"""Row 3 threshold binding, crossing interpolation and capture classification."""
import json
import math
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from sim.tb_response import bench, decks, measure


class ResponseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The netlist the pinned threshold record ran, so that a later design
        # change does not break these checks. The bench itself reads design/.
        snapshot = (decks.threshold.HERE / "netlist-snapshots" /
                    f"{decks.DEFAULT_THRESHOLD}.spice").read_bytes().decode()
        end = f".ends {decks.bc.SUBCKT}\n"
        cls.detector = snapshot[:snapshot.index(end) + len(end)]
        cls.trips = decks.threshold_trips(decks.DEFAULT_THRESHOLD, cls.detector)
        cls.case = next(decks.cases(cls.trips, nominal=True))

    def test_matrix_and_trip_binding(self):
        units = list(decks.cases(self.trips))
        self.assertEqual(len({u.id for u in units}), 722)
        self.assertEqual(len({u.point for u in units}), 45)
        self.assertEqual(sum(u.kind == "half" for u in units), 360)
        self.assertEqual(sum(u.kind == "control" for u in units), 2)
        self.assertEqual({u.point.vdd for u in units}, {4.5, 5.0, 5.5})
        for u in units:
            point = u.point.corner.name, u.point.temp_c, u.point.vdd
            self.assertEqual(u.trip, self.trips[point][u.setting])
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            decks.threshold_trips(decks.DEFAULT_THRESHOLD, self.detector + "\n")

    def test_prepared_deck_uses_the_detector_and_trip_from_the_threshold_run(self):
        config = json.loads((decks.HERE.parent / "pdk.json").read_bytes())
        pdk = SimpleNamespace(variant=config["default_variant"], model_lib_rel=config["model_lib"],
                              design_include_rel=config["design_include"])
        with TemporaryDirectory() as temp:
            work = Path(temp) / "response"
            bench.prepare(work, [self.case], self.detector, pdk, nominal=True)
            request = json.loads((work / "request.json").read_bytes())
            unit, = request["decks"]
            self.assertEqual(unit["id"], self.case.id)
            deck = (work / unit["deck"]).read_text()
            self.assertIn(self.detector, deck)
            self.assertIn(f"alter @ical[dc] = {self.case.trip}\n", deck)

    def check_threshold_report(self, report, error):
        directory = decks.threshold.HERE
        with TemporaryDirectory() as temp:
            root = Path(temp)
            rid = decks.DEFAULT_THRESHOLD
            for folder, ext in (("records", "md"), ("netlist-snapshots", "spice")):
                (root / folder).mkdir()
                (root / folder / f"{rid}.{ext}").symlink_to(directory / folder / f"{rid}.{ext}")
            report_dir = root / "corners" / rid
            report_dir.mkdir(parents=True)
            (report_dir / "grid.report.json").write_text(json.dumps(report))
            with patch.object(decks.threshold, "HERE", root), self.assertRaisesRegex(ValueError, error):
                decks.threshold_trips(rid, self.detector)

    def threshold_report(self):
        path = decks.threshold.HERE / "corners" / decks.DEFAULT_THRESHOLD / "grid.report.json"
        return json.loads(path.read_bytes())

    def test_missing_corner_is_not_a_partial_grid(self):
        report = self.threshold_report()
        report["corners"].pop()
        self.check_threshold_report(report, "45")

    def test_threshold_grid_must_identify_the_executed_detector(self):
        report = self.threshold_report()
        closure = report["environment"]["netlist_closure"]
        detector = next(e for e in closure if e["path"].startswith("design/"))
        for entries in ([], [dict(detector, scope="external")],
                        [dict(detector, sha256="0" * 64), dict(detector, path="other.spice")],
                        [detector, dict(detector, sha256="0" * 64)]):
            with self.subTest(entries=entries):
                report["environment"]["netlist_closure"] = entries
                self.check_threshold_report(report, "netlist closure")

    def test_integral_interpolates_both_trip_crossings(self):
        wave = [(0., 0.), (1., 2.), (3., 0.)]
        self.assertEqual(measure.edges(wave, 1, 1.), [(1, 0.5, 1), (-1, 2., 2)])
        self.assertEqual(measure.excess_charge(wave, 1.), 0.75)

    def test_first_contiguous_low_owns_its_release(self):
        # A second pulse reaches both rails. It cannot rescue a short first
        # low which bounced above VIL but never recovered to VIH.
        wave = [(t * 1e-6, 0, 0, 0, 0, 0, f) for t, f in
                [(0, 5), (1, 5), (2, 0), (3, 2), (4, 0), (14, 0), (15, 5)]]
        flag = measure.receiver(wave, 5.)
        self.assertAlmostEqual(flag["asserted_s"], 1.7e-6)
        self.assertAlmostEqual(flag["deasserted_s"], 2.75e-6)
        self.assertIsNone(flag["released_to_vih_s"])
        self.assertEqual(measure.verdict(flag, 1.6e-6, 5.)[0], "not captured")
        self.assertEqual(measure.edges([(0, 2), (1, 1), (2, 2)], 1, 1), [])

    def test_release_at_exact_vih(self):
        # A valid 10 us pulse. FLAG first attains VIH at 10.3 us, then
        # stays there, falls away, or rises further. All three release.
        for tail in (3.5, 2., 5.):
            with self.subTest(tail=tail):
                wave = [(t * 1e-6, 0, 0, 0, 0, 0, f) for t, f in
                        [(0, 5), (0.1, 5), (0.2, 0), (10.1, 0), (10.2, 2),
                         (10.3, 3.5), (10.4, 3.5), (11, tail)]]
                flag = measure.receiver(wave, 5.)
                self.assertEqual(flag["released_to_vih_s"], wave[5][0])
                self.assertEqual(measure.verdict(flag, 0.12e-6, 5.)[0], "on time")

    def test_200ns_is_inclusive_and_invalid_output_is_not_late(self):
        flag = dict(idle_min_v=5., asserted_s=200e-9, released_to_vih_s=10.4e-6,
                    pulse_low_v=0.1, width_s=10e-6)
        self.assertEqual(measure.verdict(flag, 0, 5.)[0], "on time")
        self.assertEqual(measure.verdict(dict(flag, asserted_s=201e-9), 0, 5.)[0], "late")
        for bad in (dict(asserted_s=None), dict(released_to_vih_s=None), dict(pulse_low_v=1.01),
                    dict(width_s=6.99e-6), dict(width_s=13.01e-6), dict(idle_min_v=1.0)):
            self.assertEqual(measure.verdict(dict(flag, **bad), 0, 5.)[0], "not captured")

    def test_control_and_incomplete_wave(self):
        c = replace(self.case, kind="control")
        op = dict(cj_f=1e-13, csense_f=2e-13, geff_s=1e-3, sense_trip=1.7, pg_trip=4.1,
                  flag_pin_f=0.1e-12, flag_external_f=9.9e-12)
        wave = [(0., 0., 2., 4.2, 0., 0., 5.), (decks.ONSET, 0., 2., 4.2, 0., 0., 5.),
                (102e-9, c.peak, 2., 4.2, 0., 0., 5.), (decks.STOP, 0., 2., 4.2, 0., 0., 5.)]
        self.assertEqual(measure.grade(c, wave, op)["verdict"], "quiet")
        self.assertEqual(measure.grade(c, wave[:-1] + [(*wave[-1][:-1], 0.)], op)["verdict"],
                         "false flag")
        for rows in (wave[:-1], [wave[0], wave[0], *wave[1:]], [(*wave[0][:-1], math.nan), *wave[1:]]):
            with self.assertRaisesRegex(ValueError, "malformed transient"):
                measure.grade(c, rows, op)
        with self.assertRaisesRegex(ValueError, "measured peak"):
            measure.grade(self.case, wave, op)

    def test_finer_disagreement_is_visible(self):
        primary = self.case
        half = replace(primary, kind="half")
        rows = {
            primary.id: dict(verdict="not captured", reason="never asserted"),
            half.id: dict(verdict="late", reason="delay exceeds 200 ns"),
        }
        summary = bench.summarize([primary, half], rows)
        self.assertIn(primary.id, summary["half_step_disagreements"])
        self.assertEqual(summary["status"], "inconclusive")


if __name__ == "__main__":
    unittest.main()

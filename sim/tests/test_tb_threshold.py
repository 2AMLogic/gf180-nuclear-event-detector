"""tb_threshold's grader and requests (target-spec row 2). No simulator or PDK needed."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

_PATH = Path(__file__).resolve().parents[1] / "tb_threshold" / "bench.py"
_SPEC = importlib.util.spec_from_file_location("tb_threshold_bench", _PATH)
bench = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bench)


def _corner(point, rise=1.0, fall=0.6, vr=1.0, drop=()):
    measurements = []
    for label, (_, i_set) in bench.SETTINGS.items():
        values = {
            "fine_up.irise": rise * i_set, "coarse_up.irise": rise * i_set,
            "fine_dn.ifall": fall * i_set, "coarse_dn.ifall": fall * i_set,
            "fine_up.vr": vr, "fine_up.vref": 1.0,
            "fine_up.start": 0.0, "coarse_up.start": 0.0,
        }
        measurements += [{"name": f"{label}_{k}", "value": None if k in drop else v}
                         for k, v in values.items()]
    process, temp, supply = point
    return {"process": process, "temperature_c": temp, "supply_v": {"vdd": supply},
            "measurements": measurements}


def _report(**kwargs):
    return {"corners": [_corner(p, **kwargs) for p in bench._expected_points()]}


class Checker(unittest.TestCase):
    def test_one_checker_passes_nominal_and_fails_skewed(self):
        self.assertTrue(bench.check_accuracy(10e-6, 10e-6))
        self.assertFalse(bench.check_accuracy(bench.CONTROL_SKEW * 10e-6, 10e-6))
        self.assertFalse(bench.check_accuracy(0.74e-3, 1e-3))
        self.assertFalse(bench.check_accuracy(None, 10e-6))


class Grid(unittest.TestCase):
    def failures(self, report):
        return {f for rows in bench.grade_grid(report).values()
                for _, d in rows for f in d["failures"]}

    def test_clean_grid_has_45_points_and_no_miss(self):
        report = _report()
        self.assertEqual([len(r) for r in bench.grade_grid(report).values()], [45, 45])
        self.assertEqual(self.failures(report), set())

    def test_no_trip_and_no_release_are_failures(self):
        self.assertIn("did not trip", self.failures(_report(drop=("fine_up.irise",))))
        self.assertIn("did not release", self.failures(_report(drop=("fine_dn.ifall",))))

    def test_limits(self):
        self.assertIn("accuracy", self.failures(_report(rise=1.5)))
        self.assertIn("hysteresis", self.failures(_report(fall=0.71)))
        self.assertIn("V_R factor", self.failures(_report(vr=1.2)))

    def test_dropped_point_is_reported_not_removed(self):
        report = _report()
        del report["corners"][0]
        rows = bench.grade_grid(report)["u10"]
        self.assertEqual(len(rows), 45)
        self.assertEqual(sum("did not trip" in d["failures"] for _, d in rows), 1)
        margin, _, points = bench.worst(rows, "rise", 0.75, 1)
        self.assertIsNone(margin)
        self.assertEqual(len(points), 1)

    def test_simulation_errors_are_distinct_from_missing_crossings(self):
        report = _report()
        missing, broken = report["corners"][:2]
        missing.update(status="error",
                       diagnostics=[{"severity": "error", "code": "measurement"}])
        broken.update(status="error",
                      diagnostics=[{"severity": "error", "code": "timeout"}])
        self.assertEqual(bench.simulation_errors(report),
                         {bench.point_of(broken): ["timeout"]})
        rows = bench.grade_grid(report)["u10"]
        self.assertEqual([p for p, d in rows if "simulation error" in d["failures"]],
                         [bench.point_of(broken)])

    def test_point_outside_the_grid_is_refused(self):
        report = _report()
        report["corners"].append(_corner(("tt", 85, 5.0)))
        with self.assertRaises(ValueError):
            bench.grade_grid(report)


class Requests(unittest.TestCase):
    def test_committed_requests_are_current(self):
        self.assertEqual(bench.main(["requests", "--check"]), 0)

    def test_grid_is_the_45_point_matrix_at_both_settings(self):
        request = bench.grid_request()
        corners = request["corners"]
        self.assertEqual(len(corners["process"]) * len(corners["temperature_c"])
                         * len(corners["supply_v"]["vdd"]), 45)
        # Every step, up and down, sets its own Rset: none inherits it from step order.
        for step in request["analysis_steps"]:
            label = step["name"].split("_")[0]
            self.assertEqual(step["alter"]["Rset"], bench.SETTINGS[label][0], step["name"])


if __name__ == "__main__":
    unittest.main()

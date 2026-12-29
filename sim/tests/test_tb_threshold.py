"""tb_threshold's grader and requests (target-spec row 2). No simulator or PDK needed."""

from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_PATH = Path(__file__).resolve().parents[1] / "tb_threshold" / "bench.py"
_SPEC = importlib.util.spec_from_file_location("tb_threshold_bench", _PATH)
bench = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bench)


def _corner(point, rise=1.0, fall=0.6, vr=1.0, drop=()):
    measurements = []
    steps = []
    for label, (_, i_set) in bench.SETTINGS.items():
        values = {
            "fine_up.irise": rise * i_set, "coarse_up.irise": rise * i_set,
            "fine_dn.ifall": fall * i_set, "coarse_dn.ifall": fall * i_set,
            "fine_up.vr": vr, "coarse_up.vr": vr,
            "fine_up.vref": 1.0, "coarse_up.vref": 1.0,
            "fine_up.start": 0.0, "coarse_up.start": 0.0,
        }
        for name, value in values.items():
            measurements.append({"name": f"{label}_{name}", "value": None if name in drop else value,
                                 "status": "error" if name in drop else "pass"})
        steps.extend({"name": f"{label}_{size}_{direction}", "status": "ok"}
                     for size in bench.STEPS for direction in ("up", "dn"))
    process, temp, supply = point
    return {"process": process, "temperature_c": temp, "supply_v": {"vdd": supply},
            "measurements": measurements, "steps": steps}


def _report(**kwargs):
    return {"corners": [_corner(p, **kwargs) for p in sorted(bench._expected_points())],
            "environment": {"remote": {"job_id": "test-grid"}}}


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
        for rows in bench.grade_grid(report).values():
            self.assertEqual(len(rows), 45)
            for point, row in rows:
                self.assertEqual(row["errors"], [], point)
                self.assertEqual(row["failures"], [], point)

    def test_no_trip_and_no_release_are_failures(self):
        no_trip = _report(drop=("fine_up.irise", "fine_up.vr", "fine_up.vref"))
        self.assertIn("did not trip", self.failures(no_trip))
        self.assertIn("did not release", self.failures(_report(drop=("fine_dn.ifall",))))

    def test_limits(self):
        self.assertIn("accuracy", self.failures(_report(rise=1.5)))
        self.assertIn("hysteresis", self.failures(_report(fall=0.71)))
        self.assertIn("V_R factor", self.failures(_report(vr=1.2)))

    def test_point_outside_the_grid_is_refused(self):
        report = _report()
        report["corners"].append(_corner(("tt", 85, 5.0)))
        with self.assertRaises(ValueError):
            bench.grade_grid(report)

    def test_incomplete_sweep_keeps_misses_supported_by_other_sweeps(self):
        report = _report()
        corner = report["corners"][0]
        corner.update(status="error", diagnostics=[{"code": "step_failed", "severity": "error"}])
        for step in corner["steps"]:
            if step["name"] == "u10_coarse_dn":
                step["status"] = "error"
        for m in corner["measurements"]:
            if m["name"] == "u10_fine_dn.ifall":
                m["value"] = 0.8 * bench.SETTINGS["u10"][1]
        row = dict(bench.grade_grid(report)["u10"])[bench.point_of(corner)]
        self.assertEqual(row["errors"], ["incomplete sweep u10_coarse_dn"])
        self.assertEqual(row["failures"], ["hysteresis"])


class Record(unittest.TestCase):
    def render(self, grid):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            run = here / "corners" / "test"
            run.mkdir(parents=True)
            fixture = bench.HERE / "corners" / "20261229-004958-243a650"
            for name in ("control.report.json", "crosscheck.report.json"):
                shutil.copyfile(fixture / name, run / name)
            (run / "grid.report.json").write_text(json.dumps(grid))
            (here / "testbench").symlink_to(bench.HERE / "testbench", target_is_directory=True)
            with patch.object(bench, "HERE", here):
                return bench.record("test")

    def assert_summary(self, record, status, errors, misses):
        self.assertIn(f"**Status**: {status}\n", record)
        self.assertIn(f"Simulation errors: **{errors} of 45 units**", record)
        self.assertIn(f"Points with at least one miss, over both settings: **{misses} of 90**", record)

    def point_rows(self, record, corner):
        point = f"| {corner['process']} {bench._cond(bench.point_of(corner))} |"
        rows = [line for line in record.splitlines() if line.startswith(point)]
        self.assertEqual(len(rows), 2)
        return rows

    def with_failed_probes(self, *probes):
        grid = _report()
        corner = grid["corners"][0]
        corner.update(status="error", diagnostics=[{"code": "measurement", "severity": "error"}])
        for m in corner["measurements"]:
            if m["name"] in probes:
                m.update(status="error", value=None)
        return grid

    def test_missing_rising_crossing_explains_dependent_probes(self):
        grid = self.with_failed_probes("u10_fine_up.irise", "u10_fine_up.vr", "u10_fine_up.vref")
        record = self.render(grid)
        self.assert_summary(record, "fail", errors=0, misses=1)
        low, high = self.point_rows(record, grid["corners"][0])
        self.assertTrue(low.endswith("| did not trip |"), low)
        self.assertTrue(high.endswith("| - |"), high)

    def test_failed_reference_probe_at_an_observed_crossing_is_an_error(self):
        grid = self.with_failed_probes("u10_fine_up.vref")
        record = self.render(grid)
        self.assert_summary(record, "error", errors=1, misses=0)
        low, high = self.point_rows(record, grid["corners"][0])
        self.assertTrue(low.endswith("| - | measurement u10_fine_up.vref |"), low)
        self.assertTrue(high.endswith("| - | - |"), high)

    def test_absent_corner_and_timeout_have_no_electrical_misses(self):
        grid = _report()
        omitted = grid["corners"].pop(0)
        timeout = grid["corners"][0]
        timeout.update(status="error", diagnostics=[{"code": "timeout", "severity": "error"}],
                       measurements=[], steps=[])
        record = self.render(grid)
        self.assert_summary(record, "error", errors=2, misses=0)
        for corner, reason in ((omitted, "missing corner"), (timeout, "timeout")):
            point = f"{corner['process']} {bench._cond(bench.point_of(corner))}"
            self.assertIn(f"{point} ({reason})", record)
            for row in self.point_rows(record, corner):
                self.assertTrue(row.startswith(f"| {point} | none | none |"), row)
                self.assertTrue(row.endswith(f"| - | {reason} |"), row)
        rows = bench.grade_grid(grid)["u10"]
        margin, value, points = bench.worst(rows, "rise", 0.75, 1)
        self.assertIsNone(margin)
        self.assertIsNone(value)
        self.assertCountEqual(points, [bench.point_of(omitted), bench.point_of(timeout)])


class Requests(unittest.TestCase):
    def test_committed_requests_are_current(self):
        self.assertEqual(bench.main(["requests", "--check"]), 0)

    def test_dc_sweep_measurement_units(self):
        for request in (bench.grid_request(), bench.control_request()):
            for step in request["analysis_steps"]:
                for m in step["measurements"]:
                    expected = "A" if m["name"] in ("irise", "ifall") else "V"
                    self.assertEqual(m["unit"], expected, f"{step['name']}.{m['name']}")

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

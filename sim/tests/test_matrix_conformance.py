"""Matrix conformance: what makes a run the full mandated PVT matrix (issue #40).

``report.matrix_conformance`` is the check both callers trust: the CLI
refuses a recorded subset on its ``missing`` list unless ``--subset-reason``
is given (``cli._subset_reason_ok``), and ``report.build_record`` stores its
dict as the record's ``matrix`` block. Its contract is pinned here on the
three grids the simplification was specified against -- a complete grid, a
grid with one absent tuple and otherwise complete axes, and a bench running
at a non-default supply tolerance -- plus the shapes a single shared
normalization has to survive:

* the mandated rails are ``corners.supply_points`` at
  ``DEFAULT_SUPPLY_TOLERANCE``: a bench's own (narrower or wider)
  ``supply_tolerance`` shapes the grid it requests, never the rails it is
  judged against;
* tuple identity is the six-decimal ``report._point_key`` that
  ``report.reconcile_results`` uses, so repeated points never fill a hole,
  coordinate noise below that precision never splits a level, and rails
  that need more than three decimals still match;
* observed levels beyond the mandated ones join the expected product, so a
  hole at an extra temperature counts;
* an empty grid reports every axis gap instead of raising.

Each assertion compares the whole returned dict -- the ``full`` flag, the
gap messages and the coverage block with its sorted samples. No simulator
and no PDK install are needed: every grid is a list of ``PvtPoint`` values
from ``corners.build_grid``.
"""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sim.harness import cli, report  # noqa: E402
from sim.harness.corners import (  # noqa: E402
    DEFAULT_SUPPLY_TOLERANCE,
    DEFAULT_TEMPERATURES_C,
    PvtPoint,
    build_grid,
    resolve_corners,
    supply_points,
)
from sim.harness.testbench import Testbench  # noqa: E402

ONE_HOLE = ("tuples: 1 of 45 process/temperature/supply combinations absent "
            "(e.g. ss/27 C/3.63 V)")

REFUSED_WITHOUT_REASON = (
    "error: this run is a subset of the mandated PVT matrix "
    f"({ONE_HOLE}); a recorded subset needs "
    '--subset-reason "<why>" (or explore it with --no-write)\n'
)


def _bench(tmp: Path, nominal_v: float,
           tolerance: float = DEFAULT_SUPPLY_TOLERANCE) -> Testbench:
    return Testbench(
        directory=tmp / "tb",
        name="conformance-stub",
        netlist=tmp / "tb" / "tb_stub.spice",
        nominal_supply_v=nominal_v,
        supply_tolerance=tolerance,
    )


def _grid(tb: Testbench, tolerance: float,
          temperatures=DEFAULT_TEMPERATURES_C) -> list[PvtPoint]:
    """The grid ``cli.cmd_run`` requests for ``tb`` at ``tolerance``."""
    return build_grid(
        resolve_corners(None), temperatures, supply_points(tb.nominal_supply_v, tolerance)
    )


class MatrixConformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.tb = _bench(self.tmp, 3.3)
        self.full = _grid(self.tb, self.tb.supply_tolerance)

    @staticmethod
    def _tuple(corner: str, temp_c: float, vdd: float) -> dict:
        return {"corner": corner, "temp_c": temp_c, "vdd": vdd}

    def _without(self, hole: dict) -> list[PvtPoint]:
        return [p for p in self.full
                if self._tuple(p.corner.name, p.temp_c, p.vdd) != hole]

    def test_complete_grid_is_full(self) -> None:
        self.assertEqual(len(self.full), 45)
        self.assertEqual(report.matrix_conformance(self.tb, self.full), {
            "full": True,
            "missing": [],
            "coverage": {"complete": True, "expected": 45, "observed": 45,
                         "absent": 0, "absent_samples": []},
        })

    def test_absent_tuple_with_complete_axes_is_a_subset(self) -> None:
        hole = self._tuple("ss", 27.0, 3.63)
        points = self._without(hole)
        self.assertEqual(len(points), 44)
        self.assertEqual(report.matrix_conformance(self.tb, points), {
            "full": False,
            "missing": [ONE_HOLE],
            "coverage": {"complete": False, "expected": 45, "observed": 44,
                         "absent": 1, "absent_samples": [hole]},
        })

    def test_bench_tolerance_shapes_the_grid_not_the_mandated_rails(self) -> None:
        bench = _bench(self.tmp, 5.0, tolerance=0.05)
        own = _grid(bench, bench.supply_tolerance)
        self.assertEqual(sorted({p.vdd for p in own}), [4.75, 5.0, 5.25])
        self.assertEqual(report.matrix_conformance(bench, own), {
            "full": False,
            "missing": [
                "supply: missing 4.50 V, 5.50 V",
                ("tuples: 30 of 75 process/temperature/supply combinations absent "
                 "(e.g. ff/-40 C/4.50 V, ff/-40 C/5.50 V, ff/27 C/4.50 V, "
                 "ff/27 C/5.50 V, ff/125 C/4.50 V, and 25 more)"),
            ],
            "coverage": {"complete": False, "expected": 75, "observed": 45, "absent": 30,
                         "absent_samples": [
                             self._tuple("ff", -40.0, 4.5),
                             self._tuple("ff", -40.0, 5.5),
                             self._tuple("ff", 27.0, 4.5),
                             self._tuple("ff", 27.0, 5.5),
                             self._tuple("ff", 125.0, 4.5),
                         ]},
        })
        mandated = _grid(bench, DEFAULT_SUPPLY_TOLERANCE)
        self.assertTrue(report.matrix_conformance(bench, mandated)["full"])

    def test_empty_grid_reports_every_axis_gap(self) -> None:
        self.assertEqual(report.matrix_conformance(self.tb, []), {
            "full": False,
            "missing": [
                "temperature: missing -40 C, 27 C, 125 C",
                "supply: missing 2.97 V, 3.30 V, 3.63 V",
                "process: only 0 corner(s) (); at least 3 expected",
            ],
            "coverage": {"complete": True, "expected": 0, "observed": 0,
                         "absent": 0, "absent_samples": []},
        })

    def test_hole_at_an_extra_temperature_counts(self) -> None:
        points = _grid(self.tb, DEFAULT_SUPPLY_TOLERANCE, DEFAULT_TEMPERATURES_C + (85.0,))
        hole = self._tuple("ff", 85.0, 2.97)
        points = [p for p in points
                  if self._tuple(p.corner.name, p.temp_c, p.vdd) != hole]
        self.assertEqual(report.matrix_conformance(self.tb, points), {
            "full": False,
            "missing": [("tuples: 1 of 60 process/temperature/supply combinations "
                         "absent (e.g. ff/85 C/2.97 V)")],
            "coverage": {"complete": False, "expected": 60, "observed": 59,
                         "absent": 1, "absent_samples": [hole]},
        })

    def test_repeated_points_do_not_fill_a_hole(self) -> None:
        hole = self._tuple("tt", 125.0, 3.3)
        points = self._without(hole) + self.full[:3]
        coverage = report.matrix_conformance(self.tb, points)["coverage"]
        self.assertEqual(coverage, {"complete": False, "expected": 45, "observed": 44,
                                    "absent": 1, "absent_samples": [hole]})

    def test_coordinate_noise_below_identity_precision_keeps_the_grid_full(self) -> None:
        points = [PvtPoint(corner=p.corner, temp_c=p.temp_c + 4e-7, vdd=p.vdd - 4e-7)
                  for p in self.full]
        matrix = report.matrix_conformance(self.tb, points)
        self.assertEqual((matrix["full"], matrix["coverage"]["expected"]), (True, 45))

    def test_identity_precision_keeps_rails_beyond_three_decimals_distinct(self) -> None:
        bench = _bench(self.tmp, 3.333)
        points = _grid(bench, DEFAULT_SUPPLY_TOLERANCE)
        self.assertEqual(sorted({p.vdd for p in points}), [2.9997, 3.333, 3.6663])
        matrix = report.matrix_conformance(bench, points)
        self.assertEqual((matrix["full"], matrix["coverage"]["expected"]), (True, 45))

    def test_cli_subset_gate_prints_the_gaps_and_needs_a_reason(self) -> None:
        points = self._without(self._tuple("ss", 27.0, 3.63))
        subset = report.matrix_conformance(self.tb, points)
        full = report.matrix_conformance(self.tb, self.full)
        err = io.StringIO()
        with redirect_stderr(err):
            refused = cli._subset_reason_ok(subset, "")
            justified = cli._subset_reason_ok(subset, "  bring-up  ")
            complete = cli._subset_reason_ok(full, "")
        self.assertEqual((refused, justified, complete), (False, True, True))
        self.assertEqual(err.getvalue(), REFUSED_WITHOUT_REASON)


if __name__ == "__main__":
    unittest.main()

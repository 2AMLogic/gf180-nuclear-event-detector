"""The design benches under sim/ (tb_standby, tb_sense_bias) are current and sound.

No simulator and no PDK: these pin the contract sim/bench_common.py sets out
-- a committed bench fragment is the committed detector subcircuit plus the
committed generator, the manifests load through the harness schema, and the
fleet executor rewrites exactly the targets it claims to.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent.parent
SIM = REPO / "sim"
sys.path.insert(0, str(SIM))

import bench_common as bc  # noqa: E402
from harness import fleet, testbench  # noqa: E402
from harness.corners import CORNERS, PvtPoint  # noqa: E402
from harness.runner import PointResult, compose_deck  # noqa: E402

BENCHES = ("tb_standby", "tb_sense_bias")


def _load(bench: str, name: str):
    spec = importlib.util.spec_from_file_location(
        f"{bench}_{name}", SIM / bench / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GeneratedBenches(unittest.TestCase):
    def test_check_exits_zero_for_both_benches(self):
        for bench in BENCHES:
            with self.subTest(bench=bench):
                done = subprocess.run(
                    [sys.executable, str(SIM / bench / "generate.py"), "--check"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_fragment_embeds_the_detector_verbatim_and_names_its_digest(self):
        detector = bc.detector_text()
        for bench in BENCHES:
            with self.subTest(bench=bench):
                fragment = (SIM / bench / "testbench" / f"{bench}.spice").read_text()
                self.assertIn(detector.rstrip("\n"), fragment)
                self.assertIn(f"sha256 {bc.sha256(detector)}", fragment.splitlines()[3])
                self.assertEqual(fragment.count(".subckt gf180_nuclear_event_detector "), 1)
                self.assertEqual(fragment.count(".ends gf180_nuclear_event_detector"), 1)

    def test_a_changed_detector_makes_the_fragments_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "detector.spice"
            changed.write_text(bc.detector_text().replace("w=10u l=1.5u nf=1 m=6", "w=11u l=1.5u nf=1 m=6", 1))
            original = bc.DETECTOR
            bc.DETECTOR = changed
            try:
                for bench in BENCHES:
                    module = _load(bench, "generate")
                    for path, text in module.files().items():
                        with self.subTest(bench=bench, path=path.name):
                            # the manifest names no detector bytes; the fragment does
                            expected = "matches" if path.suffix == ".json" else "STALE"
                            self.assertEqual(bc.write_or_check(path, text, True), expected)
            finally:
                bc.DETECTOR = original

    def test_manifests_load_through_the_harness_schema(self):
        for bench in BENCHES:
            with self.subTest(bench=bench):
                tb = testbench.load(SIM / bench)
                self.assertEqual(tb.name, bench)
                self.assertEqual(tb.nominal_supply_v, 5.0)
                self.assertEqual(tb.corners, ("mos",))
                self.assertEqual(tuple(tb.analyses)[:1], ("op",))
                self.assertGreater(len(tb.measure), 50)
                self.assertTrue(all(name in tb.measure for name in tb.checks))

    def test_every_detector_instance_follows_the_port_order(self):
        for bench in BENCHES:
            fragment = (SIM / bench / "testbench" / f"{bench}.spice").read_text()
            for line in fragment.splitlines():
                if line.startswith("x") and line.endswith(bc.SUBCKT):
                    with self.subTest(bench=bench, line=line):
                        self.assertEqual(len(line.split()), len(bc.PORTS) + 2)


class StandbyBench(unittest.TestCase):
    def setUp(self):
        self.gen = _load("tb_standby", "generate")

    def test_settings_span_the_active_range_with_both_endpoints(self):
        table = self.gen.setting_table()
        self.assertEqual(len(table), 17)
        self.assertEqual(table[0][1], 1e5)
        self.assertEqual(table[-1][1], 1e3)
        self.assertAlmostEqual(table[0][2], 10.0)
        self.assertAlmostEqual(table[-1][2], 1000.0)
        currents = [iset for _t, _r, iset in table]
        self.assertEqual(currents, sorted(currents))
        self.assertEqual(len({self.gen._tag(i) for i in currents}), 17)

    def test_margin_expression_is_record_0008(self):
        text, _ohms, iset = self.gen.setting_table()[9]
        self.assertEqual(
            self.gen.measures()[f"margin_{self.gen._tag(iset)}"],
            f"500 + ({iset:.6g} - 10) - i(vv9)[length(i(vv9))-1]*1e6",
        )
        self.assertEqual(text, "7.5k")

    def test_latch_reset_is_driven_then_released_before_the_readout(self):
        fragment = (SIM / "tb_standby" / "testbench" / "tb_standby.spice").read_text()
        self.assertIn("vc0 cset0 0 PWL(0 {vdd_val} 20n {vdd_val} 21n 0 1u 0)", fragment)
        analyses = self.gen.analyses()
        self.assertEqual(analyses[0], "op")
        self.assertTrue(analyses[-1].startswith("tran "))
        self.assertTrue(all(a.startswith("let ileak") for a in analyses[1:-1]))


class SenseBiasBench(unittest.TestCase):
    def setUp(self):
        self.gen = _load("tb_sense_bias", "generate")

    def test_sweep_covers_both_ends_of_both_ranges_at_every_peak(self):
        tags = [tag for tag, *_ in self.gen.instances()]
        self.assertEqual(len(tags), 12)
        self.assertEqual(len(set(tags)), 12)
        self.assertEqual(
            sorted((tr, td) for *_x, tr, td in self.gen.instances()),
            [("0.1n", "1u")] * 3 + [("0.1n", "5n")] * 3 + [("1n", "1u")] * 3
            + [("1n", "5n")] * 3,
        )
        self.assertEqual(sorted({peak for _t, _p, peak, *_ in self.gen.instances()}),
                         ["100u", "10u", "1m"])

    def test_pulse_source_is_the_double_exponential_scaled_to_its_peak(self):
        fragment = (SIM / "tb_sense_bias" / "testbench" / "tb_sense_bias.spice").read_text()
        self.assertIn(".param t0=300n", fragment)
        self.assertIn(
            "bph0 ph0 0 I='time<t0 ? 0 : ipk0/kk0*(exp(-(time-t0)/td0)-exp(-(time-t0)/tr0))'",
            fragment,
        )
        self.assertIn("vph0 sense0 ph0 0", fragment)

    def test_transfer_criterion_is_graded_and_the_peak_ratio_is_not(self):
        checks = self.gen.checks()
        self.assertEqual(checks["tq_p1000_s0"]["min"], 0.9)
        self.assertNotIn("tpk_p1000_s0", checks)
        self.assertEqual(checks["vmin_p1000_s0"]["min"], 0.001)


class FleetDeck(unittest.TestCase):
    def _deck(self, tmp: Path):
        fragment = tmp / "tb.spice"
        fragment.write_text("v1 1 0 1\n")
        (tmp / "frozen").mkdir()
        frozen = tmp / "frozen" / "tb.spice"
        frozen.write_text(fragment.read_text())
        manifest = tmp / "tb.json"
        manifest.write_text(json.dumps({
            "name": "t", "netlist": "tb.spice", "nominal_supply_v": 5.0,
            "temperatures_c": [27], "measure": {"a": "v(1)"}, "checks": {"a": {"min": 0}},
        }))
        tb = testbench.load(manifest)
        tb.frozen_netlist = frozen
        pdk = SimpleNamespace(
            name="gf180", version="open_pdks abc", variant="gf180mcuD",
            design_include=tmp / "design.ngspice",
            design_include_rel="libs.tech/ngspice/design.ngspice",
            model_lib=tmp / "sm141064.ngspice", model_lib_rel="libs.tech/ngspice/sm141064.ngspice",
        )
        point = PvtPoint(corner=CORNERS["tt"], temp_c=27.0, vdd=5.0)
        return compose_deck(tb, pdk, point), tb, pdk, point

    def test_targets_become_worker_resolvable_and_nothing_else_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck, tb, pdk, point = self._deck(Path(tmp))
            portable = fleet.portable_deck(deck, tb, pdk, "frozen/tb.spice", 6)
            self.assertIn('.include "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/design.ngspice"', portable)
            self.assertEqual(
                portable.count('.lib "$PDK_ROOT/gf180mcuD/libs.tech/ngspice/sm141064.ngspice"'), 6)
            self.assertIn('.include "frozen/tb.spice"', portable)
            self.assertNotIn(str(tmp), portable)
            stripped = [
                line for line in portable.splitlines()
                if line.split()[:1] and line.split()[0].lower() in (".include", ".lib")
            ]
            self.assertEqual(len(stripped), 8)
            def body(text):
                return [ln for ln in text.splitlines()
                        if not ln.lstrip().startswith((".include", ".lib"))]
            self.assertEqual(body(portable), body(deck))

    def test_a_deck_with_an_unexpected_target_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck, tb, pdk, point = self._deck(Path(tmp))
            with self.assertRaises(fleet.FleetError) as caught:
                fleet.portable_deck(deck.replace(".lib ", ".lib "), tb, pdk, "frozen/tb.spice", 5)
            self.assertEqual(caught.exception.code, "deck")
            with self.assertRaises(fleet.FleetError) as caught:
                fleet.portable_deck(deck, tb, pdk, "/etc/passwd", 6)
            self.assertEqual(caught.exception.code, "deck")

    def test_provenance_requires_the_pinned_revision_for_the_executed_models(self):
        pdk = SimpleNamespace(variant="gf180mcuD", version="open_pdks abc")
        good = {"environment": {"remote": {"worker_environment": {"pdk": {
            "stamp_text": "open_pdks abc", "variant": "gf180mcuD",
            "stamp_scope": "executed", "models_staged": False, "stamp_sha256": "00",
        }}, "job_id": "j"}, "engine_version": "47", "max_workers": 2}}
        self.assertEqual(fleet.check_provenance(good, pdk)["worker_pdk_stamp_text"], "open_pdks abc")
        bad = json.loads(json.dumps(good))
        bad["environment"]["remote"]["worker_environment"]["pdk"]["stamp_text"] = "open_pdks zz"
        with self.assertRaises(fleet.FleetError) as caught:
            fleet.check_provenance(bad, pdk)
        self.assertEqual(caught.exception.code, "provenance")
        staged = json.loads(json.dumps(good))
        staged["environment"]["remote"]["worker_environment"]["pdk"]["stamp_scope"] = "image"
        with self.assertRaises(fleet.FleetError):
            fleet.check_provenance(staged, pdk)
        with self.assertRaises(fleet.FleetError):
            fleet.check_provenance({"environment": {}}, pdk)

    def test_the_engine_banner_is_read_from_the_worker(self):
        report = {"environment": {"remote": {"worker_environment": {"simulator": {
            "version_banner": "**\n** ngspice-47 : Circuit level simulation program\n** C\n",
        }}}, "engine_version": "47"}}
        self.assertEqual(fleet._engine_version_line(report),
                         "ngspice-47 : Circuit level simulation program")
        self.assertEqual(fleet._engine_version_line({"environment": {"engine_version": "46"}},
                                                    ), "ngspice-46")


class Summaries(unittest.TestCase):
    def _results(self, names, value):
        return [
            PointResult(point=PvtPoint(corner=CORNERS["tt"], temp_c=27.0, vdd=5.0),
                        status="ok", measurements={n: value(n) for n in names})
        ]

    def test_standby_table_reports_minimum_setting_and_unverified_intervals(self):
        gen = _load("tb_standby", "generate")
        hook = _load("tb_standby", "summarize")
        table = gen.setting_table()
        def limit(iset):
            return 500 + (iset - 10)

        def value(name):
            kind, tag = name.rsplit("_i", 1)
            iset = next(i for _t, _r, i in table if gen._tag(i) == f"i{tag}")
            if kind == "ivdd":
                # non-monotone between the first two settings only
                return 400.0 if iset == 10 else 100.0 + iset
            if kind == "margin":
                return limit(iset) - (400.0 if iset == 10 else 100.0 + iset)

        lines = hook.summarize({}, self._results(list(gen.measures()), value), None)
        row = next(ln for ln in lines if ln.startswith("| `tt_27c_5.00v`"))
        cells = [c.strip() for c in row.strip("|").split("|")]
        self.assertEqual(cells[2], "100k")
        self.assertEqual(cells[3], "10.0")
        self.assertEqual(cells[5], "400.0")
        self.assertEqual(cells[-1], "1")
        text = "\n".join(lines)
        self.assertIn("- **Unverified intervals**: 1 setting interval", text)
        self.assertIn("margin 100.0 uA at R_set 100k on `tt_27c_5.00v`", text)

    def test_sense_bias_table_names_the_pulses_missing_a_bound(self):
        gen = _load("tb_sense_bias", "generate")
        hook = _load("tb_sense_bias", "summarize")
        tags = [tag for tag, *_ in gen.instances()]

        def value(name):
            kind, tag = name.rsplit("_", 2)[0], "_".join(name.rsplit("_", 2)[1:])
            if kind == "tq":
                return 0.5 if tag == "p1000_s0" else 1.0
            if kind == "vmin":
                return -0.7 if tag.startswith("p1000") else 3.0
            if kind == "vmaxr":
                return 1.2 if tag == "p1000_s1" else 0.8
            if kind == "vsenser":
                return 0.78
            return 0.0

        lines = hook.summarize({}, self._results([f"{k}_{t}" for k in (
            "tq", "vmin", "vmaxr", "vsenser") for t in tags], value), None)
        row = next(ln for ln in lines if ln.startswith("| `tt_27c_5.00v`"))
        self.assertIn("| 0.500 | p1000_s0 | -0.700 | p1000_s0 | 1.200 | p1000_s1 |", row)
        self.assertIn("| p1000_s0, p1000_s1, p1000_s2, p1000_s3 |", row)
        self.assertIn("**Lowest sensing-node voltage on the grid**: -0.700 V", "\n".join(lines))


class SelftestSummary(unittest.TestCase):
    def test_table_shows_floors_holding_normally_and_breaking_sabotaged(self):
        from harness import selftest_summary

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "frozen").mkdir()
            (ws / "frozen" / "tb.json").write_text(json.dumps({
                "name": "t", "measure": {"a": "v(1)", "b": "v(2)"},
                "checks": {"a": {"min_spread_pct_by_axis": {"process": 2}}},
            }))
            for grid, scale in (("normal", 1.0), ("sabotaged", 1.0)):
                (ws / grid).mkdir()
                for corner, k in (("tt", 1.0), ("ff", 1.1), ("ss", 0.9)):
                    value = (2.0 + (k - 1.0) * scale) if grid == "normal" else 2.0
                    (ws / grid / f"{corner}_27c_5.00v.log").write_text(
                        f"m_a = {value:.6g}\nm_b = 1.000000e+00\n")
            text = selftest_summary.summary(ws)
        self.assertIn("| `a` | 2 | 10 .. 10 | 0 | yes | yes |", text)
        self.assertIn("Normal grid: 1 of 2 measurements move", text)
        self.assertIn("Sabotaged grid (every family forced to typical): 0 of 2", text)
        self.assertIn("(no fleet report in this workspace)", text)
        self.assertNotIn("| `b` |", text)


if __name__ == "__main__":
    unittest.main()

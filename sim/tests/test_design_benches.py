"""The design benches under sim/ (tb_standby, tb_sense_bias) are current and sound.

No simulator and no PDK: these pin the contract sim/bench_common.py sets out
-- a committed bench fragment is the committed detector subcircuit plus the
committed generator, the manifests load through the harness schema, and the
fleet executor rewrites exactly the targets it claims to.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import hashlib
import io
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent.parent
SIM = REPO / "sim"
sys.path.insert(0, str(SIM))

import bench_common as bc  # noqa: E402
from harness import cli, fleet, report, testbench  # noqa: E402
from harness.corners import CORNERS, PvtPoint  # noqa: E402
from harness.runner import PointResult, compose_deck  # noqa: E402

BENCHES = ("tb_standby", "tb_sense_bias")

#: The codes ``klt sim`` treats as a retryable launch refusal (its
#: ``RETRYABLE_LAUNCH_CODES``): a Spot shortage and the fleet's instance cap.
REFUSAL_CODES = ("batch_no_capacity", "batch_concurrency_cap")

#: klt's code for a launch that may still start its job, and what it says.
UNKNOWN_CODE = "batch_launch_unknown"
UNKNOWN_MESSAGE = ("fleet launch timed out. Job pending-42 may still start. "
                   "Check `klt sim request.json --job-status pending-42`")
SPLIT_RETRY = ("Re-run the same --submit-only to retry eligible shards, "
               "or use --attach with --collect-partial.")


def _refusing_klt(code: str, where: str, message: str = "batch backend failed: fleet full"):
    """A ``klt sim`` that exits 1 with an error envelope carrying ``code``,
    saved to ``--report-out`` ("report"), written to stderr ("transcript") or
    both ("both"): the shapes klt 0.10.19 produces for a terminal error."""
    text = json.dumps({"schema_version": 1, "error": {
        "command": "sim", "code": code, "limit": "shared_vcpu_budget", "message": message}}) + "\n"

    def refuse(argv, *, stderr, **kwargs):
        if where in ("report", "both"):
            Path(argv[argv.index("--report-out") + 1]).write_text(text)
        if where in ("transcript", "both"):
            stderr.write("klt sim: launching on the batch fleet\n" + text)
        return subprocess.CompletedProcess(argv, 1, "", "")
    return refuse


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
                self.assertTrue(any(cmd.startswith("tran ") for cmd in tb.analyses))
                self.assertGreater(len(tb.measure), 50)
                self.assertTrue(all(name in tb.measure for name in tb.checks))

    def test_every_detector_instance_follows_the_port_order(self):
        for bench in BENCHES:
            fragment = (SIM / bench / "testbench" / f"{bench}.spice").read_text()
            for line in fragment.splitlines():
                if line.startswith("x") and line.endswith(bc.SUBCKT):
                    with self.subTest(bench=bench, line=line):
                        self.assertEqual(len(line.split()), len(bc.PORTS) + 2)

    def test_dc_reverse_bias_excludes_zero_and_includes_the_supply(self):
        point = PvtPoint(corner=CORNERS["tt"], temp_c=27, vdd=5)
        for bench in BENCHES:
            tb = testbench.load(SIM / bench)
            ratios = [name for name in tb.measure if name.startswith("vsenser_")]
            self.assertTrue(ratios)
            checks = {name: tb.checks[name] for name in ratios}
            for value, passes in ((-0.01, False), (0, False), (1e-30, True),
                                  (1, True), (1.01, False)):
                with self.subTest(bench=bench, ratio=value):
                    result = PointResult(point, status="ok", measurements=dict.fromkeys(ratios, value))
                    failures = report.evaluate_checks(checks, [result], {})
                    self.assertEqual({f["measurement"] for f in failures}, set() if passes else set(ratios))


class StandbyBench(unittest.TestCase):
    def setUp(self):
        self.gen = _load("tb_standby", "generate")

    def test_settings_span_the_active_range_with_both_endpoints(self):
        table = self.gen.setting_table()
        self.assertEqual(len(table), 23)
        self.assertEqual(table[0][1], 1e5)
        self.assertEqual(table[-1][1], 1e3)
        self.assertAlmostEqual(table[0][2], 10.0)
        self.assertAlmostEqual(table[-1][2], 1000.0)
        currents = [iset for _t, _r, iset in table]
        self.assertEqual(currents, sorted(currents))
        self.assertEqual(len({self.gen._tag(i) for i in currents}), len(table))

    def test_margin_expression_is_record_0008(self):
        lines = self.gen.analyses()
        for i, (_, _, iset) in enumerate(self.gen.setting_table()):
            self.assertIn(f"let margin{i} = 500 + ({iset:.6g} - 10) - ivddend{i}*1e6", lines)
            tag = self.gen._tag(iset)
            self.assertIn(f"settled{i} gt 0", self.gen.measures()[f"budgetmiss_{tag}"])
            self.assertEqual(self.gen.checks()[f"settled_{tag}"]["min"], 1)

    def test_current_and_node_ranges_are_checked_after_latch_initialization(self):
        fragment = (SIM / "tb_standby" / "testbench" / "tb_standby.spice").read_text()
        self.assertIn("ccset0 cset0 0 10p", fragment)
        self.assertIn(".ic v(x0.q)=0 v(x0.qb)=4.5", fragment)
        self.assertIn("vs0 vsrc0 0 PWL(0 4.5 1u 4.5 201u {vdd_val})", fragment)
        self.assertEqual(self.gen.measures()["vsenser_i10"], "senseend0/vddend0")
        lines = self.gen.analyses()
        for vec in ("i(vv0)", "v(sense0)", "v(rset0)", "v(x0.vref)", "v(flag0)", "v(cset0)"):
            target = f" pp {vec} from={self.gen.WINDOW_START} to={self.gen.T_STOP}"
            self.assertTrue(any(cmd.endswith(target) for cmd in lines), target)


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

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is needed for the waveform regression")
    def test_reset_peak_and_prepulse_charge_are_excluded(self):
        # A 9 V reset excursion, a 1 V baseline, then a 1 ns ramp to 2 V
        # at onset. Use the production measurements on this analytic waveform.
        wave = "PWL(0 9 20n 9 21n 1 299.999n 1 300n 1 301n 2 3.3u 2)"
        commands = self.gen.pulse_measurements(0)
        commands[0] = "let mirror0 = v(sense0)"
        deck = [
            "window regression", f"vs sense0 0 {wave}", f"ifake 0 ph {wave}",
            "vph0 ph 0 0", f"vf flag0 0 {wave}", ".subckt comparator a",
            "ep cmpp 0 a 0 1", "en cmpn 0 a 0 1", "et trig 0 a 0 1", ".ends",
            "x0 sense0 comparator", ".control", "tran 1n 3.3u", *commands,
            "print baseline0 trighi0 qmirror0", "quit", ".endc", ".end",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "window.spice"
            path.write_text("\n".join(deck) + "\n")
            done = subprocess.run(["ngspice", "-b", str(path)], capture_output=True,
                                  text=True, check=True, timeout=10)
        self.assertRegex(done.stdout, r"baseline0\s*=\s*1[.]0+e\+00")
        self.assertRegex(done.stdout, r"trighi0\s*=\s*2[.]0+e\+00")
        self.assertRegex(done.stdout, r"qmirror0\s*=\s*2[.]9995[0-9]*e-06")

    def test_transfer_criterion_is_graded_and_the_peak_ratio_is_not(self):
        checks = self.gen.checks()
        self.assertEqual(checks["tq_p1000_s0"]["min"], 0.9)
        self.assertNotIn("tpk_p1000_s0", checks)

    def test_pulse_minimum_requires_positive_voltage(self):
        tb = testbench.load(SIM / "tb_sense_bias")
        names = [f"vmin_{tag}" for tag, *_ in self.gen.instances()]
        checks = {name: tb.checks[name] for name in names}
        point = PvtPoint(corner=CORNERS["tt"], temp_c=27, vdd=5)
        for voltage, passes in ((-0.0005, False), (0, False), (0.0005, True)):
            with self.subTest(voltage=voltage):
                result = PointResult(point, status="ok", measurements=dict.fromkeys(names, voltage))
                failures = report.evaluate_checks(checks, [result], {})
                self.assertEqual({f["measurement"] for f in failures}, set() if passes else set(names))


class FleetDeck(unittest.TestCase):
    def _pdk(self, tmp: Path):
        return SimpleNamespace(
            name="gf180", version="open_pdks abc", variant="gf180mcuD",
            design_include=tmp / "design.ngspice",
            design_include_rel="libs.tech/ngspice/design.ngspice",
            model_lib=tmp / "sm141064.ngspice", model_lib_rel="libs.tech/ngspice/sm141064.ngspice",
        )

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
        pdk = self._pdk(tmp)
        point = PvtPoint(corner=CORNERS["tt"], temp_c=27.0, vdd=5.0)
        # The fleet composes single-threaded decks (units share a worker).
        return compose_deck(tb, pdk, point, num_threads=1), tb, pdk, point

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
        }}, "job_id": "j"}, "engine_version": "47", "engine_host": "worker", "max_workers": 2}}
        pins = {"ngspice_min_major": 46, "pdk_version": pdk.version}
        self.assertTrue(fleet.check_provenance(good, pdk, pins=pins)["toolchain"]["conforms"])
        for version, host in (("45", "worker"), ("47", "submit")):
            old = json.loads(json.dumps(good))
            old["environment"].update(engine_version=version, engine_host=host)
            with self.assertRaises(fleet.FleetError) as caught:
                fleet.check_provenance(old, pdk, pins=pins)
            self.assertEqual(caught.exception.code, "toolchain_drift")
            qualified = fleet.check_provenance(old, pdk, pins=pins, allow_drift=True)
            self.assertFalse(qualified["toolchain"]["conforms"])
            self.assertEqual(qualified["toolchain"]["drift"][0]["tool"], "ngspice")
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

    def test_every_job_of_a_split_grid_must_prove_what_it_ran(self):
        pdk = SimpleNamespace(variant="gf180mcuD", version="open_pdks abc")
        pins = {"ngspice_min_major": 46, "pdk_version": pdk.version}

        def job(job_id, stamp=pdk.version, engine=47):
            return {"job_id": job_id, "remote": {"worker_environment": {
                "simulator": {"version_banner": f"** ngspice-{engine} : Circuit level"},
                "pdk": {"stamp_text": stamp, "variant": pdk.variant, "stamp_sha256": stamp,
                        "stamp_scope": "executed", "models_staged": False}}}}

        def check(*shards):
            report = {"environment": {"remote": {"shards": list(shards)}}}
            return fleet.check_provenance(report, pdk, pins=pins)

        self.assertEqual(check(job("a"), job("b"))["job_id"], "a, b")
        for bad in (job("b", stamp="open_pdks zz"), job("b", engine=48),
                    {"job_id": "b", "state": "lost"}):
            with self.assertRaises(fleet.FleetError):
                check(job("a"), bad)
        with self.assertRaises(fleet.FleetError):
            check()

    def test_successful_unit_requires_its_deck_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, tb, pdk, point = self._deck(Path(tmp))
            report = {"mode": "decks", "units": [{"id": point.corner_id, "status": "pass"}]}
            proc = subprocess.CompletedProcess([], 0, json.dumps(report), "")
            with mock.patch.object(fleet, "check_provenance", return_value={}), \
                    mock.patch.object(fleet.subprocess, "run", return_value=proc), \
                    self.assertRaisesRegex(fleet.FleetError, "missing deck_sha256"):
                fleet.run_grid_fleet(tb, pdk, [point], Path(tmp))

    def _collect_split(self, tmp: Path, shard_state: str, diagnostics: list):
        """Run a one-point grid whose report says a second job went wrong."""
        deck, tb, pdk, point = self._deck(tmp)
        digest = hashlib.sha256(fleet.portable_deck(
            deck, tb, pdk, "frozen/tb.spice", len(point.corner.sections)).encode()).hexdigest()
        report = {
            "mode": "decks", "status": "error",
            "units": [{"id": point.corner_id, "status": "error" if diagnostics else "pass",
                       "deck_sha256": digest, "diagnostics": diagnostics}],
            "environment": {"remote": {"shards": [
                {"index": 0, "job_id": "ran", "state": "collected", "unit_ids": ["other"],
                 "remote": {"worker_environment": {}}},
                {"index": 1, "job_id": "bad", "state": shard_state,
                 "unit_ids": [point.corner_id], "remote": {"worker_environment": None}},
            ]}},
        }
        proc = subprocess.CompletedProcess([], 4, json.dumps(report), "")
        return tb, pdk, point, proc

    def test_a_failed_job_fails_its_points_even_when_their_units_passed(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb, pdk, point, proc = self._collect_split(Path(tmp), "failed", [])
            ok = PointResult
            with mock.patch.object(fleet, "check_provenance", return_value={}), \
                    mock.patch.object(fleet, "_unit_output", return_value=("", 0)), \
                    mock.patch.object(fleet, "classify_output", return_value=mock.Mock(
                        spec=ok, status="ok", message="")), \
                    mock.patch.object(fleet.subprocess, "run", return_value=proc):
                run = fleet.run_grid_fleet(tb, pdk, [point], Path(tmp))
            self.assertEqual(run.results[0].status, "failed")
            self.assertIn("job", run.results[0].message)
            deck = (Path(tmp) / f"{point.corner_id}.spice").read_text()
            self.assertIn("set num_threads=1\n", deck)

    def test_recovered_job_state_changes_the_record_verdict(self):
        for location, state in (("job", "timeout"), ("job", "failed"), ("job", "cancelled"),
                                ("shard", "timeout"), ("shard", "failed"), ("job", "done")):
            with self.subTest(location=location, state=state), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _, tb, pdk, point = self._deck(root)
                pdk.provenance = lambda: {}

                def collect(argv, *, unit_id=point.corner_id, root=root, location=location, state=state, **kwargs):
                    unit_dir = Path(argv[argv.index("-o") + 1]) / unit_id
                    unit_dir.mkdir(parents=True)
                    for stream, content in (("stdout", b"m_a = 2\n"), ("stderr", b"")):
                        (unit_dir / f"{stream}.bin").write_bytes(content)
                    digest = hashlib.sha256((root / f"{unit_id}.spice").read_bytes()).hexdigest()
                    unit = {"id": unit_id, "status": "pass", "exit_code": 0, "deck_sha256": digest,
                            "stdout": f"{unit_id}/stdout.bin", "stderr": f"{unit_id}/stderr.bin"}
                    remote = {"job_id": "recovered", "state": state}
                    if location == "shard":
                        remote = {"shards": [{"job_id": "recovered", "state": "collected",
                                              "unit_ids": [unit_id], "remote": remote}]}
                    data = {"mode": "decks", "status": "pass", "units": [unit],
                            "environment": {"remote": remote}}
                    Path(argv[argv.index("--report-out") + 1]).write_text(json.dumps(data))
                    return subprocess.CompletedProcess(argv, 124 if state == "timeout" else 0, "", "")

                with mock.patch.object(fleet, "check_provenance", return_value={}), \
                        mock.patch.object(fleet.subprocess, "run", side_effect=collect):
                    run = fleet.run_grid_fleet(tb, pdk, [point], root)
                record = report.build_record(tb, pdk, [point], run.results, "ngspice-47",
                                             root, "test", "", 0.0, git={}, allow_unswept_axes=True)
                self.assertEqual(record["status"], "pass" if state == "done" else "error")
                self.assertEqual(run.results[0].measurements, {"a": 2})
                self.assertEqual(run.provenance["unhashed_streams"], 2)
                if state != "done":
                    self.assertIn(state, run.results[0].message)

    def test_an_errored_deck_does_not_hide_another_decks_violation(self):
        done = {"state": "done", "exit_code": "0"}
        verdict = {"state": "failed", "exit_code": "4"}
        for shape, job, shard_state in (
            ("completed", done, None), ("provider-failed", verdict, None),
            ("split", done, "failed"), ("split-provider-failed", verdict, "failed"),
        ):
            with self.subTest(shape=shape), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _, tb, pdk, first = self._deck(root)
                pdk.provenance = lambda: {}
                second = dataclasses.replace(first, vdd=first.vdd + 0.5)
                points = [first, second]
                ids = [p.corner_id for p in points]

                def collect(argv, *, ids=ids, root=root, job=job, shard_state=shard_state, **kwargs):
                    units = []
                    for unit_id, status, code, out in (
                        (ids[0], "pass", 0, b"m_a = 4.5\n"), (ids[1], "error", 2, b""),
                    ):
                        unit_dir = Path(argv[argv.index("-o") + 1]) / unit_id
                        unit_dir.mkdir(parents=True)
                        (unit_dir / "stdout.bin").write_bytes(out)
                        (unit_dir / "stderr.bin").write_bytes(b"")
                        deck = (root / f"{unit_id}.spice").read_bytes()
                        units.append({"id": unit_id, "status": status, "exit_code": code,
                                      "deck_sha256": hashlib.sha256(deck).hexdigest(),
                                      "stdout": f"{unit_id}/stdout.bin",
                                      "stderr": f"{unit_id}/stderr.bin"})
                    remote = {"job_id": "mixed", **job}
                    if shard_state:
                        remote = {"shards": [{"job_id": "mixed", "state": shard_state,
                                              "unit_ids": ids, "remote": remote}]}
                    data = {"mode": "decks", "status": "error", "units": units,
                            "environment": {"remote": remote}}
                    Path(argv[argv.index("--report-out") + 1]).write_text(json.dumps(data))
                    return subprocess.CompletedProcess(argv, 4, "", "")

                with mock.patch.object(fleet, "check_provenance", return_value={}), \
                        mock.patch.object(fleet.subprocess, "run", side_effect=collect):
                    run = fleet.run_grid_fleet(tb, pdk, points, root)
                tb = dataclasses.replace(tb, checks={"a": {"min": 5.0}})
                record = report.build_record(tb, pdk, points, run.results, "ngspice-47",
                                             root, "test", "", 0.0, git={}, allow_unswept_axes=True)
                self.assertEqual(record["status"], "error")
                self.assertEqual([r.status for r in run.results], ["ok", "failed"])
                self.assertEqual([(f["value"], f["limit"]) for f in record["checks"]["failures"]],
                                 [(4.5, 5.0)])

    def test_only_errored_units_can_account_for_a_failed_job(self):
        units = {"a": {"status": "pass"}, "b": {"status": "error"}}
        for job in ({"state": "timeout", "exit_code": "4"}, {"state": "cancelled", "exit_code": "4"},
                    {"state": "failed", "exit_code": "1"}, {"state": "failed"}):
            with self.subTest(job=job):
                reasons = fleet._job_failures({"status": "error", "environment": {"remote": job}}, units)
                self.assertEqual(set(reasons), set(units))

    def test_a_nested_job_failure_only_invalidates_its_own_shard(self):
        units = {"a": {"status": "pass"}, "b": {"status": "pass"}}
        report = {"status": "error", "environment": {"remote": {"shards": [
            {"job_id": "ok", "state": "collected", "unit_ids": ["a"], "remote": {"state": "done"}},
            {"job_id": "late", "state": "collected", "unit_ids": ["b"], "remote": {"state": "timeout"}},
        ]}}}
        reasons = fleet._job_failures(report, units)
        self.assertEqual(set(reasons), {"b"})
        self.assertIn("late", reasons["b"])

    def test_failure_with_unknown_units_explains_why_every_point_failed(self):
        units = {"a": {"status": "pass"}, "b": {"status": "pass"}}
        report = {"environment": {"remote": {"shards": [
            {"job_id": "worker-1", "state": "failed", "unit_ids": []},
        ]}}}
        reasons = fleet._job_failures(report, units)
        self.assertEqual(set(reasons), set(units))
        self.assertIn("worker-1 listed no unit IDs", reasons["a"])

    def test_one_failed_unit_explains_a_report_error(self):
        units = {"a": {"status": "pass"}, "b": {"status": "timeout"}}
        self.assertEqual(fleet._job_failures({"status": "error"}, units), {})
        units["b"]["status"] = "pass"
        self.assertEqual(set(fleet._job_failures({"status": "error"}, units)), set(units))

    def test_a_job_refused_for_capacity_is_a_capacity_refusal(self):
        for code in REFUSAL_CODES:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                _, tb, pdk, point = self._deck(Path(tmp))
                points = [point, dataclasses.replace(point, temp_c=85)]
                with mock.patch.object(fleet.subprocess, "run", side_effect=self._split_klt(None, code)), \
                        self.assertRaises(fleet.FleetError) as caught:
                    fleet.run_grid_fleet(tb, pdk, points, Path(tmp), max_units_per_job=1)
                self.assertEqual(caught.exception.code, code)
                self.assertRegex(str(caught.exception), r"refused: shard 1 .*ran: shard 0")

    def test_an_error_envelope_is_reported_under_klts_own_code(self):
        """klt exits 1 with no report: its envelope reaches the harness through
        --report-out, stderr or both, and its code is the failure's code."""
        for code in (*REFUSAL_CODES, "batch_launch_credentials"):
            for where in ("report", "transcript", "both"):
                with self.subTest(code=code, where=where), tempfile.TemporaryDirectory() as tmp:
                    _, tb, pdk, point = self._deck(Path(tmp))
                    with mock.patch.object(fleet.subprocess, "run", side_effect=_refusing_klt(code, where)), \
                            self.assertRaises(fleet.FleetError) as caught:
                        fleet.run_grid_fleet(tb, pdk, [point], Path(tmp))
                    self.assertEqual(caught.exception.code, code)
                    self.assertEqual(caught.exception.envelope["error"]["code"], code)
                    self.assertIn("fleet full", str(caught.exception))

    def test_an_exit_without_an_envelope_or_deck_list_report_is_no_report(self):
        no_code = {"schema_version": 1, "error": {"message": "no code"}}
        for saved, transcript, envelope in (
                ({"schema_version": 1}, "", None),
                ({"mode": "sweep"}, "", None),
                ({"error": "batch_no_capacity"}, "", None),
                (no_code, "", no_code),
                (None, "klt sim: usage: ...", None),
        ):
            with self.subTest(saved=saved, transcript=transcript), tempfile.TemporaryDirectory() as tmp:
                _, tb, pdk, point = self._deck(Path(tmp))

                def exit_without_report(argv, *, stderr, saved=saved, transcript=transcript, **kwargs):
                    if saved is not None:
                        Path(argv[argv.index("--report-out") + 1]).write_text(json.dumps(saved))
                    stderr.write(transcript)
                    return subprocess.CompletedProcess(argv, 1, "", "")

                with mock.patch.object(fleet.subprocess, "run", side_effect=exit_without_report), \
                        self.assertRaises(fleet.FleetError) as caught:
                    fleet.run_grid_fleet(tb, pdk, [point], Path(tmp))
                self.assertEqual(caught.exception.code, "no_report")
                self.assertEqual(caught.exception.envelope, envelope)

    def test_ambiguous_or_incomplete_unit_lists_are_refused_before_grading(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, tb, pdk, point = self._deck(Path(tmp))
            passed = {"id": point.corner_id, "status": "pass"}
            failed = {"id": point.corner_id, "status": "fail"}
            for units, reason in (([failed, passed], "duplicate"), ([passed, failed], "duplicate"),
                                  ([passed, {"id": "extra"}], "unexpected"), ([], "missing"),
                                  ([{}], "id"), (None, "list")):
                response = json.dumps({"mode": "decks", "units": units})
                proc = subprocess.CompletedProcess([], 0, response, "")
                with self.subTest(units=units), mock.patch.object(fleet, "check_provenance", return_value={}), \
                        mock.patch.object(fleet.subprocess, "run", return_value=proc), \
                        self.assertRaisesRegex(fleet.FleetError, reason):
                    fleet.run_grid_fleet(tb, pdk, [point], Path(tmp))

    def test_unit_output_binds_both_streams_to_the_submitted_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp)
            unit = {"id": "tt", "status": "pass", "stdout": "tt/stdout.bin", "stderr": "tt/stderr.bin"}
            (outdir / "tt").mkdir()
            (outdir / "tt/stdout.bin").write_bytes(b"measurement")
            (outdir / "tt/stderr.bin").write_bytes(b"diagnostic")
            self.assertEqual(fleet._unit_output(outdir, unit, {}), ("measurement\ndiagnostic", 2))
            for stream in ("stdout", "stderr"):
                with self.subTest(stream=stream), self.assertRaisesRegex(fleet.FleetError, f"expected {stream}"):
                    fleet._unit_output(outdir, {**unit, stream: f"ff/{stream}.bin"}, {})
            (outdir / "tt/stderr.bin").unlink()
            with self.assertRaisesRegex(fleet.FleetError, "missing collected stderr"):
                fleet._unit_output(outdir, unit, {})
            with self.assertRaisesRegex(fleet.FleetError, "missing collected stderr"):
                fleet._unit_output(outdir, {**unit, "status": "error"},
                                   {"stderr_sha256": hashlib.sha256(b"diagnostic").hexdigest()})

    def test_unit_files_must_resolve_to_their_own_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = Path(tmp)
            (outdir / "tt").mkdir()
            (outdir / "ff").symlink_to(outdir / "tt", target_is_directory=True)
            for name in ("stdout.bin", "stderr.bin", "unit.json"):
                with self.subTest(file=name), self.assertRaisesRegex(fleet.FleetError, "redirected"):
                    fleet._unit_file(outdir, "ff", name)
            (outdir / "tt/stdout.bin").symlink_to("stderr.bin")
            with self.assertRaisesRegex(fleet.FleetError, "redirected stdout"):
                fleet._unit_file(outdir, "tt", "stdout.bin")

    def test_selftest_keeps_both_sets_of_unit_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, tb, pdk, point = self._deck(root)

            def collect(argv, **kwargs):
                request = json.loads(Path(argv[2]).read_text())
                unit_dir = Path(argv[argv.index("-o") + 1]) / point.corner_id
                unit_dir.mkdir(parents=True)
                (unit_dir / "unit.json").write_text(json.dumps(request["decks"][0]))
                (unit_dir.parent / "batch-shards.json").write_text(json.dumps({"grid": unit_dir.parent.name}))
                data = {"mode": "decks", "units": [{"id": point.corner_id, "status": "fail"}]}
                return subprocess.CompletedProcess(argv, 4, json.dumps(data), "")

            for name in ("normal", "sabotaged"):
                with mock.patch.object(fleet, "check_provenance", return_value={}), \
                        mock.patch.object(fleet.subprocess, "run", side_effect=collect):
                    fleet.run_grid_fleet(tb, pdk, [point], root, log_dir=root / name, deck_prefix=f"{name}-")
            for name in ("normal", "sabotaged"):
                path = root / "fleet" / f"{name}-units" / f"{point.corner_id}.json"
                self.assertEqual(json.loads(path.read_text())["deck"], f"{name}-{point.corner_id}.spice")
                saved_map = root / "fleet" / f"{name}-attach" / "batch-shards.json"
                self.assertEqual(json.loads(saved_map.read_text()), {"grid": f"{name}-out"})

    def test_submit_and_collect_from_a_previous_workspace(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                self._check_submit_and_collect(legacy)

    def _check_submit_and_collect(self, legacy: bool):
        with tempfile.TemporaryDirectory() as tmp:
            submitted = Path(tmp) / "first"
            collected = Path(tmp) / "later"
            submitted.mkdir()
            collected.mkdir()
            _, tb, pdk, point = self._deck(submitted)
            _, current_tb, current_pdk, _ = self._deck(collected)
            for root in (submitted, collected):
                shutil.copyfile(root / "tb.json", root / "frozen" / "tb.json")
            submitted_deck_path = submitted / f"{point.corner_id}.spice"

            def compose_at_submission(*args, **kwargs):
                if legacy:
                    kwargs["num_threads"] = 0
                return compose_deck(*args, **kwargs)

            def launch(argv, **kwargs):
                self.assertIn("--submit-only", argv)
                self.assertNotIn("--attach", argv)
                return subprocess.CompletedProcess(argv, 0, json.dumps(
                    {"status": "submitted", "job_id": "klt-sim-original"}), "")

            def attach(argv, **kwargs):
                self.assertEqual(argv[argv.index("--attach") + 1], "klt-sim-original")
                self.assertNotIn("--submit-only", argv)
                self.assertNotIn("--wait-for-capacity", argv)
                uid = point.corner_id
                unit_dir = Path(argv[argv.index("-o") + 1]) / uid
                unit_dir.mkdir(parents=True)
                unit = {"id": uid, "status": "pass", "exit_code": 0, "deck_sha256": digest,
                        "stdout": f"{uid}/stdout.bin", "stderr": f"{uid}/stderr.bin",
                        "stdout_sha256": hashlib.sha256(b"m_a = 2\n").hexdigest(),
                        "stderr_sha256": hashlib.sha256(b"").hexdigest()}
                key = {"deck_sha256": digest, "inputs": {}, "includes": {"frozen/tb.spice": tb.netlist_sha256}}
                (unit_dir / "unit.json").write_text(json.dumps({"key": key, "result": unit}))
                (unit_dir / "stdout.bin").write_bytes(b"m_a = 2\n")
                (unit_dir / "stderr.bin").write_bytes(b"")
                report = {"status": "pass", "mode": "decks", "units": [unit]}
                return subprocess.CompletedProcess(argv, 0, json.dumps(report), "")

            with mock.patch.object(fleet.subprocess, "run", side_effect=launch), \
                    mock.patch.object(fleet, "compose_deck", side_effect=compose_at_submission):
                receipt = fleet.run_grid_fleet(tb, pdk, [point], submitted, submit_only=True)
            submitted_deck = submitted_deck_path.read_bytes()
            digest = hashlib.sha256(submitted_deck).hexdigest()
            self.assertEqual(receipt.job_ids, ["klt-sim-original"])
            self.assertEqual(b"set num_threads=1\n" in submitted_deck, not legacy)
            self.assertFalse((submitted / f"{point.corner_id}.log").exists())
            with mock.patch.object(fleet.subprocess, "run", side_effect=attach), \
                    mock.patch.object(fleet, "check_provenance", return_value={}):
                result = fleet.run_grid_fleet(current_tb, current_pdk, [point], collected,
                                              log_dir=collected / "logs", attach_from=submitted)
            self.assertEqual(result.results[0].status, "ok")
            self.assertEqual(result.results[0].measurements, {"a": 2})
            self.assertEqual(result.provenance["unhashed_streams"], 0)
            self.assertEqual((collected / submitted_deck_path.name).read_bytes(), submitted_deck)
            self.assertEqual(result.results[0].deck_path.read_bytes(), submitted_deck)
            self.assertTrue((collected / "fleet" / "units" / f"{point.corner_id}.json").is_file())

            for stream, changed, source in (("stdout", b"m_a = -1\n", "report"),
                                            ("stderr", b"changed\r\n", "report"),
                                            ("stdout", b"m_a = -1\n", "completion")):
                def changed_stream(argv, *, stream=stream, changed=changed, source=source, **kwargs):
                    proc = attach(argv, **kwargs)
                    unit_dir = Path(argv[argv.index("-o") + 1]) / point.corner_id
                    (unit_dir / f"{stream}.bin").write_bytes(changed)
                    field = f"{stream}_sha256"
                    if source == "completion":
                        response = json.loads(proc.stdout)
                        del response["units"][0][field]
                        proc.stdout = json.dumps(response)
                    else:
                        record_path = unit_dir / "unit.json"
                        completion = json.loads(record_path.read_text())
                        del completion["result"][field]
                        record_path.write_text(json.dumps(completion))
                    return proc

                outdir = collected / "fleet" / "out"
                shutil.rmtree(outdir, ignore_errors=True)
                with self.subTest(stream=stream, source=source):
                    with mock.patch.object(fleet.subprocess, "run", side_effect=changed_stream), \
                            mock.patch.object(fleet, "check_provenance", return_value={}), \
                            self.assertRaisesRegex(fleet.FleetError, f"{stream}.*sha256") as caught:
                        fleet.run_grid_fleet(current_tb, current_pdk, [point], collected, attach_from=submitted)
                    self.assertEqual(caught.exception.code, "provenance")

            other_deck = compose_deck(tb, pdk, point, num_threads=1 if legacy else 0)
            submitted_deck_path.write_bytes(fleet.portable_deck(
                other_deck, tb, pdk, "frozen/tb.spice", len(point.corner.sections)).encode("utf-8"))
            shutil.rmtree(outdir, ignore_errors=True)
            with mock.patch.object(fleet.subprocess, "run", side_effect=attach), \
                    mock.patch.object(fleet, "check_provenance", return_value={}), \
                    self.assertRaisesRegex(fleet.FleetError, "the worker ran deck sha256"):
                fleet.run_grid_fleet(current_tb, current_pdk, [point], collected, attach_from=submitted)

            submitted_deck_path.write_bytes(submitted_deck + b"* changed\n")
            with mock.patch.object(fleet.subprocess, "run") as klt, \
                    self.assertRaisesRegex(fleet.FleetError, "differs from the composed deck"):
                fleet.run_grid_fleet(current_tb, current_pdk, [point], collected, attach_from=submitted)
            klt.assert_not_called()
            submitted_deck_path.write_bytes(submitted_deck)

            (submitted / "frozen" / "tb.json").write_text("{}")
            with mock.patch.object(fleet.subprocess, "run") as klt, \
                    self.assertRaisesRegex(fleet.FleetError, "frozen tb.json differs"):
                fleet.run_grid_fleet(current_tb, current_pdk, [point], collected, attach_from=submitted)
            klt.assert_not_called()

    def test_attach_verifies_the_fragment_used_by_the_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "point").mkdir()
            (out / "point/unit.json").write_text(json.dumps({
                "key": {"includes": {"frozen/tb.spice": "previous"}, "deck_sha256": "same", "inputs": {}},
                "result": {"id": "point"},
            }))
            with self.assertRaisesRegex(fleet.FleetError, "included fragment differs"):
                fleet._verify_attached_unit(out, "point", "same", "frozen/tb.spice", "current")

    def test_attach_copies_the_original_shard_map_including_for_selftests(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "submitted", Path(tmp) / "new"
            for root in (src, dst):
                root.mkdir()
                _, tb, _, _ = self._deck(root)
                shutil.copyfile(root / "tb.json", root / "frozen" / "tb.json")
                (root / "fleet").mkdir()
            for prefix in ("", "normal-", "sabotaged-"):
                name = f"{prefix}fleet-request.json"
                for root in (src, dst):
                    (root / name).write_text("{}")
                original = src / "fleet" / f"{prefix}out" / "batch-shards.json"
                original.parent.mkdir()
                original.write_text(json.dumps({"label": prefix}))
                target = Path(fleet._attach_target(src, dst, dst / name, tb, prefix))
                self.assertEqual(target.read_bytes(), original.read_bytes())
                target.write_text("collected")
                self.assertEqual(json.loads(original.read_text()), {"label": prefix})
            (src / name).write_text('{"decks": []}')
            with self.assertRaisesRegex(fleet.FleetError, "differs; repeat"):
                fleet._attach_target(src, dst, dst / name, tb, prefix)

    def test_submit_only_writes_no_record_or_selftest_verdict(self):
        for command in ("run", "selftest"):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                exp = Path(tmp) / "bench"
                shutil.copytree(SIM / "smoke-5v" / "testbench", exp / "testbench")
                with mock.patch.object(cli, "_resolve_pdk", return_value=object()), \
                        mock.patch.object(cli, "_toolchain_preflight", return_value=("", {})), \
                        mock.patch.object(cli, "run_grid_fleet", return_value=fleet.FleetSubmission(
                            ["test-job"], Path("receipt"), Path("request"))) as submit, \
                        redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                    rc = cli.main([command, str(exp), "--backend", "batch", "--submit-only"])
                self.assertEqual(rc, 0)
                prefixes = {call.kwargs["deck_prefix"] for call in submit.call_args_list}
                self.assertEqual(prefixes, {"normal-", "sabotaged-"} if command == "selftest" else {""})
                self.assertTrue(all(call.kwargs["submit_only"] for call in submit.call_args_list))
                self.assertFalse((exp / "records").exists())
                self.assertFalse((exp / "corners").exists())
                self.assertFalse(list(exp.rglob("selftest-result.md")))

    def test_recorded_fleet_failure_retains_marker_and_exit_code(self):
        for code, expected_rc in (("batch_no_capacity", 4), ("provenance", 1),
                                  ("toolchain_drift", 3)):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                exp = Path(tmp) / "bench"
                shutil.copytree(SIM / "smoke-5v" / "testbench", exp / "testbench")
                with mock.patch.object(cli, "_resolve_pdk", return_value=object()), \
                        mock.patch.object(cli, "_toolchain_preflight", return_value=("", {})), \
                        mock.patch.object(cli, "run_grid_fleet",
                                          side_effect=fleet.FleetError(code, "test")), \
                        redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                    rc = cli.main(["run", str(exp), "--backend", "batch"])
                self.assertEqual(rc, expected_rc)
                marker, = exp.glob("corners/*/INCOMPLETE")
                self.assertIn(code, marker.read_text())
                self.assertFalse(list(exp.glob("records/*.md")))

    def _run_refused(self, command: str, klt, tmp: Path, *options: str):
        """``cli.main`` on the smoke bench with ``klt`` answering only ``klt sim``:
        git and every other subprocess run for real."""
        exp = tmp.resolve() / "bench"  # the messages name resolved paths
        shutil.copytree(SIM / "smoke-5v" / "testbench", exp / "testbench")
        real_run = subprocess.run

        self.klt_calls = []

        def run(argv, *args, **kwargs):
            if argv[0] == fleet.KLT:
                self.klt_calls.append(list(argv))
                return klt(argv, **kwargs)
            return real_run(argv, *args, **kwargs)

        output = io.StringIO()
        with mock.patch.object(cli, "_resolve_pdk", return_value=self._pdk(exp)), \
                mock.patch.object(cli, "_toolchain_preflight", return_value=("", {})), \
                mock.patch.object(fleet.subprocess, "run", side_effect=run), \
                mock.patch.object(cli, "run_grid") as local_grid, \
                redirect_stderr(output), redirect_stdout(output):
            rc = cli.main([command, str(exp), "--backend", "batch", *options])
        local_grid.assert_not_called()  # a batch command never falls back
        return rc, output.getvalue(), exp

    def test_a_refused_launch_exits_transient_however_klt_saved_its_envelope(self):
        """klt writes a terminal error to --report-out as well as stderr: a
        capacity refusal in either is the transient exit, for run and selftest."""
        for command in ("run", "selftest"):
            for code in REFUSAL_CODES:
                for where in ("report", "transcript", "both"):
                    with self.subTest(command=command, code=code, where=where), \
                            tempfile.TemporaryDirectory() as tmp:
                        rc, printed, exp = self._run_refused(
                            command, _refusing_klt(code, where), Path(tmp))
                        self.assertEqual(rc, 4)
                        self.assertIn("Transient", printed)
                        self.assertIn(code, printed)
                        self.assertFalse(list(exp.glob("records/*.md")))
                        self.assertFalse(list(exp.rglob("selftest-result.md")))
                        if command == "run":
                            marker, = exp.glob("corners/*/INCOMPLETE")
                            self.assertIn(code, marker.read_text())

    def _assert_partial(self, rc: int, printed: str, exp: Path, refusal: str, launched: str,
                        request: Path):
        """Exit 1 for a refusal beside a confirmed launch: the live job, its
        record and the command that checks it, and no advice to submit again."""
        self.assertEqual(rc, 1, printed)
        self.assertIn(f"({fleet.PARTIAL_LAUNCH_CODE})", printed)
        self.assertIn(f"Refused for fleet capacity ({refusal})", printed)
        self.assertIn("no result was recorded", printed)
        self.assertIn(f"launched: {launched}", printed)
        self.assertTrue(request.is_file(), request)
        self.assertIn(f"`klt sim {request} --job-status <job>`", printed)
        self.assertIn(f"`klt sim {request} --cancel <job>`", printed)
        for advice in ("Transient", "resubmit", "--capacity-wait"):
            self.assertNotIn(advice, printed)
        for evidence in ("records", "corners"):
            self.assertFalse((exp / evidence).exists(), evidence)
        self.assertFalse(list(exp.rglob("selftest-result.md")))

    @staticmethod
    def _deck_slices(argv, count):
        """KLT distributes the request's decks across balanced, contiguous slices."""
        ids = [deck["id"] for deck in json.loads(Path(argv[2]).read_text())["decks"]]
        size, extra = divmod(len(ids), count)
        boundaries = [i * size + min(i, extra) for i in range(count + 1)]
        return [ids[start:end] for start, end in zip(boundaries, boundaries[1:])]

    @staticmethod
    def _mapped_klt(code: str, **states: str):
        """A split ``klt sim`` that exits refused with ``code`` after leaving
        each named job in the given state of its shard map under ``-o``."""
        def klt(argv, **kwargs):
            document = {"hosts": len(states), "deck_slices": FleetDeck._deck_slices(argv, len(states)),
                        "shards": [{"index": i, "job_id": job.replace("_", "-"), "state": state}
                                   for i, (job, state) in enumerate(states.items())]}
            unfinished = "\n".join(f"shard {s['index']} (job {s['job_id']}): {s['state']}"
                                   for s in document["shards"] if s["state"] != "launched")
            return FleetDeck._klt_leaving(code, json.dumps(document), unfinished)(argv, **kwargs)
        return klt

    @staticmethod
    def _klt_leaving(code: str, shard_map: str | None,
                     unfinished: str = "shard 1 (job held-99): submitted (fleet full)"):
        """The same with the text of the shard map, which need not be valid."""
        def klt(argv, **kwargs):
            outdir = Path(argv[argv.index("-o") + 1])
            outdir.mkdir(parents=True, exist_ok=True)
            path = outdir / "batch-shards.json"
            if shard_map is not None:
                path.write_text(shard_map)
            message = "batch backend failed: fleet full"
            if "--submit-only" in argv:
                message = f"--submit-only: {unfinished}\nShard map '{path}' retained. {SPLIT_RETRY}"
            return _refusing_klt(code, "transcript", message)(argv, **kwargs)
        return klt

    @staticmethod
    def _by_grid(**grids):
        """A selftest's ``klt sim``, which answers each grid its own way."""
        def klt(argv, **kwargs):
            return grids[Path(argv[2]).name.split("-")[0]](argv, **kwargs)
        return klt

    def test_a_refused_shard_beside_a_launched_one_is_a_partial_launch(self):
        """klt marks a confirmed shard ``launched`` and returns a refused one to
        ``submitted``: the first is live, so the command is not to be repeated."""
        for code in REFUSAL_CODES:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused(
                    "run", self._mapped_klt(code, live_42="launched", held_43="submitted"),
                    Path(tmp), "--submit-only", "--max-units-per-job", "23")
                shard_map, = exp.rglob("batch-shards.json")
                workspace = shard_map.parent.parent.parent
                self._assert_partial(
                    rc, printed, exp, code,
                    f"shard 0 (job live-42), recorded in {shard_map}",
                    workspace / "fleet-request.json")
                self.assertIn("not started: shard 1 (job held-43)", printed)
                self.assertEqual(printed.count("held-43"), 1)  # never among the launched
                self.assertEqual(
                    [row["state"] for row in json.loads(shard_map.read_text())["shards"]],
                    ["launched", "submitted"])
                # The one command that starts only the rest is klt's own, on this map.
                submitted, = self.klt_calls
                self.assertIn(f"`{shlex.join(submitted)}`", printed)
                self.assertEqual(submitted[submitted.index("-o") + 1], str(shard_map.parent))

    def test_a_refused_selftest_grid_beside_a_submitted_one_is_a_partial_launch(self):
        """The selftest's grids launch independently: whichever one is refused,
        the other's job is live and named with its own receipt and request."""
        for code in REFUSAL_CODES:
            for live in ("normal", "sabotaged"):
                with self.subTest(code=code, live=live), tempfile.TemporaryDirectory() as tmp:
                    def launch(argv, live=live, code=code, **kwargs):
                        if Path(argv[2]).name.startswith(live):
                            return subprocess.CompletedProcess(argv, 0, json.dumps(
                                {"status": "submitted", "job_id": "live-42"}), "")
                        return _refusing_klt(code, "transcript")(argv, **kwargs)

                    rc, printed, exp = self._run_refused(
                        "selftest", launch, Path(tmp), "--submit-only")
                    receipt, = exp.rglob(f"{live}-submission.json")
                    self._assert_partial(
                        rc, printed, exp, code,
                        f"{live} grid (job live-42), recorded in {receipt}",
                        receipt.parent.parent / f"{live}-fleet-request.json")
                    self.assertEqual(json.loads(receipt.read_text())["job_id"], "live-42")
                    self.assertIn(f"submitted {live} jobs: live-42 (receipt {receipt})", printed)
                    self.assertEqual(len(self.klt_calls), 2)  # one launch per grid, none repeated

    def test_a_refusal_that_launched_nothing_stays_transient_under_submit_only(self):
        """The controls: every launch refused, so a full retry pays for nothing twice."""
        for code in REFUSAL_CODES:
            for command, klt, options in (
                    ("run", _refusing_klt(code, "transcript"), ("--max-units-per-job", "45")),
                    ("run", self._mapped_klt(code, held_42="submitted", held_43="submitted"),
                     ("--max-units-per-job", "23")),
                    ("selftest", _refusing_klt(code, "transcript"), ())):
                with self.subTest(code=code, command=command), tempfile.TemporaryDirectory() as tmp:
                    rc, printed, exp = self._run_refused(
                        command, klt, Path(tmp), "--submit-only", *options)
                    self.assertEqual(rc, 4, printed)
                    self.assertIn("Transient", printed)
                    self.assertIn(code, printed)
                    self.assertNotIn("partial_launch", printed)
                    self.assertNotIn("launched", printed)
                    self.assertNotIn("Re-run the same", printed)
                    self.assertFalse((exp / "records").exists())
                    self.assertFalse(list(exp.rglob("selftest-result.md")))

    def test_an_unconfirmed_launch_outranks_a_partial_one_and_names_both(self):
        for code in REFUSAL_CODES:
            with self.subTest(code=code, kind="shard"), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused(
                    "run", self._mapped_klt(code, live_42="launched", pending_42="launching",
                                            held_43="submitted"),
                    Path(tmp), "--submit-only", "--max-units-per-job", "15")
                self._assert_unconfirmed(rc, printed, exp)
                self.assertIn("unconfirmed: shard 1 (job pending-42); launched: shard 0 "
                              "(job live-42); not started: shard 2 (job held-43)", printed)
                self.assertNotIn(fleet.PARTIAL_LAUNCH_CODE, printed)
        for live in ("normal", "sabotaged"):
            with self.subTest(live=live, kind="grid"), tempfile.TemporaryDirectory() as tmp:
                def launch(argv, live=live, **kwargs):
                    if Path(argv[2]).name.startswith(live):
                        return subprocess.CompletedProcess(argv, 0, json.dumps(
                            {"status": "submitted", "job_id": "live-42"}), "")
                    return _refusing_klt(UNKNOWN_CODE, "transcript", UNKNOWN_MESSAGE)(argv, **kwargs)

                rc, printed, exp = self._run_refused("selftest", launch, Path(tmp), "--submit-only")
                self._assert_unconfirmed(rc, printed, exp)
                self.assertIn(f"Also launched by this command: {live} grid (job live-42)", printed)

    def test_klts_own_unconfirmed_code_does_not_hide_a_launched_shard(self):
        """klt gives a split submission with an unconfirmed launch that code, and
        its message leaves out the shards that did launch: the map has them."""
        for options in (("--submit-only",), ()):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused(
                    "run", self._mapped_klt(UNKNOWN_CODE, live_42="launched", held_43="submitted",
                                            pending_44="launching"),
                    Path(tmp), *options, "--max-units-per-job", "15")
                self.assertEqual(rc, 1, printed)
                self.assertIn(f"({UNKNOWN_CODE})", printed)
                self.assertIn("unconfirmed: shard 2 (job pending-44); launched: shard 0 "
                              "(job live-42); not started: shard 1 (job held-43)", printed)
                self.assertIn("Check each unconfirmed or launched job", printed)
                for advice in ("Transient", "resubmit", "Re-run the same", "To complete this submission"):
                    self.assertNotIn(advice, printed)
                if not options:
                    marker, = exp.glob("corners/*/INCOMPLETE")
                    self.assertIn("live-42", marker.read_text())

    def test_a_shard_map_that_does_not_account_for_every_shard_is_not_transient(self):
        """One bad row must not hide the jobs the others name, and a map that is
        there but unreadable is not the absent map of an unsplit refusal."""
        bad = {"index": 1, "state": "submitted"}
        for name, shard_map, known in (
                ("launching", {"shards": [
                    {"index": 0, "state": "launching", "job_id": "pending-42"}, bad]},
                 "unconfirmed: shard 0 (job pending-42)"),
                ("launched", {"shards": [
                    {"index": 0, "state": "launched", "job_id": "live-42"}, bad]},
                 "launched: shard 0 (job live-42)"),
                ("bad row first", {"shards": [
                    None, {"index": 1, "state": "launched", "job_id": "live-42"}]},
                 "launched: shard 1 (job live-42)"),
                ("unknown state", {"shards": [
                    {"index": 0, "state": "queued", "job_id": "odd-42"}]},
                 "shard 0 (job odd-42, state 'queued')"),
                ("no shards", {"shards": []}, "cannot be read"),
                ("not a map", [], "cannot be read"),
                ("truncated", '{"shards": [{"index": 0, "state": "launched", "job', "cannot be read")):
            text = shard_map if isinstance(shard_map, str) else json.dumps(shard_map)
            for code in (*REFUSAL_CODES, UNKNOWN_CODE):
                for options in (("--submit-only",), ()):
                    with self.subTest(map=name, code=code, options=options), \
                            tempfile.TemporaryDirectory() as tmp:
                        rc, printed, exp = self._run_refused(
                            "run", self._klt_leaving(code, text), Path(tmp), *options,
                            "--max-units-per-job", "23")
                        self.assertEqual(rc, 1, printed)
                        self.assertIn(f"({UNKNOWN_CODE})", printed)
                        self.assertIn(known, printed)
                        path, = exp.rglob("batch-shards.json")
                        self.assertIn(f"not established by the shard map {path}", printed)
                        for advice in ("Transient", "resubmit", "--capacity-wait",
                                       "To complete this submission"):
                            self.assertNotIn(advice, printed)
                        self.assertFalse(list(exp.glob("records/*.md")))

    def test_a_refusal_needs_every_planned_shard_and_a_distinct_job_per_shard(self):
        """Even well-formed rows can hide a launch if a shard went missing."""
        first = {"index": 0, "job_id": "held-42", "state": "submitted"}
        second = {"index": 1, "job_id": "held-43", "state": "submitted"}
        cases = {
            "missing map": None,
            "missing row": {"shards": [second]},
            "duplicate index": {"shards": [dict(first, index=1), second]},
            "duplicate job": {"shards": [dict(first, job_id="held-43"), second]},
            "boolean index": {"shards": [dict(first, index=False), second]},
            "missing index": {"shards": [{"job_id": "held-42", "state": "submitted"}, second]},
            "wrong hosts": {"hosts": 1},
            "missing slice": {"deck_slices": [["a"]]},
            "wrong decks": {"deck_slices": [["a"], ["b"]]},
            "short plan": {"hosts": 1, "shards": [dict(second, index=0)]},
            "failed in detached map": {"shards": [
                dict(first, state="failed", runner_version_refusal="held"), second]},
        }
        for code in REFUSAL_CODES:
            for damage, changes in cases.items():
                with self.subTest(code=code, damage=damage), tempfile.TemporaryDirectory() as tmp:
                    count = 1 if damage == "short plan" else 2

                    def refuse(argv, changes=changes, code=code, count=count, **kwargs):
                        if changes is None:
                            return _refusing_klt(code, "transcript")(argv, **kwargs)
                        doc = {"hosts": 2, "deck_slices": self._deck_slices(argv, count),
                               "shards": [first, second], **changes}
                        return self._klt_leaving(code, json.dumps(doc))(argv, **kwargs)

                    rc, printed, exp = self._run_refused(
                        "run", refuse, Path(tmp), "--submit-only", "--max-units-per-job", "23")
                    self.assertEqual(rc, 1, printed)
                    self.assertIn(f"({UNKNOWN_CODE})", printed)
                    self.assertIn(code, printed)
                    self.assertIn("batch-shards.json", printed)
                    if changes is not None:
                        self.assertIn("held-43", printed)
                    for advice in ("Transient", "resubmit", "Re-run the same", "--collect-partial",
                                   "To complete this submission"):
                        self.assertNotIn(advice, printed)
                    self.assertEqual(len(self.klt_calls), 1)
                    self.assertFalse((exp / "records").exists())

    def test_klt_can_report_a_split_without_an_explicit_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, _ = self._run_refused(
                "run", self._klt_leaving("batch_no_capacity", None), Path(tmp), "--submit-only")
            self.assertEqual(rc, 1, printed)
            self.assertIn(UNKNOWN_CODE, printed)
            self.assertIn("shard 1 (job held-99)", printed)
            self.assertNotIn("Transient", printed)
            self.assertNotIn("Re-run the same", printed)

    def test_a_blocking_report_with_a_refused_shard_needs_a_readable_map(self):
        split = self._split_klt("batch_no_capacity", None)

        def truncate(argv, **kwargs):
            done = split(argv, **kwargs)
            (Path(argv[argv.index("-o") + 1]) / "batch-shards.json").write_text('{"shards": [')
            return done

        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, _ = self._run_refused("run", truncate, Path(tmp))
            self.assertEqual(rc, 1, printed)
            self.assertIn("refused: shard 0 (job job-0); ran: shard 1 (job job-1)", printed)
            self.assertIn("not established by the shard map", printed)
            self.assertNotIn("Transient", printed)

    def test_a_blocking_shard_held_back_by_a_runner_mismatch_is_not_unconfirmed(self):
        split = self._split_klt("batch_no_capacity", "batch_job_failed", "batch_runner_version_mismatch")

        def held_back(argv, **kwargs):
            done = split(argv, **kwargs)
            path = Path(argv[argv.index("-o") + 1]) / "batch-shards.json"
            doc = json.loads(path.read_text())
            doc["shards"][1]["state"] = "collected"
            doc["shards"][2].update(state="failed", runner_version_refusal="runner version mismatch")
            path.write_text(json.dumps(doc))
            return done

        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, _ = self._run_refused(
                "run", held_back, Path(tmp), "--max-units-per-job", "15")
            self.assertEqual(rc, 4, printed)
            self.assertIn("batch_no_capacity", printed)
            self.assertIn("Transient", printed)
            self.assertIn("failed: shard 1 (job job-1), shard 2 (job job-2)", printed)
            self.assertNotIn(UNKNOWN_CODE, printed)

    def test_another_failure_of_a_split_submission_names_its_live_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, _ = self._run_refused(
                "run", self._mapped_klt("batch_launch_credentials", live_42="launched",
                                        held_43="submitted"),
                Path(tmp), "--submit-only", "--max-units-per-job", "23")
            self.assertEqual(rc, 1, printed)
            self.assertIn("(batch_launch_credentials)", printed)
            self.assertIn("jobs of this grid: shard 0 (job live-42), recorded in", printed)

    def test_a_split_selftest_is_completed_only_as_a_whole(self):
        """--attach-from starts no job, so finishing one grid is no use while the
        other is not launched: both outcomes are named, and the workspace is
        offered for collection only after klt's own submission of each."""
        for code in REFUSAL_CODES:
            partial = self._mapped_klt(code, live_42="launched", held_43="submitted")
            refused = self._mapped_klt(code, held_44="submitted", held_45="submitted")
            other = self._mapped_klt(code, live_46="launched", held_47="submitted")
            unmapped = _refusing_klt(code, "transcript")

            def submitted(argv, **kwargs):
                return subprocess.CompletedProcess(argv, 0, json.dumps(
                    {"status": "submitted", "job_id": "live-48"}), "")

            for name, first, second, named, completed in (
                    ("partial and refused", partial, refused, ("live-42", "held-43"), 2),
                    ("partial twice", partial, other, ("live-42", "live-46", "held-47"), 2),
                    ("partial and submitted", partial, submitted, ("live-42", "live-48"), 1),
                    ("refused and submitted", refused, submitted, ("live-48",), 1),
                    ("partial and no map", partial, unmapped, ("live-42", "held-43"), 0)):
                for order in (("normal", "sabotaged"), ("sabotaged", "normal")):
                    with self.subTest(code=code, name=name, order=order), \
                            tempfile.TemporaryDirectory() as tmp:
                        rc, printed, exp = self._run_refused(
                            "selftest", self._by_grid(**dict(zip(order, (first, second)))),
                            Path(tmp), "--submit-only", "--max-units-per-job", "23")
                        self.assertEqual(rc, 1, printed)
                        self.assertIn(f"({fleet.PARTIAL_LAUNCH_CODE})", printed)
                        for job in named:
                            self.assertIn(job, printed)
                        for advice in ("Transient", "resubmit", "--capacity-wait"):
                            self.assertNotIn(advice, printed)
                        if second is refused:
                            self.assertIn(f"the {order[1]} grid of this command was refused for "
                                          f"fleet capacity ({code})", printed)
                        if second is unmapped:
                            self.assertIn(UNKNOWN_CODE, printed)
                            self.assertIn(f"{order[1]}-out/batch-shards.json", printed)
                        # One klt command per grid not launched, or no such advice.
                        commands = [argv for argv in self.klt_calls
                                    if f"`{shlex.join(argv)}`" in printed]
                        self.assertEqual(len(commands), completed)
                        self.assertEqual(printed.count("To complete this submission"),
                                         int(completed > 0))
                        _, _, advice = printed.partition("To complete this submission")
                        self.assertEqual("collect this workspace" in printed, completed > 0)
                        self.assertEqual("collect this workspace" in advice, completed > 0)
                        self.assertEqual("Once both have succeeded" in advice, completed == 2)
                        self.assertEqual(len(self.klt_calls), 2)
                        self.assertFalse(list(exp.rglob("selftest-result.md")))

    def test_a_split_selftest_keeps_klts_retry_advice_in_the_transcripts(self):
        for code in REFUSAL_CODES:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused(
                    "selftest", self._by_grid(
                        normal=self._mapped_klt(code, live_42="launched", held_43="submitted"),
                        sabotaged=self._klt_leaving(code, '{"shards": [')),
                    Path(tmp), "--submit-only", "--max-units-per-job", "23")
                self.assertEqual(rc, 1, printed)
                for detail in (code, UNKNOWN_CODE, "live-42", "held-43", "held-99",
                               "sabotaged-out/batch-shards.json"):
                    self.assertIn(detail, printed)
                for advice in ("Transient", "Re-run the same", "--collect-partial", "To complete this submission"):
                    self.assertNotIn(advice, printed)
                logs = list(exp.rglob("*-klt-stderr.txt"))
                self.assertEqual(len(logs), 2)
                for log in logs:
                    self.assertIn(SPLIT_RETRY, log.read_text())

    def test_an_unconfirmed_grid_does_not_hide_a_refused_one(self):
        for code in REFUSAL_CODES:
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused("selftest", self._by_grid(
                    normal=_refusing_klt(code, "transcript"),
                    sabotaged=_refusing_klt(UNKNOWN_CODE, "transcript", UNKNOWN_MESSAGE)),
                    Path(tmp), "--submit-only")
                self._assert_unconfirmed(rc, printed, exp)
                self.assertIn("the normal grid of this command was refused for fleet capacity "
                              f"({code}). This workspace cannot be collected", printed)

    def test_a_blocking_refusal_beside_a_launched_shard_marks_its_bundle(self):
        """Without --submit-only the map records a blocking run: the live job is
        named in the reserved bundle, and klt's detached submission is not offered."""
        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, exp = self._run_refused(
                "run", self._mapped_klt("batch_no_capacity", live_42="launched", held_43="submitted"),
                Path(tmp), "--max-units-per-job", "23")
            self.assertEqual(rc, 1, printed)
            self.assertIn("launched: shard 0 (job live-42)", printed)
            self.assertNotIn("Transient", printed)
            self.assertNotIn("--submit-only", printed)
            marker, = exp.glob("corners/*/INCOMPLETE")
            self.assertIn("live-42", marker.read_text())
            self.assertFalse(list(exp.glob("records/*.md")))

    def _assert_unconfirmed(self, rc: int, printed: str, exp: Path):
        """Exit 1 naming the job to check, with no advice to submit again."""
        self.assertEqual(rc, 1, printed)
        self.assertIn(UNKNOWN_CODE, printed)
        self.assertIn("pending-42", printed)
        self.assertIn("--job-status", printed)
        self.assertNotIn("Transient", printed)
        self.assertNotIn("resubmit", printed)
        self.assertFalse(list(exp.glob("records/*.md")))
        self.assertFalse(list(exp.rglob("selftest-result.md")))

    def test_an_unconfirmed_grid_outranks_its_refused_peer_in_either_order(self):
        """The selftest's two grids launch independently; the exit code and the
        message must not be those of whichever grid is read first."""
        for refusal in REFUSAL_CODES:
            for unknown_grid in ("normal", "sabotaged"):
                for options in ((), ("--submit-only",)):
                    with self.subTest(refusal=refusal, unknown=unknown_grid, options=options), \
                            tempfile.TemporaryDirectory() as tmp:
                        def launch(argv, unknown_grid=unknown_grid, refusal=refusal, **kwargs):
                            unknown = Path(argv[2]).name.startswith(unknown_grid)
                            # --submit-only has no --report-out to save it to.
                            return _refusing_klt(
                                UNKNOWN_CODE if unknown else refusal, "transcript",
                                UNKNOWN_MESSAGE if unknown else "fleet full")(argv, **kwargs)

                        self._assert_unconfirmed(
                            *self._run_refused("selftest", launch, Path(tmp), *options))

    def test_a_refusal_beside_another_failure_is_not_transient(self):
        for codes, expected in (
                (("batch_no_capacity", "batch_launch_credentials"), 1),
                (("batch_launch_credentials", "batch_no_capacity"), 1),
                (("toolchain_drift", "batch_no_capacity"), 3),
                (("toolchain_drift", UNKNOWN_CODE), 1),
                (("batch_no_capacity", "batch_concurrency_cap"), 4)):
            with self.subTest(codes=codes), redirect_stderr(io.StringIO()) as printed:
                rc = cli._fleet_failure(*(fleet.FleetError(code, "test") for code in codes))
                self.assertEqual(rc, expected)
                self.assertEqual("Transient" in printed.getvalue(), expected == 4)

    def test_a_failure_beside_a_launched_grid_is_never_transient(self):
        peer = fleet.launched_jobs(["normal grid (job live-42)"], Path("request"), Path("receipt"))
        for code, expected in (("batch_no_capacity", 1), ("batch_concurrency_cap", 1),
                               (UNKNOWN_CODE, 1), ("batch_launch_credentials", 1),
                               ("toolchain_drift", 3)):
            with self.subTest(code=code), redirect_stderr(io.StringIO()) as printed:
                rc = cli._fleet_failure(fleet.FleetError(code, "test"), launched=peer)
                self.assertEqual(rc, expected)
                self.assertIn(code, printed.getvalue())
                self.assertIn("normal grid (job live-42), recorded in receipt", printed.getvalue())
                self.assertNotIn("Transient", printed.getvalue())

    def _split_klt(self, *outcomes, launching=()):
        """A ``klt sim`` split into one job per outcome: an error code the job's
        launch failed with, or None for a job whose units all passed.
        ``launching`` names the jobs klt's shard map leaves in that state."""
        def split(argv, **kwargs):
            slices = self._deck_slices(argv, len(outcomes))
            units, shards = [], []
            for index, code in enumerate(outcomes):
                mine = slices[index]
                job = "pending-42" if code == UNKNOWN_CODE else f"job-{index}"
                message = UNKNOWN_MESSAGE if code == UNKNOWN_CODE else f"{code} on {job}"
                units += [{"id": unit, "status": "error" if code else "pass",
                           "diagnostics": [{"code": code, "message": message}] if code else []}
                          for unit in mine]
                shards.append({"index": index, "job_id": job, "unit_ids": mine,
                               "state": "failed" if code else "collected"})
            outdir = Path(argv[argv.index("-o") + 1])
            outdir.mkdir(parents=True, exist_ok=True)
            document = {"hosts": len(shards), "deck_slices": slices, "blocking_run": True,
                        "shards": [{"index": s["index"], "job_id": s["job_id"],
                                    "state": "launching" if s["job_id"] in launching else "submitted"}
                                   for s in shards]}
            (outdir / "batch-shards.json").write_text(json.dumps(document))
            report = {"mode": "decks", "status": "error", "units": units,
                      "environment": {"remote": {"shards": shards}}}
            return subprocess.CompletedProcess(argv, 4, json.dumps(report), "")
        return split

    def test_an_unconfirmed_shard_outranks_a_refused_one_in_either_order(self):
        for refusal in REFUSAL_CODES:
            for outcomes, unconfirmed, refused, ran in (
                    ((refusal, UNKNOWN_CODE, None), 1, 0, 2),
                    ((UNKNOWN_CODE, refusal, None), 0, 1, 2)):
                with self.subTest(outcomes=outcomes), tempfile.TemporaryDirectory() as tmp:
                    rc, printed, exp = self._run_refused(
                        "run", self._split_klt(*outcomes), Path(tmp), "--max-units-per-job", "15")
                    self._assert_unconfirmed(rc, printed, exp)
                    self.assertIn(f"unconfirmed: shard {unconfirmed} (job pending-42); "
                                  f"refused: shard {refused} (job job-{refused}); "
                                  f"ran: shard {ran} (job job-{ran}).", printed)
                    self.assertIn("Job pending-42 may still start", printed)
                    marker, = exp.glob("corners/*/INCOMPLETE")
                    self.assertIn("pending-42", marker.read_text())

    def test_an_unconfirmed_shard_alone_names_its_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, exp = self._run_refused(
                "run", self._split_klt(None, UNKNOWN_CODE), Path(tmp))
            self._assert_unconfirmed(rc, printed, exp)

    def test_only_a_collected_shard_is_reported_as_having_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, printed, exp = self._run_refused("run", self._split_klt(
                "batch_no_capacity", None, "batch_launch_credentials"), Path(tmp))
            self.assertEqual(rc, 4)
            self.assertIn("refused: shard 0 (job job-0); ran: shard 1 (job job-1); "
                          "failed: shard 2 (job job-2). A full retry pays for every job that "
                          "ran again", printed)
            self.assertFalse(list(exp.glob("records/*.md")))

    def test_a_job_the_shard_map_leaves_launching_is_unconfirmed(self):
        """klt leaves a shard ``launching`` when its paid launch failed without
        a known outcome, whatever code that failure or the submission carries."""
        split = self._split_klt("batch_no_capacity", "batch_launch_credentials", launching=("job-1",))

        def submit(argv, **kwargs):
            split(argv, **kwargs)
            return _refusing_klt("batch_no_capacity", "transcript")(argv, **kwargs)

        for klt, options in ((split, ()), (submit, ("--submit-only",))):
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused("run", klt, Path(tmp), *options)
                self.assertEqual(rc, 1, printed)
                self.assertIn(UNKNOWN_CODE, printed)
                self.assertRegex(printed, r"unconfirmed: (shard 1 \()?job job-1")
                self.assertNotIn("Transient", printed)
                self.assertFalse(list(exp.glob("records/*.md")))

    def test_a_saved_envelope_with_any_other_code_still_exits_one(self):
        for where in ("report", "transcript"):
            with self.subTest(where=where), tempfile.TemporaryDirectory() as tmp:
                rc, printed, exp = self._run_refused(
                    "run", _refusing_klt("batch_launch_credentials", where), Path(tmp))
                self.assertEqual(rc, 1)
                self.assertIn("batch_launch_credentials", printed)
                self.assertNotIn("Transient", printed)
                marker, = exp.glob("corners/*/INCOMPLETE")
                self.assertIn("batch_launch_credentials", marker.read_text())
                self.assertFalse(list(exp.glob("records/*.md")))

    def test_the_engine_banner_is_read_from_the_worker(self):
        report = {"environment": {"remote": {"worker_environment": {"simulator": {
            "version_banner": "**\n** ngspice-47 : Circuit level simulation program\n** C\n",
        }}}, "engine_version": "47"}}
        self.assertEqual(fleet._engine_version_line(report),
                         "ngspice-47 : Circuit level simulation program")
        self.assertEqual(fleet._engine_version_line({"environment": {"engine_version": "46", "engine_host": "worker"}},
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
            if kind == "settled":
                return float(iset < 1000)
            if kind == "vflagr":
                return 1.0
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
        self.assertEqual(cells[-1], "22")
        self.assertIn("1k unsettled", cells[-2])
        text = "\n".join(lines)
        self.assertIn("All 22 open intervals at each point are unverified", text)
        self.assertIn("margin 100.0 uA at R_set 100k on `tt_27c_5.00v`", text)

    def test_sense_bias_table_names_the_pulses_missing_a_bound(self):
        gen = _load("tb_sense_bias", "generate")
        hook = _load("tb_sense_bias", "summarize")
        tags = [tag for tag, *_ in gen.instances()]

        def value(name):
            kind, tag = name.rsplit("_", 2)[0], "_".join(name.rsplit("_", 2)[1:])
            if kind == "tq":
                return 0.5 if tag == "p1000_s0" else 1.0
            if kind == "tqn":
                return 0.4 if tag == "p100_s0" else 1.0
            if kind == "vmin":
                if tag == "p10_s0":
                    return 0.0
                if tag == "p10_s1":
                    return 0.0005
                return -0.7 if tag.startswith("p1000") else 3.0
            if kind == "vmaxr":
                return 1.2 if tag == "p1000_s1" else 0.8
            if kind == "vsenser":
                return 0.78
            return 0.0

        results = self._results([f"{k}_{t}" for k in ("tq", "tqn", "vmin", "vmaxr", "vsenser") for t in tags], value)
        tb = testbench.load(SIM / "tb_sense_bias")
        failures = report.evaluate_checks(tb.checks, results, {}, allow_unswept_axes=True)
        lines = hook.summarize({"checks": {"failures": failures}}, results, tb)
        row = next(ln for ln in lines if ln.startswith("| `tt_27c_5.00v`"))
        self.assertIn("| 0.500 | p1000_s0 | 0.400 | p100_s0 | -0.700 | p1000_s0 | 1.200 | p1000_s1 |", row)
        self.assertIn("| p10_s0, p100_s0, p1000_s0, p1000_s1, p1000_s2, p1000_s3 |", row)
        self.assertIn("**Lowest sensing-node voltage on the grid**: -0.700 V", "\n".join(lines))


class SelftestSummary(unittest.TestCase):
    def test_partial_logs_cannot_certify_a_negative_control(self):
        from harness import selftest_summary

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "normal").mkdir()
            (ws / "sabotaged").mkdir()
            for corner in ("tt", "ff"):
                (ws / "normal" / f"{corner}_27c_5.00v.log").write_text("m_a = 1.0\n")
            with self.assertRaisesRegex(ValueError, "no validated selftest result"):
                selftest_summary.summary(ws)


if __name__ == "__main__":
    unittest.main()

"""Row 4 generation, signed budgets and receiver crossings."""

import gzip
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sim.harness import report, runner, testbench
from sim.harness.corners import (
    CORNERS,
    PvtPoint,
    build_grid,
    resolve_corners,
    supply_points,
)
from sim.tb_flag import generate, nominal, release_control, summarize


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


def long_reltol_lines(manifest):
    """The solver commands and the evidence notes that name the tolerance."""
    return ([line for line in manifest["analyses"] if "reltol" in line],
            [note for note in manifest["evidence"]["notes"] if "reltol" in note])


class LongReltol(unittest.TestCase):
    """The 10 nF tolerance is an argument of one manifest (issue #148)."""

    def test_command_and_note_agree_at_both_tolerances(self):
        for reltol in ("1e-4", "1e-3"):
            with self.subTest(reltol=reltol):
                manifest = generate.manifest(long_reltol=reltol)
                commands, notes = long_reltol_lines(manifest)
                self.assertEqual(commands, [f"option reltol={reltol}"] * 2)
                self.assertEqual(notes, [
                    f"The 10 nF transients run at reltol {reltol}; the 10 pF run and the "
                    "operating points keep ngspice's default (issue #118)."])
                lines = generate.analyses(long_reltol=reltol)
                self.assertEqual(manifest["analyses"], generate.bc.declare_constants(lines))
                # As the note says: the pin ramp and the 10 pF run precede the
                # first command, and each 10 nF transient follows its own.
                self.assertEqual(
                    [line for line in lines if line.startswith(("tran ", "option reltol"))],
                    ["tran 100n 445u 0 100n", "tran 10n 2.5e-05 0 10n",
                     f"option reltol={reltol}", "tran 5u 0.02 0 5u",
                     f"option reltol={reltol}", "tran 1u 0.02 0 1u"])

    def test_an_override_changes_one_manifest_and_not_the_default(self):
        committed = json.loads((generate.HERE / "testbench" / "tb.json").read_text())
        files = generate.files()
        loose = generate.manifest(long_reltol="1e-3")
        self.assertEqual(generate.LONG_RELTOL, "1e-4")
        self.assertEqual(generate.manifest(), committed)
        self.assertEqual(generate.manifest(long_reltol=generate.LONG_RELTOL), committed)
        self.assertEqual(generate.files(), files)
        self.assertEqual(long_reltol_lines(committed)[0], ["option reltol=1e-4"] * 2)
        # The two commands and the note differ, and nothing else.
        default_text = json.dumps(committed, indent=2).splitlines()
        loose_text = json.dumps(loose, indent=2).splitlines()
        self.assertEqual(len(loose_text), len(default_text))
        changed = [(a, b) for a, b in zip(default_text, loose_text) if a != b]
        self.assertEqual(len(changed), 3)
        self.assertEqual([a.replace("1e-4", "1e-3") for a, _ in changed], [b for _, b in changed])


class ReleaseControl(unittest.TestCase):
    """Replay the archived control: each case's tolerance reaches only its own manifest."""
    record_id = "20261230-release-control-first-high"

    def test_each_case_passes_its_tolerance_to_its_own_manifest(self):
        archive = json.loads((generate.HERE / "records" / f"{self.record_id}.json").read_text())
        make_manifest = generate.manifest
        calls, runs = [], []

        def manifest(*args, **kwargs):
            # The module default must be untouched while any case is generated.
            calls.append((args, kwargs, generate.LONG_RELTOL))
            return make_manifest(*args, **kwargs)

        def run_case(bench, pdk, point, run_dir, **kwargs):
            frozen = (run_dir / "frozen" / testbench.MANIFEST_NAME).read_bytes()
            runs.append((run_dir.name, bench, frozen))
            case = archive["cases"][run_dir.name]
            return runner.PointResult(point, "ok", measurements=case["measurements"])

        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp).resolve() / "sim" / "tb_flag"
            pdk = SimpleNamespace(version=archive["pdk"], variant=archive["variant"])
            output = StringIO()
            with patch.object(generate, "HERE", experiment):
                for path, content in generate.files().items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content)
                with (
                    patch.object(generate, "manifest", side_effect=manifest),
                    patch.object(release_control, "find_pdk", return_value=pdk),
                    patch.object(runner, "ngspice_version", return_value=archive["engine"]),
                    patch.object(release_control.toolchain, "check", return_value=[]),
                    patch.object(runner, "run_point", side_effect=run_case),
                    redirect_stdout(output),
                    redirect_stderr(StringIO()),
                ):
                    status = release_control.main([])
        evidence = json.loads(output.getvalue())

        expected = {"bench": "1e-4", "timer_clamped": "1e-4", "late_reassert": "1e-4",
                    "default_reltol": "1e-3"}
        self.assertEqual([name for name, _, _ in runs], list(expected))
        # The first call is the check that the committed bench is current.
        self.assertEqual(calls[0], ((), {}, "1e-4"))
        self.assertEqual(calls[1:], [((release_control.RUNS,), {"long_reltol": reltol}, "1e-4")
                                     for reltol in expected.values()])
        for name, bench, frozen in runs:
            with self.subTest(case=name):
                reltol = expected[name]
                manifest = json.loads(bench.manifest_bytes)
                self.assertEqual(manifest, make_manifest(release_control.RUNS, long_reltol=reltol))
                self.assertEqual(frozen, bench.manifest_bytes)
                commands, notes = long_reltol_lines(manifest)
                # One 10 nF run here, after the 10 pF one.
                self.assertEqual(commands, [f"option reltol={reltol}"])
                self.assertEqual([line for line in bench.analyses if "reltol" in line], commands)
                self.assertEqual(len(notes), 1)
                self.assertIn(f"run at reltol {reltol};", notes[0])
                recorded = evidence["cases"][name]
                self.assertEqual(recorded["long_reltol"], reltol)
                # The current checks still grade the archived measurements as recorded.
                self.assertEqual(recorded["failures"], archive["cases"][name]["failures"])
        self.assertEqual(generate.LONG_RELTOL, "1e-4")
        self.assertTrue(evidence["negative_control_passed"])
        self.assertEqual(status, 0)


class RecordedNominal(unittest.TestCase):
    # This is a replay of the archived capture even after the circuit changes.
    record_id = "20261229-025150-24d9f34-nominal"

    def test_signed_allocations_and_control_against_raw_simulator_results(self):
        data = json.loads((generate.HERE / "records" / f"{self.record_id}.json").read_text())
        for name, case in data["cases"].items():
            log = generate.HERE / "corners" / self.record_id / f"{name}.log.gz"
            m = runner.parse_measurements(gzip.decompress(log.read_bytes()).decode())
            self.assertEqual(m, case["measurements"])
            for tag in ("short", "long", "fine") if name == "design" else ("long",):
                with self.subTest(name=name, tag=tag):
                    r, c, w = m["rint_mohm"], m[f"cratio_{tag}"], m[f"wratio_{tag}"]
                    self.assertAlmostEqual(m[f"resistive_{tag}"], 100 * (r - 1), places=6)
                    self.assertAlmostEqual(m[f"capacitive_{tag}"], 100 * r * (c - 1), places=6)
                    self.assertAlmostEqual(m[f"residual_{tag}"], 100 * (w - r * c), places=6)
        self.assertTrue(nominal.control_passes(data["cases"]))

        # The grid summation hook must identify the worst endpoint using the
        # same measurements and verdict as the harness.
        m = data["cases"]["design"]["measurements"]
        point = runner.PointResult(PvtPoint(CORNERS["tt"], 27, 5), "ok", measurements=m)
        tb = testbench.load(generate.HERE)
        failures = report.evaluate_checks(tb.checks, [point], {})
        lines = summarize.summarize({"checks": {"failures": failures}}, [point], tb)
        self.assertIn("Worst measured residual was +14.2464 points at `tt_27c_5.00v`, 10 pF.",
                      "\n".join(lines))

    def test_nominal_runs_and_hashes_frozen_inputs(self):
        archive = json.loads((generate.HERE / "records" / f"{self.record_id}.json").read_text())
        detector = generate.bc.detector_text()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            experiment = root / "sim" / "tb_flag"
            source = root / "design" / generate.bc.DETECTOR.name
            source.parent.mkdir()
            source.write_text(detector)
            with patch.object(generate, "HERE", experiment), patch.object(generate.bc, "DETECTOR", source):
                files = generate.files()
                for path, content in files.items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(content)
                fragment_path = experiment / "testbench" / "tb_flag.spice"
                fragment = files[fragment_path]
                manifest_path = fragment_path.with_name("tb.json")

                def run_case(bench, pdk, point, run_dir, **kwargs):
                    name = run_dir.name
                    if name == "design":
                        # Edit the live files after load, before the simulator reads its include.
                        source.write_text(detector + "* edited after capture\n")
                        fragment_path.write_text(fragment + "* edited after capture\n")
                        manifest_path.write_text("{}\n")
                    expected = fragment if name == "design" else nominal.trimmed(fragment, nominal.TRIMS[name])
                    self.assertEqual(bench.include_path.read_text(), expected)
                    self.assertEqual(bench.netlist_sha256, generate.bc.sha256(expected))
                    return runner.PointResult(point, "ok", measurements=archive["cases"][name]["measurements"])

                record_path = root / "nominal.json"
                pdk = SimpleNamespace(version=archive["pdk"], variant=archive["variant"])
                with (
                    patch.object(nominal, "find_pdk", return_value=pdk),
                    patch.object(runner, "ngspice_version", return_value=archive["engine"]),
                    patch.object(nominal.toolchain, "check", return_value=[]),
                    patch.object(runner, "run_point", side_effect=run_case) as run,
                    redirect_stdout(StringIO()),
                    redirect_stderr(StringIO()),
                ):
                    self.assertEqual(nominal.main(["--record", str(record_path)]), 0)
                self.assertEqual(run.call_count, 3)
                result = json.loads(record_path.read_text())
                self.assertEqual(result["detector_sha256"], generate.bc.sha256(detector))
                self.assertEqual(result["manifest_sha256"], generate.bc.sha256(files[manifest_path]))


@unittest.skipUnless(shutil.which("ngspice"), "requires ngspice")
class Receiver(unittest.TestCase):
    def measure(self, flag, vdd="5", step="5n", stop="12u", trig="0", sustained=False):
        with tempfile.TemporaryDirectory() as tmp:
            deck = Path(tmp) / "receiver.spice"
            deck.write_text("\n".join([
                "* Row 4 receiver regression", f"vdd vdd 0 {vdd}", f"vf flag 0 PWL({flag})",
                f"vt xdut.trig 0 {trig}",
                ".control", "set numdgt=10", f"tran {step} {stop} 0 {step}", *generate.receiver(stop),
                *(generate.sustained_release() if sustained else []),
                *(["let m_holdmargin = holdmargin", "print m_holdmargin"] if sustained else []),
                *generate.trigger_check(), "let m_triggered = triggered", "let m_asserted = asserted",
                "let m_width = width", "let m_vol = vol", "let m_released = released",
                "print m_width m_vol m_released m_asserted m_triggered", ".endc", ".end",
            ]) + "\n")
            run = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertNotIn("Error:", run.stderr)
            return runner.parse_measurements(run.stdout)

    def test_only_the_rise_that_reaches_high_can_qualify_the_trigger(self):
        flag = "0 5 2.38u 5 2.39u 0 10u 0 10.01u 5"
        bump = "0 0 2.1u 0 2.11u 1.55 2.21u 1.55 2.22u 0"
        # Both traces reach 0.7 VDD after FLAG asserts. Only the second
        # trace's qualifying excursion crosses 0.3 VDD before assertion.
        for rise, expected in (("2.80u 0 2.81u 5", 0), ("2.35u 0 2.45u 5", 1)):
            with self.subTest(rise=rise):
                m = self.measure(flag, trig=f"PWL({bump} {rise})")
                self.assertAlmostEqual(m["asserted"] * 1e6, 2.387, places=5)
                self.assertEqual(m["triggered"], expected)

    def test_trigger_must_start_low_and_reach_high_during_test(self):
        flag = "0 5 2.38u 5 2.39u 0 10u 0 10.01u 5"
        for trig in ("0 5 1u 5 1.5u 0 2.1u 0 2.2u 5",
                     "0 0 2.1u 0 2.2u 2 3.01u 2 3.02u 5"):
            with self.subTest(trig=trig):
                self.assertEqual(self.measure(flag, trig=f"PWL({trig})")["triggered"], 0)

    def test_touching_vil_does_not_end_the_pulse(self):
        m = self.measure(
            "0 5 2.3u 5 2.4u 0 12.3u 0 12.5u 1.5 12.6u 1.50000 12.7u 0 22u 0 23u 5",
            step="10n", stop="25u",
        )
        self.assertAlmostEqual(m["width"] * 1e6, 22.30 - 2.37, places=4)
        self.assertEqual(m["released"], 1)
        point = runner.PointResult(PvtPoint(CORNERS["tt"], 27, 5), "ok",
                                   measurements={"wratio_short": m["width"] / 10e-6})
        tb = testbench.load(generate.HERE)
        failures = report.evaluate_checks({"wratio_short": tb.checks["wratio_short"]}, [point], {})
        self.assertEqual([failure["kind"] for failure in failures], ["max"])

    def test_minimum_can_follow_a_touch_without_borrowing_from_another_pulse(self):
        m = self.measure("0 5 3u 5 4u 1.1 5u 1.5 6u 0.4 7u 5 8u 5 9u 0 10u 5")
        self.assertAlmostEqual(m["vol"], 0.4)
        self.assertEqual(m["released"], 1)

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


    def test_release_must_hold_to_the_observation_end(self):
        # Asserts near 2.37 us, returns high at 10 ms, then stays low from 15 ms.
        head = "0 5 2.36u 5 2.38u 0 9.999m 0 10m 5"
        for tail, released, margin in (("", 1, 1.5), (" 14.999m 5 15m 0", 0, -3.5),
                                       (" 12m 5 12.001m 3 12.002m 5", 0, -0.5)):
            with self.subTest(tail=tail):
                m = self.measure(head + tail, step="5u", stop="20m", sustained=True)
                self.assertEqual(m["released"], released)
                self.assertAlmostEqual(m["holdmargin"], margin, places=3)
                self.assertAlmostEqual(m["width"] * 1e3, 9.997, places=2)

    def test_one_high_sample_then_low_is_not_a_release(self):
        # FLAG is high for only about 5 us at 10 ms, one accepted sample, then
        # stays at 0 V: the receiver's qualifying high must be graded too.
        with self.subTest("stays low"):
            m = self.measure("0 5 2.36u 5 2.38u 0 9.999999m 0 10m 5 10.004m 5 10.004001m 0",
                             step="5u", stop="20m", sustained=True)
            self.assertEqual(m["released"], 0)
            self.assertAlmostEqual(m["holdmargin"], -3.5, places=3)
        with self.subTest("dips after the first high and recovers"):
            m = self.measure("0 5 2.36u 5 2.38u 0 9.999999m 0 10m 5 10.004m 5 10.004001m 3 "
                             "15m 3 15.000001m 5", step="5u", stop="20m", sustained=True)
            self.assertEqual(m["released"], 0)
            self.assertAlmostEqual(m["holdmargin"], -0.5, places=3)

    def test_never_released_has_no_hold_margin(self):
        m = self.measure("0 5 3u 5 4u 0", sustained=True)
        self.assertEqual((m["released"], m["holdmargin"]), (0, -1))


class RecordedResidualIntervals(unittest.TestCase):
    def test_archived_intervals_match_raw_logs_and_sum_to_width(self):
        records = sorted((generate.HERE / "records").glob("*-residual.json"))
        self.assertTrue(records)
        for path in records:
            data = json.loads(path.read_text())
            cases = {"design": data, **data["trials"]}
            for label, case in cases.items():
                log = generate.HERE / "corners" / path.stem / f"{label}.log.gz"
                m = runner.parse_measurements(gzip.decompress(log.read_bytes()).decode())
                self.assertEqual(m, case["measurements"], label)
            m = data["measurements"]
            for tag in data["runs"]:
                with self.subTest(record=path.stem, tag=tag):
                    parts = sum(m[f"{name}_{tag}"] for name in (
                        "start_us", "comparator_us", "latch_us", "output_us",
                        "swing_us", "current_us", "cap_us"))
                    self.assertAlmostEqual(
                        parts, m[f"width_us_{tag}"] - m[f"ideal_us_{tag}"], places=5)
                    self.assertAlmostEqual(
                        sum(m[f"{name}_{tag}"] for name in data["intervals"]),
                        m[f"width_us_{tag}"], places=5)
                    self.assertAlmostEqual(
                        m[f"residual_us_{tag}"],
                        m[f"width_us_{tag}"] - m[f"ideal_us_{tag}"], places=5)


class ReleaseControlVerdict(unittest.TestCase):
    """What the release control requires, on its recorded traces (issue #154)."""
    # Detector with the faster timer comparator (#141).
    record_id = "20270102-112210-3bc726f-release-control"
    # Detector with the latch pull-down RQPD (#100) and the slow comparator,
    # which also misses the 10 pF residual allocation in every running case.
    slow_timer_id = "20270102-024818-2eec447-release-control"
    # Detector before RQPD: the same run leaves the latch stuck.
    earlier_id = "20261230-release-control-first-high"
    faults = ("timer_clamped", "late_reassert")

    @staticmethod
    def record(record_id):
        return json.loads((generate.HERE / "records" / f"{record_id}.json").read_text())

    def setUp(self):
        self.cases = self.record(self.record_id)["cases"]
        self.stuck = self.record(self.earlier_id)["cases"]["default_reltol"]

    def substituted(self, **replacements):
        return {**self.cases, **replacements}

    def test_records_replay_from_their_raw_logs(self):
        for record_id, detector, residual in (
            (self.record_id,
             "967746787c28a80afc72fb0cf726430d450022a325b0bdc3131d0420b576af38", []),
            (self.slow_timer_id,
             "521abb1ad3cab90efad8ff727d805e1bfc6fcd3dd92dcb687c3e7e5efbdcc7f5",
             ["residual_short"]),
        ):
            with self.subTest(record=record_id):
                self.check_record(record_id, detector, residual)

    def check_record(self, record_id, detector, residual):
        data = self.record(record_id)
        cases = data["cases"]
        self.assertFalse(data["git"]["dirty"])
        self.assertEqual(data["detector_sha256"], detector)
        self.assertEqual(data["fixture_sha256"], cases["bench"]["fragment_sha256"])
        self.assertEqual(list(cases), list(release_control.CASES))
        checks = generate.manifest(release_control.RUNS)["checks"]
        point = PvtPoint(CORNERS["ff"], -40, 4.5)
        self.assertEqual(data["point"], point.as_dict())
        expected = {"bench": "released", "timer_clamped": "rejected",
                    "late_reassert": "rejected", "default_reltol": "released"}
        for name, case in cases.items():
            with self.subTest(case=name):
                log = generate.HERE / "corners" / record_id / f"{name}.log.gz"
                m = runner.parse_measurements(gzip.decompress(log.read_bytes()).decode())
                self.assertEqual(m, case["measurements"])
                # The current limits still grade the trace as recorded,
                # unrelated failures included.
                result = runner.PointResult(point, "ok", measurements=m)
                self.assertEqual(report.evaluate_checks(checks, [result], {}), case["failures"])
                self.assertEqual(case["required_outcome"], release_control.CASES[name][2])
                self.assertEqual(case["outcome"], expected[name])
                self.assertEqual(release_control.outcome(case), expected[name])
                self.assertGreaterEqual(m["asserted_long"], 0)
                self.assertEqual(m["lasttime_long"], 20e-3)
        # A release holds 0.7 VDD from its first qualifying high to 20 ms.
        for name in ("bench", "default_reltol"):
            self.assertGreaterEqual(cases[name]["measurements"]["holdmargin_long"], 0)
        failed = {name: [f["measurement"] for f in case["failures"]]
                  for name, case in cases.items()}
        self.assertEqual(failed, {
            "bench": residual,
            "timer_clamped": ["released_short", "wratio_short", "released_long", "wratio_long"],
            "late_reassert": [*residual, "released_long"],
            "default_reltol": residual,
        })
        # One fault never releases; the other releases and then re-asserts.
        self.assertEqual(cases["timer_clamped"]["measurements"]["holdmargin_long"], -1)
        late = cases["late_reassert"]["measurements"]
        self.assertLess(late["holdmargin_long"], -1)
        self.assertGreater(late["wratio_long"], 0.7)
        self.assertTrue(data["negative_control_passed"])
        self.assertTrue(release_control.control_passes(cases))

    def test_the_solver_case_is_reported_and_never_required(self):
        self.assertIsNone(release_control.CASES["default_reltol"][2])
        self.assertEqual(self.cases["default_reltol"]["long_reltol"], "1e-3")
        # It stuck before RQPD and was rejected; that record still passes.
        earlier = self.record(self.earlier_id)["cases"]
        self.assertEqual(release_control.outcome(self.stuck), "rejected")
        self.assertTrue(release_control.control_passes(earlier))
        errored = {**self.stuck, "simulator_status": "error", "measurements": {}, "failures": []}
        for label, case in (("released", self.cases["bench"]), ("stuck", self.stuck),
                            ("errored", errored)):
            with self.subTest(solver_case=label):
                self.assertTrue(release_control.control_passes(
                    self.substituted(default_reltol=case)))

    def test_control_fails_when_the_bench_does_not_release(self):
        for label, trace in (("never releases", self.cases["timer_clamped"]),
                             ("re-asserts", self.cases["late_reassert"]),
                             ("latch stuck", self.stuck)):
            with self.subTest(bench=label):
                self.assertEqual(release_control.outcome(trace), "rejected")
                self.assertFalse(release_control.control_passes(self.substituted(bench=trace)))

    def test_control_fails_when_an_injected_fault_escapes(self):
        for name in self.faults:
            with self.subTest(fault=name):
                escaped = self.substituted(**{name: self.cases["bench"]})
                self.assertFalse(release_control.control_passes(escaped))

    def test_only_a_measured_release_failure_is_a_rejection(self):
        def without(case, measurement):
            return [f for f in case["failures"] if f["measurement"] != measurement]

        def measuring(case, **values):
            return {**case, "measurements": {**case["measurements"], **values}}

        short_run = {"measurement": "lasttime_long", "kind": "min", "limit": 20e-3,
                     "value": 5e-3, "at": "ff_-40c_4.50v"}
        for name in (*self.faults, "bench"):
            case = self.cases[name]
            unmeasured = {key: value for key, value in case["measurements"].items()
                          if key != "released_long"}
            variants = {
                "simulator failed": {**case, "simulator_status": "failed"},
                "simulator error": {**case, "simulator_status": "error", "measurements": {}},
                "never asserted": measuring(case, asserted_long=-1),
                "stopped early": {**measuring(case, lasttime_long=5e-3),
                                  "failures": [*case["failures"], short_run]},
                "release not measured": {**case, "measurements": unmeasured},
            }
            for label, variant in variants.items():
                with self.subTest(case=name, variant=label):
                    self.assertEqual(release_control.outcome(variant), "ungraded")
                    self.assertFalse(release_control.control_passes(
                        self.substituted(**{name: variant})))
        for name in self.faults:
            # Its other failed checks remain; only the release check now passes.
            # The slow timer's traces carry one (the 10 pF residual).
            case = self.record(self.slow_timer_id)["cases"][name]
            unrelated = {**measuring(case, released_long=1),
                         "failures": without(case, "released_long")}
            with self.subTest(case=name, variant="fails only another check"):
                self.assertTrue(unrelated["failures"])
                self.assertEqual(release_control.outcome(unrelated), "released")
                self.assertFalse(release_control.control_passes(
                    self.substituted(**{name: unrelated})))

    def run_control(self, traces, edit=lambda path, content: content, errors=None):
        """Run the module with each case's simulation replaced by a recorded trace.

        ``edit`` changes a bench file on disk before the module loads it, and
        ``errors`` collects what the module prints to stderr.
        """
        def run_case(bench, pdk, point, run_dir, **kwargs):
            case = traces[run_dir.name]
            return runner.PointResult(point, case["simulator_status"],
                                      measurements=case["measurements"],
                                      message=case["diagnostic"])

        data = self.record(self.record_id)
        with tempfile.TemporaryDirectory() as tmp:
            experiment = Path(tmp).resolve() / "sim" / "tb_flag"
            pdk = SimpleNamespace(version=data["pdk"], variant=data["variant"])
            output = StringIO()
            with patch.object(generate, "HERE", experiment):
                for path, content in generate.files().items():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(edit(path, content))
                with (
                    patch.object(release_control, "find_pdk", return_value=pdk),
                    patch.object(runner, "ngspice_version", return_value=data["engine"]),
                    patch.object(release_control.toolchain, "check", return_value=[]),
                    patch.object(runner, "run_point", side_effect=run_case) as run,
                    redirect_stdout(output),
                    redirect_stderr(errors or StringIO()),
                ):
                    status = release_control.main([])
        return status, json.loads(output.getvalue()), run.call_count

    def test_module_exit_status_follows_the_verdict(self):
        status, evidence, runs = self.run_control(self.cases)
        self.assertEqual((status, runs), (0, 4))
        self.assertTrue(evidence["negative_control_passed"])
        for name, case in self.cases.items():
            with self.subTest(case=name):
                replayed = evidence["cases"][name]
                for key in ("long_reltol", "measurements", "failures", "required_outcome", "outcome"):
                    self.assertEqual(replayed[key], case[key], key)
        bench = evidence["cases"]["bench"]
        self.assertEqual(evidence["detector_sha256"], generate.bc.sha256(generate.bc.detector_text()))
        self.assertEqual(evidence["fixture_sha256"], bench["fragment_sha256"])
        self.assertEqual(evidence["fixture_sha256"], evidence["cases"]["default_reltol"]["fragment_sha256"])
        self.assertNotEqual(bench["manifest_sha256"], evidence["cases"]["default_reltol"]["manifest_sha256"])
        self.assertEqual(evidence["bench_long_reltol"], "1e-4")

        timed_out = {**self.cases["late_reassert"], "simulator_status": "error",
                     "measurements": {}, "diagnostic": "ngspice timed out after 3000s"}
        for label, traces in (
            ("bench stuck", self.substituted(bench=self.stuck)),
            ("clamp escapes", self.substituted(timer_clamped=self.cases["bench"])),
            ("re-assertion escapes", self.substituted(late_reassert=self.cases["bench"])),
            ("fault run errors", self.substituted(late_reassert=timed_out)),
        ):
            with self.subTest(traces=label):
                status, evidence, _ = self.run_control(traces)
                self.assertEqual(status, 1)
                self.assertFalse(evidence["negative_control_passed"])
        # The errored case stays visible in the record it fails.
        self.assertEqual(evidence["cases"]["late_reassert"]["outcome"], "ungraded")
        self.assertEqual(evidence["cases"]["late_reassert"]["diagnostic"], timed_out["diagnostic"])

    def test_module_refuses_a_stale_bench_file(self):
        def edited_netlist(path, content):
            return content + "* edited\n" if path.suffix == ".spice" else content

        def relaxed_release_check(path, content):
            # Grading uses the generated limit; the record would name this one.
            if path.name != testbench.MANIFEST_NAME:
                return content
            manifest = json.loads(content)
            manifest["checks"]["released_long"]["min"] = 0
            return json.dumps(manifest, indent=2) + "\n"

        for name, edit in (("tb_flag.spice", edited_netlist),
                           (testbench.MANIFEST_NAME, relaxed_release_check)):
            with self.subTest(stale=name):
                errors = StringIO()
                with self.assertRaises(SystemExit) as refused:
                    self.run_control(self.cases, edit, errors)
                self.assertEqual(refused.exception.code, 2)
                self.assertRegex(errors.getvalue(), rf"stale input: \S*{name}")

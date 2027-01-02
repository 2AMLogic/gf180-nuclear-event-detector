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
        self.assertEqual(calls, [((release_control.RUNS,), {"long_reltol": reltol}, "1e-4")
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
            root = Path(tmp)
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

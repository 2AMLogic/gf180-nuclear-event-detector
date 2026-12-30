"""Input capture, circuit measurements and append-only output of the row 4 probe."""

import gzip
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sim.harness import runner, testbench
from sim.tb_flag import residual_probe as probe


class ProbeInputs(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.experiment = root / "sim" / "tb_flag"
        detector = probe.g.bc.DETECTOR
        self.detector = root / "design" / detector.name
        self.detector.parent.mkdir()
        for suffix in (".sch", ".spice"):
            shutil.copyfile(detector.with_suffix(suffix), self.detector.with_suffix(suffix))
        stack.enter_context(patch.object(probe.g, "HERE", self.experiment))
        stack.enter_context(patch.object(probe.g.bc, "DETECTOR", self.detector))
        self.files = probe.g.files()
        for path, content in self.files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)

    def test_rejects_stale_manifest_or_fragment_before_running(self):
        with patch.object(runner, "run_point") as run:
            for path, original in self.files.items():
                with self.subTest(path=path.name):
                    changed = (original.replace("method=gear", "method=trap")
                               if path.suffix == ".json" else original + "* edited fixture\n")
                    path.write_text(changed)
                    with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit):
                        probe.main([])
                    self.assertIn(f"stale input: {path}", stderr.getvalue())
                    path.write_text(original)
            run.assert_not_called()

    def test_all_runs_use_one_capture_even_if_live_inputs_change(self):
        record = self.experiment / "new" / "record.json"
        observed = {}

        def simulate(bench, pdk, point, work, **kwargs):
            name = "design" if not observed else work.name
            manifest = json.loads(bench.frozen_manifest.read_bytes())
            self.assertEqual(list(bench.options), manifest["options"])
            self.assertEqual(bench.include_path.read_bytes(), bench.captured_netlist())
            observed[name] = (bench.manifest_sha256, bench.netlist_sha256)
            if name == "design":
                for path in (*self.files, self.detector, self.detector.with_suffix(".sch")):
                    path.write_text("edited after capture\n")
            (work / f"{point.corner_id}.log").write_text(name)
            return runner.PointResult(point, "ok")

        with (
            patch.object(probe, "find_pdk", return_value=SimpleNamespace(version="test", variant="D")),
            patch.object(runner, "ngspice_version", return_value="test"),
            patch.object(probe.toolchain, "check", return_value=[]),
            patch.object(runner, "run_point", side_effect=simulate),
            patch.object(testbench, "load", wraps=testbench.load) as load,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(probe.main(["--record", str(record)]), 0)
        load.assert_called_once_with(self.experiment)
        data = json.loads(record.read_text())
        self.assertEqual(set(observed), {"design", *probe.TRIALS})
        for name, case in {"design": data, **data["trials"]}.items():
            self.assertEqual(observed[name], (case["manifest_sha256"], case["fragment_sha256"]))
            log = self.experiment / "corners" / record.stem / f"{name}.log.gz"
            self.assertEqual(gzip.decompress(log.read_bytes()).decode(), name)

    def test_width_trial_updates_all_six_diffusion_terms(self):
        source, schematic, _ = probe.capture_inputs()
        nominal = source.captured_netlist().decode().splitlines()
        trial = probe.resized(schematic, probe.TRIALS["second_stage_w_quarter"]).decode().splitlines()
        for instance, before, after in (("XMOT2N", "20u", "5u"), ("XMOT2P", "10u", "2.5u")):
            old = next(i for i, line in enumerate(nominal) if line.startswith(instance + " "))
            new = next(i for i, line in enumerate(trial) if line.startswith(instance + " "))
            self.assertEqual(trial[new], nominal[old].replace("w=" + before, "w=" + after))
            self.assertEqual(nominal[old + 1].count(before), 6)
            self.assertEqual(trial[new + 1], nominal[old + 1].replace(before, after))


class ProbePublication(unittest.TestCase):
    def test_failed_publication_can_retry_and_racing_writers_preserve_evidence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe.g, "HERE", Path(tmp)):
            record = Path(tmp) / "new" / "records" / "run.json"
            logs = probe.prepare_record(record)
            raw = Path(tmp) / "raw.log"
            raw.write_bytes(b"measurements\n")
            args = (record, logs, {"complete": True}, {"design": raw})

            with patch.object(probe.os, "link", side_effect=OSError("write failed")):
                with self.assertRaisesRegex(OSError, "write failed"):
                    probe.publish_record(*args)
            self.assertEqual(list(record.parent.iterdir()), [])
            self.assertEqual(list(logs.parent.iterdir()), [])

            probe.publish_record(*args)
            with self.assertRaises(FileExistsError):
                probe.publish_record(record, logs, {}, {})
            self.assertEqual(json.loads(record.read_text()), {"complete": True})
            self.assertEqual(gzip.decompress((logs / "design.log.gz").read_bytes()), raw.read_bytes())

            # A competing JSON publication after preflight also owns its name.
            competing = record.with_name("competing.json")
            other_logs = probe.prepare_record(competing)
            competing.write_text("existing evidence")
            with self.assertRaises(FileExistsError):
                probe.publish_record(competing, other_logs, {}, {})
            self.assertEqual(competing.read_text(), "existing evidence")
            self.assertFalse(other_logs.exists())


@unittest.skipUnless(shutil.which("ngspice"), "requires ngspice")
class RampEndpoints(unittest.TestCase):
    def test_charge_and_voltage_share_release_and_crossing_endpoints(self):
        # The 1 uA source supplies 2.5 pC between release at 3 us (-0.25 V)
        # and the 1 V crossing at 5.5 us. The pre-TEST sample is zero.
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(
            probe, TIMING_CURRENT="i(vmeter)", TAIL_CURRENT="i(vmeter)", OUT_CURRENT="i(vmeter)",
        ):
            deck = Path(tmp) / "ramp.spice"
            deck.write_text("\n".join([
                "* Known linear ramp and separate release excursion",
                "vdd vdd 0 5", "vref xdut.vref 0 1",
                "vqb xdut.qb 0 PWL(0 5 2u 5 4u 0)",
                "vc cset 0 PWL(0 0 2u 0 3u -0.25 6u 1.25)",
                "vg xdut.ot1 0 PWL(0 2 5u 2 7u 0)",
                "vrc xdut.rcmp 0 PWL(0 0 6u 0 7u 5)", "vq xdut.q 0 PWL(0 5 7u 5 8u 0)",
                "icharge 0 meter 1u", "vmeter meter 0 0", ".control",
                *probe.g.bc.declare_constants([
                    "tran 10n 10u", "let asserted=3u", "let width=5u", "let residual=0",
                    "let const.rint_mohm=1", "let const.rint_a=1u",
                    "let const.lumped_pf=10", "let const.cset_pin_pf=0", *probe.intervals("short", 10, stages=True),
                ]),
                *(f"let m_{key} = const.{key}_short" for key in (*probe.VALUES, *probe.STAGE_VALUES)),
                "print " + " ".join(f"m_{key}" for key in (*probe.VALUES, *probe.STAGE_VALUES)), ".endc", ".end", "",
            ]))
            run = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn("Error:", run.stderr)
        m = runner.parse_measurements(run.stdout)
        for name, expected in (("v_before_test", 0), ("v_start", -0.25), ("v_end", 1),
                               ("first_stage_us", 0.5), ("second_stage_us", 0.2), ("comparator_us", 0.7),
                               ("ot1_at_crossing_v", 1.5), ("rcmp_at_boundary_v", 0),
                               ("ramp_us", 2.5), ("c_eff_pf", 2), ("swing_us", 2.5),
                               ("overdrive_at_rcmp_v", 0.25)):
            self.assertAlmostEqual(m[name], expected, places=5, msg=name)

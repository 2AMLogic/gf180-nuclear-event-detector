"""Regressions for the reset bench's measurements (issue #118), on ideal waveforms."""

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from sim import bench_common as bc
from sim.harness import runner
from sim.tb_flag import generate as flag
from sim.tb_flag import residual_probe
from sim.tb_flag_reset import generate

# Latch crosses Q = QB at 1.5 ms + 5 ns (both rails move over 10 ns).
Q = "0 0 2u 5 1.5m 5 1.50001m 0"
QB = "0 5 2u 0 1.5m 0 1.50001m 5"
NAMES = ("tx", "drive", "settle", "post", "q_after", "qb_after")


@unittest.skipUnless(shutil.which("ngspice"), "requires ngspice")
class ResetMeasurements(unittest.TestCase):
    def run_deck(self, rcmp, q=Q, qb=QB, control=()):
        with tempfile.TemporaryDirectory() as tmp:
            deck = Path(tmp) / "reset.spice"
            deck.write_text("\n".join([
                "* reset measurement regression", "vdd vdd 0 5", f"vq xdut.q 0 PWL({q})",
                f"vqb xdut.qb 0 PWL({qb})", f"vr xdut.rcmp 0 PWL({rcmp})",
                "vc pin_c 0 1", "vf flag 0 5",
                ".control",
                *bc.declare_constants(["set numdgt=10", "set csnumprec=15",
                                       "tran 1u 1.51m 0 1u", *control]),
                ".endc", ".end",
            ]) + "\n")
            run = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True, text=True,
                                 check=False)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertNotIn("Error", run.stderr)
            return run.stdout

    def measure(self, rcmp, **waves):
        control = [*generate.reset_measure("t"),
                   *(f"let m_{name} = const.{name}_t" for name in NAMES),
                   "print " + " ".join(f"m_{name}" for name in NAMES)]
        return runner.parse_measurements(self.run_deck(rcmp, control=control, **waves))

    def test_observed_end_of_drive(self):
        m = self.measure("0 0 1.5m 2 1.5002m 2 1.500201m 0")
        self.assertAlmostEqual(m["tx"], 1.500005e-3, delta=1e-10)
        self.assertGreater(m["drive"], 190)
        self.assertLess(m["drive"], 200)
        self.assertGreater(m["post"], generate.POST_MIN_NS)
        self.assertLess(m["q_after"], 0.1)
        self.assertGreater(m["qb_after"], 0.9)

    def test_drive_that_returns_fails(self):
        dip = "0 0 1.5m 2 1.5002m 2 1.500201m 0 1.500210m 0 1.500211m 2"
        for name, rcmp in (("stays on", f"{dip} 1.51m 2"),
                           ("late pulse", "0 0 1.5m 2 1.5002m 2 1.500201m 0 "
                                          "1.505m 0 1.505001m 2 1.505010m 2 1.505011m 0")):
            with self.subTest(name):
                m = self.measure(rcmp)
                # The margin still uses the first falling crossing.
                self.assertGreater(m["drive"], 190)
                self.assertLess(m["drive"], 200)
                self.assertEqual(m["post"], 0)

    def test_drive_that_never_ends_fails(self):
        m = self.measure("0 0 1.5m 2")
        self.assertEqual((m["drive"], m["post"], m["q_after"], m["qb_after"]), (-1, 0, 1, 0))

    def test_missing_settle_and_crossover_fail(self):
        stuck = self.measure("0 0 1.5m 2 1.5002m 2 1.500201m 0",
                             q="0 0 2u 5 1.5m 5 1.50001m 2", qb="0 5 2u 0 1.5m 0 1.50001m 3")
        self.assertEqual(stuck["settle"], -1)
        never = self.measure("0 0 1.5m 2", q="0 0 2u 5", qb="0 5 2u 0")
        self.assertEqual((never["tx"], never["drive"], never["settle"]), (-1, -1, -1))

    def test_missing_drive_end_cannot_give_a_passing_margin(self):
        # A negative requirement must not turn the -1 sentinel into a margin.
        control = ["let const.drive_f2 = -1", "let const.drive_f05 = -1",
                   "let const.settle_f2 = 5", "let const.req_ns = -1000", *generate.margins(),
                   "let m_margin = const.margin_ns", "let m_change = const.drive_change",
                   "print m_margin m_change"]
        m = runner.parse_measurements(self.run_deck("0 0", control=control))
        self.assertLess(m["margin"], 0)
        self.assertGreater(m["change"], generate.STABILITY)

    def test_samples_keep_their_own_instants(self):
        control = [*generate.index_vectors(), *generate.dump("t", "1.500005m")]
        out = self.run_deck("0 0", control=control)
        rows = {}
        for line in out.splitlines():
            if line.startswith("WAVE t "):
                fields = dict(item.split("=") for item in line.split()[2:] if "=" in item)
                rows[fields["offset_s"]] = fields
        # Q falls 5 V in 10 ns, so +/-2 ns must read 1.5 V and 3.5 V.
        self.assertAlmostEqual(float(rows["-2e-09"]["q"]), 3.5, places=4)
        self.assertAlmostEqual(float(rows["2e-09"]["q"]), 1.5, places=4)
        for row in rows.values():
            self.assertLessEqual(float(row["lo_s"]), float(row["t_s"]))
            self.assertLessEqual(float(row["t_s"]), float(row["hi_s"]))


class ConstantDeclarations(unittest.TestCase):
    """ngspice 46 drops ``let const.x`` unless ``x`` exists; needs no engine to check."""

    def assert_declared(self, commands):
        declared, in_const = set(), False
        for line in commands:
            words = line.split()
            if words[:1] == ["setplot"]:
                in_const = words[1:] == ["const"]
            elif words[:1] in (["op"], ["tran"], ["ac"], ["dc"]):
                in_const = False
            elif in_const and words[:1] == ["let"]:
                declared.add(words[1])
            found = re.match(r" *let const\.(\w+) *=", line)
            if found:
                self.assertIn(found[1], declared, line)

    def test_every_const_write_is_declared_first(self):
        for name, commands in (("reset", generate.analyses()),
                               ("row4", flag.manifest()["analyses"]),
                               ("residual", residual_probe.analyses())):
            with self.subTest(name):
                self.assertTrue(any("let const." in line for line in commands))
                self.assert_declared(commands)

    def test_committed_manifests_are_declared(self):
        for bench in (generate.HERE, flag.HERE):
            with self.subTest(bench.name):
                manifest = json.loads((bench / "testbench" / "tb.json").read_text())
                self.assert_declared(manifest["analyses"])

    def test_checker_rejects_an_undeclared_write(self):
        with self.assertRaises(AssertionError):
            self.assert_declared(["tran 1u 1m", "let const.x = 1"])


if __name__ == "__main__":
    unittest.main()

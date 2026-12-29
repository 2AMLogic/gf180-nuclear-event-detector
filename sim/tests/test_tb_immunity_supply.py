"""Settled-rail immunity regressions with synthetic full-resolution samples."""

import json
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from sim.tb_immunity import supply as s
from sim.tb_immunity import supply_run as run

CASES = s.primary_cases()
NOMINAL = [c for c in CASES if s.is_nominal(c)]
PDK = SimpleNamespace(variant="v", design_include_rel="design", model_lib_rel="lib", version="version")


def quiet_step():
    case = next(c for c in NOMINAL if c.kind == "up")
    n = round(case.end / case.tmax)
    rows = []
    for i in range(n + 1):
        t = i * case.tmax
        v = case.point.vdd + min(0.5, max(0, (t - case.onset) * s.STEP_RATE))
        rows.append(s.Sample(t, v, v, 0, v, 0, 1, 2, 0, 140e-15, 0, 0))
    return case, rows


class SupplyFixture(unittest.TestCase):
    def test_grid_and_rail(self):
        self.assertEqual(len({c.uid for c in CASES}), 630)
        for edge, voltage, end in (("up", 5.5, 5.75), ("down", 4.5, 4.25), ("up", 5, 5.5)):
            c = next(c for c in CASES if c.kind == edge and c.point.vdd == voltage)
            deck = s.deck(c, PDK)
            edge_end = c.onset + abs(end - voltage) / 10e6
            self.assertIn(f"PWL(0 {voltage:g} {c.onset:g} {voltage:g} {edge_end:g} {end:g})", deck)
            self.assertIn("Vtest test 0 0", deck)
            self.assertIn(".ic v(xdut.q)=0", deck)
            self.assertNotIn("uic", deck)
        for p in {c.point for c in CASES}:
            for setting in s.ISET:
                self.assertEqual(
                    {c.hz for c in CASES if c.point == p and c.setting == setting and c.hz},
                    set(s.FREQUENCIES),
                )
        for c in s.large_ripple_controls(NOMINAL):
            self.assertLessEqual(c.point.vdd + c.amp, 6)
            self.assertIn("SIN(", s.deck(c, PDK))


class FullTraceChecker(unittest.TestCase):
    def test_one_sample_below_instantaneous_vih_fails(self):
        c, rows = quiet_step()
        k = len(rows) - 2
        rows[k] = rows[k]._replace(flag=rows[k].vdd * 0.7)
        self.assertEqual(s.measure(c, rows)["verdict"], "pass")
        rows[k] = rows[k]._replace(flag=3.6, q=3.0, trig=3.0, displacement=-2.5e-6)
        r = s.measure(c, rows)
        self.assertEqual(r["verdict"], "fail")  # 3.6 > 0.7 * nominal 5 V
        self.assertTrue(r["trig_high"] and r["latch_set"])
        self.assertAlmostEqual(r["peak_over_iset"], 0.25)
        self.assertAlmostEqual(r["max_edge_v_us"], 10)

    def test_bad_start_or_stimulus_is_an_error(self):
        for change in ({"flag": 1.0}, {"q": 2.0}, {"qb": 2.0}, {"trig": 2.0}, {"ref": 0.95}):
            c, rows = quiet_step()
            i = next(i for i, r in enumerate(rows) if r.t > c.onset * 0.75)
            rows[i] = rows[i]._replace(**change)
            self.assertEqual(s.measure(c, rows)["verdict"], "error")
        c, rows = quiet_step()
        self.assertEqual(s.measure(c, [r._replace(vdd=5) for r in rows])["verdict"], "error")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            s.measure(c, rows[:-1])
        with self.assertRaisesRegex(ValueError, "spacing"):
            s.measure(c, rows[:1100] + rows[1101:])
        with self.assertRaisesRegex(ValueError, "non-finite"):
            s.measure(c, [rows[0]._replace(q=math.nan)] + rows[1:])

    def test_partial_simulator_output(self):
        c, _ = quiet_step()
        absent = Path("nonexistent/wave.txt")
        for status, log in (("timeout", ""), ("pass", "Error: transient failed"), ("pass", "")):
            self.assertEqual(s.evaluate(c, status, log, absent)["verdict"], "error")
        pulse = replace(c, kind="pulse", hz=100000)
        self.assertIn("trip_a", s.evaluate(pulse, "pass", "", absent)["reason"])


class Acquisition(unittest.TestCase):
    def test_worst_and_finer_disagreement(self):
        results = {c.uid: {"verdict": "pass", "min_ratio": 1} for c in NOMINAL}
        worst = next(c for c in NOMINAL if c.hz == 100000 and c.setting == "1mA")
        results[worst.uid]["min_ratio"] = 0.701
        extra = s.checks(NOMINAL, results)
        fine = next(c for c in extra if c.kind == "fine")
        self.assertEqual(fine, replace(worst, kind="fine"))
        self.assertEqual((fine.onset, fine.end, fine.tmax * 2), (worst.onset, worst.end, worst.tmax))
        results[fine.uid] = {"verdict": "fail", "min_ratio": 0.699}
        self.assertIn("**no**", run.convergence(NOMINAL, extra, results))
        self.assertEqual(results[worst.uid]["graded_verdict"], "error")

    def test_nonmonotone_frequency_and_amplitude_cuts(self):
        results = {c.uid: {"verdict": "pass", "min_ratio": 1} for c in NOMINAL}
        weak = next(c for c in NOMINAL if c.hz == 100000 and c.setting == "10uA")
        results[weak.uid] = {"verdict": "fail", "min_ratio": 0.2}
        extra = s.checks(NOMINAL, results)
        freq = [c for c in extra if c.kind == "frequency"]
        amps = [c for c in extra if c.kind == "amplitude"]
        self.assertEqual(len(freq), 9)
        self.assertEqual(len(amps), 10)
        self.assertTrue(all(c.point == weak.point and c.setting == weak.setting for c in freq + amps))
        self.assertTrue(all(10000 < c.hz < weak.hz and c.amp == weak.amp for c in freq))
        self.assertTrue(all(c.hz == weak.hz and c.amp < weak.amp for c in amps))
        controls = [c for c in extra if c.kind == "pulse"]
        self.assertTrue(
            all(results[replace(c, kind="ripple").uid]["verdict"] == "pass" for c in controls)
        )
        for c in freq:
            results[c.uid] = {"verdict": "pass" if c.hz < 50000 else "fail"}
        # A success at the next decade does not widen the sampled ceiling.
        self.assertEqual(
            run.bracket(freq + [weak, replace(weak, hz=1000000)], results, "hz"), (46000, 55000)
        )

    def test_missing_and_mismatched_units(self):
        cases = NOMINAL[:2]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            run.prepare(work, cases, PDK)
            run.dump(work / "report.json", {"units": [{"id": cases[0].uid, "status": "timeout"}]})
            rows, _ = run.read_stage(work, cases, PDK)
            self.assertEqual([r["verdict"] for r in rows.values()], ["error", "error"])
            self.assertEqual(rows[cases[1].uid]["reason"], "missing unit")
            path = work / "decks" / (cases[0].uid + ".spice")
            row = {
                "id": cases[0].uid,
                "status": "pass",
                "exit_code": 0,
                "deck_sha256": run.sha(path.read_bytes()),
                "include_sha256": {"detector.spice": "mismatch"},
            }
            (work / "report.json").write_text(json.dumps({"units": [row], "environment": {}}))
            with self.assertRaisesRegex(ValueError, "detector hash"):
                run.read_stage(work, cases, PDK, local=True)
            path.write_text("* wrong case")
            with self.assertRaisesRegex(ValueError, "executed deck"):
                run.read_stage(work, cases, PDK, local=True)

    def test_cancelled_shard_and_corrupted_wave_cannot_pass(self):
        c = NOMINAL[0]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            run.prepare(work, [c], PDK)
            out = work / "out" / c.uid
            out.mkdir(parents=True)
            for stream in ("stdout.bin", "stderr.bin"):
                (out / stream).write_text("")
            (out / "wave.txt").write_text("altered")
            run.dump(out / "unit.json", {"output_sha256": {"wave.txt": "original"}})
            row = {
                "id": c.uid,
                "status": "pass",
                "exit_code": 0,
                "deck_sha256": run.sha(s.deck(c, PDK).encode()),
                "include_sha256": {"detector.spice": run.sha(s.powerup.DETECTOR.read_bytes())},
                "stdout": f"{c.uid}/stdout.bin",
                "stderr": f"{c.uid}/stderr.bin",
            }
            for env, reason in (({"remote": {"state": "cancelled"}}, "cancelled"), ({}, "worker hash")):
                run.dump(work / "report.json", {"units": [row], "environment": env})
                rows, _ = run.read_stage(work, [c], PDK, local=True)
                self.assertEqual(rows[c.uid]["verdict"], "error")
                self.assertIn(reason, rows[c.uid]["reason"])

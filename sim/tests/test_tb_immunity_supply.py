"""Settled-rail immunity regressions with synthetic full-resolution samples."""

import json
import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from sim.harness import toolchain
from sim.mc_model_check.generate import pdk_stamp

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
        absent = b""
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
                "status": "pass", "timed_out": False,
                "outputs": ["wave.txt"], "missing_outputs": [],
                "exit_code": 0,
                "deck_sha256": run.sha(path.read_bytes()),
                "include_sha256": {"detector.spice": "mismatch"},
            }
            (work / "out" / cases[0].uid).mkdir(parents=True)
            (work / "out" / cases[0].uid / "wave.txt").write_text("")
            (work / "report.json").write_text(json.dumps({"units": [row], "environment": {}}))
            rows, _ = run.read_stage(work, cases, PDK, local=True)
            self.assertIn("detector.spice: missing or mismatched worker hash", rows[cases[0].uid]["reason"])
            path.write_text("* wrong case")
            rows, _ = run.read_stage(work, cases, PDK, local=True)
            self.assertIn("executed deck", rows[cases[0].uid]["reason"])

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
            row = {
                "id": c.uid,
                "status": "pass", "timed_out": False,
                "outputs": ["wave.txt"], "missing_outputs": [],
                "exit_code": 0,
                "deck_sha256": run.sha(s.deck(c, PDK).encode()),
                "include_sha256": {"detector.spice": run.sha(s.powerup.DETECTOR.read_bytes())},
                "output_sha256": {"wave.txt": run.sha(b"original")},
                "stdout": f"{c.uid}/stdout.bin",
                "stderr": f"{c.uid}/stderr.bin",
            }
            for env, reason in (({"remote": {"state": "cancelled"}}, "cancelled"), ({}, "worker hash")):
                run.dump(work / "report.json", {"units": [row], "environment": env})
                rows, _ = run.read_stage(work, [c], PDK, local=True)
                self.assertEqual(rows[c.uid]["verdict"], "error")
                self.assertIn(reason, rows[c.uid]["reason"])


class WorkerEvidence(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)
        self.pdk = SimpleNamespace(**{**vars(PDK), "version": toolchain.load_pins()["pdk_version"]})
        self.case, samples = quiet_step()
        self.cases = [self.case, replace(self.case, setting="1mA")]
        run.prepare(self.work, self.cases, self.pdk)
        self.quiet = self.wave(samples)
        samples[-1] = samples[-1]._replace(flag=0)
        self.asserted = self.wave(samples)
        self.units = []
        for c in self.cases:
            directory = self.work / "out" / c.uid
            directory.mkdir(parents=True)
            for stream in ("stdout.bin", "stderr.bin"):
                (directory / stream).write_bytes(b"")
            (directory / "wave.txt").write_bytes(self.asserted)
            self.units.append({
                "id": c.uid, "status": "pass", "exit_code": 0, "timed_out": False,
                "deck_sha256": run.sha(s.deck(c, self.pdk).encode()),
                "include_sha256": {"detector.spice": run.sha(s.powerup.DETECTOR.read_bytes())},
                "outputs": ["wave.txt"], "missing_outputs": [],
                "output_sha256": {"wave.txt": run.sha(self.asserted)},
                "stdout": f"{c.uid}/stdout.bin", "stderr": f"{c.uid}/stderr.bin",
                "stdout_sha256": run.sha(b""), "stderr_sha256": run.sha(b""),
            })

    @staticmethod
    def wave(samples):
        return "".join(" ".join(map(str, row)) + "\n" for row in samples).encode()

    def report(self, job_id, units):
        stamp = {"variant": self.pdk.variant, "stamp_text": self.pdk.version,
                 "stamp_sha256": pdk_stamp(self.pdk.version), "stamp_scope": "executed",
                 "models_staged": False}
        worker = {"pdk": stamp, "simulator": {"version_banner": "ngspice-47 : Circuit level simulation program"}}
        return {"backend": "batch", "mode": "decks", "units": units,
                "environment": {"remote": {"job_id": job_id, "state": "done", "worker_environment": worker}}}

    def test_disk_resume_needs_original_job_even_with_matching_wave(self):
        first, second = self.units
        original = self.report("first", [first])
        final = self.report("last", [dict(first, resumed=True, unverified_files=["PDK"]), second])
        report = self.work / "report.json"
        run.dump(report, final)
        results, prov = run.read_stage(self.work, self.cases, self.pdk)
        self.assertEqual(results[first["id"]]["verdict"], "error")
        self.assertIn("originating worker", results[first["id"]]["reason"])
        self.assertEqual(results[second["id"]]["verdict"], "fail")
        self.assertEqual([(j["job_id"], j["unit_ids"]) for j in prov["jobs"]], [("last", [second["id"]])])

        run.dump(report, original)
        original_bytes = report.read_bytes()
        with patch.object(s.powerup.subprocess, "run") as klt:
            s.powerup.submit(self.work, resume=True)
            self.assertIn("--resume", klt.call_args.args[0])
        saved = self.work / "origin-reports" / f"{run.sha(original_bytes)}.json"
        saved.rename(saved.with_name("interrupted-submission.json"))
        run.dump(report, final)
        results, prov = run.read_stage(self.work, self.cases, self.pdk)
        self.assertEqual([r["verdict"] for r in results.values()], ["fail", "fail"])
        self.assertEqual([(j["job_id"], j["unit_ids"]) for j in prov["jobs"]],
                         [("last", [second["id"]]), ("first", [first["id"]])])
        stages = {"primary": (self.work, self.cases, prov)}
        detector = first["include_sha256"]["detector.spice"]
        run.archive(self.work, stages, {first["id"]}, results, detector)
        with ZipFile(self.work / "evidence.zip") as archive:
            self.assertEqual(archive.read("reports/primary/report.json"), report.read_bytes())
            source = prov["jobs"][1]["report_sha256"]
            self.assertEqual(archive.read(f"reports/primary/origin-reports/{source}.json"), original_bytes)
            self.assertEqual(archive.read(f"{first['id']}/wave.txt"), self.asserted)

        (self.work / "out" / first["id"] / "wave.txt").write_bytes(self.quiet)
        bundle = self.work / "changed"
        bundle.mkdir()
        with self.assertRaisesRegex(ValueError, "changed since collection"):
            run.archive(bundle, stages, {first["id"]}, results, detector)

    def test_report_digest_rejects_replacement_that_would_change_the_grade(self):
        uid = self.case.uid
        run.dump(self.work / "report.json", self.report("job", self.units))
        self.assertEqual(run.read_stage(self.work, self.cases, self.pdk)[0][uid]["verdict"], "fail")
        self.assertEqual(s.evaluate(self.case, "pass", "", self.quiet)["verdict"], "pass")
        (self.work / "out" / uid / "wave.txt").write_bytes(self.quiet)
        result = run.read_stage(self.work, self.cases, self.pdk)[0][uid]
        self.assertEqual(result["verdict"], "error")
        self.assertIn("wave.txt: missing or mismatched worker hash", result["reason"])

    def receipt(self, **result):
        row = self.units[0]
        done = {k: row[k] for k in ("id", "status", "exit_code", "timed_out", "outputs", "missing_outputs")}
        return {"key": {"deck_sha256": row["deck_sha256"], "includes": row["include_sha256"]},
                "result": dict(done, **result), "output_sha256": {"wave.txt": run.sha(self.asserted)}}

    def grade(self, row, receipt=None, local=False):
        directory = self.work / "out" / self.case.uid
        (directory / "unit.json").unlink(missing_ok=True)
        if receipt:
            run.dump(directory / "unit.json", receipt)
        environment = {} if local else self.report("job", [])["environment"]
        run.dump(self.work / "report.json",
                 {"backend": "batch", "mode": "decks", "environment": environment, "units": [row]})
        return run.read_stage(self.work, [self.case], self.pdk, local=local)[0][self.case.uid]

    def test_local_receipt_must_attest_the_successful_run_of_these_bytes(self):
        row = self.units[0]
        good = self.receipt()
        del row["include_sha256"], row["output_sha256"]  # older local KLT rows
        self.assertEqual(self.grade(row, local=True)["verdict"], "error")
        self.assertEqual(self.grade(row, good, local=True)["verdict"], "fail")
        # A failed attempt at the same deck cannot vouch for another run's waveform.
        failed = dict(good, output_sha256={}, result=dict(
            good["result"], status="error", exit_code=1, outputs=[], missing_outputs=["wave.txt"]))
        self.assertEqual(self.grade(row, failed, local=True)["verdict"], "error")
        row["output_sha256"] = {"wave.txt": run.sha(self.asserted)}
        self.assertIn("detector.spice", self.grade(row, failed, local=True)["reason"])
        self.assertIn("detector.spice", self.grade(row, dict(good, output_sha256={}), local=True)["reason"])
        for key, result in (({}, {"id": "other"}), ({"deck_sha256": "wrong"}, {})):
            wrong = dict(good, key=dict(good["key"], **key), result=dict(good["result"], **result))
            self.assertIn("different unit or deck", self.grade(row, wrong, local=True)["reason"])
        row["output_sha256"] = {"wave.txt": run.sha(self.quiet)}
        self.assertEqual(self.grade(row, good, local=True)["verdict"], "error")

    def test_fleet_row_without_worker_hashes_is_not_filled_from_disk(self):
        row = self.units[0]
        self.assertEqual(self.grade(row, self.receipt())["verdict"], "fail")
        # Includes the KLT 0.10.9 batch shape and an unhashed control log.
        for field in ("include_sha256", "output_sha256", "stdout_sha256", "stderr_sha256"):
            partial = {k: v for k, v in row.items() if k != field}
            self.assertIn("report row has no worker SHA-256", self.grade(partial, self.receipt())["reason"])
        (self.work / "out" / self.case.uid / "stdout.bin").write_bytes(b"trip_a = 1e-3")
        self.assertIn("stdout sha256", self.grade(row)["reason"])

    def test_fleet_submission_requires_a_collecting_klt(self):
        for banner in ("klt 0.10.9", "klt 0.10.15", "unknown"):
            with self.assertRaisesRegex(ValueError, "0.10.16"):
                run.check_fleet_klt(banner)
        run.check_fleet_klt("klt 0.10.16")
        run.check_fleet_klt("klt 0.10.17.dev283+g753a987db5f4")


class ArchivedSupplyGrid(unittest.TestCase):
    def test_original_record_decks_and_retained_waveforms(self):
        bundle = s.powerup.HERE / "corners" / "20261230-055422-dff3c44"
        record = json.loads((bundle / "results.json").read_bytes())
        results = record["results"]
        primary = CASES + s.large_ripple_controls(CASES)
        cases = {c.uid: c for c in primary + s.checks(primary, results)}
        self.assertEqual(cases.keys(), results.keys())
        config = json.loads((s.powerup.REPO / "sim/pdk.json").read_bytes())
        pdk = SimpleNamespace(variant=config["default_variant"], model_lib_rel=config["model_lib"],
                              design_include_rel=config["design_include"])
        with ZipFile(bundle / "evidence.zip") as archive:
            self.assertEqual(run.sha(archive.read("detector.spice")), record["detector_sha256"])
            for uid, case in cases.items():
                deck = archive.read(f"{uid}/{uid}.spice")
                self.assertEqual(run.sha(deck), results[uid]["deck_sha256"], uid)
                self.assertEqual(deck, s.deck(case, pdk).encode(), uid)
            waves = [n for n in archive.namelist() if n.endswith("/wave.txt")]
            self.assertEqual(len(waves), 5)
            for name in waves:
                uid = name.split("/")[0]
                wave = archive.read(name)
                self.assertEqual(run.sha(wave), results[uid]["wave_sha256"], uid)
                log = "\n".join(archive.read(f"{uid}/{stream}.log").decode() for stream in ("stdout", "stderr"))
                replay = s.evaluate(cases[uid], "pass", log, wave)
                measurements = {k: v for k, v in results[uid].items() if k not in ("deck_sha256", "wave_sha256")}
                self.assertEqual(replay, measurements, uid)

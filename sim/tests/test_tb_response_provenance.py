"""Worker attribution across KLT shards, partial reports and resumed deck runs."""
import gzip
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from sim.harness import toolchain
from sim.mc_model_check.generate import pdk_stamp
from sim.tb_response import bench, decks, provenance


class WorkerProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.pdk = SimpleNamespace(variant="gf180mcuD", version=toolchain.load_pins()["pdk_version"])
        self.a, self.b = [dict(id=uid, status="pass", exit_code=0, timed_out=False,
                               outputs=["wave.txt"], missing_outputs=[], deck_sha256=decks.bc.sha256(uid),
                               output_sha256={"wave.txt": decks.bc.sha256(uid + " wave")})
                          for uid in ("a", "b")]
        self.first = self.report("first", [self.a])
        self.final = self.report("last", [dict(self.a, resumed=True), self.b])
        self.final["environment"]["resume"] = {"resumed_units": 1, "resumed_ids": ["a"]}

    def report(self, job_id, units):
        pdk = dict(variant=self.pdk.variant, stamp_scope="executed", models_staged=False,
                   stamp_text=self.pdk.version, stamp_sha256=pdk_stamp(self.pdk.version))
        remote = dict(job_id=job_id, state="done", worker_environment={
            "pdk": pdk, "simulator": {"version_banner": "ngspice-47 : Circuit level simulation program"}})
        return dict(backend="batch", mode="decks", status="pass", units=units,
                    environment={"engine_host": "worker", "engine_version": "47", "remote": remote})

    def coverage(self, *origins):
        raw = [json.dumps(source).encode() for source in origins]
        return provenance.worker_coverage(self.final, "final-report-sha", raw, self.pdk)

    def test_partial_origin_and_final_job_cover_distinct_units(self):
        remote = self.first["environment"]["remote"]
        self.first["status"] = "error"
        self.first["environment"]["remote"] = {"shards": [
            {"job_id": "first", "state": "collected", "unit_ids": ["a"], "remote": remote},
            {"job_id": "refused", "state": "failed", "unit_ids": ["b"], "remote": {}},
        ]}
        jobs = self.coverage(self.first)
        self.assertEqual([(j["job_id"], j["unit_ids"]) for j in jobs], [("last", ["b"]), ("first", ["a"])])
        self.assertEqual(jobs[1]["report_sha256"], provenance.digest(json.dumps(self.first).encode()))

    def test_resume_indicators_cannot_borrow_final_worker_stamp(self):
        for row, resume in (({"resumed": True}, {}), ({"unverified_files": ["models"]}, {}),
                            ({}, {"resumed_ids": ["a"], "resumed_units": 1})):
            with self.subTest(row=row, resume=resume):
                self.final["units"][0] = dict(self.a, **row)
                self.final["environment"]["resume"] = resume
                with self.assertRaisesRegex(ValueError, "1 of 2 units"):
                    self.coverage()
                self.assertEqual(len(self.coverage(self.first)), 2)

    def test_resume_with_retained_worker_shards(self):
        first = self.first["environment"]["remote"]
        last = self.final["environment"]["remote"]
        self.final["environment"]["remote"] = {"shards": [
            {"job_id": "first", "state": "collected", "unit_ids": ["a"], "remote": first},
            {"job_id": "last", "state": "collected", "unit_ids": ["b"], "remote": last},
        ]}
        jobs = self.coverage()
        self.assertEqual([(j["job_id"], j["unit_ids"]) for j in jobs], [("first", ["a"]), ("last", ["b"])])
        self.final["units"][0]["unverified_files"] = ["worker-only models"]
        with self.assertRaisesRegex(ValueError, "1 of 2 units"):
            self.coverage()

    def test_prior_cache_failed_job_bad_stamp_and_other_bytes_are_rejected(self):
        for mutate, error in [
            (lambda r: r["units"][0].update(resumed=True), "missing verified"),
            (lambda r: r["environment"]["remote"].update(state="timeout"), "missing verified"),
            (lambda r: r["environment"]["remote"]["worker_environment"]["pdk"].update(
                stamp_scope="image"), "executed models"),
            (lambda r: r["environment"]["remote"]["worker_environment"]["pdk"].update(
                stamp_sha256="0" * 64), "stamp digest"),
            (lambda r: r["units"][0].update(deck_sha256="f" * 64), "differs from worker"),
            (lambda r: r["units"][0].update(output_sha256={"wave.txt": "1" * 64}), "differs from worker"),
            (lambda r: r["units"][0].update(output_sha256={}), "missing worker"),
        ]:
            with self.subTest(error=error):
                origin = deepcopy(self.first)
                mutate(origin)
                with self.assertRaisesRegex((ValueError, RuntimeError), error):
                    self.coverage(origin)

    def test_shard_membership_must_be_unique_and_complete(self):
        self.final = self.report("unused", [self.a, self.b])
        shard = dict(state="collected", unit_ids=["a"], remote=self.first["environment"]["remote"])
        for shards, error in (([shard], "missing verified"), ([shard, shard], "ambiguous"),
                              ([dict(shard, unit_ids=["c"])], "unknown unit")):
            with self.subTest(error=error):
                self.final["environment"]["remote"] = {"shards": shards}
                with self.assertRaisesRegex(ValueError, error):
                    self.coverage()

    def test_original_grid_identifies_only_the_last_66_executions(self):
        record_dir = decks.HERE / "records" / "20261230-035820-ec38a59"
        raw = gzip.decompress((record_dir / "klt.report.json.gz").read_bytes())
        self.final = json.loads(raw)
        jobs = list(provenance.executed_jobs(self.final))
        self.assertEqual([(env["remote"]["job_id"], len(units)) for env, units in jobs],
                         [("klt-sim-add9d9217578", 66)])
        cases = [SimpleNamespace(id=u["id"]) for u in self.final["units"]]
        with TemporaryDirectory() as temp, patch.object(bench, "verify_inputs"):
            work = Path(temp)
            (work / "report.json").write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "656 of 722 units"):
                bench.collect(work, cases, "", self.pdk, decks.DEFAULT_THRESHOLD, nominal=False)

    def test_resume_preserves_source_report_through_publication(self):
        with TemporaryDirectory() as temp:
            work = Path(temp)
            previous = json.dumps(self.first).encode()
            current = json.dumps(self.final).encode()
            (work / "report.json").write_bytes(previous)
            with patch.object(bench.subprocess, "run") as klt:
                bench.simulate(work, self.pdk, False, resume=True)
                self.assertIn("--resume", klt.call_args.args[0])
            (work / "report.json").write_bytes(current)
            sources = [p.read_bytes() for p in (work / "origin-reports").glob("*.json")]
            jobs = provenance.worker_coverage(self.final, provenance.digest(current), sources, self.pdk)
            record = dict(summary={"worst_valid_capture": None}, cases={}, toolchain={"jobs": jobs},
                          klt_report_sha256=provenance.digest(current))
            out = bench.publish(work, work / "records", "first", record)
            path = out / f"klt.{provenance.digest(previous)}.json.gz"
            self.assertEqual(gzip.decompress(path.read_bytes()), previous)
            self.assertEqual(gzip.decompress((out / "klt.report.json.gz").read_bytes()), current)
            next((work / "origin-reports").glob("*.json")).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed since collection"):
                bench.publish(work, work / "records", "second", record)
            self.assertFalse((work / "records" / "second").exists())


if __name__ == "__main__":
    unittest.main()

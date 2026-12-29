"""PDK-free regressions for the ``tb_immunity`` power-up bench and checker."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "sim" / "tb_immunity"))

import powerup  # noqa: E402

END = 0.0115


def _log(ovmax=-0.7, rmin=0.999, tlast=END, extra=""):
    return (f"ovmax               =  {ovmax} at=  1.0e-02\n"
            f"rmin                =  {rmin} at=  1.0e-02\n"
            "vddmin              =  0.0 at=  0.0\n"
            "vddmax              =  5.0 at=  1.0e-03\n"
            f"vrefend = 1.01\ntlast = {tlast}\n{extra}")


class CheckerTest(unittest.TestCase):
    def verdict(self, text, status="pass"):
        return powerup.grade(status, text, END)["verdict"]

    def test_released_latch_passes(self):
        self.assertEqual(self.verdict(_log()), "pass")

    def test_either_condition_alone_fails(self):
        self.assertEqual(self.verdict(_log(ovmax=0.001)), "fail")
        self.assertEqual(self.verdict(_log(rmin=0.69)), "fail")

    def test_unfinished_point_is_an_error_never_a_pass(self):
        for text, status in (
            (_log(), "timeout"),
            (_log(tlast=0.005), "pass"),
            (_log(extra="doAnalyses: TRAN:  Timestep too small\n"), "pass"),
            (_log(extra="Error: measure  rmin  (AT) : out of interval\n"), "pass"),
            (_log().replace("rmin", "other"), "pass"),
            (_log(ovmax="1e999"), "pass"),
            ("", "pass"),
        ):
            with self.subTest(text=text, status=status):
                self.assertEqual(self.verdict(text, status), "error")


class DeckTest(unittest.TestCase):
    def test_grid_ramps_settings_and_controls(self):
        units = powerup.units()
        self.assertEqual(len({u["id"] for u in units}), len(units))
        for kind in ("p", "f"):
            mine = [u for u in units if u["kind"] == kind]
            self.assertEqual(len(mine), 45 * 2 * 2)
        self.assertEqual(len([u for u in units if u["kind"] == "c"]), 4)

    def test_observation_is_at_least_10ms_after_the_ramp(self):
        self.assertGreaterEqual(powerup.POST_RAMP_S, 10e-3)
        unit = powerup.units()[0]
        text = powerup.deck(unit, "gf180mcuD", "m.ngspice", "d.ngspice")
        tran = next(line for line in text.splitlines() if line.startswith("tran "))
        self.assertEqual(tran.split()[2], "0.0115")
        self.assertTrue(tran.endswith(" uic"))

    def test_request_stages_netlists_by_include_not_declared_inputs(self):
        # A declared input that the deck includes makes the fleet report
        # ``stamp_scope: "image"``, which ``record`` refuses.
        pdk = SimpleNamespace(variant="v", model_lib_rel="m", design_include_rel="d")
        with tempfile.TemporaryDirectory() as tmp:
            request = json.loads(powerup.write_decks(Path(tmp), pdk).read_text())
            for entry in request["decks"]:
                self.assertNotIn("inputs", entry)
                deck = Path(tmp) / entry["deck"]
                relative = [line.split('"')[1] for line in deck.read_text().splitlines()
                            if line.startswith(".include") and "$PDK_ROOT" not in line]
                self.assertEqual(len(relative), 1)
                self.assertTrue((deck.parent / relative[0]).is_file())
            self.assertEqual(request["options"]["max_workers"], powerup.MAX_WORKERS)
            with self.assertRaises(SystemExit):
                powerup.write_decks(Path(tmp), pdk, "p")

    def test_control_netlists_only_add_the_forcing_resistor(self):
        text = powerup.DETECTOR.read_text()
        for rail in powerup.CONTROLS.values():
            forced = powerup.forced_netlist(text, rail)
            self.assertEqual(forced.replace(f"RFORCE Q {rail} 10\n", ""), text)
            self.assertNotEqual(forced, text)


class WaveformTest(unittest.TestCase):
    ROWS = [
        # t, vdd, q, vref, cset, flag, vth
        [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.7],
        [1.0, 2.0, 0.0, 1.0, 0.0, 2.0, 0.7],
        [2.0, 3.0, 3.0, 1.2, 0.0, 0.0, 0.7],
        [3.0, 5.0, 0.0, 1.0, 0.0, 5.0, 0.7],
        [4.0, 5.0, 0.0, 1.0, 0.0, 5.0, 0.7],
    ]

    def test_event_times(self):
        facts = powerup.wave_facts(self.ROWS)
        self.assertEqual((facts["t_assert"], facts["vdd_assert"]), (2.0, 3.0))
        self.assertEqual(facts["t_release"], 3.0)
        self.assertEqual(facts["t_settle"], 3.0)
        self.assertEqual(facts["vdd_edge_v_per_s"], 2.0)

    def test_decimation_keeps_a_one_sample_glitch(self):
        rows = [[i * 1e-3] + [0.0] * 9 for i in range(1000)]
        rows[500] = [0.5, 0.0, 5.0] + [0.0] * 7
        kept = powerup.decimate(rows)
        self.assertIn(rows[500], kept)
        self.assertIn(rows[499], kept)
        self.assertLess(len(kept), 120)


class BringupTest(unittest.TestCase):
    def test_events_are_ordered_by_time_and_low_supply_is_ignored(self):
        # t, vdd, q, vref, cset, flag, vth, rcmp, trig, qb
        rows = [
            [0.0, 0.1, 0.0, 0.0, 0.0, 0.1, 0.7, 0.1, 0.1, 0.0],
            [1.0, 2.0, 0.0, 1.0, 0.0, 2.0, 0.7, 0.0, 1.5, 0.0],
            [2.0, 3.0, 3.0, 1.0, 0.0, 0.0, 0.7, 2.9, 0.0, 0.0],
        ]
        events = powerup.bringup(rows)
        times = {name: row and row[0] for name, row in events}
        self.assertEqual(times["trip `TRIG` goes high"], 1.0)
        self.assertEqual(times["trip `TRIG` goes low"], 2.0)
        self.assertEqual(times["latch reset `RCMP` goes high"], 2.0)
        self.assertEqual(times["latch output `Q` goes high"], 2.0)
        self.assertIsNone(times["latch node `QB` never high"])
        self.assertIsNone(events[-1][1])


class IncludeHashTest(unittest.TestCase):
    def test_completion_record_fills_an_empty_report_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "out" / "a").mkdir(parents=True)
            (work / "out" / "a" / "unit.json").write_text(json.dumps(
                {"key": {"deck_sha256": "d", "includes": {"detector.spice": "n"}}}))
            row = {"deck_sha256": "d", "include_sha256": None}
            self.assertEqual(powerup.include_hashes(work, "a", row), {"detector.spice": "n"})
            row["deck_sha256"] = "other"
            self.assertEqual(powerup.include_hashes(work, "a", row), {})
            self.assertEqual(powerup.include_hashes(work, "b", row), {})


class RecordTest(unittest.TestCase):
    """``record`` end to end on a synthetic split report: one shard ran, one
    was refused at launch."""

    def test_partial_fleet_run_mints_a_record(self):
        pdk = SimpleNamespace(version="rev", variant="gf180mcuD")
        ran = {"p_1ms_10uA_tt_27c_5.00v", "f_1ms_10uA_tt_27c_5.00v"}
        refused = "p_1ms_10uA_tt_27c_4.50v"
        # Latch asserted at 2 ms and held: both conditions fail.
        wave = ("0 0 0 0 0 0 0.7 0 0 0\n0.002 5 4.9 1 0 0 0.7 0 5 0\n"
                "0.0115 5 4.9 1 0 0 0.7 0 0 0\n")
        with tempfile.TemporaryDirectory() as tmp:
            work, out = Path(tmp) / "work", Path(tmp) / "bench"
            (work / "decks").mkdir(parents=True)
            out.mkdir()
            rows = []
            detector_sha = hashlib.sha256(powerup.DETECTOR.read_bytes()).hexdigest()
            for uid in sorted(ran) + [refused]:
                (work / "decks" / f"{uid}.spice").write_text(uid)
                rows.append({"id": uid, "status": "pass" if uid in ran else "error",
                             "include_sha256": {"detector.spice": detector_sha},
                             "stdout": f"{uid}/stdout.bin", "stderr": f"{uid}/stderr.bin"})
                if uid in ran:
                    (work / "out" / uid).mkdir(parents=True)
                    (work / "out" / uid / "stdout.bin").write_text(_log(ovmax=4.2, rmin=0.01))
                    (work / "out" / uid / "wave.txt").write_text(wave)
            stamp = {"stamp_text": "rev", "variant": "gf180mcuD", "stamp_scope": "executed"}
            shards = [
                {"unit_ids": sorted(ran), "remote": {
                    "job_id": "job-ran", "worker_environment": {
                        "pdk": stamp, "simulator": {"version_banner": "ngspice-46"}}}},
                {"unit_ids": [refused], "remote": {"error": "batch_no_capacity"}},
            ]
            (work / "report.json").write_text(json.dumps(
                {"units": rows, "environment": {"remote": {"shards": shards}}}))
            with mock.patch.object(powerup, "HERE", out), \
                    mock.patch.object(powerup.toolchain, "check", return_value=[]):
                path = powerup.record([work], pdk)
            text = path.read_text()
            self.assertIn("**Status**: error", text)  # the controls did not run
            self.assertIn("1 fail, 179 error, of 180", text)
            self.assertIn(f"- `{refused}`: unit status 'error'", text)
            self.assertIn("job-ran", text)
            self.assertIn("## Bring-up order at the worst point", text)
            self.assertIn("| trip `TRIG` goes high | 2 | 5 |", text)
            self.assertIn("| latch reset `RCMP` never high | - |", text)
            self.assertIn("reported per submission: not reported", text)
            waves = out / "corners" / path.stem / "waves"
            self.assertEqual([w.name for w in waves.iterdir()],
                             ["p_1ms_10uA_tt_27c_5.00v.csv.gz"])

            rows[0]["include_sha256"] = {"detector.spice": "0" * 64}
            (work / "report.json").write_text(json.dumps(
                {"units": rows, "environment": {"remote": {"shards": shards}}}))
            with mock.patch.object(powerup, "HERE", Path(tmp) / "other"), \
                    mock.patch.object(powerup.toolchain, "check", return_value=[]), \
                    self.assertRaisesRegex(SystemExit, "differs from this checkout"):
                powerup.record([work], pdk)

    def test_passing_units_without_a_worker_stamp_are_refused(self):
        report = {"units": [{"id": "a", "status": "pass"}], "environment": {"remote": {
            "shards": [{"unit_ids": ["a"], "remote": {}}]}}}
        with self.assertRaises(SystemExit):
            powerup.provenance(report, SimpleNamespace(version="rev", variant="v"))


if __name__ == "__main__":
    unittest.main()

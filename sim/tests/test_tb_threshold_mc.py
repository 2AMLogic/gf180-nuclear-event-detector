"""tb_threshold's statistical runs: selection, requests and grader (target-spec row 2).

No simulator, PDK or ``klt yield`` needed: the tests use the archived grid and synthetic reports.
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from sim.tb_threshold import mc

# The counts and binding conditions below are properties of this particular detector.
GRID = mc.HERE / "corners" / "20261229-092817-21146d8" / "grid.report.json"


def _select_on_recorded_detector(tie=mc.TIE_TOLERANCE):
    """``select`` as if ``design/`` still held the detector the grid record ran.

    The selection logic is tested against that record whether or not the design
    has moved on since; nothing derived here is committed or submitted.
    """
    report = mc.load_report(GRID)
    snapshot = next(e["sha256"] for e in report["environment"]["netlist_closure"]
                    if e["path"].endswith(mc.DETECTOR.name))
    real = mc.sha256
    with mock.patch.object(mc, "sha256", lambda p: snapshot if p == mc.DETECTOR else real(p)):
        return mc.select(report, tie)


SELECTION = _select_on_recorded_detector()


def _row(seed, rise, hyst, ratio, gdiff_up, gdiff_dn=None, **values):
    v = {"up.start": 0.0, "rise": rise, "hyst": hyst, "vrf": 1.0, "ratio": ratio,
         "up.gdiff": gdiff_up, "dn.gdiff": gdiff_up if gdiff_dn is None else gdiff_dn,
         "up.sw_global": 0.0, "up.sw_mismatch": 1.0}
    v.update(values)
    return {"seed": seed, "index": seed, "status": "pass", "errors": [], "fails": [], "values": v}


def _report(run, rises, request=None):
    """A fleet report of ``run`` whose samples have the given ``rise`` values (``None``: no trip)."""
    request = request or mc.mc_request(run)
    mode = run["mode"] if run["mode"] != "repeat" else "fixed" if run.get("corner") else "joint"
    netlist = mc.HERE / "testbench" / Path(request["netlist"]).name
    rollup = [{"name": f"{s['name']}.{m['name']}", "unit": m["unit"], "limits": m.get("limits")}
              for s in request["analysis_steps"] for m in s["measurements"]]
    rollup += [{"name": m["name"], "unit": m["unit"], "limits": m.get("limits")} for m in request["measurements"]]
    process = request["corners"]["process"][0]
    i_set = mc.bench.SETTINGS[run["setting"]][1]
    corners = []
    for k, rise in enumerate(rises):
        values = {"up.start": 0.0, "rise": rise, "hyst": None if rise is None else 0.35, "vrf": 1.0,
                  "ratio": None if rise is None else rise, "up.gdiff": 0.001 * (k + 1), "dn.gdiff": 0.001 * (k + 1),
                  "up.sw_global": 0.0 if mode == "fixed" else 1.0, "up.sw_mismatch": 0.0 if mode == "global" else 1.0}
        if mode != "fixed":
            values.update({f"up.{g}": 0.1 for g in mc.GLOBALS})
        values.update({"up.irise": None if rise is None else rise * i_set, "up.vr": 1.0, "up.vref": 1.0,
                       "dn.ifall": None if rise is None else (rise - 0.35) * i_set})
        measurements = []
        for m in rollup:
            value = values[m["name"]]
            bounds = m["limits"] or {}
            status = "pass"
            if value is None:
                status = "error"
            elif ("min" in bounds and value < bounds["min"]) or ("max" in bounds and value > bounds["max"]):
                status = "fail"
            measurements.append({"name": m["name"], "value": value, "status": status})
        statuses = {m["status"] for m in measurements}
        corners.append({"corner_id": f"{run['name']}/mc{k}", "process": process["name"],
                        "temperature_c": run["temperature_c"], "supply_v": {"vdd": run["supply_v"]},
                        "status": "error" if "error" in statuses else "fail" if "fail" in statuses else "pass",
                        "measurements": measurements, "steps": [{"name": "up", "status": "ok"}, {"name": "dn", "status": "ok"}],
                        "monte_carlo": {"sample_index": k, "seed": run["seed"] + k},
                        "process_sections": process["sections"]})
    return {"corners": corners, "measurements": rollup, "environment": {
        "request_identity": mc.request_identity(request),
        "netlist_sha256": mc.sha256(netlist),
        "netlist_closure": [{"sha256": mc.sha256(mc.HERE / "testbench" / "tb_mc_body.spice")},
                            {"sha256": mc.sha256(mc.DETECTOR)}],
        "monte_carlo": request["monte_carlo"],
        "remote": {"job_id": "klt-sim-000000000001", "worker_environment": {
            "pdk": {"stamp_scheme": "sources-sha256", "stamp_sha256": mc.PDK_STAMP_SHA256}}}}}


class Selection(unittest.TestCase):
    def test_ties_within_the_sweep_step_are_all_sampled(self):
        sel = _select_on_recorded_detector()
        self.assertEqual(sel["tie_tolerance"], mc.bench.STEPS["fine"])
        self.assertEqual(len(sel["fixed"]), 30)
        self.assertEqual(len(sel["joint"]), 6)

    def test_joint_conditions_are_the_union_of_fixed_selections_at_each_tolerance(self):
        for tie, count in ((1e-6, 23), (mc.TIE_TOLERANCE, 30)):
            with self.subTest(tie=tie):
                sel = _select_on_recorded_detector(tie)
                self.assertEqual((len(sel["fixed"]), len(sel["joint"])), (count, 6))
                expected = {}
                for r in sel["fixed"]:
                    key = (r["setting"], r["temperature_c"], r["supply_v"])
                    expected.setdefault(key, []).extend(f"{r['corner']}:{tag}" for tag in r["limits"])
                self.assertEqual({(r["setting"], r["temperature_c"], r["supply_v"]): r["selected_by"]
                                  for r in sel["joint"]}, expected)

    def test_binding_conditions_match_the_deterministic_record(self):
        sel = _select_on_recorded_detector(tie=1e-6)
        self.assertIn({"setting": "m1", "corner": "fs", "temperature_c": 125, "supply_v": 5.5,
                       "limits": ["lo", "hy"]}, sel["fixed"])
        joint = {(j["setting"], j["temperature_c"], j["supply_v"]): j["selected_by"] for j in sel["joint"]}
        self.assertIn("sf:hi", joint[("u10", -40, 4.5)])
        self.assertIn("ff:hy", joint[("u10", 125, 4.5)])
        self.assertIn("fs:lo", joint[("m1", 125, 5.5)])
        self.assertIn("fs:hy", joint[("m1", 125, 5.5)])

    def test_other_detector_is_refused(self):
        report = mc.load_report(GRID)
        report["environment"]["netlist_closure"] = []
        with self.assertRaisesRegex(ValueError, "re-run the grid"):
            mc.select(report)

    def test_committed_selection_and_requests_are_current(self):
        """Either none is committed, or all of it is derived on the current detector."""
        path = mc.MC_DIR / "selection.json"
        committed = sorted(p.name for p in mc.MC_DIR.glob("*.request.json"))
        if not path.is_file():
            self.assertEqual(committed, [], "requests without the selection they come from")
            return
        current_grid = mc.HERE / "corners" / mc.DETERMINISTIC_RECORD / "grid.report.json"
        selection = mc.select(mc.load_report(current_grid), mc.load_report(path)["tie_tolerance"])
        self.assertEqual(path.read_text(), mc.selection_text(selection))
        files = mc.request_files(selection)
        self.assertEqual(committed, sorted(files))
        for name, text in files.items():
            with self.subTest(name=name):
                self.assertEqual((mc.MC_DIR / name).read_text(), text)


class SelectionCommands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        here = Path(temp.name)
        self.mc_dir = here / "mc"
        self.records = here / "records"
        self.records.mkdir()
        self.detector = here / "detector.spice"
        self.detector.write_text("* test detector\n")
        grid = mc.load_report(GRID)
        grid["environment"]["netlist_closure"] = [{"sha256": mc.sha256(self.detector)}]
        grid_dir = here / "corners" / mc.DETERMINISTIC_RECORD
        grid_dir.mkdir(parents=True)
        (grid_dir / "grid.report.json").write_text(json.dumps(grid))
        patch = mock.patch.multiple(mc, HERE=here, MC_DIR=self.mc_dir, DETECTOR=self.detector)
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(self.command("select", "--tie-tol", "1e-6"), (0, ""))

    @staticmethod
    def command(*args):
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
            return mc.main(list(args)), err.getvalue()

    def assert_selection_refused(self, reason):
        before = {p: p.read_bytes() for p in self.mc_dir.iterdir()}
        for args in (("requests",), ("requests", "--check"), ("grade", "test-record")):
            with self.subTest(args=args):
                code, error = self.command(*args)
                self.assertEqual(code, 1)
                self.assertIn(reason, error)
        self.assertEqual({p: p.read_bytes() for p in self.mc_dir.iterdir()}, before)
        self.assertEqual(list(self.records.iterdir()), [])

    def test_changed_detector_refused_before_requests_or_grade(self):
        self.detector.write_text("* changed detector\n")
        self.assert_selection_refused("re-run the grid")

    def test_edited_selection_refused_on_matching_detector(self):
        path = self.mc_dir / "selection.json"
        saved = mc.load_report(path)
        saved["joint"].pop()
        path.write_text(mc.selection_text(saved))
        self.assert_selection_refused("selection.json differs")

    def test_verified_selection_can_generate_check_and_grade_with_its_own_tolerance(self):
        self.assertEqual(self.command("requests"), (0, ""))
        self.assertEqual(self.command("requests", "--check"), (0, ""))
        self.assertEqual(self.command("grade", "test-record", "--klt-yield", "true yield"), (0, ""))
        self.assertIn("**Status**: error", (self.records / "test-record.md").read_text())

    def test_grade_refuses_a_request_that_differs_from_the_generator(self):
        self.assertEqual(self.command("requests"), (0, ""))
        path = next(self.mc_dir.glob("*.request.json"))
        req = mc.load_report(path)
        req["measurements"][0]["limits"]["max"] = 1.50
        path.write_text(json.dumps(req))
        for args in (("requests", "--check"), ("grade", "test-record")):
            code, error = self.command(*args)
            self.assertEqual(code, 1)
            self.assertIn(path.name, error)
        self.assertEqual(list(self.records.iterdir()), [])


class Requests(unittest.TestCase):
    def test_runs_seeds_and_pairing(self):
        runs = mc.runs(SELECTION)
        names = [r["name"] for r in runs]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sum(r["mode"] == "fixed" for r in runs), 30)
        self.assertEqual(sum(r["mode"] == "joint" for r in runs), 6)
        self.assertEqual(sum(r["mode"] == "global" for r in runs), 6)
        self.assertEqual(sum(r["mode"] == "repeat" for r in runs), 2)
        seeds = [r["seed"] for r in runs if r["mode"] in ("fixed", "joint")]
        self.assertEqual(len(seeds), len(set(seeds)))
        self.assertTrue(all(s + mc.SAMPLES - 1 < 2147483647 for s in seeds))
        by_name = {r["name"]: r for r in runs}
        for r in runs:
            if r["mode"] == "global":
                joint = by_name[r["name"].replace("global_", "joint_", 1)]
                self.assertEqual((r["seed"], r["n"]), (joint["seed"], joint["n"]))
        repeat = by_name["repeat_m1_125c_5p5v"]
        self.assertEqual(repeat["seed"], by_name["joint_m1_125c_5p5v"]["seed"] + mc.REPEAT_INDEX)

    def test_fixed_corner_runs_the_normal_sections_with_mismatch_only(self):
        run = next(r for r in mc.runs(SELECTION) if r["name"] == "fixed_m1_fs_n40c_4p5v")
        req = mc.mc_request(run)
        self.assertEqual(req["corners"]["process"], [mc.bench.CORNERS["fs"].as_bundle()])
        self.assertEqual(req["monte_carlo"], {"n": 300, "seed": run["seed"], "vary": "mismatch",
                                              "seed_mode": "sequential", "mismatch_scale": 1})
        self.assertEqual(req["netlist"], "../tb_mc_fixed.spice")
        self.assertEqual(req["options"]["require_pdk_match"], True)
        self.assertEqual(req["models"]["pdk_expect"]["stamp_sha256"], mc.PDK_STAMP_SHA256)

    def test_joint_and_replay_differ_only_in_the_mismatch_switch(self):
        runs = {r["name"]: r for r in mc.runs(SELECTION)}
        joint = mc.mc_request(runs["joint_u10_125c_5v"])
        glob = mc.mc_request(runs["global_u10_125c_5v"])
        self.assertEqual(joint["corners"]["process"][0]["sections"], mc.STATISTICAL_SECTIONS)
        self.assertEqual(joint["netlist"], glob["netlist"])
        self.assertEqual((joint["monte_carlo"]["mismatch_scale"], glob["monte_carlo"]["mismatch_scale"]), (1, 0))
        self.assertEqual(joint["monte_carlo"]["seed"], glob["monte_carlo"]["seed"])
        self.assertNotIn("limits", next(m for m in joint["measurements"] if m["name"] == "ratio"))
        self.assertEqual(next(m for m in glob["measurements"] if m["name"] == "ratio")["limits"],
                         {"min": 0.92, "max": 1.08})
        self.assertIn("vth0_n", {m["name"] for m in joint["analysis_steps"][0]["measurements"]})

    def test_derived_measurements_carry_the_active_limits(self):
        req = mc.mc_request(mc.runs(SELECTION)[0])
        limits = {m["name"]: m.get("limits") for m in req["measurements"]}
        self.assertEqual(limits["rise"], {"min": 0.75, "max": 1.25})
        self.assertEqual(limits["hyst"], {"min": 0.30})
        self.assertEqual(limits["vrf"], {"min": 0.90, "max": 1.10})
        up = next(s for s in req["analysis_steps"] if s["name"] == "up")
        self.assertEqual(next(m for m in up["measurements"] if m["name"] == "start")["limits"], {"max": 0.5})
        self.assertEqual(len(req["analysis_steps"]), 2)

    def test_repeat_is_one_seed_of_its_population(self):
        run = next(r for r in mc.runs(SELECTION) if r["name"] == "repeat_u10_tt_n40c_4p5v")
        req = mc.mc_request(run)
        self.assertEqual((req["monte_carlo"]["n"], req["netlist"]), (1, "../tb_mc_fixed.spice"))
        self.assertEqual(run["seed"], 110000 + mc.REPEAT_INDEX)


class Grading(unittest.TestCase):
    def test_every_sample_must_pass_and_nothing_is_dropped(self):
        rows = [_row(1, 1.0, 0.4, 1.0, 0.001), _row(2, 1.3, 0.4, 1.0, 0.002), _row(3, None, None, None, None)]
        rows[1]["fails"] = ["rise"]
        rows[2]["errors"] = ["rise", "hyst"]
        p = mc.population(rows)
        self.assertEqual((p["count"], p["passes"], p["failed"], p["errored"]), (3, 1, 1, 1))
        self.assertFalse(p["pass"])
        self.assertAlmostEqual(p["worst_rise_error"], 0.3)
        self.assertEqual(p["min_hyst"], 0.4)

    def test_clean_population_passes_and_reports_factors(self):
        rows = [_row(s, 1.0 + 0.01 * s, 0.36, 0.99 + 0.001 * s, 0.001 * s) for s in range(1, 6)]
        p = mc.population(rows, {s: 0.99 for s in range(1, 6)})
        self.assertTrue(p["pass"])
        self.assertTrue(p["three_sigma_inside"])
        self.assertTrue(p["mlocal_inside"] and p["mglobal_inside"])
        self.assertAlmostEqual(p["mlocal"]["max"], 1 + 0.005 / 0.99, places=6)
        self.assertEqual(p["draw_held"], 0.0)

    def test_m_local_outside_its_allocation_is_reported_not_a_miss(self):
        rows = [_row(s, 1.0, 0.4, 1.06, 0.001) for s in range(1, 4)]
        p = mc.population(rows, {s: 1.0 for s in range(1, 4)})
        self.assertTrue(p["pass"])
        self.assertFalse(p["mlocal_inside"])

    def test_paired_replay_uses_only_matching_globals(self):
        g = lambda v: {"up.vth0_n": v, "up.vth0_p": 0.2, "up.rsh_ppolyf": 3.0, "up.rsh_pplus": 4.0}  # noqa: E731
        joint = [_row(1, 1.0, 0.4, 1.0, 0.001, **g(0.1)), _row(2, 1.0, 0.4, 1.0, 0.001, **g(0.2)), _row(3, 1.0, 0.4, 1.0, 0.001, **g(0.3))]
        glob = [_row(1, 1.0, 0.4, 0.98, 0.0, **g(0.1 + 1e-12)), _row(2, 1.0, 0.4, 0.98, 0.0, **g(0.2001)),
                _row(3, 1.0, 0.4, 0.98, 0.0, **g(0.3))]
        paired, differ = mc.replay_globals(joint, glob)
        self.assertEqual(sorted(paired), [1, 3])
        self.assertEqual(differ, 1)

    def test_fixed_corner_m_global_is_the_deterministic_point(self):
        run = next(r for r in mc.runs(SELECTION) if r["name"] == "fixed_u10_fs_125c_5p5v")
        det = mc.deterministic_mglobal(run, mc.load_report(GRID))
        self.assertAlmostEqual(det[run["seed"]], 0.9319, places=3)

    def test_replay_tolerance_is_stated_before_the_comparison(self):
        first = _row(7, 1.0, 0.4, 1.0, 0.001, **{"up.vth0_n": 0.1})
        again = _row(7, 1.0 + 5e-7, 0.4, 1.0, 0.001 + 5e-7, **{"up.vth0_n": 0.1 * (1 + 5e-10)})
        lines = mc.repeat_check({"rows": [first]}, {"rows": [again], "run": {"seed": 7}})
        self.assertEqual(len(lines), 4)
        self.assertTrue(all("within" in line for line in lines), lines)
        lines = mc.repeat_check({"rows": [first]}, {"rows": [_row(7, 1.1, 0.4, 1.0, 0.001, **{"up.vth0_n": 0.1})], "run": {"seed": 7}})
        self.assertTrue(any("EXCEEDS" in line for line in lines))

    def test_record_says_so_when_nothing_ran(self):
        runs = mc.runs(SELECTION)[:1]
        graded = [{"run": runs[0], "status": "missing", "population": None}]
        for jobs, state in (({}, "unknown"), ({runs[0]["name"]: {"job_id": "klt-sim-x", "state": "pending"}}, "pending")):
            with self.subTest(jobs=jobs):
                text = mc.record_text("r", SELECTION, graded, jobs, "klt t")
                self.assertIn("**Status**: error", text)
                self.assertIn("No statistical result", text)
                self.assertIn(f"| {state} |", text)
                self.assertIn("1 required run(s) have no report", text)
                for claim in ("fleet accepted", "batch_no_capacity", "stay queued", "not submitted to the fleet"):
                    self.assertNotIn(claim, text)


def _graded_set(n=mc.REPEAT_INDEX + 3):
    """A complete, clean set of graded runs: one fixed, one joint, its replay, both repeats."""
    names = ("fixed_u10_tt_n40c_4p5v", "joint_m1_125c_5p5v", "global_m1_125c_5p5v",
             "repeat_u10_tt_n40c_4p5v", "repeat_m1_125c_5p5v")
    by_name = {r["name"]: r for r in mc.runs(SELECTION)}
    out = []
    for name in names:
        run = by_name[name]
        count = 1 if run["mode"] == "repeat" else n
        first = run["seed"]
        switches = mc.SWITCHES["joint" if name == "repeat_m1_125c_5p5v" else "fixed" if run["mode"] == "repeat" else run["mode"]]
        rows = []
        for k in range(count):
            seed = first + k
            offset = seed % 1000      # the same seed draws the same devices
            rows.append(_row(seed, 1.0, 0.4, 1.0, 0.001 * (offset + 1) * switches[1],
                             **{"up.sw_global": switches[0], "up.sw_mismatch": switches[1]}))
        mglobal = {r["seed"]: 1.0 for r in rows} if run["mode"] in ("fixed", "joint") else None
        entry = {"run": run, "status": "graded", "rows": rows, "population": mc.population(rows, mglobal), "yield": None}
        if run["mode"] != "repeat":
            entry["yield_problems"] = []
        out.append(entry)
    return out


def _status(graded):
    text = mc.record_text("r", SELECTION, graded, {}, "klt t")
    return text.split("**Status**: ")[1].split("\n")[0], text


class Verdict(unittest.TestCase):
    def assert_error(self, graded, reason):
        status, text = _status(graded)
        self.assertEqual(status, "error")
        self.assertIn(reason, text)
        self.assertNotIn("Every graded population passed", text)

    def test_complete_clean_set_passes(self):
        status, text = _status(_graded_set())
        self.assertEqual(status, "pass", text)
        self.assertIn("varies in every one of them", text)
        self.assertIn("within", text)
        self.assertNotIn("no complete pair", text)

    def test_draw_not_held_is_an_error(self):
        graded = _graded_set()
        graded[0]["rows"][0]["values"]["dn.gdiff"] = 0.5
        graded[0]["population"] = mc.population(graded[0]["rows"])
        self.assert_error(graded, "draw was not held")

    def test_mismatch_not_acting_is_an_error_and_is_not_claimed(self):
        graded = _graded_set()
        for row in graded[0]["rows"]:
            row["values"]["up.gdiff"] = row["values"]["dn.gdiff"] = 0.0
        graded[0]["population"] = mc.population(graded[0]["rows"])
        self.assert_error(graded, "mismatch is not acting")
        self.assertNotIn("varies in every one of them", _status(graded)[1])

    def test_wrong_switch_read_back_is_an_error(self):
        graded = _graded_set()
        graded[1]["population"]["switches"] = [(0.0, 1.0)]
        self.assert_error(graded, "switches read back")

    def test_unpaired_joint_sample_is_an_error(self):
        graded = _graded_set()
        graded[1]["globals_differ"] = 1
        self.assert_error(graded, "different globals")

    def test_missing_repeat_is_an_error(self):
        graded = _graded_set()
        graded[3] = {"run": graded[3]["run"], "status": "missing", "population": None, "yield": None}
        self.assert_error(graded, "1 required run(s)")

    def test_repeat_beyond_tolerance_is_an_error(self):
        graded = _graded_set()
        graded[3]["rows"][0]["values"]["rise"] = 1.1
        self.assert_error(graded, "does not repeat")

    def test_klt_yield_failure_is_an_error(self):
        graded = _graded_set()
        graded[0]["yield_problems"] = ["klt yield exited 1: no message"]
        self.assert_error(graded, "klt yield exited 1")

    def test_failing_sample_is_a_fail_not_an_error(self):
        graded = _graded_set()
        graded[0]["rows"][1]["fails"] = ["rise"]
        graded[0]["population"] = mc.population(graded[0]["rows"])
        self.assertEqual(_status(graded)[0], "fail")

    def test_yield_problems(self):
        ok = {"exit_code": 0, "measurements": [{"name": "rise", "n": 3, "yield": {"empirical": {"estimate": 1.0}}}]}
        self.assertEqual(mc.yield_problems(ok, ("rise",), "y"), [])
        self.assertIn("no estimate for hyst", mc.yield_problems(ok, ("rise", "hyst"), "y")[0])
        bad = {"exit_code": 1, "error": {"message": "not installed"}}
        self.assertIn("exited 1", mc.yield_problems(bad, ("rise",), "y")[0])

    def test_grade_run_records_a_broken_klt_yield_and_grades_a_one_seed_repeat(self):
        runs = {r["name"]: r for r in mc.runs(SELECTION)}
        with tempfile.TemporaryDirectory() as d:
            for name, n in (("joint_m1_125c_5p5v", 3), ("repeat_m1_125c_5p5v", 1)):
                run = dict(runs[name], n=n)
                report = _report(run, [1.0] * n)
                g = mc.grade_run(run, report, ["false"], Path(d), {})
                self.assertEqual(g["status"], "graded")
                if name.startswith("joint"):
                    self.assertIn("exited 1", g["yield_problems"][0])
                else:
                    self.assertEqual(g["population"]["count"], 1)


class BindingAndSamples(unittest.TestCase):
    def setUp(self):
        self.run = dict(next(r for r in mc.runs(SELECTION) if r["name"] == "joint_m1_125c_5p5v"), n=3)

    def test_matching_report_is_read_seed_by_seed(self):
        report = _report(self.run, [0.9, 1.0, 1.1])
        mc.bind(report, self.run)
        rows = mc.samples(report, self.run)
        self.assertEqual([r["seed"] for r in rows], [self.run["seed"] + k for k in range(3)])
        self.assertTrue(mc.population(rows)["pass"])

    def test_request_identity_matches_klt_on_the_archived_grid(self):
        request = mc.load_report(mc.HERE / "testbench" / "grid.request.json")
        recorded = mc.load_report(GRID)["environment"]["request_identity"]
        self.assertEqual(mc.request_identity(request), recorded)

    def test_other_definition_with_same_deck_and_seeds_refused_before_yield(self):
        for change in ("limit", "sweep", "setting", "expression", "missing identity"):
            with self.subTest(change=change):
                req = mc.mc_request(self.run)
                if change == "limit":
                    req["measurements"][0]["limits"]["max"] = 1.50
                elif change == "sweep":
                    req["analysis_steps"][1]["analysis"]["args"] = "Iph 0.002 0 -1e-6"
                elif change == "setting":
                    req["analysis_steps"][0]["alter"]["Rset"] *= 2
                elif change == "expression":
                    req["measurements"][0]["expr"] = "1.0"
                report = _report(self.run, [1.0, 1.35, 1.0], request=req)
                if change == "missing identity":
                    del report["environment"]["request_identity"]
                with tempfile.TemporaryDirectory() as d, mock.patch.object(mc, "klt_yield") as grader:
                    with self.assertRaisesRegex(mc.InputError, "request_identity"):
                        mc.grade_run(self.run, report, [], Path(d), {})
                    grader.assert_not_called()

    def test_reported_yield_limits_must_match_even_with_matching_identity(self):
        report = _report(self.run, [1.0, 1.35, 1.0])
        next(m for m in report["measurements"] if m["name"] == "rise")["limits"]["max"] = 1.50
        with self.assertRaisesRegex(mc.InputError, "limits differ"):
            mc.bind(report, self.run)

    def test_every_seed_must_report_the_requested_condition_and_sections(self):
        for key, value in (("process", "ff"), ("temperature_c", -40), ("supply_v", {"vdd": 4.5}),
                           ("process_sections", ["typical"]), ("process_sections", None)):
            with self.subTest(key=key, value=value):
                report = _report(self.run, [1.0] * 3)
                if value is None:
                    del report["corners"][1][key]
                else:
                    report["corners"][1][key] = value
                with self.assertRaisesRegex(mc.InputError, "requested"):
                    mc.samples(report, self.run)

    def test_failed_rising_trip_counts_and_contributes_to_statistics(self):
        report = _report(self.run, [1.0, 1.35, 1.0])
        self.assertEqual(report["corners"][1]["status"], "fail")
        p = mc.population(mc.samples(report, self.run))
        self.assertEqual((p["passes"], p["failed"], p["errored"], p["misses"]), (2, 1, 0, ["rise"]))
        self.assertEqual(p["rise_error"]["n"], 3)
        self.assertAlmostEqual(p["worst_rise_error"], 0.35)

    def test_allocation_only_misses_are_measured_and_replay_remains_paired(self):
        replay = dict(self.run, mode="global")
        report = _report(replay, [1.0, 1.09, 1.0])
        self.assertEqual(report["corners"][1]["status"], "fail")  # 1.09 exceeds the replay ratio allocation
        joint_report = _report(self.run, [1.0] * 3)
        corner = joint_report["corners"][1]
        next(m for m in corner["measurements"] if m["name"] == "vrf").update(value=1.11, status="fail")
        corner["status"] = "fail"
        joint = mc.samples(joint_report, self.run)
        pairs, mismatched = mc.replay_globals(joint, mc.samples(report, replay))
        p = mc.population(joint, pairs)
        self.assertEqual((len(pairs), mismatched, p["passes"], p["errored"]), (3, 0, 3, 0))
        self.assertAlmostEqual(p["mglobal"]["max"], 1.09)
        self.assertAlmostEqual(p["mlocal"]["min"], 1 / 1.09)
        self.assertFalse(p["mglobal_inside"] or p["vrf_inside"])

    def test_failed_or_missing_sweep_and_inconclusive_measurement_remain_errors(self):
        for defect in ("step error", "missing step", "inconclusive", "unexplained corner failure"):
            with self.subTest(defect=defect):
                report = _report(self.run, [1.0] * 3)
                corner = report["corners"][1]
                if defect == "step error":
                    corner["steps"][1]["status"] = "error"
                elif defect == "missing step":
                    corner["steps"].pop()
                elif defect == "inconclusive":
                    corner["measurements"][0]["status"] = "inconclusive"
                else:
                    corner["status"] = "fail"
                p = mc.population(mc.samples(report, self.run))
                self.assertEqual((p["passes"], p["failed"], p["errored"]), (2, 0, 1))

    def test_zero_replay_ratio_is_recorded_and_cannot_normalize_the_joint_draw(self):
        replay = dict(self.run, mode="global")
        joint = mc.samples(_report(self.run, [1.0] * 3), self.run)
        pairs, _ = mc.replay_globals(joint, mc.samples(_report(replay, [1.0, 0.0, 1.0]), replay))
        p = mc.population(joint, pairs)
        self.assertEqual((p["mglobal"]["min"], p["mglobal"]["n"], p["mlocal"]["n"], p["unpaired"]), (0.0, 3, 2, 1))
        problems = mc.premise_failures([{"run": self.run, "status": "graded", "population": p}])
        self.assertIn("usable replay pair", " ".join(problems))

    def test_other_mismatch_scale_is_refused(self):
        report = _report(self.run, [0.9, 1.0, 1.1])
        report["environment"]["monte_carlo"]["mismatch_scale"] = 0
        with self.assertRaisesRegex(mc.InputError, "mismatch_scale"):
            mc.bind(report, self.run)

    def test_local_run_is_refused(self):
        report = _report(self.run, [0.9, 1.0, 1.1])
        report["environment"]["remote"] = {}
        with self.assertRaisesRegex(mc.InputError, "not a fleet run"):
            mc.bind(report, self.run)

    def test_other_pdk_stamp_is_refused(self):
        report = _report(self.run, [0.9, 1.0, 1.1])
        report["environment"]["remote"]["worker_environment"]["pdk"]["stamp_sha256"] = "0" * 64
        with self.assertRaisesRegex(mc.InputError, "PDK stamp"):
            mc.bind(report, self.run)

    def test_missing_or_extra_seeds_are_refused(self):
        report = _report(self.run, [0.9, 1.0, 1.1])
        report["corners"].pop()
        with self.assertRaisesRegex(mc.InputError, "fixed list"):
            mc.samples(report, self.run)

    def test_ambiguous_measurement_refused_before_it_can_count_twice_in_yield(self):
        report = _report(self.run, [1.0] * 3)
        measurements = report["corners"][1]["measurements"]
        measurements.append(next(m for m in measurements if m["name"] == "rise"))
        with self.assertRaisesRegex(mc.InputError, "duplicate measurements"):
            mc.samples(report, self.run)

    def test_a_sample_without_a_trip_is_an_error_not_a_pass(self):
        report = _report(self.run, [0.9, None, 1.1])
        rows = mc.samples(report, self.run)
        p = mc.population(rows)
        self.assertEqual((p["errored"], p["passes"], p["pass"]), (1, 2, False))

    def test_grade_run_without_a_report_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            g = mc.grade_run(self.run, None, ["klt", "yield"], Path(d), {})
        self.assertEqual(g["status"], "missing")
        self.assertIsNone(g["population"])


class CommittedRecord(unittest.TestCase):
    """Every committed statistical record states a verdict and names its grader."""

    RECORDS = sorted(p for p in mc.HERE.glob("records/*.md") if "statistical runs" in p.read_text())

    def test_records_carry_a_status(self):
        self.assertTrue(self.RECORDS, "no statistical record found")
        for path in self.RECORDS:
            with self.subTest(record=path.name):
                text = path.read_text()
                self.assertRegex(text, r"(?m)^\*\*Status\*\*: (pass|fail|error)$")
                self.assertIn("klt yield", text)


if __name__ == "__main__":
    unittest.main()

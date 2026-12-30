"""tb_threshold statistical runs (target-spec row 2, record 0002).

The deterministic grid (``bench.py``) selects the conditions; ``klt sim``
does the sampling, one Monte Carlo request per population and condition::

    python3 -m sim.tb_threshold.mc select [--tie-tol T] [--check]  # testbench/mc/selection.json
    python3 -m sim.tb_threshold.mc requests [--check]             # testbench/mc/*.request.json
    python3 -m sim.tb_threshold.mc grade <record-id>              # records/<record-id>.md

``select`` derives, per setting, corner and active limit, the supply and
temperature with the smallest margin in the deterministic record, keeping
every point tied within a stated tolerance. ``requests`` writes one request
per run with its seed list fixed beforehand. ``grade`` reads the fleet
reports under ``corners/<record-id>/``, grades each population and condition
with ``klt yield``, pairs each joint draw with its global-only replay, and
writes the append-only record. See ``sim/README.md`` for the commands.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from sim.mc_model_check.generate import PDK_STAMP_SHA256, pdk_stamp  # noqa: E402
from sim.tb_threshold import bench  # noqa: E402

DETERMINISTIC_RECORD = "20261229-092817-21146d8"
DETECTOR = ROOT / "design" / "gf180_nuclear_event_detector.spice"
MC_DIR = HERE / "testbench" / "mc"

SAMPLES = 300
#: Seed lists are fixed here: run *i* of :func:`runs` draws seeds
#: ``SEED_BASE + SEED_STEP*i + k`` for ``k`` in ``0..SAMPLES-1``.
SEED_BASE = 110_000
SEED_STEP = 1000
REPEAT_INDEX = 17          # the one seed replayed with the same deck

#: The tie tolerance equals the graded sweep step: the deterministic trips are
#: resolved to one step, so margins closer than that are not distinguishable
#: and every tied point is sampled. ``select`` states it in the selection.
TIE_TOLERANCE = bench.STEPS["fine"]

#: Active limit tag -> (derived key, bound, +1 floor / -1 ceiling)
ACTIVE_LIMITS = (
    ("lo", "rise", bench.ACCURACY[0], 1),
    ("hi", "rise", bench.ACCURACY[1], -1),
    ("hy", "hyst", bench.HYSTERESIS_MIN, 1),
)
MLocal_BAND = (0.95, 1.05)  # record 0002 allocation for M_local

NETLISTS = {"fixed": "tb_mc_fixed.spice", "joint": "tb_mc_joint.spice", "global": "tb_mc_joint.spice"}
STATISTICAL_SECTIONS = ["statistical", "res_statistical", "mimcap_statistical", "diode_typical"]
FIXED_VARIATION, JOINT_VARIATION, GLOBAL_VARIATION = "mismatch", "both", "process"

#: Numerical tolerances, stated before any comparison is made.
TOLERANCE = {
    "witness_v": 1e-6,      # canary gate difference, between sweeps and between replays
    "global_rel": 1e-9,     # probed global parameters, joint draw against its replay
    "trip_ratio": 1e-6,     # rise and hysteresis, one seed replayed with the same deck
}

NGSPICE_INIT = ["set numdgt=12", "set measureprec=12"]
OPTIONS = {
    "timeout_s": 600,
    "keep_artifacts": False,
    "require_pdk_match": True,
    "ngspice_init": NGSPICE_INIT,
    "summarise_coverage": True,
}
BATCH = {"job_timeout_s": 3600, "capacity_wait_s": 600}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_report(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as f:
            return json.load(f)
    return json.loads(path.read_text())


# ---------------------------------------------------------------- selection

def tied_worst(rows, key: str, bound: float, sense: int, tie: float):
    """``(margin, value, [points])`` of the smallest margin, ties within ``tie``.

    A point with no value has no margin and is returned as ``(None, None,
    [missing])`` so the selection refuses it.
    """
    missing = [p for p, d in rows if d[key] is None]
    if missing:
        return None, None, missing
    margins = sorted((sense * (d[key] - bound), d[key], p) for p, d in rows)
    low = margins[0][0]
    tied = [m for m in margins if m[0] - low <= tie]
    return low, tied[0][1], [m[2] for m in tied]


def select(report: dict, tie: float = TIE_TOLERANCE) -> dict:
    """Sample conditions per setting, corner and active limit from a grid report."""
    if type(tie) not in (int, float) or not math.isfinite(tie) or tie < 0:
        raise ValueError("tie tolerance must be a finite nonnegative number")
    graded = bench.grade_grid(report)
    closure = {e.get("sha256") for e in report["environment"].get("netlist_closure") or []}
    detector_sha = sha256(DETECTOR)
    if detector_sha not in closure:
        raise ValueError("the detector netlist is not the one the deterministic record ran; re-run the grid first")
    fixed, joint = [], []
    for label, rows in graded.items():
        joint_points: dict[tuple, list[str]] = {}
        for proc in bench.PROCESSES:
            chosen: dict[tuple, list[str]] = {}
            for tag, key, bound, sense in ACTIVE_LIMITS:
                margin, _, points = tied_worst([r for r in rows if r[0][0] == proc], key, bound, sense, tie)
                if margin is None:
                    raise ValueError(f"{label} {proc} {tag}: no value at {points}")
                for p in points:
                    chosen.setdefault(p, []).append(tag)
            for (corner, temp, supply), tags in sorted(chosen.items()):
                fixed.append({"setting": label, "corner": corner, "temperature_c": temp,
                              "supply_v": supply, "limits": tags})
                joint_points.setdefault((temp, supply), []).extend(f"{corner}:{tag}" for tag in tags)
        for (temp, supply), who in sorted(joint_points.items()):
            joint.append({"setting": label, "temperature_c": temp, "supply_v": supply, "selected_by": who})
    return {
        "deterministic_record": DETERMINISTIC_RECORD,
        "detector_sha256": detector_sha,
        "tie_tolerance": tie,
        "tie_reason": ("the deterministic trips are resolved to one graded sweep step, so margins "
                       "closer than that step are not distinguishable and every tied point is sampled"
                       if tie == TIE_TOLERANCE else "explicit tie tolerance supplied to select"),
        "fixed": fixed,
        "joint": joint,
    }


# ----------------------------------------------------------------- requests

def run_name(mode: str, setting: str, temp, supply, corner=None, repeat=False) -> str:
    parts = [mode if not repeat else "repeat", setting]
    if corner:
        parts.append(corner)
    parts += [f"{float(temp):g}c".replace("-", "n"), f"{float(supply):g}".replace(".", "p") + "v"]
    return "_".join(parts)


def runs(selection: dict) -> list[dict]:
    """Every run of the record in a fixed order, each with its base seed."""
    out = []
    for r in selection["fixed"]:
        out.append(dict(r, mode="fixed", name=run_name("fixed", r["setting"], r["temperature_c"], r["supply_v"], r["corner"])))
    for r in selection["joint"]:
        out.append(dict(r, mode="joint", name=run_name("joint", r["setting"], r["temperature_c"], r["supply_v"])))
    for i, r in enumerate(out):
        r["seed"] = SEED_BASE + SEED_STEP * i
        r["n"] = SAMPLES
    for r in [x for x in out if x["mode"] == "joint"]:
        out.append(dict(r, mode="global", name=run_name("global", r["setting"], r["temperature_c"], r["supply_v"])))
    repeats = [x for x in out if x["mode"] in ("fixed", "joint")]
    for r in (repeats[0], repeats[-1]):
        out.append(dict(r, mode="repeat", name=run_name(r["mode"], r["setting"], r["temperature_c"], r["supply_v"],
                                                        r.get("corner"), repeat=True),
                        seed=r["seed"] + REPEAT_INDEX, n=1))
    return out


def sweeps(r_set: float, i_set: float, probes: bool) -> tuple[list[dict], list[dict]]:
    """The two DC sweeps of one setting and the derived measurements over them."""
    top, step = bench.SWEEP_TOP * i_set, bench.STEPS["fine"] * i_set
    up = {
        "name": "up",
        "analysis": {"kind": "dc", "args": f"Iph 0 {bench._num(top)} {bench._num(step)}"},
        "alter": {"Rset": r_set},
        "measurements": [
            {"name": "irise", "unit": "A", "spice": ".meas dc irise when v(ntrig)=0.5 rise=1"},
            {"name": "vr", "unit": "V", "spice": ".meas dc vr find v(rset) when v(ntrig)=0.5 rise=1"},
            {"name": "vref", "unit": "V", "spice": ".meas dc vref find v(xdut.vref) when v(ntrig)=0.5 rise=1"},
            {"name": "start", "unit": "V", "limits": {"max": 0.5}, "spice": ".meas dc start find v(ntrig) at=0"},
            {"name": "gdiff", "unit": "V", "expr": "v(g1)[0]-v(g2)[0]"},
            {"name": "sw_global", "unit": "V", "expr": "v(swg)[0]"},
            {"name": "sw_mismatch", "unit": "V", "expr": "v(swm)[0]"},
        ],
    }
    if probes:
        up["measurements"] += [
            {"name": "vth0_n", "unit": "V", "expr": "v(nvth0n)[0]"},
            {"name": "vth0_p", "unit": "V", "expr": "v(nvth0p)[0]"},
            {"name": "rsh_ppolyf", "unit": "ohm/sq", "expr": "v(nrshp)[0]"},
            {"name": "rsh_pplus", "unit": "ohm/sq", "expr": "v(nrshu)[0]"},
        ]
    dn = {
        "name": "dn",
        "analysis": {"kind": "dc", "args": f"Iph {bench._num(top)} 0 {bench._num(-step)}"},
        "alter": {"Rset": r_set},
        "measurements": [
            {"name": "ifall", "unit": "A", "spice": ".meas dc ifall when v(ntrig)=0.5 fall=1"},
            {"name": "gdiff", "unit": "V", "expr": "v(g1)[0]-v(g2)[0]"},
        ],
    }
    derived = [
        {"name": "rise", "unit": "ratio", "expr": f"up.irise / {bench._num(i_set)}",
         "limits": {"min": bench.ACCURACY[0], "max": bench.ACCURACY[1]}},
        {"name": "hyst", "unit": "ratio", "expr": f"(up.irise - dn.ifall) / {bench._num(i_set)}",
         "limits": {"min": bench.HYSTERESIS_MIN}},
        {"name": "vrf", "unit": "ratio", "expr": "up.vr", "limits": {"min": bench.VR_BAND[0], "max": bench.VR_BAND[1]}},
    ]
    return [up, dn], derived


def mc_request(run: dict) -> dict:
    """The ``klt sim`` request of one run: one population at one condition."""
    r_set, i_set = bench.SETTINGS[run["setting"]]
    mode = run["mode"]
    probes = mode in ("joint", "global") or (mode == "repeat" and not run.get("corner"))
    steps, derived = sweeps(r_set, i_set, probes)
    if mode == "global":
        derived.append({"name": "ratio", "unit": "ratio", "expr": f"up.irise / (up.vr / {bench._num(r_set)})",
                        "limits": {"min": bench.MGLOBAL_BAND[0], "max": bench.MGLOBAL_BAND[1]}})
    else:
        derived.append({"name": "ratio", "unit": "ratio", "expr": f"up.irise / (up.vr / {bench._num(r_set)})"})
    if run.get("corner"):
        process = [bench.CORNERS[run["corner"]].as_bundle()]
    else:
        process = [{"name": "joint", "sections": STATISTICAL_SECTIONS}]
    scale = 0 if mode == "global" else 1
    population = mode if mode != "repeat" else ("joint" if probes else "fixed")
    vary = {"fixed": FIXED_VARIATION, "joint": JOINT_VARIATION, "global": GLOBAL_VARIATION}[population]
    return {
        "netlist": f"../{NETLISTS[population]}",
        "engine": "ngspice",
        "models": {
            "pdk": "gf180mcuD",
            "lib": bench.MODEL_LIB,
            "param_file": bench.PARAM_FILE,
            "pdk_expect": {"stamp_sha256": PDK_STAMP_SHA256},
        },
        "corners": {"process": process, "temperature_c": [run["temperature_c"]],
                    "supply_v": {"vdd": [run["supply_v"]]}},
        "monte_carlo": {"n": run["n"], "seed": run["seed"], "vary": vary,
                        "seed_mode": "sequential", "mismatch_scale": scale},
        "analysis_steps": steps,
        "measurements": derived,
        "options": OPTIONS,
        "batch": BATCH,
    }


def selection_text(selection: dict) -> str:
    return json.dumps(selection, indent=2) + "\n"


def request_files(selection: dict) -> dict[str, str]:
    return {f"{r['name']}.request.json": json.dumps(mc_request(r), indent=2) + "\n" for r in runs(selection)}


# ------------------------------------------------------------------ grading

GLOBALS = ("vth0_n", "vth0_p", "rsh_ppolyf", "rsh_pplus")
#: ``klt yield`` confidence: a two-sided 90 % Clopper-Pearson interval whose
#: lower endpoint is the one-sided 95 % bound record 0002 cites for 300 passes.
YIELD_CONFIDENCE = "0.90"
KLT_YIELD = ["klt", "yield"]
#: A missed factor allocation is recorded separately from the trip verdict (decision 0002).
TRIP_CHECKS = ("up.start", "rise", "hyst")
#: ``klt yield`` must report an estimate for each of these on every population.
GRADED_BY_YIELD = ("rise", "hyst", "vrf")
#: ``(sw_stat_global, sw_stat_mismatch)`` each population must read back.
SWITCHES = {"fixed": (0.0, 1.0), "joint": (1.0, 1.0), "global": (1.0, 0.0)}


class InputError(Exception):
    """A report is missing or is not the run this grader grades."""


def request_identity(request: dict) -> str:
    """KLT's environment.request_identity for the simulation definition.

    Match klayout_tools.sim_netlist_identity without requiring KLT to read a
    record. KLT checks corner coordinates and model sections separately.
    """
    definition = {k: v for k, v in request.items() if k not in ("corners", "exclude", "backend", "remote", "batch")}
    options = dict(definition.pop("options", {}))
    options.pop("require_pdk_match", None)
    if options:
        definition["options"] = options
    if "measurements" in definition:
        definition["measurements"] = [{k: v for k, v in m.items() if k != "on_unreached"}
                                      for m in definition["measurements"]]
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


def measurement_limits(request: dict) -> dict:
    """The names and bounds KLT flattens into the report's measurement rollup."""
    limits = {f"{step['name']}.{m['name']}": m.get("limits")
              for step in request["analysis_steps"] for m in step["measurements"]}
    limits.update({m["name"]: m.get("limits") for m in request["measurements"]})
    return limits


def bind(report: dict, run: dict) -> dict:
    """Return the request after verifying the fleet report and every sample's condition."""
    env = report.get("environment") or {}
    request = mc_request(run)
    if env.get("request_identity") != request_identity(request):
        raise InputError("request_identity does not match the requested simulation definition")
    rollup = report.get("measurements") or []
    reported_limits = {m["name"]: m.get("limits") for m in rollup}
    if len(rollup) != len(reported_limits) or reported_limits != measurement_limits(request):
        raise InputError("report measurement names or limits differ from the request")
    netlist = HERE / "testbench" / Path(request["netlist"]).name
    if env.get("netlist_sha256") != sha256(netlist):
        raise InputError(f"netlist digest is not that of {netlist.name}")
    closure = {e.get("sha256") for e in env.get("netlist_closure") or []}
    for path in (HERE / "testbench" / "tb_mc_body.spice", DETECTOR):
        if sha256(path) not in closure:
            raise InputError(f"netlist closure does not hold the committed {path.name}")
    wanted = request["monte_carlo"]
    seen = env.get("monte_carlo") or {}
    for key in ("n", "seed", "vary", "seed_mode", "mismatch_scale"):
        if seen.get(key) != wanted[key]:
            raise InputError(f"monte_carlo.{key} is {seen.get(key)!r}, not {wanted[key]!r}")
    worker = (env.get("remote") or {}).get("worker_environment") or {}
    pdk = worker.get("pdk") or {}
    if not (env.get("remote") or {}).get("job_id"):
        raise InputError("report names no batch job; it is not a fleet run")
    if pdk.get("stamp_scheme") != "sources-sha256" or pdk.get("stamp_sha256") != PDK_STAMP_SHA256:
        raise InputError(f"worker PDK stamp {pdk.get('stamp_scheme')} {pdk.get('stamp_sha256')!r} is not the pin")
    corners = report.get("corners") or []
    if not corners:
        raise InputError("report holds no samples")
    process = request["corners"]["process"][0]
    for c in corners:
        seed = (c.get("monte_carlo") or {}).get("seed")
        supply = c.get("supply_v")
        rails = supply if isinstance(supply, dict) else {"vdd": supply}
        if (c.get("process") != process["name"] or c.get("temperature_c") != run["temperature_c"]
                or rails != {"vdd": run["supply_v"]}):
            raise InputError(f"seed {seed} is not at the requested process, temperature and supply")
        if c.get("process_sections") != process["sections"]:
            raise InputError(f"seed {seed} does not report the requested process sections")
    return request


def samples(report: dict, run: dict) -> list[dict]:
    """One row per sample, in seed order; anything incomplete is kept and flagged."""
    request = bind(report, run)
    limits = measurement_limits(request)
    rows = {}
    for c in report.get("corners") or []:
        draw = c.get("monte_carlo") or {}
        seed = draw.get("seed")
        if not isinstance(seed, int) or seed in rows:
            raise InputError(f"corner row is not a distinct Monte Carlo sample: seed {seed!r}")
        measurements = c.get("measurements") or []
        values = {m["name"]: m for m in measurements}
        if len(values) != len(measurements):
            raise InputError(f"seed {seed} has duplicate measurements")
        steps = {s.get("name"): s.get("status") for s in c.get("steps") or []}
        row = {"seed": seed, "index": draw.get("sample_index"), "status": c.get("status"),
               "errors": [s["name"] for s in request["analysis_steps"] if steps.get(s["name"]) != "ok"],
               "fails": [], "values": {}}
        measured_misses = []
        for name, bounds in limits.items():
            m = values.get(name, {})
            value = m.get("value")
            row["values"][name] = value
            if type(value) not in (int, float) or not math.isfinite(value) or m.get("status") not in ("pass", "fail"):
                row["errors"].append(name)
            elif bounds and (m["status"] == "fail" or value < bounds.get("min", -math.inf)
                             or value > bounds.get("max", math.inf)):
                measured_misses.append(name)
        row["fails"] = [name for name in measured_misses if name in TRIP_CHECKS]
        status = row["status"]
        if status not in ("pass", "fail") or (status == "fail" and not measured_misses):
            row["errors"].append(f"corner {status}")
        rows[seed] = row
    seeds = [run["seed"] + k for k in range(run["n"])]
    if sorted(rows) != seeds:
        missing = sorted(set(seeds) - set(rows))
        raise InputError(f"seeds are not the fixed list: missing {missing[:5]}, extra "
                         f"{sorted(set(rows) - set(seeds))[:5]}")
    out = [rows[s] for s in seeds]
    for k, row in enumerate(out):
        if row["index"] != k:
            raise InputError(f"seed {row['seed']} has sample_index {row['index']!r}, not {k}")
    return out


def statistics(values: list[float]) -> dict:
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return {"n": n, "mean": mean, "sigma": var ** 0.5, "min": min(values), "max": max(values)}


def population(rows: list[dict], mglobal: dict | None = None) -> dict:
    """Grade one population: every sample must pass; nothing is dropped.

    ``mglobal`` maps a seed to the mismatch-off transfer ratio of the same
    draw (the global-only replay, or the deterministic point for a fixed
    corner), which turns the sample's transfer ratio into ``M_local``.
    """
    ok = [r for r in rows if not r["errors"]]
    get = lambda name: [r["values"][name] for r in ok]  # noqa: E731
    out = {"count": len(rows), "errored": len(rows) - len(ok), "failed": sum(1 for r in ok if r["fails"]),
           "passes": sum(1 for r in ok if not r["fails"]),
           "misses": sorted({f for r in ok for f in r["fails"]})}
    out["pass"] = out["count"] > 0 and out["errored"] == 0 and out["failed"] == 0
    if ok:
        err = [r["values"]["rise"] - 1 for r in ok]
        out["worst_rise_error"] = max(abs(e) for e in err)
        out["min_hyst"] = min(get("hyst"))
        out["rise_error"] = statistics(err)
        lo, hi = out["rise_error"]["mean"] - 3 * out["rise_error"]["sigma"], out["rise_error"]["mean"] + 3 * out["rise_error"]["sigma"]
        out["three_sigma_inside"] = bench.ACCURACY[0] <= 1 + lo and 1 + hi <= bench.ACCURACY[1]
        out["hyst"] = statistics(get("hyst"))
        out["vrf"] = (min(get("vrf")), max(get("vrf")))
        out["vrf_inside"] = bench.VR_BAND[0] <= out["vrf"][0] and out["vrf"][1] <= bench.VR_BAND[1]
        out["witness"] = statistics(get("up.gdiff"))
        out["draw_held"] = max(abs(a - b) for a, b in zip(get("up.gdiff"), get("dn.gdiff")))
        out["switches"] = sorted({(r["values"]["up.sw_global"], r["values"]["up.sw_mismatch"]) for r in ok})
        ratios = {r["seed"]: r["values"]["ratio"] for r in ok}
        if mglobal is not None:
            matched = {s: mglobal[s] for s in ratios if mglobal.get(s) is not None}
            if matched:
                mg = list(matched.values())
                out["mglobal"] = statistics(mg)
                out["mglobal_inside"] = all(bench.MGLOBAL_BAND[0] <= v <= bench.MGLOBAL_BAND[1] for v in mg)
            # A measured zero is part of the global range but cannot normalize a joint draw.
            local = {s: ratios[s] / value for s, value in matched.items() if value != 0}
            out["unpaired"] = len(ratios) - len(local)
            if local:
                out["mlocal_values"] = local
                ml = list(local.values())
                out["mlocal"] = statistics(ml)
                out["mlocal_inside"] = all(MLocal_BAND[0] <= v <= MLocal_BAND[1] for v in ml)
    return out


def replay_globals(joint: list[dict], glob: list[dict]) -> tuple[dict, int]:
    """``{seed: mismatch-off ratio}`` for the pairs whose globals match, and the count that do not."""
    by_seed = {r["seed"]: r for r in glob if not r["errors"]}
    paired, mismatched = {}, 0
    for r in joint:
        if r["errors"] or r["seed"] not in by_seed:
            continue
        g = by_seed[r["seed"]]
        if all(abs(r["values"][f"up.{k}"] - g["values"][f"up.{k}"]) <= TOLERANCE["global_rel"] * max(1.0, abs(g["values"][f"up.{k}"])) for k in GLOBALS):
            paired[r["seed"]] = g["values"]["ratio"]
        else:
            mismatched += 1
    return paired, mismatched


def deterministic_mglobal(run: dict, grid: dict) -> dict:
    """The mismatch-off transfer ratio of a fixed corner: the deterministic point itself."""
    for c in grid["corners"]:
        if bench.point_of(c) == (run["corner"], run["temperature_c"], float(run["supply_v"])):
            ratio = bench.derive(bench.values(c), run["setting"])["mglobal"]
            return {run["seed"] + k: ratio for k in range(run["n"])}
    raise InputError("the deterministic record has no such point")


def klt_yield(samples_path: Path, out: Path, cmd: list[str]) -> dict:
    """Grade one sample set with ``klt yield``; the output is kept beside the input."""
    proc = subprocess.run([*cmd, str(samples_path), "--confidence", YIELD_CONFIDENCE, "--format", "json"],
                          capture_output=True, text=True)
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        result = {"error": {"message": proc.stderr.strip()[-400:] or proc.stdout[-400:]}}
    result["exit_code"] = proc.returncode
    out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    return result


def yield_verdicts(result: dict) -> dict:
    """``{measurement: {...}}`` from a ``klt yield`` report; ``failed`` is derived from the estimate."""
    out = {}
    for m in result.get("measurements") or []:
        emp = (m.get("yield") or {}).get("empirical") or {}
        n, errored = m.get("n"), m.get("errored") or 0
        estimate = emp.get("estimate")
        dist = m.get("distribution") or {}
        out[m["name"]] = {
            "n": n, "errored": errored, "inconclusive": m.get("inconclusive") or 0,
            "failed": None if estimate is None or n is None else n - round(estimate * n),
            "estimate": estimate, "low": (emp.get("confidence_interval") or {}).get("low"),
            "high": (emp.get("confidence_interval") or {}).get("high"),
            "mean": dist.get("mean"), "sigma": dist.get("stddev"), "status": m.get("status")}
    return out


def yield_problems(result: dict, names: tuple, label: str) -> list[str]:
    """Why a ``klt yield`` run did not grade ``names``; empty when it did.

    No request declares a ``target_yield``, so a missed limit still exits 0 and
    any other exit code means ``klt yield`` did not do its job.
    """
    if result.get("exit_code") != 0:
        message = (result.get("error") or {}).get("message") or "no message"
        return [f"{label} exited {result.get('exit_code')}: {' '.join(message.split())[:200]}"]
    graded = yield_verdicts(result)
    absent = [n for n in names if (graded.get(n) or {}).get("estimate") is None]
    return [f"{label} gave no estimate for {', '.join(absent)}"] if absent else []


def original_of(repeat: dict, graded: list[dict]) -> dict | None:
    """The population a one-seed repeat replays: the fixed or joint run whose seed list holds its seed.

    Run names do not say this (``repeat_u10_...`` replays ``fixed_u10_...`` or
    ``joint_u10_...``), so it is found by seed, as :func:`runs` assigned it.
    """
    seed = repeat["run"]["seed"] - REPEAT_INDEX
    return next((g for g in graded if g["run"]["mode"] in ("fixed", "joint") and g["run"]["seed"] == seed), None)


def premise_failures(graded: list[dict]) -> list[str]:
    """Every premise of the record that a graded run does not meet.

    A pass or a fail means something only if all of these hold, so any one of
    them makes the record ``error``. Missing reports are counted separately.
    """
    out = []
    tol = TOLERANCE["witness_v"]
    for g in graded:
        if g["status"] != "graded":
            continue
        run, p = g["run"], g["population"]
        mode, name = run["mode"], run["name"]
        bad = list(g.get("yield_problems") or [])
        if p.get("draw_held", 0.0) > tol:
            bad.append(f"the draw was not held: the witness differs by {p['draw_held']:.3g} V between the sweeps")
        kind = mode if mode != "repeat" else "fixed" if run.get("corner") else "joint"
        switches = SWITCHES[kind]
        if any(s != switches for s in p.get("switches", [])):
            bad.append(f"switches read back {p['switches']}, not (global, mismatch) = {switches}")
        if mode in ("fixed", "joint") and "witness" in p and not p["witness"]["sigma"] > tol:
            bad.append(f"mismatch is not acting: witness sigma {p['witness']['sigma']:.3g} V")
        if mode == "fixed" and p.get("unpaired"):
            bad.append("the deterministic transfer ratio is unavailable or zero for M_local")
        if mode == "joint" and "witness" in p:
            if g.get("globals_differ"):
                bad.append(f"{g['globals_differ']} replay pair(s) have different globals")
            if p.get("unpaired", 0) or not p.get("mlocal_values"):
                bad.append("not every complete joint sample has a usable replay pair for M_local")
        if mode == "repeat":
            original = original_of(g, graded)
            if original and original["status"] == "graded":
                if not all(line.endswith("within") for line in repeat_check(original, g)):
                    bad.append("the replayed seed does not repeat: " + "; ".join(repeat_check(original, g)))
        out += [f"`{name}`: {reason}" for reason in bad]
    return out


def _fmt(x, digits=4):
    if x is None:
        return "none"
    return f"{x:.{digits}g}" if isinstance(x, float) else str(x)


def _cond(run: dict) -> str:
    where = f"{run['temperature_c']:g} C / {run['supply_v']:.1f} V"
    return f"{run['corner']} {where}" if run.get("corner") else where


def _stat_line(s: dict) -> str:
    return f"mean {s['mean']:.4f}, sigma {s['sigma']:.4f}, min {s['min']:.4f}, max {s['max']:.4f}"


def mlocal_document(rows: list[dict], values: dict, source: str, path: Path) -> Path:
    """The derived sample set that carries ``M_local`` to ``klt yield``: one entry per seed, in order."""
    samples_ = [values.get(r["seed"]) for r in rows]
    doc = {"measurements": [{"name": "mlocal", "unit": "ratio", "samples": samples_,
                             "limits": {"min": MLocal_BAND[0], "max": MLocal_BAND[1]},
                             "source_corners": [source]}]}
    path.write_text(json.dumps(doc, indent=1) + "\n")
    return path


def grade_run(run: dict, report: dict | None, cmd: list[str], evidence: Path, deterministic: dict | None) -> dict:
    """Everything the record says about one run, or why it has no result."""
    out = {"run": run, "status": "missing", "population": None, "yield": None}
    path = evidence / f"{run['name']}.report.json.gz"
    if report is None:
        return out
    rows = samples(report, run)
    out["status"] = "graded"
    env = report["environment"]
    remote = env.get("remote") or {}
    out["job"] = {"job_id": remote.get("job_id"), "instance_type": remote.get("instance_type"),
                  "elapsed_s": remote.get("elapsed_seconds"), "engine": env.get("engine_version"),
                  "capacity_wait": remote.get("capacity_wait"), "launched": remote.get("client_launched_at"),
                  "collected": remote.get("client_collected_at"),
                  "pdk": ((remote.get("worker_environment") or {}).get("pdk") or {}).get("stamp_sha256")}
    out["family_mismatch"] = (env.get("monte_carlo") or {}).get("family_mismatch")
    out["klt_status"] = report.get("status")
    out["rows"] = rows
    out["report_status"] = {"passed": report.get("passed"), "failed": report.get("failed"),
                            "errored": report.get("errored"), "inconclusive": report.get("inconclusive")}
    out["yield_path"] = evidence / f"{run['name']}.yield.json"
    # ``klt yield`` needs two samples, so a one-seed repeat is not a population it can grade.
    if run["mode"] != "repeat":
        result = klt_yield(path, out["yield_path"], cmd)
        out["yield"] = yield_verdicts(result)
        names = GRADED_BY_YIELD + (("ratio",) if run["mode"] == "global" else ())
        out["yield_problems"] = yield_problems(result, names, "klt yield")
    mglobal = None
    if run["mode"] == "fixed":
        mglobal = deterministic.get(run["name"])
    elif run["mode"] == "joint" and deterministic.get(f"global:{run['name']}") is not None:
        mglobal, out["globals_differ"] = deterministic[f"global:{run['name']}"]
    out["population"] = population(rows, mglobal)
    if out["population"].get("mlocal_values"):
        result = klt_yield(
            mlocal_document(rows, out["population"]["mlocal_values"], f"{_cond(run)}", evidence / f"{run['name']}.mlocal.samples.json"),
            evidence / f"{run['name']}.mlocal.yield.json", cmd)
        out["mlocal_yield"] = yield_verdicts(result)
        out["yield_problems"] += yield_problems(result, ("mlocal",), "klt yield (M_local)")
    return out


def _y(y: dict | None, name: str) -> str:
    """``klt yield``'s verdict on one measurement: estimate [low, high] of n, errored."""
    m = (y or {}).get(name)
    if not m or m.get("estimate") is None:
        return "none"
    return f"{m['estimate']:.4f} [{m['low']:.4f}, {m['high']:.4f}] of {m['n']}, errored {m['errored']}"


def repeat_check(original: dict, repeat: dict) -> list[str]:
    """Deviations of the replayed seed from its first run, each against its stated tolerance."""
    row = next((r for r in original["rows"] if r["seed"] == repeat["run"]["seed"]), None)
    again = repeat["rows"][0] if repeat["rows"] else None
    if row is None or again is None or row["errors"] or again["errors"]:
        return ["the replayed seed has no complete pair of samples"]
    a, b = row["values"], again["values"]
    lines = []
    for name in ("rise", "hyst"):
        d = abs(a[name] - b[name])
        lines.append(f"{name} deviates by {d:.3g} (tolerance {TOLERANCE['trip_ratio']:g}): {'within' if d <= TOLERANCE['trip_ratio'] else 'EXCEEDS'}")
    d = abs(a["up.gdiff"] - b["up.gdiff"])
    lines.append(f"matched-pair witness deviates by {d:.3g} V (tolerance {TOLERANCE['witness_v']:g}): {'within' if d <= TOLERANCE['witness_v'] else 'EXCEEDS'}")
    for g in GLOBALS:
        if a.get(f"up.{g}") is not None and b.get(f"up.{g}") is not None:
            d = abs(a[f"up.{g}"] - b[f"up.{g}"]) / max(1.0, abs(a[f"up.{g}"]))
            lines.append(f"{g} deviates by {d:.3g} relative (tolerance {TOLERANCE['global_rel']:g}): {'within' if d <= TOLERANCE['global_rel'] else 'EXCEEDS'}")
    return lines


def record_text(record_id: str, selection: dict, graded: list[dict], jobs: dict, klt_version: str) -> str:
    fixed = [g for g in graded if g["run"]["mode"] == "fixed"]
    joint = [g for g in graded if g["run"]["mode"] == "joint"]
    glob = {g["run"]["name"].replace("global_", "joint_", 1): g for g in graded if g["run"]["mode"] == "global"}
    repeats = [g for g in graded if g["run"]["mode"] == "repeat"]
    required = fixed + joint + list(glob.values()) + repeats
    missing = [g for g in required if g["status"] != "graded"]
    pops = [g for g in fixed + joint if g["population"]]
    failed = sum(1 for g in pops if not g["population"]["pass"])
    broken = premise_failures(graded)
    verdict = "error" if missing or broken else "fail" if failed else "pass"
    tol = TOLERANCE
    out = [
        f"# {record_id}", "",
        f"**Status**: {verdict}",
        "**Experiment**: tb_threshold statistical runs (target-spec row 2, record 0002): fixed-corner "
        "local mismatch, joint population, paired global-only replay",
        f"**Selection from**: `{DETERMINISTIC_RECORD}` (detector netlist SHA-256 `{selection['detector_sha256']}`, unchanged)",
        "", "## Claim", "",
    ]
    if not pops:
        out += ["**No statistical result.** This record has no graded fixed-corner or joint population. "
                "Row 2's statistical part stays open."]
    elif verdict == "error":
        out += [f"**No verdict on the detector.** {len(missing)} required run(s) have no report and "
                f"{len(broken)} premise(s) of the grading are not met. The tables below are what was measured; "
                "they support no pass or fail claim for row 2."]
    else:
        out += [f"Fixed-corner mismatch at {len([g for g in fixed if g['population']])} of {len(fixed)} selected "
                f"conditions and the joint population at {len([g for g in joint if g['population']])} of {len(joint)} "
                "selected conditions, 300 samples each, graded per population with `klt yield` against the active "
                "limits (accuracy 0.75 to 1.25, hysteresis >= 0.30). "
                + ("Every graded population passed." if verdict == "pass" else
                   f"{failed} population(s) have at least one failing or errored sample; see the tables.")]
    if broken:
        out += ["", "## Premises not met", ""] + [f"- {line}" for line in broken]
    out += ["", "## Run", "",
            f"- Deterministic record: `{DETERMINISTIC_RECORD}`; its grid report was graded again by `select`.",
            f"- Tie tolerance: {selection['tie_tolerance']:g} x I_set. {selection['tie_reason']}.",
            f"- Selected: {len(selection['fixed'])} fixed-corner (setting, corner, condition) runs and "
            f"{len(selection['joint'])} joint conditions, each with its global-only replay; {len(repeats)} one-seed repeats.",
            f"- Seeds: run *i* draws `{SEED_BASE} + {SEED_STEP} i + k`, k = 0..{SAMPLES - 1} (`seed_mode: sequential`, "
            "so sample k runs with `.options seed=` that value); the global-only replay shares its joint run's list.",
            f"- Every run is one `klt sim` request (`testbench/mc/<run>.request.json`, `monte_carlo` block, "
            "`mismatch_scale` 1, or 0 for the global-only replay). Grading requires a batch fleet report.",
            f"- Bench netlists: `testbench/tb_mc_body.spice` (fixture, canary matched pair, switch probes), "
            "`tb_mc_fixed.spice` (sw_stat_global 0), `tb_mc_joint.spice` (sw_stat_global 1, global-parameter probes).",
            f"- PDK: gf180mcuD, stamp `sources-sha256 {PDK_STAMP_SHA256}` required (`require_pdk_match`).",
            f"- Grader: `python3 -m sim.tb_threshold.mc grade {record_id}` with `klt yield` {klt_version} "
            f"at confidence {YIELD_CONFIDENCE} (two-sided; its lower endpoint is the one-sided 95 % bound record 0002 cites).",
            f"- Reports: `corners/{record_id}/<run>.report.json.gz` (as returned by the fleet), `klt yield` outputs "
            "`<run>.yield.json`, `M_local` sample sets `<run>.mlocal.samples.json` and their `<run>.mlocal.yield.json`.",
            "", "### Fleet jobs", "",
            "| Run | Job | State | Instance | Elapsed (s) | Capacity wait |", "|---|---|---|---|---|---|"]
    for g in graded:
        r = g["run"]
        j = g.get("job") or {}
        state = "done" if g["status"] == "graded" else (jobs.get(r["name"]) or {}).get("state", "unknown")
        wait = j.get("capacity_wait") or {}
        wait_cell = f"{_fmt(wait.get('waited_s'), 4)} s over {wait.get('attempts')} attempt(s)" if wait else "-"
        out.append(f"| `{r['name']}` | `{j.get('job_id') or (jobs.get(r['name']) or {}).get('job_id') or '-'}` | {state} | "
                   f"{j.get('instance_type') or '-'} | {j.get('elapsed_s') if j.get('elapsed_s') is not None else '-'} | "
                   f"{wait_cell} |")
    if missing:
        out += ["", f"**{len(missing)} required run(s) have no report.**"]
    out += ["", "## Method", "",
            "- One draw per sample, held through both sweeps: `analysis_steps` runs the whole step sequence in one "
            "ngspice process per sample, so the photocurrent up sweep (0 to 3 x I_set, step 0.0005 x I_set) and the "
            "down sweep see the same devices. A canary matched pair beside the DUT (two `nfet_06v0` 14 um / 0.7 um at "
            "10 uA each, no node shared with the detector) is read at the first point of each sweep; its gate "
            "difference depends only on the draw, so its agreement between the two steps is the evidence that the "
            f"draw did not change. Tolerance for that agreement and for every replay: {tol['witness_v']:g} V.",
            "- Trip observation is `TRIG` crossing VDD/2, as in the deterministic bench (`V_R` and `V_ref` read at "
            "the rising trip). `rise = I_rise / I_set`, `hyst = (I_rise - I_fall) / I_set`, `vrf = V_R / 1.0 V` and "
            "`ratio = I_rise / (V_R / R_set)` are derived in the request. `klt yield` reads the trip limits "
            "and factor allocations from the report after the grader verifies them against the request. `M_local` is the one "
            "cross-report figure: it reaches `klt yield` through a derived sample-set document (`<run>.mlocal.samples.json`, "
            "one entry per seed in seed order, `null` for a sample without a pair), graded against its allocation.",
            "- Fixed corner: the corner's normal sections, `sw_stat_global` 0, `sw_stat_mismatch` 1 "
            "(`mismatch_scale: 1`). `M_global` of a fixed-corner sample is the deterministic point's transfer ratio "
            "with mismatch off (the same sections, the same netlist), and `M_local = ratio / M_global`.",
            "- Joint: `statistical`, `res_statistical`, `mimcap_statistical`, `diode_typical`, both switches on. "
            "Each joint draw is replayed with the same deck, the same seed and `mismatch_scale: 0`. The probed "
            "globals (`nfet_06v0_vth0`, `pfet_06v0_vth0`, the `ppolyf_u_1k_6p0` and `pplus_u` sheet draws) must agree "
            f"within {tol['global_rel']:g} relative for the pair to count; `M_global` is the replay's ratio and "
            "`M_local` the joint ratio over it. A pair whose globals differ is counted, not used.",
            f"- Every sample must pass `rise`, `hyst` and the untripped start (`up.start` <= 0.5). A sample "
            "with a missing value or a failed step is an error, never dropped and never a pass. "
            f"One seed (k = {REPEAT_INDEX}) of the first fixed-corner and of the last joint run is replayed with the "
            f"same deck; the comparison tolerances are {tol['trip_ratio']:g} in ratio units for `rise` and `hyst`, "
            f"{tol['witness_v']:g} V for the witness and {tol['global_rel']:g} relative for the globals.",
            "- The status is `error`, whatever the samples did, if any required run (repeats included) has no report, "
            "the draw is not held between the sweeps, a switch reads back wrong, the witness does not vary in a run "
            "with mismatch on, a joint sample has no replay pair with equal globals, a repeated seed exceeds its "
            "tolerances, or `klt yield` exits non-zero or omits a graded measurement.",
            ]
    if pops:
        out += ["", "## Populations", "",
                "`klt yield` columns: pass estimate [lower, upper] at the stated confidence, of n, with errored counts. "
                "Factors are reported against their record 0002 allocations: `V_R` 0.90 to 1.10, `M_global` 0.92 to 1.08, "
                "`M_local` 0.95 to 1.05 (a factor outside its allocation is not by itself a row 2 miss).", ""]
    for mode, group in (("Fixed corner (local mismatch only)", fixed), ("Joint (global and local)", joint)):
        if not group:
            continue
        out += [f"### {mode}", "",
                "| Setting | Condition | Selected for | Count | Pass | Failed | Errored | Worst rise error | Min hyst | "
                "Rise error mean, sigma | mean +/- 3 sigma inside | V_R range | M_global range | M_local range | "
                "`klt yield` rise | `klt yield` hyst | Verdict |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for g in group:
            r, p = g["run"], g["population"]
            if not p:
                out.append(f"| {bench.SETTING_NAMES[r['setting']]} | {_cond(r)} | {', '.join(r.get('limits') or r.get('selected_by') or ['-'])} | - | - | - | - | - | - | - | - | - | - | - | - | - | no report |")
                continue
            e = p.get("rise_error", {})
            ml, mg = p.get("mlocal"), p.get("mglobal")
            if not e:
                out.append(f"| {bench.SETTING_NAMES[r['setting']]} | {_cond(r)} | {', '.join(r.get('limits') or r.get('selected_by') or ['-'])} "
                           f"| {p['count']} | 0 | 0 | {p['errored']} | - | - | - | - | - | - | - | - | - | FAIL |")
                continue
            out.append(
                f"| {bench.SETTING_NAMES[r['setting']]} | {_cond(r)} | {', '.join(r.get('limits') or r.get('selected_by') or ['-'])} "
                f"| {p['count']} | {p['passes']} | {p['failed']} | {p['errored']} | {_fmt(p.get('worst_rise_error'))} | {_fmt(p.get('min_hyst'))} "
                f"| {_fmt(e.get('mean'))}, {_fmt(e.get('sigma'))} | {'yes' if p.get('three_sigma_inside') else 'no'} "
                f"| {_fmt(p['vrf'][0])} to {_fmt(p['vrf'][1])}{' (inside)' if p['vrf_inside'] else ' (OUTSIDE)'} "
                f"| {('none' if mg is None else _fmt(mg['min']) + ' to ' + _fmt(mg['max']) + (' (inside)' if p['mglobal_inside'] else ' (OUTSIDE)'))} "
                f"| {('none' if ml is None else _fmt(ml['min']) + ' to ' + _fmt(ml['max']) + (' (inside)' if p['mlocal_inside'] else ' (OUTSIDE)'))} "
                f"| {_y(g['yield'], 'rise')} | {_y(g['yield'], 'hyst')} | {'pass' if p['pass'] else 'FAIL'} |")
        out.append("")
    held = [g for g in graded if g["population"] and "witness" in g["population"]]
    if held:
        out += ["## Draw held through the sweeps, and mismatch acting in every corner", "",
                "| Run | max |witness(up) - witness(dn)| (V) | Witness sigma (V) | Switches read back (global, mismatch) |",
                "|---|---|---|---|"]
        for g in held:
            p = g["population"]
            out.append(f"| `{g['run']['name']}` | {p['draw_held']:.3g} | {p['witness']['sigma']:.4g} | "
                       f"{'; '.join(f'({a:g}, {b:g})' for a, b in p['switches'])} |")
        worst = max(g["population"]["draw_held"] for g in held)
        out += ["", f"Largest witness difference between the two sweeps over every complete sample of every graded run: "
                f"{worst:.3g} V (tolerance {tol['witness_v']:g} V)."]
        sigmas = [g["population"]["witness"]["sigma"] for g in held if g["run"]["mode"] == "fixed"]
        if sigmas:
            out[-1] += (f" Smallest witness sigma over the graded fixed corners: {min(sigmas):.3g} V. " + (
                "The matched-pair witness varies in every one of them (sigma above the tolerance), so local "
                "mismatch acts under each corner's sections." if min(sigmas) > tol["witness_v"] else
                "At least one of them shows no variation above the tolerance, so local mismatch is not shown "
                "to act in every corner."))
    pairs = [(g, glob[g["run"]["name"]]) for g in joint if g["population"] and g["run"]["name"] in glob and glob[g["run"]["name"]]["population"]]
    if pairs:
        out += ["", "## Paired global-only replay", "",
                "| Joint run | Pairs used | Globals differ | Replay samples errored |", "|---|---|---|---|"]
        for g, h in pairs:
            p = g["population"]
            out.append(f"| `{g['run']['name']}` | {len(p.get('mlocal_values') or {})} | {g.get('globals_differ', 0)} | "
                       f"{h['population']['errored']} |")
        out += ["", "The replay runs the joint netlist with `mismatch_scale: 0` at the same seeds; its `ratio` carries "
                "the `M_global` allocation and `klt yield` grades it in its own report."]
    if repeats:
        out += ["", "## One seed replayed with the same deck", ""]
        for g in repeats:
            original = original_of(g, graded)
            out.append(f"- `{g['run']['name']}` (seed {g['run']['seed']}): "
                       + ("; ".join(repeat_check(original, g)) if g["status"] == "graded" and original and original["population"] else "no complete pair"))
        out.append("")
    out += ["## What the models do not vary", "",
            "- `klt sim`'s `family_mismatch` report in every joint and fixed-corner request lists the `mosfet` family "
            "`active: true`, the `resistor` and `capacitor` families `active: false` and the `diode` family `active: null`.",
            "- **No local mismatch for poly resistors or MIM capacitors.** The poly resistor's local term ships disabled "
            "and the MIM subcircuits reference only the global terms, so `R_SET`'s internal copies, the bandgap "
            "resistors (`RBA`, `RBB`, `RPTAT`, `RREF`) and the compensation capacitors do not vary instance to instance. "
            "The bandgap's local spread is therefore under-counted.",
            "- **Diode mismatch is not independently verified** (`active: null`): the bandgap's `P+/Nwell` diodes and "
            "the sensing junction carry no per-instance term this run can confirm.",
            "- **The mismatch draw is per instance, not per finger.** The PDK wrapper draws one `delvto`/`mulu0` per "
            "instance and its sigma does not depend on `m` or `nf`, so multi-finger devices get no area averaging.",
            "- **No `sw_stat_global` request field.** `klt sim` sets `sw_stat_mismatch` through `mismatch_scale` but "
            "has no field for the global switch, so each population's netlist sets `sw_stat_global` with a `.param` "
            "card after the model sections; the `sw_global` probe reads the evaluated value back in every sample.",
            "", "## Contributors to the spread", "",
            "Not ranked in this record: the one-group-on attribution runs (mismatch gated per device group at the "
            "binding condition) were not submitted within this run's fleet budget. `klt sim`'s "
            "`mismatch_sensitivity` cannot derive them here (transient analysis, top-level instances only).", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sel = sub.add_parser("select")
    sel.add_argument("--tie-tol", type=float, default=TIE_TOLERANCE)
    sel.add_argument("--check", action="store_true")
    req = sub.add_parser("requests")
    req.add_argument("--check", action="store_true")
    grade = sub.add_parser("grade")
    grade.add_argument("record_id")
    grade.add_argument("--klt-yield", default="klt yield", help="command that runs klt yield")
    args = parser.parse_args(argv)
    selection_path = MC_DIR / "selection.json"
    if args.command != "select" and not selection_path.is_file():
        print("no testbench/mc/selection.json: run `select` first, on a deterministic record of the "
              "current detector", file=sys.stderr)
        return 1
    try:
        grid = load_report(HERE / "corners" / DETERMINISTIC_RECORD / "grid.report.json")
        if args.command == "select":
            selection = select(grid, args.tie_tol)
        else:
            saved = load_report(selection_path)
            if not isinstance(saved, dict):
                raise ValueError("expected an object in selection.json")
            selection = select(grid, saved.get("tie_tolerance"))
            if saved != selection:
                raise ValueError("selection.json differs from the deterministic grid; run select again")
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    if args.command == "select":
        text = selection_text(selection)
        if args.check:
            return 0 if selection_path.is_file() and selection_path.read_text() == text else 1
        MC_DIR.mkdir(exist_ok=True)
        selection_path.write_text(text)
        print(selection_path)
        return 0
    files = request_files(selection)
    extra = sorted(p.name for p in MC_DIR.glob("*.request.json") if p.name not in files)
    if extra:
        print("requests outside the selection: " + ", ".join(extra), file=sys.stderr)
        return 1
    if args.command == "requests" and not args.check:
        for name, text in files.items():
            (MC_DIR / name).write_text(text)
        return 0
    for name, text in files.items():
        path = MC_DIR / name
        if not path.is_file() or path.read_text() != text:
            print(f"missing or stale {name}: run requests again", file=sys.stderr)
            return 1
    if args.command == "requests":
        return 0
    evidence = HERE / "corners" / args.record_id
    target = HERE / "records" / f"{args.record_id}.md"
    if target.exists():
        print(f"refusing to overwrite record {args.record_id}", file=sys.stderr)
        return 1
    cmd = args.klt_yield.split()
    # ``jobs.json`` names every fleet job (``{run: {job_id, state, ...}}``, optionally
    # under a ``jobs`` key) so a run that never launched is named, not dropped.
    jobs = json.loads((evidence / "jobs.json").read_text()) if (evidence / "jobs.json").is_file() else {}
    jobs = jobs.get("jobs", jobs)
    all_runs = runs(selection)
    reports = {r["name"]: load_report(evidence / f"{r['name']}.report.json.gz")
               for r in all_runs if (evidence / f"{r['name']}.report.json.gz").is_file()}
    deterministic = {}
    for r in all_runs:
        if r["mode"] == "fixed" and r["name"] in reports:
            deterministic[r["name"]] = deterministic_mglobal(r, grid)
    graded = []
    for run in all_runs:
        report = reports.get(run["name"])
        if run["mode"] == "joint" and report is not None:
            replay = next((x for x in all_runs if x["name"] == run["name"].replace("joint_", "global_", 1)), None)
            if replay and replay["name"] in reports:
                paired, differ = replay_globals(samples(report, run), samples(reports[replay["name"]], replay))
                deterministic[f"global:{run['name']}"] = (paired, differ)
        g = grade_run(run, report, cmd, evidence, deterministic)
        graded.append(g)
    version = subprocess.run([*cmd[:-1], "--version"], capture_output=True, text=True).stdout.strip() or "klt (version unknown)"
    text = record_text(args.record_id, selection, graded, jobs, version)
    target.write_text(text + "\n")
    print(f"{target} ({'pass' if '**Status**: pass' in text else 'fail' if '**Status**: fail' in text else 'error'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

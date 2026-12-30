#!/usr/bin/env python3
"""``tb_immunity``, power-up case only (target-spec row 6, decision record 0006).

VDD ramps from 0 V with no photocurrent and the detector is graded on:

1. ``V_GS - V_TH`` of the output NMOS (``XMFLAG``), with the model's
   ``V_TH`` at the instantaneous bias, is never positive over the whole window;
2. ``FLAG / VDD >= 0.7`` from the instant VDD reaches 4.5 V to the end.

Supply steps and supply ripple are the other row 6 cases and are NOT run here.

Decks go to the SPICE batch fleet as one ``klt sim`` deck list. Usage, from the
repository root (``WORK`` is any scratch directory)::

    python3 sim/tb_immunity/powerup.py decks  --work WORK   # write decks + request
    python3 sim/tb_immunity/powerup.py submit --work WORK   # run them on the fleet
    python3 sim/tb_immunity/powerup.py record --work WORK   # grade, mint a record

Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from sim.harness import toolchain  # noqa: E402
from sim.harness.corners import build_grid, resolve_corners, supply_points  # noqa: E402
from sim.harness.pdk import find_pdk  # noqa: E402
from sim.tb_response.provenance import save_origin_report  # noqa: E402

DETECTOR = REPO / "design" / "gf180_nuclear_event_detector.spice"
SUBCKT = "gf180_nuclear_event_detector"
TEMPERATURES_C = (-40.0, 27.0, 125.0)
NOMINAL_V = 5.0
RAMPS = {"1ms": 1e-3, "100ms": 100e-3}
SETTINGS = {"10uA": "100k", "1mA": "1k"}  # R_set from R_SET to ground
#: (primary, comparison) transient step limit per ramp, seconds.
STEPS = {"1ms": (1e-6, 0.5e-6), "100ms": (10e-6, 5e-6)}
POST_RAMP_S = 10.5e-3  # record 0006 requires at least 10 ms
C_TOTAL = "10n"
RECEIVER_RATIO = 0.7
BAND_V = 4.5
SETTLE_TOL = 0.01
UNIT_TIMEOUT_S = 1200
UNITS_PER_JOB = 73
CONCURRENT_JOBS = 5
#: Stated wall bound of one job (the serial sum of unit timeouts overstates it:
#: units run concurrently on the job instance).
JOB_TIMEOUT_S = 3480
#: Requested pool per job. A runner may use fewer; the record states what it
#: reported. A 1 ms unit took 27 s on a dispatch worker, so 73 units fit in
#: ``JOB_TIMEOUT_S`` even if run one at a time at that speed (about 2000 s).
MAX_WORKERS = 8
#: The last three are the latch reset ``RCMP`` (high holds the latch output
#: low), the trip signal ``TRIG`` (high sets the latch) and the node ``QB``.
WAVE_COLUMNS = ("t_s", "vdd_v", "latch_q_v", "vref_v", "cset_v", "flag_v", "vth_v",
                "reset_rcmp_v", "trig_v", "qb_v")
#: A logic node is "high" above this fraction of the instantaneous VDD, and is
#: not judged while VDD is below ``MIN_LOGIC_VDD``.
LOGIC_FRACTION = 0.5
MIN_LOGIC_VDD = 0.5
MAX_EDGES = 6
MEASURES = ("ovmax", "rmin", "vddmin", "vddmax", "vrefend", "tlast")
#: Negative and positive controls: a resistor added inside a scratch copy of
#: the subcircuit that holds the latch output ``Q`` asserted or released.
CONTROLS = {"forced-asserted": "VDD", "forced-released": "GND"}

_MEAS_RE = re.compile(r"^\s*(\w+)\s*=\s*([-+]?[0-9.]+(?:[eE][-+]?[0-9]+)?)(?:\s|$)")
_ERROR_RE = re.compile(
    r"^\s*(?:Error|ERROR|Fatal|fatal error|doAnalyses:|.*: no such command)"
    r"|Timestep too small|simulation\(s\) aborted",
    re.MULTILINE,
)


def forced_netlist(text: str, rail: str) -> str:
    """Scratch copy of the detector with ``Q`` tied to ``rail`` through 10 ohm."""
    marker = f".ends {SUBCKT}"
    if text.count(marker) != 1:
        raise ValueError(f"expected exactly one {marker!r} line")
    return text.replace(marker, f"RFORCE Q {rail} 10\n{marker}")


def units() -> list[dict]:
    """Every deck to run: 180 primary, 180 finer-step, 4 controls."""
    grid = build_grid(resolve_corners(["mos"]), TEMPERATURES_C, supply_points(NOMINAL_V, 0.10))
    out = []
    for kind, index in (("p", 0), ("f", 1)):
        for ramp, tr in RAMPS.items():
            for setting in SETTINGS:
                for point in grid:
                    out.append({
                        "id": f"{kind}_{ramp}_{setting}_{point.corner_id}",
                        "kind": kind, "ramp": ramp, "setting": setting, "point": point,
                        "step": STEPS[ramp][index], "netlist": "detector.spice",
                    })
    tt = next(p for p in grid if p.corner.name == "tt" and p.temp_c == 27.0 and p.vdd == 5.0)
    for control in CONTROLS:
        for setting in SETTINGS:
            out.append({
                "id": f"c_{control}_{setting}", "kind": "c", "control": control,
                "ramp": "1ms", "setting": setting, "point": tt,
                "step": STEPS["1ms"][0], "netlist": f"{control}.spice",
            })
    return out


def deck(unit: dict, pdk_variant: str, model_lib: str, design_include: str) -> str:
    point, tr = unit["point"], RAMPS[unit["ramp"]]
    root = f"$PDK_ROOT/{pdk_variant}"
    end = tr + POST_RAMP_S
    lines = [
        f"* tb_immunity power-up {unit['id']} -- GENERATED by sim/tb_immunity/powerup.py",
        f'.include "{root}/{design_include}"',
        *[f'.lib "{root}/{model_lib}" {s}' for s in point.corner.sections],
        f".temp {point.temp_c!r}",
        f'.include "{unit["netlist"]}"',
        f"Vdd vdd 0 pwl(0 0 {tr:g} {point.vdd:g})",
        f"Rset rset 0 {SETTINGS[unit['setting']]}",
        "Vtest test 0 0",
        f"Cset cset 0 {C_TOTAL}",
        "Rpu vdd flag 10k",
        "Cl flag 0 10p",
        f"XDUT vdd 0 sense rset test cset flag {SUBCKT}",
        ".control",
        "set numdgt=7",
        # One thread: the fleet runs several units per instance side by side.
        "set num_threads=1",
        "save v(vdd) v(flag) v(cset) v(xdut.q) v(xdut.vref) @m.xdut.xmflag.m0[vth] "
        "v(xdut.rcmp) v(xdut.trig) v(xdut.qb)",
        # uic: every node starts at 0 V (discharged), no operating point is solved.
        f"tran {unit['step']:g} {end:g} 0 {unit['step']:g} uic",
        "let ov = v(xdut.q) - @m.xdut.xmflag.m0[vth]",
        "let ratio = v(flag)/(v(vdd)+1e-30)",
        "meas tran ovmax max ov",
        f"meas tran rmin min ratio from={tr * BAND_V / point.vdd:.10g} to={end:g}",
        "meas tran vddmin min v(vdd)",
        "meas tran vddmax max v(vdd)",
        "let vrefend = v(xdut.vref)[length(time)-1]",
        "let tlast = time[length(time)-1]",
        "print vrefend",
        "print tlast",
    ]
    if unit["kind"] == "p":
        lines += [
            "set wr_singlescale",
            "wrdata wave.txt v(vdd) v(xdut.q) v(xdut.vref) v(cset) v(flag) "
            "@m.xdut.xmflag.m0[vth] v(xdut.rcmp) v(xdut.trig) v(xdut.qb)",
        ]
    lines += [".endc", ".end", ""]
    return "\n".join(lines)


def write_decks(work: Path, pdk, kinds: str = "pfc") -> Path:
    work.mkdir(parents=True, exist_ok=True)
    (work / "decks").mkdir(exist_ok=True)
    detector = DETECTOR.read_text(encoding="utf-8")
    netlists = {"detector.spice": detector}
    for control, rail in CONTROLS.items():
        netlists[f"{control}.spice"] = forced_netlist(detector, rail)
    for name, text in netlists.items():
        (work / "decks" / name).write_text(text, encoding="utf-8")
    entries = []
    for unit in (u for u in units() if u["kind"] in kinds):
        path = work / "decks" / f"{unit['id']}.spice"
        path.write_text(deck(unit, pdk.variant, pdk.model_lib_rel, pdk.design_include_rel),
                        encoding="utf-8")
        # No ``inputs``: klt stages the relative ``.include`` next to the deck
        # itself. Declaring it would turn the worker's PDK ``stamp_scope`` into
        # "image", which :func:`provenance` refuses.
        entry = {"id": unit["id"], "deck": f"decks/{path.name}"}
        if unit["kind"] == "p":
            entry["outputs"] = ["wave.txt"]
        entries.append(entry)
    request = {
        "backend": "batch",
        "models": {"pdk": pdk.variant},
        "decks": entries,
        "options": {"timeout_s": UNIT_TIMEOUT_S, "max_workers": MAX_WORKERS},
        "batch": {"job_timeout_s": JOB_TIMEOUT_S},
    }
    path = work / "request.json"
    if path.is_file():
        old = [e["id"] for e in json.loads(path.read_text(encoding="utf-8"))["decks"]]
        if old != [e["id"] for e in entries]:
            raise SystemExit(f"{path} lists other units: use a separate --work directory")
    path.write_text(json.dumps(request, indent=1) + "\n", encoding="utf-8")
    return path


def submit(work: Path, *, resume: bool = False) -> int:
    command = [
        "klt", "sim", str(work / "request.json"), "--backend", "batch",
        "--wait-for-capacity", "600",
        "--max-units-per-job", str(UNITS_PER_JOB),
        "--max-concurrent-jobs", str(CONCURRENT_JOBS),
        "-o", str(work / "out"), "--report-out", str(work / "report.json"),
        "--format", "json",
    ]
    if resume:
        save_origin_report(work)
        command.append("--resume")
    with (work / "klt.stdout").open("w") as out:
        return subprocess.run(command, stdout=out, check=False).returncode


def parse_log(text: str, measures: tuple[str, ...] = MEASURES) -> tuple[dict[str, float], str]:
    """Measurements and, when the run cannot be trusted, the reason."""
    values = {}
    for line in text.splitlines():
        match = _MEAS_RE.match(line)
        if match and match.group(1) in measures:
            values[match.group(1)] = float(match.group(2))
    error = _ERROR_RE.search(text)
    if error:
        line = text[text.rfind("\n", 0, error.start()) + 1:].split("\n", 1)[0]
        return values, f"simulator diagnostic: {line.strip()}"
    missing = [m for m in measures if m not in values]
    if missing:
        return values, "missing measurement(s): " + ", ".join(missing)
    bad = [m for m, v in values.items() if not math.isfinite(v)]
    if bad:
        return values, "non-finite measurement(s): " + ", ".join(bad)
    return values, ""


def grade(status: str, text: str, end_s: float) -> dict:
    """The one checker, used for graded points and controls alike.

    ``verdict`` is ``pass``, ``fail`` or ``error``; anything that did not
    finish cleanly is ``error``, never ``pass``.
    """
    values, reason = parse_log(text)
    if status != "pass":
        reason = f"unit status {status!r}" + (f"; {reason}" if reason else "")
    elif not reason and values["tlast"] < end_s * (1 - 1e-5):
        reason = f"transient stopped at {values['tlast']:g} s, before {end_s:g} s"
    if reason:
        return {"verdict": "error", "reason": reason, "values": values,
                "gate_ok": None, "flag_ok": None}
    gate_ok = values["ovmax"] <= 0
    flag_ok = values["rmin"] >= RECEIVER_RATIO
    return {"verdict": "pass" if gate_ok and flag_ok else "fail", "reason": "",
            "values": values, "gate_ok": gate_ok, "flag_ok": flag_ok}


def read_wave(path: Path) -> list[list[float]]:
    return [[float(x) for x in line.split()]
            for line in path.read_text().splitlines() if line.strip()]


def wave_facts(rows: list[list[float]]) -> dict:
    """Event times from a full-resolution waveform (:data:`WAVE_COLUMNS`)."""
    facts: dict = {"t_assert": None, "vdd_assert": None, "t_release": None}
    for row in rows:
        over = row[2] - row[6] > 0
        if over and facts["t_assert"] is None:
            facts["t_assert"], facts["vdd_assert"] = row[0], row[1]
        elif not over and facts["t_assert"] is not None and facts["t_release"] is None:
            facts["t_release"] = row[0]
    # V_ref settled: the first time after which it stays within +/-1 % of its
    # value at the end of the observation.
    final = rows[-1][3]
    facts["t_settle"] = rows[0][0]
    for previous, row in zip(rows, rows[1:]):
        if abs(previous[3] - final) > SETTLE_TOL * abs(final):
            facts["t_settle"] = row[0]
    facts["vdd_edge_v_per_s"] = max(
        (abs(b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(rows, rows[1:]) if b[0] - a[0] > 1e-9),
        default=0.0,
    )
    return facts


def bringup(rows: list[list[float]]) -> list[tuple[str, list[float] | None]]:
    """Order in which reset, reference, trip and latch come up: each event with
    the waveform row where it first happens (``None``: never), by time."""
    final = rows[-1][3]

    def first(test):
        return next((row for row in rows if test(row)), None)

    def edges(column):
        """Each change of a logic node between low and high, in time order."""
        found, level = [], False
        for row in rows:
            if row[1] < MIN_LOGIC_VDD:
                continue
            now = row[column] > LOGIC_FRACTION * row[1]
            if now != level:
                found.append((now, row))
                level = now
        return found

    events = [(f"reference `V_ref` reaches {share:.0%} of its final value",
               first(lambda r, s=share: final > 0 and r[3] >= s * final))
              for share in (0.1, 0.5, 0.9)]
    for column, name in ((7, "latch reset `RCMP`"), (8, "trip `TRIG`"),
                         (9, "latch node `QB`"), (2, "latch output `Q`")):
        found = edges(column)
        if not found:
            events.append((f"{name} never high", None))
        events += [(f"{name} goes {'high' if up else 'low'}", row)
                   for up, row in found[:MAX_EDGES]]
        if len(found) > MAX_EDGES:
            events.append((f"{name}: {len(found) - MAX_EDGES} later changes not listed", None))
    events.append(("output NMOS overdrive first positive (FLAG asserts)",
                   first(lambda r: r[2] - r[6] > 0)))
    return sorted(events, key=lambda e: math.inf if e[1] is None else e[1][0])


def bringup_section(results: dict) -> list[str]:
    """The bring-up table at the worst failing graded point."""
    failed = [u["id"] for u in units() if u["kind"] == "p"
              and results[u["id"]]["verdict"] == "fail" and results[u["id"]].get("bringup")]
    if not failed:
        return []
    worst = min(failed, key=lambda uid: (results[uid]["values"]["rmin"],
                                         -results[uid]["values"]["ovmax"], uid))
    lines = [
        "## Bring-up order at the worst point",
        "",
        f"`{worst}`: the failing graded point with the lowest `FLAG / VDD`, then the "
        "largest `V_GS - V_TH`. `RCMP` high holds the latch output low; `TRIG` high "
        "sets the latch. A logic node is high above "
        f"{LOGIC_FRACTION:g} x the instantaneous VDD, judged once VDD reaches "
        f"{MIN_LOGIC_VDD:g} V (it counts as low before that, so one already high then "
        "shows as going high there). Voltages are in V at the event.",
        "",
        "| event | t (ms) | VDD | V_ref | RCMP | TRIG | QB | Q | CSET | FLAG |",
        "| " + " | ".join(["---"] * 10) + " |",
    ]
    for name, row in results[worst]["bringup"]:
        cells = (["-"] * 9 if row is None else
                 [_ms(row[0])] + [f"{row[i]:.3g}" for i in (1, 3, 7, 8, 9, 2, 4, 5)])
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return lines + [""]


def decimate(rows: list[list[float]], delta_v: float = 0.05) -> list[list[float]]:
    """Keep a row when any voltage moved ``delta_v`` since the last kept row,
    or 1/100 of the window has passed; both neighbours of a jump are kept."""
    if not rows:
        return []
    span = (rows[-1][0] - rows[0][0]) / 100
    kept = [rows[0]]
    previous = rows[0]
    for row in rows[1:]:
        last = kept[-1]
        jumped = any(abs(a - b) >= delta_v for a, b in zip(row[1:], last[1:]))
        if jumped and previous is not last:
            kept.append(previous)  # the sample before the edge
        if jumped or row[0] - last[0] >= span:
            kept.append(row)
        previous = row
    if kept[-1] is not rows[-1]:
        kept.append(rows[-1])
    return kept


def _jobs(report: dict) -> list[dict]:
    """The per-job ``environment.remote`` blocks of a single or split run.

    A shard of a split run that has no worker stamp and no passing unit (a
    refused launch) is left out: its units are graded ``error``, so no number
    in the record depends on it.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    if not remote.get("shards"):
        return [remote]
    passed = {r["id"] for r in report["units"] if r.get("status") == "pass"}
    return [s.get("remote") or {} for s in remote["shards"]
            if (s.get("remote") or {}).get("worker_environment")
            or passed.intersection(s.get("unit_ids") or [])]


def provenance(report: dict, pdk) -> dict:
    """Refuse a report whose workers did not run the pinned PDK."""
    jobs, engines = [], set()
    pins = toolchain.load_pins()
    for job in _jobs(report):
        env = job.get("worker_environment") or {}
        stamp = env.get("pdk") or {}
        if (stamp.get("stamp_text") != pdk.version or stamp.get("variant") != pdk.variant
                or stamp.get("stamp_scope") != "executed" or stamp.get("models_staged")):
            raise SystemExit(f"job {job.get('job_id')}: worker PDK not the pinned one: {stamp}")
        banner = str((env.get("simulator") or {}).get("version_banner") or "")
        match = re.search(r"ngspice-(\d+)", banner)
        if not match:
            raise SystemExit(f"job {job.get('job_id')}: no worker engine banner")
        engine = match.group(0)
        drift = toolchain.check(stamp["stamp_text"], engine, sys.version.split()[0], pins)
        if drift:
            raise SystemExit("toolchain drift: " + "; ".join(map(str, drift)))
        engines.add(engine)
        jobs.append({k: job.get(k) for k in ("job_id", "instance_type", "region", "spot",
                                             "runner_klt_version", "pool_diagnostic")})
    return {"pdk": pdk.version, "variant": pdk.variant, "engines": sorted(engines), "jobs": jobs}


def _num(value, fmt="{:.4g}", none="-") -> str:
    return none if value is None else fmt.format(value)


def _ms(value) -> str:
    return _num(None if value is None else value * 1e3, "{:.4g}")


def include_hashes(work: Path, uid: str, row: dict) -> dict:
    """SHA-256 of the includes the worker staged for a unit.

    A report row may leave ``include_sha256`` empty (seen with runner klt
    0.10.0); the worker's completion record ``out/<id>/unit.json`` carries them.
    That record counts only when it is for the same deck.
    """
    if row.get("include_sha256"):
        return row["include_sha256"]
    path = work / "out" / uid / "unit.json"
    if not path.is_file():
        return {}
    key = json.loads(path.read_text(encoding="utf-8")).get("key") or {}
    if key.get("deck_sha256") != row.get("deck_sha256"):
        return {}
    return key.get("includes") or {}


def collect(works: list[Path], pdk) -> tuple[dict, dict, str | None]:
    """Merge the reports of one or more submissions: unit id to
    ``(work, report row)``, and the provenance of every job that ran units.

    A job that ran nothing (launch refused) carries no worker stamp; its units
    stay ``error`` and it contributes no provenance.
    """
    reported, prov, klt_version = {}, None, None
    for work in works:
        report = json.loads((work / "report.json").read_text(encoding="utf-8"))
        for row in report["units"]:
            if row["id"] not in reported or row.get("status") == "pass":
                reported[row["id"]] = (work, row)
        if not any(row.get("status") == "pass" for row in report["units"]):
            continue
        mine = provenance(report, pdk)
        # A split report carries the first shard's pool here; a shard whose pool
        # differs from the request also says so in its own ``pool_diagnostic``.
        mine["max_workers"] = [(report.get("environment") or {}).get("max_workers")]
        klt_version = (report.get("environment") or {}).get("klt_version")
        if prov is None:
            prov = mine
        else:
            prov["jobs"] += mine["jobs"]
            prov["max_workers"] += mine["max_workers"]
            prov["engines"] = sorted(set(prov["engines"]) | set(mine["engines"]))
    if prov is None:
        raise SystemExit("no unit ran in any submission: there is nothing to record")
    return reported, prov, klt_version


def record(works: list[Path], pdk) -> Path:
    reported, prov, klt_version = collect(works, pdk)
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, check=True,
                          capture_output=True, text=True).stdout.strip()
    now = dt.datetime.now(dt.timezone.utc)
    record_id = f"{now:%Y%m%d-%H%M%S}-{head}"
    raw = HERE / "corners" / record_id
    for sub in ("decks", "logs", "waves"):
        (raw / sub).mkdir(parents=True, exist_ok=False)
    for work in works:
        for path in sorted((work / "decks").iterdir()):
            shutil.copyfile(path, raw / "decks" / path.name)

    detector = DETECTOR.read_text(encoding="utf-8")
    netlists = {"detector.spice": detector}
    for control, rail in CONTROLS.items():
        netlists[f"{control}.spice"] = forced_netlist(detector, rail)
    netlist_sha = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in netlists.items()}

    results = {}
    staged = {}
    for unit in units():
        uid = unit["id"]
        work, row = reported.get(uid, (None, None))
        log, status, wave = "", "not submitted", None
        if row:
            status = row.get("status")
            for stream in ("stdout", "stderr"):
                # A unit that never launched names files that were never written.
                if row.get(stream) and (work / "out" / row[stream]).is_file():
                    log += (work / "out" / row[stream]).read_text(errors="replace")
            expected = hashlib.sha256((work / "decks" / f"{uid}.spice").read_bytes()).hexdigest()
            if row.get("deck_sha256") and row["deck_sha256"] != expected:
                raise SystemExit(f"{uid}: the worker ran a different deck")
            # The netlist under test reaches the worker as a staged include,
            # which ``deck_sha256`` does not cover.
            staged[uid] = include_hashes(work, uid, row)
            ran = staged[uid].get(unit["netlist"])
            if status == "pass" and ran != netlist_sha[unit["netlist"]]:
                raise SystemExit(f"{uid}: the worker's {unit['netlist']} is unverified "
                                 f"or differs from this checkout: {ran}")
        (raw / "logs" / f"{uid}.log").write_text(log, encoding="utf-8")
        result = grade(status, log, RAMPS[unit["ramp"]] + POST_RAMP_S)
        if row and status != "pass":
            codes = [d.get("code") for d in row.get("diagnostics") or []]
            result["reason"] += f"; fleet: {', '.join(map(str, codes))}" if codes else ""
        if unit["kind"] == "p":
            path = work / "out" / uid / "wave.txt" if work else None
            if path and path.is_file():
                wave = read_wave(path)
                result["facts"] = wave_facts(wave)
                result["bringup"] = bringup(wave)
            elif result["verdict"] != "error":
                result.update(verdict="error", reason="waveform not collected")
            if wave and result["verdict"] != "pass":
                text = ",".join(WAVE_COLUMNS) + "\n" + "".join(
                    ",".join(f"{v:.5g}" for v in r) + "\n" for r in decimate(wave))
                with (raw / "waves" / f"{uid}.csv.gz").open("wb") as handle:
                    handle.write(gzip.compress(text.encode(), mtime=0))
        results[uid] = result

    (raw / "fleet.json").write_text(json.dumps({
        "klt_version": klt_version,
        "provenance": prov,
        "units": [{**{k: u.get(k) for k in ("id", "status", "deck_sha256", "duration_s")},
                   "include_sha256": staged.get(u["id"])}
                  for _, u in reported.values()],
    }, indent=1) + "\n", encoding="utf-8")
    detector_sha = hashlib.sha256(DETECTOR.read_bytes()).hexdigest()
    path = HERE / "records" / f"{record_id}.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(render(record_id, now, results, prov, detector_sha), encoding="utf-8")
    return path


def render(record_id, now, results, prov, detector_sha) -> str:
    graded = [u for u in units() if u["kind"] == "p"]
    rows, counts, comparisons = [], {"pass": 0, "fail": 0, "error": 0}, []
    changed = []
    for unit in graded:
        uid = unit["id"]
        a, b = results[uid], results["f" + uid[1:]]
        verdict = a["verdict"]
        same = None
        if "error" not in (a["verdict"], b["verdict"]):
            same = (a["gate_ok"], a["flag_ok"]) == (b["gate_ok"], b["flag_ok"])
            comparisons.append((
                unit["ramp"],
                abs(a["values"]["ovmax"] - b["values"]["ovmax"]),
                abs(a["values"]["rmin"] - b["values"]["rmin"]),
            ))
        if same is not True:
            changed.append(uid)
            # A verdict the finer step does not reproduce cannot be a pass.
            if verdict == "pass":
                verdict = "error"
        counts[verdict] += 1
        v, fv, facts = a["values"], b["values"], a.get("facts") or {}
        rows.append(
            f"| {unit['ramp']} | {unit['setting']} | {unit['point'].corner_id} "
            f"| {_num(v.get('ovmax'))} | {_num(v.get('rmin'))} "
            f"| {_num(fv.get('ovmax'))} | {_num(fv.get('rmin'))} "
            f"| {_num(facts.get('vdd_assert'))} | {_ms(facts.get('t_assert'))} "
            f"| {_ms(facts.get('t_release'))} | {_ms(facts.get('t_settle'))} "
            f"| {_num(v.get('vrefend'))} | {verdict} |"
        )
    control_rows, controls_ok = [], True
    for unit in (u for u in units() if u["kind"] == "c"):
        r = results[unit["id"]]
        expected = "fail" if unit["control"] == "forced-asserted" else "pass"
        ok = r["verdict"] == expected
        if expected == "fail":
            ok = ok and r["gate_ok"] is False and r["flag_ok"] is False
        controls_ok &= ok
        control_rows.append(
            f"| {unit['control']} | {unit['setting']} | {_num(r['values'].get('ovmax'))} "
            f"| {_num(r['values'].get('rmin'))} | {expected} | {r['verdict']} "
            f"| {'yes' if ok else 'NO'} |")
    if not controls_ok:
        status = "error"
    elif counts["fail"]:
        status = "fail"
    else:
        status = "error" if counts["error"] else "pass"

    step_lines = []
    for ramp, (primary, fine) in STEPS.items():
        mine = [c for c in comparisons if c[0] == ramp]
        step_lines.append(
            f"- {ramp} ramp: graded at {primary * 1e6:g} us, compared at {fine * 1e6:g} us, "
            f"{len(mine)} of 90 points comparable; largest difference in V_GS - V_TH "
            f"{_num(max((c[1] for c in mine), default=None))} V, in FLAG / VDD "
            f"{_num(max((c[2] for c in mine), default=None))}.")
    extrema = []
    for ramp in RAMPS:
        for supply in supply_points(NOMINAL_V, 0.10):
            picked = [results[u["id"]] for u in graded
                      if u["ramp"] == ramp and u["point"].vdd == supply]
            lows = [r["values"]["vddmin"] for r in picked if "vddmin" in r["values"]]
            highs = [r["values"]["vddmax"] for r in picked if "vddmax" in r["values"]]
            edges = [r["facts"]["vdd_edge_v_per_s"] for r in picked if r.get("facts")]
            extrema.append(
                f"| {ramp} | {supply:.2f} | {_num(min(lows, default=None))} "
                f"| {_num(max(highs, default=None))} "
                f"| {_num(max(edges, default=None))} |")
    errors = [f"- `{uid}`: {r['reason']}" for uid, r in results.items() if r["verdict"] == "error"]
    jobs = "\n".join(
        f"- `{j['job_id']}` ({j['instance_type']}, {j['region']})"
        + (f"; pool: {j['pool_diagnostic'].get('message')}" if j.get("pool_diagnostic") else "")
        for j in prov["jobs"])

    return "\n".join([
        f"# {record_id}",
        "",
        f"**Status**: {status}",
        "**Experiment**: tb_immunity, power-up case only",
        f"**Recorded (UTC)**: {now.isoformat()}",
        "",
        "**Claim**: grades the power-up case of target-spec row 6 (record 0006) on the "
        "schematic netlist. **The supply-step and supply-ripple cases of row 6 are still "
        "open**; this record says nothing about them. No Monte Carlo.",
        "",
        f"**Graded points**: {counts['pass']} pass, {counts['fail']} fail, "
        f"{counts['error']} error, of {len(graded)}.",
        "",
        "## Method",
        "",
        "- VDD: ideal piecewise-linear source, 0 V to 4.5 / 5.0 / 5.5 V in 1 ms or 100 ms, "
        f"observed for {POST_RAMP_S * 1e3:g} ms after the ramp ends. No photocurrent, "
        "`TEST` held at 0 V.",
        "- Start: transient with `uic`, every node at 0 V; no operating point is solved.",
        "- Settings: `R_set` 100 kohm (10 uA) and 1 kohm (1 mA). Fixture: 10 kohm from "
        "`FLAG` to VDD, 10 pF at `FLAG` (record 0004).",
        "- Grid: tt, ff, ss, fs, sf x -40, 27, 125 C x 4.5, 5.0, 5.5 V (45 points).",
        f"- `C_total` = {C_TOTAL}F from `CSET` to ground, the top of the 10 pF to 10 nF "
        "range of records 0004 and 0006. Neither record fixes a value for this case. The "
        "largest one gives the longest nominal flag width (about 10 ms), so a latch set "
        "during the ramp stays set longest and is still visible after VDD reaches 4.5 V. "
        "Other values were not run; with a smaller `C_total` the FLAG / VDD column can "
        "differ.",
        "- Condition 1: largest `V(Q) - V_TH` of `XMFLAG` over the whole window (source at "
        "ground, so `V(Q)` is its `V_GS`; `V_TH` is the model's value at each time point). "
        "Positive fails.",
        f"- Condition 2: lowest `FLAG / VDD` from the instant VDD reaches {BAND_V} V to the "
        f"end. Below {RECEIVER_RATIO} fails.",
        f"- `V_ref` settled: the first time after which `V_ref` stays within "
        f"+/-{SETTLE_TOL * 100:g} % of its value at the end of the observation.",
        "- A unit that times out, does not converge, stops early, lacks a measurement or "
        "prints a simulator error is `error`, never `pass`. So is a passing point whose "
        "verdict the finer step does not reproduce.",
        "",
        "## Step limit and finer-step comparison",
        "",
        *step_lines,
        (f"- Verdict (both conditions, each separately) identical at all {len(graded)} points."
         if not changed else
         f"- Verdict NOT reproduced or not comparable at {len(changed)} point(s): "
         + ", ".join(f"`{c}`" for c in changed)),
        "",
        "## Controls (same checker; tt, 27 C, 5.0 V, 1 ms)",
        "",
        "A scratch copy of the netlist with a 10 ohm resistor holding the latch output `Q` "
        "at VDD (asserted) or at ground (released).",
        "",
        "| control | setting | V_GS - V_TH max (V) | FLAG / VDD min | expected | got | ok |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *control_rows,
        "",
        "## Rail extrema and edge rates",
        "",
        "| ramp | target VDD (V) | min VDD (V) | max VDD (V) | fastest edge (V/s) |",
        "| --- | --- | --- | --- | --- |",
        *extrema,
        "",
        "No clamping applies to this case.",
        "",
        "## Points",
        "",
        "`ov` is the largest `V_GS - V_TH` (V), `ratio` the lowest `FLAG / VDD` after 4.5 V. "
        "`VDD on` and `t on` are where `ov` first turns positive, `t off` where it first "
        "returns to zero or below (`-` if it does not), `t settle` the `V_ref` settling "
        "time. Times are in ms from the start of the ramp.",
        "",
        "| ramp | setting | point | ov | ratio | ov (fine) | ratio (fine) | VDD on | t on "
        "| t off | t settle | V_ref end (V) | verdict |",
        "| " + " | ".join(["---"] * 13) + " |",
        *rows,
        "",
        *bringup_section(results),
        "## Errors",
        "",
        *(errors or ["None."]),
        "",
        "## Provenance",
        "",
        f"- Detector netlist SHA-256: `{detector_sha}`",
        f"- PDK: `{prov['variant']}` `{prov['pdk']}`; engine {', '.join(prov['engines'])}",
        f"- Worker pool: {MAX_WORKERS} requested; reported per submission: "
        f"{', '.join(str(n or 'not reported') for n in prov['max_workers'])}",
        "- Fleet jobs (`klt sim` deck list, backend batch):",
        jobs,
        "",
        "## Raw evidence",
        "",
        f"`sim/tb_immunity/corners/{record_id}/`: `decks/` (every deck and netlist run), "
        "`logs/` (one per unit; `p_` graded, `f_` finer step, `c_` control), `waves/` "
        "(latch `Q`, `V_ref`, `CSET`, VDD, `FLAG`, `V_TH`, `RCMP`, `TRIG`, `QB` for every "
        "graded point that did not "
        "pass, decimated to 50 mV changes), `fleet.json`.",
        "",
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("decks", "submit", "record"))
    parser.add_argument("--work", type=Path, required=True, action="append",
                        help="scratch directory; 'record' accepts several")
    parser.add_argument("--kinds", default="pfc",
                        help="decks: p graded, f finer step, c controls")
    args = parser.parse_args(argv)
    works = [w.resolve() for w in args.work]
    work = works[0]
    if args.command == "decks":
        print(write_decks(work, find_pdk(), args.kinds))
    elif args.command == "submit":
        return submit(work)
    else:
        print(record(works, find_pdk()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

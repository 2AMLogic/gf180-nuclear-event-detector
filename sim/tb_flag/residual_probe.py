"""Split the row 4 width residual into measured intervals at tt, 5 V, 27 C.

Also sizes, in bench-only copies at 10 pF, how the delay responds to the timer
comparator's device dimensions.

python3 -m sim.tb_flag.residual_probe [--stage-point tt|ss] [--record NEW.json]

With --stage-point, split the 10 pF comparator delay at OT1 on the original
fixture, at tt / 27 C / 5 V or ss / 125 C / 5.5 V, with three step limits.

Same fixture, reset, TEST stimulus and FLAG load as ``generate``; only saved
vectors, measurements and (for the repeats) the maximum transient step differ.
With ``--record`` the gzipped raw logs are kept under ``corners/<record stem>``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import os
import platform
import re
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

from design import derive_netlist
from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint
from sim.harness.pdk import find_pdk
from sim.tb_flag import generate as g

# tag, nominal total in pF, maximum step, stop.
RUNS = (
    ("short", 10, "10n", 25e-6),
    ("short_1n", 10, "1n", 25e-6),
    ("short_200p", 10, "200p", 25e-6),
    ("long", 10000, "5u", 20e-3),
    ("fine", 10000, "1u", 20e-3),
)
TIMING_CURRENT = "@m.xdut.xmtc.m0[id]"
# Timer comparator: input-pair tail and second-stage pull-up.
TAIL_CURRENT = "@m.xdut.xmott.m0[id]"
OUT_CURRENT = "@m.xdut.xmot2p.m0[id]"
# Sensitivity only, in bench-side copies at 10 pF: {"instance:dimension": scale}.
# None of these is a proposed correction or changes the committed design.
TRIALS = {
    "tail_w_x4": {"XMOTT:w": 4},
    "tail_w_x16": {"XMOTT:w": 16},
    "second_stage_w_quarter": {"XMOT2N:w": 0.25, "XMOT2P:w": 0.25},
    "second_stage_pullup_w_x4": {"XMOT2P:w": 4},
    "mirror_l_quarter": {"XMOTNM:l": 0.25, "XMOTNP:l": 0.25},
    "input_pair_l_quarter": {"XMOTM:l": 0.25, "XMOTP:l": 0.25},
    "tail_x16_mirror_input_l_quarter": {
        "XMOTT:w": 16, "XMOTNM:l": 0.25, "XMOTNP:l": 0.25, "XMOTM:l": 0.25, "XMOTP:l": 0.25},
}
EXTRA_SAVE = f"v(cset) v(xdut.vref) v(xdut.rcmp) {TIMING_CURRENT} {TAIL_CURRENT} {OUT_CURRENT}"
# Consecutive intervals from the falling to the rising 0.3 VDD FLAG crossing.
INTERVALS = {
    "start_us": "FLAG falls through 0.3 VDD -> QB falls (timing node released)",
    "ramp_us": "QB falls -> CSET crosses VREF",
    "comparator_us": "CSET crosses VREF -> RCMP reaches 0.2 VDD",
    "latch_us": "RCMP reaches 0.2 VDD -> Q falls through 0.5 VDD",
    "output_us": "Q falls -> FLAG rises through 0.3 VDD",
}
# Signed shares of ramp_us minus R_int x C_total.
RAMP_TERMS = ("swing_us", "current_us", "cap_us")
VALUES = (
    *INTERVALS, *RAMP_TERMS, "width_us", "ideal_us", "residual_us", "closure_us",
    "v_before_test", "v_start", "v_release_min", "v_end", "v_ref", "v_at_rcmp",
    "overdrive_at_rcmp_v", "i_avg_ua", "i_ref_ua",
    "c_total_pf", "c_eff_pf", "i_tail_ua", "i_out_ua",
)


STAGE_POINTS = {"tt": PvtPoint(CORNERS["tt"], 27, 5.0), "ss": PvtPoint(CORNERS["ss"], 125, 5.5)}
STAGE_INTERVALS = {
    "first_stage_us": "CSET crosses VREF rising -> OT1 falls through 1.0 V",
    "second_stage_us": "OT1 falls through 1.0 V -> RCMP rises through 0.2 VDD",
}
STAGE_VALUES = (*STAGE_INTERVALS, "ot1_at_crossing_v", "rcmp_at_boundary_v")


def intervals(tag, total, stages=False):
    """Control lines run after the receiver measurement of one transient."""
    half = "$&half"
    lines = [
        "let const.half = v(vdd)[0]/2",
        "let const.rtrip = 0.4*const.half",
        "let ramp = v(cset) - v(xdut.vref)",
        f"meas tran trel when v(xdut.qb)={half} td={g.ONSET} fall=1",
        f"meas tran tramp when ramp=0 td={g.ONSET} rise=1",
        f"meas tran trcmp when v(xdut.rcmp)=$&rtrip td={g.ONSET} rise=1",
        f"meas tran tq when v(xdut.q)={half} td={g.ONSET} fall=1",
        "meas tran vbefore find v(cset) at=1.9u",
        "meas tran vstart find v(cset) at=$&trel",
        "meas tran vend find v(cset) at=$&tramp",
        "meas tran vmin min v(cset) from=$&trel to=$&tramp",
        "meas tran vref find v(xdut.vref) at=$&tramp",
        "meas tran vtrip find v(cset) at=$&trcmp",
        "meas tran overdrive find ramp at=$&trcmp",
        f"meas tran qramp integ {TIMING_CURRENT} from=$&trel to=$&tramp",
        f"meas tran itail find {TAIL_CURRENT} at=$&tramp",
        f"meas tran iout find {OUT_CURRENT} at=$&tramp",
        "let iavg = abs(qramp)/(tramp-trel)",
        "let ctot = (const.lumped_pf + const.cset_pin_pf)*1e-12",
        "let swing = vend-vstart",
        "let ceff = abs(qramp)/swing",
        "let ideal = const.rint_mohm*1e6*ctot",
        "let iref = const.rint_a",
        "let vr = const.rint_mohm*1e6*iref",
        f"let const.start_us_{tag} = 1e6*(trel-asserted)",
        f"let const.ramp_us_{tag} = 1e6*(tramp-trel)",
        f"let const.comparator_us_{tag} = 1e6*(trcmp-tramp)",
        f"let const.latch_us_{tag} = 1e6*(tq-trcmp)",
        f"let const.output_us_{tag} = 1e6*(asserted+width-tq)",
        f"let const.swing_us_{tag} = 1e6*ctot*(swing-vr)/iref",
        f"let const.current_us_{tag} = 1e6*ctot*swing*(1/iavg-1/iref)",
        f"let const.cap_us_{tag} = 1e6*(ceff-ctot)*swing/iavg",
        f"let const.width_us_{tag} = 1e6*width",
        f"let const.ideal_us_{tag} = 1e6*ideal",
        f"let const.residual_us_{tag} = residual*{total:g}/100",
        # Width minus ideal, minus every term above: an arithmetic check.
        (f"let const.closure_us_{tag} = const.width_us_{tag} - const.ideal_us_{tag}"
         f" - const.start_us_{tag} - const.comparator_us_{tag} - const.latch_us_{tag}"
         f" - const.output_us_{tag} - const.swing_us_{tag} - const.current_us_{tag}"
         f" - const.cap_us_{tag}"),
        f"let const.v_before_test_{tag} = vbefore",
        f"let const.v_start_{tag} = vstart",
        f"let const.v_end_{tag} = vend",
        f"let const.v_release_min_{tag} = vmin",
        f"let const.v_ref_{tag} = vref",
        f"let const.v_at_rcmp_{tag} = vtrip",
        f"let const.overdrive_at_rcmp_v_{tag} = overdrive",
        f"let const.i_avg_ua_{tag} = 1e6*iavg",
        f"let const.i_ref_ua_{tag} = 1e6*iref",
        f"let const.c_total_pf_{tag} = 1e12*ctot",
        f"let const.c_eff_pf_{tag} = 1e12*ceff",
        f"let const.i_tail_ua_{tag} = 1e6*abs(itail)",
        f"let const.i_out_ua_{tag} = 1e6*abs(iout)",
    ]
    if stages:
        # OT1 drives the second-stage NMOS gate. Keep the same absolute gate
        # level at both points, and measure how far RCMP has risen there.
        lines += [
            f"meas tran tgate when v(xdut.ot1)=1 td={g.ONSET} fall=1",
            "meas tran gate_at_ramp find v(xdut.ot1) at=$&tramp",
            "meas tran output_at_gate find v(xdut.rcmp) at=$&tgate",
            f"let const.first_stage_us_{tag} = 1e6*(tgate-tramp)",
            f"let const.second_stage_us_{tag} = 1e6*(trcmp-tgate)",
            f"let const.ot1_at_crossing_v_{tag} = gate_at_ramp",
            f"let const.rcmp_at_boundary_v_{tag} = output_at_gate",
        ]
    return lines


def declare_constants(commands):
    """Create persistent scalars before the first analysis switches plots.

    In ngspice 46, assigning const.name from an analysis plot can update a
    vector in the const plot only if that vector already exists there.
    """
    names = re.findall(r"^ *let const\.(\w+) *=", "\n".join(commands), re.MULTILINE)
    declarations = [f"let {name} = 0" for name in dict.fromkeys(names)]
    return ["setplot const", *declarations, *commands]


def analyses(runs=RUNS, stages=False):
    """The generated analyses, with interval measurements added to each run."""
    lines = []
    pending = iter(runs)
    run = None
    for line in g.analyses(runs):
        if line.startswith("save v(flag)"):
            line += " " + EXTRA_SAVE
            if stages:
                line += " v(xdut.ot1)"
        if line.startswith("alter cext = ") and run is not None:
            lines += intervals(run[0], run[1], stages)
        if line.startswith("alter cext = "):
            run = next(pending)
        lines.append(line)
        if line.startswith("let const.rint_mohm"):
            lines.append(f"let const.rint_a = {g.RINT_CURRENT}")
    return declare_constants(lines + intervals(run[0], run[1], stages))


def capture_inputs():
    """Check the captured row 4 inputs before deriving any diagnostic variant."""
    source = testbench.load(g.HERE)
    detector = g.bc.detector_text()
    schematic = g.bc.DETECTOR.with_suffix(".sch").read_text(encoding="utf-8")
    if derive_netlist.derive(schematic, g.bc.SUBCKT) != detector:
        raise ValueError("stale detector: run python3 design/derive_netlist.py --check")
    for path, expected in g.files(detector).items():
        if path.name == testbench.MANIFEST_NAME:
            captured = source.captured_manifest()
        else:
            captured = source.captured_netlist()
        if captured != expected.encode("utf-8"):
            raise ValueError(f"stale input: {path}")
    return source, schematic, detector


def scaled_schematic(schematic, scales):
    """Resize symbols before derivation so their diffusion geometry tracks W and L."""
    for key, scale in scales.items():
        instance, dim = key.split(":")
        name = re.escape(instance.removeprefix("X"))
        pattern = rf"(\{{name={name}\b[^{{}}]*?\s{dim.upper()}=)([0-9.]+)u(?=[\s}}])"
        schematic, count = re.subn(
            pattern, lambda m: m[1] + f"{float(m[2])*scale:g}u", schematic,
        )
        if count != 1:
            raise ValueError(f"expected one {instance} {dim}, found {count}")
    return schematic


def resized(schematic, scales):
    detector = derive_netlist.derive(scaled_schematic(schematic, scales), g.bc.SUBCKT)
    return ("* Bench-only resized schematic copy.\n" + g.fragment(detector)).encode("utf-8")


def bench(source, runs, stages=False):
    """Specialize the validated bench, keeping its fixture and simulator options."""
    manifest = json.loads(source.captured_manifest())
    run_manifest = g.manifest(runs)
    measures = run_manifest["measure"]
    measures.pop("step_delta_us", None)
    values = (*VALUES, *STAGE_VALUES) if stages else VALUES
    for tag, *_ in runs:
        measures.update({f"{n}_{tag}": f"const.{n}_{tag}" for n in values})
    manifest.update(analyses=analyses(runs, stages), measure=measures, checks=run_manifest["checks"])
    return replace(
        source,
        manifest_bytes=(json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
        analyses=tuple(manifest["analyses"]), measure=measures, checks=manifest["checks"],
    )


def prepare_record(record):
    """Create both parents and catch an occupied name before simulation."""
    logs = g.HERE / "corners" / record.stem
    for path in (record, logs):
        if os.path.lexists(path):
            raise FileExistsError(f"records are append-only: {path} exists")
        path.parent.mkdir(parents=True, exist_ok=True)
    return logs


def publish_record(record, logs, evidence, raw_logs):
    """Stage complete files on their destination filesystems. Publish JSON last."""
    with (tempfile.TemporaryDirectory(dir=logs.parent) as log_stage,
          tempfile.TemporaryDirectory(dir=record.parent) as record_stage):
        bundle = Path(log_stage) / "logs"
        bundle.mkdir()
        for name, raw in raw_logs.items():
            (bundle / f"{name}.log.gz").write_bytes(gzip.compress(raw.read_bytes(), mtime=0))
        staged = Path(record_stage) / "record.json"
        staged.write_text(json.dumps(evidence, indent=2, allow_nan=False) + "\n", encoding="utf-8")

        logs.mkdir()  # Exclusive even if two runs passed the initial check.
        try:
            bundle.replace(logs)
            os.link(staged, record)  # Exclusive publication of the complete JSON.
        except BaseException:
            shutil.rmtree(logs)
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage-point", choices=STAGE_POINTS,
                        help="measure both comparator stages at 10 pF on the named baseline point")
    parser.add_argument("--record", type=Path, help="create a new JSON evidence file")
    parser.add_argument("--supersedes", nargs=2, metavar=("RECORD_ID", "REASON"),
                        help="identify the earlier record and why this run supersedes it")
    args = parser.parse_args(argv)
    try:
        source, schematic, detector = capture_inputs()
        logs = prepare_record(args.record) if args.record else None
    except (OSError, ValueError, g.bc.DetectorError, derive_netlist.DeriveError) as exc:
        parser.error(str(exc))
    if args.supersedes:
        prior, reason = args.supersedes
        if not args.record or Path(prior).name != prior or not reason.strip() or not (
                g.HERE / "records" / f"{prior}.json").is_file():
            parser.error("--supersedes requires --record, an existing record ID and a reason")
    stages = args.stage_point is not None
    runs = tuple(run for run in RUNS if run[1] == 10) if stages else RUNS
    tb = bench(source, runs, stages)
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        parser.error(toolchain.format_drifts(drifts))

    point = STAGE_POINTS[args.stage_point or "tt"]
    git = report.git_provenance(g.HERE.parents[1])
    (g.HERE / "_build").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="residual-", dir=g.HERE / "_build"))
    testbench.freeze(tb, work / "frozen")
    result = runner.run_point(tb, pdk, point, work, num_threads=1, timeout_s=1800)
    evidence = {
        "scope": ("10 pF timer comparator stage delays on the captured detector." if stages
                  else "Diagnostic of the row 4 width residual at one nominal point."),
        "git": git,
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "point": point.as_dict(),
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine,
        "schematic_sha256": g.bc.sha256(schematic),
        "detector_sha256": g.bc.sha256(detector),
        "source_manifest_sha256": source.manifest_sha256,
        "fragment_sha256": tb.netlist_sha256,
        "manifest_sha256": tb.manifest_sha256,
        "runs": {tag: {"nominal_pf": pf, "max_step": step, "stop_s": stop}
                 for tag, pf, step, stop in runs},
        "intervals": INTERVALS,
        "simulator_status": result.status,
        "diagnostic": result.message,
        "measurements": result.measurements,
        "failures": report.evaluate_checks(tb.checks, [result], {}),
    }
    if stages:
        evidence.update(stage_intervals=STAGE_INTERVALS, options=tb.options, num_threads=1)
    if args.supersedes:
        evidence.update(supersedes=prior, supersession_reason=reason)
    raw_logs = {"design": work / f"{point.corner_id}.log"}
    trials = evidence["trials"] = {}
    trial_template = bench(source, RUNS[:1])
    for label, scales in ({} if stages else TRIALS).items():
        trial = replace(trial_template, netlist_bytes=resized(schematic, scales))
        testbench.freeze(trial, work / label / "frozen")
        outcome = runner.run_point(trial, pdk, point, work / label, num_threads=1, timeout_s=1800)
        raw_logs[label] = work / label / f"{point.corner_id}.log"
        trials[label] = {
            "scales": scales,
            "manifest_sha256": trial.manifest_sha256,
            "fragment_sha256": trial.netlist_sha256,
            "simulator_status": outcome.status,
            "diagnostic": outcome.message,
            "measurements": outcome.measurements,
            "failures": report.evaluate_checks(trial.checks, [outcome], {}),
        }
    if args.record:
        publish_record(args.record, logs, evidence, raw_logs)
    print(f"Decks and raw logs: {work}")
    for name in (*VALUES, *(STAGE_VALUES if stages else ())):
        row = "".join(f"{result.measurements.get(f'{name}_{t}', float('nan')):14.6g}"
                      for t, *_ in runs)
        print(f"{name:16s}{row}")
    print(result.status, result.message, [f["measurement"] for f in evidence["failures"]])
    for label, trial in trials.items():
        m = trial["measurements"]
        print(label, trial["simulator_status"], *(
            f"{n}={m.get(n + '_short', float('nan')):.5g}"
            for n in ("comparator_us", "residual_us", "width_us", "i_tail_ua", "c_total_pf")))
    statuses = [result.status, *(t["simulator_status"] for t in trials.values())]
    return 0 if all(s == "ok" for s in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())

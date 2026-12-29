"""Split the row 4 width residual into measured intervals at tt, 5 V, 27 C.

Also sizes, in bench-only copies at 10 pF, how the delay responds to the timer
comparator's device dimensions.

python3 -m sim.tb_flag.residual_probe [--record NEW.json]

Same fixture, reset, TEST stimulus and FLAG load as ``generate``; only saved
vectors, measurements and (for the repeats) the maximum transient step differ.
With ``--record`` the gzipped raw logs are kept under ``corners/<record stem>``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import platform
import re
import tempfile
from dataclasses import replace
from pathlib import Path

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
    "v_start", "v_release_min", "v_ref", "v_at_rcmp", "i_avg_ua", "i_ref_ua",
    "c_total_pf", "c_eff_pf", "i_tail_ua", "i_out_ua",
)


def intervals(tag, total):
    """Control lines run after the receiver measurement of one transient."""
    half = "$&half"
    return [
        "let const.half = v(vdd)[0]/2",
        "let const.rtrip = 0.4*const.half",
        "let ramp = v(cset) - v(xdut.vref)",
        f"meas tran trel when v(xdut.qb)={half} td={g.ONSET} fall=1",
        f"meas tran tramp when ramp=0 td={g.ONSET} rise=1",
        f"meas tran trcmp when v(xdut.rcmp)=$&rtrip td={g.ONSET} rise=1",
        f"meas tran tq when v(xdut.q)={half} td={g.ONSET} fall=1",
        "meas tran vstart find v(cset) at=1.9u",
        "meas tran vmin min v(cset) from=$&trel to=$&tramp",
        "meas tran vref find v(xdut.vref) at=$&tramp",
        "meas tran vtrip find v(cset) at=$&trcmp",
        f"meas tran qramp integ {TIMING_CURRENT} from=$&trel to=$&tramp",
        f"meas tran itail find {TAIL_CURRENT} at=$&tramp",
        f"meas tran iout find {OUT_CURRENT} at=$&tramp",
        "let iavg = abs(qramp)/(tramp-trel)",
        "let ctot = (const.lumped_pf + const.cset_pin_pf)*1e-12",
        "let ceff = iavg*(tramp-trel)/(vref-vstart)",
        "let ideal = const.rint_mohm*1e6*ctot",
        "let iref = const.rint_a",
        "let vr = const.rint_mohm*1e6*iref",
        f"let const.start_us_{tag} = 1e6*(trel-asserted)",
        f"let const.ramp_us_{tag} = 1e6*(tramp-trel)",
        f"let const.comparator_us_{tag} = 1e6*(trcmp-tramp)",
        f"let const.latch_us_{tag} = 1e6*(tq-trcmp)",
        f"let const.output_us_{tag} = 1e6*(asserted+width-tq)",
        f"let const.swing_us_{tag} = 1e6*ctot*((vref-vstart)-vr)/iref",
        f"let const.current_us_{tag} = 1e6*ctot*(vref-vstart)*(1/iavg-1/iref)",
        f"let const.cap_us_{tag} = 1e6*(ceff-ctot)*(vref-vstart)/iavg",
        f"let const.width_us_{tag} = 1e6*width",
        f"let const.ideal_us_{tag} = 1e6*ideal",
        f"let const.residual_us_{tag} = residual*{total:g}/100",
        # Width minus ideal, minus every term above: an arithmetic check.
        (f"let const.closure_us_{tag} = const.width_us_{tag} - const.ideal_us_{tag}"
         f" - const.start_us_{tag} - const.comparator_us_{tag} - const.latch_us_{tag}"
         f" - const.output_us_{tag} - const.swing_us_{tag} - const.current_us_{tag}"
         f" - const.cap_us_{tag}"),
        f"let const.v_start_{tag} = vstart",
        f"let const.v_release_min_{tag} = vmin",
        f"let const.v_ref_{tag} = vref",
        f"let const.v_at_rcmp_{tag} = vtrip",
        f"let const.i_avg_ua_{tag} = 1e6*iavg",
        f"let const.i_ref_ua_{tag} = 1e6*iref",
        f"let const.c_total_pf_{tag} = 1e12*ctot",
        f"let const.c_eff_pf_{tag} = 1e12*ceff",
        f"let const.i_tail_ua_{tag} = 1e6*abs(itail)",
        f"let const.i_out_ua_{tag} = 1e6*abs(iout)",
    ]


def analyses(runs=RUNS):
    """The generated analyses, with interval measurements added to each run."""
    lines = []
    pending = iter(runs)
    run = None
    for line in g.analyses(runs):
        if line.startswith("save v(flag)"):
            line += " " + EXTRA_SAVE
        if line.startswith("alter cext = ") and run is not None:
            lines += intervals(run[0], run[1])
        if line.startswith("alter cext = "):
            run = next(pending)
        lines.append(line)
        if line.startswith("let const.rint_mohm"):
            lines.append(f"let const.rint_a = {g.RINT_CURRENT}")
    return lines + intervals(run[0], run[1])


def resized(fragment, scales):
    """Scale named device dimensions in a bench-only copy of the fragment."""
    for key, scale in scales.items():
        instance, dim = key.split(":")
        fragment, count = re.subn(
            rf"^({instance} .*? {dim}=)([0-9.]+)u",
            lambda m: m[1] + f"{float(m[2])*scale:g}u", fragment, flags=re.MULTILINE,
        )
        if count != 1:
            raise ValueError(f"expected one {instance} {dim}, found {count}")
    return fragment


def bench(runs=RUNS, scales=None):
    """The committed bench with this probe's analyses and measures."""
    tb = testbench.load(g.HERE)
    if scales:
        text = resized(tb.captured_netlist().decode("utf-8"), scales)
        tb = replace(tb, netlist_bytes=text.encode("utf-8"))
    base = g.manifest(runs)
    measures = {k: v for k, v in base["measure"].items() if k != "step_delta_us"}
    for tag, *_ in runs:
        measures.update({f"{n}_{tag}": f"const.{n}_{tag}" for n in VALUES})
    checks = base["checks"]
    manifest = {**base, "analyses": analyses(runs), "measure": measures}
    return replace(
        tb, manifest_bytes=(json.dumps(manifest, indent=2) + "\n").encode("utf-8"),
        analyses=tuple(manifest["analyses"]), measure=measures, checks=checks,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="create a new JSON evidence file")
    args = parser.parse_args(argv)
    detector = g.bc.detector_text()
    tb = bench()
    if tb.captured_netlist() != g.fragment(detector).encode("utf-8"):
        parser.error("stale fixture: run python3 sim/tb_flag/generate.py")
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        parser.error(toolchain.format_drifts(drifts))

    point = PvtPoint(CORNERS["tt"], 27, 5.0)
    git = report.git_provenance(g.HERE.parents[1])
    if args.record and args.record.exists():
        parser.error(f"records are append-only: {args.record} exists")
    (g.HERE / "_build").mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="residual-", dir=g.HERE / "_build"))
    testbench.freeze(tb, work / "frozen")
    result = runner.run_point(tb, pdk, point, work, num_threads=1, timeout_s=1800)
    evidence = {
        "scope": "Diagnostic of the row 4 width residual at one nominal point.",
        "git": git,
        "recorded_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "point": point.as_dict(),
        "pdk": pdk.version, "variant": pdk.variant, "engine": engine,
        "detector_sha256": g.bc.sha256(detector),
        "fragment_sha256": tb.netlist_sha256,
        "manifest_sha256": tb.manifest_sha256,
        "runs": {tag: {"nominal_pf": pf, "max_step": step, "stop_s": stop}
                 for tag, pf, step, stop in RUNS},
        "intervals": INTERVALS,
        "simulator_status": result.status,
        "diagnostic": result.message,
        "measurements": result.measurements,
        "failures": report.evaluate_checks(tb.checks, [result], {}),
    }
    trials = evidence["trials"] = {}
    for label, scales in TRIALS.items():
        trial = bench(RUNS[:1], scales)
        testbench.freeze(trial, work / label / "frozen")
        outcome = runner.run_point(trial, pdk, point, work / label, num_threads=1, timeout_s=1800)
        trials[label] = {
            "scales": scales,
            "fragment_sha256": trial.netlist_sha256,
            "simulator_status": outcome.status,
            "diagnostic": outcome.message,
            "measurements": outcome.measurements,
            "failures": report.evaluate_checks(trial.checks, [outcome], {}),
        }
    text = json.dumps(evidence, indent=2, allow_nan=False) + "\n"
    if args.record:
        logs = g.HERE / "corners" / args.record.stem
        logs.mkdir(parents=True, exist_ok=False)
        for label, folder in (("design", work), *((n, work / n) for n in TRIALS)):
            raw = (folder / f"{point.corner_id}.log").read_bytes()
            (logs / f"{label}.log.gz").write_bytes(gzip.compress(raw, mtime=0))
        with args.record.open("x", encoding="utf-8") as fp:
            fp.write(text)
    print(f"Decks and raw logs: {work}")
    for name in VALUES:
        row = "".join(f"{result.measurements.get(f'{name}_{t}', float('nan')):14.6g}"
                      for t, *_ in RUNS)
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

"""Build the deterministic TEST fixtures from the derived detector (decision 0005)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from sim import bench_common as bc
from sim.tb_flag import generate as flag
from sim.tb_threshold.bench import SETTINGS

HERE = Path(__file__).resolve().parent
K = 2.8
BUDGET = 0.25
CAPS = {"short": (10, 25e-6, "5n"), "long": (10000, 20e-3, "1u")}
# Onset, start of falling edge, end of observation (microseconds).
BASE = (2, 7, 25)
CHAR = {"early": (2, 2.10, 30), "repeat": (32, 33, 60), "held": (62, 94, 120)}
PULSE_FIELDS = (
    "initial",
    "qmax",
    "qbmin",
    "trigbefore",
    "triggered",
    "edge",
    "vhigh",
    "delay_ns",
    "width_us",
    "vol",
    "released",
    "pulses",
    "inj",
    "native",
    "step_ns",
    "bracket_ns",
    "up_step_ns",
    "peak",
    "absmax",
    "flag_at_off",
    "flag_min",
    "trig_max",
)


def fragment(stage, original, *, pin_pf=flag.CSET_PIN):
    tap = "XMTSW SENSE TEST CMT GND "
    if original.count(tap) != 1:
        raise ValueError("expected a single XMTSW from SENSE to CMT")
    # Both zero-volt probes are internal to the measured path. For the
    # control alone leave the drain on an isolated node, as an open bond.
    drain = "open_drain" if stage == "disconnected" else "native"
    clamp = "Btrim tap GND I=min(0,V(limit,GND)-I(Vraw))" if stage == "stress" else ""
    detector = original.replace(
        tap,
        f"""Vdel SENSE tap 0
Vraw tap native 0
{clamp}
XMTSW {drain} TEST CMT GND """,
    )
    windows = CHAR.values() if stage == "characterize" else (BASE,)
    edges = " ".join(f"{on}u 0 {on + 0.002:g}u 1 {off:g}u 1 {off + 0.002:g}u 0" for on, off, _ in windows)
    # Force real solver breakpoints through the response interval. A short
    # PWL on an isolated node stops adding points after the fast edge.
    mesh = []
    for on, off, _ in windows:
        mesh.extend(f"{on + i * 0.002:.3f}u {i % 2}" for i in range(-8, 127))
        # Long-width solves may otherwise step across the ammeter window.
        if off - on > 0.3:
            mesh.extend(f"{on + (off - on) * i / 100:.6f}u {i % 2}" for i in range(73, 98))
    return f"""* Generated row 5 {stage} fixture. Source: {bc.display_path(bc.DETECTOR)}
* Original detector SHA-256 {bc.sha256(original)}. XMTSW drain tap shown below.
{detector}
vdd vdd 0 {{vdd_val}}
vwave wave 0 PWL(0 0 {edges})
{"vlimit xdut.limit 0 1" if stage == "stress" else ""}
btest test 0 v=v(vdd)*v(wave)
.param sw_stat_global=0 sw_stat_mismatch=0
vmesh mesh 0 PWL(0 0 {" ".join(mesh)})
{bc.dut("dut", ("vdd", "0", "sense", "rset", "test", "cset", "pin_f"))}
rset rset 0 100k
iph sense 0 0
itrim vdd xdut.cmpn 0
vpf flag pin_f 0
vpu pu vdd dc 0 ac 1
rpu pu flag 10k
cfload flag 0 {10 - flag.FLAG_PIN:g}p
ccpad cset 0 {flag.CSET_PAD:g}p
ccfix cset 0 {flag.CSET_FIXTURE:g}p
cext cset 0 {flag.external_pf(10, pin_pf):g}p
rhold vdd xdut.q 1
rholdb xdut.qb 0 1
.ic v(xdut.q)=0 v(xdut.qb)={{vdd_val}}
"""


def flag_load():
    return [
        "alter rhold=1",
        "alter rholdb=1",
        "ac lin 1 1Meg 1Meg",
        "let pin_pf = real(imag(i(vpf)/v(pin_f))/(2*pi*1e6))*1e12",
        "let load = (10-pin_pf)*1e-12",
        "alter cfload=$&load",
        "let flag_total = @cfload[capacitance]*1e12+pin_pf",
        "alter rhold=1e16",
        "alter rholdb=1e16",
    ]


def trip_sweep(source, start, stop, step):
    """Row 2 rising TRIG crossing. A completed sweep without a trip returns -1."""
    return [
        f"dc {source} {start:.12g} {stop:.12g} {step:.12g}",
        # DC current sweeps expose the swept source as i-sweep.
        'let x = "i-sweep"',
        "let cmp = v(xdut.trig)/v(vdd)-0.5",
        "let cross = -1",
        "if (cmp[0] lt 0) and (vecmax(cmp) ge 0)",
        "  meas dc cross when cmp=0 rise=1",
        "end",
        # A short solve cannot supply a valid trip or calibration.
        f"if abs(x[length(x)-1]-({stop:.12g})) gt {abs(step) * 0.1:.12g}",
        "  echo INCOMPLETE_DC_SWEEP",
        "  quit 2",
        "end",
    ]


def set_stress(iset, spread, accuracy):
    low = K * max(0, 1 - spread) * iset
    upper = (1 + accuracy) * iset
    # At constant target sense current, find the extra reference-leg current
    # where TRIG rises, sweeping from the untripped side. Then verify with
    # a fresh *increasing* sense-current sweep with the trim held fixed.
    return [
        f"alter iph={upper:.12g}",
        *trip_sweep("itrim", 0.4 * iset, 0, -0.0001 * iset),
        "if cross lt 0",
        "  echo TRIP_TRIM_UNAVAILABLE",
        "  quit 2",
        "end",
        "let const.trim = cross",
        "alter itrim=$&cross",
        "alter iph=0",
        f"alter vlimit={low:.12g}",
    ]


def pulse_measurements(on, off, end, start):
    # The start window is the full reset period for the first edge. For a
    # repeated pulse it is the preceding 2 us of recovered operation.
    end_s = end * 1e-6
    return [
        *flag.receiver(end_s, f"{on}u", f"{start}u"),
        "let qr = v(xdut.q)/v(vdd)",
        "let qbr = v(xdut.qb)/v(vdd)",
        f"meas tran qmax max qr from={start}u to={on}u",
        f"meas tran qbmin min qbr from={start}u to={on}u",
        *flag.trigger_check(f"{on}u", f"{off + 0.002:g}u", f"{start}u"),
        "let test50 = v(test)/v(vdd)-0.5",
        f"meas tran edge when test50=0 rise=1 td={on}u",
        "let high = v(test)/v(vdd)",
        f"meas tran vhigh max high from={on}u to={off}u",
        "let delay_ns = -1",
        "let bracket_ns = -1",
        "if asserted ge 0",
        "  let delay_ns = (asserted-edge)*1e9",
        "  let bracket_ns = (time[firstlow]-time[beforelow])*1e9",
        "end",
        "let up_step_ns = -1",
        "if width gt 0",
        "  let up_step_ns = (time[firstup]-time[beforeup])*1e9",
        "end",
        "let width_us = width*1e6",
        "let fr = v(flag)/v(vdd)",
        "let tr = v(xdut.trig)/v(vdd)",
        f"meas tran flag_at_off find fr at={off}u",
        f"meas tran flag_min min fr from={on}u to={end}u",
        f"meas tran trig_max max tr from={on}u to={end}u",
        "let branch_abs = abs(i(v.xdut.vdel))",
        f"meas tran peak max i(v.xdut.vdel) from={on}u to={end}u",
        f"meas tran absmax max branch_abs from={on}u to={end}u",
        "let last = length(time)-1",
        "let prev = time[0,last-1]",
        "let next = time[1,last]",
        f"let step_ns = 1e9*vecmax((next-prev)*((next ge {on}u) and (prev le {on + 0.202:g}u)))",
        # Count new contiguous low intervals only after FLAG goes strictly
        # above VIL. Touching VIL from below does not start another pulse.
        "let pulses = 0",
        "let below = firstlow",
        "while below lt sample_count",
        "  let pulses = pulses+1",
        "  let above = vecmin(sample + sample_count*(outside or (sample le below) or (vil le 0)))",
        "  let below = vecmin(sample + sample_count*(outside or (sample le above) or (vil ge 0)))",
        "end",
        # During the active plateau, away from MOS gate feedthrough.
        f"meas tran inj avg i(v.xdut.vdel) from={on + (off - on) * 0.75:g}u to={on + (off - on) * 0.95:g}u",
        f"meas tran native avg i(v.xdut.vraw) from={on + (off - on) * 0.75:g}u to={on + (off - on) * 0.95:g}u",
    ]


def manifest(stage, spreads=None, accuracies=None, *, pin_pf=flag.CSET_PIN):
    analyses = [
        "save v(vdd) v(flag) v(pin_f) i(vpf) v(test) v(xdut.q) v(xdut.qb)",
        "save v(xdut.trig) i(v.xdut.vdel) i(v.xdut.vraw)",
    ]
    measures = {}
    checks = {}

    def retain(names, suffix):
        for name in names:
            key = f"{name}_{suffix}"
            analyses.append(f"let const.{key} = {name}")
            measures[key] = f"const.{key}"

    for setting, (resistance, iset) in SETTINGS.items():
        analyses += [f"alter rset={resistance:g}", "alter iph=0", "alter itrim=0", *flag_load()]
        retain(["flag_total"], setting)
        checks[f"flag_total_{setting}"] = {"min": 9.999, "max": 10.001}
        if stage == "stress":
            analyses += set_stress(iset, spreads[setting], accuracies[setting])
        if stage in ("normal", "stress"):
            analyses += trip_sweep("iph", 0, 2 * iset, 0.0005 * iset)
            analyses += ["let rise = cross", "alter iph=0"]
            retain(["rise"], setting)
            if stage == "stress":
                analyses += ["let trim_amp = const.trim"]
                retain(["trim_amp"], setting)
        caps = CAPS if stage in ("normal", "stress") else {"short": CAPS["short"]}
        for cap, (total, stop, step) in caps.items():
            if stage == "characterize":
                stop = 120e-6
            # As in row 4, the 10 nF transients need the tighter tolerance: at
            # the default one accepted step can jump the latch's reset and
            # leave it at its balance point (issue #118). The DC sweeps and
            # the 10 pF transients keep the default.
            if cap == "long":
                analyses.append(f"option reltol={flag.LONG_RELTOL}")
            analyses += [
                f"alter cext={flag.external_pf(total, pin_pf):.12g}p",
                f"tran {step} {stop:g} 0 {step}",
                f"if time[length(time)-1] lt {stop * (1 - 1e-9):.12g}",
                "  echo INCOMPLETE_TRANSIENT",
                "  quit 2",
                "end",
            ]
            windows = CHAR if stage == "characterize" else {cap: (*BASE[:2], stop * 1e6)}
            for tag, (on, off, end) in windows.items():
                analyses += pulse_measurements(on, off, end, on - 2)
                retain(PULSE_FIELDS, f"{setting}_{tag}")
            analyses.append("destroy $curplot")
            if cap == "long":
                analyses.append("option reltol=1e-3")
    return {
        "name": "tb_bit",
        "description": "Decision 0005 " + stage,
        "netlist": "tb_bit.spice",
        "netlist_provenance": f"schematic ({stage} TEST fixture with current probe)",
        "nominal_supply_v": 5,
        "supply_tolerance": 0.1,
        "temperatures_c": [-40, 27, 125],
        "corners": ["mos"],
        "options": ["method=gear"],
        "analyses": analyses,
        "measure": measures,
        "checks": checks,
    }


def files(detector=None):
    source = bc.detector_text() if detector is None else detector
    return {HERE / "testbench" / "tb_bit.spice": fragment("normal", source)}


if __name__ == "__main__":
    raise SystemExit(bc.run_generator("tb_bit", files()))

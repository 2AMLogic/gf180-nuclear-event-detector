"""Generate the row 4 fixture and its batch-harness manifest (decision 0004)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench_common as bc

HERE = Path(__file__).resolve().parent
BENCH = "tb_flag"
# pF. Centre the fixed external parts on the nominal pre-layout pin estimates.
CSET_PIN = 0.106
CSET_PAD = 2.966   # midpoint of the in_s PAD values in decision 0004
CSET_FIXTURE = 0.50
FLAG_PIN = 0.076
FLAG_PAD = 2.79    # bi_t PAD, tt_025C_5v00
FLAG_RECEIVER = 5.0
FLAG_FIXTURE = 10 - FLAG_PIN - FLAG_PAD - FLAG_RECEIVER

# tag, nominal total in pF, maximum step, stop. Include a paired convergence
# run on the same 10 nF fixture; the finer run changes only the maximum step.
RUNS = (
    ("short", 10, "10n", 25e-6),
    ("long", 10000, "5u", 20e-3),
    ("fine", 10000, "1u", 20e-3),
)
ONSET = "2u"
TEST_END = "3.002u"
# Solver tolerance for the 10 nF transients. At ngspice's default 1e-3 one
# accepted step can jump the latch's regenerative reset and leave it at its
# unstable balance point; see sim/tb_flag_reset (issue #118). No ratified
# threshold or width limit depends on this setting. It is the default of
# ``long_reltol``; a caller that needs another value passes its own.
LONG_RELTOL = "1e-4"
WIDTH_LIMIT = {"min": 0.70, "max": 1.30}
ALLOCATIONS = {"resistive": 24, "capacitive": 4, "residual": 2}
# The poly rt2 element is oriented from its interior towards RINT.
RINT_CURRENT = "-@r.xdut.xrpint.rt2[i]"
RINT_MOHM = f"v(xdut.rint)/({RINT_CURRENT})/1e6"
PULSE_MEASURES = ("initial", "qbefore", "qbbefore", "triggered", "asserted", "vol", "released", "holdmargin", "wratio",
            "lasttime", "width", "cratio", *ALLOCATIONS)


def external_pf(total, pin_pf=CSET_PIN):
    return total - pin_pf - CSET_PAD - CSET_FIXTURE


def fragment(detector=None, *, pin_pf=CSET_PIN):
    if detector is None:
        detector = bc.detector_text()
    header = bc.header(BENCH, "Row 4 TEST-edge fixture, loads in pF.", detector)
    return "\n".join(header) + "\n" + detector + f"""
vdd vdd 0 {{vdd_val}}
vtest test 0 PWL(0 0 {ONSET} 0 2.002u {{vdd_val}} 3u {{vdd_val}} {TEST_END} 0)
{bc.dut("dut", ("vdd", "0", "sense", "rset", "test", "pin_c", "pin_f"))}
rset rset 0 100k

* Ideal sense sources separate DUT pin current from the external load.
vpc cset pin_c 0
vpf flag pin_f 0
vpu pu vdd dc 0 ac 1
rpu pu flag 10k
cfpad flag 0 {FLAG_PAD:g}p
cfrx flag 0 {FLAG_RECEIVER:g}p
cffix flag 0 {FLAG_FIXTURE:g}p
ccpad cset 0 {CSET_PAD:g}p
ccfix cset 0 {CSET_FIXTURE:g}p
cext cset 0 {external_pf(10, pin_pf):.10g}p

* Hold the actual output driver on for DC V_OL and the pin loading measurements.
* Open the probe and latch holds before each reset-initialized transient.
rhold vdd xdut.q 1
rholdb xdut.qb 0 1
vscale scale 0 PWL(0 0 20u 0 220u 1 240u 1 440u 0)
bprobe vp 0 v=v(scale)*v(xdut.vref)
rprobe vp cset 1
.ic v(xdut.q)=0 v(xdut.qb)={{vdd_val}}
"""


def receiver(stop, onset=ONSET, initial_start="0"):
    """Measure the first contiguous low pulse; absent crossings are electrical misses.

    Interpolate between the first sample strictly across V_IL and its
    predecessor. A touch of V_IL does not end the low interval.
    """
    return [
        "let vil = v(flag) - 0.3*v(vdd)",
        "let vih = v(flag) - 0.7*v(vdd)",
        f"meas tran initial min vih from={initial_start} to={onset}",
        "let sample_count = length(time)",
        "let sample = vector(sample_count)",
        "let lasttime = time[sample_count-1]",
        f"let outside = (time lt {onset}) or (time gt {stop})",
        "let asserted = -1",
        "let width = 0",
        f"meas tran vol min v(flag) from={onset} to={stop}",
        "let released = 0",
        # Offset excluded indices so vecmin returns the first eligible sample.
        "let firstlow = vecmin(sample + sample_count*(outside or (vil ge 0)))",
        "if (initial ge 0) and (firstlow gt 0) and (firstlow lt sample_count)",
        "  let beforelow = firstlow-1",
        ("  let asserted = time[firstlow] - vil[firstlow]*(time[firstlow]-time[beforelow])"
         "/(vil[firstlow]-vil[beforelow])"),
        "  let firstup = vecmin(sample + sample_count*(outside or (sample le firstlow) or (vil le 0)))",
        "  if firstup lt sample_count",
        "    let beforeup = firstup-1",
        ("    let deasserted = time[firstup] - vil[firstup]*(time[firstup]-time[beforeup])"
         "/(vil[firstup]-vil[beforeup])"),
        "    let width = deasserted - asserted",
        "    meas tran vol min v(flag) from=$&asserted to=$&deasserted",
        "    let nextlow = vecmin(sample + sample_count*(outside or (sample le firstup) or (vil ge 0)))",
        # The sustained-release check starts from this same sample.
        "    let firsthigh = vecmin(sample + sample_count*(outside or (sample lt firstup) or (vih lt 0)))",
        "    let released = firsthigh lt nextlow",
        "  else",
        f"    meas tran vol min v(flag) from=$&asserted to={stop}",
        "  end",
        "end",
    ]


def trigger_check(onset=ONSET, test_end=TEST_END, initial_start="0"):
    """Time the excursion that first reaches V_IH during TEST against FLAG assertion."""
    return [
        "let trigvil = v(xdut.trig) - 0.3*v(vdd)",
        "let trigvih = v(xdut.trig) - 0.7*v(vdd)",
        f"meas tran trigbefore max trigvil from={initial_start} to={onset}",
        f"let outside_test = (time lt {onset}) or (time gt {test_end})",
        "let trighigh = vecmin(sample + sample_count*(outside_test or (trigvih lt 0)))",
        "let triggered = 0",
        "if (trigbefore le 0) and (trighigh lt sample_count) and (asserted gt 0)",
        # Walk back from that high to the most recent low. Earlier bumps
        # cannot supply this excursion's crossing time.
        "  let triglow = vecmax(sample * ((sample lt trighigh) and (trigvil le 0)))",
        "  let leaving = triglow + 1",
        ("  let trigtime = time[triglow] - trigvil[triglow]*(time[leaving]-time[triglow])"
         "/(trigvil[leaving]-trigvil[triglow])"),
        f"  let triggered = (trigtime ge {onset}) and (trigtime le asserted)",
        "end",
    ]


def sustained_release():
    """Require FLAG to stay at V_IH from its first qualifying release to the end.

    Follows ``receiver``, whose ``released`` says only that a high was reached.
    ``holdmargin`` is the minimum of v(flag) - 0.7 v(vdd), in volts, over every
    sample from ``firsthigh`` (the receiver's own qualifying high, inclusive)
    through the observation end; -1 when FLAG never released, in which case
    ``released`` stays zero and ``firsthigh`` may be absent.
    """
    return [
        "let holdmargin = -1",
        "if released gt 0",
        "  let held = (outside eq 0) and (sample ge firsthigh)",
        "  let holdmargin = vecmin(vih*held + 1k*(1 - held))",
        "  let released = holdmargin ge 0",
        "end",
    ]


def analyses(runs=RUNS, *, pin_pf=CSET_PIN, long_reltol=LONG_RELTOL):
    lines = [
        "op",
        "let const.dc_vol_v = v(flag)",
        "let const.dc_gate_ratio = v(xdut.q)/v(vdd)",
        f"let const.rint_mohm = {RINT_MOHM}",
        "ac lin 1 1Meg 1Meg",
        "let const.flag_pin_pf = real(imag(i(vpf)/v(pin_f))/(2*pi*1e6)*1e12)",
        # Set the receiver fixture to the specified loaded total at this PVT.
        f"let flag_fixture = (10 - {FLAG_PAD + FLAG_RECEIVER:g} - const.flag_pin_pf)*1e-12",
        "if flag_fixture gt 0",
        "  alter cffix = $&flag_fixture",
        "end",
        "save i(vpc) v(pin_c)",
        "tran 100n 445u 0 100n",
        # Equal up/down ramps cancel the conductive pin current integrated
        # over bias. Opposite displacement currents add in the difference.
        "meas tran qup integ i(vpc) from=20u to=220u",
        "meas tran qdown integ i(vpc) from=240u to=440u",
        "meas tran vlo find v(pin_c) at=20u",
        "meas tran vhi find v(pin_c) at=220u",
        "let const.cset_pin_pf = (qup-qdown)/(2*(vhi-vlo))*1e12",
        "let const.fixture_pf = @cffix[capacitance]*1e12",
        "let flag_lumped_pf = (@cffix[capacitance]+@cfrx[capacitance]+@cfpad[capacitance])*1e12",
        "let const.flag_total_pf = flag_lumped_pf + const.flag_pin_pf",
        "alter rprobe = 1e16",
        "alter rhold = 1e16",
        "alter rholdb = 1e16",
        "save v(flag) v(vdd) v(xdut.trig) v(xdut.q) v(xdut.qb)",
    ]
    for tag, total, step, stop in runs:
        if total == 10000:
            lines.append(f"option reltol={long_reltol}")
        lines += [
            f"alter cext = {external_pf(total, pin_pf):.10g}p",
            "let const.lumped_pf = (@cext[capacitance]+@ccpad[capacitance]+@ccfix[capacitance])*1e12",
            f"tran {step} {stop:g} 0 {step}",
            *receiver(stop),
            *sustained_release(),
            "let qratio = v(xdut.q)/v(vdd)",
            "let qbratio = v(xdut.qb)/v(vdd)",
            f"meas tran qbefore max qratio from=0 to={ONSET}",
            f"meas tran qbbefore min qbratio from=0 to={ONSET}",
            *trigger_check(),
            f"let wratio = width/{total:g}u",  # 1 MOhm x 1 pF = 1 us
            f"let cratio = (const.lumped_pf + const.cset_pin_pf)/{total:g}",
            "let resistive = 100*(const.rint_mohm - 1)",
            "let capacitive = 100*const.rint_mohm*(cratio - 1)",
            "let residual = 0",
            "if width gt 0",
            "  let residual = 100*(wratio - const.rint_mohm*cratio)",
            "end",
        ]
        for name in PULSE_MEASURES:
            lines.append(f"let const.{name}_{tag} = {name}")
    return lines


def manifest(runs=RUNS, *, pin_pf=CSET_PIN, long_reltol=LONG_RELTOL):
    measures = {name: f"const.{name}" for name in (
        "dc_vol_v", "dc_gate_ratio", "rint_mohm", "cset_pin_pf", "flag_pin_pf", "flag_total_pf", "fixture_pf",
    )}
    checks = {
        "dc_vol_v": {"max": 1},
        "dc_gate_ratio": {"min": 0.99},
        "rint_mohm": {"min_exclusive": 0},
        "cset_pin_pf": {"min": 0},
        "flag_pin_pf": {"min": 0},
        # 0.001 pF numerical readback tolerance on the 10 pF receiver load.
        "flag_total_pf": {"min": 9.999, "max": 10.001},
    }
    for tag, _, _, stop in runs:
        limits = {
            "initial": {"min": 0}, "qbefore": {"max": 0.3}, "qbbefore": {"min": 0.7},
            "triggered": {"min": 1},
            "vol": {"max": 1}, "released": {"min": 1}, "wratio": WIDTH_LIMIT,
            "lasttime": {"min": stop},
        }
        for name in PULSE_MEASURES:
            measures[f"{name}_{tag}"] = f"const.{name}_{tag}"
        for name, limit in limits.items():
            checks[f"{name}_{tag}"] = limit
        for name, bound in ALLOCATIONS.items():
            checks[f"{name}_{tag}"] = {"min": -bound, "max": bound}
    if runs == RUNS:
        measures["step_delta_us"] = "1e6*(const.width_long-const.width_fine)"
    return {
        "name": BENCH, "description": "Flag output at both programmed endpoints (row 4).",
        "claim": "Decision 0004 deterministic levels, fixed-nominal widths and signed allocations under the estimated loads.",
        "netlist": "tb_flag.spice", "netlist_provenance": "schematic (embedded derived detector)",
        "nominal_supply_v": 5, "supply_tolerance": 0.1, "temperatures_c": [-40, 27, 125],
        "corners": ["mos"], "options": ["method=gear"],
        "analyses": bc.declare_constants(analyses(runs, pin_pf=pin_pf, long_reltol=long_reltol)),
        "measure": measures, "checks": checks,
        "evidence": {"notes": [
            "Receiver margins use instantaneous VDD. A missing V_IL crossing pair fails width. In that case width and the unavailable residual are encoded as zero; the allocation table marks the missing measurement.",
            "CSET totals include a fixed 2.966 pF pad, 0.50 pF fixture, the external part and the pin capacitance estimated from matched 200 us ramps over the timing swing. FLAG includes a 2.79 pF pad, 5 pF receiver, fixture and measured asserted-state pin capacitance.",
            f"The 10 nF transients run at reltol {long_reltol}; the 10 pF run and the operating points keep ngspice's default (issue #118).",
            "Pre-layout estimates. Pad, package and part tolerances, frequency-dependent pin loading, R_int voltage coefficient, local resistor spread and physical junction leakage at the VDD-tied well (0007) remain unverified.",
        ]},
    }


def files(detector=None):
    return {
        HERE / "testbench" / "tb_flag.spice": fragment(detector),
        HERE / "testbench" / "tb.json": json.dumps(manifest(), indent=2) + "\n",
    }


if __name__ == "__main__":
    raise SystemExit(bc.run_generator(BENCH, files()))

"""Settled-rail step and ripple fixtures for decisions 0005 and 0006."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from sim.harness.corners import PvtPoint, build_grid, resolve_corners, supply_points
from sim.tb_immunity import powerup

FREQUENCIES = (1_000, 10_000, 100_000, 1_000_000, 10_000_000)
AMPLITUDE = 0.25
STEP_RATE = 10e6  # V/s
ISET = {"10uA": 1e-5, "1mA": 1e-3}
MIN_CYCLES = 4
MIN_RIPPLE_S = 20e-6


@dataclass(frozen=True)
class Case:
    point: PvtPoint
    setting: str
    kind: str
    hz: float = 0
    amp: float = AMPLITUDE

    @property
    def uid(self):
        if not self.hz:
            return f"{self.kind}_{self.setting}_{self.point.corner_id}"
        return f"{self.kind}_{self.hz:.0f}Hz_{self.amp:g}V_{self.setting}_{self.point.corner_id}"

    @property
    def primary_step(self):
        return min(1e-6, 1 / (128 * self.hz)) if self.hz else 1e-9

    @property
    def tmax(self):
        return self.primary_step / 2 if self.kind == "fine" else self.primary_step

    @property
    def onset(self):
        # Keep the same prehistory when halving the maximum integration step.
        return max(1e-6, 16 * self.primary_step)

    @property
    def step_end_v(self):
        delta = 0.5 if self.kind == "up" else -0.5
        return min(5.75, max(4.25, self.point.vdd + delta))

    @property
    def end(self):
        if self.hz:
            cycles = max(MIN_CYCLES, math.ceil(MIN_RIPPLE_S * self.hz - 1e-9))
            return self.onset + cycles / self.hz
        return self.onset + abs(self.step_end_v - self.point.vdd) / STEP_RATE + 2e-6


def primary_cases():
    grid = build_grid(resolve_corners(["mos"]), powerup.TEMPERATURES_C, supply_points(5, 0.10))
    cases = []
    for point in grid:
        for setting in ISET:
            cases.extend(Case(point, setting, direction) for direction in ("up", "down"))
            cases.extend(Case(point, setting, "ripple", f) for f in FREQUENCIES)
    return cases


def deck(case, pdk):
    """The unmodified detector is a staged include, with DSENSE inside it."""
    p, start, end = case.point, case.onset, case.end
    root = f"$PDK_ROOT/{pdk.variant}"
    if case.hz:
        rail = f"SIN({p.vdd:g} {case.amp:g} {case.hz:g} {start:.12g})"
    else:
        edge_end = start + abs(case.step_end_v - p.vdd) / STEP_RATE
        rail = f"PWL(0 {p.vdd:g} {start:.12g} {p.vdd:g} {edge_end:.12g} {case.step_end_v:g})"

    vectors = (
        "v(vdd) v(flag) v(xdut.q) v(xdut.qb) v(xdut.trig) v(xdut.vref) "
        "v(sense) v(cset) @d.xdut.dsense[cd] @d.xdut.dsense[capcur] i(vphot)"
    )
    # For the positive control, measure a rising DC trip on this very netlist.
    # The transient then holds twice the programmed current for half a cycle.
    iph, dc = "0", []
    if case.kind == "pulse":
        on, off = (start + n / case.hz for n in (1.25, 1.75))
        current = 2 * ISET[case.setting]
        iph = (
            f"PWL(0 0 {on:.12g} 0 {on + 2e-9:.12g} {current:g} "
            f"{off:.12g} {current:g} {off + 2e-9:.12g} 0)"
        )
        dc = [
            f"dc Iph 0 {current:g} {ISET[case.setting] / 1000:g}",
            f"meas dc trip_a when v(xdut.trig)={p.vdd / 2:g} rise=1",
        ]
    fault = []
    if case.kind == "forced":
        fault = [
            (
                f"Vfault fault 0 PWL(0 0 {start + 1 / case.hz:.12g} 0 "
                f"{start + 1 / case.hz + 2e-9:.12g} 1)"
            ),
            "Sfault flag 0 fault 0 fixture_switch",
            ".model fixture_switch sw(ron=10 roff=1e15 vt=0.5)",
        ]
    return "\n".join(
        [
            f"* tb_immunity {case.uid}",
            f'.include "{root}/{pdk.design_include_rel}"',
            *(f'.lib "{root}/{pdk.model_lib_rel}" {s}' for s in p.corner.sections),
            f".temp {p.temp_c:g}",
            '.include "detector.spice"',
            f"Vdd vdd 0 {rail}",
            "Vtest test 0 0",
            f"Rset rset 0 {powerup.SETTINGS[case.setting]}",
            f"Cset cset 0 {powerup.C_TOTAL}",
            "Rpu vdd flag 10k",
            "Cl flag 0 10p",
            f"XDUT vdd 0 sense rset test cset flag {powerup.SUBCKT}",
            "Vphot sense iph 0",
            f"Iph iph 0 {iph}",
            *fault,
            f".ic v(xdut.q)=0 v(xdut.qb)={p.vdd:g}",
            ".control",
            "set num_threads=1",
            "set numdgt=15",
            "set wr_singlescale",
            "save " + vectors,
            *dc,
            f"tran {case.tmax:.12g} {end:.12g} 0 {case.tmax:.12g}",
            "wrdata wave.txt " + vectors,
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )


class Sample(NamedTuple):
    t: float
    vdd: float
    flag: float
    q: float
    qb: float
    trig: float
    ref: float
    sense: float
    cset: float
    cj: float
    displacement: float
    iph: float


def measure(case, rows):
    """All solver samples, including the onset and the final rail hold."""
    if (
        not rows
        or any(not all(map(math.isfinite, r)) for r in rows)
        or rows[0].t > case.onset / 2
        or abs(rows[-1].t - case.end) > case.tmax * 0.01
    ):
        raise ValueError("incomplete or non-finite transient")
    if any(b.t <= a.t or b.t - a.t > case.tmax * 1.001 for a, b in zip(rows, rows[1:])):
        raise ValueError("invalid sample spacing or integration step")
    if any(r.vdd <= 0 or (r.t > 0 and r.cj <= 0) for r in rows):
        raise ValueError("nonpositive rail or DSENSE capacitance")

    # Include the last sample before the guard window and the last before the
    # stimulus. A delayed SIN need not place a sample at precisely its onset.
    first = next(i for i, r in enumerate(rows) if r.t >= case.onset / 2)
    last = next(i for i, r in enumerate(rows) if r.t >= case.onset)
    pre = rows[max(0, first - 1) : last]
    active = rows[last - 1 :]
    if len(pre) < 3:
        raise ValueError("too few samples in quiet window")
    swing = max(max(v) - min(v) for v in zip(*(r[2:9] for r in pre)))
    initial = {
        "pre_flag_min": min(r.flag / r.vdd for r in pre),
        "pre_q_max": max(r.q / r.vdd for r in pre),
        "pre_qb_min": min(r.qb / r.vdd for r in pre),
        "pre_trig_max": max(r.trig / r.vdd for r in pre),
        "pre_swing_v": swing,
        "pre_cj_f": pre[-1].cj,
    }
    ready = (
        initial["pre_flag_min"] >= powerup.RECEIVER_RATIO
        and initial["pre_q_max"] <= 0.3
        and initial["pre_qb_min"] >= 0.7
        and initial["pre_trig_max"] <= 0.3
        and swing <= 0.01
        and all(abs(r.vdd - case.point.vdd) < 1e-6 for r in pre)
    )

    low = min(active, key=lambda r: r.flag / r.vdd)
    edges = []
    for a, b in zip(active, active[1:]):
        interval = b.t - a.t
        edges.append((b.vdd - a.vdd) / interval)
    peak = max(abs(r.displacement) for r in active)
    result = dict(
        **initial,
        min_ratio=low.flag / low.vdd,
        min_time_s=low.t,
        min_vih_margin_v=min(r.flag - powerup.RECEIVER_RATIO * r.vdd for r in active),
        latch_set=any(r.q > 0.5 * r.vdd for r in active),
        trig_high=any(r.trig > 0.5 * r.vdd for r in active),
        rail_min_v=min(r.vdd for r in active),
        rail_max_v=max(r.vdd for r in active),
        min_edge_v_us=min(edges) / 1e6,
        max_edge_v_us=max(edges) / 1e6,
        peak_junction_a=peak,
        peak_over_iset=peak / ISET[case.setting],
    )
    if not ready:
        return dict(result, verdict="error", reason="latch, receiver or analog bias unsettled")
    expected = (
        (case.point.vdd - case.amp, case.point.vdd + case.amp)
        if case.hz
        else sorted((case.point.vdd, case.step_end_v))
    )
    if case.hz:
        target = 2 * math.pi * case.hz * case.amp / 1e6
        expected_edges = (-target, target)
    else:
        expected_edges = (0, STEP_RATE / 1e6) if case.kind == "up" else (-STEP_RATE / 1e6, 0)
    if any(
        abs(result[k] - v) > max(1e-6, abs(v) * 0.01)
        for k, v in zip(("min_edge_v_us", "max_edge_v_us"), expected_edges)
    ):
        return dict(result, verdict="error", reason="measured slew differs from the requested stimulus")
    if max(abs(result[k] - v) for k, v in zip(("rail_min_v", "rail_max_v"), expected)) > 0.001:
        return dict(result, verdict="error", reason="measured rail did not span the stimulus")

    if case.kind == "pulse":
        on = case.onset + 1.25 / case.hz
        before = [r for r in active if r.t <= on]
        # Requiring the low *during* the current pulse distinguishes capture
        # from a later ripple failure. The companion quiet deck is checked too.
        during = [r for r in active if on <= r.t <= on + 0.5 / case.hz]
        result.update(
            before_pulse_min=min(r.flag / r.vdd for r in before),
            during_pulse_min=min(r.flag / r.vdd for r in during),
            delivered_a=max(r.iph for r in during),
        )
    return dict(result, verdict="pass" if result["min_vih_margin_v"] >= 0 else "fail")


def evaluate(case, status, log, wave: Path):
    if status != "pass":
        return {"verdict": "error", "reason": f"simulator status {status}"}
    values, error = powerup.parse_log(log, ("trip_a",) if case.kind == "pulse" else ())
    if error:
        return {"verdict": "error", "reason": error}
    try:
        with wave.open() as f:
            rows = [Sample(*map(float, line.split())) for line in f if line.strip()]
        result = measure(case, rows)
        if case.kind == "pulse":
            if values["trip_a"] <= 0:
                raise ValueError("nonpositive rising DC trip")
            result.update(values)
        return result
    except (ValueError, OSError, TypeError) as exc:
        return {"verdict": "error", "reason": str(exc)}


def worst_ripple(cases, results):
    measured = [c for c in cases if c.kind == "ripple" and results[c.uid]["verdict"] != "error"]
    return min(measured, key=lambda c: (results[c.uid]["min_ratio"], c.uid), default=None)


def large_ripple_controls(cases):
    low = next(c for c in cases if is_nominal(c) and c.setting == "10uA" and c.hz)
    return [replace(low, kind="large", hz=f, amp=a) for a in (0.5, 1.0) for f in FREQUENCIES]


def is_nominal(case):
    p = case.point
    return p.corner.name == "tt" and p.temp_c == 27 and p.vdd == 5


def cuts(cases, results):
    """A frequency cut at fixed amplitude and an amplitude cut at fixed frequency.

    Group each PVT, setting and amplitude separately. Characterize the lowest
    failing frequency and worst receiver ratio even if they are different.
    """
    groups = {}
    for c in cases:
        if c.kind in ("ripple", "large"):
            groups.setdefault((c.point.corner_id, c.setting, c.amp), []).append(c)
    for group in groups.values():
        failed = [c for c in group if results[c.uid]["verdict"] == "fail"]
        if failed:
            first = min(failed, key=lambda c: c.hz)
            worst = min(failed, key=lambda c: (results[c.uid]["min_ratio"], c.uid))
            yield group, first, worst


def checks(cases, results):
    extra = []
    natural_fault = any(c.kind == "large" and results[c.uid]["verdict"] == "fail" for c in cases)
    for setting in ISET:
        nominal = [c for c in cases if c.kind == "ripple" and is_nominal(c) and c.setting == setting]
        # Prefer 100 kHz. A measured quiet companion establishes causality if
        # this circuit already fails the target ripple at the preferred frequency.
        baseline = min(
            nominal,
            key=lambda c: (results[c.uid]["verdict"] != "pass", abs(math.log10(c.hz / 100_000)), c.hz),
        )
        extra.append(replace(baseline, kind="pulse"))
        if setting == "10uA" and not natural_fault:
            extra.append(replace(baseline, kind="forced"))
    worst = worst_ripple(cases, results)
    if worst:
        extra.append(replace(worst, kind="fine"))
    for group, first, weak in cuts(cases, results):
        extra.extend(replace(weak, kind="amplitude", amp=i * weak.amp / 10) for i in range(10))
        lower = [c.hz for c in group if c.hz < first.hz and results[c.uid]["verdict"] == "pass"]
        if lower:
            low = max(lower)
            extra.extend(
                replace(first, kind="frequency", hz=round(low + i * (first.hz - low) / 10))
                for i in range(1, 10)
            )
    # Two amplitude cuts at the same PVT and frequency can ask for the same deck.
    return list(dict.fromkeys(extra))

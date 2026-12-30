"""Grade sampled currents and receiver waveforms. Times are in seconds."""
from __future__ import annotations

import math

from sim.tb_flag.generate import WIDTH_LIMIT

from .decks import LIMIT, NOMINAL_WIDTH, ONSET, OP_VALUES, STOP

TIME, IPH, SENSE, PG, TRIG, Q, FLAG = range(7)


def crossing_time(a, b, column, level):
    return a[TIME] + (b[TIME] - a[TIME]) * (level - a[column]) / (b[column] - a[column])


def edges(rows, column, level):
    """Crossings as (direction, time, index after crossing), ignoring touches."""
    old_sign = 0
    events = []
    for i, row in enumerate(rows):
        value = row[column] - level
        if value == 0:
            continue
        sign = 1 if value > 0 else -1
        if old_sign and old_sign != sign:
            events.append((sign, crossing_time(rows[i - 1], row, column, level), i))
        old_sign = sign
    return events


def excess_charge(rows, trip):
    """Trapezoids above trip, with boundary triangles cut at the crossing."""
    charge = 0.0
    for a, b in zip(rows, rows[1:]):
        x, y = a[IPH] - trip, b[IPH] - trip
        if max(x, y) <= 0:
            continue
        dt = b[TIME] - a[TIME]
        if min(x, y) < 0:
            dt *= max(x, y) / abs(y - x)
        charge += dt * (max(0, x) + max(0, y)) / 2
    return charge


def first_edge(rows, column, level, direction):
    return next((t for d, t, _ in edges(rows, column, level) if d == direction and t >= ONSET),
                None)


def receiver(rows, vdd):
    vil, vih = 0.3 * vdd, 0.7 * vdd
    idle = min(r[FLAG] for r in rows if r[TIME] <= ONSET)
    changes = edges(rows, FLAG, vil)
    fall = next((i for i, (d, t, _) in enumerate(changes) if d < 0 and t >= ONSET), None)
    assertion = release = high = width = vol = None
    if fall is not None:
        _, assertion, lo = changes[fall]
        hi = len(rows)
        if fall + 1 < len(changes):
            _, release, hi = changes[fall + 1]
            width = release - assertion
            next_low = changes[fall + 2][2] if fall + 2 < len(changes) else len(rows)
            for i in range(hi, next_low):
                if rows[i][FLAG] >= vih:
                    high = crossing_time(rows[i - 1], rows[i], FLAG, vih)
                    break
        vol = min(r[FLAG] for r in rows[lo:hi])
    return dict(idle_min_v=idle, asserted_s=assertion, deasserted_s=release,
                released_to_vih_s=high, width_s=width, pulse_low_v=vol)


def verdict(flag, trip_time, vdd):
    if flag["idle_min_v"] < 0.7 * vdd:
        return "not captured", "invalid output: FLAG not released before pulse"
    if flag["asserted_s"] is None:
        return "not captured", "never asserted"
    if flag["asserted_s"] < trip_time:
        return "not captured", "invalid output: assertion before rising trip"
    if flag["released_to_vih_s"] is None or flag["pulse_low_v"] > 1:
        return "not captured", "invalid output: receiver levels"
    if not WIDTH_LIMIT["min"] * NOMINAL_WIDTH <= flag["width_s"] <= WIDTH_LIMIT["max"] * NOMINAL_WIDTH:
        return "not captured", "invalid output: contiguous low width"
    if flag["asserted_s"] - trip_time > LIMIT:
        return "late", "delay exceeds 200 ns"
    return "on time", ""


def grade(case, rows, op):
    if (len(rows) < 2 or any(len(r) != 7 or not all(map(math.isfinite, r)) for r in rows)
            or rows[0][TIME] != 0 or rows[-1][TIME] < STOP * (1 - 1e-10)
            or any(a[TIME] >= b[TIME] for a, b in zip(rows, rows[1:]))):
        raise ValueError(f"{case.id}: incomplete or malformed transient")
    if (any(not math.isfinite(op[k]) for k in OP_VALUES) or op["geff_s"] <= 0
            or not 0 < op["cj_f"] < op["csense_f"] or op["flag_pin_f"] < 0
            or op["flag_external_f"] <= 0
            or not math.isclose(op["flag_pin_f"] + op["flag_external_f"], 10e-12,
                                rel_tol=1e-5)):
        raise ValueError(f"{case.id}: invalid fixture or operating-point diagnostics")
    peak = max(r[IPH] for r in rows)
    if not math.isclose(peak, case.peak, rel_tol=1e-6):
        raise ValueError(f"{case.id}: measured peak {peak} differs from requested {case.peak}")
    flag = receiver(rows, case.point.vdd)
    result = dict(point=case.point.corner_id, setting=case.setting, shape=case.shape,
                  kind=case.kind, trip_a=case.trip, actual_peak_a=peak,
                  observed_through_s=rows[-1][TIME], **op, **flag)
    trip_edges = edges(rows, IPH, case.trip)
    if case.kind == "control":
        if trip_edges:
            raise ValueError(f"{case.id}: negative control crossed trip")
        quiet = flag["idle_min_v"] >= 0.7 * case.point.vdd and flag["asserted_s"] is None
        return dict(result, verdict="quiet" if quiet else "false flag")
    if [direction for direction, _, _ in trip_edges] != [1, -1]:
        raise ValueError(f"{case.id}: expected one above-trip interval")
    rise, fall = (t for _, t, _ in trip_edges)
    if rise < ONSET or rows[-1][TIME] < max(rise + 500e-9, fall):
        raise ValueError(f"{case.id}: incomplete pulse observation")
    charge = excess_charge(rows, case.trip)
    pole = op["csense_f"] / op["geff_s"]
    needed = pole * 0.25 * case.trip
    label, reason = verdict(flag, rise, case.point.vdd)
    stages = {
        "photocurrent": rise,
        "SENSE": first_edge(rows, SENSE, op["sense_trip"], -1),
        "PG": first_edge(rows, PG, op["pg_trip"], -1),
        "TRIG": first_edge(rows, TRIG, 0.5 * case.point.vdd, 1),
        "Q": first_edge(rows, Q, 0.5 * case.point.vdd, 1),
        "FLAG": flag["asserted_s"],
    }
    gaps = {}
    for (a, t), (b, u) in zip(stages.items(), list(stages.items())[1:]):
        if t is not None and u is not None and u >= t:
            gaps[f"{a} to {b}"] = u - t
    return dict(result, verdict=label, reason=reason, trip_rise_s=rise, trip_fall_s=fall,
                time_above_trip_s=fall-rise, excess_charge_c=charge, csense_over_geff_s=pole,
                charge_needed_c=needed, charge_margin_c=charge-needed,
                delay_s=None if flag["asserted_s"] is None else flag["asserted_s"]-rise,
                landmarks_s=stages, stage_intervals_s=gaps)

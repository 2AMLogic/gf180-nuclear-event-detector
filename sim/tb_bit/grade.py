"""Reduce measured currents and receiver crossings to decision 0005 checks."""

from __future__ import annotations

from sim.tb_bit.generate import BASE, BUDGET, CAPS, CHAR, PULSE_FIELDS, SETTINGS, K


def case_rows(stage, points, results):
    """Emit a row even for a missing/failed simulation; never grade partial scalars."""
    received = {result.point.corner_id: result for result in results}
    expected = {point.corner_id for point in points}
    if len(received) != len(results) or received.keys() - expected:
        raise ValueError(f"{stage}: duplicate or unexpected simulation result")
    tags = CHAR if stage == "characterize" else CAPS if stage != "disconnected" else ("short",)
    rows = []
    for point in points:
        result = received.get(point.corner_id)
        for setting, (_, iset) in SETTINGS.items():
            for tag in tags:
                row = {
                    "stage": stage,
                    "point": point.corner_id,
                    "setting": setting,
                    "case": tag,
                    "iset": iset,
                    "errors": [],
                    "misses": [],
                    "margins": {},
                }
                rows.append(row)
                if result is None or result.status != "ok":
                    message = (result.message or result.status) if result else "missing simulation"
                    row["errors"].append(message)
                    continue
                m = result.measurements
                row.update({name: m[f"{name}_{setting}_{tag}"] for name in PULSE_FIELDS})
                row["flag_pf"] = m[f"flag_total_{setting}"]
                if stage in ("normal", "stress"):
                    rise = m[f"rise_{setting}"]
                    row["rise"] = rise if rise > 0 else None
                    row["overdrive"] = row["inj"] / rise if rise > 0 else None
                    row["k_delivered"] = row["inj"] / iset
                    row["deviation"] = row["k_delivered"] / K - 1
                if stage == "stress":
                    row["trim_amp"] = m[f"trim_amp_{setting}"]
    return rows


def current_budgets(rows):
    """Take independent extrema across every normal point and both timing loads."""
    budgets = {}
    for setting in SETTINGS:
        measured = [r for r in rows if r["setting"] == setting and "inj" in r]
        trips = [abs(r["rise"] / r["iset"] - 1) for r in measured if r["rise"] is not None]
        a = max(trips, default=None)
        deviations = [r["deviation"] for r in measured]
        s = max(map(abs, deviations), default=None)
        floor = 1.25 * (1 + a) / (1 - s) if a is not None and s is not None and s < 1 else None
        budgets[setting] = {
            "a": a,
            "s": s,
            "min_dev": min(deviations, default=None),
            "max_dev": max(deviations, default=None),
            "k_floor": floor,
            "floor_margin": K - floor if floor is not None else None,
            "stress_s": max(BUDGET, s or 0),
            "stress_a": max(BUDGET, a or 0),
            "complete": bool(trips) and len(trips) == sum(r["setting"] == setting for r in rows),
        }
    return budgets


def grade(row, budgets, matched=None):
    """Signed margins keep their native units; negative values miss the bound."""
    if row["errors"]:
        return

    def limit(name, margin):
        row["margins"][name] = margin
        if margin < 0:
            row["misses"].append(name)

    stage, tag = row["stage"], row["case"]
    onset = (CHAR[tag] if stage == "characterize" else BASE)[0]
    # Fixture errors must not look like measured electrical failures.
    if abs(row["flag_pf"] - 10) > 0.001:
        row["errors"].append("FLAG load outside 10 ± 0.001 pF")
    if abs(row["edge"] - (onset + 0.001) * 1e-6) > 1e-12 or abs(row["vhigh"] - 1) > 0.001:
        row["errors"].append("TEST edge or active swing")
    if row["step_ns"] > 2.01 or row["step_ns"] <= 0:
        row["errors"].append("response time resolution")

    limit("initial FLAG", row["initial"])
    limit("initial Q", 0.3 - row["qmax"])
    limit("initial QB", row["qbmin"] - 0.7)
    limit("initial TRIG", -row["trigbefore"])
    if stage == "characterize":
        return
    if stage == "disconnected":
        limit("open branch peak A", 1e-12 - row["absmax"])
        limit("FLAG stays high", row["flag_min"] - 0.7)
        limit("TRIG stays low", 0.3 - row["trig_max"])
        limit("control pulses", -row["pulses"])
        if (
            not matched
            or matched["errors"]
            or matched["qmax"] > 0.3
            or matched["qbmin"] < 0.7
            or matched["initial"] < 0
            or matched["trigbefore"] > 0
            or matched["triggered"] != 1
            or matched["inj"] <= 0
            or abs(matched["edge"] - row["edge"]) > 1e-12
        ):
            row["errors"].append("matched connected assertion unavailable")
        return

    budget = budgets[row["setting"]]
    if stage == "normal":
        limit("spread", BUDGET - abs(row["deviation"]))
        if row["rise"] is not None:
            limit("accuracy", BUDGET - abs(row["rise"] / row["iset"] - 1))
        limit("chosen k", K - 2.1)
        if budget["floor_margin"] is None:
            row["misses"].append("no finite measured floor")
        else:
            limit("measured k floor", budget["floor_margin"])
    else:
        target = K * (1 - budget["stress_s"])
        upper = 1 + budget["stress_a"]
        if target < 0:
            row["misses"].append("no positive low-spread current")
        elif abs(row["k_delivered"] - target) > 0.001 or row["peak"] / row["iset"] > target + 0.001:
            row["errors"].append("low-current stress calibration")
        if row["rise"] is not None and abs(row["rise"] / row["iset"] - upper) > 0.001:
            row["errors"].append("upper-trip stress calibration")
    if row["overdrive"] is None:
        row["misses"].append("no rising trip")
    else:
        limit("overdrive", row["overdrive"] - 1.25)
    if not row["triggered"]:
        row["misses"].append("comparator excursion")
    if row["pulses"] == 0:
        row["misses"].append("no capture")
    if row["bracket_ns"] <= 0:
        row["misses"].append("no qualified assertion")
    else:
        limit("delay ns", 200 - row["delay_ns"])
        limit("causal delay ns", row["delay_ns"])
        limit("low V", 1 - row["vol"])
    if row["width_us"] <= 0:
        row["misses"].append("incomplete width")
    else:
        nominal_us = CAPS[tag][0]  # 1 Mohm x C in pF
        limit("minimum width us", row["width_us"] - 0.7 * nominal_us)
        limit("maximum width us", 1.3 * nominal_us - row["width_us"])
    if not row["released"]:
        row["misses"].append("missing release")


def status(row):
    return "error" if row["errors"] else "fail" if row["misses"] else "pass"

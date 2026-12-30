"""Per-endpoint evidence for the row 4 grid (decision 0004)."""


def summarize(record, results, tb):
    lines = [
        "",
        "### Receiver and width allocation at each programmed endpoint",
        "",
        ("Signed terms are percentage points of the fixed nominal. Limits are ±24, ±4 and ±2. "
        "The 10 nF step comparison is the primary width (5 µs maximum step) minus "
        "the width on the identical fixture with a 1 µs maximum step."),
        "",
        ("| PVT point | Nominal C (pF) | Estimated total (pF) | DC low (V) | Pulse low (V) | "
        "Width (µs) | Released to VIH | Min hold margin (V) | R | C | Residual | Step Δ (µs) | Failed checks |"),
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    failures = record["checks"]["failures"]
    worst = {}
    for result in results:
        point = result.point.corner_id
        m = result.measurements
        for tag, total in (("short", 10), ("long", 10000), ("fine", 10000)):
            row = [f"`{point}`", f"{total} (1 µs step)" if tag == "fine" else str(total)]
            if result.status != "ok":
                row += ["—"] * 10 + [result.message or result.status]
            else:
                width = m[f"width_{tag}"]
                terms = [m[f"{name}_{tag}"] for name in ("resistive", "capacitive", "residual")]
                misses = []
                for failure in failures:
                    name = failure["measurement"]
                    common = not name.endswith(("_short", "_long", "_fine"))
                    endpoint = name.endswith("_" + tag)
                    if failure["at"] == point and (common or endpoint):
                        misses.append(name)
                row += [
                    f"{total * m[f'cratio_{tag}']:.4f}", f"{m['dc_vol_v']:.5f}",
                    f"{m[f'vol_{tag}']:.5f}" if m[f"asserted_{tag}"] >= 0 else "no assertion",
                    f"{width * 1e6:.4f}" if width else "missing crossing",
                    "yes" if m[f"released_{tag}"] else "no",
                    f"{m[f'holdmargin_{tag}']:+.4f}" if f"holdmargin_{tag}" in m else "—",  # older runs
                    f"{terms[0]:+.4f}", f"{terms[1]:+.4f}", f"{terms[2]:+.4f}" if width else "—",
                    f"{m['step_delta_us']:+.4f}" if tag == "long" and width and m["width_fine"] else "—",
                    ", ".join(misses) or "none",
                ]
                errors = {"resistance share": terms[0], "capacitance share": terms[1]}
                if width:
                    errors.update({"width error": 100*(m[f"wratio_{tag}"]-1), "residual": terms[2]})
                for label, value in errors.items():
                    if label not in worst or abs(value) > abs(worst[label][0]):
                        worst[label] = value, point, total
            lines.append("| " + " | ".join(row) + " |")
    lines.append("")
    for label, (value, point, total) in worst.items():
        lines.append(f"- Worst measured {label} was {value:+.4f} points at `{point}`, {total} pF.")
    return lines

"""Per-point reset-drive margins for the 10 nF latch (issue #118)."""


def summarize(record, results, tb):
    lines = [
        "", "### Reset drive against switching requirement", "",
        "Times are relative to the detector's Q = QB crossover. `req` is the drive-cut "
        "requirement, `drive` and `settle` come from the 2 ns run, and `drive 0.5 ns` checks "
        "them. The grid-setting columns give FLAG/VDD at 19 ms (reltol 1e-3; a value below "
        "0.7 did not release).", "",
        "| PVT point | RCMP at crossover (/VDD) | Req (ns) | Drive (ns) | Drive 0.5 ns (ns) | "
        "Margin (ns) | Settle (ns) | Drive/settle | 5 µs grid FLAG | 1 µs grid FLAG |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    ok = [r for r in results if r.status == "ok"]
    for r in results:
        point = f"`{r.point.corner_id}`"
        if r.status != "ok":
            lines.append(f"| {point} | {r.message or r.status} |" + " |" * 8)
            continue
        m = r.measurements
        lines.append(
            f"| {point} | {m['vx_f2']:.3f} | {m['req_ns']:g} | {m['drive_f2']:.1f} | "
            f"{m['drive_f05']:.1f} | {m['margin_ns']:.1f} | {m['settle_f2']:.2f} | "
            f"{m['drive_f2'] / m['settle_f2']:.0f} | {m['flag19_g5u']:.3f} | {m['flag19_g1u']:.3f} |")
    if ok:
        def worst(name, pick):
            r = pick(ok, key=lambda r: r.measurements[name])
            return f"{r.measurements[name]:.3g} at `{r.point.corner_id}`"
        ratio = min(ok, key=lambda r: r.measurements["drive_f2"] / r.measurements["settle_f2"])
        lines += [
            "",
            f"- Worst margin (drive − requirement): {worst('margin_ns', min)} ns.",
            f"- Worst slack (drive − settling): {worst('slack_ns', min)} ns; worst ratio "
            f"{ratio.measurements['drive_f2'] / ratio.measurements['settle_f2']:.0f} at "
            f"`{ratio.point.corner_id}`.",
            f"- Largest requirement: {worst('req_ns', max)} ns.",
            f"- Largest relative drive change, 2 ns to 0.5 ns: {worst('drive_change', max)}.",
        ]
    return lines

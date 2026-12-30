"""Per-point reset-drive margins for the 10 nF latch (issue #118)."""


def summarize(record, results, tb):
    lines = [
        "", "### Reset drive against switching requirement", "",
        ("Times are relative to the detector's Q = QB crossover. The crossover instant comes "
         "from `meas`, which returns 7 significant digits (10 ns steps at 8-12 ms), so `req`, "
         "`drive` and `settle` each carry about +/-5 ns. `margin` (clamp instant to end of "
         "drive) and `slack` (settled to end of drive) are differences within a run, where "
         "that rounding cancels. `req` is the drive-cut requirement from the 2 ns run's "
         "crossover. The grid-setting columns give FLAG/VDD at 19 ms (reltol 1e-3; a value "
         "below 0.7 did not release)."), "",
        ("| PVT point | RCMP at crossover (/VDD) | Req (ns) | Drive (ns) | Drive 0.5 ns (ns) | "
         "Margin (ns) | Margin 0.5 ns (ns) | Settle (ns) | Slack (ns) | 5 us grid FLAG | "
         "1 us grid FLAG |"),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    ok = [r for r in results if r.status == "ok"]
    for r in results:
        point = f"`{r.point.corner_id}`"
        if r.status != "ok":
            lines.append(f"| {point} | {r.message or r.status} |" + " |" * 9)
            continue
        m = r.measurements
        lines.append(
            f"| {point} | {m['vx_f2']:.3f} | {m['req_ns']:g} | {m['drive_f2']:.1f} | "
            f"{m['drive_f05']:.1f} | {m['margin_ns']:.1f} | {m['margin_fine_ns']:.1f} | "
            f"{m['settle_f2']:.2f} | {m['slack_ns']:.1f} | {m['flag19_g5u']:.3f} | "
            f"{m['flag19_g1u']:.3f} |")
    if ok:
        def worst(name, pick):
            r = pick(ok, key=lambda r: r.measurements[name])
            return f"{r.measurements[name]:.3g} at `{r.point.corner_id}`"
        lines += [
            "",
            f"- Worst margin, 2 ns run: {worst('margin_ns', min)} ns.",
            f"- Worst margin, 0.5 ns run: {worst('margin_fine_ns', min)} ns.",
            f"- Worst slack (settled to end of drive): {worst('slack_ns', min)} ns.",
            f"- Largest requirement: {worst('req_ns', max)} ns (+/-5 ns).",
            f"- Largest settle: {worst('settle_f2', max)} ns (+/-5 ns).",
            f"- Largest relative drive change, 2 ns to 0.5 ns: {worst('drive_change', max)}.",
        ]
    return lines

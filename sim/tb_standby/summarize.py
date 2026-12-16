"""Report standby margin only for settled, released samples (record 0008)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "tb_standby_generate", Path(__file__).resolve().with_name("generate.py")
)
generate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(generate)


def summarize(record: dict, results: list, tb) -> list[str]:
    table = generate.setting_table()
    intervals = len(table) - 1
    lines = [
        "",
        "### Standby margin at every grid point (record 0008)",
        "",
        "Each row gives the smallest margin among settled settings with FLAG released. "
        "The initialization column lists excluded R_set values. Currents are in uA.",
        "",
        "| Point | Min margin | R_set | I_set | Limit | I_VDD | Initialization or FLAG failure | "
        "Unverified intervals |",
        "|---|---|---|---|---|---|---|---|",
    ]
    worst = None
    for r in results:
        row = f"| `{r.point.corner_id}`"
        if r.status != "ok":
            lines.append(f"{row} | - | - | - | - | - | {r.status} | {intervals} |")
            continue
        valid = []
        excluded = []
        m = r.measurements
        for text, _, iset in table:
            tag = generate._tag(iset)
            if not m[f"settled_{tag}"]:
                excluded.append(f"{text} unsettled")
            elif m[f"vflagr_{tag}"] < generate.VIH_RATIO:
                excluded.append(f"{text} FLAG low")
            else:
                valid.append((m[f"margin_{tag}"], text, iset, m[f"ivdd_{tag}"]))
        if valid:
            margin, text, iset, ivdd = min(valid)
            limit = generate.BUDGET_UA + iset - generate.ISET_MIN_UA
            row += f" | {margin:.1f} | {text} | {iset:.1f} | {limit:.1f} | {ivdd:.1f}"
            if worst is None or margin < worst[0]:
                worst = (margin, text, r.point.corner_id)
        else:
            row += " | - | - | - | - | -"
        lines.append(f"{row} | {', '.join(excluded) or 'none'} | {intervals} |")
    if worst is not None:
        lines.extend(["", f"Worst settled margin {worst[0]:.1f} uA at R_set {worst[1]} "
                      f"on `{worst[2]}`."])
    lines.extend([
        "",
        f"All {intervals} open intervals at each point are unverified "
        f"({intervals * len(results)} in this grid). "
        "Endpoint measurements do not bound an interior current peak. "
        "The refined sweep retains the original samples and adds three interior "
        "settings near the prior minimum and three near the observed bias change.",
    ])
    return lines

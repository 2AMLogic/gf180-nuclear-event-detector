"""Per-point standby-margin table appended to a tb_standby record.

The experiment's ``summarize.py`` hook (sim/harness/cli.py,
``_load_summarizer``): ``summarize(record, results, tb)`` returns the
Markdown lines the harness appends to the record's Evidence section, computed
from the same results the record's verdict was read from.

For every grid point it shows the smallest sampled margin, the setting it
occurs at, the measured supply current and the active limit there, and a
bound on the margin between sampled settings. Record 0008 asks for the
margin to be bounded between samples from the circuit's behaviour and for
what cannot be resolved to be reported as unverified, so the bound relies on
one stated property: where the sampled supply current does not decrease from
one setting to the next, the current between them is taken as at most the
upper sample's, and since the limit rises linearly with the setting, the
margin anywhere in that interval is at least ``limit(lower) - I_VDD(upper)``.
An interval whose samples show a decrease is not bounded this way and is
counted as unverified. Electrical terms only (record 0010).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "tb_standby_generate", Path(__file__).resolve().with_name("generate.py")
)
generate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(generate)


def _limit(iset: float) -> float:
    return generate.BUDGET_UA + (iset - generate.ISET_MIN_UA)


def summarize(record: dict, results: list, tb) -> list[str]:
    table = generate.setting_table()
    lines = [
        "",
        "### Standby margin at every grid point (record 0008)",
        "",
        "Minimum sampled margin with its setting, the measured supply current and the",
        "active limit there; the interval bound is the smallest margin the sampling",
        "resolution leaves possible between two neighbouring settings under the stated",
        "monotonicity reading, and the last column counts the intervals it could not",
        "bound (unverified). Currents in uA.",
        "",
        "| Point | Min margin | at R_set | I_set | Limit | I_VDD | Interval bound | Unverified |",
        "|---|---|---|---|---|---|---|---|",
    ]
    worst_point = None
    worst_bound = None
    unverified_total = 0
    for r in results:
        if r.status != "ok":
            lines.append(f"| `{r.point.corner_id}` | {r.status} | - | - | - | - | - | - |")
            continue
        m = r.measurements
        ivdd = [m[f"ivdd_{generate._tag(iset)}"] for _text, _ohms, iset in table]
        margins = [m[f"margin_{generate._tag(iset)}"] for _text, _ohms, iset in table]
        k = min(range(len(table)), key=lambda i: margins[i])
        text, _ohms, iset = table[k]
        if worst_point is None or margins[k] < worst_point[0]:
            worst_point = (margins[k], r.point.corner_id, text)
        bound = None
        unverified = 0
        for i in range(len(table) - 1):
            if ivdd[i] <= ivdd[i + 1]:
                b = _limit(table[i][2]) - ivdd[i + 1]
                bound = b if bound is None else min(bound, b)
            else:
                unverified += 1
        unverified_total += unverified
        if bound is not None and (worst_bound is None or bound < worst_bound[0]):
            worst_bound = (bound, r.point.corner_id)
        lines.append(
            f"| `{r.point.corner_id}` | {margins[k]:.1f} | {text} | {iset:.1f} | "
            f"{_limit(iset):.1f} | {ivdd[k]:.1f} | "
            + (f"{bound:.1f}" if bound is not None else "n/a")
            + f" | {unverified} |"
        )
    lines.append("")
    if worst_point is not None:
        lines.append(
            f"- **Worst sampled setting and grid point**: margin {worst_point[0]:.1f} uA at "
            f"R_set {worst_point[2]} on `{worst_point[1]}`."
        )
    if worst_bound is not None:
        lines.append(
            f"- **Smallest interval bound on the grid**: {worst_bound[0]:.1f} uA on "
            f"`{worst_bound[1]}`."
        )
    lines.append(
        f"- **Unverified intervals**: {unverified_total} setting interval(s) across the grid "
        "showed a non-monotone sampled current and carry no between-sample bound."
    )
    return lines

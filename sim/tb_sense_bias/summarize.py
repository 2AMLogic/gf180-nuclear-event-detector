"""Per-point pulse table appended to a tb_sense_bias record.

The experiment's ``summarize.py`` hook (sim/harness/cli.py,
``_load_summarizer``): ``summarize(record, results, tb)`` returns the
Markdown lines the harness appends to the record's Evidence section, computed
from the same results the record's verdict was read from.

For every grid point it shows, over the twelve pulses (three peaks of the
active threshold range, four record 0001 pulse shapes), the smallest charge
transfer ratio and the lowest and highest sensing-node voltage with the pulse
each occurs at, and names the pulses that miss a graded bound. The record's
own Summary section carries every measurement's grid minimum and maximum;
this table is where a point's misses can be read off. Electrical terms only
(record 0010).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "tb_sense_bias_generate", Path(__file__).resolve().with_name("generate.py")
)
generate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(generate)


def summarize(record: dict, results: list, tb) -> list[str]:
    inst = generate.instances()
    lines = [
        "",
        "### Photocurrent transfer at every grid point (record 0001)",
        "",
        "Over the twelve pulses at each point: the smallest charge transfer ratio (qmir",
        "/ qph) and the smallest net of the no-pulse detector (tqn), both graded at 0.9",
        "or above, the lowest and highest sensing-node voltage with",
        "the pulse each occurs at, and the pulses missing a graded bound. Peaks are the",
        "programmed setting of the same instance (p10, p100, p1000: 10 uA, 100 uA, 1 mA);",
        "shapes are rise / decay time constants: "
        + generate._shape_legend()
        + ".",
        "",
        "| Point | Min transfer | pulse | Min net transfer | pulse | Min V(SENSE) V | pulse | Max V(SENSE)/VDD | pulse | Missing a bound |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    grid_min_tq = None
    grid_min_v = None
    missed_pulses = {
        (failure["at"], failure["measurement"].partition("_")[2])
        for failure in record["checks"]["failures"]
    }
    for r in results:
        if r.status != "ok":
            lines.append(f"| `{r.point.corner_id}` | {r.status} | - | - | - | - | - | - | - | - |")
            continue
        m = r.measurements
        tq = {tag: m[f"tq_{tag}"] for tag, *_ in inst}
        vmin = {tag: m[f"vmin_{tag}"] for tag, *_ in inst}
        vmaxr = {tag: m[f"vmaxr_{tag}"] for tag, *_ in inst}
        t_tq = min(tq, key=tq.get)
        tqn = {tag: m[f"tqn_{tag}"] for tag, *_ in inst}
        t_n = min(tqn, key=tqn.get)
        t_v = min(vmin, key=vmin.get)
        t_x = max(vmaxr, key=vmaxr.get)
        if grid_min_tq is None or tq[t_tq] < grid_min_tq[0]:
            grid_min_tq = (tq[t_tq], t_tq, r.point.corner_id)
        if grid_min_v is None or vmin[t_v] < grid_min_v[0]:
            grid_min_v = (vmin[t_v], t_v, r.point.corner_id)
        missing = [tag for tag, *_ in inst if (r.point.corner_id, tag) in missed_pulses]
        lines.append(
            f"| `{r.point.corner_id}` | {tq[t_tq]:.3f} | {t_tq} | {tqn[t_n]:.3f} | {t_n} | {vmin[t_v]:.3f} | {t_v} | "
            f"{vmaxr[t_x]:.3f} | {t_x} | {', '.join(missing) or 'none'} |"
        )
    lines.append("")
    if grid_min_tq is not None:
        lines.append(
            f"- **Smallest charge transfer on the grid**: {grid_min_tq[0]:.3f} at pulse "
            f"{grid_min_tq[1]} on `{grid_min_tq[2]}`."
        )
    if grid_min_v is not None:
        lines.append(
            f"- **Lowest sensing-node voltage on the grid**: {grid_min_v[0]:.3f} V at pulse "
            f"{grid_min_v[1]} on `{grid_min_v[2]}`."
        )
    return lines

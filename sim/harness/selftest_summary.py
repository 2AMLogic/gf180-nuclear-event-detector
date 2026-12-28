"""Print the evidence saved by a successful harness selftest.

    python3 -m sim.harness.selftest_summary <selftest workspace>

The selftest writes this summary only after reconciling both requested grids,
checking every measurement and validating the normal and sabotaged spreads.
"""

from __future__ import annotations

import sys
from pathlib import Path

FILENAME = "selftest-result.md"


def render(workspace, tb, normal, sabotaged, fleets) -> str:
    """Render the same validated analyses used for the selftest verdict."""
    def process(analysis, name):
        return analysis["sensitivity"][name]["process"]

    def moved(analysis):
        return sum(process(analysis, n)["max_pct"] not in (None, 0) for n in tb.measure)

    lines = [
        f"# Harness selftest for `{tb.name}`",
        "",
        f"Workspace `{workspace.name}` completed {normal['n_ok']} normal and "
        f"{sabotaged['n_ok']} sabotaged points with {len(tb.measure)} measurements per point.",
        "",
    ]
    for label, fleet in fleets:
        if fleet is not None:
            p = fleet.provenance
            lines.append(
                f"- {label} job `{p['job_id']}` used {p['instance_type']}, "
                f"{p['engine_version']} and PDK `{p['worker_pdk_stamp_text']}`."
            )
            if p.get("unhashed_streams"):
                lines.append(f"- {label} job had {p['unhashed_streams']} collected streams without worker digests.")
            for drift in p["toolchain"]["drift"]:
                lines.append(f"- Allowed toolchain drift in {label} job: {drift['tool']} "
                             f"required {drift['pinned']}, found {drift['found']}.")
    lines.extend([
        "",
        "## Negative control",
        "",
        f"- Normal grid: {moved(normal)} of {len(tb.measure)} measurements move "
        "across process corners.",
        f"- Sabotaged grid (every family forced to typical): {moved(sabotaged)} of "
        f"{len(tb.measure)} measurements move across process corners.",
        "",
        "| Measurement | Floor % | Normal spread % (min .. max) | Sabotaged spread % "
        "(max) | Held normally | Broke sabotaged |",
        "|---|---|---|---|---|---|",
    ])
    for name, check in tb.checks.items():
        floor = (check.get("min_spread_pct_by_axis") or {}).get("process")
        if floor is not None:
            n, s = process(normal, name), process(sabotaged, name)
            lines.append(
                f"| `{name}` | {floor:g} | {n['min_pct']:.3g} .. {n['max_pct']:.3g} "
                f"| {s['max_pct']:.3g} | yes | yes |"
            )
    return "\n".join(lines) + "\n"


def summary(workspace: Path) -> str:
    path = workspace / FILENAME
    if not path.is_file():
        raise ValueError(f"{workspace}: no validated selftest result. Rerun selftest "
                         "to capture its completed negative control.")
    return path.read_text()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        sys.stdout.write(summary(Path(argv[0])))
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

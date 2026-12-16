"""Render a finished ``selftest`` workspace as Markdown evidence.

    python3 -m sim.harness.selftest_summary <selftest workspace> [<bench>]

A ``selftest`` writes no record (nothing it produces is a graded result), so
the negative control it ran -- the grid once with the real corner sections
and once with every family forced to typical -- is only in its scratch
workspace. This reads the two grids' per-point logs there and prints, per
measurement, the process spread of the normal grid over its (temperature,
supply) slices and the sabotaged grid's, with the manifest's process floors
and whether each held normally and broke when sabotaged. Stdout is meant to
be committed beside the record it vouches for. Electrical terms only
(spec/decisions/0010-claims.md).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_MEAS = re.compile(r"^m_(\w+) = ([-+0-9.e]+)", re.M)


def _read(grid: Path) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for log in sorted(grid.glob("*.log")):
        found = dict(_MEAS.findall(log.read_text(errors="replace")))
        if found:
            out[log.stem] = {k: float(v) for k, v in found.items()}
    return out


def _spreads(points: dict[str, dict[str, float]], names: list[str]) -> dict[str, list[float]]:
    slices: dict[tuple, list[dict[str, float]]] = {}
    for corner_id, values in points.items():
        corner, temp, supply = corner_id.rsplit("_", 2)
        slices.setdefault((temp, supply), []).append(values)
    out: dict[str, list[float]] = {name: [] for name in names}
    for members in slices.values():
        if len(members) < 2:
            continue
        for name in names:
            vals = [m[name] for m in members if name in m]
            if len(vals) < 2 or not sum(vals) / len(vals):
                continue
            out[name].append((max(vals) - min(vals)) / abs(sum(vals) / len(vals)) * 100.0)
    return out


def summary(workspace: Path) -> str:
    manifest = json.loads((workspace / "frozen" / "tb.json").read_text())
    names = list(manifest["measure"])
    floors = {
        name: spec.get("min_spread_pct_by_axis", {}).get("process")
        for name, spec in manifest.get("checks", {}).items()
        if spec.get("min_spread_pct_by_axis", {}).get("process") is not None
    }
    normal, sabotaged = _read(workspace / "normal"), _read(workspace / "sabotaged")
    n_sp, s_sp = _spreads(normal, names), _spreads(sabotaged, names)
    fleet = workspace / "fleet"
    jobs = []
    for report in sorted(fleet.glob("*report.json")):
        data = json.loads(report.read_text())
        remote = (data.get("environment") or {}).get("remote") or {}
        pdk = ((remote.get("worker_environment") or {}).get("pdk") or {})
        jobs.append(
            f"- `{report.name}`: job `{remote.get('job_id')}`, {remote.get('instance_type')}, "
            f"worker engine ngspice-{(data.get('environment') or {}).get('engine_version')}, "
            f"worker PDK stamp `{pdk.get('stamp_text')}` ({remote.get('state')}), "
            f"{data.get('passed')} of {data.get('unit_count')} unit(s) passed"
        )
    moved_n = sum(1 for n in names if n_sp[n] and max(n_sp[n]) > 0)
    moved_s = sum(1 for n in names if s_sp[n] and max(s_sp[n]) > 0)
    lines = [
        f"# Harness selftest: `{manifest['name']}`",
        "",
        f"Workspace: `{workspace.name}`; grids of {len(normal)} normal and "
        f"{len(sabotaged)} sabotaged point(s); {len(names)} measurement(s) per point.",
        "",
        "## Fleets",
        *(jobs or ["- (no fleet report in this workspace)"]),
        "",
        "## Negative control",
        "",
        f"- Normal grid: {moved_n} of {len(names)} measurements move across the process "
        "corners in at least one (temperature, supply) slice.",
        f"- Sabotaged grid (every family forced to typical): {moved_s} of {len(names)} "
        "measurements move -- a nonzero count here means corner switching is not taking "
        "effect.",
        "",
        "## Process floors",
        "",
        "| Measurement | Floor % | Normal spread % (min .. max over slices) | "
        "Sabotaged spread % (max) | Held normally | Broke sabotaged |",
        "|---|---|---|---|---|---|",
    ]
    for name, floor in floors.items():
        n = n_sp[name]
        s = max(s_sp[name]) if s_sp[name] else 0.0
        held = bool(n) and min(n) >= floor
        broke = s < floor
        lines.append(
            f"| `{name}` | {floor:g} | {min(n):.3g} .. {max(n):.3g} | {s:.3g} | "
            f"{'yes' if held else 'NO'} | {'yes' if broke else 'NO'} |"
        )
    lines += ["", "Process spread is (max - min) / mean across the process corners of "
              "one (temperature, supply) slice, in percent.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    workspace = Path(argv[0])
    if not (workspace / "frozen" / "tb.json").is_file():
        print(f"error: {workspace} is not a selftest workspace (no frozen/tb.json)",
              file=sys.stderr)
        return 1
    sys.stdout.write(summary(workspace))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

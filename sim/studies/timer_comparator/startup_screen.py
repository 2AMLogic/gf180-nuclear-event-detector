"""Screen timer variants through the 1 ms power-up ramp (issue #141).

python3 -m sim.studies.timer_comparator.startup_screen decks  --work NEW_DIR
klt sim NEW_DIR/request.json --backend batch --wait-for-capacity 600 \\
  -o NEW_DIR/out --report-out NEW_DIR/report.json --format json
python3 -m sim.studies.timer_comparator.startup_screen grade  --work NEW_DIR --record NEW.json

Every variant starts from the schematic at ``BASE``, the detector with the
latch pull-down RQPD and the slow timer. Decks and grading are those of
``sim/tb_immunity/powerup.py``. A scratch comparison that selects a design,
not a row 6 record.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from design import derive_netlist
from sim import bench_common as bc
from sim.harness.pdk import find_pdk
from sim.studies.timer_comparator import probe
from sim.tb_immunity import powerup

BASE = "4b4a945"
STEPS = {"s1000": 1e-6, "s500": 0.5e-6, "s250": 0.25e-6}
RQPD = "XRQPD GND Q GND ppolyf_u_1k_6p0 r_width=1u r_length=500u m=1"
END_S = powerup.RAMPS["1ms"] + powerup.POST_RAMP_S


def netlists():
    """Derived detectors: the #114 trials, and two with half the RQPD length."""
    source = subprocess.run(
        ["git", "show", f"{BASE}:design/{bc.SUBCKT}.sch"],
        cwd=bc.REPO_ROOT, capture_output=True, text=True, check=True).stdout
    nets = {name: derive_netlist.derive(probe.candidate(source, trial), bc.SUBCKT)
            for name, trial in (("resized", "resized"), ("fb15", "feedback"),
                                ("fb25", "weaker_feedback"))}
    for name in ("resized", "fb15"):
        if nets[name].count(RQPD) != 1:
            raise ValueError("the latch pull-down no longer matches the trial")
        nets[f"{name}_rq250"] = nets[name].replace(RQPD, RQPD.replace("500u", "250u"))
    return nets


def cases(nets):
    for name in nets:
        for unit in powerup.units():
            if unit["kind"] != "p" or unit["ramp"] != "1ms":
                continue
            for tag, step in STEPS.items():
                if tag == "s250" and name not in ("resized", "fb15"):
                    continue
                ident = f"{name}__{tag}__{unit['setting']}_{unit['point'].corner_id}"
                # Kind "f" omits the saved waveform; the measurements are the same.
                yield {**unit, "id": ident, "step": step, "netlist": f"{name}.spice", "kind": "f"}


def write_decks(work):
    (work / "decks").mkdir(parents=True)
    pdk, nets, entries = find_pdk(), netlists(), []
    for name, text in nets.items():
        (work / "decks" / f"{name}.spice").write_text(text)
    for case in cases(nets):
        path = work / "decks" / f"{case['id']}.spice"
        path.write_text(powerup.deck(case, pdk.variant, pdk.model_lib_rel, pdk.design_include_rel))
        entries.append({"id": case["id"], "deck": f"decks/{path.name}"})
    (work / "request.json").write_text(json.dumps({
        "backend": "batch", "models": {"pdk": pdk.variant}, "decks": entries,
        "options": {"timeout_s": 600, "max_workers": 16},
        "batch": {"job_timeout_s": powerup.JOB_TIMEOUT_S, "launch_timeout_s": 3000},
    }, indent=1) + "\n")
    print(f"{len(entries)} decks in {work}")


def grade(work, record):
    """Grade each unit's own log after checking the graded netlists and the worker."""
    report = json.loads((work / "report.json").read_text())
    nets, summary, units = netlists(), {}, {}
    for name, text in nets.items():
        if (work / "decks" / f"{name}.spice").read_text() != text:
            raise ValueError(f"{name}.spice is not the derived variant")
    fleet = powerup.provenance(report, find_pdk())
    for case in cases(nets):
        ident = case["id"]
        logs = list((work / "out").rglob(f"{ident}/stdout.bin"))
        if len(logs) != 1:
            raise ValueError(f"{ident}: expected one log, found {len(logs)}")
        got = powerup.grade("pass", logs[0].read_text(errors="replace"), END_S)
        units[ident] = {"verdict": got["verdict"], "ovmax_v": got["values"].get("ovmax"),
                        "flag_ratio_min": got["values"].get("rmin")}
        row = summary.setdefault("__".join(ident.split("__")[:2]), {"pass": 0, "fail": 0, "error": 0})
        row[got["verdict"]] += 1
    with record.open("x") as out:
        json.dump({
            "scope": "1 ms power-up screen of timer variants, 45 PVT points at two settings. Not a row 6 record.",
            "base_revision": BASE, "fleet": fleet, "steps_s": STEPS,
            "detector_sha256": {name: bc.sha256(text) for name, text in nets.items()},
            "summary": summary, "units": units,
        }, out, indent=1)
        out.write("\n")
    for name, row in summary.items():
        print(name, row)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("decks", "grade"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.command == "decks":
        write_decks(args.work)
    elif args.record is None:
        parser.error("grade needs --record")
    else:
        grade(args.work, args.record)


if __name__ == "__main__":
    main()

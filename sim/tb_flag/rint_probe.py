"""Replay the timing-resistor trials with python3 -m sim.tb_flag.rint_probe."""

import json
import platform
import tempfile
from pathlib import Path

from sim.harness import report, runner, testbench, toolchain
from sim.harness.corners import CORNERS, PvtPoint
from sim.harness.pdk import find_pdk
from sim.tb_flag import generate, nominal, summarize

# Nominal, plus the two corner/temperature pairs that bounded the historical grid.
POINTS = [PvtPoint(CORNERS["tt"], 27, 5.0)] + [
    PvtPoint(CORNERS[corner], temp, vdd)
    for corner, temp in (("ss", 125), ("ff", 27))
    for vdd in (4.5, 5.0, 5.5)
]


def measure(bench, pdk, point, case):
    result = runner.run_point(bench, pdk, point, case, num_threads=1)
    if result.status != "ok":
        raise SystemExit(f"{case.name} at {point.corner_id}: {result.message}")
    return result


def pulse_comparison(bench, pdk, case):
    point = PvtPoint(CORNERS["ss"], 125, 5.5)
    result = measure(bench, pdk, point, case)
    failures = report.evaluate_checks(bench.checks, [result], {})
    print("\n".join(summarize.summarize({"checks": {"failures": failures}}, [result], bench)))


def main():
    pdk = find_pdk()
    engine = runner.ngspice_version()
    drifts = toolchain.check(pdk.version, engine, platform.python_version())
    if drifts:
        raise SystemExit(toolchain.format_drifts(drifts))

    detector = generate.bc.detector_text()
    fragment = generate.fragment(detector)
    pulse_manifest = generate.manifest()
    dc_manifest = {
        **pulse_manifest,
        "analyses": ["op"],
        "measure": {
            "bias_v": "v(xdut.rint)",
            "current_ua": f"1e6*({generate.RINT_CURRENT})",
            "rint_mohm": generate.RINT_MOHM,
        },
        "checks": {},
        "evidence": {
            "record_kind": "characterization",
            "data_provenance": "Pair voltage and current in the held-on flag fixture at operating bias.",
        },
    }
    print("# Timing resistance at operating bias\n")
    print(f"- Detector SHA-256 `{generate.bc.sha256(detector)}`")
    print(f"- PDK `{pdk.variant}`, `{pdk.version}`")
    print(f"- Engine `{engine}`\n")
    print("The unscaled case uses the generated flag fixture. The two trials scale both")
    print("resistor body lengths with the p+ well tied to VDD. The DC tables give the")
    print("held-on operating point and 100 × (R_int / 1 MΩ − 1). Each pulse comparison")
    print("runs the complete flag fixture at the historical maximum, ss / 125 °C / 5.5 V.")

    with tempfile.TemporaryDirectory() as tmp:
        for scale in (1.0, 0.987, 0.974):
            case = Path(tmp) / str(scale)
            case.mkdir()
            circuit = fragment if scale == 1.0 else nominal.trimmed(fragment, scale)
            (case / dc_manifest["netlist"]).write_text(circuit)
            manifest_path = case / testbench.MANIFEST_NAME
            manifest_path.write_text(json.dumps(dc_manifest))
            bench = testbench.load(case)
            print(f"\n## Length scale {scale:g}\n")
            print(f"Fragment SHA-256 `{bench.netlist_sha256}`\n")
            print("| PVT point | Pair voltage (V) | Pair current (µA) | R_int (MΩ) | R share (pp) |")
            print("|---|---:|---:|---:|---:|")
            for point in POINTS:
                m = measure(bench, pdk, point, case).measurements
                r = m["rint_mohm"]
                print(f"| `{point.corner_id}` | {m['bias_v']:.9f} | {m['current_ua']:.9f} | "
                      f"{r:.10f} | {100*(r-1):+.6f} |")
            manifest_path.write_text(json.dumps(pulse_manifest))
            pulse_comparison(testbench.load(case), pdk, case)


if __name__ == "__main__":
    main()

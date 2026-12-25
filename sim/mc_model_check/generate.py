"""Write the model check's case netlists and ``klt sim`` requests.

The generated files are committed; ``sim/tests/test_mc_model_check.py`` fails
if they drift from this script. Usage, from the repository root::

    python3 -m sim.mc_model_check.generate
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# case -> (sw_stat_global, sw_stat_mismatch)
CASES = {
    "both_off": (0, 0),
    "global_only": (1, 0),
    "mismatch_only": (0, 1),
    "both_on": (1, 1),
}

# With seed_mode "sequential" sample k runs `.options seed=BASE_SEED+k`, so the
# seed list is fixed before the run and is the same for every case.
BASE_SEED = 101
SAMPLES = 20
SEEDS = list(range(BASE_SEED, BASE_SEED + SAMPLES))

def pdk_stamp(sources_text: str) -> str:
    """The ``sources-sha256`` stamp a klt fleet worker reports for a PDK.

    The worker hashes the PDK's ``SOURCES`` file with line endings, trailing
    blanks and the outer whitespace (so also the final newline) removed.
    """
    lines = sources_text.replace("\r\n", "\n").strip().split("\n")
    norm = "\n".join(line.rstrip() for line in lines)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


# The open_pdks revision pinned in sim/toolchain.json. It is the whole of that
# revision's one-line SOURCES file, so the stamp follows a pin bump.
PDK_VERSION = json.loads((HERE.parent / "toolchain.json").read_text())["pdk_version"]
PDK_STAMP_SHA256 = pdk_stamp(PDK_VERSION)

SECTIONS = ["statistical", "res_statistical"]
TEMPERATURE_C = 27

MEASUREMENTS = {
    "v_gate1": "v(g1)",
    "v_gate2": "v(g2)",
    "v_gate_diff": "v(g1)-v(g2)",
    "v_res": "v(r1)",
    "sw_global": "v(swg)",
    "sw_mismatch": "v(swm)",
}


def netlist(case: str) -> str:
    switch_global, switch_mismatch = CASES[case]
    return (
        f"* case {case}. These .param cards follow design.ngspice and the model\n"
        "* sections in the composed deck, so they are the definitions in effect.\n"
        ".include circuit.spice\n"
        f".param sw_stat_global={switch_global}\n"
        f".param sw_stat_mismatch={switch_mismatch}\n"
    )


def request(case: str) -> dict:
    return {
        "netlist": f"{case}.spice",
        "engine": "ngspice",
        "models": {
            "pdk": "gf180mcuD",
            "lib": "libs.tech/ngspice/sm141064.ngspice",
            "param_file": "libs.tech/ngspice/design.ngspice",
            "pdk_expect": {"stamp_sha256": PDK_STAMP_SHA256},
        },
        "corners": {
            "process": [{"name": "joint", "sections": SECTIONS}],
            "temperature_c": [TEMPERATURE_C],
        },
        "monte_carlo": {
            "n": SAMPLES,
            "seed": BASE_SEED,
            "vary": "both",
            "seed_mode": "sequential",
        },
        "analysis": {"kind": "op", "args": ""},
        "measurements": [
            {"name": name, "expr": expr, "unit": "V"}
            for name, expr in MEASUREMENTS.items()
        ],
        "options": {
            "require_pdk_match": True,
            "ngspice_init": ["set numdgt=12"],
            "portable_artifacts": True,
        },
    }


def files() -> dict[str, str]:
    out = {}
    for case in CASES:
        out[f"{case}.spice"] = netlist(case)
        out[f"{case}.request.json"] = json.dumps(request(case), indent=2) + "\n"
    return out


def main() -> None:
    for name, text in files().items():
        (HERE / name).write_text(text)


if __name__ == "__main__":
    main()

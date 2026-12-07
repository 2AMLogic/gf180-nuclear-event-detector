"""CI's pin step: the provisioning inputs, with the Python floor enforced first.

``.github/workflows/smoke.yml`` runs this before it provisions anything, with
the Python the rest of the job uses (issue #42). It prints the three
provisioning inputs the cache and install steps interpolate -- exactly one
``NAME=value`` line each, on stdout and nothing else -- and refuses, with a
diagnostic on stderr and exit 1 before a line is written, when:

1. ``sim/toolchain.json`` cannot be read as pins -- the harness's own
   ``load_pins()`` validation, so a pin the harness would refuse to simulate
   against is never provisioned against either.
2. ``python_min`` is missing, or the running Python is older than it -- the
   harness's own comparator (``toolchain.check()``), asked about the Python
   floor only, since the ngspice and the PDK the other two pins describe are
   not installed yet. Like the harness, it accepts a floor with a patch
   component.
3. ``ngspice_min_major`` or ``pdk_version`` is missing: CI builds exactly that
   major and installs that revision, so it has nothing to provision without
   them.
4. ``sim/pdk.json`` cannot name the ``default_variant``, or the variant is not
   a single safe token (issue #9): the value is written to ``$GITHUB_ENV`` and
   interpolated into later steps, so a malformed one would inject extra env
   lines.

Whether the *installed* tools then match the pins stays with the harness:
``sim.ci_pdk_check`` (issue #38) for the PDK, and the harness CLI before it
simulates anything.

Usage, from the repo root:

    python3 -m sim.ci_pin_check >> "$GITHUB_ENV"

Exit 0 once the three lines are printed, 1 with a diagnostic on stderr
otherwise.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from sim.harness.toolchain import SIM_DIR, PinsError, check, load_pins

#: A value written to ``$GITHUB_ENV`` and interpolated into later steps must
#: be one token: a newline would inject extra env lines.
SAFE_TOKEN_RE = r"^[A-Za-z0-9._-]+$"


class PinCheckError(RuntimeError):
    """The pins CI provisions from cannot be used, or the Python floor is unmet."""


def _pdk_variant(sim_dir: Path) -> str:
    """``default_variant`` from ``sim/pdk.json``, the committed config CI enables."""
    try:
        config = json.loads((sim_dir / "pdk.json").read_text(encoding="utf-8"))
        return str(config["default_variant"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PinCheckError(
            f"sim/pdk.json cannot name the PDK variant to enable: {exc!r}"
        ) from exc


def provisioning_inputs(sim_dir: Path | None = None) -> dict[str, str]:
    """Return the three provisioning inputs, or raise :class:`PinCheckError`."""
    sim = SIM_DIR if sim_dir is None else sim_dir
    try:
        pins = load_pins(sim)
    except PinsError as exc:
        raise PinCheckError(f"invalid toolchain pins: {exc}") from exc

    floor = pins.get("python_min")
    if not floor:
        raise PinCheckError(
            "sim/toolchain.json pins no python_min, so the Python floor cannot be "
            "checked before anything is provisioned"
        )
    running = sys.version.split()[0]
    drifts = check(
        pdk_version="",
        ngspice_version="",
        python_version=running,
        pins={"python_min": floor},
    )
    if drifts:
        raise PinCheckError(
            f"Python floor unmet: running Python {running} is older than the "
            f"sim/toolchain.json pin {floor!r}, {drifts[0].detail}; raise the "
            "workflow's python-version or lower the pin in the same change"
        )

    if "ngspice_min_major" not in pins:
        raise PinCheckError(
            "sim/toolchain.json pins no ngspice_min_major, so CI has no ngspice "
            "major to build"
        )
    if "pdk_version" not in pins:
        raise PinCheckError(
            "sim/toolchain.json pins no pdk_version, so CI has no open_pdks "
            "revision to install"
        )
    variant = _pdk_variant(sim)
    if not re.fullmatch(SAFE_TOKEN_RE, variant):
        raise PinCheckError(f"invalid pin PDK={variant!r}: must match {SAFE_TOKEN_RE}")
    return {
        "NGSPICE_VERSION": str(pins["ngspice_min_major"]),
        "OPEN_PDKS": pins["pdk_version"].split()[-1],
        "PDK": variant,
    }


def main(sim_dir: Path | None = None) -> int:
    try:
        inputs = provisioning_inputs(sim_dir)
    except PinCheckError as exc:
        print(f"Pin check failed: {exc}", file=sys.stderr)
        return 1
    for name, value in inputs.items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

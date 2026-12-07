"""CI's PDK install check: prove the install the harness will resolve is the CI one.

``.github/workflows/smoke.yml`` runs this after the PDK cache is restored or
the cold ``ciel enable`` install finishes -- on every run (issue #28) -- so a
stale or partial cache fails here, legibly, instead of inside the smoke gate.
It proves two things about the install, each through the harness's own code
rather than a second copy of it in the workflow (issue #38):

1. ``find_pdk()`` resolves the configured variant directly under the CI
   ``PDK_ROOT`` -- the directory ``ciel enable`` writes and the cache
   restores. A cache that lost its model library is refused even when the
   harness would have fallen through to another install on the runner (a
   ``search_roots`` entry such as ``~/.ciel``, or a built-in root): that
   fallback is not what CI installed.
2. That install's revision (``Pdk.version``, the first non-blank line of its
   ``SOURCES`` marker) equals the ``pdk_version`` pin in
   ``sim/toolchain.json`` -- the comparison the harness itself makes before it
   simulates anything -- so a missing or wrong marker is refused too.

Only this check is strict. The harness's local behavior is untouched: a
developer box with no ``PDK_ROOT`` still resolves through ``sim/pdk.json``'s
``search_roots`` and the built-in roots as before.

Usage, from the repo root, with ``PDK_ROOT`` and ``PDK`` exported as in CI:

    python3 -m sim.ci_pdk_check

Exit 0 once the install is verified, 1 with a diagnostic on stderr otherwise.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sim.harness.pdk import Pdk, PdkConfigError, PdkNotFound, find_pdk
from sim.harness.toolchain import load_pins


class PdkInstallCheckError(RuntimeError):
    """The PDK the harness resolves is not the CI install at the pinned revision."""


def _root_listing(root: Path) -> str:
    """What ``PDK_ROOT`` holds -- the evidence a partial cache restore leaves."""
    if not root.is_dir():
        return f"{root} does not exist"
    entries = sorted(
        f"{entry.name}/" if entry.is_dir() else entry.name for entry in root.iterdir()
    )
    return f"{root} contains: {', '.join(entries) or '(nothing)'}"


def check_pdk_install(sim_dir: Path | None = None) -> Pdk:
    """Return the verified CI install, or raise :class:`PdkInstallCheckError`."""
    pdk_root = os.environ.get("PDK_ROOT")
    if not pdk_root:
        raise PdkInstallCheckError(
            "PDK_ROOT is not set, so the install CI restored or installed cannot be "
            "told apart from any other PDK on the runner"
        )
    root = Path(pdk_root)
    try:
        pdk = find_pdk(sim_dir)
    except PdkConfigError as exc:
        raise PdkInstallCheckError(f"sim/pdk.json cannot name the PDK to verify: {exc}") from exc
    except PdkNotFound as exc:
        raise PdkInstallCheckError(
            "no PDK install was found, so the one under PDK_ROOT lacks the model library "
            f"sim/pdk.json names\n{_root_listing(root)}\n{exc}"
        ) from exc

    expected = root / pdk.variant
    if pdk.source != "PDK_ROOT" or pdk.path != expected:
        raise PdkInstallCheckError(
            f"the harness resolved {pdk.path} (via {pdk.source}) instead of the CI install "
            f"under PDK_ROOT; expected the model library at {expected / pdk.model_lib_rel}\n"
            f"{_root_listing(root)}"
        )

    pinned = load_pins(sim_dir).get("pdk_version")
    if not pinned:
        raise PdkInstallCheckError(
            "sim/toolchain.json pins no pdk_version, so the CI install's revision cannot "
            "be verified"
        )
    if pdk.version == "unknown":
        raise PdkInstallCheckError(
            f"revision marker missing: {expected}/SOURCES is absent or blank, so the CI "
            f"install's revision cannot be identified (pin: {pinned})"
        )
    if pdk.version != pinned:
        raise PdkInstallCheckError(
            f"revision mismatch: SOURCES says {pdk.version!r}, pin is {pinned!r}"
        )
    return pdk


def main() -> int:
    try:
        pdk = check_pdk_install()
    except PdkInstallCheckError as exc:
        print(f"PDK install check failed: {exc}", file=sys.stderr)
        return 1
    print(
        f"PDK install verified: {pdk.variant} at {pdk.path} (via {pdk.source}); "
        f"revision {pdk.version} matches the sim/toolchain.json pin"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

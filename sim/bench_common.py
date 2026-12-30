"""Shared scaffolding for the design testbenches under ``sim/``.

The harness refuses ``.include`` in a bench fragment -- it owns every include
(``sim/harness/testbench.py``, ``FORBIDDEN_DIRECTIVES``) -- so a design
bench's fragment cannot pull in the derived detector subcircuit. Each bench
therefore *embeds* it: the bench's ``generate.py`` reads
``design/gf180_nuclear_event_detector.spice`` (itself derived from the
schematic by ``design/derive_netlist.py``), writes the fragment with that
subcircuit verbatim followed by the bench's own stimulus, fixture and
ammeters, and writes the manifest beside it.

``python3 sim/<bench>/generate.py --check`` re-derives both files in memory
and compares byte for byte with the committed ones, so a committed fragment
is always the committed detector plus the committed generator -- both
benches consume one source. A harness run freezes the fragment into its
evidence bundle and snapshots it (``netlist-snapshots/``), so each record
carries the subcircuit it ran, and the fragment's header names the detector
file's SHA-256 so the two can be tied back to the design commit.

Standard library only.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

#: The committed, derived detector subcircuit -- the one source both design
#: benches embed.
DETECTOR = REPO_ROOT / "design" / "gf180_nuclear_event_detector.spice"

#: The subcircuit's name and port order (design/README.md, "Subcircuit
#: interface"): ``VDD GND SENSE R_SET TEST CSET FLAG``.
SUBCKT = "gf180_nuclear_event_detector"
PORTS = ("vdd", "gnd", "sense", "r_set", "test", "cset", "flag")
_SUBCKT_LINE = f".subckt {SUBCKT} VDD GND SENSE R_SET TEST CSET FLAG"
_ENDS_LINE = f".ends {SUBCKT}"

EXIT_STALE = 1
EXIT_UNDERIVABLE = 2


class DetectorError(RuntimeError):
    """The committed detector netlist is not a flat subcircuit this module
    can embed (missing, or not exactly one ``.subckt`` ... ``.ends`` block)."""


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def detector_text() -> str:
    """The committed detector subcircuit, verbatim, as one flat block.

    Refuses a file that is not exactly one ``.subckt gf180_nuclear_event_detector
    VDD GND SENSE R_SET TEST CSET FLAG`` ... ``.ends`` block: an embedded
    netlist that carried a second definition, a different port order or a
    deck-level directive would make the bench simulate something other than
    the derived design.
    """
    try:
        text = DETECTOR.read_text(encoding="utf-8")
    except OSError as exc:
        raise DetectorError(f"cannot read {DETECTOR}: {exc}") from exc
    if not text.endswith("\n"):
        text += "\n"
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == _SUBCKT_LINE]
    ends = [i for i, line in enumerate(lines) if line.strip() == _ENDS_LINE]
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0]:
        raise DetectorError(
            f"{DETECTOR}: expected exactly one '{_SUBCKT_LINE}' ... "
            f"'{_ENDS_LINE}' block, found {len(starts)} start(s) and {len(ends)} end(s)"
        )
    body = lines[starts[0] + 1:ends[0]]
    stray = [
        line for line in lines[:starts[0]] + lines[ends[0] + 1:]
        if line.strip() and not line.lstrip().startswith("*")
    ]
    deck_level = [
        line for line in body
        if line.lstrip().startswith((".include", ".inc", ".lib", ".temp", ".control", ".end"))
    ]
    if stray or deck_level:
        raise DetectorError(
            f"{DETECTOR}: not a flat subcircuit the harness can embed: "
            + ("; ".join(stray + deck_level) or "unexpected content")
        )
    return "\n".join(lines) + "\n"


def dut(instance: str, nets: tuple[str, ...]) -> str:
    """One detector instance in the subcircuit's port order."""
    if len(nets) != len(PORTS):
        raise ValueError(f"a {SUBCKT} instance takes {len(PORTS)} nets, got {nets!r}")
    return f"x{instance} " + " ".join(nets) + f" {SUBCKT}"


def write_or_check(path: Path, text: str, check: bool) -> str:
    """Write ``text`` to ``path`` when it differs, or compare in ``check`` mode.

    Returns ``written`` when the file was created or rewritten, ``matches``
    when it already holds exactly ``text``, and ``STALE`` (leaving the file
    alone) in check mode when it does not.
    """
    current = path.read_text(encoding="utf-8") if path.is_file() else None
    if current == text:
        return "matches"
    if check:
        return "STALE"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return "written"


def declare_constants(commands: list[str]) -> list[str]:
    """Create persistent scalars before the first analysis switches plots.

    In ngspice 46, assigning const.name from an analysis plot can update a
    vector in the const plot only if that vector already exists there. Every
    bench that writes ``const.`` vectors passes its control commands through
    here. Indented assignments (inside ``if`` blocks) are declared too.
    """
    names = re.findall(r"^ *let const\.(\w+) *=", "\n".join(commands), re.MULTILINE)
    declarations = [f"let {name} = 0" for name in dict.fromkeys(names)]
    return ["setplot const", *declarations, *commands]


def run_generator(name: str, files: dict[Path, str], argv: list[str] | None = None) -> int:
    """The shared ``generate.py`` entry point.

    ``files`` maps each managed path to the text it must hold. With no flag
    the files are (re)written; ``--check`` compares and exits 0 when every
    file is current, 1 when one is stale, 2 when the detector netlist cannot
    be embedded.
    """
    argv = sys.argv[1:] if argv is None else argv
    check = "--check" in argv
    stdout = "--stdout" in argv
    if stdout:
        for path, text in files.items():
            sys.stdout.write(f"===== {path.relative_to(REPO_ROOT).as_posix()} =====\n{text}")
        return 0
    try:
        for path, text in files.items():
            state = write_or_check(path, text, check)
            print(f"{state:>8}  {path.relative_to(REPO_ROOT).as_posix()}")
            if state == "STALE":
                print(f"{name}: stale -- run 'python3 sim/{name}/generate.py' and commit "
                      "the result", file=sys.stderr)
                return EXIT_STALE
    except DetectorError as exc:
        print(f"{name}: cannot embed the detector netlist: {exc}", file=sys.stderr)
        return EXIT_UNDERIVABLE
    return 0


def display_path(path: Path) -> str:
    """``path`` relative to the repository (POSIX) when it lies inside it."""
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def header(bench: str, what: str, detector: str) -> list[str]:
    """The comment block every generated fragment opens with."""
    return [
        f"* {bench}.spice -- GENERATED FILE, do not edit.",
        f"* Derived by python3 sim/{bench}/generate.py from",
        f"*   {display_path(DETECTOR)}",
        f"*     sha256 {sha256(detector)}",
        f"*     ({SUBCKT}, embedded verbatim below) plus this bench's stimulus;",
        f"* python3 sim/{bench}/generate.py --check fails when this file is stale.",
        "*",
        f"* {what}",
        "*",
    ]

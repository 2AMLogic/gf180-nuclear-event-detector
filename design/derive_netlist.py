#!/usr/bin/env python3
"""Derive the detector SPICE subcircuit from its xschem schematic.

The schematic ``design/gf180_nuclear_event_detector.sch`` is the source of
truth for the detector.  This script is the one deterministic derivation of
the SPICE subcircuit ``design/gf180_nuclear_event_detector.spice`` that the
testbenches instantiate.  It is standard-library only and needs neither
xschem nor the PDK, so the same derivation runs on every checkout:

    python3 design/derive_netlist.py           # rewrite the committed netlist
    python3 design/derive_netlist.py --check   # exit 0 if it is current, 1 if stale
    python3 design/derive_netlist.py --stdout  # print the derivation instead

Exit status: 0 match or written, 1 the committed netlist is stale, 2 the
schematic could not be derived (unparseable record, unknown symbol, an
unlabeled net, a dangling label, a duplicate device name, a missing size,
or unsupported netlisting properties).

Connectivity is resolved exactly as xschem resolves it: a device pin, a wire
end point and a pin label (``devices/lab_pin.sym``) that share a point are
one net, every wire joins its two end points, and a net takes its name from
the label(s) on it.  ``devices/ipin.sym`` / ``opin.sym`` / ``iopin.sym``
declare the subcircuit ports by name, in file order.  Every net must carry
exactly one name: an unnamed net is refused rather than given a generated
name, so nothing in the derived netlist depends on layout coordinates.

Only the gf180mcuD symbols listed in ``SYMBOLS`` are accepted.  Their pin
positions and pin order are copied from the PDK device symbols at the
open_pdks revision pinned in ``sim/toolchain.json``; ``--verify-symbols DIR``
re-checks the table against the ``.sym`` files under an xschem library
directory (one holding ``symbols/`` and one holding ``devices/``), for a
host that has them.  Instances are placed unrotated and unflipped in this
design; the rotated and flipped orientations follow xschem's convention
(``rot`` 1 rotates a quarter turn, ``flip`` mirrors about the y axis first).
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
DEFAULT_SCHEMATIC = HERE / "gf180_nuclear_event_detector.sch"
DEFAULT_NETLIST = HERE / "gf180_nuclear_event_detector.spice"

#: Pin position marker in a xschem symbol file: ``B 5 x1 y1 x2 y2 {name=D ...}``.
SYMBOL_PIN = re.compile(
    r"^B\s+\d+\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*\{\s*name=(\w+)"
)


class DeriveError(Exception):
    """The schematic could not be derived into a netlist."""


class Symbol(NamedTuple):
    """A device symbol this netlister knows: how to netlist it and where its pins sit."""

    kind: str
    #: (pin name, x, y) in symbol coordinates, in the pin order xschem's
    #: ``@pinlist`` uses (the order the pins appear in the .sym file).
    pins: Tuple[Tuple[str, int, int], ...]
    model: Optional[str] = None


SYMBOLS: Dict[str, Symbol] = {
    "symbols/nfet_06v0.sym": Symbol(
        "mos", (("D", 20, -30), ("G", -20, 0), ("S", 20, 30), ("B", 20, 0)), "nfet_06v0"
    ),
    "symbols/pfet_06v0.sym": Symbol(
        "mos", (("D", 20, 30), ("G", -20, 0), ("S", 20, -30), ("B", 20, 0)), "pfet_06v0"
    ),
    "symbols/diode_nw2ps_06v0.sym": Symbol(
        "diode", (("p", 0, -30), ("m", 0, 30)), "diode_nw2ps_06v0"
    ),
    "symbols/diode_pd2nw_06v0.sym": Symbol(
        "diode", (("p", 0, -30), ("m", 0, 30)), "diode_pd2nw_06v0"
    ),
    "symbols/ppolyf_u_1k_6p0.sym": Symbol(
        "res", (("M", 0, 30), ("P", 0, -30), ("B", -20, 0)), "ppolyf_u_1k_6p0"
    ),
    "symbols/pplus_u.sym": Symbol(
        "res", (("M", 0, 30), ("P", 0, -30), ("B", -20, 0)), "pplus_u"
    ),
    "symbols/cap_mim_analog.sym": Symbol(
        "cap", (("G", 0, -30), ("B", 0, 30)), "cap_mim_2f0_m3m4_noshield"
    ),
    "devices/lab_pin.sym": Symbol("label", (("p", 0, 0),)),
    "devices/ipin.sym": Symbol("port", (("p", 0, 0),)),
    "devices/opin.sym": Symbol("port", (("p", 0, 0),)),
    "devices/iopin.sym": Symbol("port", (("p", 0, 0),)),
}

#: Section annotations: a ``T {...}`` text record whose text starts with this
#: marker is emitted into the netlist as a comment at its file position.
SECTION_MARK = "== "
SECTION_RE = re.compile(r"^== (.*?) ==$")

NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?[a-zA-Z]*$")

# The two pinned 6.0 V MOS symbols share these template defaults.
MOS_DEFAULTS = {
    "ad": "int((nf+1)/2) * W/nf * 0.18u",
    "as": "int((nf+2)/2) * W/nf * 0.18u",
    "pd": "2*int((nf+1)/2) * (W/nf + 0.18u)",
    "ps": "2*int((nf+2)/2) * (W/nf + 0.18u)",
    "nrd": "0.18u / W",
    "nrs": "0.18u / W",
    "sa": "0",
    "sb": "0",
    "sd": "0",
}
MOS_DIMENSION = re.compile(r"\b(?:W|L|nf|m)\b", re.IGNORECASE)
MOS_EXPRESSION = re.compile(
    r"(?:\d+\.?\d*(?:e[+-]?\d+)?[a-z]*|\.\d+(?:e[+-]?\d+)?[a-z]*"
    r"|\b(?:W|L|nf|m|int)\b|[()+*/ \t-])+", re.IGNORECASE
)
DEVICE_PROPERTIES = {"name", "model", "m"}
INSTANCE_PROPERTIES = {
    "label": {"name", "lab"},
    "port": {"name", "lab"},
    "mos": DEVICE_PROPERTIES | {"W", "L", "nf"} | MOS_DEFAULTS.keys(),
    "res": DEVICE_PROPERTIES | {"W", "L"},
    "cap": DEVICE_PROPERTIES | {"W", "L"},
    "diode": DEVICE_PROPERTIES | {"r_w", "r_l"},
}


class Token(NamedTuple):
    kind: str  # "group" or "atom"
    text: str


def parse_records(text: str) -> List[Tuple[int, str, List[Token]]]:
    """Split a xschem ``.sch`` file into ``(line, code, tokens)`` records.

    A record starts with its one-letter code at the beginning of a line and
    ends at the first newline outside braces.  ``{...}`` groups may span
    lines and nest; everything else is whitespace-separated atoms.  Lines
    starting with ``*`` are comments.
    """
    records: List[Tuple[int, str, List[Token]]] = []
    pos, size, line = 0, len(text), 1
    while pos < size:
        ch = text[pos]
        if ch == "\n":
            line += 1
            pos += 1
            continue
        if ch in " \t\r":
            pos += 1
            continue
        if ch == "*":
            newline = text.find("\n", pos)
            pos = size if newline < 0 else newline
            continue
        if not ch.isalpha():
            raise DeriveError(f"line {line}: unexpected character {ch!r}")
        code = ch
        pos += 1
        tokens: List[Token] = []
        while pos < size:
            ch = text[pos]
            if ch == "\n":
                break
            if ch in " \t\r":
                pos += 1
                continue
            if ch == "{":
                depth, start = 1, pos + 1
                pos += 1
                while pos < size and depth:
                    c = text[pos]
                    if c == "\\":
                        pos += 2
                        continue
                    if c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                    elif c == "\n":
                        line += 1
                    pos += 1
                if depth:
                    raise DeriveError(f"line {line}: unterminated '{{' group")
                tokens.append(Token("group", text[start : pos - 1]))
                continue
            start = pos
            while pos < size and text[pos] not in " \t\r\n{":
                pos += 1
            tokens.append(Token("atom", text[start:pos]))
        records.append((line, code, tokens))
    return records


PROP = re.compile(r"""([\w]+)\s*=\s*(\\".*?\\"|"[^"]*"|'[^']*'|\S+)""")


def parse_props(group: str, line: int, allowed: set[str]) -> Dict[str, str]:
    """Read a property group and refuse properties the derivation cannot honor.

    xschem separates properties by newlines or by blanks on one line
    (``name=p1 lab=xxx``); a value may be quoted.
    """
    props: Dict[str, str] = {}
    for raw in group.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        pos = 0
        for match in PROP.finditer(raw):
            if raw[pos:match.start()].strip():
                raise DeriveError(f"line {line}: malformed property text {raw!r}")
            key, value = match.group(1), match.group(2)
            if key not in allowed:
                raise DeriveError(f"line {line}: unsupported property {key!r}")
            if key in props:
                raise DeriveError(f"line {line}: duplicate property {key!r}")
            if value.startswith(r'\"') and value.endswith(r'\"'):
                value = value[2:-2]
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
            if value.startswith("'") and value.endswith("'"):
                value = value[1:-1]
            props[key] = value
            pos = match.end()
        if raw[pos:].strip():
            raise DeriveError(f"line {line}: malformed property text {raw!r}")
    return props


def xform(dx: int, dy: int, rot: int, flip: int) -> Tuple[int, int]:
    """Symbol offset to schematic offset, by xschem's instance convention."""
    if flip:
        dx = -dx
    for _ in range(rot):
        dx, dy = -dy, dx
    return dx, dy


def _int(token: str, what: str, line: int) -> int:
    try:
        return int(token)
    except ValueError:
        raise DeriveError(f"line {line}: {what} must be an integer, got {token!r}") from None


class Instance(NamedTuple):
    line: int
    symbol: str
    x: int
    y: int
    rot: int
    flip: int
    props: Dict[str, str]


class UnionFind:
    def __init__(self) -> None:
        self.parent: Dict[Tuple[int, int], Tuple[int, int]] = {}

    def find(self, point: Tuple[int, int]) -> Tuple[int, int]:
        parent = self.parent.setdefault(point, point)
        while parent != point:
            point, parent = parent, self.parent[parent]
        return point

    def union(self, a: Tuple[int, int], b: Tuple[int, int]) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.parent[ra] = rb


def read_schematic(text: str):
    """Parse the schematic into instances, wires, labels, ports and section marks."""
    instances: List[Instance] = []
    wires: List[Tuple[int, int, int, int, str]] = []
    labels: List[Tuple[int, int, str, int]] = []
    ports: List[Tuple[str, str, int]] = []
    sections: List[Tuple[int, str]] = []
    order: List[Tuple[str, int]] = []  # (kind, index) in file order
    for line, code, tokens in parse_records(text):
        if code == "T":
            if tokens and tokens[0].kind == "group":
                match = SECTION_RE.match(tokens[0].text.strip())
                if match:
                    sections.append((line, match.group(1)))
                    order.append(("section", len(sections) - 1))
            continue
        if code in ("N", "B"):  # wire, bus (a bus is not a net and is refused below)
            if code == "B":
                raise DeriveError(f"line {line}: buses are not supported")
            atoms = [t for t in tokens if t.kind == "atom"]
            if len(atoms) != 4:
                raise DeriveError(f"line {line}: a wire needs four coordinates")
            x1, y1, x2, y2 = (_int(a.text, "wire coordinate", line) for a in atoms)
            lab = ""
            groups = [t for t in tokens if t.kind == "group"]
            if len(groups) > 1:
                raise DeriveError(f"line {line}: a wire accepts one property group")
            if groups:
                lab = parse_props(groups[0].text, line, {"lab"}).get("lab", "")
            wires.append((x1, y1, x2, y2, lab))
            order.append(("wire", len(wires) - 1))
            continue
        if code == "C":
            groups = [t for t in tokens if t.kind == "group"]
            atoms = [t for t in tokens if t.kind == "atom"]
            if len(groups) not in (1, 2) or not 2 <= len(atoms) <= 4:
                raise DeriveError(f"line {line}: malformed instance record")
            symbol = groups[0].text.strip()
            if symbol not in SYMBOLS:
                raise DeriveError(
                    f"line {line}: unsupported symbol {symbol!r}; the accepted "
                    "symbols are " + ", ".join(sorted(SYMBOLS))
                )
            x, y = _int(atoms[0].text, "x", line), _int(atoms[1].text, "y", line)
            rot = _int(atoms[2].text, "rot", line) if len(atoms) > 2 else 0
            flip = _int(atoms[3].text, "flip", line) if len(atoms) > 3 else 0
            if rot not in range(4) or flip not in (0, 1):
                raise DeriveError(f"line {line}: rot must be 0 through 3 and flip must be 0 or 1")
            kind = SYMBOLS[symbol].kind
            raw_props = groups[1].text if len(groups) > 1 else ""
            props = parse_props(raw_props, line, INSTANCE_PROPERTIES[kind])
            if kind in ("label", "port"):
                if "lab" not in props or not props["lab"]:
                    raise DeriveError(f"line {line}: {kind} has no lab")
            if kind == "label":
                labels.append((x, y, props["lab"], line))
                order.append(("label", len(labels) - 1))
            elif kind == "port":
                ports.append((props["lab"], symbol, line))
                order.append(("port", len(ports) - 1))
            else:
                if "name" not in props or not props["name"]:
                    raise DeriveError(f"line {line}: device has no name")
                instances.append(Instance(line, symbol, x, y, rot, flip, props))
                order.append(("device", len(instances) - 1))
            continue
        if code in "GKVSE" and any(t.text.strip() for t in tokens):
            raise DeriveError(f"line {line}: unsupported nonempty {code} record")
    return instances, wires, labels, ports, sections, order


def _sized(props: Dict[str, str], key: str, line: int, name: str) -> str:
    value = props.get(key, "")
    if not NUMBER.match(value):
        raise DeriveError(f"line {line}: {name} needs a numeric {key}, got {value!r}")
    return value


def mos_geometry(inst: Instance, width: str, length: str, nf: str, m: str) -> str:
    """Bind geometry expressions to the dimensions of this instance."""
    dimensions = {"w": width, "l": length, "nf": nf, "m": m}
    parameters = []
    for key, default in MOS_DEFAULTS.items():
        value = inst.props.get(key, default)
        if not NUMBER.fullmatch(value):
            if not MOS_EXPRESSION.fullmatch(value):
                raise DeriveError(f"line {inst.line}: unsupported {key} expression {value!r}")
            bound = MOS_DIMENSION.sub(lambda match: dimensions[match[0].lower()], value)
            value = f"'{bound}'"
        parameters.append(f"{key}={value}")
    return " ".join(parameters)


def derive(text: str, subckt: str) -> str:
    """Return the SPICE subcircuit for the schematic text."""
    instances, wires, labels, ports, sections, order = read_schematic(text)

    names = [inst.props["name"] for inst in instances]
    if len(names) != len(set(names)):
        dupes = sorted({n for n in names if names.count(n) > 1})
        raise DeriveError("duplicate device name(s): " + ", ".join(dupes))
    port_names = [p[0] for p in ports]
    if len(port_names) != len(set(port_names)):
        raise DeriveError("duplicate port name(s): " + ", ".join(sorted(set(port_names))))
    if not ports:
        raise DeriveError("the schematic declares no ports")

    net = UnionFind()
    for x1, y1, x2, y2, _ in wires:
        net.union((x1, y1), (x2, y2))
    pin_points: Dict[Tuple[str, str], Tuple[int, int]] = {}
    for inst in instances:
        for pin, dx, dy in SYMBOLS[inst.symbol].pins:
            ox, oy = xform(dx, dy, inst.rot, inst.flip)
            point = (inst.x + ox, inst.y + oy)
            pin_points[(inst.props["name"], pin)] = point
            net.find(point)

    assigned: Dict[Tuple[int, int], str] = {}
    for x, y, lab, line in labels:
        root = net.find((x, y))
        if root in assigned and assigned[root] != lab:
            raise DeriveError(
                f"line {line}: net {lab!r} is also labelled {assigned[root]!r}"
            )
        assigned[root] = lab
    for x1, y1, x2, y2, lab in wires:
        if lab:
            root = net.find((x1, y1))
            if root in assigned and assigned[root] != lab:
                raise DeriveError(f"wire at ({x1},{y1})-({x2},{y2}) joins {lab!r} and {assigned[root]!r}")
            assigned[root] = lab

    used_points = {p for p in pin_points.values()}
    for x1, y1, x2, y2, _ in wires:
        used_points.add((x1, y1))
        used_points.add((x2, y2))
    for x, y, lab, line in labels:
        if (x, y) not in used_points:
            raise DeriveError(f"line {line}: label {lab!r} touches no pin or wire")

    def net_name(inst: Instance, pin: str) -> str:
        point = pin_points[(inst.props["name"], pin)]
        root = net.find(point)
        if root not in assigned:
            raise DeriveError(
                f"line {inst.line}: {inst.props['name']} pin {pin} at {point} is on an unnamed net"
            )
        return assigned[root]

    for name, symbol, line in ports:
        if name not in assigned.values():
            raise DeriveError(f"line {line}: port {name!r} matches no labelled net")

    body: List[str] = []
    for kind, index in order:
        if kind == "section":
            body.append(f"* --- {sections[index][1]} ---")
        elif kind == "device":
            inst = instances[index]
            symbol = SYMBOLS[inst.symbol]
            p = inst.props
            nets = [net_name(inst, pin) for pin, _, _ in symbol.pins]
            model = p.get("model", symbol.model or "")
            if model != symbol.model:
                raise DeriveError(f"line {inst.line}: {p['name']} model must be {symbol.model}")
            m = _sized(p, "m", inst.line, p["name"]) if "m" in p else "1"
            mult = f" m={m}"
            head = f"{p['name']} {' '.join(nets)} {model}"
            if symbol.kind in ("mos", "res", "cap"):
                width = _sized(p, "W", inst.line, p["name"])
                length = _sized(p, "L", inst.line, p["name"])
            if symbol.kind == "mos":
                nf = _sized(p, "nf", inst.line, p["name"]) if "nf" in p else "1"
                body.append(f"X{head} w={width} l={length} nf={nf}{mult}")
                body.append(f"+ {mos_geometry(inst, width, length, nf, m)}")
            elif symbol.kind == "res":
                body.append(f"X{head} r_width={width} r_length={length}{mult}")
            elif symbol.kind == "cap":
                body.append(f"X{head} c_width={width} c_length={length}{mult}")
            else:
                rw = _sized(p, "r_w", inst.line, p["name"])
                rl = _sized(p, "r_l", inst.line, p["name"])
                if p["name"][0].upper() != "D":
                    raise DeriveError(f"line {inst.line}: diode {p['name']} must be named D...")
                # xschem netlists a diode under its own name (no prefix), as the PDK symbol has none.
                body.append(
                    f"{p['name']} {' '.join(nets)} {model}"
                    f" area='{rw} * {rl}' pj='2*{rw} + 2*{rl}'{mult}"
                )
    if not body:
        raise DeriveError("the schematic contains no devices")

    direction = {"devices/ipin.sym": "ipin", "devices/opin.sym": "opin", "devices/iopin.sym": "iopin"}
    header = [
        "* ---------------------------------------------------------------------------",
        f"* {subckt}.spice -- GENERATED FILE, do not edit.",
        f"* Derived from design/{subckt}.sch by python3 design/derive_netlist.py;",
        "* python3 design/derive_netlist.py --check fails when this file is stale.",
        "*",
        "* Device domain: gf180mcuD 6.0 V families.  The testbench owns",
        "* .include / .lib / .temp / .control / .endc / .end and the model library;",
        "* this file carries none of them.  Electrical terms only",
        "* (spec/decisions/0010-claims.md).",
        "* ---------------------------------------------------------------------------",
        f".subckt {subckt} {' '.join(port_names)}",
    ]
    header += [f"*.{direction[symbol]} {name}" for name, symbol, _ in ports]
    return "\n".join(header + body + [f".ends {subckt}", ""])


def verify_symbols(dirs: Sequence[Path]) -> List[str]:
    """Compare ``SYMBOLS`` with the ``.sym`` files found under ``dirs``."""
    problems: List[str] = []
    for rel, symbol in SYMBOLS.items():
        path = next((d / rel for d in dirs if (d / rel).is_file()), None)
        if path is None:
            problems.append(f"{rel}: not found under the given directories")
            continue
        pins = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            match = SYMBOL_PIN.match(line)
            if match:
                x1, y1, x2, y2 = (float(v) for v in match.groups()[:4])
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                if cx != int(cx) or cy != int(cy):
                    problems.append(f"{rel}: pin {match.group(5)} is not on the integer grid")
                pins.append((match.group(5), int(cx), int(cy)))
        if tuple(pins) != symbol.pins:
            problems.append(f"{rel}: pins {pins} differ from the table {symbol.pins}")
    return problems


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--schematic", type=Path, default=DEFAULT_SCHEMATIC)
    parser.add_argument("--output", type=Path, default=DEFAULT_NETLIST)
    parser.add_argument("--check", action="store_true", help="compare with the committed netlist only")
    parser.add_argument("--stdout", action="store_true", help="print the derivation")
    parser.add_argument(
        "--verify-symbols", type=Path, nargs="*", metavar="DIR",
        help="check the symbol table against xschem library directories",
    )
    args = parser.parse_args(argv)

    if args.verify_symbols is not None:
        problems = verify_symbols(args.verify_symbols)
        for problem in problems:
            print(f"symbol table mismatch: {problem}", file=sys.stderr)
        return 1 if problems else 0

    try:
        if args.schematic.suffix != ".sch":
            raise DeriveError(f"{args.schematic} is not a .sch schematic")
        schematic = args.schematic.read_text(encoding="utf-8")
        derived = derive(schematic, args.schematic.stem).encode("utf-8")
    except (OSError, UnicodeError, DeriveError) as error:
        print(f"derive_netlist: {error}", file=sys.stderr)
        return 2

    if args.stdout:
        sys.stdout.buffer.write(derived)
        return 0
    if args.check:
        try:
            committed = args.output.read_bytes()
        except OSError:
            print(f"derive_netlist: cannot read {args.output}", file=sys.stderr)
            return 1
        if committed == derived:
            print(f"{args.output.name} matches {args.schematic.name}")
            return 0
        diff = difflib.unified_diff(
            committed.decode("utf-8", errors="replace").split("\n"),
            derived.decode("utf-8").split("\n"),
            fromfile=str(args.output), tofile=f"derived from {args.schematic}", lineterm="", n=1,
        )
        sys.stderr.writelines(line + "\n" for line in list(diff)[:80])
        print(
            f"derive_netlist: STALE -- {args.output} differs from the derivation of "
            f"{args.schematic}; run python3 design/derive_netlist.py and commit the result",
            file=sys.stderr,
        )
        return 1
    args.output.write_bytes(derived)
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Regressions of design/derive_netlist.py: the schematic-to-SPICE derivation.

Run from the repository root with ``python3 -m unittest discover -s design/tests -v``.
Standard library only; no xschem and no PDK are needed (the one test that can
use them skips when they are absent).
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DESIGN_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = DESIGN_DIR.parent
SCRIPT = DESIGN_DIR / "derive_netlist.py"
SCHEMATIC = DESIGN_DIR / "gf180_nuclear_event_detector.sch"
NETLIST = DESIGN_DIR / "gf180_nuclear_event_detector.spice"
README = DESIGN_DIR / "README.md"

SPEC = importlib.util.spec_from_file_location("derive_netlist", SCRIPT)
derive_netlist = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(derive_netlist)

HEADER = "v {xschem version=3.1.0 file_version=1.2\n}\nG {}\nK {}\nV {}\nS {}\nE {}\n"
PINS = (
    'C {devices/iopin.sym} 0 -100 0 0 {name=P1 lab=VDD}\n'
    'C {devices/iopin.sym} 200 -100 0 0 {name=P2 lab=OUT}\n'
)
PINS_VDD = 'C {devices/iopin.sym} 0 -100 0 0 {name=P1 lab=VDD}\n'
NFET = "C {symbols/nfet_06v0.sym} 0 0 0 0 {name=M1\nmodel=nfet_06v0\nW=10u\nL=1u\nm=2\n}\n"


def _label(x: int, y: int, lab: str, rot: int = 0, flip: int = 0) -> str:
    return f"C {{devices/lab_pin.sym}} {x} {y} {rot} {flip} {{name=l_{lab}_{x}_{y} lab={lab}}}\n"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


class DeriveNetlistTests(unittest.TestCase):
    def test_committed_netlist_is_current(self) -> None:
        proc = _run("--check")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_derivation_is_deterministic_and_matches_the_committed_file(self) -> None:
        text = SCHEMATIC.read_text(encoding="utf-8")
        first = derive_netlist.derive(text, "gf180_nuclear_event_detector")
        second = derive_netlist.derive(text, "gf180_nuclear_event_detector")
        self.assertEqual(first, second)
        self.assertEqual(first, NETLIST.read_text(encoding="utf-8"))

    def test_subcircuit_header_documents_the_pin_order_the_readme_states(self) -> None:
        netlist = NETLIST.read_text(encoding="utf-8")
        header = ".subckt gf180_nuclear_event_detector VDD GND SENSE R_SET TEST CSET FLAG"
        self.assertIn(header, netlist)
        self.assertTrue(netlist.rstrip().endswith(".ends gf180_nuclear_event_detector"))
        readme = README.read_text(encoding="utf-8")
        self.assertIn(header, readme)
        for directive in (".include", ".lib", ".temp", ".control", ".endc"):
            for line in netlist.splitlines():
                if line.startswith(directive + " ") or line == directive:
                    self.fail(f"the harness owns {directive}: {line!r}")
            self.assertNotIn(f"\n{directive}", netlist)

    def test_sensing_junction_is_the_ratified_diode_at_the_ratified_area(self) -> None:
        netlist = NETLIST.read_text(encoding="utf-8")
        junction = next(l for l in netlist.splitlines() if l.startswith("DSENSE "))
        self.assertTrue(junction.startswith("DSENSE GND SENSE diode_nw2ps_06v0 "))
        # square 32 um x 32 um = 1024 um^2 >= the 1000 um^2 of record 0001
        self.assertIn("area='32u * 32u'", junction)
        # record 0002's external-resistor setting: the R_SET pin is servoed, not the junction
        self.assertIn(" VDD pfet_06v0 w=10u l=3u nf=1 m=6", netlist)

    def test_every_mos_width_is_inside_the_pinned_model_bin(self) -> None:
        # one w=400u instance is outside the model's width bins (record 0002): refuse
        # a capture that regresses to it by asserting on the committed file.
        for line in NETLIST.read_text(encoding="utf-8").splitlines():
            if " nfet_06v0 " in line or " pfet_06v0 " in line:
                width = next(t for t in line.split() if t.startswith("w="))[2:]
                self.assertLessEqual(_to_metres(width), 100.01e-6, line)

    def test_stale_netlist_fails_check_and_regeneration_repairs_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sch = Path(tmp) / SCHEMATIC.name
            spc = Path(tmp) / NETLIST.name
            sch.write_text(SCHEMATIC.read_text(encoding="utf-8"), encoding="utf-8")
            spc.write_text(NETLIST.read_text(encoding="utf-8"), encoding="utf-8")
            self.assertEqual(_run("--schematic", str(sch), "--output", str(spc), "--check").returncode, 0)
            edited = sch.read_text(encoding="utf-8").replace("name=MFLAG\n", "name=MFLAG\n")
            self.assertEqual(edited.count("W=20u\nL=1u\nm=2"), 1)
            sch.write_text(edited.replace("W=20u\nL=1u\nm=2", "W=10u\nL=1u\nm=2"), encoding="utf-8")
            stale = _run("--schematic", str(sch), "--output", str(spc), "--check")
            self.assertEqual(stale.returncode, 1, stale.stdout + stale.stderr)
            self.assertIn("STALE", stale.stderr)
            self.assertEqual(_run("--schematic", str(sch), "--output", str(spc)).returncode, 0)
            self.assertEqual(_run("--schematic", str(sch), "--output", str(spc), "--check").returncode, 0)
            self.assertIn("w=10u l=1u nf=1 m=2", spc.read_text(encoding="utf-8"))

    def test_missing_netlist_counts_as_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spc = Path(tmp) / "absent.spice"
            proc = _run("--schematic", str(SCHEMATIC), "--output", str(spc), "--check")
            self.assertEqual(proc.returncode, 1)

    def test_unnamed_net_is_refused_not_named_by_position(self) -> None:
        text = HEADER + PINS_VDD + NFET + _label(20, -30, "VDD") + _label(-20, 0, "VDD") + _label(20, 0, "VDD")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "unnamed net"):
            derive_netlist.derive(text, "t")
        # once the source pin is labelled the derivation no longer depends on where it sits
        moved = text + 'C {devices/opin.sym} 200 -100 0 0 {name=P2 lab=OUT}\n' + _label(20, 30, "OUT")
        self.assertIn("XM1 VDD VDD OUT VDD nfet_06v0 w=10u l=1u nf=1 m=2", derive_netlist.derive(moved, "t"))

    def test_two_names_on_one_net_and_a_dangling_label_are_refused(self) -> None:
        text = HEADER + PINS + NFET + _label(20, -30, "VDD") + _label(-20, 0, "VDD") + _label(20, 30, "OUT")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "also labelled"):
            derive_netlist.derive(text + _label(20, 0, "VDD") + _label(20, 0, "OTHER"), "t")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "touches no pin"):
            derive_netlist.derive(text + _label(20, 0, "VDD") + _label(400, 400, "LOST"), "t")

    def test_unknown_symbol_and_missing_size_are_refused(self) -> None:
        pins = HEADER + PINS
        labels = _label(20, -30, "VDD") + _label(-20, 0, "VDD") + _label(20, 30, "OUT") + _label(20, 0, "VDD")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "unsupported symbol"):
            derive_netlist.derive(pins + NFET.replace("nfet_06v0", "nfet_03v3") + labels, "t")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "numeric W"):
            derive_netlist.derive(pins + NFET.replace("W=10u\n", "") + labels, "t")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "model must be nfet_06v0"):
            derive_netlist.derive(pins + NFET.replace("model=nfet_06v0", "model=pfet_06v0") + labels, "t")

    def test_duplicate_device_name_is_refused(self) -> None:
        text = HEADER + PINS + NFET + NFET.replace("0 0 0 0", "400 0 0 0")
        with self.assertRaisesRegex(derive_netlist.DeriveError, "duplicate device name"):
            derive_netlist.derive(text, "t")

    def test_port_order_follows_the_sheet_and_must_be_labelled(self) -> None:
        text = HEADER + PINS + NFET + _label(20, -30, "VDD") + _label(-20, 0, "VDD") + _label(20, 30, "OUT") + _label(20, 0, "VDD")
        out = derive_netlist.derive(text, "t")
        self.assertIn(".subckt t VDD OUT", out)
        self.assertIn("*.iopin VDD", out)
        with self.assertRaisesRegex(derive_netlist.DeriveError, "matches no labelled net"):
            derive_netlist.derive(text.replace("name=P2 lab=OUT", "name=P2 lab=NOWHERE"), "t")

    def test_wires_join_their_end_points_and_may_carry_the_name(self) -> None:
        text = (
            HEADER + PINS + NFET
            + "N 20 -30 60 -30 {lab=VDD}\n" + _label(60, -30, "VDD")
            + "N -20 0 -60 0\n" + _label(-60, 0, "VDD")
            + "N 20 30 20 70\nN 20 70 120 70\n" + _label(120, 70, "OUT")
            + "N 20 0 60 0 {}\n" + _label(60, 0, "VDD")
        )
        self.assertIn("XM1 VDD VDD OUT VDD nfet_06v0 w=10u l=1u nf=1 m=2", derive_netlist.derive(text, "t"))

    def test_rotated_and_flipped_instances_follow_xschem_s_convention(self) -> None:
        # xschem: flip mirrors x first, then rot=1 turns a quarter turn into (y, -x).
        self.assertEqual(derive_netlist.xform(20, 30, 0, 0), (20, 30))
        self.assertEqual(derive_netlist.xform(20, 30, 0, 1), (-20, 30))
        self.assertEqual(derive_netlist.xform(20, 30, 1, 0), (30, -20))
        self.assertEqual(derive_netlist.xform(20, 30, 1, 1), (30, 20))
        labels = HEADER + PINS
        # nfet_06v0 pins: D (20,-30), G (-20,0), S (20,30), B (20,0)
        # quarter turn (rot 1): D (-30,-20), G (0,20), S (30,-20), B (0,-20) about the origin
        rotated = NFET.replace("0 0 0 0", "1000 0 1 0")
        quarter = (
            labels + rotated
            + _label(970, -20, "VDD") + _label(1000, 20, "VDD")
            + _label(1030, -20, "OUT") + _label(1000, -20, "VDD")
        )
        # mirror (flip 1): D (-20,-30), G (20,0), S (-20,30), B (-20,0)
        mirrored = NFET.replace("0 0 0 0", "1000 0 0 1")
        flip = (
            labels + mirrored
            + _label(980, -30, "VDD") + _label(1020, 0, "VDD")
            + _label(980, 30, "OUT") + _label(980, 0, "VDD")
        )
        expected = "XM1 VDD VDD OUT VDD nfet_06v0 w=10u l=1u nf=1 m=2"
        self.assertIn(expected, derive_netlist.derive(quarter, "t"))
        self.assertIn(expected, derive_netlist.derive(flip, "t"))
        with self.assertRaisesRegex(derive_netlist.DeriveError, "unnamed net"):
            derive_netlist.derive(HEADER + PINS_VDD + rotated + _label(970, -20, "VDD"), "t")

    def test_section_text_becomes_a_comment_at_its_position(self) -> None:
        text = HEADER + PINS + "T {== Sensing ==} 0 500 0 0 0.4 0.4 {}\n" + NFET + _label(20, -30, "VDD") + _label(-20, 0, "VDD") + _label(20, 30, "OUT") + _label(20, 0, "VDD") + "T {plain note} 0 600 0 0 0.4 0.4 {}\n"
        out = derive_netlist.derive(text, "t")
        self.assertIn("* --- Sensing ---\nXM1", out)
        self.assertNotIn("plain note", out)

    def test_symbol_table_matches_the_pinned_pdk_when_present(self) -> None:
        pdk = Path.home() / ".ciel" / "gf180mcuD" / "libs.tech" / "xschem"
        libraries = [Path.home() / ".local" / "opt" / "xschem-3.4.7" / "share" / "xschem" / "xschem_library"]
        dirs = [d for d in [pdk, *libraries] if d.is_dir()]
        if not pdk.is_dir() or not libraries[0].is_dir():
            self.skipTest("xschem library or pinned PDK symbols not installed")
        self.assertEqual(derive_netlist.verify_symbols(dirs), [])


def _to_metres(suffix_value: str) -> float:
    units = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
    text = suffix_value.lower()
    for unit in sorted(units, key=len, reverse=True):
        if text.endswith(unit):
            return float(text[: -len(unit)]) * units[unit]
    return float(text)


if __name__ == "__main__":
    unittest.main()

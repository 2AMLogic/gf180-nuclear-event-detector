"""CI's pin step follows the harness's pin validation and Python floor (issue #42).

``.github/workflows/smoke.yml`` reads the three provisioning inputs its cache
and install steps interpolate -- the ngspice major, the open_pdks revision and
the PDK variant -- by running ``python3 -m sim.ci_pin_check``, with the Python
the rest of the job uses and before anything is provisioned. The pins are
loaded with the harness's ``load_pins()`` and the ``python_min`` floor is
enforced by the harness's own comparator (``toolchain.check()``), asked about
the Python floor only, so the workflow keeps no second copy of the comparison
-- the copy it kept, unlike the harness, refused a floor carrying a patch
component. These tests pin that contract with no simulator and no PDK: the
checked-in ``sim/`` is read as committed, and every other case is a scratch
``sim/`` directory holding a scratch ``toolchain.json`` and ``pdk.json``.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sim import ci_pin_check  # noqa: E402

SIM_DIR = REPO_ROOT / "sim"

#: The committed pins and PDK config, read rather than repeated, so a change
#: to either moves every fixture here with it.
TOOLCHAIN = json.loads((SIM_DIR / "toolchain.json").read_text(encoding="utf-8"))
PINS = {key: value for key, value in TOOLCHAIN.items() if not key.startswith("_")}
VARIANT = json.loads((SIM_DIR / "pdk.json").read_text(encoding="utf-8"))["default_variant"]

#: The running interpreter's version, the way the harness names it to the comparator.
RUNNING = sys.version.split()[0]


def _sim_dir_with(parent: Path, pins: dict | None, variant: str | None = VARIANT) -> Path:
    """A scratch ``sim/`` directory holding ``pins`` and ``variant``.

    ``pins`` is the whole ``toolchain.json`` (``None`` leaves the file out);
    ``variant`` is ``pdk.json``'s ``default_variant`` (``None`` leaves it out).
    """
    sim = Path(tempfile.mkdtemp(dir=parent))
    if pins is not None:
        (sim / "toolchain.json").write_text(json.dumps(pins), encoding="utf-8")
    config = {} if variant is None else {"default_variant": variant}
    (sim / "pdk.json").write_text(json.dumps(config), encoding="utf-8")
    return sim


def _higher_patch_floor() -> str:
    """The running version with its patch component raised by one."""
    major, minor, patch = sys.version_info[:3]
    return f"{major}.{minor}.{patch + 1}"


class CiPinCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def _main(self, sim_dir: Path | None) -> tuple[int, str, str]:
        """Run the step's entry point; return its exit status, stdout and stderr."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = ci_pin_check.main(sim_dir)
        return status, out.getvalue(), err.getvalue()

    def _refused(self, sim_dir: Path | None) -> str:
        """Run the check, require it to refuse, and return the diagnostic."""
        with self.assertRaises(ci_pin_check.PinCheckError) as caught:
            ci_pin_check.provisioning_inputs(sim_dir)
        return str(caught.exception)

    def test_main_prints_the_checked_in_provisioning_inputs(self) -> None:
        expected = (
            f"NGSPICE_VERSION={int(TOOLCHAIN['ngspice_min_major'])}\n"
            f"OPEN_PDKS={TOOLCHAIN['pdk_version'].split()[-1]}\n"
            f"PDK={VARIANT}\n"
        )
        status, out, err = self._main(None)
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(out, expected)
        self.assertNotIn("PYTHON_MIN", out)

    def test_exact_patch_floor_passes(self) -> None:
        self.assertEqual(RUNNING.count("."), 2, RUNNING)
        sim = _sim_dir_with(self.base, {**PINS, "python_min": RUNNING})
        self.assertEqual(ci_pin_check.provisioning_inputs(sim)["PDK"], VARIANT)

    def test_lower_patch_floor_passes(self) -> None:
        major, minor, patch = sys.version_info[:3]
        if patch == 0:
            self.skipTest("the running Python has no patch component to lower")
        sim = _sim_dir_with(self.base, {**PINS, "python_min": f"{major}.{minor}.{patch - 1}"})
        self.assertEqual(ci_pin_check.provisioning_inputs(sim)["PDK"], VARIANT)

    def test_higher_patch_floor_is_refused(self) -> None:
        floor = _higher_patch_floor()
        message = self._refused(_sim_dir_with(self.base, {**PINS, "python_min": floor}))
        self.assertIn(repr(floor), message)
        self.assertIn(RUNNING, message)

    def test_malformed_floor_is_refused(self) -> None:
        for floor in ("three.nine", "3.9rc1", "3.9 ", 3.9, None):
            with self.subTest(python_min=floor):
                message = self._refused(_sim_dir_with(self.base, {**PINS, "python_min": floor}))
                self.assertIn("python_min", message)

    def test_pins_file_the_harness_refuses_is_refused(self) -> None:
        for text in ('{"python_min": "3.9", "python_min": "3.9"}', '{"python": "3.9"}', "{"):
            with self.subTest(toolchain_json=text):
                sim = _sim_dir_with(self.base, PINS)
                (sim / "toolchain.json").write_text(text, encoding="utf-8")
                self.assertIn("toolchain.json", self._refused(sim))

    def test_missing_floor_is_refused(self) -> None:
        without_floor = {key: value for key, value in PINS.items() if key != "python_min"}
        for pins in (without_floor, None):
            with self.subTest(pins=pins):
                message = self._refused(_sim_dir_with(self.base, pins))
                self.assertIn("python_min", message)

    def test_missing_provisioning_pin_is_refused(self) -> None:
        for key in ("ngspice_min_major", "pdk_version"):
            with self.subTest(pin=key):
                pins = {name: value for name, value in PINS.items() if name != key}
                self.assertIn(key, self._refused(_sim_dir_with(self.base, pins)))

    def test_rejects_an_unsafe_pdk_variant(self) -> None:
        for variant in ("gf180mcuD\nEVIL=1", "gf180mcuD; rm -rf /", ""):
            with self.subTest(variant=variant):
                status, out, err = self._main(_sim_dir_with(self.base, PINS, variant=variant))
                self.assertEqual((status, out), (1, ""))
                self.assertIn("invalid pin PDK=", err)

    def test_rejects_a_pdk_config_that_names_no_variant(self) -> None:
        sim = _sim_dir_with(self.base, PINS)
        (sim / "pdk.json").unlink()
        for text in (None, '{"name": "gf180"}', "{", '["gf180mcuD"]'):
            with self.subTest(pdk_json=text):
                if text is not None:
                    (sim / "pdk.json").write_text(text, encoding="utf-8")
                self.assertIn("pdk.json", self._refused(sim))

    def test_main_refuses_with_the_diagnostic_on_stderr_only(self) -> None:
        floor = _higher_patch_floor()
        status, out, err = self._main(_sim_dir_with(self.base, {**PINS, "python_min": floor}))
        self.assertEqual((status, out), (1, ""))
        self.assertTrue(err.startswith("Pin check failed: "), err)
        self.assertIn(repr(floor), err)


if __name__ == "__main__":
    unittest.main()

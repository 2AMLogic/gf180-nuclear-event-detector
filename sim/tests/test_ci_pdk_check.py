"""CI's PDK install check follows the harness, not a second copy of it (issue #38).

``.github/workflows/smoke.yml`` proves the PDK it restored or installed before
the smoke gate runs (``python3 -m sim.ci_pdk_check``, on every run -- issue
#28): ``find_pdk()`` must resolve the configured variant directly under
``PDK_ROOT``, and that install's revision must equal the ``pdk_version`` pin
in ``sim/toolchain.json``. These tests pin that contract with no simulator and
no real PDK. Fixture installs are laid out in a scratch directory the way
``ciel enable`` writes one, ``HOME`` points at a scratch home, the
harness's default ``sim/`` is a scratch copy whose only search root is a
scratch fallback directory, and the built-in roots are emptied, so nothing
installed on the host can leak into a verdict.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sim import ci_pdk_check  # noqa: E402
from sim.harness import pdk as pdk_mod  # noqa: E402

SIM_DIR = REPO_ROOT / "sim"

#: The committed PDK config and revision pin, read rather than repeated, so a
#: change to either moves every fixture here with it.
CONFIG = json.loads((SIM_DIR / "pdk.json").read_text(encoding="utf-8"))
PIN = json.loads((SIM_DIR / "toolchain.json").read_text(encoding="utf-8"))["pdk_version"]
VARIANT = CONFIG["default_variant"]
MODEL_LIB = CONFIG["model_lib"]
DIRECT_VAR = f"{CONFIG['name'].upper()}_PDK_PATH"

#: A well-formed revision marker that is not the pin.
OTHER_REVISION = "open_pdks deadbeef" + "0" * 32


def _install(base: Path, model_lib: str = MODEL_LIB, sources: str | None = PIN) -> Path:
    """Lay out the variant directory under ``base`` as ``ciel enable`` leaves it.

    ``sources`` is the variant's ``SOURCES`` marker; ``None`` leaves the
    marker out.
    """
    vdir = base / VARIANT
    (vdir / model_lib).parent.mkdir(parents=True, exist_ok=True)
    (vdir / model_lib).write_text("* stub model library\n", encoding="utf-8")
    if sources is not None:
        (vdir / "SOURCES").write_text(sources, encoding="utf-8")
    return vdir


def _sim_dir_with(parent: Path, **overrides) -> Path:
    """A scratch ``sim/`` directory: the committed config and pin, ``overrides`` applied."""
    sim = parent / "sim"
    sim.mkdir()
    config = {key: value for key, value in CONFIG.items() if not key.startswith("_")}
    # No search roots unless a test names one: the committed ``~/.ciel`` entry
    # must never become a write destination for a fixture.
    config["search_roots"] = []
    config.update(overrides)
    (sim / "pdk.json").write_text(json.dumps(config), encoding="utf-8")
    (sim / "toolchain.json").write_text(json.dumps({"pdk_version": PIN}), encoding="utf-8")
    return sim


class CiPdkCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        # PDK_ROOT: the install CI restores from its cache or writes with ciel.
        self.root = self.base / "ci-pdk"
        self.root.mkdir()
        # HOME: a scratch home, so nothing under the real one is consulted.
        home = self.base / "home"
        home.mkdir()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(os.environ, {
            "PDK_ROOT": str(self.root),
            "PDK": VARIANT,
            "HOME": str(home),
            DIRECT_VAR: "",
        }))
        stack.enter_context(mock.patch.object(pdk_mod, "BUILTIN_SEARCH_ROOTS", ()))
        stack.enter_context(
            mock.patch.object(pdk_mod, "LOCAL_CONFIG_FILENAME", "pdk.local.json.unused")
        )
        # The fallback slot: a search root inside the scratch directory, named by
        # a scratch ``sim/`` the harness is pointed at, so fixtures written there
        # never touch a real install on the host.
        self.fallback = self.base / "fallback"
        self.fallback.mkdir()
        default_parent = self.base / "default-sim"
        default_parent.mkdir()
        default_sim = _sim_dir_with(default_parent, search_roots=[str(self.fallback)])
        stack.enter_context(mock.patch.object(pdk_mod, "SIM_DIR", default_sim))

    def _check_fails(self, sim_dir: Path | None = None) -> str:
        """Run the check, require it to refuse, and return the diagnostic."""
        with self.assertRaises(ci_pdk_check.PdkInstallCheckError) as caught:
            ci_pdk_check.check_pdk_install(sim_dir)
        return str(caught.exception)

    def test_main_accepts_the_ci_install_at_the_pin(self) -> None:
        # Leading blank line and padding around the revision: the marker is
        # read the way the harness reads it (first non-blank line, stripped).
        _install(self.root, sources=f"\n  {PIN}  \ngf180mcu-sources deadbeef\n")
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(ci_pdk_check.main(), 0)
        self.assertIn(str(self.root / VARIANT), out.getvalue())
        self.assertIn(PIN, out.getvalue())

    def test_follows_the_configured_model_path_not_the_default_filename(self) -> None:
        other = "models/other_family.ngspice"
        sim = _sim_dir_with(self.base, model_lib=other)
        _install(self.root, model_lib=other)
        self.assertFalse((self.root / VARIANT / MODEL_LIB).exists())
        pdk = ci_pdk_check.check_pdk_install(sim)
        self.assertEqual(pdk.path, self.root / VARIANT)
        self.assertEqual(pdk.model_lib, self.root / VARIANT / other)

    def test_rejects_a_missing_cached_model_even_when_a_local_fallback_exists(self) -> None:
        # The cache lost its model library; the runner has a usable PDK at ~/.ciel.
        (self.root / VARIANT).mkdir()
        (self.root / "partial-restore").mkdir()
        _install(self.fallback)
        message = self._check_fails()
        self.assertIn(str(self.root / VARIANT / MODEL_LIB), message)
        self.assertIn(str(self.fallback / VARIANT), message)
        self.assertIn("partial-restore/", message)

    def test_rejects_a_missing_cached_model_with_no_fallback_anywhere(self) -> None:
        (self.root / VARIANT).mkdir()
        message = self._check_fails()
        self.assertIn(str(self.root / VARIANT), message)
        self.assertIn(VARIANT + "/", message)

    def test_rejects_a_missing_revision_marker(self) -> None:
        _install(self.root, sources=None)
        message = self._check_fails()
        self.assertIn("SOURCES", message)
        self.assertIn(PIN, message)

    def test_rejects_a_mismatched_revision_marker(self) -> None:
        _install(self.root, sources=OTHER_REVISION)
        message = self._check_fails()
        self.assertIn(OTHER_REVISION, message)
        self.assertIn(PIN, message)

    def test_rejects_an_install_the_harness_reaches_without_pdk_root(self) -> None:
        # A valid install at the pinned revision, but named by GF180_PDK_PATH:
        # the harness resolves it before it ever looks under PDK_ROOT.
        _install(self.root)
        with mock.patch.dict(os.environ, {DIRECT_VAR: str(self.root / VARIANT)}):
            message = self._check_fails()
        self.assertIn(str(self.root / VARIANT), message)
        self.assertIn(DIRECT_VAR, message)

    def test_refuses_when_pdk_root_is_unset(self) -> None:
        _install(self.root)
        with mock.patch.dict(os.environ, {"PDK_ROOT": ""}):
            message = self._check_fails()
        self.assertIn("PDK_ROOT", message)

    def test_main_fails_with_the_diagnostic_on_stderr(self) -> None:
        (self.root / VARIANT).mkdir()
        _install(self.fallback)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(ci_pdk_check.main(), 1)
        diagnostic = err.getvalue()
        self.assertTrue(diagnostic.startswith("PDK install check failed:"), diagnostic)
        self.assertIn(str(self.root / VARIANT / MODEL_LIB), diagnostic)


if __name__ == "__main__":
    unittest.main()

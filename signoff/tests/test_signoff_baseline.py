from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIGNOFF_DIR = REPO_ROOT / "signoff"
MANIFEST_PATH = SIGNOFF_DIR / "block-manifest.json"
REPORT_PATH = SIGNOFF_DIR / "signoff-report.json"
README_PATH = SIGNOFF_DIR / "README.md"
INVENTORY_PATH = SIGNOFF_DIR / "item-10-inventory.json"
ENVELOPE_PATH = SIGNOFF_DIR / "item-10-repo-hygiene.json"
DESIGN_DIR = REPO_ROOT / "design"
ITEM1_INVENTORY_PATH = SIGNOFF_DIR / "item-1-inventory.json"
ITEM1_ENVELOPE_PATH = SIGNOFF_DIR / "item-1-design-sources.json"
SCHEMATIC_PATH = DESIGN_DIR / "gf180_nuclear_event_detector.sch"
NETLIST_PATH = DESIGN_DIR / "gf180_nuclear_event_detector.spice"
#: T1 items this repository has evidence for; every other T1 item is unmet.
MET_ITEMS = (1, 9, 10)
#: Device models record 0007 sanctions for the 5 V domain: the 6.0 V MOS
#: families, the 6.0 V diodes, the 6.0 V-area resistors (record 0004's
#: pplus_u pairing included) and the MIM capacitor of record 0004.
SANCTIONED_MODELS = {
    "nfet_06v0",
    "pfet_06v0",
    "diode_nw2ps_06v0",
    "diode_pd2nw_06v0",
    "ppolyf_u_1k_6p0",
    "pplus_u",
    "cap_mim_2f0_m3m4_noshield",
}
#: Directives the harness owns; a committed design netlist carries none.
HARNESS_DIRECTIVES = (".include", ".lib", ".temp", ".control", ".endc", ".end")
#: Paths a Loom or Repo-Skills resync rewrites, or the living status surface:
#: never hygiene evidence (klayout-tools docs/cli/signoff.md, item 10).
NOT_HYGIENE = (
    ".loom/",
    ".claude/",
    ".agents/",
    ".gitignore",
    "CLAUDE.md",
    "STATUS.md",
    "AGENTS.md",
)


def _run_klt(*args: str) -> subprocess.CompletedProcess[str]:
    klt = shutil.which("klt")
    if klt is None:
        raise AssertionError("klt executable must be available on PATH")
    return subprocess.run(
        [klt, *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def _sha256(path: Path) -> str:
    """``sha256:<hex>`` of a file's raw bytes, the grader's own pin format."""
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _t1_item(report: dict, item_id: int) -> dict:
    return next(
        item
        for item in report["items"]
        if item["tier"] == "T1" and item["id"] == item_id
    )


def _spice_value(text: str) -> float:
    """A SPICE number such as ``32u`` or ``1.5u`` in SI units."""
    match = re.fullmatch(r"([0-9.]+)([a-zA-Z]*)", text)
    assert match, text
    scale = {
        "t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3,
        "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15,
    }.get(match.group(2).lower(), 1.0)
    return float(match.group(1)) * scale


class SignoffBaselineTests(unittest.TestCase):
    def test_manifest_cites_the_attested_items(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["block"], "gf180-nuclear-event-detector")
        self.assertEqual(manifest["kind"], "analog")
        self.assertEqual(list(manifest["evidence"]), [str(item) for item in MET_ITEMS])
        self.assertNotIn("disclosed_evidence", manifest)
        entry = manifest["evidence"]["10"]
        self.assertEqual(entry["file"], "signoff/item-10-repo-hygiene.json")
        self.assertEqual(entry["content_hash"], _sha256(INVENTORY_PATH))
        # item 1 pins the combined digest of its attested set (sources, derived
        # netlist and inventory), not the inventory file alone
        entry = manifest["evidence"]["1"]
        envelope = json.loads(ITEM1_ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(entry["file"], "signoff/item-1-design-sources.json")
        self.assertEqual(
            entry["content_hash"], envelope["provenance"]["input"]["content_hash"]
        )
        self.assertNotEqual(entry["content_hash"], _sha256(ITEM1_INVENTORY_PATH))

    def test_committed_report_grades_the_attested_items_met_and_matches_readme_pin(
        self,
    ) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(report["block"], "gf180-nuclear-event-detector")
        self.assertEqual(report["kind"], "analog")
        self.assertIsNone(report["tier"])
        self.assertEqual(report["t1_item_count"], 11)
        self.assertEqual(report["t1_met_count"], len(MET_ITEMS))
        self.assertEqual(
            report["unmet_reason_counts"], {"no_evidence": 11 - len(MET_ITEMS)}
        )

        t1_items = [item for item in report["items"] if item["tier"] == "T1"]
        self.assertEqual([item["id"] for item in t1_items], list(range(1, 12)))
        for item in t1_items:
            with self.subTest(item_id=item["id"]):
                if item["id"] in MET_ITEMS:
                    self.assertEqual(item["status"], "met")
                    self.assertIsNone(item["reason"])
                    self.assertIsNotNone(item["citation"])
                    continue
                self.assertEqual(item["status"], "unmet")
                self.assertEqual(item["reason"], "no_evidence")
                self.assertIsNone(item["citation"])

        higher_tiers = [item for item in report["items"] if item["tier"] != "T1"]
        self.assertEqual([item["tier"] for item in higher_tiers], ["T2", "T3", "T4"])
        for item in higher_tiers:
            with self.subTest(tier=item["tier"]):
                self.assertEqual(item["status"], "unmet")
                self.assertEqual(item["reason"], "tier_not_supported")

        build = report["build"]
        git_commit = build["git_commit"]
        ruleset_id = build["grading_ruleset_id"]
        self.assertRegex(git_commit, r"^[0-9a-f]{40}$")
        self.assertRegex(ruleset_id, r"^sha256:[0-9a-f]{64}$")

        readme = README_PATH.read_text(encoding="utf-8")
        self.assertIn(git_commit, readme)
        self.assertIn(ruleset_id, readme)

    def test_item_9_cites_a_fresh_validation_of_the_shipped_design_benches(self) -> None:
        inventory = "signoff/item-9-inventory.json"
        envelope = "signoff/item-9-testbenches.json"
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        citation = _t1_item(report, 9)["citation"]
        self.assertEqual(citation["file"], envelope)
        self.assertTrue(citation["input_verified"])
        self.assertEqual(
            citation["artifact_binding"]["content_hash"], _sha256(REPO_ROOT / inventory)
        )
        # The grader resolves string pin references. The ngspice floor in
        # toolchain.json is an integer, so verify its inventory literal here.
        toolchain = json.loads((REPO_ROOT / "sim/toolchain.json").read_bytes())
        pins = json.loads((REPO_ROOT / inventory).read_bytes())["pins"]
        self.assertEqual(pins["tools"]["ngspice"], f">={toolchain['ngspice_min_major']}")

        proc = _run_klt(
            "signoff", "--attest", "9", "--inventory", inventory,
            "--check", envelope, "--format", "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        verdict = json.loads(proc.stdout)
        self.assertEqual((verdict["status"], verdict["fresh_status"]), ("match", "pass"))
        self.assertEqual(verdict["skipped_checks"], [])

        checks = json.loads((REPO_ROOT / envelope).read_text())["attestation"]["checks"]
        starts = [c for c in checks if c["role"] == "cold_start"]
        self.assertEqual(
            {Path(c["testbench"]).parts[:2] for c in starts},
            {("sim", name) for name in (
                "tb_bit", "tb_flag", "tb_flag_reset", "tb_immunity", "tb_response",
                "tb_sense_bias", "tb_standby", "tb_threshold",
            )},
        )
        for check in starts:
            with self.subTest(bench=check["testbench"]):
                self.assertTrue(check["passed"])
                self.assertEqual(check["reproduces"], "validates")
                self.assertTrue(check["documented_argv"])

    def test_item_10_citation_is_anchored_to_the_attested_inventory(self) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        item = _t1_item(report, 10)
        citation = item["citation"]
        self.assertEqual(citation["file"], "signoff/item-10-repo-hygiene.json")
        self.assertEqual(citation["check_status"], "pass")
        self.assertTrue(citation["input_verified"])
        binding = citation["artifact_binding"]
        self.assertEqual(binding["t1_item"], 10)
        self.assertEqual(
            binding["path"],
            {"path": "signoff/item-10-inventory.json", "scope": "repo"},
        )
        self.assertEqual(binding["content_hash"], _sha256(INVENTORY_PATH))
        self.assertTrue(binding["input_verified"])
        self.assertEqual(binding["attestation"]["producer"], "klt signoff --attest")
        envelope = json.loads(ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            binding["attestation"]["check_count"],
            len(envelope["attestation"]["checks"]),
        )
        self.assertEqual(
            binding["attestation"]["passed_count"],
            len(envelope["attestation"]["checks"]),
        )

    def test_item_1_citation_is_anchored_to_the_attested_design_set(self) -> None:
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        item = _t1_item(report, 1)
        citation = item["citation"]
        self.assertEqual(citation["file"], "signoff/item-1-design-sources.json")
        self.assertEqual(citation["check_status"], "pass")
        self.assertTrue(citation["input_verified"])
        envelope = json.loads(ITEM1_ENVELOPE_PATH.read_text(encoding="utf-8"))
        binding = citation["artifact_binding"]
        self.assertEqual(binding["t1_item"], 1)
        # a set binding has no single path: every member was re-hashed
        self.assertIsNone(binding["path"])
        self.assertEqual(
            binding["content_hash"], envelope["provenance"]["input"]["content_hash"]
        )
        self.assertTrue(binding["input_verified"])
        members = {member["path"]["path"]: member for member in binding["members"]}
        self.assertEqual(
            set(members),
            {
                "design/gf180_nuclear_event_detector.sch",
                "design/derive_netlist.py",
                "design/gf180_nuclear_event_detector.spice",
                "signoff/item-1-inventory.json",
            },
        )
        for path, member in members.items():
            self.assertEqual(member["status"], "verified", path)
            self.assertEqual(member["content_hash"], _sha256(REPO_ROOT / path), path)
        self.assertEqual(binding["attestation"]["producer"], "klt signoff --attest")
        self.assertEqual(
            binding["attestation"]["check_count"],
            len(envelope["attestation"]["checks"]),
        )
        self.assertEqual(
            binding["attestation"]["passed_count"],
            len(envelope["attestation"]["checks"]),
        )

    def test_item_10_inventory_lists_only_repo_owned_hygiene_and_loop_free_checks(
        self,
    ) -> None:
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["schema_version"], 1)
        self.assertEqual(inventory["kind"], "t1-attestation-inventory")
        self.assertEqual(inventory["t1_item"], 10)

        paths = [
            entry["path"] if isinstance(entry, dict) else entry
            for entry in inventory["hygiene"]
        ]
        self.assertEqual(len(paths), len(set(paths)))
        tracked = set(
            subprocess.run(
                ["git", "ls-files"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=True,
            ).stdout.splitlines()
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(path, tracked, "hygiene evidence must be a tracked file")
                self.assertFalse(
                    path.startswith(NOT_HYGIENE),
                    "a resync-managed or living file is not hygiene evidence",
                )
        for required in ("README.md", "LICENSE", ".github/workflows/signoff.yml"):
            self.assertIn(required, paths)
        for entry in inventory["hygiene"]:
            if isinstance(entry, dict) and entry["path"].endswith(".yml"):
                self.assertEqual(entry["attest"], "yaml")

        names = [check["name"] for check in inventory["checks"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(names)
        for check in inventory["checks"]:
            with self.subTest(check=check["name"]):
                self.assertFalse(
                    "klt" in check["argv"],
                    "an audit command that re-grades the report citing this "
                    "attestation would be circular",
                )
                self.assertNotIn("signoff-report.json", check["argv"])

    def test_item_1_inventory_binds_the_design_sources_and_a_pdk_free_check(self) -> None:
        inventory = json.loads(ITEM1_INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["schema_version"], 1)
        self.assertEqual(inventory["kind"], "t1-attestation-inventory")
        self.assertEqual(inventory["t1_item"], 1)
        self.assertEqual(
            inventory["sources"],
            ["design/gf180_nuclear_event_detector.sch", "design/derive_netlist.py"],
        )
        self.assertEqual(len(inventory["derived"]), 1)
        derived = inventory["derived"][0]
        self.assertEqual(derived["path"], "design/gf180_nuclear_event_detector.spice")
        # the freshness check re-derives the netlist; it needs no xschem, no PDK
        # and no grader, so the signoff CI job can run it
        self.assertEqual(
            derived["check"]["argv"], ["python3", "design/derive_netlist.py", "--check"]
        )
        self.assertNotIn("recorded", derived)
        for path in [*inventory["sources"], derived["path"]]:
            self.assertTrue((REPO_ROOT / path).is_file(), path)
            self.assertFalse(path.startswith(NOT_HYGIENE), path)

    def test_item_1_netlist_reproduces_from_the_schematic(self) -> None:
        inventory = json.loads(ITEM1_INVENTORY_PATH.read_text(encoding="utf-8"))
        argv = inventory["derived"][0]["check"]["argv"]
        fresh = subprocess.run(
            [*argv, "--stdout"], cwd=REPO_ROOT, capture_output=True, check=False
        )
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertEqual(
            fresh.stdout, NETLIST_PATH.read_bytes(),
            "a derivation printed from the schematic must be the committed bytes",
        )
        check = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_stale_netlist_fails_the_item_1_freshness_check(self) -> None:
        # a schematic edit without a re-derivation, and a hand-edited netlist,
        # both fail the check the attestation runs
        with tempfile.TemporaryDirectory() as tmp:
            sch = Path(tmp) / SCHEMATIC_PATH.name
            spc = Path(tmp) / NETLIST_PATH.name
            sch.write_bytes(SCHEMATIC_PATH.read_bytes())
            spc.write_bytes(NETLIST_PATH.read_bytes())
            base = [
                sys.executable,
                str(DESIGN_DIR / "derive_netlist.py"),
                "--schematic",
                str(sch),
                "--output",
                str(spc),
            ]
            self.assertEqual(subprocess.run([*base, "--check"], capture_output=True).returncode, 0)
            edited = sch.read_text(encoding="utf-8")
            self.assertEqual(edited.count("W=100u\nL=0.8u"), 1)
            sch.write_text(edited.replace("W=100u\nL=0.8u", "W=90u\nL=0.8u"), encoding="utf-8")
            stale = subprocess.run([*base, "--check"], capture_output=True, text=True, check=False)
            self.assertEqual(stale.returncode, 1, stale.stdout + stale.stderr)
            self.assertIn("STALE", stale.stderr)
            self.assertEqual(subprocess.run(base, capture_output=True).returncode, 0)
            self.assertEqual(subprocess.run([*base, "--check"], capture_output=True).returncode, 0)
            self.assertIn("w=90u l=0.8u", spc.read_text(encoding="utf-8"))
            spc.write_bytes(spc.read_bytes() + b"* hand edit\n")
            self.assertEqual(subprocess.run([*base, "--check"], capture_output=True).returncode, 1)

    def test_item_1_design_stays_in_the_ratified_device_domain(self) -> None:
        # record 0007: the 6.0 V families are the only sanctioned domain
        netlist = NETLIST_PATH.read_text(encoding="utf-8")
        self.assertTrue(
            netlist.rstrip().endswith(".ends gf180_nuclear_event_detector")
        )
        self.assertIn(
            ".subckt gf180_nuclear_event_detector VDD GND SENSE R_SET TEST CSET FLAG",
            netlist,
        )
        models = set()
        model_word = re.compile(r"(?<!\S)(" + "|".join(sorted(SANCTIONED_MODELS)) + r")(?=\s|$)")
        for line in netlist.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("*"):
                continue
            for directive in HARNESS_DIRECTIVES:
                self.assertFalse(
                    stripped.lower() == directive or stripped.lower().startswith(directive + " "),
                    f"the harness owns {directive}: {stripped!r}",
                )
            if stripped[0] in "XD":
                found = model_word.findall(stripped)
                # a device of any other family (a 3.3 V one, say) matches no
                # sanctioned model and fails here
                self.assertEqual(len(found), 1, stripped)
                models.add(found[0])
        self.assertEqual(models, SANCTIONED_MODELS)
        # record 0001: the sensing junction, cathode at SENSE, at least 1,000 um^2
        junction = next(line for line in netlist.splitlines() if line.startswith("DSENSE "))
        self.assertTrue(junction.startswith("DSENSE GND SENSE diode_nw2ps_06v0 "))
        area = re.search(r"area='(\S+) \* (\S+)'", junction)
        self.assertIsNotNone(area)
        self.assertGreaterEqual(_spice_value(area.group(1)) * _spice_value(area.group(2)), 1000e-12)
        # record 0002: one w=400u instance is outside the model's width bins
        for line in netlist.splitlines():
            width = re.search(r"\bw=(\S+)", line)
            if width:
                self.assertLessEqual(_spice_value(width.group(1)), 100.01e-6, line)

    def test_grading_command_exits_3_with_only_the_attested_items_met(self) -> None:
        proc = _run_klt(
            "signoff",
            "--manifest",
            "signoff/block-manifest.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertEqual(proc.stderr, "")
        fresh = json.loads(proc.stdout)
        self.assertIsNone(fresh["tier"])
        self.assertEqual(fresh["t1_item_count"], 11)
        self.assertEqual(fresh["t1_met_count"], len(MET_ITEMS))
        self.assertEqual(fresh["unmet_reason_counts"], {"no_evidence": 11 - len(MET_ITEMS)})
        for item_id in MET_ITEMS:
            self.assertEqual(_t1_item(fresh, item_id)["status"], "met")

    def test_committed_report_passes_freshness_check(self) -> None:
        proc = _run_klt(
            "signoff",
            "--manifest",
            "signoff/block-manifest.json",
            "--check",
            "signoff/signoff-report.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "match")
        self.assertEqual(verdict["drift"], [])

    def test_deliberately_stale_report_fails_freshness_check(self) -> None:
        # derived from the committed report, so the case still exercises drift
        # whichever T1 items hold credit: each met item withdrawn, and one
        # unmet item credited, each drift the report
        committed = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
        unmet = [
            item["id"] for item in committed["items"]
            if item["tier"] == "T1" and item["status"] == "unmet"
        ]
        self.assertTrue(unmet)
        cases = [(item_id, "withdraw") for item_id in MET_ITEMS] + [(unmet[0], "credit")]
        self.assertEqual(len(cases), len(MET_ITEMS) + 1)
        with tempfile.TemporaryDirectory() as tmp:
            for item_id, change in cases:
                with self.subTest(item_id=item_id, change=change):
                    stale = copy.deepcopy(committed)
                    for item in stale["items"]:
                        if item["tier"] == "T1" and item["id"] == item_id:
                            if change == "withdraw":
                                self.assertEqual(item["status"], "met")
                                item["status"], item["reason"], item["citation"] = (
                                    "unmet", "no_evidence", None,
                                )
                                stale["t1_met_count"] -= 1
                                stale["unmet_reason_counts"]["no_evidence"] += 1
                            else:
                                self.assertEqual(item["reason"], "no_evidence")
                                item["status"], item["reason"] = "met", None
                                stale["t1_met_count"] += 1
                                stale["unmet_reason_counts"]["no_evidence"] -= 1
                            break
                    stale_path = Path(tmp) / f"stale-item-{item_id}-{change}.json"
                    stale_path.write_text(
                        json.dumps(stale, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    proc = _run_klt(
                        "signoff",
                        "--manifest",
                        "signoff/block-manifest.json",
                        "--check",
                        str(stale_path),
                        "--format",
                        "json",
                    )
                    self.assertEqual(proc.returncode, 3, proc.stderr)
                    verdict = json.loads(proc.stdout)
                    self.assertEqual(verdict["status"], "drifted")
                    drifted_fields = {entry["field"] for entry in verdict["drift"]}
                    self.assertIn("t1_met_count", drifted_fields)
                    index = committed["items"].index(
                        next(
                            item for item in committed["items"]
                            if item["tier"] == "T1" and item["id"] == item_id
                        )
                    )
                    self.assertIn(f"items.{index}.status", drifted_fields, drifted_fields)

    def test_item_10_envelope_is_a_fresh_passing_attestation(self) -> None:
        envelope = json.loads(ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(envelope["kind"], "generic")
        self.assertEqual(envelope["t1_item"], 10)
        self.assertEqual(envelope["status"], "pass")
        self.assertEqual(
            envelope["provenance"]["input"]["content_hash"], _sha256(INVENTORY_PATH)
        )
        proc = _run_klt(
            "signoff",
            "--attest",
            "10",
            "--inventory",
            "signoff/item-10-inventory.json",
            "--check",
            "signoff/item-10-repo-hygiene.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "match")
        self.assertEqual(verdict["fresh_status"], "pass")
        self.assertEqual(verdict["drift"], [])

    def test_item_1_envelope_is_a_fresh_passing_attestation(self) -> None:
        envelope = json.loads(ITEM1_ENVELOPE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(envelope["kind"], "generic")
        self.assertEqual(envelope["t1_item"], 1)
        self.assertEqual(envelope["status"], "pass")
        recorded = {
            member["path"]["path"]: member["content_hash"]
            for member in envelope["provenance"]["input"]["paths"]
        }
        for path, content_hash in recorded.items():
            self.assertEqual(content_hash, _sha256(REPO_ROOT / path), path)
        freshness = [
            check for check in envelope["attestation"]["checks"]
            if check["check"] == "command"
        ]
        self.assertEqual(len(freshness), 1)
        self.assertEqual(freshness[0]["exit_status"], 0)
        self.assertTrue(freshness[0]["passed"])
        proc = _run_klt(
            "signoff",
            "--attest",
            "1",
            "--inventory",
            "signoff/item-1-inventory.json",
            "--check",
            "signoff/item-1-design-sources.json",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        verdict = json.loads(proc.stdout)
        self.assertEqual(verdict["status"], "match")
        self.assertEqual(verdict["fresh_status"], "pass")
        self.assertEqual(verdict["drift"], [])

    def test_tampered_envelope_fails_its_own_check(self) -> None:
        for envelope_path, item_id, inventory, envelope in (
            (ENVELOPE_PATH, 10, "signoff/item-10-inventory.json", "signoff/item-10-repo-hygiene.json"),
            (ITEM1_ENVELOPE_PATH, 1, "signoff/item-1-inventory.json", "signoff/item-1-design-sources.json"),
        ):
            with self.subTest(item_id=item_id):
                committed = json.loads(envelope_path.read_text(encoding="utf-8"))
                with tempfile.TemporaryDirectory() as tmp:
                    tampered = copy.deepcopy(committed)
                    last = tampered["attestation"]["checks"][-1]
                    self.assertTrue(last["passed"])
                    last["passed"] = False
                    tampered_path = Path(tmp) / f"tampered-item-{item_id}.json"
                    tampered_path.write_text(
                        json.dumps(tampered, indent=2) + "\n",
                        encoding="utf-8",
                    )
                    proc = _run_klt(
                        "signoff",
                        "--attest",
                        str(item_id),
                        "--inventory",
                        inventory,
                        "--check",
                        str(tampered_path),
                        "--format",
                        "json",
                    )
                    self.assertEqual(proc.returncode, 3, proc.stderr)
                    verdict = json.loads(proc.stdout)
                    self.assertEqual(verdict["status"], "drifted")
                    self.assertEqual(
                        [entry["committed"] for entry in verdict["drift"]],
                        [False],
                    )

    def _grade_envelope_copy(self, mutate) -> dict:
        """Grade a temp manifest citing a mutated copy of the item 1 envelope."""
        envelope = json.loads(ITEM1_ENVELOPE_PATH.read_text(encoding="utf-8"))
        mutate(envelope)
        with tempfile.TemporaryDirectory() as tmp:
            envelope_path = Path(tmp) / "item-1-copy.json"
            envelope_path.write_text(json.dumps(envelope, indent=2) + "\n", encoding="utf-8")
            manifest_path = Path(tmp) / "manifest-copy.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "block": "gf180-nuclear-event-detector",
                        "kind": "analog",
                        "evidence": {
                            "1": {
                                "file": str(envelope_path),
                                "content_hash": envelope["provenance"]["input"]["content_hash"],
                            }
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc = _run_klt(
                "signoff",
                "--manifest",
                str(manifest_path),
                "--repo-root",
                str(REPO_ROOT),
                "--format",
                "json",
            )
            self.assertEqual(proc.returncode, 3, proc.stderr)
            self.assertEqual(proc.stderr, "")
            return _t1_item(json.loads(proc.stdout), 1)

    def test_an_edited_netlist_member_grades_item_1_stale(self) -> None:
        # the grader re-hashes every attested member: a netlist that no longer
        # matches the hash the envelope recorded is stale, with the member named
        def edit_netlist_member(envelope: dict) -> None:
            member = next(
                member for member in envelope["provenance"]["input"]["paths"]
                if member["path"]["path"] == "design/gf180_nuclear_event_detector.spice"
            )
            member["content_hash"] = "sha256:" + "0" * 64

        item = self._grade_envelope_copy(edit_netlist_member)
        self.assertEqual(item["status"], "unmet")
        self.assertEqual(item["reason"], "stale_evidence")
        members = {
            member["path"]["path"]: member["status"]
            for member in item["detail"]["artifact_binding"]["members"]
        }
        self.assertEqual(members["design/gf180_nuclear_event_detector.spice"], "stale")
        self.assertEqual(members["design/gf180_nuclear_event_detector.sch"], "verified")

    def test_a_failed_freshness_check_grades_item_1_unmet(self) -> None:
        def fail_freshness(envelope: dict) -> None:
            check = envelope["attestation"]["checks"][-1]
            self.assertEqual(check["check"], "command")
            check["passed"], check["exit_status"] = False, 1
            envelope["attestation"]["passed_count"] -= 1
            envelope["status"] = "fail"

        item = self._grade_envelope_copy(fail_freshness)
        self.assertEqual(item["status"], "unmet")
        self.assertEqual(item["reason"], "check_failed")

    def test_an_unchanged_envelope_copy_grades_item_1_met_only_against_the_repo(
        self,
    ) -> None:
        item = self._grade_envelope_copy(lambda envelope: None)
        self.assertEqual(item["status"], "met")
        self.assertIsNone(item["reason"])
        self.assertTrue(item["citation"]["input_verified"])

    def test_harness_coverage_alone_leaves_circuit_layout_and_corners_unmet(
        self,
    ) -> None:
        smoke_record = "sim/smoke-5v/records/20261122-215100-2915fb6.md"
        smoke_tb = "sim/smoke-5v/testbench/tb.json"
        for rel in (smoke_record, smoke_tb):
            self.assertTrue(
                (REPO_ROOT / rel).is_file(),
                f"cited harness fixture is missing: {rel}",
            )
        harness_command = [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            "sim/tests",
        ]
        harness_run = subprocess.run(
            harness_command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            harness_run.returncode,
            0,
            "harness command must succeed so the grader withholds credit "
            f"for design reasons, not command failure:\n{harness_run.stderr}",
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            generic_pass = tmp_dir / "harness-smoke-generic.json"
            generic_pass.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "kind": "generic",
                        "status": "pass",
                        "summary": "Passing harness smoke check, not design evidence",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            file_manifest = tmp_dir / "manifest-harness-files.json"
            file_manifest.write_text(
                json.dumps(
                    {
                        "block": "gf180-nuclear-event-detector",
                        "kind": "analog",
                        "evidence": {
                            "1": smoke_record,
                            "2": smoke_tb,
                            "3": str(generic_pass),
                            "4": str(generic_pass),
                            "5": str(generic_pass),
                            "6": str(generic_pass),
                            "7": str(generic_pass),
                            "9": str(generic_pass),
                            "10": str(generic_pass),
                            "11": str(generic_pass),
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc_files = _run_klt(
                "signoff",
                "--manifest",
                str(file_manifest),
                "--format",
                "json",
            )
            self.assertEqual(proc_files.returncode, 3, proc_files.stderr)
            res_files = json.loads(proc_files.stdout)
            self.assertIsNone(res_files["tier"])
            self.assertEqual(res_files["t1_met_count"], 0)
            by_id = {
                item["id"]: item for item in res_files["items"] if item["tier"] == "T1"
            }
            for item_id in (1, 2, 3, 4, 5, 6, 7, 9, 10, 11):
                self.assertEqual(by_id[item_id]["status"], "unmet")
            # The cited smoke files were read and declined as design evidence;
            # a missing file would surface as a different reason.
            self.assertEqual(by_id[1]["reason"], "unreadable_evidence")
            self.assertEqual(by_id[2]["reason"], "unrecognized_envelope")

            cmd_manifest = tmp_dir / "manifest-harness-cmd.json"
            cmd_manifest.write_text(
                json.dumps(
                    {
                        "block": "gf180-nuclear-event-detector",
                        "kind": "analog",
                        "evidence": {
                            "1": {"command": harness_command},
                            "5": {"command": harness_command},
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            proc_cmd = _run_klt(
                "signoff",
                "--manifest",
                str(cmd_manifest),
                "--format",
                "json",
            )
            self.assertEqual(proc_cmd.returncode, 3, proc_cmd.stderr)
            res_cmd = json.loads(proc_cmd.stdout)
            self.assertIsNone(res_cmd["tier"])
            self.assertEqual(res_cmd["t1_met_count"], 0)
            cmd_by_id = {
                item["id"]: item for item in res_cmd["items"] if item["tier"] == "T1"
            }
            for item_id in (1, 5):
                self.assertEqual(cmd_by_id[item_id]["status"], "unmet")
                self.assertNotEqual(cmd_by_id[item_id]["reason"], "command_failed")
                self.assertEqual(cmd_by_id[item_id]["reason"], "unreadable_evidence")


if __name__ == "__main__":
    unittest.main()

# signoff — T1 evidence baseline

This directory holds the machine-graded T1 evidence manifest and report for
`gf180-nuclear-event-detector` (`kind: "analog"`), graded against the
klayout-tools `docs/design-evidence-tiers.md` T1 checklist, together with the
repository-owned checks, the item 1 design-source attestation and the item 10
attestation that keep the evidence honest between gradings.

The committed report grades **T1 item 1 (Design sources) `met`** and **T1
item 10 (Repo hygiene) `met`**, and the other nine T1 items `unmet`
(`no_evidence`), so `tier` stays `null`. Item 1 attests that the detector
SPICE subcircuit is what its derivation produces from the committed
schematic; it is not a statement that the design meets any target-spec row.
This advances the evidence tracking work under issue #3. **Issue #3 remains open** for the
separate tier award once real design, layout, simulation, and statistical
evidence exist; tier awards are separate from this report.

Existing specification files (`spec/`), simulation pin files
(`sim/toolchain.json`, `sim/pdk.json`), the placeholder layout pin file
(`layout/toolchain.json`), and harness checks (`sim/smoke.sh`, `sim/tests/`,
`.github/workflows/smoke.yml`) are left intact.

## Files

| Path | Purpose |
| --- | --- |
| `signoff/block-manifest.json` | Analog block manifest declaring `block: "gf180-nuclear-event-detector"`, `kind: "analog"`, and `evidence` for items 1 and 10. Item 10 pins its attestation envelope by the `content_hash` of the inventory it attests; item 1 pins its envelope by the combined digest of the attested set (the two design sources, the derived netlist and the inventory). |
| `signoff/signoff-report.json` | Committed JSON tier report emitted by `klt signoff --manifest`. |
| `signoff/item-1-inventory.json` | `t1-attestation-inventory` for T1 item 1: the detector schematic, its derivation script, and the derived SPICE subcircuit with the freshness check that re-derives it. |
| `signoff/item-1-design-sources.json` | Item 1 attestation envelope minted by `klt signoff --attest 1` over the inventory: `status: "pass"`, 4/4 checks (three present members, one freshness command). |
| `signoff/item-10-inventory.json` | `t1-attestation-inventory` for T1 item 10: the repo-owned hygiene files and the audit commands that keep the harness and evidence formats valid. |
| `signoff/item-10-repo-hygiene.json` | Item 10 attestation envelope minted by `klt signoff --attest 10` over the inventory: `status: "pass"`, 11/11 checks. |
| `signoff/check.py` | Repository-owned checks: `records` (append-only evidence) and `claims` (the automated text check decision record 0010 requires). Standard library only. |
| `signoff/tests/test_signoff_baseline.py` | Unit tests verifying the manifest pins, the report's item 1 and item 10 grades and anchored citations, both inventories' scope, the netlist's reproducibility from the schematic and its ratified device domain, `--check` freshness for the report and both attestations, tamper, stale-member and stale-report drift detection, and non-crediting of harness checks. |
| `signoff/tests/test_checks.py` | Unit tests for both checks: clean and seeded-failure cases in scratch Git repositories for tracked text outside the documentation directories, a commit message, PR metadata, and appended, modified, deleted and renamed records; plus the committed tree's own clean pass. |
| `signoff/README.md` | This file: grader revision, recorded verdict, harness-vs-design classification, the item 1 and item 10 attestation contracts, the item 10 mapping, the checks, and regeneration/freshness instructions. |

## Grader revision and recorded grading run

The committed `signoff/signoff-report.json` was generated from a clean checkout
root with the pinned `klt` at the exact revision below (see *Pinning the exact
grader revision*):

- **Version**: `0.10.4.dev10+g057f6f37ade3`
- **Git commit**: `057f6f37ade3a54006514ee587d6784f6e797fa8`
- **Reinstall spec**: `klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@057f6f37ade3a54006514ee587d6784f6e797fa8`
- **Grading ruleset ID**: `sha256:f00a0f846d9ae8c86436ccf8558657d17b60bccd36fcfb673d68c979de260f30`
- **Bundled checklist doc**: `docs/design-evidence-tiers.md` (`source_doc_content_hash`: `sha256:ac9a88856243cac0ee170e57d6268f102060c1f4f3511cec71353d4ae3eb67c7`)

Command run from the repository root:

```bash
klt signoff --manifest signoff/block-manifest.json \
  --require-grading-ruleset sha256:f00a0f846d9ae8c86436ccf8558657d17b60bccd36fcfb673d68c979de260f30 \
  --format json -o signoff/signoff-report.json
```

(Running the same command without `-o` emits the identical JSON on stdout; `-o`
writes the file atomically on exit `0` or `3`.)

- **Exit status**: **`3`** (`tier: null` — valid report rendered with unmet T1
  items; exit `1` is a real error and exit `2` is a usage error).
- **Summary counts**: `t1_item_count: 11`, `t1_met_count: 2`,
  `unmet_reason_counts: {"no_evidence": 9}`.

### Current item status

| Tier | Item | Title | Status | Reason | Current repository state |
| --- | --- | --- | --- | --- | --- |
| T1 | 1 | Design sources | **`met`** | — | Cites `signoff/item-1-design-sources.json`, a passing artifact-anchored attestation over the set `design/gf180_nuclear_event_detector.sch`, `design/derive_netlist.py`, `design/gf180_nuclear_event_detector.spice` and `signoff/item-1-inventory.json` (every member `verified`, `input_verified: true`). The netlist is re-derived from the schematic by the inventory's freshness check. No design row is verified by this: it attests the source, not the design. |
| T1 | 2 | Layout | `unmet` | `no_evidence` | `layout/` contains only `layout/README.md` and placeholder `layout/toolchain.json`; no GDS/OASIS stream exists. |
| T1 | 3 | DRC clean | `unmet` | `no_evidence` | No layout or `klt drc` report exists. |
| T1 | 4 | LVS clean | `unmet` | `no_evidence` | No schematic/layout pair or `klt lvs` report exists. |
| T1 | 5 | Full corner verification vs a ratified spec | `unmet` | `no_evidence` | `spec/target-spec.md` is ratified, but no design testbench or `klt sim` design-corner sweep exists. |
| T1 | 6 | Statistical claims carry Monte Carlo evidence | `unmet` | `no_evidence` | No design Monte Carlo (`klt sim` + `klt yield`) campaign exists; analog blocks cannot claim `not_applicable`. |
| T1 | 7 | Post-layout verification | `unmet` | `no_evidence` | No layout or `klt pex` report exists. |
| T1 | 8 | Characterization report | `unmet` | `no_evidence` | No per-spec-row characterization report or envelope exists. |
| T1 | 9 | Testbenches shipped | `unmet` | `no_evidence` | No design testbenches or `--attest 9` inventory/envelope exist; `sim/smoke*` are harness checks and `sim/probes/` are spec-decision inputs. |
| T1 | 10 | Repo hygiene | **`met`** | — | Cites `signoff/item-10-repo-hygiene.json`, a passing artifact-anchored attestation over `signoff/item-10-inventory.json` (`input_verified: true`). |
| T1 | 11 | Power delivery (structural) | `unmet` | `no_evidence` | No layout, `klt erc` report, or `klt lvs` report exists. |
| T2 | — | T2 — signoff-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |
| T3 | — | T3 — silicon-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |
| T4 | — | T4 — production-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |

## Classification of existing checks and repository artifacts

One real design source exists: the detector schematic under `design/` and the
SPICE subcircuit derived from it (item 1). No layout, no design testbench and
no design-corner record exists yet. Existing simulation and CI assets are
classified explicitly below so harness plumbing is never mistaken for design
verification:

| Path(s) | Classification | Real design source? | Scope and signoff effect |
| --- | --- | --- | --- |
| `sim/tests/` (`test_ci_pdk_check.py`, `test_ci_pin_check.py`, `test_corner_bundles.py`, `test_matrix_conformance.py`, `test_selftest_evaluation.py`, `test_single_evaluation.py`) | **Harness coverage** | No | PDK-free Python unit tests pinning harness corner bundles, matrix conformance, pin/PDK checks, and evaluation paths. Grants no T1 design credit. |
| `sim/smoke/` (`testbench/`, `records/`, `corners/`, `netlist-snapshots/`) | **Harness coverage** | No | Neutral 3.3 V `nfet_03v3` bench (`HARNESS CHECK, NOT A BLOCK CLAIM`). Proves PDK resolution, corner switching, and append-only recording only. |
| `sim/smoke-5v/` (`testbench/`, `records/`, `corners/`, `netlist-snapshots/`) | **Harness coverage** | No | Neutral 5 V `nfet_06v0` + `diode_nd2ps_06v0` + `npolyf_u` bench (`HARNESS CHECK, NOT A BLOCK CLAIM`). Proves 6 V-domain resolution and non-MOS corner switching only. |
| `sim/smoke.sh` | **Harness coverage** | No | One-command harness acceptance script (unit tests, sabotaged-corner selftests, recorded smoke runs for `sim/smoke` and `sim/smoke-5v`). |
| `.github/workflows/smoke.yml`, `sim/ci_pin_check.py`, `sim/ci_pdk_check.py` | **Harness coverage** | No | Smoke CI workflow verifying pins, `sim/tests`, PDK cache revision, `./sim/smoke.sh`, and clean tracked tree. |
| `.github/workflows/signoff.yml`, `signoff/check.py`, `signoff/tests/` | **Hygiene coverage** | No | Signoff CI workflow and the repository-owned checks: report and attestation freshness, append-only records, the decision record 0010 text check, and their tests. Backs T1 item 10 only; grants no circuit, layout or verification credit. |
| `sim/probes/` (`gm_cj.sh`, `headroom_vgs.sh`, `rint_series.sh`) | **Spec-decision inputs** | No | Single-operating-point `ngspice -b` probes backing quantitative arguments in `spec/decisions/0001`, `0002`, `0003`, `0004`, and `0006`. Neither design testbenches nor PVT grid runs. |
| `spec/target-spec.md`, `spec/decisions/0001`–`0011` | **Ratified specification** | No | Binding electrical targets and verification methods (ratified via issue #1 / PR #6 and updated by PR #50). Defines what future design evidence must pass. |
| `design/gf180_nuclear_event_detector.sch`, `design/gf180_nuclear_event_detector.spice`, `design/derive_netlist.py`, `design/README.md`, `design/tests/` | **Design source** (item 1 only) | Yes | Schematic-level only: the detector subcircuit, its derivation and the derivation's regressions. Backs T1 item 1 and nothing else; it is not a testbench, a corner sweep or a measured result, and the design it captures is unverified against every target-spec row until the design benches run. |
| `layout/README.md`, `layout/toolchain.json`, `measurements/README.md` | **Empty placeholders** | No | No GDS/OASIS streams or layout/silicon measurements exist yet; `layout/toolchain.json` still has `<!-- FILL: ... -->` placeholders. |

A passing harness check alone earns no design credit: circuit (items 5, 6, 8,
9), layout (items 2, 3, 4, 7, 11), and design-corner verification (item 5)
stay `unmet`. `signoff/tests/test_signoff_baseline.py` keeps the negative
cases that show it: citing committed smoke records, smoke bench manifests,
passing bare `generic` envelopes, or command-backed `sim/tests` invocations
for item 1 and the rest still yields `tier: null` and `t1_met_count: 0`,
with the smoke record graded `unreadable_evidence` as design source.

### Unexpected failures and reproducers

No unexpected failures occurred during verification on the clean checkout:

- `python3 -m unittest discover -s sim/tests -v` — exit `0` (47/47 tests passed).
- `python3 -m sim.ci_pin_check` — exit `0`.
- `python3 signoff/check.py records` and `python3 signoff/check.py claims` — exit `0`.
- `klt signoff --attest 10 --inventory signoff/item-10-inventory.json --check signoff/item-10-repo-hygiene.json` — exit `0` (`status: "match"`, `fresh_status: "pass"`).
- `klt signoff --attest 1 --inventory signoff/item-1-inventory.json --check signoff/item-1-design-sources.json` — exit `0` (`status: "match"`, `fresh_status: "pass"`); it runs the netlist freshness check again.
- `klt signoff --manifest signoff/block-manifest.json --format json` — exit `3` (expected: 2/11 T1 items met, the rest `no_evidence`).
- `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json --format json` — exit `0` (`status: "match"`).
- `python3 -m unittest discover -s signoff/tests -v` — exit `0` (checker and signoff baseline tests).
- `python3 design/derive_netlist.py --check` — exit `0` (the committed netlist is what the derivation produces from the committed schematic).
- `python3 -m unittest discover -s design/tests -v` — exit `0` (the derivation's own regressions; not part of the signoff CI job).

Any future failing or missing check remains unmet and must be recorded here
with its exact command and observed failure output.

## Item 10 (Repo hygiene) checklist mapping

`docs/design-evidence-tiers.md` defines T1 item 10 (**Repo hygiene**) as:

> a README stating what the block is, its spec table, and how to reproduce every
> result; a license; CI that at minimum keeps the harness and evidence formats
> valid.

Additionally, `klt signoff --manifest` grants item 10 credit only when
`block-manifest.json` cites a passing artifact-anchored `generic` envelope
produced by `klt signoff --attest 10 --inventory <inventory>` over repo-owned
hygiene files (excluding resync-managed paths such as `.loom/`, `.claude/`,
`.gitignore`, and `CLAUDE.md`).

| Item 10 requirement | Where it is met | Status |
| --- | --- | --- |
| README states what the block is | `README.md` (electrical scope, laboratory detector description, general-purpose science instrument notice). The mutable design-stage summary lives in `STATUS.md`, linked from the README's `## Status` heading, so the README changes only when the owner means to change the evidence. | Covered |
| README carries the spec table | `README.md` (`Target specification (RATIFIED 2026-11-19, see issue #1)`), synced with the ratified `spec/target-spec.md`. | Covered; keep synced with any future ratified decision record. |
| README states how to reproduce every result | `README.md` § *Reproducing results*: the harness unit tests, `./sim/smoke.sh`, the signoff tests, `klt signoff --manifest … --check …`, and `signoff/check.py`, with the link to the pinned grader installation below. | Covered |
| License | `LICENSE` (Apache License 2.0, linked from `README.md`). | Covered |
| CI keeps the harness valid | `.github/workflows/smoke.yml` (`sim.ci_pin_check`, `unittest discover -s sim/tests`, `sim.ci_pdk_check`, `./sim/smoke.sh`, clean tracked-tree check); `package.json`'s `test`, `lint`, `check:ci` and `check:all` scripts run the checks and tests instead of the placeholders they replaced. | Covered. Layout CI does not exist yet and lands with the layout. |
| CI keeps evidence formats valid | `.github/workflows/signoff.yml`: the signoff tests, `klt signoff --manifest … --check …` (report freshness), `klt signoff --attest 10 … --check …` (attestation freshness), `signoff/check.py records` (append-only evidence) and `signoff/check.py claims` (the automated text check required by `spec/decisions/0010-claims.md`). | Covered |
| Grader-accepted item 10 inventory and attestation | `signoff/item-10-inventory.json` (`kind: "t1-attestation-inventory"`, `t1_item: 10`), `signoff/item-10-repo-hygiene.json` (minted by `klt signoff --attest 10`), pinned in `signoff/block-manifest.json` and graded `met`. | Covered |

### The item 10 attestation contract

**Inventory.** `signoff/item-10-inventory.json` binds, by raw-byte `sha256`,
the durable hygiene evidence: `README.md`, `LICENSE`, the ratified spec table
`spec/target-spec.md`, the npm script wiring `package.json`, and the
repository-owned check script `signoff/check.py`. The two CI workflows are
bound by their canonical YAML parse (`attest: "yaml"`), so a comment or
reformatting edit is not drift while a removed step or changed command is.
Resync-managed files (`.loom/`, `.claude/`, `.agents/`, `.gitignore`,
`AGENTS.md`, `CLAUDE.md`) and the living `STATUS.md` are deliberately absent:
they are tooling or a status surface, not hygiene evidence, and listing them
would turn every resync or stage change into a stale attestation.

**Audit commands.** The inventory's `checks` run under `--attest` at mint time
and again under `--attest --check`, from any checkout, with Git and Python
only: the harness unit tests (`sim/tests`), the check script's own tests
(`signoff/tests/test_checks.py`), `python3 signoff/check.py records` and
`python3 signoff/check.py claims`. **The signoff re-grade is deliberately not
an audit command**: the report grades the attestation, so auditing the report
while minting the envelope it cites would be circular (the grader documents
this cycle and its `takes_candidate` escape hatch under "Item 10 ordering").
`.github/workflows/signoff.yml` runs both freshness checks instead, one after
the other.

**What invalidates it.** Any byte change to an inventoried file, to the
inventory, or any failing audit command leaves the committed envelope stale:
`klt signoff --attest 10 … --check …` exits `3`, the report's item 10 grades
`unmet` / `stale_evidence`, and `klt signoff --manifest … --check …` exits `3`
until the report is regenerated. The envelope's `manifest_entry.content_hash`
in `signoff/block-manifest.json` is the `sha256` of the inventory file itself,
so it moves only when the inventory changes.

**Re-attesting is the repo owner's sign-off action.** An agent must not
regenerate the envelope to clear a red check. A PR whose declared subject *is*
a deliberate hygiene-evidence edit may carry the re-attested envelope, provided
the owner reviews and approves it and the PR body names the hygiene files that
changed. The sequence, from the root of a clean checkout with the pinned `klt`
first on `PATH`:

```bash
klt signoff --attest 10 --inventory signoff/item-10-inventory.json \
  -o signoff/item-10-repo-hygiene.json --format json
```

`-o` writes only a passing envelope, and only when its bytes changed; a
failing audit writes nothing (exit `3`). If the inventory changed, paste the
printed `manifest_entry` (`{"file", "content_hash"}`) into
`signoff/block-manifest.json`, then regenerate the report (below). It has
converged when
`klt signoff --attest 10 --inventory signoff/item-10-inventory.json --check signoff/item-10-repo-hygiene.json`
and `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json`
both exit `0`.

## Item 1 (Design sources) attestation

`docs/design-evidence-tiers.md` defines T1 item 1 (**Design sources**) as:

> committed schematic sources (or generator) plus the netlist derived from
> them, regenerated on design change.

**Inventory.** `signoff/item-1-inventory.json` (`kind: "t1-attestation-inventory"`,
`t1_item: 1`) names two sources and one derived file, all bound by raw-byte
`sha256` into the envelope and its `provenance.input.paths` set:

- `design/gf180_nuclear_event_detector.sch`, the xschem schematic, and
  `design/derive_netlist.py`, the deterministic derivation (a generator for the
  grader's purposes, and the thing that makes the netlist reproducible on any
  checkout);
- `design/gf180_nuclear_event_detector.spice`, the derived SPICE subcircuit,
  with the freshness `check` `python3 design/derive_netlist.py --check`.

The check re-derives the netlist from the schematic in memory (standard
library only: no xschem, no PDK, no grader) and exits `0` only when the
committed file matches byte for byte. So it proves the netlist is what the
derivation produces from the committed schematic; it does not prove the
schematic is the right design, and it is not a grader re-run (nothing in the
check calls `klt`, so there is no cycle with the report that cites it).

**What invalidates it.** Any byte change to the schematic, the derivation
script, the netlist or the inventory leaves the committed envelope stale, and
`klt signoff --attest 1 ... --check` exits `3`: an edited member is
`status: "drifted"`, and a netlist that no longer matches its schematic fails
the freshness check (`fresh_status: "fail"`). `klt signoff --manifest ...
--check ...` exits `3` as well, because grading re-hashes every attested
member and an edited one grades item 1 `unmet` / `stale_evidence` with the
member named. `.github/workflows/signoff.yml` runs the report freshness
check, so either drift is red in CI.

**A design change is a re-attestation.** Edit the schematic, re-derive,
re-attest, re-pin, regenerate the report, and commit all of it together:

```bash
python3 design/derive_netlist.py                               # rewrite the netlist
klt signoff --attest 1 --inventory signoff/item-1-inventory.json \
  -o signoff/item-1-design-sources.json --format json
```

Paste the printed `manifest_entry` (`{"file", "content_hash"}`) into
`signoff/block-manifest.json` under `"1"`: the pin is the combined set
digest, so it moves whenever the schematic, the derivation, the netlist or the
inventory changes. Then regenerate the report (below). It has converged when
`klt signoff --attest 1 --inventory signoff/item-1-inventory.json --check signoff/item-1-design-sources.json`
and `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json`
both exit `0`. The envelope has no actor or timestamp: who attested is the
commit that changed it.

## Repository-owned checks (`signoff/check.py`)

Two PDK-free checks, standard library only. `npm run lint` runs both;
`.github/workflows/signoff.yml` runs each as its own step; the item 10
inventory runs both as audit commands. Exit `0` pass, `1` violation, `2` the
comparison or scan could not be completed. An unreadable tracked file or a
failed Git read reports the path or command and exits `2`.

**`records` — append-only evidence.** Every tracked path with a `records/`
directory component at any depth (`sim/smoke/records/`,
`sim/smoke-5v/records/`, and whatever lands under `measurements/` or `design/`
later) is immutable once committed. The check compares the PR base tree with
the proposed tree: appended record files are accepted; a record present at the
base that is modified, deleted, mode-changed, type-changed, or moved or renamed
(a deletion of the original) is rejected. A correction is a new record. Edits
outside a `records/` directory are free.

**`claims` — decision record 0010's automated text check.** Three inputs, the
full scope of target-spec row 10: every tracked file in the working tree (the
`git grep` scope — binary files and symlinks are skipped, untracked files are
not part of a change until added), every commit message in the change's
revision range, and the pull-request title and body. A violation is either a
prohibited *figure* (a number followed by an ionizing-exposure unit of the
rad, gray, sievert, roentgen or rem family, with its optional silicon
qualifier, or by coulomb per kilogram) or a prohibited *citation* (a military
specification designation). A bare `R` alongside a component name or resistor
designator denotes a resistor value, as in an assembly instruction. A sentence
that only states the prohibition passes. The check matches across wrapped lines within a
paragraph and reports the line where each hit starts as
`location: kind 'match' | line`. It also prints the command, the revisions
scanned and the result.

**Comparison revisions.** In CI (`GITHUB_ACTIONS` or `CI` set) the event
determines which inputs the checks require. Each push has its own workflow run.
Updates to the same PR can cancel an earlier run.

| Event | Protected records | Commit messages | PR metadata |
| --- | --- | --- | --- |
| `pull_request` (opened, synchronize, reopened, edited) | The checked-out merge result’s first parent (the target tip) to the merge result. The merge must have exactly two parents: the second is the event’s head SHA, the first is the event’s base SHA or a descendant of it (the base branch may have moved since the event). | `merge-base(base, head)..head` | The event payload's `pull_request.title` and `.body`, falling back to `SIGNOFF_PR_TITLE` / `SIGNOFF_PR_BODY` |
| `push` to `main` | Event’s `before` and `after` trees | `before..after` | Not applicable |

An unsupported event, missing or unusable revision, or missing PR metadata
field returns exit `2`. An explicitly empty or null PR body is valid.

The environment variables are `SIGNOFF_EVENT`, `SIGNOFF_PR_BASE_SHA`,
`SIGNOFF_PR_HEAD_SHA`, `SIGNOFF_PUSH_BEFORE`, `SIGNOFF_PUSH_AFTER`,
`SIGNOFF_PR_TITLE` and `SIGNOFF_PR_BODY`.

**Local use.** With no flags, `records` compares `origin/main` with the proposed
merge result. If the branches have diverged, it computes that tree with
`git merge-tree --write-tree` (Git 2.38 or later). A merge conflict returns
exit `2`. The commit-message range for `claims` is
`merge-base(origin/main, HEAD)..HEAD`. If `origin/main` is missing, equals
`HEAD`, or shares no history with it, `records` prints `SKIP (local-only)` and
exits `0`. In that case, `claims` still scans the working tree and any supplied
PR metadata.

To reproduce a PR run, set `target_tip`, `pr_head` and `pr_merge_commit` to its
target, head and merge SHAs. Run the following in the merge checkout.

```bash
python3 signoff/check.py records --base "$target_tip" --head "$pr_merge_commit"
python3 signoff/check.py claims --base "$target_tip" --head "$pr_head" --merge-base \
  --pr-title-file pr-title.txt --pr-body-file pr-body.txt
```

With explicit revisions, `--base REV`
defaults the other end to `HEAD`, and `--head REV` sets it explicitly.
`SIGNOFF_PR_TITLE` / `SIGNOFF_PR_BODY` are
the environment alternative to the two files. On a push there is no PR
metadata to scan.

## Regeneration and freshness verification

### Pinning the exact grader revision

Every command below (minting, regeneration, freshness checks, and the test
suite) must run the pinned grader at commit
`057f6f37ade3a54006514ee587d6784f6e797fa8` (`0.10.4.dev10+g057f6f37ade3`); a
different `klt` on `PATH` can reject `--require-grading-ruleset` or grade
differently. Provision the exact commit in a throwaway virtual environment
without modifying host-wide tools, then put that environment first on `PATH`
for the rest of the shell session:

```bash
KLT_COMMIT=057f6f37ade3a54006514ee587d6784f6e797fa8
WORK=$(mktemp -d)
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install \
  "klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@${KLT_COMMIT}"
export PATH="$WORK/venv/bin:$PATH"
klt version --format json   # must report git_commit 057f6f37ade3a54006514ee587d6784f6e797fa8
```

With the pinned `klt` first on `PATH`, `--require-grading-ruleset` guarantees
the same grading ruleset is running. `.github/workflows/signoff.yml` installs
the same commit and is the second place the pin is recorded; move both
together.

### Minting the item 1 attestation

After a deliberate design change, with the schematic re-derived (see *Item 1
(Design sources) attestation* above):

```bash
klt signoff --attest 1 --inventory signoff/item-1-inventory.json \
  -o signoff/item-1-design-sources.json --format json
```

Expected exit status: `0` (`status: "pass"`; the envelope is written when its
bytes changed), `3` the netlist freshness check failed (nothing written),
`1` a malformed inventory.

### Checking item 1 attestation freshness

```bash
klt signoff --attest 1 --inventory signoff/item-1-inventory.json \
  --check signoff/item-1-design-sources.json --format json
```

Expected exit status: `0` with `"status": "match"` and `"fresh_status": "pass"`.
A stale or tampered envelope, an edited source or netlist, or a freshness
check that no longer passes exits `3`.

### Minting the item 10 attestation

Only for a deliberate hygiene-evidence edit, under the owner's review (see
*Re-attesting is the repo owner's sign-off action* above):

```bash
klt signoff --attest 10 --inventory signoff/item-10-inventory.json \
  -o signoff/item-10-repo-hygiene.json --format json
```

Expected exit status: `0` (`status: "pass"`; the envelope is written when its
bytes changed), `3` an audit command failed (nothing written), `1` a malformed
inventory or a flag conflict.

### Checking attestation freshness

```bash
klt signoff --attest 10 --inventory signoff/item-10-inventory.json \
  --check signoff/item-10-repo-hygiene.json --format json
```

Expected exit status: `0` with `"status": "match"` and `"fresh_status": "pass"`.
A stale or tampered envelope, an edited inventoried file, or an audit command
that no longer passes exits `3` (`"status": "drifted"`, or a faithfully
reproduced `"fresh_status": "fail"`).

### Regenerating `signoff/signoff-report.json`

From the root of a clean checkout:

```bash
klt signoff --manifest signoff/block-manifest.json \
  --require-grading-ruleset sha256:f00a0f846d9ae8c86436ccf8558657d17b60bccd36fcfb673d68c979de260f30 \
  --format json -o signoff/signoff-report.json
```

Expected exit status: `3` while any T1 item is unmet (`tier: null`), `0` only
when all 11 T1 items are met (2 of 11 are met today).

### Checking report freshness

From the repository root:

```bash
klt signoff --manifest signoff/block-manifest.json \
  --check signoff/signoff-report.json --format json
```

Expected exit status: `0` with `"status": "match"`. A stale or tampered report
exits `3` with `"status": "drifted"`. Note the different exit semantics from
regeneration: the same exit `3` means *unmet items* on regeneration and
*drift* on a freshness check.

### Running the signoff tests

From the repository root (requires the pinned `klt` first on `PATH`, per the
setup above):

```bash
python3 -m unittest discover -s signoff/tests -v
```

These tests stay under `signoff/tests/` rather than `sim/tests/` so the
existing `.github/workflows/smoke.yml` harness workflow (which does not install
`klayout-tools`) remains untouched and green. `signoff/tests/test_checks.py`
needs no `klt`; it is the one signoff test module the item 10 inventory runs as
an audit command, because the baseline tests grade the report that grades the
attestation. The baseline tests also run the item 1 netlist freshness check
and its stale case, so the signoff CI job exercises the derivation without a
workflow change. The derivation's own regressions are separate:

```bash
python3 -m unittest discover -s design/tests -v
```

They are not run by the signoff CI job (adding a step there is a hygiene
change that re-attests item 10, the owner's sign-off action).

# signoff — T1 evidence baseline

This directory holds the machine-graded T1 evidence manifest and baseline report
for `gf180-nuclear-event-detector` (`kind: "analog"`), graded against the
klayout-tools `docs/design-evidence-tiers.md` T1 checklist.

This baseline advances the evidence tracking work under issue #3. **Issue #3
remains open** for the separate tier award once real design, layout, simulation,
and hygiene evidence exist; tier awards are separate from this report.

Existing specification files (`spec/`), simulation pin files
(`sim/toolchain.json`, `sim/pdk.json`), the placeholder layout pin file
(`layout/toolchain.json`), and harness checks (`sim/smoke.sh`, `sim/tests/`,
`.github/workflows/smoke.yml`) are left intact.

## Files

| Path | Purpose |
| --- | --- |
| `signoff/block-manifest.json` | Analog block manifest declaring `block: "gf180-nuclear-event-detector"`, `kind: "analog"`, and `evidence: {}`. |
| `signoff/signoff-report.json` | Committed initial JSON tier report emitted by `klt signoff --manifest`. |
| `signoff/README.md` | Grader revision, baseline verdict, harness-vs-design classification, item 10 hygiene mapping, and regeneration/freshness instructions. |
| `signoff/tests/test_signoff_baseline.py` | Unit tests verifying the baseline report, `--check` freshness match, stale-report drift detection, and non-crediting of harness checks. |

## Grader revision and recorded baseline run

The committed `signoff/signoff-report.json` was generated from a clean checkout
root with the installed fleet `klt` at the exact revision below:

- **Version**: `0.10.4.dev10+g057f6f37ade3`
- **Git commit**: `057f6f37ade3a54006514ee587d6784f6e797fa8`
- **Reinstall spec**: `klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@057f6f37ade3a54006514ee587d6784f6e797fa8`
- **Grading ruleset ID**: `sha256:f00a0f846d9ae8c86436ccf8558657d17b60bccd36fcfb673d68c979de260f30`
- **Bundled checklist doc**: `docs/design-evidence-tiers.md` (`source_doc_content_hash`: `sha256:ac9a88856243cac0ee170e57d6268f102060c1f4f3511cec71353d4ae3eb67c7`)

Command run from the repository root:

```bash
klt signoff --manifest signoff/block-manifest.json --format json -o signoff/signoff-report.json
```

(Running `klt signoff --manifest signoff/block-manifest.json --format json`
emits the identical JSON on stdout; `-o` writes the file atomically on exit `0`
or `3`.)

- **Exit status**: **`3`** (`tier: null` — valid report rendered with unmet T1
  items; exit `1` is a real error and exit `2` is a usage error).
- **Summary counts**: `t1_item_count: 11`, `t1_met_count: 0`,
  `unmet_reason_counts: {"no_evidence": 11}`.

### Current unmet items and reasons

| Tier | Item | Title | Status | Reason | Current repository state |
| --- | --- | --- | --- | --- | --- |
| T1 | 1 | Design sources | `unmet` | `no_evidence` | `design/` contains only `design/README.md`; no schematic or derived netlist exists. |
| T1 | 2 | Layout | `unmet` | `no_evidence` | `layout/` contains only `layout/README.md` and placeholder `layout/toolchain.json`; no GDS/OASIS stream exists. |
| T1 | 3 | DRC clean | `unmet` | `no_evidence` | No layout or `klt drc` report exists. |
| T1 | 4 | LVS clean | `unmet` | `no_evidence` | No schematic/layout pair or `klt lvs` report exists. |
| T1 | 5 | Full corner verification vs a ratified spec | `unmet` | `no_evidence` | `spec/target-spec.md` is ratified, but no design testbench or `klt sim` design-corner sweep exists. |
| T1 | 6 | Statistical claims carry Monte Carlo evidence | `unmet` | `no_evidence` | No design Monte Carlo (`klt sim` + `klt yield`) campaign exists; analog blocks cannot claim `not_applicable`. |
| T1 | 7 | Post-layout verification | `unmet` | `no_evidence` | No layout or `klt pex` report exists. |
| T1 | 8 | Characterization report | `unmet` | `no_evidence` | No per-spec-row characterization report or envelope exists. |
| T1 | 9 | Testbenches shipped | `unmet` | `no_evidence` | No design testbenches or `--attest 9` inventory/envelope exist; `sim/smoke*` are harness checks and `sim/probes/` are spec-decision inputs. |
| T1 | 10 | Repo hygiene | `unmet` | `no_evidence` | Existing docs and CI have open hygiene gaps (mapped below) and no accepted `--attest 10` inventory/envelope exists. |
| T1 | 11 | Power delivery (structural) | `unmet` | `no_evidence` | No layout, `klt erc` report, or `klt lvs` report exists. |
| T2 | — | T2 — signoff-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |
| T3 | — | T3 — silicon-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |
| T4 | — | T4 — production-validated | `unmet` | `tier_not_supported` | Out of scope for open-source T1 grading. |

## Classification of existing checks and repository artifacts

No real design source exists in this repository yet. Existing simulation and CI
assets are classified explicitly below so harness plumbing is never mistaken
for design verification:

| Path(s) | Classification | Real design source? | Scope and signoff effect |
| --- | --- | --- | --- |
| `sim/tests/` (`test_ci_pdk_check.py`, `test_ci_pin_check.py`, `test_corner_bundles.py`, `test_matrix_conformance.py`, `test_selftest_evaluation.py`, `test_single_evaluation.py`) | **Harness coverage** | No | PDK-free Python unit tests pinning harness corner bundles, matrix conformance, pin/PDK checks, and evaluation paths. Grants no T1 design credit. |
| `sim/smoke/` (`testbench/`, `records/`, `corners/`, `netlist-snapshots/`) | **Harness coverage** | No | Neutral 3.3 V `nfet_03v3` bench (`HARNESS CHECK, NOT A BLOCK CLAIM`). Proves PDK resolution, corner switching, and append-only recording only. |
| `sim/smoke-5v/` (`testbench/`, `records/`, `corners/`, `netlist-snapshots/`) | **Harness coverage** | No | Neutral 5 V `nfet_06v0` + `diode_nd2ps_06v0` + `npolyf_u` bench (`HARNESS CHECK, NOT A BLOCK CLAIM`). Proves 6 V-domain resolution and non-MOS corner switching only. |
| `sim/smoke.sh` | **Harness coverage** | No | One-command harness acceptance script (unit tests, sabotaged-corner selftests, recorded smoke runs for `sim/smoke` and `sim/smoke-5v`). |
| `.github/workflows/smoke.yml`, `sim/ci_pin_check.py`, `sim/ci_pdk_check.py` | **Harness coverage** | No | Smoke CI workflow verifying pins, `sim/tests`, PDK cache revision, `./sim/smoke.sh`, and clean tracked tree. |
| `sim/probes/` (`gm_cj.sh`, `headroom_vgs.sh`, `rint_series.sh`) | **Spec-decision inputs** | No | Single-operating-point `ngspice -b` probes backing quantitative arguments in `spec/decisions/0001`, `0002`, `0003`, `0004`, and `0006`. Neither design testbenches nor PVT grid runs. |
| `spec/target-spec.md`, `spec/decisions/0001`–`0011` | **Ratified specification** | No | Binding electrical targets and verification methods (ratified via issue #1 / PR #6 and updated by PR #50). Defines what future design evidence must pass. |
| `design/README.md`, `layout/README.md`, `layout/toolchain.json`, `measurements/README.md` | **Empty placeholders** | No | No schematics, netlists, GDS/OASIS streams, or layout/silicon measurements exist yet; `layout/toolchain.json` still has `<!-- FILL: ... -->` placeholders. |

A passing harness check alone leaves circuit (items 1, 5, 6, 8, 9), layout
(items 2, 3, 4, 7, 11), and design-corner verification (item 5) unmet.
`signoff/tests/test_signoff_baseline.py` verifies mechanically that citing
committed smoke records, smoke bench manifests, passing bare `generic`
envelopes, or command-backed `sim/tests` invocations still yields `tier: null`
and `t1_met_count: 0`.

### Unexpected failures and reproducers

No unexpected failures occurred during baseline verification on the clean
checkout:

- `python3 -m unittest discover -s sim/tests -v` — exit `0` (47/47 tests passed).
- `python3 -m sim.ci_pin_check` — exit `0`.
- `klt signoff --manifest signoff/block-manifest.json --format json` — exit `3` (expected: 0/11 T1 items met, all `no_evidence`).
- `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json --format json` — exit `0` (`status: "match"`).
- `python3 -m unittest discover -s signoff/tests -v` — exit `0` (6/6 tests passed).

Any future failing or missing check remains unmet and must be recorded here
with its exact command and observed failure output.

## Item 10 (Repo hygiene) checklist mapping and gaps

`docs/design-evidence-tiers.md` defines T1 item 10 (**Repo hygiene**) as:

> a README stating what the block is, its spec table, and how to reproduce every
> result; a license; CI that at minimum keeps the harness and evidence formats
> valid.

Additionally, `klt signoff --manifest` grants item 10 credit only when
`block-manifest.json` cites a passing artifact-anchored `generic` envelope
produced by `klt signoff --attest 10 --inventory <inventory>` over repo-owned
hygiene files (excluding resync-managed paths such as `.loom/`, `.claude/`,
`.gitignore`, and `CLAUDE.md`).

| Item 10 requirement | Existing repository documentation / check | Status | Gap to close before attesting item 10 |
| --- | --- | --- | --- |
| README states what the block is | `README.md` (electrical scope, laboratory detector description, general-purpose science instrument notice) | Covered | None for block description. Note: `README.md` currently also embeds a mutable `## Status` block (`Design stage: spec`), which churns as design stages advance and would invalidate a raw-byte content-hashed item-10 attestation unless separated or attested with `attest: "presence"`. |
| README carries the spec table | `README.md` (`Target specification (RATIFIED 2026-11-19)`, synced with `spec/target-spec.md`) | Covered | Keep synced with any future ratified decision record. |
| README states how to reproduce every result | `sim/README.md` documents `./sim/smoke.sh`; `signoff/README.md` documents `klt signoff`; **root `README.md` has no reproduction section** | **Gap** | Add reproduction instructions (or direct links and commands for harness smoke, tests, and signoff freshness checks) to root `README.md`. |
| License | `LICENSE` (Apache License 2.0, linked from `README.md`) | Covered | None. |
| CI keeps the harness valid | `.github/workflows/smoke.yml` (`sim.ci_pin_check`, `unittest discover -s sim/tests`, `sim.ci_pdk_check`, `./sim/smoke.sh`, clean tracked-tree check) | Covered (sim harness) | `package.json` scripts (`check:ci`, `check:all`, `test`, `lint`) are still no-op placeholders; `layout/toolchain.json` still has placeholder `<!-- FILL: ... -->` fields and no layout CI exists yet. |
| CI keeps evidence formats valid | None yet for signoff / evidence formats | **Gap** | Add a CI workflow running `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json`, an append-only evidence immutability check, and the automated text check required by `spec/decisions/0010-claims.md`. |
| Grader-accepted item 10 inventory and attestation | None committed | **Gap** | After closing the README and CI gaps above, author a repo-owned `t1-attestation-inventory` (`t1_item: 10`), mint a passing envelope via `klt signoff --attest 10`, pin its `content_hash` in `signoff/block-manifest.json`, and re-grade. |

Because root `README.md` still lacks reproduction instructions, CI does not yet
validate signoff/evidence formats, and no accepted item-10 inventory/attestation
exists, **item 10 is intentionally left unmet (`no_evidence`)** rather than
claiming partial hygiene credit.

## Regeneration and freshness verification

### Pinning the exact grader revision

Every command below (regeneration, freshness check, and the test suite) must
run the pinned grader at commit `057f6f37ade3a54006514ee587d6784f6e797fa8`
(`0.10.4.dev10+g057f6f37ade3`); a different `klt` on `PATH` can reject
`--require-grading-ruleset` or grade differently. Provision the exact commit in
a throwaway virtual environment without modifying host-wide tools, then put
that environment first on `PATH` for the rest of the shell session:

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
the same grading ruleset is running.

### Regenerating `signoff/signoff-report.json`

From the root of a clean checkout:

```bash
klt signoff --manifest signoff/block-manifest.json \
  --require-grading-ruleset sha256:f00a0f846d9ae8c86436ccf8558657d17b60bccd36fcfb673d68c979de260f30 \
  --format json -o signoff/signoff-report.json
```

Expected exit status: `3` while any T1 item is unmet (`tier: null`), `0` only
when all 11 T1 items are met.

### Checking report freshness

From the repository root:

```bash
klt signoff --manifest signoff/block-manifest.json \
  --check signoff/signoff-report.json --format json
```

Expected exit status: `0` with `"status": "match"`. A stale or tampered report
exits `3` with `"status": "drifted"`.

### Running the baseline and stale-report tests

From the repository root (requires the pinned `klt` first on `PATH`, per the
setup above):

```bash
python3 -m unittest discover -s signoff/tests -v
```

These tests stay under `signoff/tests/` rather than `sim/tests/` so the
existing `.github/workflows/smoke.yml` harness workflow (which does not install
`klayout-tools`) remains untouched and green.

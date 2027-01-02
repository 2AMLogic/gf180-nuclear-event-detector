# Roadmap

This repository designs and verifies a fast photocurrent comparator with a
pulse stretcher on the gf180mcu open PDK: a general-purpose laboratory
detector that flags photocurrent pulses from a reverse-biased diode, built by
AI agents on the open flow (xschem, ngspice, klayout-tools) as a canary for
that flow ([`README.md`](README.md), [`CLAUDE.md`](CLAUDE.md)). The deliverable
it is driving toward is **T1 (sim-validated)**: all 11 T1 items of the
klayout-tools design-evidence checklist graded `met` by `klt signoff`, with
every row of the ratified [`spec/target-spec.md`](spec/target-spec.md) backed
by a recorded result (tracked in #3). Verification is the product: a proposal
belongs here if it adds recorded evidence for a ratified row, moves a T1 item
to `met`, or reports tool friction upstream.

Status as of 2027-01-02, `main` @ `82ee1a735`. This file orders the work.
The [target table](spec/target-spec.md) and [decision records 0001–0011](spec/README.md)
are ratified. [STATUS.md](STATUS.md) summarizes the design stage.
`WORK_PLAN.md` is a generated snapshot of the tracker.

## Where it stands

**3 of 11 T1 items are met.** The [signoff report](signoff/signoff-report.json)
grades design sources (1), testbenches shipped (9) and repo hygiene (10)
`met`. Items 2–8 and 11 are `unmet` with reason `no_evidence`, so `tier` is
`null`. The [attestations](signoff/README.md#current-item-status) cover the
schematic and derived netlist, eight bench families and repository checks.
The electrical verdicts come from [individual runs](sim/README.md#experiments).

PR #158 sped up the timer comparator and added a power-up clamp. The
[current detector netlist](design/gf180_nuclear_event_detector.spice) has SHA-256
`967746787c28a80afc72fb0cf726430d450022a325b0bdc3131d0420b576af38`.
The default grid spans 5 MOS corners × 3 temperatures × 3 supplies.
Each pass below applies only to the cases measured on the indicated circuit.

| Spec row and bench | On the current detector | Earlier evidence and limits |
| --- | --- | --- |
| 1 · `tb_sense_bias` | The [sense-bias grid](sim/tb_sense_bias/records/20270102-161935-b1040b6.md) passed 45/45 points, with its [selftest](sim/tb_sense_bias/records/20270102-161935-b1040b6-selftest.md). | The junction area still needs its layout check. |
| 2 · `tb_threshold` | No threshold grid or statistical result. | The [deterministic pass](sim/tb_threshold/records/20261229-092817-21146d8.md) predates the timing-resistor trim. The [latest statistical record](sim/tb_threshold/records/20261229-225951-4c75186.md) reports `error` and withdraws the sample selection. |
| 3 · `tb_response` | No rerun yet. | The [pre-trim grid](sim/tb_response/records/20261230-035820-ec38a59/result.json) **failed**. [Worker provenance](sim/tb_response/records/20261230-043842-36e98b4-worker-provenance.json) covers only 66 of 722 units. |
| 4 · `tb_flag` | The [deterministic grid](sim/tb_flag/records/20270102-112049-3bc726f.md) and the separate [`tb_flag_reset` check](sim/tb_flag_reset/records/20270102-112413-3bc726f.md) each passed 45/45 points. | Joint samples and timing-resistor characterization remain outstanding. |
| 5 · `tb_bit` | [Built-in TEST](sim/tb_bit/records/20270102-114949-a5392ca.md) passed 360/360 normal and stressed cases. | TEST still needs row 2’s joint draws. |
| 6 · `tb_immunity` | [Power-up](sim/tb_immunity/records/20270102-113550-3bc726f.md) passed 180/180 points. | The [earlier supply-step and ripple grid](sim/tb_immunity/records/20261230-062222-d7255c4-worker-provenance.md) lacks per-unit worker provenance. |
| 7 and 8 · `tb_standby` | [Standby](sim/tb_standby/records/20270102-114438-3bc726f.md) passed 45/45 points at the sampled settings, with its [selftest](sim/tb_standby/records/20270102-114438-3bc726f-selftest.md). | Standby current between samples remains unverified. Row 8 also requires supply coverage across the other benches and `pplus_u` qualification. |
| 9 · Area | No [layout](layout/), so no [area measurement](measurements/). | Measure the DRC-clean GDS. |
| 10 · Claims | The [claims check](signoff/check.py) and human review apply to every change. | [Decision 0010](spec/decisions/0010-claims.md) covers tracked files, commit messages and PR text. |

## Now

- **Rerun rows 2 and 3 in that order.** No open issue tracks either rerun.
  Measure rising and falling trips with `tb_threshold` at both endpoints over
  the 45-point grid. Then run [`tb_response`](sim/tb_response/README.md)
  with the rising trip from the same setting, grid point and netlist.
  Retain worker provenance for every unit.

## Next

- **Full corner verification (T1 item 5).** Complete the remaining grids and
  negative controls. Append failures as measured. Follow the row’s fallback
  process or change the design and re-attest item 1 before remeasuring.
- **Monte Carlo evidence (item 6).** Use the deterministic margins to select
  [sampling conditions](spec/target-spec.md#statistical-verification).
  Run at least 300 samples per selected condition and endpoint for local
  mismatch at each fixed corner (row 2) and for the joint population
  (rows 2 and 4). Submit with `klt sim` and grade with `klt yield`.
- **Timing resistor (rows 4 and 8).** Bound the voltage coefficient and local
  spread of `R_int`. Qualify `pplus_u` at the realized well bias under
  [decision 0007](spec/decisions/0007-supply-domain.md) and include the
  leakage bound in the `tb_flag` width check.
- **Characterization report (item 8).** Report results and limits by spec row.

## Later

- **Layout (items 2, 3, 4 and 11).** Pin [the layout toolchain](layout/toolchain.json)
  and add layout CI, DRC, LVS and structural power checks. Check row 1’s
  junction area by LVS.
- **Post-layout verification (item 7) and area (row 9).** Verify the extracted
  circuit. Record [core area](spec/decisions/0009-area.md) under
  `measurements/` and update `STATUS.md` once measured.
- **T1 award.** Keep #3 open as the tracker and request the award there once
  all required evidence is in place.

## Blocked and waiting

- **#108** (`loom:blocked`) covers the 45-point supply-step and ripple grid
  with worker reports on the current detector (row 6).
- **#120** (`loom:operator`) awaits a decision on how to obtain row 2’s joint
  sample list for [statistical TEST](spec/decisions/0005-built-in-test.md#verification).
  #110 closed without producing those draws.
- **#146** (`loom:blocked`) needs the shared release packer and a top-level
  layout that passes DRC and LVS before publishing a tagged release with
  layout renders and signoff files.

## Not planned

- **A radiation-hardened or military part.** This is an unhardened
  general-purpose laboratory circuit, verified in simulation only; no
  radiation test is planned, no hardness or dose-rate figure is claimed, and
  no military specification is designed to or cited
  ([`README.md`](README.md), [`CLAUDE.md`](CLAUDE.md),
  [`spec/decisions/0010-claims.md`](spec/decisions/0010-claims.md)).
- **Non-electrical claims.** The spec stays in electrical terms; the `claims`
  check in `signoff/check.py` enforces it on files, commit messages and PRs.
- **Relaxing the ratified spec to make a result pass.** A changed value goes
  through a new decision record ([`spec/README.md`](spec/README.md)).
- **A copy of the part in the post that prompted the idea.** This is an
  original design of the same kind of part ([`README.md`](README.md)).
- **T2, T3 and T4 grading.** The committed report marks them out of scope for
  open-source T1 grading ([`signoff/README.md`](signoff/README.md)).

## Open direction questions

1. **Answered — bench order.** Power-up in `tb_immunity` landed first
   (PR #78), followed by `tb_flag` (PR #97), `tb_bit` (PR #113) and
   `tb_response` (PR #126). Supply steps and ripple followed in PR #129.
2. **Answered — design iteration.** The input stage (PR #98) and comparator
   (PR #104) changed while benches were still landing. The failed response
   run used those changes and the original timing resistors.
3. **Open.** Does layout start only after every schematic-level row passes
   over the full grid, or may it proceed in parallel once the design benches
   exist?
4. **Answered — design stage.** The attested schematic and recorded
   simulations establish `schematic-sim` in [STATUS.md](STATUS.md) while
   verification is still in progress.
5. **Open.** Is anything planned beyond T1? [README.md](README.md) describes
   silicon characterization after tape-out. No tape-out is scheduled here,
   and the signoff report puts T2–T4 out of scope.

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

Status as of 2026-12-21, `main` @ `f58a9d4`. This file orders the work. It is
not evidence and not the spec: the targets live in
[`spec/target-spec.md`](spec/target-spec.md) and
[`spec/decisions/`](spec/decisions/), the graded state in
[`signoff/signoff-report.json`](signoff/signoff-report.json) and
[`signoff/README.md`](signoff/README.md), the design-stage summary in
[`STATUS.md`](STATUS.md), and recorded results under `sim/*/records/`.
`WORK_PLAN.md` is a generated tracker snapshot, not direction.

## Where it stands

Done and evidenced on `main`:

- **Spec ratified.** The target table and decision records 0001–0011 are all
  `RATIFIED` ([`spec/README.md`](spec/README.md); #1, PR #6, PR #50).
- **Verification harness.** `sim/harness/` resolves the pinned PDK and sweeps
  the default grid (5 MOS corners × 3 temperatures × 3 supplies, 45 points);
  its smoke benches are harness checks, not block claims
  ([`sim/README.md`](sim/README.md), #2).
- **T1 item 1 (Design sources) `met`.** The detector schematic and its
  derived SPICE subcircuit are committed and attested
  ([`design/README.md`](design/README.md), #57, PR #62).
- **T1 item 10 (Repo hygiene) `met`** (#55).
- **Row 2 deterministic grid measured: fail**
  ([record `20261229-004958-243a650`](sim/tb_threshold/records/20261229-004958-243a650.md),
  #89). All 90 setting/point rows trip within accuracy; the `M_global`
  allocation and the hysteresis bound are missed (design follow-up #94). The
  fixed-corner mismatch and joint-population runs remain open.

Not done:

- **2 of 11 T1 items are met; `tier` is `null`.** Items 2–9 and 11 are
  `unmet` / `no_evidence` ([`signoff/README.md`](signoff/README.md),
  *Current item status*).
- **No ratified row is verified.** The first capture is expected to iterate
  ([`design/README.md`](design/README.md), *Status of this capture*), and it
  already lists known gaps: a 20 ns pulse at 1.5 × the setting did not assert
  `FLAG` in the initial capture; startup can leave the latch asserted at the
  1 mA setting; the `pplus_u` well-bias qualification record 0007 requires is
  not done; the MIM capacitors take about 0.02 mm² of the record 0009 area
  budget before layout; `TEST` has no internal pull-down.
- **No layout.** `layout/` holds a placeholder README and an unfilled
  [`layout/toolchain.json`](layout/toolchain.json); `measurements/` is empty.
- **`STATUS.md` lags the tree.** It still reads `Design stage: spec` and says
  no schematic exists, while a schematic is on `main` (see the open questions).

## Now

- **#58: first two design benches.** `tb_sense_bias` (row 1) and `tb_standby`
  (rows 7 and 8) over the full 45-point grid, with selftest negative controls
  and append-only records. PR #66 carries the benches and their code review
  findings are resolved; it is parked on the item under *Blocked and waiting*.
  Measured electrical failures are recorded as failures, not hidden.
- **#56** is the parent of that work and closes with #58.

## Next

No issue is filed yet for anything below; each is named by the ratified spec
or by a signoff item, and the order among them is undecided (see the open
questions).

- **The remaining ratified benches**, each over the full default grid with its
  negative control: `tb_response` (row 3), `tb_flag`
  (row 4), `tb_bit` (row 5), `tb_immunity` (row 6)
  ([`spec/target-spec.md`](spec/target-spec.md), verification column). These
  feed T1 items 5 (full corner verification) and 9 (testbenches shipped).
- **Design iteration against those records.** A miss found by a bench is
  recorded and handled through its row's fallback path or a design change,
  never by editing the spec ([`design/README.md`](design/README.md),
  [`CLAUDE.md`](CLAUDE.md)). Each design change re-attests item 1
  ([`signoff/README.md`](signoff/README.md)).
- **Monte Carlo evidence** for rows 2 and 4 (at least 300 samples per the
  spec's verification column), expressed as `klt sim` requests: T1 item 6.
- **`pplus_u` qualification** at the realized well bias before relying on the
  record 0007 exception (row 8), with its leakage bound folded into the
  `tb_flag` width check.
- **Characterization report** per spec row: T1 item 8.

## Later

- **Layout** through klayout-tools, pinning `layout/toolchain.json` when the
  layout harness first comes up, then DRC, LVS and structural power checks:
  T1 items 2, 3, 4 and 11. Layout CI lands with the layout
  ([`signoff/README.md`](signoff/README.md), item 10 mapping).
- **Post-layout area** measured on the DRC-clean GDS, recorded under
  `measurements/` and graded against row 9
  ([`spec/decisions/0009-area.md`](spec/decisions/0009-area.md)); `STATUS.md`
  reports it once measured.
- **Post-layout verification**: T1 item 7.
- **The T1 tier award**, requested on #3 once real design, layout, simulation
  and statistical evidence exist.

## Blocked and waiting

- **PR #66 (and so #58, #56)** waits on a batch-enabled submit host. The two
  corrected 45-point grid records and their two selftest companions have to
  be run and appended, superseding the earlier records; sessions so far
  lacked the submit profile. The hold names the decision a human owes: where
  the grids run (PR #66, Champion comment of 2026-12-16). Remove
  `loom:blocked` on the PR once such a host is available.
- **#3** stays `loom:blocked` by design until the tier award itself is
  requested on it.
- **Layout-stage items** (T1 items 2, 3, 4, 7, 11 and row 9) wait on a layout
  existing; row 1's junction-area check by LVS is a layout-stage check (#58).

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

1. After #58, in what order should the remaining benches
   (`tb_response`, `tb_flag`, `tb_bit`, `tb_immunity`) be built? The repository
   says only that "the rest follow".
2. The initial capture already failed to assert `FLAG` on a 20 ns pulse.
   Should design iteration on the response path come before the remaining
   benches are built, or should all benches record the first capture as it is
   and iteration follow the records?
3. Does layout start only after every schematic-level row passes over the
   full grid, or may it proceed in parallel once the design benches exist?
4. When does `STATUS.md` move from `Design stage: spec` to `schematic-sim`:
   when the first design-bench records merge, or only when every row has a
   recorded result? And should its prose be corrected now that a schematic is
   on `main`?
5. Is anything planned beyond T1? `README.md` describes `measurements/` as
   holding silicon characterization "after tape-out", but no tape-out is
   stated as planned and the signoff report puts T2–T4 out of scope.

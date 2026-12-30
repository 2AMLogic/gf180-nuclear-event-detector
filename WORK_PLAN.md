# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-30T05:11:32Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#107**: Build the response-time bench and measure pulse capture over the 45 corners

## Important

`loom:important`; taken before unlabelled work.

- **#108**: Add the supply-step and supply-ripple cases to the immunity bench
- **#109**: Build the built-in-test bench: TEST must raise the flag at every corner *(held)*
- **#114**: Reduce the timer comparator delay that fails the 10 pF flag-width residual

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#114**: Reduce the timer comparator delay that fails the 10 pF flag-width residual

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#107**: Build the response-time bench and measure pulse capture over the 45 corners
- **#108**: Add the supply-step and supply-ripple cases to the immunity bench
- **#118**: Flag latch can be left at its balance point at timer reset (10 nF, row 4)

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#126**: test(sim): measure pulse capture over the 45 corners (row 3 fails) (#107) — closes #107

## Proposed

Issues carrying `loom:curated`.

- **#100**: FLAG asserts during power-up: the latch sets with no trip (row 6 power-up case fails) *(curated)* *(held)*
- **#107**: Build the response-time bench and measure pulse capture over the 45 corners *(curated)*
- **#108**: Add the supply-step and supply-ripple cases to the immunity bench *(curated)*
- **#109**: Build the built-in-test bench: TEST must raise the flag at every corner *(curated)* *(held)*
- **#114**: Reduce the timer comparator delay that fails the 10 pF flag-width residual *(curated)*
- **#118**: Flag latch can be left at its balance point at timer reset (10 nF, row 4) *(curated)*
- **#120**: Grade built-in TEST on each row 2 joint statistical draw *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#80**: Remove unused sim harness extension hooks (register_corner, register_corner_set, load extra_keys) *(hermit)*
- **#85**: Retire the 3.3 V harness smoke bench (sim/smoke), keeping its records *(hermit)* *(held)*
- **#99**: Remove the unreachable exit-2 handler from bench generation *(hermit)*
- **#112**: Compare frozen simulation inputs directly on readback *(hermit)*
- **#116**: Derive PVT sensitivity slice labels from the fields used to group them *(hermit)*
- **#121**: Remove the stale timing-resistor probe (sim/tb_flag/rint_probe.py), keeping its record *(hermit)*
- **#122**: Reuse the preflight PVT matrix in recorded simulation reports *(hermit)*
- **#124**: Remove three unused names from the row 2 statistical grader (tb_threshold/mc.py) *(hermit)*
- **#125**: Share the row 2 netlist file digest between deterministic and statistical grading *(hermit)*
- **#127**: Drop unused raw report and transcript fields from FleetRun *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 3 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 2 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 1 |
| Curated | 7 |
| Architect / Hermit proposals | 10 |
| Active epics | 0 |
<!-- guide:plan-body:end -->

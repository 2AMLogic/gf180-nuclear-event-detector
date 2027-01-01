# gf180-nuclear-event-detector

A Nuclear event detector on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

The proposed laboratory circuit detects photocurrent pulses from a reverse-biased diode and signals downstream equipment. Its intended uses include pulsed-source experiments, beam diagnostics and detector readout.

**Where the idea came from.** It is the most-discussed part the idea list turned up, and the circuit itself is a fast current comparator with a pulse stretcher: a good test of the open analog flow. The prompt was a post on r/nicechips, a forum where engineers share parts they admire: [a nuclear event detector](https://www.reddit.com/r/nicechips/comments/1xuv0ca/nuclear_event_detector/). This repo is an original design of the same kind of part, not a copy of the one in the post.

## Status

The design-stage summary — the measured area and the design stage — lives in
[`STATUS.md`](STATUS.md). It changes as work lands, so it is kept out of this
file; see [`signoff/README.md`](signoff/README.md) for why that matters.

Not being built here: a radiation-hardened or military part. This is a general-purpose laboratory detector circuit. This is an unhardened detector circuit, verified in simulation only; no radiation test is planned and no hardness or dose-rate figure is claimed.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents. Design work follows ratified targets and an
append-only evidence trail. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using gf180mcu, not just this repo.

## Target specification (RATIFIED 2026-11-19, see issue #1)

[`spec/target-spec.md`](spec/target-spec.md) defines the ratified targets and
their verification methods. Each row has a record in
[`spec/decisions/`](spec/decisions/).

| Parameter | Target | Fallback | Stretch |
|---|---|---|---|
| Sensing element | One reverse-biased Nwell/P-substrate junction of the 6.0 V diode family, junction area ≥ 1,000 µm². Cathode at `SENSE`, fed through the high-side current-mirror input from VDD. Anode at ground. | None — the N+/P-substrate alternative has about 4.5 × the junction capacitance, which makes rows 3 and 6 harder, and relieves no failure this row's verification can detect (record 0001) | Junction area ≥ 10,000 µm² if it passes row 3’s pulse test at that area |
| Detection threshold | 10 µA – 1 mA photocurrent, set by one external resistor; accuracy ± 25 % of the programmed threshold over the default grid; hysteresis ≥ 30 % of the programmed threshold | 50 µA – 250 µA program range, accuracy ± 35 %, hysteresis ≥ 15 % | Accuracy ± 15 % |
| Response time | ≤ 200 ns from the rising crossing of the realized trip to flag assertion for qualifying pulses (peak ≥ 1.25 × the realized rising trip, row 1 pulse shape) | ≤ 500 ns for captured pulses only, via a new decision record. A capture failure requires design iteration or a separate pulse-envelope decision | ≤ 50 ns |
| Flag output | Active-low, open-drain with `V_OL ≤ 1.0 V` into 10 kΩ to VDD and a 10 pF total flag load over the default grid. One external capacitor programs a nominal width of 10 µs – 10 ms. The nominal is `C_total × 1.0 V / 1 µA`, with `C_total` including parasitics at the timing pin. Guaranteed logic-low width at `V_IL = 0.3 × VDD` is within ± 30 % of the fixed nominal. Released `FLAG` reaches `V_IH = 0.7 × VDD`. | 100 µs – 1 ms width range, which relieves only the endpoint-dependent errors (parasitic share of `C_total`, fixed delays); a miss in the `R_int` term is recorded and needs its own decision record, not this range | Width accuracy ± 15 % |
| Built-in test | A TEST input injects an internal current with a nominal value of at least 2.1 × the programmed threshold at row 2's target accuracy, 2.6 × under its fallback accuracy — both clearing the formula floor 1.25 (1 + a)/(1 − s) × (2.08 × at target, 2.60 × under the fallback; a: row 2's graded accuracy; s: the injection branch's own spread, budgeted at the same tolerance), which holds row 3's 1.25 × overdrive against the realized trip at the least favorable corner — and must raise the flag within the response-time bound, holding the stretched width within ± 30 % | Externally draw a calibrated test current from the exposed `SENSE` node instead of using an internal path | TEST injection ratio field-selectable between two values (the required floor and a higher margin ratio) |
| Immunity | None of the following raises the flag: supply steps of ± 0.5 V with edge rates ≤ 10 V/µs; power-up ramp to the grid point's own supply in 1 – 100 ms; ± 0.25 V sinusoid superimposed on VDD, 1 kHz – 10 MHz — the step and noise cases run in both directions at every grid point, the instantaneous rail held inside the 4.25 – 5.75 V stimulus envelope (the operating band widened by the coupled-noise amplitude; ceiling below the 6.0 V device rating), the nominal amplitude clamped at the envelope edge where it would leave it | Step edge-rate bound relaxed to ≤ 1 V/µs, and/or the coupled-noise case bounded to f · V_pk ≤ 2.1 V·MHz at the primary 113 fF (scaled by 113 fF / C_j for a larger junction), each via a new decision record | Survives ± 0.75 V supply steps without a false flag (same stimulus envelope) |
| Standby current | Total inactive VDD current, including sensing-junction dark leakage, ≤ 500 µA + (`I_set` − `I_set,min`) at every setting in the active threshold range over the full default grid | ≤ 1 mA + the same setting-referred rise, via a new decision record | ≤ 100 µA + the same setting-referred rise |
| Supply voltage | 5 V nominal, 4.5 V – 5.5 V operating | None — the device domain is fixed by the sensing-element record | Functional 4.0 V – 5.5 V |
| Area | ≤ 0.10 mm² core (silicon area inside the core ring, excluding the pad ring and all external components) | ≤ 0.20 mm² core, via a new decision record | ≤ 0.05 mm² core |
| Claims | Electrical terms only; no ionizing-exposure figure anywhere in this repository; designed to and citing no military specification; operator ruling 2026-11-19: general-purpose science instrument, repository public | — | — |

## Reproducing results

Every committed result in this repository reproduces from a clean checkout.
Run each command from the repository root.

- **Harness unit tests** (no simulator or PDK needed):
  `python3 -m unittest discover -s sim/tests -v`
- **Harness acceptance** — the 5 V smoke bench's negative control and
  recorded run (requires ngspice and the pinned PDK, see [`sim/README.md`](sim/README.md)).
  `./sim/smoke.sh`
- **Signoff tests** (needs the pinned grader, below):
  `python3 -m unittest discover -s signoff/tests -v`
- **Signoff report freshness** (needs the pinned grader):
  `klt signoff --manifest signoff/block-manifest.json --check signoff/signoff-report.json`
  — exit `0` with `"status": "match"` while the committed report still
  reproduces; exit `3` once it has drifted.
- **Append-only records and the DR-0010 claims check** (no tools beyond Git and
  Python): `python3 signoff/check.py records` and
  `python3 signoff/check.py claims`, or `npm run lint` for both.

The signoff commands need `klt` at the exact revision the committed report
was graded with. Install that revision in a throwaway environment first, as
described in [`signoff/README.md`](signoff/README.md) under *Pinning the exact
grader revision*, and put it first on `PATH`.

CI runs every check above on each pull request and each push to `main`:
`.github/workflows/smoke.yml` for the harness, `.github/workflows/signoff.yml`
for the signoff report, the item 10 attestation, the append-only records and
the claims check. Locally, `npm run lint` runs the two checks, `npm test` the
unit tests, and `npm run check:ci` both plus the two signoff freshness checks.

## Repo layout

```
design/        schematics (xschem)
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  recorded measurements — pre-silicon artifacts (e.g. post-layout area) now; silicon characterization after tape-out
STATUS.md      design-stage summary (mutable; kept out of README.md)
signoff/       T1 evidence manifest, item 10 attestation, graded report, and the checks that keep them fresh
sim/           analog testbenches + PVT corner results
spec/          target specification + decision records
WORK_LOG.md    record of merged PRs and closed issues (maintained by Guide)
WORK_PLAN.md   backlog snapshot from label state (maintained by Guide)
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).

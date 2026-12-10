# 0005 — Built-in test

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** how the part tests its own detect path, and what passing means.
- **Grades:** target-spec.md row 5 (Built-in test).

## Context

The detect path — sensing junction node, comparison against the programmed threshold, decision logic, flag stretcher — sits idle until an event. A system that cares about this part needs to prove the path works on demand, without a source of real photocurrent on the board.

## Options considered

1. **TEST input forcing an internal current into the detect path** — one pin, exercised entirely inside the part.
2. **External forced current on the sensing node** — the board draws a calibrated current from a pin connected to `SENSE` ([0001](0001-sensing-element.md)).
3. **Digital-only self-test** (exercise logic, bypass the analog path) — cheap, but never exercises the junction node or the comparison.

## Choice

Option 1, confirmed from the DRAFT table, now with a measurable pass criterion: **a TEST input injects an internal current with a nominal value of at least 2.1 × the programmed threshold (row 2) at row 2's target accuracy, 2.6 × under its fallback accuracy — both clearing the formula floor 1.25 (1 + a)/(1 − s) ×; driving TEST active must raise the flag within the response row's budget (row 3) and hold the stretched width within ± 30 % (row 4).**

- The floor is a formula, not a literal, so it survives row 2's fallback accuracy: the delivered test current must exceed the worst realized trip point at whatever setting is graded, with row 3's 1.25 × overdrive held against the realized trip, i.e. (1 − s) · k ≥ 1.25 (1 + a), or **k ≥ 1.25 (1 + a)/(1 − s)** — where a is row 2's accuracy at that setting (target ± 25 %, fallback ± 35 %) and s the injection branch's own corner spread, budgeted at the same tolerance (it is built from the same 6.0 V device families and graded on the same grid). The injection scales with the programmed threshold — it is derived from the same reference branch that programs the comparison — so one multiplier covers row 2's whole 10 µA – 1 mA range; a fixed injection sized only for the minimum setting would provably fail to trip the comparison at every higher setting. At the target accuracy the formula gives k ≥ 2.083 (fallback: k ≥ 2.596), so the required 2.1 × / 2.6 × clear it. **The ratios clear the floor by little, and `s = a` is a budget, not a measurement (review finding, engineering).** 2.6 × clears the 2.596 × fallback floor by about 0.15 % and 2.1 × clears the 2.083 × target floor by about 0.8 %, both on `s = a`. No evidence in this record shows the injection branch's realized spread is within `a`. The shared reference term cancels between the injection and the threshold, which leaves mirror-ratio and local spread as the expected contributors, but that is an expectation. So `tb_bit` records the realized injection spread `s` at every grid point (the delivered current's ratio to `I_set`, as below) and recomputes the floor `1.25 (1 + a)/(1 − s)` from the measured `a` and `s`. If the realized `s` exceeds `a`, or the recomputed floor exceeds the ratio, the row fails verification and the ratio is lifted by a new decision record; the ratio is never read as cleared on the budget alone.

The bare trip-clearing condition (k > (1 + a)/(1 − s) = 1.667 at target, 2.077 under the fallback) is necessary but not sufficient: a delivered current only ~1 % above the trip gives a comparator ~1 % overdrive, and latency scales roughly with `C·ΔV/I_over` (the time to slew a node of capacitance `C` through `ΔV` on the overdrive current `I_over`), i.e. as 1/overdrive, so the 200 ns bound would be graded at an overdrive more than an order of magnitude below the 25 % that row 3's bound is stated for. The floor is therefore set to hold row 3's overdrive at the least favorable corner, and a floor below the accuracy bound (e.g. 1.2 ×) would be arithmetically false at exactly the corner this test exists to cover.
- **Stretch:** the TEST injection ratio is field-selectable between two values — the required floor ratio and a higher margin ratio — so the detect path can be exercised with margin above the floor, not only at it (row 5's stretch cell); a chosen engineering enhancement, graded by the same `tb_bit` runs at both selectable ratios.
- **Least favorable delivered ratio.** Against the *realized* trip the delivered ratio is k·(1 − s)/(1 + a): at the target accuracy 2.1 × 0.75 / 1.25 = 1.26, and under the fallback accuracy 2.6 × 0.65 / 1.35 ≈ 1.25. Both meet row 3's 1.25 × overdrive, so row 3's response bound carries over to TEST without a separate low-overdrive bound (that carry-over holds the fallback case by only about 0.15 %, with `a` and `s` both at exactly their budgeted values, so any adverse revision to the injection-spread budget `s` removes the justification and then requires this row to carry its own low-overdrive delay bound); TEST is a held level, which only makes the time-above-trip argument easier. This row's own delay bound (the same 200 ns number, from the TEST transition) and width bound are graded at that least favorable ratio, not only at the nominal one. Changing either number would be a separate decision record.
- Measure delay from the active TEST transition at 50 % of its applied swing to the falling flag crossing in [0004](0004-flag-output.md). Both the row 3 delay bound and the row 4 width bound must pass.
- TEST must be inert when inactive: an inactive TEST pin behaves like any other input under the immunity row's stimuli.

## Fallback

Option 2 exposes `SENSE` on a pin so the board can draw a calibrated pulse from `SENSE` to ground. Use the qualifying pulse and crossing-to-flag measurement in [0003](0003-speed.md) and the width bound in [0004](0004-flag-output.md). Chosen only if the internal injection cannot be made inert enough under the immunity grid. Activating the fallback is a new decision record and includes the effects of the added pad.

## Evidence (public primary sources, accessed 2026-11-19)

- The injected current is defined against row 2's *programmed* threshold, scaled from the same reference branch that programs the comparison — see record [0002](0002-threshold.md); both branches are graded by the same grid.
- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`: the 6.0 V MOS families (`.lib` includes `nfet_06v0_t` / `pfet_06v0_t` / `nfet_06v0_nvt_t`, `sm141064.ngspice` lines 130–132 as accessed) for the injection branch; no new device family is introduced by this record.

## Verification

`tb_bit` (target-spec row 5) asserts TEST at both endpoints of row 2's then-current programming range at every grid point. Record the delivered injection current and its ratio to `I_set`, and verify that the delivered current exceeds the measured rising trip and respects the injection-spread budget around the chosen nominal ratio. Measure delay and width using row 4's output fixture. Also run the least favorable delivered ratio directly: for each programming endpoint and grid point, set the injection to its low spread extreme (nominal × (1 − s)) against the highest realized rising trip at that setting (the `tb_threshold` trip at its upper accuracy bound, 1 + a), and record delivered current, the delivered/trip ratio (1.26 at target, ≈ 1.25 under the fallback), TEST-to-flag delay and width; delay and width are graded there against the bounds above. Use row 2’s joint statistical population at its selected conditions for each programming endpoint, with the model and seed controls in [Statistical verification](../target-spec.md#statistical-verification). Apply the TEST bounds to every draw. When pursuing the stretch, test both selectable ratios. Verify TEST's inactive state under the immunity stimuli in `tb_immunity`.

## Consequences

- The part's tested-ness is a ratified, measurable claim: "the detect path raises the flag on demand" — not an assumption carried between stages.
- The TEST pin joins the pin budget that the Area row's pad-ring exclusion ([0009](0009-area.md)) and the immunity row's coupled-noise grid ([0006](0006-immunity.md)) both account for.

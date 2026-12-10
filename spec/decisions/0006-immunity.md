# 0006 — Immunity

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the supply-domain disturbances that must not raise the flag, and their bounds.
- **Grades:** target-spec.md row 6 (Immunity).

## Context

A part whose entire purpose is asserting one line under one stimulus must be graded just as hard on *not* asserting it under legitimate supply-domain disturbances — otherwise every supply transient on the board is a false alarm. The DRAFT table's "False triggers" row stated the supply-step case; this record turns the immunity requirement into individually bounded, individually testable cases.

## Options considered

1. **Per-case bounded immunity** — a named list of stimulus cases, each with an amplitude/edge/frequency bound and its own transient check.
2. **A blanket "no false flag" statement** — simple to write, impossible to verify: any missed case is an argument, not a result.
3. **Blanket statement plus the bounded list as examples** — the blanket remains unverifiable, so nothing is gained over option 1.

## Choice

Option 1. None of the following raises the flag, at any point of the default grid:

- **Supply steps** of ± 0.5 V (the DRAFT row's ± 10 % at the 5.0 V nominal), stated as an absolute step, with edge rates ≤ 10 V/µs — confirmed from the DRAFT row ("supply steps up to 10 % within the supply range"), now with an edge-rate bound. The step is absolute, not a percentage of the grid point: at the 5.5 V point a + 10 % step would reach 6.05 V — outside the supply row's band and above the 6.0 V device rating the supply record leans on — so the case would be undefined at the top of its own grid. A ± 0.5 V step at the 5.5 V point is not inside the band either (it reaches 6.0 V, exactly the cited device rating); what bounds it is the stimulus envelope below, which states the rail explicitly rather than leaving a testbench author to invent one.
- **Power-up**. Ramp VDD from 0 V to the grid point's supply (4.5 / 5.0 / 5.5 V) in 1 ms – 100 ms. The open-drain pull-down must stay off through the ramp and during the post-ramp observation. Once VDD enters the operating band, the flag pin must also stay deasserted under the row 4 fixture.
- **Coupled noise**: ± 0.25 V sinusoid superimposed on VDD, 1 kHz – 10 MHz, must not raise the flag — the amplitude puts the 5.5 V point's positive peak at 5.75 V and the 4.5 V point's trough at 4.25 V, exactly the stimulus envelope's edges, so the case is graded without clamping at every grid point; the frequency span covers board-level coupling from regulation ripple up through the detect path's own regime.

**Stimulus envelope:** the step and coupled-noise cases run in both directions at every grid point, with the instantaneous rail held inside **4.25 V – 5.75 V** — the operating band widened by the coupled-noise amplitude, whose ceiling stays below the 6.0 V device rating the supply record leans on. A stimulus whose nominal amplitude would leave the envelope is clamped at the envelope edge and graded at the clamped amplitude: the + 0.5 V step clamps to 5.75 V at the 5.5 V point and the − 0.5 V step to 4.25 V at the 4.5 V point, while the sinusoid fits the envelope everywhere and is never distorted. This keeps every case bidirectional — in particular the up-step is graded at the top of the supply range and the ± 0.75 V stretch below at both directions of the 5.0 V point — where clamping to the operating band itself would void one step direction at each band extreme and leave the up-step ungraded exactly where a false flag is likeliest.

The ± 0.25 V and 10 V/µs figures are chosen engineering bounds, not derived values: no supply-referred-to-photocurrent mapping is asserted here, because the detect path's rejection of supply-referred disturbance is a design property to be *measured*, and `tb_immunity` grades these bounds directly. They are sized to be plausible against the hysteresis and bandwidth budgets established by the threshold row ([0002](0002-threshold.md)) and the response row ([0003](0003-speed.md)); if those rows change, this row re-grades against them. **Stretch:** surviving ± 0.75 V supply steps without a false flag (same stimulus envelope) — a chosen bound in the same class as the figures above, graded directly by `tb_immunity` when pursued. It is stated in absolute volts for the same reason the target step is: + 15 % of the 5.5 V grid point (6.325 V) would leave the envelope and the 6.0 V device rating.

## Fallback

Relax the step edge-rate bound to ≤ 1 V/µs via a new decision record if the grid shows false flags at the faster edge rates — recorded with the measured edge-rate ceiling, never silently.

Relax the **coupled-noise case** via a new decision record if the grid shows a false flag at the minimum setting: bound the sinusoid so that `f · V_pk ≤ 2.1 V·MHz` at the primary 113 fF (for example ± 0.25 V up to 8.4 MHz, or ± 0.21 V up to 10 MHz), recorded with the measured amplitude and frequency ceiling, never silently. The cap is the displacement-current condition `2 · C_j · 2π · f · V_pk ≤ 3 µA` (the 30 % hysteresis band at 10 µA): `3 µA / (2 · 113 fF · 2π) = 2.11 V·MHz`. It scales as `113 fF / C_j` for a larger junction, for example about 0.47 V·MHz at about 508 fF (`sim/probes/gm_cj.sh`). The new record may adopt the measured ceiling only if it is at or above that cap; a ceiling below the cap is not a fallback outcome and goes back to design iteration.

**Coupled-noise disposition (gap stated).** At the 10 µA minimum setting the 10 MHz, ± 0.25 V case is the binding false-flag case, not the supply step: the displacement-current estimate is 1.8 µA peak (3.6 µA peak-to-peak) at the primary 113 fF, against a 3 µA hysteresis band (30 % of 10 µA) and a 7.5 µA lowest realized rising trip. From the released state the 1.8 µA peak sits well below that trip; against the hysteresis band the 3.6 µA peak-to-peak exceeds it, so if the sense node follows the rail the margin of the comparator's own hysteresis does not cover the case on this estimate. The step edge-rate fallback does not address the noise case, so the second fallback above (the `f · V_pk` cap) is its ratified degradation path. **Why the target is still ratified (review finding, engineering).** The 3.6 µA peak-to-peak figure assumes the sense node follows the rail, which is the case only for a high-impedance input. Record [0003](0003-speed.md) already requires an input stage with an effective input conductance of about 154 µS or more to meet the response bound at the 10 µA setting. At 10 MHz the 113 fF junction presents about 141 kΩ (1 / (2π · 10 MHz · 113 fF)), against about 6.5 kΩ (1 / 154 µS) at that input, so the input holds `SENSE` roughly 20 × stiffer than the rail and the displacement current mostly returns through the input rather than moving the node past the hysteresis band. The target therefore rests on the achievable case, a row 3 input stage; if the realized input is less conductive than row 3 requires, the estimate above applies and the `f · V_pk` cap is the degradation path. This is a reasoned expectation, not a measurement; `tb_immunity` grades it.

This record still claims no coverage: `tb_immunity` grades the ± 0.25 V, 1 kHz – 10 MHz sweep directly at the minimum setting, and a false flag there is recorded with its measured frequency and amplitude ceiling. The response is a new decision record under the second fallback, bounding the noise frequency or amplitude at the measured ceiling (not below the `f · V_pk` cap), never a silent relaxation; until that happens the bound above stands and is verified, not assumed.

## Evidence (public primary sources, accessed 2026-11-19)

- In-repo: `sim/harness/corners.py` — the default grid's ± 10 % supply axis (`DEFAULT_SUPPLY_TOLERANCE = 0.10`, i.e. the 4.5 – 5.5 V band) is the band these stimulus amplitudes are defined inside, so the immunity runs ride the existing grid machinery.
- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`: the device domain is unchanged by this record (6.0 V MOS families, `.lib` includes `nfet_06v0_t` / `pfet_06v0_t` / `nfet_06v0_nvt_t`, `sm141064.ngspice` lines 130–132 as accessed); the immunity cases stress the *design*, not new devices.

## Verification

`tb_immunity` (target-spec row 6) uses the pull-up and load in [0004](0004-flag-output.md). It runs every case at the **minimum and the maximum programmed threshold setting of row 2's active range**: 10 µA and 1 mA for the target, or 50 µA and 250 µA if [0002](0002-threshold.md)'s fallback is activated (the endpoints are never an unsupported setting, and the 50 µA endpoint is never omitted under the fallback). The minimum setting is the consequential case, where a supply-coupled current through the junction capacitance is the largest fraction of the trip (the figures below are for the 10 µA target minimum). The sense node biases at `VDD − V_drop`, so ripple on VDD can drive a displacement current `C_j · dV/dt` through the junction (about 1.8 µA for the 10 MHz ± 0.25 V case at the primary 113 fF, against a 7.5 µA lowest realized trip); whether the sense node follows the rail is a design property, so no false flag is claimed from this estimate and the false flag, if any, is measured by this testbench, never assumed. Run step up/down at the bound edge rate, power-up ramps at both duration endpoints, and a sinusoid sweep across the noise frequency span, at every grid point. Record the actual rail extrema and edge rates after any clamping.

For steps and noise, require `FLAG ≥ 0.7 × VDD` throughout the stimulus so the output remains at a valid logic high by row 4’s receiver criterion. For power-up, monitor the output NMOS from the start of the ramp through at least 10 ms after the ramp ends, the longest nominal flag width. A positive gate overdrive (`V_GS > V_TH` using the model's threshold at the instantaneous bias) fails the startup case. The check measures commanded pull-down conduction independently of leakage and capacitive current while the pull-up rail is below its operating band. Also fail if `FLAG < 0.7 × VDD` at any point from when VDD reaches 4.5 V to the end of the observation.

## Consequences

- Every future pin (TEST, flag) is graded under these cases too; the built-in-test record ([0005](0005-built-in-test.md)) already cross-references this grid.
- A false-flag miss recorded by `tb_immunity` is evidence, and the fallback path is the only sanctioned response to it.

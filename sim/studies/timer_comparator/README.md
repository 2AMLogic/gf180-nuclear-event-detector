# Timer comparator sizing

**Outcome (#141).** The detector now carries the `resized` comparator with a
power-up clamp on the latch, and no feedback device. See
[Adoption with a power-up clamp](#adoption-with-a-power-up-clamp-141). The
sections before it are the #114 study, taken on the detector before the latch
pull-down `RQPD`.

The 15 µm feedback trial brings the residual inside ±2 percentage points
at both endpoints across all 45 PVT points. On two 1 ms power-up ramps,
the same circuit asserts FLAG where the baseline keeps it released.
The trial remains a bench circuit pending resolution of that startup
behavior. [Trial measurements](../../tb_flag/records/20261230-070253-6e155f2-timer-tradeoff.json)

The [baseline measurements](../../README.md#timer-comparator-stage-delays-on-the-trimmed-detector-114)
put about 90% of the 10 pF comparator delay ahead of the falling 1 V crossing
at `OT1`. The timer tail supplies 0.411 µA at the nominal `CSET = VREF`
crossing and 0.342 µA at ss / 125 °C / 5.5 V. This study tests whether
reducing the gate loading and increasing the available current can recover
the ±0.2 µs receiver residual budget on the trimmed detector.

## Trial circuits and fixtures

All four trials shorten the PMOS input pair from 40 to 2 µm and the NMOS
mirror from 10 to 1 µm, and widen the tail from 3 to 96 µm. The second-stage
pull-down narrows from 20 to 4 µm and its pull-up widens from 10 to 40 µm.
The `resized` trial uses these changes alone. The `feedback` trial adds
a 0.5 µm wide, 15 µm long NMOS. As `RCMP` rises, this device pulls `OT1`
down. The `weaker_feedback` trial lengthens it to 25 µm. The
`stronger_pullup` trial retains 15 µm feedback and shortens the existing
`RCMP` startup pull-up from 50 to 25 µm. Each trial derives a netlist,
including its diffusion geometry, from a scratch schematic.

The receiver uses the row 4 TEST stimulus, 10 kΩ pull-up and 10 pF total
FLAG load. At each timing endpoint the same external part serves every PVT
point for a given circuit. Its nominal value is the target total minus the
2.966 pF pad, 0.500 pF fixture and the circuit's nominal pin estimate.
The capacitance share uses the measured pin capacitance at each point.
Row 5 uses the same external parts. Resistor voltage coefficient, local
resistor spread, physical junction leakage and extracted parasitics remain
unverified. [Load and allocation definitions](../../../spec/decisions/0004-flag-output.md)

## Receiver and built-in TEST

The 15 µm feedback trial met every row 4 receiver check at all 45
deterministic PVT points. The table gives the extrema over the grid.
Both 10 nF columns use the same external part. [Per-point simulator logs](../../tb_flag/corners/20261230-070253-6e155f2-timer-tradeoff/)

| Measurement and limit | 10 pF, 10 ns step | 10 nF, 5 µs step | 10 nF, 1 µs step |
|---|---:|---:|---:|
| Receiver width, 7–13 µs or 7–13 ms | 7.924–12.323 µs | 7.782–12.103 ms | 7.782–12.103 ms |
| Resistance share, ±24 pp | −21.695 to +21.655 | −21.695 to +21.655 | −21.695 to +21.655 |
| Capacitance share, ±4 pp | −0.441 to +0.028 | −0.000441 to +0.000028 | −0.000441 to +0.000028 |
| Receiver residual, ±2 pp | +0.901 to +1.833 | −0.701 to −0.366 | −0.701 to −0.367 |
| Largest pulse low, ≤1.0 V | 0.06510 V | 0.06507 V | 0.06507 V |
| Reached 0.7 × VDD on release | 45/45 | 45/45 | 45/45 |

The closest residual was +1.83270 pp at ss / −40 °C / 5 V, leaving
0.16730 pp (16.73 ns). The #105 resistor trim retained at least 2.305 pp
of margin. The largest settled low was 0.06573 V. The measured FLAG total
was within 0.000005 pF of 10 pF. With 0.108 pF budgeted for the CSET pin,
the external parts were 6.426 pF and 9996.426 pF. The modeled pin measured
0.07124–0.11149 pF over PVT. The two 10 nF widths at a given point agreed
within 0.526 µs.

The four-point baseline replay repeated the two 10 nF missing releases at
ff / −40 °C / 4.5 V (5 µs step) and ff / 125 °C / 5 V (1 µs step).
A missing release leaves the width and its residual unmeasured. These
records use the receiver on revision `6e155f2`, which checks for a return
to 0.7 × VDD before the next assertion. Issue #118 covers sustained release.

Row 5 used both threshold settings, both timing endpoints and the native
and low-overdrive TEST fixtures at tt / 27 °C / 5 V and ss / 125 °C /
5.5 V. The baseline missed the upper 10 pF width at ss for both settings
and both injection conditions (12/16 passed). The feedback trial passed
all 16 cases. Its TEST-to-FLAG assertion delays were 5.53–129.47 ns
against the 200 ns limit. [Row 5 measurement definitions](../../tb_bit/README.md)

## Standby and supply

All 1,035 standby samples per circuit settled with FLAG released and the
sensing junction reverse biased. This covers 23 settings from 10 µA to
1 mA at each of the 45 PVT points. At each rail the least current margin
occurred at ff / −40 °C with the 1 kΩ setting (1,490 µA limit).
The feedback trial consumed an additional 21.58 µA at the limiting 5.5 V
point. The open intervals between sampled settings are unverified.

| Supply | Baseline minimum margin | Feedback minimum margin |
|---|---:|---:|
| 4.5 V | 273.74 µA | 253.40 µA |
| 5.0 V | 269.09 µA | 248.24 µA |
| 5.5 V | 264.83 µA | 243.25 µA |

## Power-up limits adoption

The row 6 screen applied a 1 ms supply ramp from discharged nodes, with
TEST and photocurrent at zero, at six selected setting/PVT combinations.
It measured the maximum output-transistor gate overdrive throughout the
run (limit ≤0 V) and the minimum FLAG/VDD after the supply entered the
operating band (limit ≥0.7). Each table entry gives those two measurements
at the indicated maximum step. The baseline passed each listed condition
at both steps. [Power-up bench](../../tb_immunity/powerup.py)

| Trial and setting | PVT | 1 µs step (V, ratio) | 0.5 µs step (V, ratio) |
|---|---|---:|---:|
| Resized, 10 µA | tt / 27 °C / 5 V | +4.274, 0.00772 | +4.274, 0.00772 |
| 15 µm feedback, 10 µA | ff / −40 °C / 4.5 V | +3.817, 0.00551 | −0.537, 0.99990 |
| 15 µm feedback, 1 mA | fs / −40 °C / 5 V | +4.285, 0.00528 | −0.556, 0.99989 |
| Weaker feedback, 10 µA | ff / 27 °C / 5.5 V | +0.269, 0.99988 | +0.269, 0.99988 |
| Stronger pull-up, 1 mA | ff / −40 °C / 4.5 V | +3.817, 0.00547 | −0.537, 0.99990 |

At the 15 µm trial's worst startup point, the receiver fell 0.69472 V/V
below its required level. Both of its new failures cleared when the step
was halved. The weaker feedback device kept the receiver high but drove
the output transistor above threshold at both resolutions. The baseline
also has an existing 10 µA gate-overdrive miss at ss / 125 °C / 5.5 V
(+0.228 V at either step), which the 15 µm trial cleared.

Only the 15 µm feedback trial ran the full row 4 receiver grid. The other
three trials ran tt / 27 °C / 5 V, ss / 125 °C / 5.5 V and the two ff
release cases listed above. Their worst 10 pF residuals on those four
points were +1.579 pp (resized), +1.667 pp (weaker feedback) and
+1.519 pp (stronger pull-up). Resizing alone also lost three of the eight
10 nF releases across the two step limits. Both other variants released
in all eight runs.

**Decision.** Retain the trimmed detector for now. Adopting the faster
timer at the ratified endpoints requires a startup solution that keeps the
driver off and FLAG released, including at the two cold regression points.
The opposing step verdicts make startup convergence part of that decision
in #100. Choosing the narrower 100 µs–1 ms fallback instead would require
a separate decision record and new endpoint evidence. [Decision 0004](../../../spec/decisions/0004-flag-output.md)

## Adoption with a power-up clamp (#141)

Issue #100 added `RQPD`, a 500 kΩ pull-down on the latch output `Q`. On that
detector the 15 µm feedback trial meets every row 4 limit at all 45 points
([record](../../tb_flag/records/20270102-105206-b0df333.md)) and both cold
ramps above pass. The full power-up grid still fails at one other point
([record](../../tb_immunity/records/20270102-105856-b0df333.md)): `ff`, −40 °C,
5.0 V, 1 mA, where `FLAG` asserts at the 1 µs step and not at 0.5 µs.

The [startup screen](records/20270102-startup-screen.json) ran the 1 ms ramp at
45 PVT points and both settings for each trial. The table counts failures out
of 90. [Simulator logs](records/20270102-startup-screen-logs.tar.gz)

| Variant, all with `RQPD` | 1 µs | 0.5 µs | 0.25 µs |
|---|---:|---:|---:|
| `resized`, no feedback | 30 | 30 | 30 |
| `resized`, `RQPD` halved to 250 µm | 24 | 24 | — |
| 15 µm feedback | 1 | 0 | 0 |
| 15 µm feedback, `RQPD` halved | 1 (another point) | 0 | — |
| 25 µm feedback | 6 | 7 | — |

Two mechanisms are at work.

- **Without feedback the failure is converged.** The larger tail lets `OT1`
  rise while VDD is still near 1.3 V, so `RCMP` drops before the NOR gates can
  hold `Q` low.
- **With 15 µm feedback it depends on the step.** At the failing
  point `RCMP` stays high until VDD is 1.5 V, then falls within one 1 µs step,
  and `Q` rises in that same step although `QB` was high before it. A solver
  step that spans the edge can land the bistable latch in its other state.

The adopted circuit drops the feedback and clamps `Q` instead. `MQCL` holds `Q`
at ground while `QHOLD` is high. `MPQH` holds `QHOLD` at the supply until
`MNQH` sees `V_ref`. The comparator output settles under the clamp, so nothing
else in the latch switches when the clamp releases. All 180 power-up points
pass and the two steps agree within 3.3 mV
([record](../../tb_immunity/records/20270102-113550-3bc726f.md)).

| Measurement and limit, 45 points | 15 µm feedback (rejected) | Adopted |
|---|---:|---:|
| 10 pF width, 7–13 µs | 7.924–12.322 µs | 7.923–12.322 µs |
| 10 pF residual, largest magnitude, ±2 pp | +1.822 | +1.579 |
| Power-up points passed | 179 of 180 | 180 of 180 |

Replay the screen with the commands in `startup_screen.py`.

## Reproduction

From revision `6e155f2`, run the commands below with ngspice 47 and the
[pinned PDK](../../toolchain.json). The first two commands measure the stage
boundary at three step limits. The third runs the candidate comparisons
and appends the measurements and compressed logs. Give each recorded run
a fresh name. The printed scratch directory contains the schematics,
frozen fixtures, decks and raw logs.

```sh
python3 -m sim.tb_flag.residual_probe --stage-point tt
python3 -m sim.tb_flag.residual_probe --stage-point ss
python3 -m sim.studies.timer_comparator.probe --jobs 8 --record sim/tb_flag/records/timer-replay.json
```

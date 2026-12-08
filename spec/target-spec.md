# Target specification — nuclear event detector (gf180mcu)

- **Date:** 2026-11-19
- **Status:** RATIFIED — flipped in the pull request that carries this file,
  which merges only after two independent reviews (engineering and market) by
  sessions that authored neither that PR nor the design, and the flip lands
  before it merges. Never flipped in a follow-up commit. Each parameter
  additionally has a decision record under [`decisions/`](decisions/) with the
  same lifecycle.
- **Terms of expression:** every value below is electrical — photocurrent,
  time, voltage, current, area. This specification states no ionizing-exposure
  figure of any kind and cites no military specification; see decision record
  [0010-claims](decisions/0010-claims.md).

## PDK and device domain

The design targets the [gf180mcu](https://github.com/google/gf180mcu-pdk) PDK,
5 V supply domain: 6.0 V-rated MOS model families (`nfet_06v0`, `pfet_06v0`)
and the 6.0 V diode families, with the PDK's 5 V standard-cell libraries
(`gf180mcu_fd_sc_mcu7t5v0`, `gf180mcu_fd_sc_mcu9t5v0`) as the digital working
set. Evidence citations below were taken from the `gf180mcuD` variant's model
library (`libs.tech/ngspice/sm141064.ngspice`), local install accessed
2026-11-19; line numbers are as accessed and may shift across variants — the
symbol names cited are the stable reference.

## Default verification corner set

Unless a row says otherwise, every verification below runs over one full
factorial grid, expressible as a single `klt sim` request (`corners`,
temperature and supply axes, plus the per-row stimulus axis each verification
names):

- MOS process corners: `tt`, `ff`, `ss`, `fs`, `sf` — the five top-level
  `.lib` sections the model library ships (the typical section is named
  `typical`; there is no `tt` section). The diode, MIM-capacitor and resistor
  families ship only three corner sections each (`*_typical`, `*_ss`,
  `*_ff`): they pair `tt`→`*_typical`, `ss`→`*_ss`, `ff`→`*_ff`, and at `fs`
  and `sf`, where the library ships no matching section, they take their
  `*_typical` section.
- Temperature: −40 °C, +27 °C, +125 °C.
- Supply: VDD ∈ {4.5 V, 5.0 V, 5.5 V} — the operating band of the supply row.

The temperature, tolerance and corner axes match the harness defaults
(`sim/harness/corners.py`: `DEFAULT_TEMPERATURES_C = (-40.0, 27.0, 125.0)`,
`DEFAULT_SUPPLY_TOLERANCE = 0.10`, five-corner `CORNER_SETS["mos"]`). The
supply axis does not: the harness default nominal supply is 1.8 V
(`DEFAULT_NOMINAL_SUPPLY_V`), so every verification manifest in this
specification sets `nominal_supply_v: 5.0` and `supply_tolerance: 0.10`
explicitly, as the repository's 5 V smoke manifest does
(`sim/smoke-5v/testbench/tb.json`). Run this grid with both statistical
switches off. Every point must meet the active bounds. Record every miss
against the full grid.

### Statistical verification

Run the five deterministic corners first. At each programmed endpoint, use
their smallest margins to select the supply and temperature for sampling
(select for each upper and lower limit, including ties). Row 2 also
tests local MOS mismatch at each fixed corner. Report those samples under
their corner name. The **joint population** is a separate process model.
Test it once at each distinct selected supply and temperature for that
endpoint, even when several fixed corners select the same conditions.

- For the joint population, include `design.ngspice`, then load one section per
  device family from `sm141064.ngspice`. Use `statistical` for MOS and
  `res_statistical` for resistors. Use `bjt_statistical` and
  `mimcap_statistical` if those families are present. Use `diode_typical`
  and `moscap_typical` for families with only deterministic sections, and
  identify them as fixed in this population. Set `sw_stat_global=1` and
  `sw_stat_mismatch=1` after the defaults. Keep the PDK's skew settings.
- Express every Monte Carlo run as a `klt sim` request with a `monte_carlo`
  block, submitted to the batch fleet as for any grid, and grade its report
  with `klt yield`, as the sky130-droop-detector DR-002 §5 precedent does;
  raw per-seed `ngspice -b` loops are not used. Fix the list of distinct seeds
  before the run and record it with the model revision, section list and
  switch settings. Each seed must resample the model parameters, which is
  `setseed <seed>` then `reset` in ngspice; the request's per-sample `rndseed`,
  `process_seed` and `mismatch_seed` are the vehicle for that. Any clause here
  that a `klt sim` request cannot express (for example the separate
  global-only and mismatch-only switch settings) is filed as a tool gap on
  `2AMLogic/klayout-tools` and the departure is recorded in the evidence
  report, never dropped silently.
  Keep the draw fixed through a trip sweep or width measurement. Replay one
  seed with the same deck and require its measurements to repeat within the
  recorded numerical tolerance.
- Check the two variation sources separately with the same model setup as
  the joint run. At fixed temperature, force equal currents through two
  identical diode-connected MOS devices and a fixed current through a
  `ppolyf_u_1k_6p0` resistor. With both switches off,
  their voltages must repeat across seeds. With only global variation on,
  both the MOS gate voltage and resistor drop must vary across seeds, while
  the matched MOS gates agree. With only mismatch on, the difference between
  matched MOS gates must vary across seeds. Use a tolerance above solver
  noise and record the observed ranges. A missing variation term invalidates
  coverage even if all circuit outputs pass. Decision [0004](decisions/0004-flag-output.md)
  documents the timing resistor's local-model limitation.

## Target table

| # | Parameter | Target | Fallback | Stretch | Verification (testbench + grid) |
|---|---|---|---|---|---|
| 1 | Sensing element | One reverse-biased Nwell/P-substrate junction of the 6.0 V diode family, junction area ≥ 1,000 µm². Cathode at `SENSE`, fed through the high-side current-mirror input from VDD. Anode at ground. | None — the N+/P-substrate alternative has about 4.5 × the junction capacitance, which makes rows 3 and 6 harder, and relieves no failure this row's verification can detect (record 0001) | Junction area ≥ 10,000 µm² if it passes row 3’s pulse test at that area | `tb_sense_bias` checks the DC operating point and the modelled photocurrent pulse at `SENSE` (in parallel with the junction, rise time constant 0.1 ns – 1 ns, decay time constant 5 ns – 1 µs; rise below 0.1 ns is outside the specified pulse range, see record 0003). Record the reverse-bias range and verify that the current reaches the mirror input over the full default grid. |
| 2 | Detection threshold | 10 µA – 1 mA photocurrent, set by one external resistor; accuracy ± 25 % of the programmed threshold over the default grid; hysteresis ≥ 30 % of the programmed threshold | 50 µA – 250 µA program range, accuracy ± 35 %, hysteresis ≥ 15 % | Accuracy ± 15 % | `tb_threshold` records the rising and falling DC trips relative to the nominal setting `I_set = V_ref / R_set` (`V_ref` a fixed internal 1.0 V reference) over the full default grid. Record the allocations for effective reference voltage, systematic transfer and local mismatch (record 0002). At both range endpoints, grade ≥ 300 local-mismatch samples at each fixed MOS corner’s limiting conditions and ≥ 300 joint samples per selected supply and temperature. Every sample must pass. Verify the deterministic negative control (record 0002). |
| 3 | Response time | ≤ 200 ns from the rising crossing of the realized trip to flag assertion for qualifying pulses (peak ≥ 1.25 × the realized rising trip, row 1 pulse shape) | ≤ 500 ns for captured pulses only, via a new decision record. A capture failure requires design iteration or a separate pulse-envelope decision | ≤ 50 ns | `tb_response` uses the measured rising trip at the same setting and grid point. Sweep both rise and decay endpoints for each programmed setting over the full grid. Time to the falling crossing of row 4’s `V_IL`. Record a late flag and an uncaptured pulse separately. A qualifying pulse must produce a valid flag within the active latency bound (record 0003). |
| 4 | Flag output | Active-low, open-drain with `V_OL ≤ 1.0 V` into 10 kΩ to VDD and a 10 pF total flag load over the default grid. One external capacitor programs a nominal width of 10 µs – 10 ms. The nominal is `C_total × 1.0 V / 1 µA`, with `C_total` including parasitics at the timing pin. Guaranteed logic-low width at `V_IL = 0.3 × VDD` is within ± 30 % of the fixed nominal. Released `FLAG` reaches `V_IH = 0.7 × VDD`. | 100 µs – 1 ms width range, which relieves only the endpoint-dependent errors (parasitic share of `C_total`, fixed delays); a miss in the `R_int` term is recorded and needs its own decision record, not this range | Width accuracy ± 15 % | `tb_flag` checks `V_OL`, logic-low width from the falling to the next rising crossing of `V_IL`, and return to `V_IH` with the stated load from −40 °C to +125 °C. Grade 10 pF / 10 nF against 10 µs / 10 ms for the target and 100 pF / 1 nF against 100 µs / 1 ms under the fallback. Run the full deterministic grid and at least 300 joint samples per endpoint at each selected supply and temperature selected above. Apply the active limits to every sample and verify an out-of-band negative control. Report the `R_int` voltage-coefficient and local-spread terms as unverified until characterized bounds exist, and exercise both extremes of each bound (record 0004). |
| 5 | Built-in test | A TEST input injects an internal current with a nominal value of at least 2.1 × the programmed threshold at row 2's target accuracy, 2.6 × under its fallback accuracy — both clearing the formula floor 1.25 (1 + a)/(1 − s) × (2.08 × at target, 2.60 × under the fallback; a: row 2's graded accuracy; s: the injection branch's own spread, budgeted at the same tolerance), which holds row 3's 1.25 × overdrive against the realized trip at the least favorable corner — and must raise the flag within the response-time bound, holding the stretched width within ± 30 % | Externally draw a calibrated test current from the exposed `SENSE` node instead of using an internal path | TEST injection ratio field-selectable between two values (the required floor and a higher margin ratio) | `tb_bit` asserts TEST at both endpoints of row 2's active programming range over the full default grid. Record delivered injection current, TEST-to-assertion delay and pulse width. Also run the least favorable delivered ratio and grade delay and width there: injection at its low spread extreme against the highest realized rising trip at that setting (delivered/trip = k·(1 − s)/(1 + a) = 1.26 at target, 1.25 under the fallback — row 3's 1.25 × overdrive holds there by construction, see record 0005). |
| 6 | Immunity | None of the following raises the flag: supply steps of ± 0.5 V with edge rates ≤ 10 V/µs; power-up ramp to the grid point's own supply in 1 – 100 ms; ± 0.25 V sinusoid superimposed on VDD, 1 kHz – 10 MHz — the step and noise cases run in both directions at every grid point, the instantaneous rail held inside the 4.25 – 5.75 V stimulus envelope (the operating band widened by the coupled-noise amplitude; ceiling below the 6.0 V device rating), the nominal amplitude clamped at the envelope edge where it would leave it | Step edge-rate bound relaxed to ≤ 1 V/µs, and/or the coupled-noise case bounded to f · V_pk ≤ 2.1 V·MHz at the primary 113 fF (scaled by 113 fF / C_j for a larger junction), each via a new decision record | Survives ± 0.75 V supply steps without a false flag (same stimulus envelope) | `tb_immunity` runs each stimulus over the full default grid with the row 4 output fixture, at the minimum and the maximum programmed threshold setting (the minimum setting is the consequential case for the ripple current) and with the row 1 junction. Check pull-down conduction through startup and the flag pin once VDD is in the operating band. Check the flag pin throughout the step and ripple cases. |
| 7 | Standby current | ≤ 500 µA total VDD current in the inactive state, measured at the minimum setting of row 2's then-current range, at the worst point of the default grid — reported with the point at which it occurred — including the sensing junction's dark leakage; at a higher setting the bound rises one-for-one with the programmed current, ≤ 500 µA + (`I_set` − `I_set,min`) | ≤ 1 mA + the same setting-referred rise, via a new decision record | ≤ 100 µA + the same setting-referred rise | `tb_standby`: DC operating point, inactive state, at both endpoints of row 2's active programming range; the bound for the setting is checked at the worst point of the full default grid (record 0008) |
| 8 | Supply voltage | 5 V nominal, 4.5 V – 5.5 V operating | None — the device domain is fixed by the sensing-element record | Functional 4.0 V – 5.5 V | The supply axis of every other row's grid; `tb_standby` additionally demonstrates the inactive state at both rail extremes |
| 9 | AREA | ≤ 0.10 mm² core (silicon area inside the core ring, excluding the pad ring and all external components) | ≤ 0.20 mm² core, via a new decision record | ≤ 0.05 mm² core | Not a simulation: post-layout area of the DRC-clean GDS, measured with klayout-tools and recorded under `measurements/` |
| 10 | Claims | Electrical terms only; no ionizing-exposure figure anywhere in this repository; designed to and citing no military specification; operator ruling 2026-11-19: general-purpose science instrument, repository public | — | — | Review gate: automated text check over every tracked file in the repository, every commit message in the change and the pull-request title and body, plus human read; re-run on every later change anywhere in the repository |

## Provenance of the values

Each value is either confirmed from the DRAFT table this specification
replaces (README.md as of `0a0cc75`), or added, with the decision record that
justifies it:

| Row | DRAFT value | Disposition | Record |
|---|---|---|---|
| 1 Sensing element | *(no row in the DRAFT table)* | added — the DRAFT table never named the sensing element | [0001](decisions/0001-sensing-element.md) |
| 2 Detection threshold | one external resistor, 10 µA – 1 mA | confirmed range; accuracy and hysteresis added as new sub-values | [0002](decisions/0002-threshold.md) |
| 3 Response time | ≤ 200 ns, stretch ≤ 50 ns | confirmed target and stretch; captured-pulse fallback and capture-failure disposition made explicit | [0003](decisions/0003-speed.md) |
| 4 Flag output | active-low, open-drain, width set by one external capacitor | confirmed; width range 10 µs – 10 ms, loaded output-low limit and receiver-level width added | [0004](decisions/0004-flag-output.md) |
| 5 Built-in test | a test input injects a current pulse and must raise the flag | confirmed; injection amplitude and pass criterion added | [0005](decisions/0005-built-in-test.md) |
| 6 Immunity | DRAFT "False triggers": supply steps up to 10 % within the supply range | confirmed; power-up and coupled-noise cases added | [0006](decisions/0006-immunity.md) |
| 7 Standby current | ≤ 500 µA, stretch ≤ 100 µA | confirmed with a narrowed condition: the DRAFT bound was unconditional; it is now graded at the minimum threshold setting and the worst grid point, and above that setting the bound rises one-for-one with the programmed current, because the reference branch carries it continuously (record 0008, review finding) | [0008](decisions/0008-standby-current.md) |
| 8 Supply voltage | 5 V ± 10 % | confirmed against the PDK device domain | [0007](decisions/0007-supply-domain.md) |
| 9 AREA | ≤ 0.10 mm² core, stretch ≤ 0.05 mm² | confirmed; core-area definition made explicit | [0009](decisions/0009-area.md) |
| 10 Claims | *(no row in the DRAFT table)* | added — records the operator's classification ruling and the terms-of-expression rule | [0010](decisions/0010-claims.md) |

## Ratification scope

This specification is ratified before any design exists, as issue #1 requires, so no row carries a first measured result at ratification. That differs from the sibling `gf180-comparator` block, whose target table was ratified only once each row had a first measured result. Here a ratified row is a binding *target*; the first measured result for each row arrives later as an append-only record, and a miss goes through the row's fallback decision record.

## Change discipline

These values are binding once `RATIFIED`. A later change — including a
fallback activation — goes through a new decision record under
[`decisions/`](decisions/), ratified the same way. Ratified values are never
relaxed to make a recorded result pass; a recorded result is superseded only
by a later record that says why.

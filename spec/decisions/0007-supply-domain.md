# 0007 — Supply domain

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the part's supply domain — nominal voltage, operating band, and the PDK device families it implies.
- **Grades:** target-spec.md row 8 (Supply voltage).

## Context

Every other row is graded on a supply grid; the supply record is what makes that grid meaningful. The DRAFT table said 5 V ± 10 %; this record confirms that value against what the PDK's device families are rated for, so the rest of the spec stands on the device domain rather than on convention.

## Options considered

1. **5 V nominal (4.5 V – 5.5 V) on the 6.0 V-rated device families** — the DRAFT value.
2. **3.3 V nominal on the 3.3 V-rated families** (`nfet_03v3`/`pfet_03v3`, `diode_*_03v3`).
3. **Dual-rail** (3.3 V logic, 5 V analog) — two pins, two domains.

## Choice

Option 1, confirmed from the DRAFT table: **5 V nominal, 4.5 V – 5.5 V operating; stretch: functional 4.0 V – 5.5 V.**

- The PDK ships complete 5 V working sets: 6.0 V-rated MOS families (`nfet_06v0`, `pfet_06v0`), the 6.0 V diode families the sensing record ([0001](0001-sensing-element.md)) chooses from, and two 5 V standard-cell libraries (`gf180mcu_fd_sc_mcu7t5v0`, `gf180mcu_fd_sc_mcu9t5v0`) for the decision logic.
- The sense junction's modelled breakdown (14 V for `diode_nw2ps_06v0`) leaves 8.5 V of margin at the 5.5 V worst-case reverse bias, an upper bound because the junction's bias is VDD less the `SENSE` drop ([0001](0001-sensing-element.md)). The 3.3 V domain would leave more (10.7 V at 3.3 V for the same junction), so breakdown margin does not select 5 V: it only has to be adequate, and 8.5 V is.
- What does favour 5 V: a higher reverse bias across the sensing junction means a wider depletion region — more collection volume for the same layout area — which favours the sensing row's collection goal; the 3.3 V domain would narrow it for the same layout area.
- No second rail: one supply pin keeps the pin budget and the immunity grid ([0006](0006-immunity.md)) minimal.

**Known market gap (review finding, market).** 4.5 – 5.5 V is the narrowest operating window of the public comparators surveyed (2.0 – 5.5 V, 2.7 – 15 V, 4 – 10 V); the 5 V-only domain is a recorded limitation of this part, not a claim of parity. The 4.0 – 5.5 V stretch narrows it.

**Fallback: none.** The device domain is fixed by the sensing-element record — changing it re-opens that record, and every row's grid with it.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`:
  - `libs.tech/ngspice/sm141064.ngspice` lines 130–132: the `nfet_06v0` / `pfet_06v0` / `nfet_06v0_nvt` model sections — the 6.0 V-rated transistor families;
  - lines 45–53: the `diode_*_06v0` diode families; line 38461: `diode_nw2ps_06v0` with `bv=14`;
  - `libs.ref/gf180mcu_fd_sc_mcu7t5v0/` and `libs.ref/gf180mcu_fd_sc_mcu9t5v0/`: the 5 V standard-cell libraries (the `5v0` family suffix).
- In-repo: `sim/harness/corners.py` expects the block's spec to state its supply requirement explicitly (`DEFAULT_NOMINAL_SUPPLY_V` carries a `FILL` marker "this block's nominal supply" and `DEFAULT_SUPPLY_TOLERANCE = 0.10`) — this record is that statement.

## Verification

The supply band is not measured on its own testbench: it is the supply axis of every other row's grid, and `tb_standby` (record [0008](0008-standby-current.md)) additionally demonstrates the inactive state at both rail extremes. The 4.0 V – 5.5 V stretch, if pursued, adds 4.0 V to that axis via a new decision record.

## Consequences

- Every row's grid inherits the {4.5, 5.0, 5.5} V axis from this record; changing it moves every row.
- The 6.0 V-rated families are the only sanctioned transistor/diode domain; using a 3.3 V-family device anywhere means a new decision record, with one bounded exception.
- **Conditional exception for the `pplus_u` compensation resistor** ([0004](0004-flag-output.md)). The PDK ships no 6.0 V-area variant of the p+ diffusion resistor. The proposed pairing ties its well to VDD and keeps both resistor ends between ground and the well. The nominal 1.0 V drop across the full timing pair still allows an end-to-well reverse bias approaching 5.5 V in steady state and 5.75 V during the [immunity stimuli](0006-immunity.md). Check the actual bias across each junction during timing, power-up, steps and ripple.

  The physical resistor junction's breakdown margin is **unverified**. In the pinned `sm141064.ngspice`, the standalone `diode_pd2nw_03v3` card sets `bv=10.5` at lines 38350–38351. The same-named card local to `pplus_u` at line 38604 omits `bv`, and both resistor-end junctions use that local card (lines 38619 and 38622). [The series-resistance probe](../../sim/probes/rint_series.sh) grounds the well and measures the pair's terminal drop.

  To qualify this exception, record the maximum reverse bias at both ends with the well at VDD. Use foundry qualification data or reverse current–voltage characterization of the implemented resistor geometry and well bias to establish a safe operating reverse-bias limit above that maximum across the operating process and temperature range. Bound reverse leakage at the operating biases, including 125 °C, and include that bound in the `tb_flag` width check. If the well cannot be held at VDD, the evidence cannot establish the voltage margin, or the characterized leakage breaks the timing allocation, revisit the pairing in a new decision record.

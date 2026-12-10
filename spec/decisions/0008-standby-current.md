# 0008 — Standby current

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the inactive-state supply-current budget and how it is graded across the active threshold range.
- **Grades:** target-spec.md row 7 (Standby current).

## Context

The part sits in its inactive state almost all its life; the standby budget governs the system-level cost of that. The quiescent current has three parts: the threshold reference branch (which, per the threshold record, carries the *programmed threshold current* continuously), the flag stretch branch's idle bias, and the sensing junction's dark leakage at full reverse bias.

## Options considered

1. **≤ 500 µA at the minimum threshold setting, plus the programmed increase at higher settings**, over the full grid.
2. **≤ 500 µA at any threshold setting** — contradicts the threshold record: at a 1 mA setting the reference branch alone carries 1 mA continuously.
3. **Switched/pulsed reference branch** — average current falls, but the comparison then must re-settle on every reference pulse, coupling the response-time row to a duty cycle.

## Choice

Option 1 applies the DRAFT budget at the minimum setting and adds the programmed increase above it. **At every setting in row 2's active range, total inactive VDD current, including the sensing junction's dark leakage, must be ≤ `500 µA + (I_set − I_set,min)`** over the full default grid. `I_set` is the nominal current programmed by the external resistor and `I_set,min` is the active range minimum. The reference branch draws continuously ([0002](0002-threshold.md)), so the limit rises one-for-one with the nominal setting. In the target threshold range, the limits are 500 µA at 10 µA and 1.49 mA at 1 mA.

- Junction leakage rises with temperature. The PDK's diode-corner sections scale junction saturation parameters with `jsa` (`diode_ss` → 0.85, `diode_ff` → 1.15). Measure dark leakage in the DC operating points so the sensing junction's bias and area enter the calculation. Identify the worst margin from the sweep across settings and grid points.
- **Stretch** uses a 100 µA budget at the minimum setting and the same rise at higher settings, graded by the same sweep when pursued.

## Fallback

Use **≤ `1 mA + (I_set − I_set,min)`** via a new decision record if the target margin remains negative after design iteration. Record the measured current, setting and grid point that forced the change.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`, `libs.tech/ngspice/sm141064.ngspice` line 38461: the `diode_nw2ps_06v0` card's saturation parameters (`is='1.6119e-006*jsa'`, level-3 model with `jsa`/`rsa` area scaling) — the parameters whose absolute value at sensing-grade areas the standby testbench measures.
- `libs.tech/ngspice/sm141064.ngspice`: the diode cards' `tref=25` °C reference — the reason the grid's hot end (125 °C) is where junction leakage peaks — and the diode-corner sections' `jsa` area-scaling factors (`diode_typical`/`diode_ss`/`diode_ff` → 1/0.85/1.15), the parameters whose absolute value at sensing-grade areas the standby testbench measures.
- In-repo: the threshold record ([0002](0002-threshold.md)) defines the reference branch whose programmed current dominates the setting dependence; the default grid in `sim/harness/corners.py` supplies the worst-point definition.

## Verification

`tb_standby` (target-spec row 7) sweeps the nominal `R_set` values across row 2's active programming range, including both endpoints and interior settings, at each point of the full default grid. Measure total VDD current `I_VDD` at each DC operating point with no photocurrent, TEST inactive and the flag deasserted. If row 2's fallback is active, sweep 50–250 µA and use 50 µA as `I_set,min`.

Calculate the signed margin `B + (I_set − I_set,min) − I_VDD` at each setting, with `B` equal to 500 µA for the target, 1 mA for the standby fallback or 100 µA for the stretch. Refine the sweep around local margin minima and circuit bias transitions. Bound the margin between sampled settings from the circuit's behavior wherever the sweep cannot resolve it, and report unresolved intervals as unverified. Report the minimum margin at each grid point with its `I_set`, limit and measured `I_VDD`, and identify the overall worst setting and grid point. A negative margin anywhere fails the active limit.

## Consequences

- The standby bound and the threshold range are coupled by the reference branch: changing either re-grades the other.
- The dark-leakage measurement feeds back into the sensing-element record: if leakage at the minimum area breaches the budget, that record's area choice is the knob, changed by a new decision record.

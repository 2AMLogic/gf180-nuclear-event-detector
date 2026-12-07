# 0002 — Detection threshold

- **Date:** 2026-11-19
- **Status:** proposed (flips to `RATIFIED` in the carrying PR, after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the photocurrent threshold range, how it is programmed, its accuracy over corners, and the hysteresis bound.
- **Grades:** target-spec.md row 2 (Detection threshold).

## Context

The threshold sets the comparator's rising trip for a slowly swept photocurrent. It must be settable from outside the part with one resistor, hold its accuracy across the PVT grid, and provide enough hysteresis to prevent chatter near the setting. [0003](0003-speed.md) defines the transient pulse response.

## Options considered

1. **One external resistor into an internal mirror** — the resistor programs a reference current; a ratio-matched MOS mirror compares it against the sensing-junction current.
2. **Internal fixed reference** (bandgap-style) — fixed threshold, no external setting.
3. **DAC-programmed internal threshold** — register domain plus a reference and a converter.

## Choice

Option 1 is a **10 µA – 1 mA photocurrent threshold programmed by one external resistor**. Define the programmed threshold as `I_set = 5.0 V / R_set` using the resistor's nominal value. A 500 kΩ resistor sets 10 µA and a 5 kΩ resistor sets 1 mA.

- The realized reference current is `V_R / R_set`, where `V_R` is the actual voltage across the resistor. The mirror has a nominal unity ratio. With `V_R` tracking VDD, the 4.5 V point would already spend 10 percentage points of the accuracy budget before accounting for mirror headroom and ratio error (900 µA at the 1 mA setting).
- **Accuracy ± 25 %** means that the realized rising trip `I_rise` falls within 0.75 to 1.25 times `I_set` at each grid point. Statistical runs use both PDK variation switches (`sw_stat_global=1` and `sw_stat_mismatch=1`).
- **Hysteresis ≥ 30 %** of the programmed threshold: a photocurrent hovering near the setting cannot re-cross into repeated flag events, and supply-noise band re-crossings stay inside the immunity row's budget.
- **Stretch:** accuracy ± 15 % of the programmed threshold — a chosen bound, graded by the same `tb_threshold` statistical runs when pursued.

**Consequence on the standby row:** the reference branch carries the programmed threshold current continuously, so quiescent current grows with the setting; the standby bound (record [0008](0008-standby-current.md)) is therefore defined at the minimum setting.

## Fallback

Narrow the program range to **50 µA – 250 µA** (accuracy ± 35 %, hysteresis ≥ 15 %) if the accuracy bound cannot hold at the range extremes across the grid. Activating the fallback is a new decision record.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`, `libs.tech/ngspice/sm141064.ngspice`:
  - the `.lib` includes `nfet_06v0_t` / `pfet_06v0_t` / `nfet_06v0_nvt_t` (lines 130–132 as accessed) — the mirror devices whose corner spread sets the accuracy bound; the families' `t`/`f`/`s`/`fs`/`sf` corner `.lib` sections live elsewhere in the same library file;
  - `libs.tech/ngspice/design.ngspice`: the documented statistical switches `sw_stat_global` / `sw_stat_mismatch` used by the threshold row's Monte-Carlo runs.
- The setting resistor is external; the PDK's on-poly resistor families in the 6.0 V device area (`ppolyf_u_1k_6p0` / `ppolyf_u_2k_6p0` / `ppolyf_u_3k`, `sm141064.ngspice`) are available for any internal ratio-setting resistors — the plain `ppolyf_u_1k`/`_2k` devices are 3.3 V-area and out of bounds by the supply-domain record ([0007](0007-supply-domain.md)) — where their corner behaviour is graded inside the same grid.
- In-repo: `sim/harness/corners.py` defines the ± 10 % supply axis and the five MOS corners the accuracy bound is graded over.

## Verification

`tb_threshold` (target-spec row 2) sweeps the photocurrent at `SENSE` up past the trip and back down at every grid point and programmed setting. Record `I_rise`, the falling trip `I_fall`, and `V_R`. Check `I_rise` against the ± 25 % bound and `I_rise − I_fall ≥ 0.30 × I_set`.

Use the nominal external resistance in the deterministic and Monte Carlo runs. External resistor tolerance belongs to the board's error budget. Apply the same acceptance bounds to each reported statistical sample, and record the seed, sample count, observed pass fraction and worst results. The pass rule covers the samples run. A population yield or sigma-level guarantee would require a separate acceptance criterion.

## Consequences

- Threshold range, accuracy and hysteresis are graded with one testbench, so a fallback activation moves all three together.
- The response-time row ([0003](0003-speed.md)) uses the measured rising trip `I_rise` for the same setting and grid point.

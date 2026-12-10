# 0002 — Detection threshold

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the photocurrent threshold range, how it is programmed, its accuracy over corners, and the hysteresis bound.
- **Grades:** target-spec.md row 2 (Detection threshold).

## Context

The threshold sets the comparator's rising trip for a slowly swept photocurrent. It must be settable from outside the part with one resistor, hold its accuracy across the PVT grid, and provide enough hysteresis to prevent chatter near the setting. [0003](0003-speed.md) defines the transient pulse response.

## Options considered

1. **One external resistor into an internal mirror** — the resistor programs a reference current; a ratio-matched MOS mirror compares it against the sensing-junction current.
2. **Internal fixed reference** (bandgap-style) — fixed threshold, no external setting.
3. **DAC-programmed internal threshold** — register domain plus a reference and a converter.

## Choice

Option 1 is a **10 µA – 1 mA photocurrent threshold programmed by one external resistor**. Define the programmed threshold as `I_set = V_ref / R_set` using the resistor's nominal value, where `V_ref` is a fixed internal 1.0 V reference that does not track VDD. A 100 kΩ resistor sets 10 µA and a 1 kΩ resistor sets 1 mA.

- The realized reference current is `V_R / R_set`, where `V_R` is the actual voltage across the resistor. The mirror has a nominal unity ratio. The nominal is defined on a fixed 1.0 V reference, not on VDD, because no nominal defined as `5.0 V / R_set` is reachable on this grid: `V_R ≤ VDD − V_GS`, and a diode-connected 6.0 V NMOS (400 µm total width, realized as `w=100u l=0.6u m=4`; one `w=400u` instance is outside the model's width bin and does not simulate) at 1 mA needs `V_GS` ≈ 0.83 V typical and ≈ 1.03 V at `ss`, −40 °C, so at the 4.5 V point `V_R` is at most about 3.5 V — a systematic shortfall of 27 – 31 % before ratio error or mismatch, outside the ± 25 % bound by construction. With `V_ref` = 1.0 V, this geometry leaves 2.475 V of headroom at 1 mA, 4.5 V and `ss`, −40 °C. The reference's own spread over the grid belongs inside the ± 25 % budget and is recorded separately from mirror ratio error and mismatch in `tb_threshold`. Defining the nominal on `V_ref` is a correction to the definition, not to the target: the 10 µA – 1 mA range, ± 25 % accuracy and ≥ 30 % hysteresis are unchanged.
- **Accuracy ± 25 %** means that the realized rising trip `I_rise` falls within 0.75 to 1.25 times `I_set` at each grid point. Grade both the fixed-corner mismatch runs and the joint population below.
- **Calibration note (review finding, market).** ± 25 % is wider than the closest public resistor-programmed current-threshold parts at every setting. `I_set` is a **nominal** to be calibrated (trim `R_set` against a measured trip) where a tighter realized threshold is needed; the ± 15 % stretch is the path to a tighter headline, graded by the same runs.
- **Hysteresis ≥ 30 %** of the programmed threshold: a photocurrent hovering near the setting cannot re-cross into repeated flag events, and supply-noise band re-crossings stay inside the immunity row's budget.
- **Stretch:** accuracy ± 15 % of the programmed threshold — a chosen bound, graded by the same `tb_threshold` statistical runs when pursued.

Allocate the target error across three measured factors. Let `I_R = V_R / R_set`, `M_global = I_rise,global / I_R,global` with local mismatch disabled, and `M_local = (I_rise / I_R) / M_global` using the same global parameters with local mismatch enabled. The ratio `I_rise / I_set = (V_R / 1.0 V) × M_global × M_local` gives the following design allocations.

| Factor | Target allocation | What it covers |
|---|---|---|
| `V_R / 1.0 V` | ± 10 % | Reference spread and delivery of the reference voltage across the setting resistor |
| `M_global` | ± 8 % | Systematic current-transfer error including mirror ratio, bias dependence and comparator trip offset |
| `M_local` | ± 5 % | Remaining local mismatch in the current transfer |

The factor limits combine to `0.90 × 0.92 × 0.95 = 0.7866` and `1.10 × 1.08 × 1.05 = 1.2474`, within the 0.75–1.25 target band. These allocations are requirements for the proposed implementation. The reference topology and achieved spread will be established by the design and measured in `tb_threshold`.

The reference branch carries threshold current continuously. The standby limit starts at the minimum programmed current and rises one-for-one with the nominal increase in setting. [Decision 0008](0008-standby-current.md) grades it across the active range.

## Fallback

Narrow the program range to **50 µA – 250 µA** (accuracy ± 35 %, hysteresis ≥ 15 %) if the accuracy bound cannot hold at the range extremes across the grid. Activating the fallback is a new decision record.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`, `libs.tech/ngspice/sm141064.ngspice`:
  - the `.lib` includes `nfet_06v0_t` / `pfet_06v0_t` / `nfet_06v0_nvt_t` (lines 130–132 as accessed) — the mirror devices whose corner spread sets the accuracy bound; the 6.0 V families ship only the `_t` model section; the corner spread comes from the per-section `.param` offsets (e.g. `nfet_06v0_vth0`) set inside each of the five top-level `.LIB typical|ff|ss|fs|sf` sections, every one of which includes that same `_t` model;
  - `libs.tech/ngspice/design.ngspice`: the documented statistical switches `sw_stat_global` / `sw_stat_mismatch` used by the threshold row's Monte-Carlo runs.
- The setting resistor is external; the PDK's on-poly resistor families in the 6.0 V device area (`ppolyf_u_1k_6p0` / `ppolyf_u_2k_6p0` / `ppolyf_u_3k`, `sm141064.ngspice`) are available for any internal ratio-setting resistors — the plain `ppolyf_u_1k`/`_2k` devices are 3.3 V-area and out of bounds by the supply-domain record ([0007](0007-supply-domain.md)) — where their corner behaviour is graded inside the same grid.
- Single-operating-point `ngspice -b` probes against the pinned `gf180mcuD` library (open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, the `pdk_version` in `sim/toolchain.json`, which the probe checks before simulating and refuses to run without), made by this PR's reviewers (not a grid) and committed as `sim/probes/headroom_vgs.sh`: a diode-connected `nfet_06v0` of 400 µm total width, instantiated as `w=100u l=0.6u m=4` (a single `w=400u l=0.6u` instance fails with `could not find a valid modelname` because the model's bins cap at about 100 µm), reads `V_GS` 0.828 V at 1 mA / 0.575 V at 10 µA (`typical`, 27 °C) and 1.025 V / 0.799 V (`ss`, −40 °C). Reproduce with `sim/probes/headroom_vgs.sh typical 27 1e-3 w=100u l=0.6u m=4` (and `ss -40`, `10e-6`). `V_GS` depends on the realized geometry — `w=25u l=0.6u nf=4 m=4` reads 0.998 V at 1 mA, typical — so the probe's instance parameters are part of the figure. At 1 mA and `ss`, −40 °C, this alternate geometry reads 1.193499 V. At the 4.5 V rail its headroom above the 1.0 V reference is `4.5 − 1.193499 − 1.0 = 2.306501 V`. The primary geometry reads 1.024508 V there, leaving 2.475492 V.
- In-repo: `sim/harness/corners.py` defines the ± 10 % supply axis and the five MOS corners the accuracy bound is graded over.

## Verification

`tb_threshold` (target-spec row 2) sweeps the photocurrent at `SENSE` up past the trip and back down at every grid point and programmed setting. Record `I_rise`, the falling trip `I_fall`, `V_R` and the realized `V_ref`. For the target, use deterministic and paired global-only/global-plus-mismatch runs to report all three factors against their allocations. Check `I_rise` and `I_rise − I_fall` against the **active** limits: for the target, `I_rise` within ± 25 % of `I_set` and `I_rise − I_fall ≥ 0.30 × I_set`; if the fallback above is activated, the range is 50 µA – 250 µA with `I_rise` within ± 35 % and `I_rise − I_fall ≥ 0.15 × I_set` (and the ± 15 % stretch accuracy only when pursued). The range endpoints swept are 10 µA and 1 mA for the target, and 50 µA and 250 µA under the fallback.

Use the nominal external resistance in the deterministic and Monte Carlo runs. External resistor tolerance belongs to the board's error budget. For both active endpoints, follow [Statistical verification](../target-spec.md#statistical-verification).

1. At each of the five fixed corners, select the supply/temperature points with the smallest margins to the active limits. Run ≥ 300 distinct seeds per selected point with the corner's normal sections, `sw_stat_global=0` and `sw_stat_mismatch=1`. Check the matched-device difference varies in each corner.
2. At each distinct selected supply/temperature pair, run ≥ 300 joint draws from the statistical sections. For the target factor budget, replay each draw in the same deck with only local mismatch disabled. Record and compare the realized global parameters affecting the reference and transfer (including `nfet_06v0_vth0` and any internal resistor's sheet draw). Accept the pair for `M_local` only when the globals match. If switching mismatch changes the globals, replay the saved global values explicitly and verify equality before taking the ratio.
3. Apply the active accuracy and hysteresis limits to every fixed-corner mismatch and joint draw. Report seed list, count, pass fraction, worst rising-trip error and minimum hysteresis separately for each population and condition. All draws must pass.

For the **deterministic negative control**, use a nominal testbench fixture at 5 V and 27 °C with a programmed setting at an active range endpoint. Confirm the unskewed fixture passes and its measured rising trip equals `I_set`. Skew the mirror transfer so the measured trip is `1.50 × I_set`. Confirm the control is above the active upper limit (1.25× target, 1.35× fallback or 1.15× stretch) and require the same accuracy checker to report a failure. For one modeled population at one condition, 300 independent passes give a one-sided 95 % binomial lower bound of about 99 % on its pass probability.

**Departure from the sibling precedent.** The sky130-droop-detector DR-002 grades its untrimmed threshold-accuracy row as a 3σ bound of corner-plus-mismatch Monte Carlo at N ≥ 300 per corner (about 99.87 % one-sided under a Gaussian assumption). This record uses all-300-pass instead, deliberately: it makes no distribution assumption about the tail of a ratio of two resistor and mirror terms, and it fails on a single outlier rather than letting a fitted σ absorb it. The cost is a weaker statistical claim (about 99 % at 95 % confidence, not 99.87 %). To keep the two comparable, `tb_threshold` also records the sample mean and σ of the trip error per population and reports whether mean ± 3σ lies inside the limits; that figure is reported, not a pass criterion.

## Consequences

- Threshold range, accuracy and hysteresis are graded with one testbench, so a fallback activation moves all three together.
- The response-time row ([0003](0003-speed.md)) uses the measured rising trip `I_rise` for the same setting and grid point.

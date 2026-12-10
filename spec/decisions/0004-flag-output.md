# 0004 — Flag output

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the flag output's polarity and drive type, and how its pulse width is programmed.
- **Grades:** target-spec.md row 4 (Flag output).

## Context

The flag is the part's entire output contract: polarity and drive type decide how the system around it wires the alarm line, and the pulse width decides how long the system has to react to a single event — long enough to be seen by slow supervision logic, short enough to allow re-arming.

## Options considered

1. **Active-low, open-drain** — the part pulls the line low for the event pulse; the system provides the pull-up.
2. **Push-pull CMOS output, active-high** — stronger drive, no external pull-up, but fixed polarity and a hard rail-to-rail contract at the pin.
3. **Active-low open-drain with an internal current-source pull-up** — fewer external parts, but the pull-up then sits inside the standby budget and the wired-line use below is lost.

## Choice

Option 1, confirmed from the DRAFT table: **active-low, open-drain output (external pull-up), pulse width set by one external capacitor**.

- Active-low open-drain lets several detectors share one wired alarm line — any detector can pull it low — and leaves polarity inversion to the system.
- With a 10 kΩ pull-up to the common supply and a 10 pF total load at `FLAG`, require `V_OL ≤ 1.0 V` over 4.5–5.5 V and −40 °C to +125 °C. The receiver levels are `V_IL = 0.3 × VDD` and `V_IH = 0.7 × VDD`.
- **Flag contract (review finding, market).** `V_OL ≤ 1.0 V` at the 0.35 – 0.45 mA drawn by the 10 kΩ pull-up is about a 2.2 – 2.9 kΩ pull-down resistance, several times what comparable open-drain parts guarantee, and 1.0 V exceeds a 3.3 V receiver's `V_IL` (0.3 × 3.3 V = 0.99 V). The stated contract is therefore **a 5 V-class receiver on a pull-up to the part's own VDD**; the wired-OR sharing above applies among detectors on that one supply, and mixed-supply (3.3 V receiver) use is outside this row's guarantee. Tightening `V_OL` or the sink current is a separate decision record, not made here.
- **Nominal width span 10 µs – 10 ms**, set by one external capacitor on the timing pin `CSET`. The programmed capacitance `C_total` is the total seen at `CSET`: the external component plus on-chip pin, pad and ESD capacitance and any package, board and fixture capacitance. Select the external part to reach each total-capacitance endpoint, 10 pF and 10 nF, with the parasitic budget included. **Pad budget at the 10 pF endpoint:** the pinned `gf180mcu_fd_io` Liberty files list `PAD` pin capacitance, in `tt_025C_5v00`, of 2.79 pF (`bi_t`), 2.96 pF (`in_s`) and 3.34 pF (`bi_24t`, the largest at 5 V); in `ss_125C_4v50`, `in_s` reads about 3.08 pF and `bi_24t` 3.46 pF. A standard pad cell therefore consumes about 3 pF, and up to 3.46 pF for the worst pad, of the 10 pF total before any package, board or external part. The 10 µs nominal is reachable only if everything else at `CSET` totals about 6.5 pF or less on the worst pad (about 7 pF on a typical one); the realized pad cell, and a bare-pin alternative, is chosen by the design and checked by `tb_flag`'s capacitance budget. A miss here is an endpoint miss under Fallback (100 µs – 1 ms).
- The nominal width is `C_total × ΔV_timing,nom / I_timing,nom`, using a 1.0 V nominal swing between the timing node's start and stop levels and a 1 µA nominal stretch current. The same reference values apply at every grid point. This gives 10 µs at 10 pF and 10 ms at 10 nF.
- **Reference.** The 1.0 V swing and the 1 µA current are both derived from the same fixed internal 1.0 V reference that defines the threshold ([0002](0002-threshold.md)). The swing is that reference, and the current is that reference across the internal timing resistance `R_int` (nominal 1 MΩ). They are deliberately not referenced to a MOS threshold voltage — `nfet_06v0_vth0` alone spans −0.1298 V (`ff`) to +0.1193 V (`ss`) in the pinned library, enough to move a threshold-referenced 1 µA by more than the ± 30 % budget on its own. Because both come from the same reference, the nominal width reduces to `t = C_total · V_ref / (V_ref / R_int) = R_int · C_total`. The reference's own spread cancels to first order and only its tracking error between the swing and the current survives (the same spread does reach row 2's accuracy at unity gain, where `I_set = V_ref / R_set` has no cancelling partner, [0002](0002-threshold.md)). The timing resistance is the largest width-error allocation.
- **Timing resistance.** Using the pinned library’s sheet spread and `tc1`/`tc2` at −40, 27 and 125 °C, an uncompensated `R_int` gives +28.6 % / −25.5 % for `ppolyf_u_1k_6p0` (1000 ± 200 Ω/sq), +34.9 % / −30.4 % for `ppolyf_u_2k_6p0` and +40.5 % / −34.7 % for `ppolyf_u_3k`. Even the 1k family exceeds its 24-point allocation. A single `ppolyf_u_1k_6p0` cannot be compensated by geometry: `r_tc1`, `r_tc2` are model constants, so its temperature factor is identical for every width and length. The compensation is therefore a **series pair with opposite temperature coefficients**: a `ppolyf_u_1k_6p0` (`tc1 < 0`) in series with a `pplus_u` p+ diffusion resistor (`r_tc1 = +1.375e-3`, `r_tc2 = 1e-6`, `rsh` 185 Ω/sq typical, 145–225 Ω/sq across `res_ff`/`res_ss`). Sizing the two so the first-order terms cancel puts about 0.59 MΩ in poly and 0.41 MΩ in p+ at 25 °C. This removes the temperature term only; the ± 20 % sheet spread is common to both elements and stays.
- **Model-backed estimate** (`sim/probes/rint_series.sh`, single-operating-point `ngspice -b` probes at a forced 1 µA on the pinned library; no grid, no statistical draw). Both resistors 2 µm wide, poly 1170 µm long, `pplus_u` 4410 µm long. `R` in kΩ:

  | `res` section | −40 °C | 27 °C | 125 °C | Worst vs 1 MΩ |
  |---|---|---|---|---|
  | `res_typical` | 1020.3 | 1013.4 | 1034.4 | +3.4 % |
  | `res_ss` | 1230.5 | 1222.9 | 1248.9 | +24.9 % |
  | `res_ff` | 810.0 | 804.0 | 819.7 | −19.6 % |

  Trimming the lengths so `res_typical`/27 °C reads 1.000 MΩ scales every entry by 0.987, giving about +23.3 % / −20.6 % worst case, inside the 24-point resistance allocation below with only about 0.7 points left for local and bias effects. The temperature term falls from +7.2 % / −6.9 % to +2.1 % / +0.7 % (typical section, relative to 27 °C). Combined geometry is about 0.002 mm² of poly plus 0.009 mm² of p+ resistor, inside row 9's budget by layout check.
- **Statistical sheet spread.** The operating-point estimate uses deterministic resistor sections. The `tb_flag` joint samples use `res_statistical` to exercise global sheet variation of both resistors.
- **Voltage coefficient and local spread.** The pinned `pplus_u` uses `r_vc1 = r_vc2 = 0` and defaults to `mis_r=0`. The pinned poly model has no instance-local mismatch term. Before claiming the 24-point resistance allocation, obtain a characterized `pplus_u` voltage-coefficient bound over the timing voltage and well-bias ranges, and a separate local-spread bound for the compensated pair. A geometry-specific mismatch model can supply the local-spread bound. Exercise the bounds in `tb_flag` as specified below.
- **Disposition of an `R_int` miss (review finding, engineering).** The trimmed estimate leaves only about 0.7 of the 24 points for the uncharacterized `pplus_u` voltage coefficient and local spread, and the fallback range does not relieve this term. If those contributions, once characterized or measured by `tb_flag`, push the resistance share past 24 points, the width row fails verification at its target and the miss is recorded as evidence, not absorbed. The only sanctioned responses are a different compensated construction (re-verified) or a new decision record that reallocates the 30 points or changes the accuracy; neither is available by activating the 100 µs – 1 ms fallback, and the width tolerance is never relaxed silently.
- **Resistor-junction leakage and breakdown.** The grounded-well resistance estimate covers terminal drop at 1 µA. For the VDD-tied well, use the characterized leakage bound in the width check and qualify the physical junction separately as described in [decision 0007](0007-supply-domain.md).

- **Width accuracy ± 30 %** compares the contiguous time guaranteed low at the receiver at each endpoint to its fixed nominal. The tolerance includes the effects of the actual timing swing, current, capacitance and output loading over the grid. The 10 µs – 10 ms span describes the programmable nominals. The width tolerance determines pass or fail.
- **Stretch:** width accuracy ± 15 % of the same nominal-width reference over the default grid — a chosen bound, graded by the same endpoint measurements when pursued.

**Allocation rationale (review finding, engineering).** The pad-cell `PAD` capacitance alone moves from 2.845 pF (`in_s`, `ff_n40C_5v50`) to 3.087 pF (`ss_125C_4v50`), a 0.242 pF spread, i.e. ±1.21 points of the 10 pF endpoint about its midpoint, or ±1.49 points at `r = 1.23`. The earlier 2-point share left about 0.05 pF for the external part, package and board, which no real part meets. The target is therefore split 24 / 4 / 2: the resistance share still clears the model-backed +23.3 % / −20.6 % estimate with 0.7 points, the capacitance share leaves about 2.5 points (about 0.2 pF at `r ≈ 1.24`) for external, package and board tolerance after the pad spread, and the receiver-error share is unchanged. The 10 pF endpoint is set about the pad cell's mid-range capacitance. A realized `CSET` structure that cannot hold the 4-point share at 10 pF is an endpoint miss under Fallback (100 µs – 1 ms), not a reason to widen the share. The 30-point sum is unchanged, so no ratified width tolerance moves.

Allocate the ± 30 % target in **percentage points of the fixed nominal width**. For each sample let `W₀ = (1 MΩ) × C_nom`, with `C_nom` the programmed endpoint total. Measure `r = R_int / (1 MΩ)` for the compensated timing resistance at operating bias, `c = C_total / C_nom` for the realized total capacitance, and `W` at the receiver. Grade these signed contributions in this order.

| Contribution to `W/W₀ − 1` | Allowed magnitude | Measurement |
|---|---|---|
| `r − 1` | 24 percentage points | Effective timing resistance, including process, temperature and local spread |
| `r × (c − 1)` | 4 percentage points | Capacitance error at that sample’s resistance, including the resistance–capacitance cross term |
| `W/W₀ − r × c` | 2 percentage points | Remaining receiver-width error, including swing/current tracking, comparator offset and output delays at that sample’s resistance and capacitance |

The contributions sum exactly to `W/W₀ − 1`, including interactions. For example, `r = 1.24` and `c = 1.04` use 4.96 points for capacitance alone and fail its allocation. Check the three allocations and the measured end-to-end width. At 10 µs the target admits 7–13 µs inclusive.

## Fallback

Narrow the width range to **100 µs – 1 ms** if the ± 30 % width bound cannot hold at both endpoints across the grid *because of an endpoint-dependent error term*. Activating the fallback is a new decision record.

The timing-resistance error is independent of the programmed width. For example, the uncompensated 1k family's +28.6 % corner contributes +28.6 percentage points at both fallback endpoints, exceeding its 24-point share. The narrower range can relieve a fixed parasitic capacitance at the low endpoint and fixed delays relative to the programmed width. A miss in the resistance allocation calls for a different compensated construction or a separate accuracy decision.

## Evidence (PDK sources accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD` at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the `pdk_version` pin in `sim/toolchain.json`; every figure from `sim/probes/` is produced only against that revision, which the probes check): the 6.0 V MOS families (`nfet_06v0`/`pfet_06v0`, `sm141064.ngspice` lines 130–132) provide the open-drain device at the 5 V rail; the pad/IO library (`libs.ref/gf180mcu_fd_io`) provides the pin structure.
- Any internal stretch capacitor required by the stretch topology uses the PDK's MIM capacitor models (`libs.tech/ngspice/sm141064_mim.ngspice`, `cap_mim_*` subcircuits); the width-setting capacitor itself is external, exactly like the threshold row's resistor.
- The 1 µA nominal stretch current sits two to three orders below the standby budget at the minimum threshold setting (500 µA target, 100 µA stretch). [Decision 0008](0008-standby-current.md) specifies the setting-dependent budget.
- [TI SN74LVC1G04 recommended operating conditions, §5.3](https://www.ti.com/document-viewer/SN74LVC1G04/datasheet/GUID-AD4B0D6D-F614-41A3-9715-430BF8CD26E8), accessed 2026-12-07. At a common 4.5–5.5 V supply the receiver specifies `V_IL(max) = 0.3 × VCC` and `V_IH(min) = 0.7 × VCC`. The 1.0 V low limit leaves at least 0.35 V of input-low margin over that supply range.
- **Statistical model (pinned PDK, checked 2026-12-07).** In `sm141064.ngspice`, `res_statistical` draws the global sheet terms `mc_rsh_pplus_u_temp` with `agauss(0,10.055,3)` and `mc_rsh_ppolyf_u_1k_6p0_temp` with `agauss(0,51.894,3)` (lines 47078 and 47087). Each subcircuit applies its sheet term with `res_mc_skew × sw_stat_global`. The draws are shared across instances of the respective device. Two identical 2 µm × 2000 µm poly resistors at 1 µA and 27 °C gave equal drops within 1 nV for seeds 31, 53 and 79. Their common voltage varied with global variation on and stayed at 1.013212 V with only mismatch on. The deterministic sheet corners and the statistical sheet draws are separate tests.

## Verification

With the pull-down held on and the specified load connected, verify settled `V_OL ≤ 1.0 V`. At this limit the 10 kΩ pull-up draws 0.35–0.45 mA across the supply range. In the transient, also verify that the pulse reaches 1.0 V or below.

Use a 10 kΩ external pull-up from `FLAG` to VDD and a 10 pF total capacitive load at `FLAG`, including pin, receiver and fixture capacitance. The output load is separate from the timing capacitance at `CSET`. Start with `FLAG ≥ V_IH`. Time assertion at the falling crossing of `V_IL` and measure the contiguous low width through the next rising crossing of `V_IL`. Require `FLAG` to return to `V_IH` on release. Use the supply at the crossing to calculate each receiver level. An excursion that crosses half the supply but never reaches `V_IL` fails.

`tb_flag` (target-spec row 4) measures those widths at the two endpoint total timing capacitances of the **active** range at every grid point: 10 pF and 10 nF for the target (nominals 10 µs and 10 ms), 100 pF and 1 nF under the 100 µs – 1 ms fallback (nominal `R_int × C_total`, 1 MΩ × C_total). At each endpoint and each distinct supply/temperature pair selected by the least deterministic margins, run ≥ 300 joint samples under [Statistical verification](../target-spec.md#statistical-verification). Check the output levels and active width tolerance in every sample (± 30 % for target or fallback, ± 15 % for stretch). Record the seeds, sample count, pass fraction, worst width error and signed budget contributions.

Report the voltage-coefficient and local-spread contributions as unverified until characterized bounds exist. Exercise both extremes of each bound together with the modeled spread, or use the characterized local mismatch model for the local term. Include the junction leakage bound at the qualified VDD well bias from [decision 0007](0007-supply-domain.md) in the width check. If the combined effects exceed the 24-point allocation, use a different compensated construction, revise the allocation by decision record or make a separate accuracy decision.

For the deterministic negative control, start with a passing nominal fixture at 5 V and 27 °C and one active capacitance endpoint. Confirm the measured logic-low width equals that endpoint’s fixed nominal. Increase `R_int` until the measured logic-low width is 1.40× the fixed nominal. Confirm the measured width exceeds the active upper limit and require the same width checker to report a failure. Include estimated parasitics in pre-layout runs and extracted or fixture values when available. Record the capacitance and load budgets. An endpoint that the parasitics alone exceed is a missed endpoint. Grade against the active tolerance of the corresponding fixed nominal width.

## Consequences

- Response time ([0003](0003-speed.md)), built-in test ([0005](0005-built-in-test.md)) and immunity ([0006](0006-immunity.md)) use this pull-up, load and assertion level. During startup, [0006](0006-immunity.md) also observes the output device directly.

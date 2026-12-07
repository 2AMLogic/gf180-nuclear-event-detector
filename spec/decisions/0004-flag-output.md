# 0004 — Flag output

- **Date:** 2026-11-19
- **Status:** proposed (flips to `RATIFIED` in the carrying PR, after the two independent reviews — see [target-spec.md](../target-spec.md))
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
- **Nominal width span 10 µs – 10 ms**, set by one external capacitor on the timing pin `CSET`. The programmed capacitance `C_total` is the total seen at `CSET`: the external component plus on-chip pin, pad and ESD capacitance and any package, board and fixture capacitance. Select the external part to reach each total-capacitance endpoint, 10 pF and 10 nF, with the parasitic budget included.
- The nominal width is `C_total × ΔV_timing,nom / I_timing,nom`, using a 1.0 V nominal swing between the timing node's start and stop levels and a 1 µA nominal stretch current. The same reference values apply at every grid point. This gives 10 µs at 10 pF and 10 ms at 10 nF.
- **Reference.** The 1.0 V swing and the 1 µA current are both derived from the same fixed internal 1.0 V reference that defines the threshold ([0002](0002-threshold.md)): the swing is that reference, and the current is that reference across an internal 6.0 V-area poly resistor `R_int` (nominal 1 MΩ). They are deliberately not referenced to a MOS threshold voltage — `nfet_06v0_vth0` alone spans −0.1298 V (`ff`) to +0.1193 V (`ss`) in the pinned library, enough to move a threshold-referenced 1 µA by more than the ± 30 % budget on its own. Because both come from the same reference, the nominal width reduces to `t = C_total · V_ref / (V_ref / R_int) = R_int · C_total`: the reference's own spread cancels to first order and only its tracking error between the swing and the current survives (the same spread does reach row 2's accuracy at unity gain, where `I_set = V_ref / R_set` has no cancelling partner, [0002](0002-threshold.md)). The width tolerance is therefore dominated by `R_int`, not the reference. Measured from the pinned library's `.subckt` and `.lib res_*` parameters over the default grid's −40 / 27 / 125 °C and the process sections (sheet spread and `tc1`/`tc2` only, no mismatch, parasitics or offset), an uncompensated `R_int` gives a worst width error of +28.6 % / −25.5 % for `ppolyf_u_1k_6p0` (sheet 1000 ± 200 Ω/sq), +34.9 % / −30.4 % for `ppolyf_u_2k_6p0` and +40.5 % / −34.7 % for `ppolyf_u_3k`, so only the first leaves any room and none of them fits uncompensated once mismatch is added (the 1k family's 3σ sheet mismatch adds about 5.2 %, giving +35.3 % / −29.4 %). The family is `ppolyf_u_1k_6p0`, and the construction is a current reference whose temperature coefficient is compensated (for example a series/parallel combination of resistor families of opposite sign,); the realization is design, not specified here. `tb_flag` grades each term against this sub-budget of the ± 30 %: `R_int` process, temperature and mismatch ± 26 %, swing/current tracking and timing-comparator offset ± 2 %, `C_total` spread ± 2 %. The `R_int` share is only 0.8 point above the 1k family's 20 % sheet spread plus 5.2 % mismatch, so the temperature coefficient must be compensated to nearly zero residual, and `tb_flag` records the width error with each term separated where the testbench can isolate it. The ± 30 % is not changed; if no construction available in this PDK meets the `R_int` share, that is recorded as a decision with the fallback below, not met by widening the bound.
- **Width accuracy ± 30 %** compares the contiguous time guaranteed low at the receiver at each endpoint to its fixed nominal. The tolerance includes the effects of the actual timing swing, current, capacitance and output loading over the grid. The 10 µs – 10 ms span describes the programmable nominals. The width tolerance determines pass or fail.
- **Stretch:** width accuracy ± 15 % of the same nominal-width reference over the default grid — a chosen bound, graded by the same endpoint measurements when pursued.

## Fallback

Narrow the width range to **100 µs – 1 ms** if the ± 30 % width bound cannot hold at both endpoints across the grid *because of an endpoint-dependent error term*. Activating the fallback is a new decision record.

**What the fallback does and does not cover.** Width is `R_int × C_total`, so the `R_int` share (process, temperature, mismatch, ± 26 %) is nominal-independent: the +35.3 % uncompensated 1k example gives 135.3 µs and 1.353 ms at the fallback endpoints, both still outside ± 30 %. The range fallback relieves only the terms that scale with the endpoint: the parasitic share of `C_total` (a fixed pin and fixture capacitance weighs less at 100 pF than at 10 pF) and fixed delays (flag and comparator delay against the width). It does not relieve the `R_int` term, the swing/current tracking or comparator offset. A miss in the `R_int` term is recorded by `tb_flag` with the terms separated, and is answered by its own decision record (a different compensated construction, or a separately ratified accuracy target); the ± 30 % overall target is not changed by this record, and the range fallback is not activated for a miss it cannot fix.

## Evidence (PDK sources accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`: the 6.0 V MOS families (`nfet_06v0`/`pfet_06v0`, `sm141064.ngspice` lines 130–132) provide the open-drain device at the 5 V rail; the pad/IO library (`libs.ref/gf180mcu_fd_io`) provides the pin structure.
- Any internal stretch capacitor required by the stretch topology uses the PDK's MIM capacitor models (`libs.tech/ngspice/sm141064_mim.ngspice`, `cap_mim_*` subcircuits); the width-setting capacitor itself is external, exactly like the threshold row's resistor.
- The 1 µA nominal stretch current sits two to three orders below the standby budget (record [0008](0008-standby-current.md): ≤ 500 µA, stretch ≤ 100 µA), so the stretch branch is comfortably inside the inactive-state budget while not asserting.
- [TI SN74LVC1G04 recommended operating conditions, §5.3](https://www.ti.com/document-viewer/SN74LVC1G04/datasheet/GUID-AD4B0D6D-F614-41A3-9715-430BF8CD26E8), accessed 2026-12-07. At a common 4.5–5.5 V supply the receiver specifies `V_IL(max) = 0.3 × VCC` and `V_IH(min) = 0.7 × VCC`. The 1.0 V low limit leaves at least 0.35 V of input-low margin over that supply range.

## Verification

With the pull-down held on and the specified load connected, verify settled `V_OL ≤ 1.0 V`. At this limit the 10 kΩ pull-up draws 0.35–0.45 mA across the supply range. In the transient, also verify that the pulse reaches 1.0 V or below.

Use a 10 kΩ external pull-up from `FLAG` to VDD and a 10 pF total capacitive load at `FLAG`, including pin, receiver and fixture capacitance. The output load is separate from the timing capacitance at `CSET`. Start with `FLAG ≥ V_IH`. Time assertion at the falling crossing of `V_IL` and measure the contiguous low width through the next rising crossing of `V_IL`. Require `FLAG` to return to `V_IH` on release. Use the supply at the crossing to calculate each receiver level. An excursion that crosses half the supply but never reaches `V_IL` fails.

`tb_flag` (target-spec row 4) measures those widths at the two endpoint total timing capacitances of the **active** range at every grid point: 10 pF and 10 nF for the target (nominals 10 µs and 10 ms), 100 pF and 1 nF under the 100 µs – 1 ms fallback (nominal `R_int × C_total`, 1 MΩ × C_total). It also runs the statistical term the sub-budget allots to mismatch: at each endpoint, at the grid points with the smallest deterministic margin, at least 300 Monte Carlo samples (`sw_stat_global=1`, `sw_stat_mismatch=1`, fixed recorded seed). Every sample must meet the output-level limits and the active width tolerance (± 30 % for target or fallback, ± 15 % for stretch); record seed, sample count, pass fraction and worst width error, and the `R_int` mismatch share separated from process and temperature where the testbench can isolate it. For the deterministic negative control, start with a passing nominal fixture at 5 V and 27 °C and one active capacitance endpoint. Confirm the measured logic-low width equals that endpoint’s fixed nominal. Increase `R_int` until the measured logic-low width is 1.40× the fixed nominal. Confirm the measured width exceeds the active upper limit and require the same width checker to report a failure. Include estimated parasitics in pre-layout runs and extracted or fixture values when available. Record the capacitance and load budgets. An endpoint that the parasitics alone exceed is a missed endpoint. Grade against the active tolerance of the corresponding fixed nominal width.

## Consequences

- Response time ([0003](0003-speed.md)), built-in test ([0005](0005-built-in-test.md)) and immunity ([0006](0006-immunity.md)) use this pull-up, load and assertion level. During startup, [0006](0006-immunity.md) also observes the output device directly.

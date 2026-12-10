# 0011 — Capture estimate temperature pairing and immunity rationale

- **Date:** 2026-12-10
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** how `g_m` and `C_j` are paired in the response row's charge-margin estimate, which low-current timing target applies once its hot, slow example is paired consistently, and what supports the immunity row's coupled-noise target at the minimum setting.
- **Grades:** target-spec.md rows 3 (Response time) and 6 (Immunity). It sets no target, fallback or stretch value: it corrects derived estimates behind the two rows and withdraws one argument behind row 6.

## Context

The target specification was ratified through PR #6 with two defects in the records behind rows 3 and 6, both found by that PR's engineering review. The "hot, slow example" in [0003](0003-speed.md) divides a sense-node capacitance that uses the 27 °C junction value by a transconductance measured at 125 °C. The "Why the target is still ratified" passage in [0006](0006-immunity.md) justifies the coupled-noise target by an impedance comparison that a single-operating-point check contradicts. The operator ratified the specification at that head (`r34-q53`) and ruled that both are corrected by a follow-up decision record (`r35-q15`). Ratified records are not edited, so this record supersedes the passages quoted below and takes effect when it is ratified.

## Options considered

**A. The 0003 temperature pairing**

1. **Restate the example at one temperature and keep every row 3 value** — pair `g_m` and `C_j` at the same grid point; leave the bound, the criterion and the fallback as ratified.
2. **Propose a higher minimum setting now** — treat the corrected shortfall as grounds to raise the 10 µA end of row 2's range — rejected: a value change is a proposal with evidence, and the only evidence is an estimate of one example topology that [0003](0003-speed.md) already excludes as a candidate.
3. **Activate the 500 ns fallback now** — rejected: the fallback answers a latency miss that `tb_response` measures, and no design or measurement exists.

**B. The 0006 coupled-noise rationale**

1. **Withdraw the impedance argument and carry the target as one that awaits measurement** — state that no estimate in this specification supports the coupled-noise target at the minimum setting, and that `tb_immunity` decides it.
2. **Replace the argument with a supply-to-comparator transfer** — rejected: no input stage, comparator or reference exists yet, so the transfer would be assumed, not shown.
3. **Activate the `f · V_pk` fallback now** — rejected: that fallback answers a false flag that `tb_immunity` records, and bounding the case ahead of a measured miss would relax a ratified value to pre-empt a result.
4. **Keep the passage and add a caveat elsewhere** — rejected: the argument fails on its own figures, and a caveat leaves it standing as the record's reason for expecting the target to be met.

## Choice

A1 and B1. Nothing in this record changes a value in `target-spec.md`.

**Pairing rule.** Where an estimate divides a capacitance by a conductance — `C_sense / g_m` here — both are taken at the same grid point: one MOS corner with its paired diode section, at one temperature, in the two probe calls. A figure meant to bound the grid uses the limiting grid point for both quantities. A probe call copied from an example at another temperature is not a pairing.

**Passages superseded in [0003](0003-speed.md)**, quoted from its "Hot, slow example" and "Input-stage constraint" bullets; the rest of that record stands:

> Use the paired `diode_ss` junction (`gm_cj.sh cj diode_ss 27 diode_nw2ps_06v0 1000`, 124.4 fF at 5 V reverse bias). With the same estimated input capacitance, `C_sense / g_m` is 1.96 ns. The 0.828 ns estimate requires about 154 µS at the typical point and 167 µS at the hot, slow point.

> `w=100u l=0.6u m=10` gives 165.13 µS (about the ceiling), against the roughly 154 – 167 µS the estimate needs for the junction plus a 14 fF input alone.

**Restated examples.** Both use the record's diode-connected `pfet_06v0` (`w=10u l=0.6u`) at a forced 10 µA and its 14 fF estimate of mirror input capacitance, so `C_sense = C_j + 14 fF`; the last column is `(C_j + 14 fF) / 0.828 ns`.

| Example | Both probe calls at | `g_m` | `C_j` | `C_sense / g_m` | `g_m` needed for 0.828 ns |
|---|---|---|---|---|---|
| Typical | `typical` with `diode_typical`, 27 °C | 92.81 µS | 113.1 fF | 1.37 ns | about 154 µS |
| Hot, slow | `ss` with `diode_ss`, 125 °C | 70.66 µS | 127.0 fF | **2.00 ns** | about 170 µS |
| Hot, slow as ratified (not a pairing) | `g_m` at 125 °C, `C_j` at 27 °C | 70.66 µS | 124.4 fF | 1.96 ns | about 167 µS |

- The typical example was already paired at one temperature and is unchanged.
- The hot, slow example as ratified took `C_j` at 27 °C with `g_m` at 125 °C. With both at 125 °C, `C_sense` is 141.0 fF, `C_sense / g_m` is 2.00 ns and the conductance the criterion asks for is about 170 µS. At the 10 µA realized trip the example needs about 4.99 fC against the 2.069 fC available (typical: 3.42 fC).
- At `ss`, 125 °C and 10 µA, the probe gives 165.13 µS for `w=100u l=0.6u m=10` and 173.03 µS for `m=50` at the same width and length. Neither clears the criterion, because gate capacitance grows with multiplicity faster than `g_m`. Using the `pfet_06v0` gate capacitance of about 2.21 fF/µm² (`toxe` 1.56e-8) stated in [0003](0003-speed.md), the geometric oxide estimate `2.21 fF/µm² × W × L × m` follows. It is a geometric estimate of the gate capacitance only, not a modeled terminal capacitance: the capacitance at the tied gate and drain depends on bias and was not measured here, and the junction and routing are not counted.

  | Device | Gate area | Geometric gate `C` (estimate) | `g_m` | Geometric `C / g_m` (estimate) | Multiple of 0.828 ns |
  |---|---|---|---|---|---|
  | `w=100u l=0.6u m=10` | 600 µm² | 1.33 pF | 165.13 µS | 8.0 ns | 9.7 |
  | `w=100u l=0.6u m=50` | 3000 µm² | 6.63 pF | 173.03 µS | 38.3 ns | 46.3 |

  Both geometric estimates are well over the criterion (9.7 and 46.3 times), so 173.03 µS being above the roughly 170 µS of the 10 µm example does not by itself mean the wider device closes capture. Settling the figure at the operating point needs the modeled terminal capacitance of each device from an AC measurement at that bias, which this record does not make. The unsuperseded conclusion of [0003](0003-speed.md) stands: a diode-connected high-side input cannot close `C_sense / g_m ≤ 0.828 ns` at the 10 µA setting at any width.
- The typical example and the typical-corner area stretch in [0003](0003-speed.md) already use a consistent temperature. At 0.1 ns rise and 5 ns decay, the qualifying pulse supplies `0.2069 × I_rise × ns` above trip. Dividing that charge by the excess peak current, `0.25 × I_rise`, gives about 0.828 ns. The common trip-current factor cancels, so the temperature correction leaves this criterion unchanged.

**Which low-current timing target applies.** All of it, unchanged:

| Quantity | After this record |
|---|---|
| Latency bound: ≤ 200 ns from the rising crossing of the realized trip to flag assertion, at every grid point | Target, as ratified |
| Charge-margin criterion `C_sense / g_m ≲ 0.828 ns` for a current-mode input | Design criterion, as ratified |
| Minimum programmed setting, 10 µA | As ratified |
| Fallback: ≤ 500 ns for captured pulses, by a new decision record | Available, not activated |
| Capture failure: a qualifying pulse with no valid flag | Design iteration or a separate pulse-envelope decision, as ratified |

- **Why keep the 200 ns bound?** Both 10 µm diode-connected examples miss the current-mode design criterion at 10 µA (1.37 ns and 2.00 ns against 0.828 ns). Neither example measures flag latency. The 200 ns bound remains the product target for qualifying pulses.
- **How to grade the input.** For a current-mode stage, [0003](0003-speed.md) uses `C_sense / g_eff ≲ 0.828 ns` to size the effective input conductance. It also permits a charge-sensing stage, graded directly on capture and latency. For either topology, `tb_response` determines whether every qualifying pulse produces a valid flag within the bound at the 10 µA minimum. A change to the minimum requires a new decision record against rows 2 and 3.

**Passage superseded in [0006](0006-immunity.md)**, quoted from its "Coupled-noise disposition (gap stated)":

> **Why the target is still ratified (review finding, engineering).** The 3.6 µA peak-to-peak figure assumes the sense node follows the rail, which is the case only for a high-impedance input. Record [0003](0003-speed.md) already requires an input stage with an effective input conductance of about 154 µS or more to meet the response bound at the 10 µA setting. At 10 MHz the 113 fF junction presents about 141 kΩ (1 / (2π · 10 MHz · 113 fF)), against about 6.5 kΩ (1 / 154 µS) at that input, so the input holds `SENSE` roughly 20 × stiffer than the rail and the displacement current mostly returns through the input rather than moving the node past the hysteresis band. The target therefore rests on the achievable case, a row 3 input stage; if the realized input is less conductive than row 3 requires, the estimate above applies and the `f · V_pk` cap is the degradation path. This is a reasoned expectation, not a measurement; `tb_immunity` grades it.

The passage is withdrawn from its first sentence through "the degradation path". Of its last sentence, what stands is that the position is not a measurement and that `tb_immunity` grades it; that is now the whole of the position, and it is no longer a reasoned expectation.

**The probe.** The engineering review of `40d872cb` on PR #6 checked the passage's own figures with one `ngspice -b` run: "a high-side input referenced to VDD with a 6.494 kΩ resistance to SENSE and 113 fF from SENSE to ground", driven with "0.25 V AC at 10 MHz", gave `|V(SENSE)/V(VDD)| = 0.998939` and 1.773 µA peak through the junction (comment 7579175963, 2026-12-10, linked under Evidence). **No script for that check is committed in this repository** (as of `8be94ff`): `sim/probes/` holds `headroom_vgs.sh`, `rint_series.sh` and `gm_cj.sh`, none of which measures the rail-to-sense-node transfer, and no commit on any ref reports either figure. The check was therefore re-run for this record, and the deck below is a reconstruction from the review's description, not the reviewer's file. The deck stays in this record and is not committed under `sim/probes/`, because the issue this record closes names two files; a later record that measures the supply-to-comparator transfer should commit its own testbench. It uses ideal elements only, so it loads no PDK model; its two inputs trace to pinned figures. 113 fF is the primary junction capacitance (`sim/probes/gm_cj.sh cj diode_typical 27 diode_nw2ps_06v0 1000`, 113.1 fF), and 6.494 kΩ is 1 / 154 µS, the conductance estimated for the typical 127.1 fF current-mode example in [0003](0003-speed.md).

```spice
* Rail-referenced mirror input: 6.494k from VDD to SENSE, 113 fF from SENSE to ground.
* The 0 V source in series with the capacitance measures the junction current.
vdd vdd 0 dc 5 ac 0.25
rin vdd sense 6.494k
vm sense sx 0
cj sx 0 113f
.control
ac lin 1 10meg 10meg
let h = mag(v(sense) / v(vdd))
let ij = mag(i(vm))
print h ij
quit
.endc
.end
```

`ngspice -b sense_ripple.sp` (ngspice 47, accessed 2026-12-10) prints:

```
h = 9.989387e-01
ij = 1.773116e-06
```

That is `|V(SENSE)/V(VDD)| = 0.998939` and 1.773 µA peak: the review's two figures, reproduced.

**What the probe establishes.**

- In this two-element model the rail-to-sense-node transfer is `1 / (1 + jω · R_in · C_j)`, here with `2π · 10 MHz · 6.494 kΩ · 113 fF = 0.0461`. The sense node follows the rail to within about 0.1 %, and the junction carries 99.9 % of the displacement current of the undiminished ripple, `C_j · 2π · f · V_pk = 1.775 µA` peak — the "about 1.8 µA peak" of [0006](0006-immunity.md).
- Here the 6.494 kΩ resistor connects `SENSE` directly to the moving VDD rail. With the junction capacitance tied to ground, lowering that resistance brings the voltage across the junction closer to the full rail ripple. This circuit is a counterexample to the claim in [0006](0006-immunity.md) that low input impedance alone suppresses the ripple.
- In an active input, the rail-to-`SENSE` transfer also depends on how the input’s bias reference moves with VDD. The row 3 current-mode conductance estimate gives no value for that transfer.

**What the probe does not establish.** Whether the flag asserts. The deck contains no mirror, comparator or reference. It says nothing about how the comparator's trip and its reference move with the rail, or how the comparison path responds to a 10 MHz current of 1.77 µA peak against the 7.5 µA lowest realized rising trip and the 3 µA hysteresis band of [0006](0006-immunity.md). No testbench or probe in this repository measures that supply-to-comparator transfer.

**Position after this record.**

- At the 10 µA minimum, the coupled-noise target is ± 0.25 V from 1 kHz to 10 MHz. At 10 MHz the resistor model gives a 1.773 µA peak through 113 fF. Row 6 grades "must not raise the flag", and from the released state the governing condition is the rising trip, at least 7.5 µA: the peak is about 4.2 times below it. Against the 3 µA hysteresis band the 3.55 µA peak-to-peak exceeds the band. The band bounds a different failure mode: ripple riding on a state already near the trip that could chatter, hold or release the flag, rather than raise it from the released state ([0006](0006-immunity.md)). The band comparison is kept as a conservative check, not as row 6's criterion. This comparison describes the probe circuit. The realized detector’s ripple transfer and flag response remain unmeasured.
- The target remains **conditional on measurement**. `tb_immunity` grades false flags on the realized circuit over the specified supply disturbances.
- A coupled-noise false flag at the minimum setting invokes the [0006 fallback decision](0006-immunity.md#fallback). A new decision record may adopt the measured `f · V_pk` ceiling only if it reaches at least 2.1 V·MHz at 113 fF, with that cap scaled by `113 fF / C_j` for a larger junction. A ceiling below the applicable cap requires design iteration.
- **This record claims no immunity.** It reports no pass, no ceiling and no coverage. It records that the previous justification for expecting a pass was wrong, and withdraws it.

## Fallback

Not applicable — this record sets no value, so it has no degraded mode. The fallback paths of [0003](0003-speed.md) and [0006](0006-immunity.md) are unchanged and are not activated here.

## Evidence (public primary sources, accessed 2026-12-10)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD` at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the `pdk_version` pin in `sim/toolchain.json`, which the probe checks before simulating), ngspice 47. One `sim/probes/gm_cj.sh` call per row, each a single operating point, run from the repository root:

| Command | Output |
|---|---|
| `sim/probes/gm_cj.sh gm-pmos typical 27 10e-6 w=10u l=0.6u` | 92.81 (µS) |
| `sim/probes/gm_cj.sh cj diode_typical 27 diode_nw2ps_06v0 1000` | 113.1 (fF) |
| `sim/probes/gm_cj.sh gm-pmos ss 125 10e-6 w=10u l=0.6u` | 70.66 (µS) |
| `sim/probes/gm_cj.sh cj diode_ss 27 diode_nw2ps_06v0 1000` | 124.4 (fF) |
| `sim/probes/gm_cj.sh cj diode_ss 125 diode_nw2ps_06v0 1000 5` | 127.0 (fF) |
| `sim/probes/gm_cj.sh gm-pmos ss 125 10e-6 w=100u l=0.6u m=10` | 165.13 (µS) |
| `sim/probes/gm_cj.sh gm-pmos ss 125 10e-6 w=100u l=0.6u m=50` | 173.03 (µS) |

  Five outputs reproduce values quoted in [0003](0003-speed.md). The 127.0 fF result supplies the hot junction value for the paired example. The `m=50` result checks the claim that 165.13 µS bounds the conductance.
- The rail-to-sense-node probe: deck, command and output under "The probe" above. Its inputs are the 113.1 fF row of that table and 1 / 154 µS = 6.494 kΩ, where 154 µS is 127.1 fF / 0.828 ns, the typical-point requirement of [0003](0003-speed.md).
- In-repo review record of PR #6 (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6), 2026-12-10: the engineering review reporting both findings and the probe's figures (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7579175963); the operator ruling `r34-q53` ratifying the target specification at head `40d872cb` (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7579338979); the operator ruling `r35-q15` asking for these two corrections as a follow-up decision record (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7598780388). The reviews are the source of the findings, not of any value; every figure above was re-derived for this record.
- Search for the probe's script, at `8be94ff`: `ls sim/probes` (three files, none measuring the rail-to-sense-node transfer) and `git log --all -S` for `0.998939`, `1.773` and `6.494` (no commit).

## Verification

- **Pairing and device width.** Run the commands in the evidence table and compare each output with its row. For each paired 10 µm example, recompute `(C_j + 14 fF) / g_m` at the stated temperature.
- **Probe.** Copy the deck under "The probe" to a file and run `ngspice -b` on it: `h` is `9.989387e-01` and `ij` is `1.773116e-06`.
- **Quotations.** Each passage quoted in this record is a verbatim substring of the record or review comment it is attributed to.
- **Rows 3 and 6** are graded by `tb_response` and `tb_immunity` as [0003](0003-speed.md) and [0006](0006-immunity.md) specify. This record adds no measured result and grades nothing itself.
- **Review gate** ([0010](0010-claims.md)): this record states electrical quantities only.

## Consequences

- When the carrying PR merges after engineering and market approval, this record supersedes the hot, slow example in [0003](0003-speed.md) (2.00 ns, about 170 µS) and withdraws the impedance-based justification for the coupled-noise target in [0006](0006-immunity.md).
- Every later estimate that divides a capacitance by a conductance follows the pairing rule above.
- A measured result for row 3 or row 6 is recorded against this record's restated figures, never against the superseded ones.
- `tb_response` tests pulse capture and flag latency. A passing capture test with a steady rail leaves ripple coupling unmeasured. `tb_immunity` tests whether supply disturbances cause a false flag.
- No target, fallback, stretch or verification method changes, so `target-spec.md` and the README target table need no change.

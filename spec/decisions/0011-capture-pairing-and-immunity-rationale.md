# 0011 — Capture estimate temperature pairing and immunity rationale

- **Date:** 2026-12-10
- **Status:** proposed (flips to `RATIFIED` in the carrying PR, after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** how `g_m` and `C_j` are paired in the response row's charge-margin estimate, which low-current timing target applies once its hot, slow example is paired consistently, and what supports the immunity row's coupled-noise target at the minimum setting.
- **Grades:** target-spec.md rows 3 (Response time) and 6 (Immunity). It sets no target, fallback or stretch value: it corrects derived estimates behind the two rows and withdraws one argument behind row 6.

## Context

The target specification was ratified through PR #6 with two defects in the records behind rows 3 and 6, both found by that PR's engineering review. The "hot, slow example" in [0003](0003-speed.md) divides a 125 °C transconductance by a 27 °C junction capacitance. The "Why the target is still ratified" passage in [0006](0006-immunity.md) justifies the coupled-noise target by an impedance comparison that a single-operating-point check contradicts. The operator ratified the specification at that head (`r34-q53`) and ruled that both are corrected by a follow-up decision record (`r35-q15`). Ratified records are not edited, so this record supersedes the passages quoted below and takes effect when it is ratified.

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

> against the roughly 154 – 167 µS the estimate needs for the junction plus a 14 fF input alone.

**Restated examples.** Both use the record's diode-connected `pfet_06v0` (`w=10u l=0.6u`) at a forced 10 µA and its 14 fF estimate of mirror input capacitance, so `C_sense = C_j + 14 fF`; the last column is `(C_j + 14 fF) / 0.828 ns`.

| Example | Both probe calls at | `g_m` | `C_j` | `C_sense / g_m` | `g_m` needed for 0.828 ns |
|---|---|---|---|---|---|
| Typical | `typical` with `diode_typical`, 27 °C | 92.81 µS | 113.1 fF | 1.37 ns | about 154 µS |
| Hot, slow | `ss` with `diode_ss`, 125 °C | 70.66 µS | 127.0 fF | **2.00 ns** | about 170 µS |
| Hot, slow as ratified (not a pairing) | `g_m` at 125 °C, `C_j` at 27 °C | 70.66 µS | 124.4 fF | 1.96 ns | about 167 µS |

- The typical example was already paired at one temperature and is unchanged.
- The hot, slow example as ratified took `C_j` at 27 °C with `g_m` at 125 °C. With both at 125 °C, `C_sense` is 141.0 fF, `C_sense / g_m` is 2.00 ns and the conductance the criterion asks for is about 170 µS. At the 10 µA realized trip the example needs about 4.99 fC against the 2.069 fC available (typical: 3.42 fC).
- The "Input-stage constraint" of [0003](0003-speed.md) compares the width-ceiling `g_m` of 165.13 µS with the conductance the criterion asks for. That range is about 154 – 170 µS, so the hot, slow requirement exceeds the ceiling by 5.2 µS, not the 2.0 µS the ratified range gives. Its conclusion — a diode-connected high-side input cannot close the criterion at the 10 µA setting at any width — is unchanged. Its minimum of `C_sense / g_m` over width (about 1.25 – 1.4 ns) moves by under 0.04 ns: the 125 °C junction adds 2.6 fF at every width, divided at the minimum by a `g_m` above 70.66 µS, because a width at or below 70.66 µS carries no more gate capacitance than the 10 µm device and sits at 1.76 ns or worse.
- The other `g_m` / `C_j` figures of [0003](0003-speed.md) pair at one temperature already (the typical example; the area stretch at the typical diode corner) and are unchanged. The 0.828 ns criterion itself is unaffected: it is the ratio of two charge figures of the pulse shape, `I_rise` cancels, and no device quantity enters it.

**Which low-current timing target applies.** All of it, unchanged:

| Quantity | After this record |
|---|---|
| Latency bound: ≤ 200 ns from the rising crossing of the realized trip to flag assertion, at every grid point | Target, as ratified |
| Charge-margin criterion `C_sense / g_m ≲ 0.828 ns` for a current-mode input | Design criterion, as ratified |
| Minimum programmed setting, 10 µA | As ratified |
| Fallback: ≤ 500 ns for captured pulses, by a new decision record | Available, not activated |
| Capture failure: a qualifying pulse with no valid flag | Design iteration or a separate pulse-envelope decision, as ratified |

- **Why no value changes.** The correction moves the hot, slow estimate by about 2 % (1.96 → 2.00 ns; 167 → 170 µS) and moves no conclusion of [0003](0003-speed.md): both examples miss the criterion at the 10 µA setting (1.37 ns and 2.00 ns against 0.828 ns), and that record already requires an input stage with an effective input conductance above the diode-connected `g_m`. The latency bound is a product choice that no estimate of this example supports or undermines.
- **What is supported, and what awaits evidence.** Nothing in this specification supports the 10 µA timing target beyond the estimate: at 10 µA it is a target to be met, not a result. Whether a row 3 input stage closes the criterion at 10 µA, whether the minimum setting has to rise (a new decision record against rows 2 and 3), or whether the 500 ns fallback applies is decided by `tb_response`, as [0003](0003-speed.md) already states. The corrected estimate sharpens that open question; it does not answer it.

**Passage superseded in [0006](0006-immunity.md)**, quoted from its "Coupled-noise disposition (gap stated)":

> **Why the target is still ratified (review finding, engineering).** The 3.6 µA peak-to-peak figure assumes the sense node follows the rail, which is the case only for a high-impedance input. Record [0003](0003-speed.md) already requires an input stage with an effective input conductance of about 154 µS or more to meet the response bound at the 10 µA setting. At 10 MHz the 113 fF junction presents about 141 kΩ (1 / (2π · 10 MHz · 113 fF)), against about 6.5 kΩ (1 / 154 µS) at that input, so the input holds `SENSE` roughly 20 × stiffer than the rail and the displacement current mostly returns through the input rather than moving the node past the hysteresis band. The target therefore rests on the achievable case, a row 3 input stage; if the realized input is less conductive than row 3 requires, the estimate above applies and the `f · V_pk` cap is the degradation path. This is a reasoned expectation, not a measurement; `tb_immunity` grades it.

The passage is withdrawn from its first sentence through "the degradation path". Of its last sentence, what stands is that the position is not a measurement and that `tb_immunity` grades it; that is now the whole of the position, and it is no longer a reasoned expectation.

**The probe.** The engineering review of `40d872cb` on PR #6 checked the passage's own figures with one `ngspice -b` run: "a high-side input referenced to VDD with a 6.494 kΩ resistance to SENSE and 113 fF from SENSE to ground", driven with "0.25 V AC at 10 MHz", gave `|V(SENSE)/V(VDD)| = 0.998939` and 1.773 µA peak through the junction (comment 7579175963, 2026-12-10, linked under Evidence). **No script for that check is committed in this repository** (as of `8be94ff`): `sim/probes/` holds `headroom_vgs.sh`, `rint_series.sh` and `gm_cj.sh`, none of which measures the rail-to-sense-node transfer, and no commit on any ref reports either figure. The check was therefore re-run for this record, and the deck below is a reconstruction from the review's description, not the reviewer's file. It uses ideal elements only, so it loads no PDK model; its two inputs trace to pinned figures. 113 fF is the primary junction capacitance (`sim/probes/gm_cj.sh cj diode_typical 27 diode_nw2ps_06v0 1000`, 113.1 fF), and 6.494 kΩ is 1 / 154 µS, the conductance [0003](0003-speed.md) asks for at the typical point.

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
- A conductance from the rail to `SENSE` holds the sense node at a fixed offset from the **rail**. The junction's other terminal is ground, so the rail ripple appears across the junction and the displacement current is supplied through the input. The lower the input's impedance, the more closely the node follows the rail and the more completely it carries that current. The superseded passage read the 20 × ratio the other way, as a margin by which the node is held still; it is a margin by which the node follows the rail. Its premise, that only a high-impedance input lets the sense node follow the rail, is inverted.
- The displacement-current estimate of [0006](0006-immunity.md) — 1.8 µA peak, 3.6 µA peak-to-peak, at the primary 113 fF — therefore applies to the input that row 3 requires, not only to a less conductive one. By the topology [0001](0001-sensing-element.md) fixes, a current drawn from `SENSE` to ground is supplied through the mirror input whether it is photocurrent or junction displacement current, so the input does not separate the two.

**What the probe does not establish.** Whether the flag rises. The deck contains no mirror, comparator or reference. It says nothing about how the comparator's trip and its reference move with the rail, or how the comparison path responds to a 10 MHz current of 1.77 µA peak against the 7.5 µA lowest realized rising trip and the 3 µA hysteresis band of [0006](0006-immunity.md). No testbench or probe in this repository measures that supply-to-comparator transfer.

**Position after this record.**

- The coupled-noise target at the minimum setting (± 0.25 V, 1 kHz – 10 MHz, at 10 µA) **is a target without a supporting estimate.** No argument in this specification shows it is met, and none shows it is missed. On the figures of [0006](0006-immunity.md) the displacement current exceeds the hysteresis band, and the condition that record attached to the comparison — the sense node following the rail — holds for the rail-referenced input row 3 requires. That is an estimate, not a false flag.
- The target is **conditional on measurement**: `tb_immunity` decides it. Until a testbench bounds the supply-to-comparator transfer of a realized input, comparator and reference, the specification carries the target as ratified and unverified.
- The fallbacks of [0006](0006-immunity.md) are unchanged and not activated. A false flag that `tb_immunity` records goes to the `f · V_pk ≤ 2.1 V·MHz` fallback through a new decision record, at the measured ceiling.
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

  The five outputs quoted in [0003](0003-speed.md) equal that record's figures. The sixth, the same junction at 125 °C, is the value its hot, slow example was missing.
- The rail-to-sense-node probe: deck, command and output under "The probe" above. Its inputs are the 113.1 fF row of that table and 1 / 154 µS = 6.494 kΩ, where 154 µS is 127.1 fF / 0.828 ns, the typical-point requirement of [0003](0003-speed.md).
- In-repo review record of PR #6 (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6), 2026-12-10: the engineering review reporting both findings and the probe's figures (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7579175963); the operator ruling `r34-q53` ratifying the target specification at head `40d872cb` (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7579338979); the operator ruling `r35-q15` asking for these two corrections as a follow-up decision record (https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/6#issuecomment-7598780388). The reviews are the source of the findings, not of any value; every figure above was re-derived for this record.
- Search for the probe's script, at `8be94ff`: `ls sim/probes` (three files, none measuring the rail-to-sense-node transfer) and `git log --all -S` for `0.998939`, `1.773` and `6.494` (no commit).

## Verification

- **Pairing.** Reproduce the table under Evidence with the six commands; each prints the listed value. Recompute `C_sense / g_m` as `(C_j + 14 fF) / g_m` at one temperature per example.
- **Probe.** Copy the deck under "The probe" to a file and run `ngspice -b` on it: `h` is `9.989387e-01` and `ij` is `1.773116e-06`.
- **Quotations.** Each passage quoted in this record is a verbatim substring of the record or review comment it is attributed to.
- **Rows 3 and 6** are graded by `tb_response` and `tb_immunity` as [0003](0003-speed.md) and [0006](0006-immunity.md) specify. This record adds no measured result and grades nothing itself.
- **Review gate** ([0010](0010-claims.md)): this record states electrical quantities only.

## Consequences

- On ratification, the hot, slow example of row 3 is the one in this record (2.00 ns, about 170 µS), and the withdrawn passage of [0006](0006-immunity.md) is no longer read as that record's reason. Until then the ratified text stands and this record is a proposal.
- Every later estimate that divides a capacitance by a conductance follows the pairing rule above.
- A measured result for row 3 or row 6 is recorded against this record's restated figures, never against the superseded ones.
- Rows 3 and 6 both rest on an input stage that no probe has characterized. The first design evidence for either row, `tb_response` or `tb_immunity`, is also the first evidence for the other row's input-dependent question.
- No target, fallback, stretch or verification method changes, so `target-spec.md` and the README target table need no change.

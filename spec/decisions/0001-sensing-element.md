# 0001 — Sensing element

- **Date:** 2026-11-19
- **Status:** RATIFIED (flipped in the carrying PR, which merges only after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** which PDK junction senses the photocurrent, its polarity, bias and minimum area, and how the photocurrent pulse is modelled in simulation.
- **Grades:** target-spec.md row 1 (Sensing element).

## Context

The part watches a reverse-biased junction: a fast transient photocurrent through that junction is the event signal, and the spec is written in photocurrent terms. The sensing element must therefore collect as much of the transient as possible per unit layout area, hold a stable reverse bias at the 5 V rail, and be a plain PDK device the layout flow already knows.

## Options considered

1. **Nwell/P-substrate junction, 6.0 V diode family (`diode_nw2ps_06v0`)** — the well/substrate junction, reverse-biased from VDD through the sensing mirror, with the P-substrate at ground.
2. **N+/P-substrate junction, 6.0 V diode family (`diode_nd2ps_06v0`)** — a shallow surface junction on the substrate.
3. **P+/Nwell junction (`diode_pd2nw_06v0`)** — a surface junction inside a well.
4. **Well-internal junctions (`diode_pw2dw`, `diode_dw2ps`) or the Schottky (`sc_diode`)** — structures meant for isolation, double-well design or fast-recovery switching, not junction collection.

## Choice

Option 1, the **Nwell/P-substrate junction (`diode_nw2ps_06v0`)**, junction area ≥ 1,000 µm². The anode (P-substrate) is at ground. The cathode (N-well) is the `SENSE` node, supplied from VDD through the high-side current-mirror input. The mirror presents the current drawn at `SENSE` to the row 2 comparator.

- The deeper well/substrate junction is expected to provide more depletion volume per unit layout area than the shallower candidates. The imposed pulse exercises the electrical sense path.
- The reverse bias is `V(SENSE) = VDD − V_drop`, where `V_drop` is the voltage across the mirror input. At each grid point the junction operates at `0 < V(SENSE) ≤ VDD`. The maximum bias over the grid is therefore at most 5.5 V, below the 14 V modelled breakdown (`bv=14` on the `diode_nw2ps_06v0` card).
- The sense path uses the existing supply and substrate connections with a single bias domain.

**Photocurrent pulse model**. Put a current source in parallel with the junction, with positive photocurrent flowing from `SENSE` to ground through the source. Use a single pulse proportional to `exp(−t/τ_decay) − exp(−t/τ_rise)` after pulse onset (`t = 0`), with zero current before onset. Use `0.1 ns ≤ τ_rise ≤ 1 ns` (a rise faster than 0.1 ns is outside the specified pulse range; the response row records it but never grades it, see [0003](0003-speed.md)) and sweep `τ_decay` from 5 ns to 1 µs. Scale the waveform to the requested peak. The threshold range sets the sweep for `tb_sense_bias`. For `tb_response`, choose peak amplitudes relative to the realized rising trip at each programmed setting as defined in [0003](0003-speed.md).

## Fallback

Option 2, the N+/P-substrate junction (`diode_nd2ps_06v0`), with the same polarity and `SENSE` connection. The shallower substrate-referenced diode has a modelled breakdown of 11 V, above the 5.5 V upper bound on bias. Activating the fallback is a new decision record, and it is not free of consequence for rows 2 and 3. `sim/probes/gm_cj.sh` reads `diode_nd2ps_06v0` at 508.2 fF (`diode_typical`) and 559.0 fF (`diode_ss`) for 1,000 µm² at 5 V reverse, 27 °C, against 113.1 fF and 124.4 fF for the primary. With the estimated 14 fF of mirror gate capacitance, the [0003](0003-speed.md) bound `C_sense / g_m ≲ 0.828 ns` needs about 630 µS (typical diode) to 690 µS (paired `diode_ss`) of mirror `g_m`. That is `g_m / I_D` of about 63 – 69 /V at 10 µA, past the weak-inversion ceiling of about `1/(n·V_T)` (about 22 /V at 125 °C) and the measured 14.8 /V typical and 11.5 /V hot/slow. At those measured ratios the family needs a realized trip of about 43 µA (typical) to 60 µA (hot/slow, paired diode) or more for a diode-connected input, and `g_m / I_D` only falls as the current rises, so these are lower bounds. **The fallback therefore does not hold at the minimum programmed setting (10 µA); activating it forces a new record against rows 2 and 3** (narrowing the low end of the programmed range, or a decoupled input stage) and is never met by excluding settings silently.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`, model library `libs.tech/ngspice/sm141064.ngspice`:
  - lines 45–53: the diode model inventory, including `diode_nw2ps_06v0` ("6.0V Nwell/Psub diode") and `diode_nd2ps_06v0` ("6.0V N+/Psub diode");
  - line 38461: the `diode_nw2ps_06v0` model card — `bv=14`, `is='1.6119e-006*jsa'`, level-3 diode with area scaling (`jsa`, `cja`, `cjswa`);
  - line 38379: the `diode_nd2ps_06v0` model card — `bv=11`;
  - lines 367/380/393: the diode corner sections `diode_typical` / `diode_ss` / `diode_ff`, which pair with the MOS corners in the verification grid.
- The 6.0 V MOS families (`nfet_06v0`, `pfet_06v0`, model-library `.lib` sections at lines 130–132) are the matching transistor domain for the 5 V rail — see record [0007](0007-supply-domain.md).

## Verification

`tb_sense_bias` (target-spec row 1) records the quiescent operating point and the transients with the modelled pulse over the full default grid. Check that the junction stays reverse-biased within `0 < V(SENSE) ≤ VDD` and report the minimum and maximum bias. Record the pulse current through the mirror input and its response at the comparator input, and the junction capacitance `C_j` at each grid bias (the sense-node pole [0003](0003-speed.md) leans on). Check the junction instance's area against the layout by LVS at the layout stage.

## Consequences

- The sensing junction's dark leakage lands in the standby row's budget and is measured, not assumed (record [0008](0008-standby-current.md)).
- Junction area appears twice — as a collection target here and inside the AREA row's budget ([0009](0009-area.md)); the stretch goal (≥ 10,000 µm²) still fits the 0.10 mm² core budget with an order of margin.
- This pulse is the common transient photocurrent stimulus wherever the verification calls for one.
- The stretch area (≥ 10,000 µm²) raises `C_j` from about 113 fF to about 831 fF at 5 V reverse at the typical diode section (card parameters, square geometry); at the `diode_ss` section paired with MOS `ss` it is larger (about 124.4 fF at 1,000 µm²), and [0003](0003-speed.md) grades the area stretch at the paired diode corner. Claim the area stretch only if `tb_response` passes at that area across the active pulse envelope and grid, including the 5 ns decay endpoint unless a separate decision record changes that endpoint. The estimate in [0003](0003-speed.md) (about 1.0 mS needed at 831 fF) shows the stretch is excluded at the low program settings for a diode-connected mirror input; see that record's "Area stretch excluded at the low settings".

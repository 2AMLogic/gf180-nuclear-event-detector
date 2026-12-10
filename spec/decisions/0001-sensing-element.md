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

**None** (review finding, engineering). The earlier fallback, option 2 (`diode_nd2ps_06v0`, same polarity and `SENSE` connection), relieves no failure that this row's verification can detect: the diode model contains no collection-efficiency term, and `tb_sense_bias` checks DC bias and an imposed pulse current, neither of which depends on which junction is drawn. It also makes the coupled rows worse. At 5 V reverse bias and 27 °C, `sim/probes/gm_cj.sh cj` measures 508.2 fF at `diode_typical` and 559.0 fF at `diode_ss` for a 1,000 µm² N+/P-substrate junction, against 113.1 fF and 124.4 fF for the primary: about 4.5 × the sense-node capacitance, which raises the [0003](0003-speed.md) charge requirement (about 631 µS and 692 µS of mirror conductance with the example's 14 fF of input capacitance, against 92.81 µS and 70.66 µS for the diode-connected example) and the [0006](0006-immunity.md) coupled-noise current by the same factor. A collection-efficiency shortfall, if one is ever measured, is a new decision record, not a pre-ratified substitution that the models cannot grade.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD` at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the `pdk_version` pin in `sim/toolchain.json`; every figure from `sim/probes/` is produced only against that revision, which the probes check), model library `libs.tech/ngspice/sm141064.ngspice`:
  - lines 45–53: the diode model inventory, including `diode_nw2ps_06v0` ("6.0V Nwell/Psub diode") and `diode_nd2ps_06v0` ("6.0V N+/Psub diode");
  - line 38461: the `diode_nw2ps_06v0` model card — `bv=14`, `is='1.6119e-006*jsa'`, level-3 diode with area scaling (`jsa`, `cja`, `cjswa`);
  - line 38379: the `diode_nd2ps_06v0` model card — `bv=11`;
  - lines 367/380/393: the diode corner sections `diode_typical` / `diode_ss` / `diode_ff`, which pair with the MOS corners in the verification grid.
- The 6.0 V MOS families (`nfet_06v0`, `pfet_06v0`, model-library `.lib` sections at lines 130–132) are the matching transistor domain for the 5 V rail — see record [0007](0007-supply-domain.md).

## Verification

`tb_sense_bias` (target-spec row 1) records the quiescent operating point and the transients with the modelled pulse over the full default grid. Check that the junction stays reverse-biased within `0 < V(SENSE) ≤ VDD` and report the minimum and maximum bias. Record the pulse current through the mirror input and its response at the comparator input, and the junction capacitance `C_j` at each grid bias (the sense-node pole [0003](0003-speed.md) leans on). Check the junction instance's area against the layout by LVS at the layout stage.

## Consequences

- The sensing junction's dark leakage lands in the standby row's budget and is measured, not assumed (record [0008](0008-standby-current.md)).
- Junction area appears twice — as a collection target here and inside the Area row's budget ([0009](0009-area.md)); the stretch goal (≥ 10,000 µm²) still fits the 0.10 mm² core budget with an order of margin.
- This pulse is the common transient photocurrent stimulus wherever the verification calls for one.
- The stretch area (≥ 10,000 µm²) raises `C_j` from about 113 fF to about 831 fF at 5 V reverse at the typical diode section (card parameters, square geometry); at the `diode_ss` section paired with MOS `ss` it is larger (about 124.4 fF at 1,000 µm²), and [0003](0003-speed.md) grades the area stretch at the paired diode corner. Claim the area stretch only if `tb_response` passes at that area across the active pulse envelope and grid, including the 5 ns decay endpoint unless a separate decision record changes that endpoint. The estimate in [0003](0003-speed.md) (about 1.0 mS needed at 831 fF) shows the stretch is excluded at the low program settings for a diode-connected mirror input; see that record's "Area stretch excluded at the low settings".

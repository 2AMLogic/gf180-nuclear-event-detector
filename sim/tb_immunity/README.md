# tb_immunity

[Decision 0006](../../spec/decisions/0006-immunity.md) grades FLAG during
power-up, supply steps and sinusoidal ripple. All three fixtures drive TEST to
0 V for the inactive-TEST check in [decision 0005](../../spec/decisions/0005-built-in-test.md).

## Supply steps and ripple

The grid covers 45 PVT points at each of 10 µA (100 kΩ) and 1 mA (1 kΩ).
Each point has independent up and down steps and five independent sine
transients at 1 kHz, 10 kHz, 100 kHz, 1 MHz and 10 MHz. The rail starts at
the grid voltage. The steps slew at 10 V/µs to ±0.5 V or the 4.25/5.75 V
envelope edge and hold there for 2 µs. The sine runs at 0.25 V peak for whole
cycles spanning at least four periods and 20 µs. These are sampled frequencies
and finite observation windows.

The detector includes its own DSENSE. FLAG sees a 10 kΩ pull-up to the moving
rail and 10 pF to ground. CSET carries 10 nF, as in the power-up fixture.
Each transient solves its initial operating point with the latch initialized
released (`Q=0`, `QB=VDD`). The quiet interval lasts at least 1 µs and 16
primary integration steps. Over its last half, FLAG and QB must stay at or
above 0.7 × VDD, Q and TRIG at or below 0.3 × VDD. FLAG, Q, QB, TRIG,
VREF, SENSE and CSET must each span at most 10 mV. An invalid start grades
as an error.

The receiver fails at any saved integration point with FLAG below 0.7 ×
instantaneous VDD. Each case reports the actual rail extrema and signed
slew extrema (adjacent-sample secants), plus excursions of Q and TRIG above
half rail. The input disturbance is the peak absolute model displacement
current through DSENSE, in µA and as a fraction of the programmed threshold.
The receiver measurement includes coupling through the rest of the circuit.
The integration step limit is 1 ns for steps and the smaller of 1 µs and
1/128 period for ripple.

Run from the repository root in a **fresh scratch directory** on a batch
submit host:

```sh
work=sim/tb_immunity/_build/supply-grid
python3 -m sim.tb_immunity.supply_run prepare --work "$work"
python3 -m sim.tb_immunity.supply_run submit  --work "$work"
python3 -m sim.tb_immunity.supply_run checks  --work "$work"
python3 -m sim.tb_immunity.supply_run submit  --work "$work/checks"
python3 -m sim.tb_immunity.supply_run record  --work "$work"
```

The first request has 630 graded decks and 10 larger-ripple controls at tt,
27 °C, 5 V and 10 µA (0.5 and 1 V peak at every tested frequency, up to the
6 V device rating). Each submission uses `klt sim --backend batch
--wait-for-capacity 600`. An interrupted submission can use `submit --resume`
on the same directory.

The second request uses the first results to select:

- A half-step repeat at the lowest primary ripple FLAG/VDD. A disagreement
  or missing repeat makes that point an error.
- One real photocurrent pulse at each programming endpoint during nominal-PVT
  ripple. The deck measures the rising DC trip at half-rail TRIG. The pulse
  must exceed that trip and produce a valid low at FLAG during the pulse.
  Its matched quiet deck must pass. If the larger sines produce no false
  flag, a delayed external 10 Ω shunt at FLAG exercises the failure path.
- Two cuts for each PVT, setting and ripple amplitude that failed. One refines
  the interval leading to the first failed frequency in ten subdivisions,
  where a lower pass exists. The other varies amplitude in tenths at the
  worst frequency. The record reports sampled pass/fail brackets and compares
  their products with the 0006 cap scaled by the quiet DSENSE capacitance.

`record` checks the worker PDK, engine, deck and detector hashes. It appends
one Markdown record and a `corners/` bundle with per-case measurements, fleet
job identities, frozen decks, logs and full traces for the limiting repeat
and controls. Status 3 means a measured electrical failure and 4 means an
incomplete or inconsistent measurement. Inspect the record for each result.

For a single-PVT fixture check with the pinned PDK and a local ngspice, run
`python3 -m sim.tb_immunity.supply_run nominal --work sim/tb_immunity/_build/supply-nominal`.
Its `summary.md`, deck-list reports and waveforms stay in scratch.

### Recorded supply-step and ripple result

**Both cases of row 6 pass in schematic simulation.** Record
[`20261230-055422-dff3c44`](records/20261230-055422-dff3c44.md), detector
SHA-256 `17ba477f…e5dacc`.

- 180 of 180 step points and 450 of 450 ripple points pass, with no errors.
- Lowest FLAG/VDD is 0.921 for a step (up, 10 µA, ff / 125 °C / 4.5 V) and
  0.948 for ripple (10 MHz, 10 µA, ff / 125 °C / 4.5 V). The half-step repeat
  of the ripple point reproduces it.
- A pulse above the measured trip raises the flag during ripple at both
  settings.
- **Larger ripple does raise a false flag**, at tt / 27 °C / 5 V and 10 µA.
  At 10 kHz, 0.5 V peak passes and 0.6 V peak fails. At 1 V peak, 3.7 kHz
  passes and 4.6 kHz fails, while 100 kHz and above pass again. The junction
  displacement current there is about 0.003 of the threshold current or less,
  so the `f × V` cap of decision 0006 does not describe this failure. The
  cause has not been investigated, and the amplitude margin has not been
  measured at other PVT points or frequencies.

## Power-up

`powerup.py` writes one self-contained deck per unit, so it has no
`testbench/tb.json`: the matrix adds two ramp times and two threshold settings
to the PVT grid, and the units run as a `klt sim` deck list on the SPICE batch
fleet. It reuses the harness's corner bundles, grid, PDK resolution and
toolchain pins.

```bash
python3 sim/tb_immunity/powerup.py decks  --work WORK
python3 sim/tb_immunity/powerup.py submit --work WORK
python3 sim/tb_immunity/powerup.py record --work WORK
```

`decks --kinds pc` (graded points and controls) and `--kinds f` (finer-step
comparison) split the run into two submissions; `record` then takes `--work`
once for each.

### Recorded power-up result

**The power-up case of row 6 failed on the old sensing input.** Record
[`20261229-034830-8d8bdad`](records/20261229-034830-8d8bdad.md) used the
schematic netlist from before [PR #98](https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/98)
introduced the common-gate input. The run used `C_total` = 10 nF.

- 173 of 180 graded points fail, 7 pass, none is an error. The four controls
  behave as required.
- `FLAG` asserts (output NMOS gate overdrive above zero) at 173 points, first
  at VDD between 0.48 V and 4.32 V. `FLAG / VDD` is below 0.7 after 4.5 V at
  136.
- At the worst point (`100ms`, 10 uA, `ss_-40c_5.50v`) the latch reset `RCMP`
  releases at VDD 1.31 V, `V_ref` reaches 90 % of its final value at 1.70 V,
  and the latch sets at 2.55 V with `TRIG` never high.
- **Single points are sensitive to the step limit.** At 19 points the finer
  step does not reproduce the verdict on each condition; 5 of them fail at the
  graded step and pass both conditions at the finer one. 168 points fail at
  both steps, so the case fails either way, but the list of which points
  assert is not converged.

Issue #100 tracks the power-up fix and rerun.

The record holds one `C_total` and no Monte Carlo. `record` writes the checks,
the choice of `C_total`, the step limits and the `V_ref` settling criterion
into each record under `records/`. Records are append-only.

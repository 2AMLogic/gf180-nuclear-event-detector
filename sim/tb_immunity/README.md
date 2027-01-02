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
on the same directory. Before KLT replaces the report, the submit command
saves it in `origin-reports/`. Keep that directory with the collected output.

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

`record` checks the executing worker's PDK and engine for each graded unit.
The staged deck must match the generated fixture and the worker deck hash,
and the worker's included detector must match the checkout. A disk-resumed
unit needs a source report matching its deck and waveform hashes. A unit with
unknown origin grades as an error. The checker reads each waveform once and
grades the bytes it compared with the worker hash.

A fleet report row must itself carry the SHA-256 of the included detector, the
waveform, and both simulator logs (the pulse control reads its measured trip
current from the log). A completion receipt on disk can reject a row but never
fills in a missing hash, since it may come from another attempt. Submit with
klt 0.10.16 or newer (`supply_run.py` refuses an older one); it completes rows
from the collected job's receipts. The fleet worker must record log hashes
(klt 0.10.11 or newer). That version is not checked before submission; a report
without them grades as an error. The local `nominal` check also accepts a
receipt from a successful run that produced the graded waveform, for older
klt versions.

The appended Markdown record links to a `corners/` bundle. In `results.json`,
each stage lists the source report digest and the unit IDs for each job.
`evidence.zip` retains the final and contributing reports under
`reports/primary/` and `reports/checks/`, alongside the decks, simulator
logs, available receipts and selected full traces. Exit 3 means an electrical
failure. Exit 4 means the recorded measurement was incomplete or inconsistent.

For a single-PVT fixture check with the pinned PDK and a local ngspice, run
`python3 -m sim.tb_immunity.supply_run nominal --work sim/tb_immunity/_build/supply-nominal`.
Its `summary.md`, deck-list reports and waveforms stay in scratch.

### Recorded supply-step and ripple result

**Verification of the 45-corner grid is incomplete.** The archive lists nine
primary jobs and one checks job. It lacks the worker reports that connect
those jobs to the 662 cases. All 662 decks match the requested stimuli and
all five retained waveforms reproduce their measurements. The original
reports or a new fleet acquisition are needed to verify the full grid.
[Worker provenance correction](records/20261230-062222-d7255c4-worker-provenance.md)

The original record reports 180 of 180 steps and 450 of 450 ripple points
passing on detector `17ba477f…e5dacc`. Its lowest FLAG/VDD was 0.921 for a
step (up, 10 µA, ff / 125 °C / 4.5 V) and 0.948 for ripple (10 MHz at the
same point). Both programming endpoints detected a pulse during ripple.
[Original measurements](records/20261230-055422-dff3c44.md)

At tt / 27 °C / 5 V and 10 µA, the archived 10 kHz, 1 V-peak control trace
shows a false flag. The original diagnostic sweeps placed the 10 kHz
amplitude threshold between 0.5 and 0.6 V peak and the 1 V-peak frequency
threshold between 3.7 and 4.6 kHz, with passes again at 100 kHz and above.
Those sweep bounds share the grid's provenance limitation. In the retained
failing trace the peak junction displacement current is 0.00519 of the
programmed threshold. The original record discusses this observation
in relation to decision 0006's `f × V` cap. The cause and amplitude margin
at other PVT points remain open.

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

**The power-up case of row 6 passes on the current detector.** Record
[`20270102-113550-3bc726f`](records/20270102-113550-3bc726f.md) grades detector
`96774678…76af38`, which has the faster timer comparator and the clamp `MQCL`
on the latch output `Q` (issue #141), besides the pull-down `RQPD` (issue
#100). The run used `C_total` = 10 nF.

- 180 of 180 graded points pass, none fails and none is an error. The four
  controls behave as required.
- The finer step reproduces both conditions at all 180 points. The largest
  difference in `V_GS - V_TH` between the two steps is 3.3 mV.
- The output NMOS gate overdrive never turns positive. Its largest value is
  -0.47 V (`1ms`, 10 uA, `ff_125c_5.00v`).

It supersedes [`20270101-190026-cc973a1`](records/20270101-190026-cc973a1.md),
which passed on the detector before #141. Record
[`20270102-105856-b0df333`](records/20270102-105856-b0df333.md) **failed** at 1
of 180 points on a feedback version of the faster timer, which was rejected.
The [supersession note](records/20270102-113550-3bc726f-supersedes.md) compares
the three and covers the two cold ramps of #114.

The first record,
[`20261229-034830-8d8bdad`](records/20261229-034830-8d8bdad.md), stays
as evidence of the circuit it measured. That record **failed** at 173 of 180
points on the schematic netlist from before
[PR #98](https://github.com/2AMLogic/gf180-nuclear-event-detector/pull/98)
introduced the common-gate input: `FLAG` asserted first at VDD between 0.48 V
and 4.32 V, and at 19 points the finer step did not reproduce the verdict.
The [earlier supersession note](records/20270101-190026-cc973a1-supersedes.md) gives
the reason, how the run was submitted, and the checks made beside it.

The [post-ramp pulse check](post_ramp/README.md) shows that neither the
pull-down nor the clamp disables the latch: after a power-up from 0 V, a photocurrent pulse above
the trip still asserts `FLAG`, and `FLAG` releases again, at both settings.

The record holds one `C_total` and no Monte Carlo. `record` writes the checks,
the choice of `C_total`, the step limits and the `V_ref` settling criterion
into each record under `records/`. Records are append-only.

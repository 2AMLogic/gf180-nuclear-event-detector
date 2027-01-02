# Photocurrent response time (row 3)

Run from the repository root with the pinned gf180mcuD models, ngspice and
`klt`. The fleet request has 360 qualifying pulses, 360 half-step repeats
and two below-trip controls. Each deck carries the detector it exercises.

```sh
work=sim/tb_response/_build/response-grid
python3 -m sim.tb_response.bench prepare --work "$work"
python3 -m sim.tb_response.bench submit --work "$work"
python3 -m sim.tb_response.bench record --work "$work"
```

Use a new work directory for each preparation. Submit from a host holding
`batch-runner-submit` and the fleet provisioner. Submission passes
`--wait-for-capacity 600`. Collection verifies the worker PDK, engine, unit
coverage, deck and waveform digests before publishing an append-only directory
under `records/`. Each `toolchain.jobs` entry lists the unit IDs, the worker's
PDK stamp and the SHA-256 of its KLT report. The record includes the reports,
per-case measurements, the raw waveform of the slowest valid capture and one
primary waveform per capture-failure reason. The waveform columns are time (s), photocurrent (A),
SENSE, PG, TRIG, Q and FLAG (V).

To exercise the same decks and checker at tt, 27 °C and 5 V:

```sh
python3 -m sim.tb_response.bench nominal --work sim/tb_response/_build/response-tt
```

This writes `nominal.json` in the work directory. Both record commands return
0 for a pass, 3 for a completed electrical failure or inconclusive result,
and 1 for a simulation, provenance or input error.

## 45-corner record

**Worker provenance is incomplete.** The archived report binds 66 of 722 units
to job `klt-sim-add9d9217578` and the pinned PDK. Among its 33 qualifying
pulses, 25 never asserted FLAG and eight exceeded the width limit. Each had a
matching half-step verdict. The other 656 units were resumed from disk. Their
originating job reports or a fleet rerun are needed to verify the full grid.
[Worker provenance correction](records/20261230-043842-36e98b4-worker-provenance.json)

The original archive records the following measurements for detector
`3e4c34f2…bbde4` and threshold record `20261229-092817-21146d8`. Its
full-grid counts and timing observations below include the 656 unverified
units. It reports 72 of 360 qualifying pulses on time (7.67–12.26 ns), 288
uncaptured, zero late, agreement across all half-step repeats, two quiet
controls and a late verdict for the 201 ns fixture.
[Original result](records/20261230-035820-ec38a59/result.json)

| Setting | Rise | Decay | On time | Never asserted | Invalid width |
|---|---|---|---|---|---|
| 10 µA | 0.1, 1 ns | 5 ns, 1 µs | 0 / 180 | 180 | 0 |
| 1 mA | 0.1, 1 ns | 5 ns | 0 / 90 | 90 | 0 |
| 1 mA | 0.1, 1 ns | 1 µs | 72 / 90 | 0 | 18 |

- In the 270 cases where FLAG never asserted, the signal stopped at or before
  PG and TRIG stayed below half supply.
- The 18 invalid pulses are the nine `ss` points at both rise times. FLAG
  asserted, but stayed low for 13.7–14.3 µs against the 13 µs limit.
- At the slowest valid capture (`sf`, 125 °C, 4.5 V, 1 mA, 0.1 ns rise, 1 µs
  decay, 12.26 ns) the longest stage was Q to FLAG, 4.71 ns. PG to TRIG took
  4.57 ns.

**This record predates the timing-pair trim (#105).** The detector in `design/`
has since changed and no threshold grid exists for it, so the bench refuses the
default record there. The trim changed the two timing resistors. Its effect on
these verdicts has not been measured. To rerun, record a threshold grid on the
new netlist and pass its ID with `--threshold-record`.

### Recovering or rerunning the pre-trim grid

For the historical grid, extract the detector subcircuit from the committed
threshold snapshot. Run from the repository root on the submit host, using
a fresh work directory.

```sh
detector=$(mktemp)
sed -n '1,/^[.]ends gf180_nuclear_event_detector$/p' \
  sim/tb_threshold/netlist-snapshots/20261229-092817-21146d8.spice > "$detector"
work=sim/tb_response/_build/response-grid
python3 -m sim.tb_response.bench prepare --work "$work" --detector "$detector"
python3 -m sim.tb_response.bench submit --work "$work" --detector "$detector"
python3 -m sim.tb_response.bench record --work "$work" --detector "$detector"
```

If the original work directory survives, place the earlier KLT batch reports
there under `origin-reports/*.json` and run
`python3 -m sim.tb_response.bench record --work "$work" --detector "$detector"`.
A completed shard in a partial report can establish the origin of its units.
For each disk-resumed unit, collection matches its ID, deck and waveform hashes
to the originating job's executed PDK stamp.

To rerun missing units, prepare a fresh work directory on the submit host.
Copy only verified `out/<unit-id>/` completions from the original run into
the new `out/`, and their KLT reports into `origin-reports/`. For this
archive, the correction lists the 66 verified unit IDs and their source report
is `klt.report.json.gz` (decompress it to a `.json` file). Run
`python3 -m sim.tb_response.bench resume --work "$work" --detector "$detector"`,
then `record` with the same arguments. With no retained outputs, use `submit`
to run the full grid. After a capacity refusal, `resume` saves the preceding
report before asking KLT to retry.

## Nominal measurement

At tt, 27 °C and 5 V, all four 10 µA cases and both 1 mA cases with 5 ns
decay missed capture. At 1 mA and 1 µs decay the 0.1 ns and 1 ns rises
produced valid flags in 9.77 ns and 9.57 ns. All eight half-step verdicts
agreed, and both below-trip controls remained quiet.
[Nominal record](records/20261229-185041-709c0da-nominal.json)

At the slower valid capture, PG crossing its DC trip voltage to TRIG rising
through half supply took 4.49 ns, the longest measured stage interval.
At 10 µA and 1 µs decay, PG reached its reference for both rises and TRIG
stayed below half supply.

## Stimulus and receiver

The manifest specifies 5.0 V nominal and 10% tolerance. At each of the 45
PVT points, both 100 kΩ and 1 kΩ settings use the fine DC rising trip from
the selected threshold record. Preparation and collection check the detector
SHA-256 against the note, snapshot and detector entry in the threshold grid's
netlist closure. For a changed detector, run the threshold bench
first and pass the new ID with `--threshold-record` to all three commands.

The photocurrent source from SENSE to ground uses simultaneous EXP rise and
decay onsets. Its amplitude is normalized at the analytical peak of
`exp(-t/τ_decay) − exp(-t/τ_rise)`. Both 0.1 and 1 ns rise constants pair
with both 5 ns and 1 µs decay constants. The qualifying peak is 1.25 times
the measured trip. An ammeter reads back the actual peak, both crossings and
the area above trip. The two nominal negative controls each use a 0.9-times
peak with 1 ns rise and 1 µs decay.

With supply settled, the latch starts released by initial condition. FLAG
has a 10 kΩ pull-up to VDD. As in the row 4 fixture, a small-signal
measurement of the asserted pin capacitance sets the external load for
10 pF total. During the transient the AC excitation is off and the latch holds are open. CSET uses the row 4 short-endpoint
fixture (9.894 pF lumped external capacitance, 0.106 pF estimated on chip;
8.303 pF and 1.697 pF in the records taken before #141).

The response clock starts at the rising photocurrent crossing and stops at
the first falling FLAG crossing of 0.3 VDD. A valid output starts above
0.7 VDD, reaches ≤1 V, has a contiguous width of 7–13 µs between its two
0.3 VDD crossings, and reaches at least 0.7 VDD before the next low
excursion. The result records valid
captures as on time at ≤200 ns or late above 200 ns. A missing assertion or
an invalid pulse is a capture failure with its reason. A synthetic valid pulse
arriving at 201 ns exercises the same late checker on every run.

The 25 µs transient covers the input interval and receiver release. A flag
still below VIH at the end extends the observation to 100 µs. An independent
PWL source places breakpoints on the pulse edge and peak. The half-step runs
halve the 5 ns global maximum and the spacing of edge breakpoints. The record
lists all verdict or failure-reason disagreements and marks the grid
inconclusive if any occur.

## Input and stage measurements

Before layout, a 10 fF lumped allowance at SENSE
represents a 50 µm local route at an assumed 0.2 fF/µm. It loads both the
transient and the capacitance probe. At the realized trip bias, a 1 MHz AC
probe measures the diagonal SENSE capacitance with the adjacent PG, VCG, NB
and CMT terminals AC-grounded. This includes the sensing junction and the
terminal capacitances of MCG, MIB and MTSW. The diagnostic also records
DSENSE's individual junction capacitance.

For the common-gate input, the real driving-point admittance at 1 kHz, with
the internal nodes free, supplies `g_eff` in place of diode-connected
`g_m`. The time-constant estimate is `C_sense / g_eff`. The charge margin
is the measured integral of excess current minus
`0.25 × I_rise × C_sense / g_eff`. The FLAG waveform decides the verdict.

The stage table times SENSE and PG at their DC voltages at the same trip,
TRIG and Q at half supply, and FLAG at 0.3 VDD. Each case retains these
crossings, including missing and out-of-order landmarks. The summary names
the longest measured interval between adjacent, ordered landmarks at the
slowest valid capture. The DC reference crossings are diagnostic estimates
of stage delay.

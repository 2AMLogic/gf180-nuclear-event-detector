# Built-in TEST

This bench grades the deterministic part of [decision 0005](../../spec/decisions/0005-built-in-test.md). The grid has 45 PVT points, two programming resistors (100 kΩ and 1 kΩ), two CSET loads (10 pF and 10 nF) and two injection conditions. Each of the 360 cases starts with its own DC initialization. Both statistical switches are zero.

## Replay

Run from the repository root with the PDK and engine in [the toolchain pin](../toolchain.json).

```sh
python3 sim/tb_bit/generate.py --check
python3 -m sim.tb_bit.run probe --record
python3 -m sim.tb_bit.run grid --record
```

The local probe covers nominal and the historical limiting width corner, ss / 125 °C / 5.5 V. The grid uses the harness's `klt sim` batch path and requires its configured provisioner and submit profile. It runs the native grid first, then uses its measured extrema to generate the stress grid. Both modes also run the nominal characterization and disconnected control. The grid runs those two fixtures on the fleet.

`generate.py` refreshes the committed native SPICE fragment after a change to the detector. The runner checks its bytes against the derived detector before reserving a record. Each phase freezes its manifest and instrumented circuit before simulation. The bundle holds the decks, ngspice logs, hashes, measurements and grading margins. On the fleet the harness also checks the worker's engine, executed PDK stamp and deck digests and retains the requests, reports and unit identities.

`--record` reserves a new append-only record and bundle. Omitting it puts the same measurements under `_build/`. A completed electrical miss produces a failed record and exit 1. A simulator error leaves the affected unit's cases marked `error`. A submission or provenance failure stops acquisition and leaves the diagnostic workspace.

## Native measurement

A 0–VDD pulse drives the actual TEST gate, with 2 ns edges starting at 2 and 7 µs. Zero-volt series probes measure the current entering XMTSW from SENSE. Positive current is drawn from SENSE through XMTSW and XMTEST. The reported delivered current averages the 5.75–6.75 µs plateau window. The bench also measures the peak including turn-on feedthrough.

With TEST inactive, an independent DC photocurrent sweep at SENSE measures the first rising TRIG crossing of 0.5 VDD. Its step is 0.0005 × I_set, the fine step used in [the row 2 record](../tb_threshold/records/20261229-092817-21146d8.md). This sweep uses the same circuit, setting and PVT as the transient. It returns to zero photocurrent before TEST.

For each setting, let `d = I_inj / (2.8 I_set) − 1`, where `I_set = 1 V / R_set`. The record reports signed deviations, `s = max |d|`, `a = max |I_rise / I_set − 1|` and the required ratio `1.25 (1+a)/(1−s)`. The extrema can occur at different points. The active budgets are 0.25 each. The nominal k of 2.8 must clear both the 2.1 requirement and the measured floor. Delivered current must reach 1.25 times the measured rising trip in every case.

## Direct low-overdrive measurement

The second phase applies two independent, bench-only changes.

1. An auxiliary current from VDD into the comparator reference leg at CMPN raises the rising trip. At the target sense current the bench sweeps that trim down from the untripped side until TRIG rises. It holds the trim there and **remeasures** the rising trip with the row 2 sweep before pulsing TEST.
2. During the pulse a controlled source cancels any positive native branch current above the specified low extreme. The gate, switch, sensing mirror, comparator, latch and output driver still operate. The two probes distinguish native switch current from net current delivered at SENSE. Limiting the turn-on peak prevents a short feedthrough spike from providing extra overdrive during the latency measurement.

The target pair is `2.8 (1−s) I_set` against `(1+a) I_set`, using the larger of 0.25 and each measured spread or accuracy error. At the target budget the ratio is 1.68. The bench checks realized plateau current and trip to within 0.001 × I_set of the targets and checks the positive peak against the same upper tolerance. The width and latency grades use the simulated receiver pulse. An unrealized calibration is a fixture error. If the measured spread would require a negative test current, the bench records the infeasible stress and exercises zero positive injection.

## Receiver, initialization and controls

The row 4 fixture supplies a 10 kΩ pull-up to VDD. An asserted-driver AC pin measurement at each setting and point sets the lumped FLAG capacitance for 10 pF total. The fixed CSET budget includes a 2.966 pF pad, 0.50 pF fixture, 0.106 pF nominal DUT pin and the balance in the external capacitor. [Row 4 capacitance budgets](../README.md#pre-layout-capacitance-budgets)

The AC latch holds open before each transient. DC initialization sets Q to ground and QB to VDD. The bench checks Q ≤ 0.3 VDD, QB and FLAG ≥ 0.7 VDD, and TRIG ≤ 0.3 VDD throughout the 2 µs before each TEST edge. The same TRIG excursion must rise through 0.3 VDD before FLAG asserts and reach 0.7 VDD during TEST. Power-up behavior is tracked separately in #100.

Delay runs from the measured TEST 50% crossing to the first falling FLAG crossing of 0.3 VDD. The [row 4 receiver](../tb_flag/generate.py) interpolates the first contiguous low interval, measures its minimum voltage and checks for release to 0.7 VDD before another assertion. The width limits are 7–13 µs and 7–13 ms. An isolated PWL source adds solver breakpoints every 2 ns around the edge, including the full 200 ns latency interval. The record checks the actual maximum interval there (2.01 ns including numerical tolerance) and retains the sample spacings bracketing each width crossing. Away from the fast edge, maximum steps are 5 ns and 1 µs respectively. The 10 nF transients run at `reltol=1e-4`, as in row 4 (#118). The DC sweeps and 10 pF transients keep ngspice's default.

At tt / 27 °C / 5 V, each setting also sees 100 ns, 1 µs and 32 µs TEST pulses starting at 2, 32 and 62 µs in one 10 pF transient. The observation windows count extra pulses and report FLAG at TEST release. These durations characterize early release, reassertion and a held input. The matched negative control opens the XMTSW drain connection at SENSE, applies the native 5 µs stimulus, and checks peak absolute branch current, FLAG and TRIG throughout the observation interval.

The joint-population TEST exercise at both endpoints is tracked in #120. Each draw needs the same TEST bounds. Inactive TEST during the row 6 immunity stimuli is tracked in #108 (supply step and ripple) and #100 (power-up).

## Recorded result

The [45-point fleet record](records/20270102-114949-a5392ca.md) on detector `96774678…76af38` is **pass**: all 360 normal and stressed cases, the six characterization cases and the two disconnected controls. The detector has the faster timer comparator and the power-up clamp (#141). The widest 10 pF pulse is 12.32 µs, at `ss` / 125 °C / 5.5 V. The [summary in the simulation README](../README.md#experiments) gives the limiting cases.

It supersedes the [earlier fleet record](records/20261231-004840-ee9ed41.md) on detector `17ba477f…5dacc`, which failed 36 cases, all 10 pF widths above 13 µs at the nine `ss` points. The [two-point probe](records/20261229-185956-b9d520d.md) used the detector from before the timing-resistor trim.

**Solver tolerance.** The first run on the current detector used ngspice's default `reltol=1e-3` for the 10 nF transients. In [its native stage](records/20270102-112051-3bc726f-native-default-reltol.json) 24 of 180 cases never released, all at 10 nF. The run was stopped there. The latch was left at its balance point by the solver, the artifact #118 found in row 4. With 2 ns breakpoints around the reset the same detector releases at all 45 points at either tolerance ([`tb_flag_reset`](../tb_flag_reset/README.md)). The 10 nF transients now use `reltol=1e-4`. No limit changed.

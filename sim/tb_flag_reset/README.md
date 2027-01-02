# tb_flag_reset: is the 10 nF latch reset marginal? (issue #118)

The row 4 grid could leave the NOR latch at Q = QB at the end of a 10 nF
pulse, with FLAG still low. This bench measures the timer's reset drive
against what the latch needs. It grades no target-spec row.

## Criteria

The reset path is a self-terminating loop: the timer comparator raises RCMP,
the latch flips, QB turns on the CSET discharge device, and the falling CSET
removes RCMP. The drive is adequate at a PVT point when all of these hold:

| Measurement | Definition | Check |
|---|---|---|
| crossover `tx` | Q = QB, rising QB, after 1 ms | reference instant |
| drive | `tx` until RCMP falls below half its crossover level | — |
| requirement | earliest clamp of RCMP to ground (relative to `tx`) from which the latch still releases, on a ladder of -1 µs, -100, -20, -5, 0, +5 ns | — |
| margin | drive − requirement | > 0 at 2 ns and 0.5 ns resolution |
| settle | `tx` until Q ≤ 0.1 VDD and QB ≥ 0.9 VDD | less than drive |
| stability | change in drive from 2 ns to 0.5 ns resolution | ≤ 20 % |
| drive stays off | from the end of drive to the last sample, RCMP never rises above half its crossover level again | ≥ 1 µs, all three resolved runs |
| latch released | Q ≤ 0.1 VDD and QB ≥ 0.9 VDD on every sample of that interval | all three resolved runs |
| FLAG at end | FLAG ≥ 0.7 VDD at the last sample only | all three resolved runs |

FLAG can still be rising when drive ends, so this bench grades only its final
value. The sustained FLAG check (0.7 VDD through 20 ms) is the row 4 record's.

`rep0` (cut 1 µs early) must **not** release: it shows the requirement
measurement can see a failed reset.

The resolved runs force short steps only around reset, with the edges of an
isolated pulse source. Two use reltol 1e-4 (2 ns, 0.5 ns) and one the grid's
reltol 1e-3 (2 ns). Each log holds RCMP, Q, QB, CSET and FLAG at fixed offsets
from the crossover (`WAVE` headers, `w_*` lines). The `g5u` / `g1u` runs repeat
the grid's own settings and print the same signals around the RCMP rise.

A `meas` crossover (7 significant digits, 10 ns steps at 8-12 ms) only places
the resolved window. Each resolved run's own crossover is interpolated between
its accepted samples, and drive, settle and the cut ladder (from the 2 ns run's
crossover) are referred to that. The requirement is resolved only to the ladder
spacing.

The requirement is measured by removing the drive, so it is an upper bound on
the ladder above, at the drive's own slow edge. It says nothing about noise,
mismatch, layout parasitics or measured silicon.

## Replay

```bash
python3 sim/tb_flag_reset/generate.py --check
python3 -m sim.harness.cli run sim/tb_flag_reset --backend batch --max-workers 8 \
  --unit-timeout 1200 --max-units-per-job 23
python3 -m sim.tb_flag.release_control   # release-checker negative control
```

The last command is `tb_flag`'s release-checker control: four cases at
`ff_-40c_4.50v` on the local ngspice. It exits 0 when `released_long` accepts
the bench and rejects a clamped timer and a late re-assertion. Its fourth
case, the bench at `reltol=1e-3`, is reported and not required (#154).
[`20270102-024818-2eec447-release-control`](../tb_flag/records/20270102-024818-2eec447-release-control.json)
is that control on the detector with the latch pull-down `RQPD`
(`521abb1a…dcc7f5`), where the `reltol=1e-3` case releases. In
[`20261230-release-control-first-high`](../tb_flag/records/20261230-release-control-first-high.json),
taken before `RQPD`, it stays stuck. The result below also predates `RQPD`:
this bench has not been re-run on that detector. See
[Release-checker control](../README.md#release-checker-control-154).

## Result: adequately driven in simulation

[`20261230-062815-4745d83`](records/20261230-062815-4745d83.md) is `pass`,
45 of 45 points. It supersedes `20261230-054929-6b992f9`, whose post-drive
check did not require the drive to stay off. Detector netlist SHA-256
`17ba477f8e32d89e129b9d4b3dbd1273f08e22909d8d81adbb42977317e5dacc` (unchanged
since `697c28c`); PDK `open_pdks f6eeac7d…`; ngspice 47.

| Quantity | Worst over 45 points |
|---|---|
| Margin, drive − requirement | 151 ns at `ff_-40c_5.50v` (2 ns and 0.5 ns) |
| Slack, settled to end of drive | 150 ns at `ff_-40c_5.50v` |
| Requirement, after crossover | at most 0 ns on the ladder (±5 ns) |
| Settle, after crossover | 1.7 ns at `ss_125c_4.50v` (±5 ns) |
| Drive change, 2 ns to 0.5 ns | 0.19 % |
| Observed after drive ends | at least 5.6 µs |

In all three resolved runs, at every point, drive stays off from its end to the
last sample, with Q below 0.001 VDD and QB above 0.999 VDD throughout. FLAG is
above 0.999 VDD at the last sample; it can be lower when drive ends.
At all 45 points the -5 ns cut failed to release and the 0 ns cut released.

The two failing corner/step pairs of the trimmed grid:

| Pair | Margin, 2 ns / 0.5 ns | Stuck state reproduced in this bench |
|---|---|---|
| `ff_-40c_4.50v`, 5 µs | 154.8 / 154.9 ns | yes: FLAG/VDD 0.015 at 19 ms |
| `ff_125c_5.00v`, 1 µs | 240.5 / 240.7 ns | no: the added elements change the step sequence |

The second pair's stuck state is reproduced on the unchanged row 4 fixture by
the [latch probe](../tb_flag/records/20261229-204919-a1bccec-latch.md).

**Cause.** The latch needs RCMP for only a few nanoseconds past crossover, and
the loop supplies at least 150 ns. In the one stuck waveform inspected by hand
(`ff_-40c_4.50v`, 5 µs, reltol 1e-3), a single accepted step of about 400 ns
spanned the whole transition and landed on the balance point. A stiff
integrator taking a step much longer than the latch time constant damps the
unstable mode instead of following it. The correction is therefore in the
bench: the row 4 10 nF runs use reltol 1e-4. It is a tolerance that gave
correct results here, not a guarantee against such a step on another circuit.

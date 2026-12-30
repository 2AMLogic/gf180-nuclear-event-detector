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
| released | after the drive ends: Q ≤ 0.1 VDD, QB ≥ 0.9 VDD, FLAG ≥ 0.7 VDD | all three resolved runs |

`rep0` (cut 1 µs early) must **not** release: it shows the requirement
measurement can see a failed reset.

The resolved runs force short steps only around reset, with the edges of an
isolated pulse source. Two use reltol 1e-4 (2 ns, 0.5 ns) and one the grid's
reltol 1e-3 (2 ns). Each log holds RCMP, Q, QB, CSET and FLAG at fixed offsets
from the crossover (`WAVE` headers, `w_*` lines). The `g5u` / `g1u` runs repeat
the grid's own settings and print the same signals around the RCMP rise.

`meas` returns the crossover instant to 7 significant digits (10 ns steps at
8-12 ms). Drive, requirement and settle each carry about +/-5 ns. Margin and
slack are differences within a run, so the rounding cancels in them.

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

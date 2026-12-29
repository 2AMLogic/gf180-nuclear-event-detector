# tb_immunity (power-up case only)

Target-spec row 6, decision record 0006: the flag must stay released while the
supply comes up. **The supply-step and supply-ripple cases of row 6 are not
benched yet.**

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

## Result

**The power-up case of row 6 fails.** Record
[`20261229-034830-8d8bdad`](records/20261229-034830-8d8bdad.md), schematic netlist, `C_total` 10 nF:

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

The design fault is filed as issue #100.

The record holds one `C_total` and no Monte Carlo. `record` writes the checks,
the choice of `C_total`, the step limits and the `V_ref` settling criterion
into each record under `records/`. Records are append-only.

The [post-ramp pulse check](post_ramp/README.md) exercises latch assertion
and release at both settings on the circuit with `RQPD`. The power-up grid
record above predates the common-gate input and the latch pull-down.

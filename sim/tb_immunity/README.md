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

**No record has been minted yet: the grid has not run.** `record` writes the
checks, the choice of `C_total`, the step limits and the `V_ref` settling
criterion into each record under `records/`. Records are append-only.

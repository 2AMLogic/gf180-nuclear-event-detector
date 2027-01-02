# Status

The design-stage summary for `gf180-nuclear-event-detector`. This file is the
repository's living status surface: it changes as work lands, which is why it
is kept apart from `README.md` (see [`signoff/README.md`](signoff/README.md),
item 10) and why nothing in the signoff evidence pins its bytes.

```
Area (measured, post-layout): not yet measured
Design stage: schematic-sim
```

<!-- A chip-level integrator reads the two fields above without parsing the
     prose below. Keep the values current and preserve the location, spelling
     and order of the keys.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the area bound is the Area row of the target-specification
     table in README.md and spec/target-spec.md. Until a layout exists, the
     literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**2027-01-02 · `main` at `82ee1a735`.** The [signoff report](signoff/signoff-report.json)
grades 3 of 11 T1 items `met` — design sources (1), testbenches shipped (9)
and repo hygiene (10). The schematic and derived SPICE netlist are committed
and attested. The [simulation records](sim/README.md#experiments) under
`sim/tb_*/records/` include passing deterministic runs for sensing
bias, FLAG, built-in TEST, power-up and standby on this netlist. [Full corner
and statistical verification remain incomplete](ROADMAP.md#where-it-stands).
There is no layout or silicon yet.

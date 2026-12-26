# Variation-source model check

**This is a model check. It makes no claim about the detector.**

It shows that global and local variation each act in the Monte Carlo model
setup, as `spec/target-spec.md` § "Statistical verification" requires before
any statistical run of rows 2 and 4 can count.

## Bench

`circuit.spice`, at 27 °C:

- two identical diode-connected `nfet_06v0` (10 µm / 1 µm), 10 µA each;
- one `ppolyf_u_1k_6p0` resistor (2 µm × 100 µm), 10 µA;
- two probe nodes that report the switch values ngspice evaluated.

The model setup is that of the joint population: `design.ngspice`, then the
`statistical` and `res_statistical` sections of `sm141064.ngspice`, then the
two switches. The PDK revision is the one pinned in `sim/toolchain.json`:
each request declares that revision's stamp in `models.pdk_expect` with
`require_pdk_match`, and `check.py` refuses a report whose worker stamp differs.

| request | `sw_stat_global` | `sw_stat_mismatch` |
|---|---|---|
| `both_off.request.json` | 0 | 0 |
| `global_only.request.json` | 1 | 0 |
| `mismatch_only.request.json` | 0 | 1 |
| `both_on.request.json` | 1 | 1 |

Every case uses the same 20 seeds, 101 to 120 (`seed_mode: "sequential"`, so
each sample's `.options seed=` is `101 + index`). The requests set both
switches with `.param` cards in the case netlist, which follow the defaults
in the composed deck.

`klt sim` can set the mismatch switch itself (`monte_carlo.mismatch_scale`),
but not `sw_stat_global`. Both switches are set the same way here, so that one
netlist per case states them and the two probe nodes check what ngspice
evaluated.

`generate.py` writes the netlists and requests. `check.py` grades them.

## Run

```
python3 -m sim.mc_model_check.generate
cd sim/mc_model_check
klt sim --batch-set both_off.request.json global_only.request.json \
    mismatch_only.request.json both_on.request.json both_on.request.json \
    --wait-for-capacity 600 -o /tmp/mc-model-check --format json
```

Copy the five `report.json` files into a **new** `records/<record-id>/`
directory as `both_off.json`, `global_only.json`, `mismatch_only.json`,
`both_on.json` and `replay.json`. The reports are under `/tmp/mc-model-check/`
in one directory per request; `replay.json` is the second `both_on` run, in
`both_on-4/`. Then:

```
python3 -m sim.mc_model_check.check sim/mc_model_check/records/<record-id>
```

`check.py` also refuses a report whose netlist digests or `monte_carlo`
settings are not the committed ones, or a replay that is the same job as
`both_on`. The report does not name the model sections; they are fixed by the
committed requests.

**When the fleet is full.** A member whose launch is still refused at the end
of the wait ends `not_launched`, and its job stays queued: cancel it with
`klt sim --cancel <job id>` (the id is in the aggregate envelope) before
submitting the request again. `--capacity-retries N` repeats a refused
member's wait up to N more times, but each repeat queues a new job and cannot
withdraw the earlier one (klayout-tools#10053), so cancel those too. A report
that does come back binds to its committed request just the same whichever
submit produced it, so the record may gather reports from several submits.

Records are append-only, as elsewhere under `sim/`. The first record is
`records/20261225-222447-d23ae45/` (`record.md` beside the five reports):
global variation moves the MOS gate voltage and the resistor drop, local
variation moves the matched-gate difference, and the resistor has no local
term.

## Grading

Tolerance: 1 µV, for "repeats", "agrees" and "varies". The record compares it
with the range measured with both switches off.

| case | requirement |
|---|---|
| both off | every voltage and the matched difference repeat; the difference is zero |
| global only | gate voltages and resistor drop vary; the matched gates agree |
| mismatch only | the matched difference varies |
| both on | every voltage and the difference vary (a sanity check beyond the spec's three) |

## Limits of this check

- **Resistor local variation is expected not to be covered.**
  `spec/decisions/0004-flag-output.md` documents that the poly resistor's local
  term ships disabled. The first record confirms it: the resistor drop repeats
  with mismatch only. `check.py` reports it, and it is not counted as coverage.
- **Departure from the spec: the reports are not graded with `klt yield`.**
  The requirements are about spread across seeds, which `klt yield`'s
  per-sample `min`/`max` limits cannot express; `check.py` grades them. The
  tool gap is filed as `2AMLogic/klayout-tools#11144`.
- It covers the MOS and resistor families only, at one temperature, one
  current and one geometry.

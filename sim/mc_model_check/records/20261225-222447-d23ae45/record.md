# 20261225-222447-d23ae45 — variation-source model check

**Status**: PASS
**Scope**: a check of the Monte Carlo **model setup**. It makes no claim about the detector.
**Run (UTC)**: first submit 2026-12-25T22:25:03Z; last report collected 2026-12-26T00:54:25Z.
**Bench commit**: `d23ae45` (`sim/mc_model_check/` as merged in PR #79; `generate.py` leaves it unchanged)
**Grader**: `python3 -m sim.mc_model_check.check sim/mc_model_check/records/20261225-222447-d23ae45` (output in the last section)

## What this record shows

`spec/target-spec.md` § "Statistical verification" requires the two variation sources to be checked separately, with the same model setup as the joint population, before a statistical run of rows 2 and 4 can count. Five `klt sim` Monte Carlo reports from the batch fleet, over the same 20 seeds, show:

- **Global variation acts.** With only `sw_stat_global` on, the MOS gate voltage and the resistor drop both vary across seeds (ranges 0.0834 V and 0.0993 V), and the matched gates agree.
- **Local variation acts, in the MOS family.** With only `sw_stat_mismatch` on, the matched-gate difference varies (range 0.0152 V).
- **The resistor has no local variation in this model.** With only mismatch on, the resistor drop repeats. That is not coverage: see § "Resistor local variation".
- **Numerical tolerance.** With both switches off every voltage repeats exactly, and the replay of `both_on` on a second fleet job deviates by 0 V. The recorded tolerance is 1 µV.

## Setup, as run

- **Seeds**: 101 to 120, fixed before the run and the same in every case (`seed_mode: "sequential"`, so sample *k* runs with `.options seed=101+k`). The derived `process_seed` and `mismatch_seed` of each sample:

| seed | process_seed | mismatch_seed |
|---|---|---|
| 101 | 790509417 | 1231292203 |
| 102 | 1368311711 | 1092811825 |
| 103 | 239397981 | 388943925 |
| 104 | 167045971 | 1807803363 |
| 105 | 308672104 | 213505466 |
| 106 | 736891602 | 1407123398 |
| 107 | 1353715087 | 951927966 |
| 108 | 1724930359 | 1440063754 |
| 109 | 1558178753 | 334657897 |
| 110 | 388018249 | 1562184327 |
| 111 | 1847580031 | 1862838171 |
| 112 | 989368428 | 1417059682 |
| 113 | 885967258 | 1778762719 |
| 114 | 693006599 | 2086818850 |
| 115 | 1169932744 | 1079149026 |
| 116 | 1038227110 | 484845338 |
| 117 | 1323368453 | 1058555290 |
| 118 | 517902534 | 1249507613 |
| 119 | 1886349134 | 136425303 |
| 120 | 1923180498 | 730454277 |

- **PDK revision**: gf180mcuD at `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the `pdk_version` pin in `sim/toolchain.json`). Every request declares that revision's `sources-sha256` stamp in `models.pdk_expect` with `require_pdk_match`. Each report's worker stamp is `sources-sha256` `4ca10280ae9f293aa1ff69f0060a52e0026929111bda881503717469b429ce67` (worker `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`), `pdk_stamp_comparison.status: match`, `required: true`.
- **Model sections**: `models.param_file` `libs.tech/ngspice/design.ngspice` first, then one section per device family from `libs.tech/ngspice/sm141064.ngspice`: `statistical` for MOS and `res_statistical` for the resistor (the request's single process corner, `joint`). No BJT, MIM-cap, diode or MOS-cap device is instantiated. The reports do not name the sections; they are fixed by the committed requests, which `sim/tests/test_mc_model_check.py` holds to `generate.py`.
- **Model file digests**, identical in all five reports: `sm141064.ngspice` `f6f4a96e18fc5ad1…`, `design.ngspice` `7e222f050318388f…` (client-side digests of the staged files; the worker's own comparison reports `match`).
- **Switch settings**, set by `.param` cards in each case netlist, which follow the defaults in the composed deck. Each report carries two probe nodes, `v(swg)` and `v(swm)`, that read back the values ngspice evaluated:

| report | request | `sw_stat_global` | `sw_stat_mismatch` | evaluated in every sample |
|---|---|---|---|---|
| `both_off.json` | `both_off.request.json` | 0 | 0 | 0 / 0 |
| `global_only.json` | `global_only.request.json` | 1 | 0 | 1 / 0 |
| `mismatch_only.json` | `mismatch_only.request.json` | 0 | 1 | 0 / 1 |
| `both_on.json` | `both_on.request.json` | 1 | 1 | 1 / 1 |
| `replay.json` | `both_on.request.json` (second run) | 1 | 1 | 1 / 1 |

- **Circuit and conditions**: `circuit.spice` at 27 °C — two identical diode-connected `nfet_06v0` (10 µm / 1 µm) at 10 µA each, one `ppolyf_u_1k_6p0` resistor (2 µm × 100 µm) at 10 µA. Analysis `op`; measurements `v(g1)`, `v(g2)`, `v(g1)-v(g2)`, `v(r1)`.
- **Engine**: ngspice 47 on the fleet workers (`/usr/local/bin/ngspice`; CPU by instance family — `c7i`: `Intel(R) Xeon(R) Platinum 8488C`; `m6i`: `Intel(R) Xeon(R) Platinum 8375C CPU @ 2.90GHz`), worker init `set num_threads=1 set numdgt=12`, `threads_per_worker: 1`. The client's ngspice build differs (`engine_build_comparison.status: mismatch`); no local result is part of this record.

## Fleet jobs

| report | job | instance | launched (UTC) | collected (UTC) | capacity wait | samples |
|---|---|---|---|---|---|---|
| `both_off.json` | `klt-sim-d729a9335b53` | `m6i.4xlarge` (Spot, done) | 2026-12-26 00:24:30 Z | 2026-12-26 00:25:04 Z | 137 s over 3 attempt(s) | 20 of 20 pass, 0 error, 0 fail |
| `global_only.json` | `klt-sim-1eb19a110f25` | `c7i.4xlarge` (Spot, done) | 2026-12-25 22:27:15 Z | 2026-12-25 22:27:50 Z | 27 s over 1 attempt(s) | 20 of 20 pass, 0 error, 0 fail |
| `mismatch_only.json` | `klt-sim-2fc88a0d42ac` | `c7i.4xlarge` (Spot, done) | 2026-12-26 00:53:51 Z | 2026-12-26 00:54:25 Z | 60 s over 2 attempt(s) | 20 of 20 pass, 0 error, 0 fail |
| `both_on.json` | `klt-sim-ec98d792b5e6` | `m6i.4xlarge` (Spot, done) | 2026-12-26 00:15:00 Z | 2026-12-26 00:15:34 Z | 381 s over 4 attempt(s) | 20 of 20 pass, 0 error, 0 fail |
| `replay.json` | `klt-sim-d6ac95ce90b9` | `c7i.4xlarge` (Spot, done) | 2026-12-25 22:31:34 Z | 2026-12-25 22:32:11 Z | 59 s over 2 attempt(s) | 20 of 20 pass, 0 error, 0 fail |

The `replay` job is a second run of the `both_on` request, not a copy of its report.

## Observed ranges over the 20 seeds

Peak-to-peak range (`max − min`) of each voltage and of the matched-pair difference, in volts:

| case | quantity | min (V) | max (V) | max − min (V) |
|---|---|---|---|---|
| both_off | v_gate1 | 0.841586041 | 0.841586041 | 0 |
| both_off | v_gate2 | 0.841586041 | 0.841586041 | 0 |
| both_off | v_gate_diff | 0.000000000 | 0.000000000 | 0 |
| both_off | v_res | 0.507416510 | 0.507416510 | 0 |
| global_only | v_gate1 | 0.788176316 | 0.871528767 | 0.0834 |
| global_only | v_gate2 | 0.788176316 | 0.871528767 | 0.0834 |
| global_only | v_gate_diff | 0.000000000 | 0.000000000 | 0 |
| global_only | v_res | 0.454966890 | 0.554311298 | 0.0993 |
| mismatch_only | v_gate1 | 0.838571933 | 0.847955675 | 0.00938 |
| mismatch_only | v_gate2 | 0.837547185 | 0.850389141 | 0.0128 |
| mismatch_only | v_gate_diff | -0.007840447 | 0.007347059 | 0.0152 |
| mismatch_only | v_res | 0.507416510 | 0.507416510 | 0 |
| both_on | v_gate1 | 0.785474903 | 0.868668960 | 0.0832 |
| both_on | v_gate2 | 0.789210126 | 0.876520057 | 0.0873 |
| both_on | v_gate_diff | -0.007851096 | 0.007339562 | 0.0152 |
| both_on | v_res | 0.454966890 | 0.554311298 | 0.0993 |
| replay | v_gate1 | 0.785474903 | 0.868668960 | 0.0832 |
| replay | v_gate2 | 0.789210126 | 0.876520057 | 0.0873 |
| replay | v_gate_diff | -0.007851096 | 0.007339562 | 0.0152 |
| replay | v_res | 0.454966890 | 0.554311298 | 0.0993 |

**Tolerance against the both-off spread.** The tolerance is 1 µV (1e-06 V) for "repeats", "agrees" and "varies". With both switches off the largest range of any voltage is 0 V: every voltage prints the same 13-significant-digit value in all 20 samples, so the solver noise of this deck is below the print resolution, and the tolerance is above it. The smallest range that must count as "varies" is the matched-gate difference with mismatch only, 0.0152 V, which is 15188 times the tolerance.

## Requirements

| case | requirement | result |
|---|---|---|
| both_off | every voltage and the matched difference repeat; the difference is zero | pass |
| global_only | gate voltages and resistor drop vary; the matched gates agree | pass |
| mismatch_only | the matched difference varies | pass |
| both_on | every voltage and the difference vary (a sanity check beyond the spec's three) | pass |

The `check.py` output below grades these, and refuses each report that is not a fleet run of the committed request: netlist digests, `monte_carlo` settings, the pinned PDK stamp, the corner, the seed list, and a replay that is a different job from `both_on`.

## Replay

The second `both_on` job repeats every voltage of the first, seed by seed. The largest deviation over the four voltages and 20 seeds is 0 V, within the recorded tolerance of 1 µV (1e-06 V). The two jobs ran on different instance families: `both_on` on a `m6i.4xlarge`, `replay` on a `c7i.4xlarge`.

## Resistor local variation

**None.** With only mismatch on, the resistor drop has the same value in all 20 seeds (range 0 V), and with both switches on it equals the drop of the `global_only` run at every seed. `ppolyf_u_1k_6p0` therefore has no instance-local variation in the pinned model. The reports say the same themselves: `environment.monte_carlo.family_mismatch` lists the `resistor` family as `active: false` in all five runs.

This is **not coverage** of the resistor's local variation. `spec/decisions/0004-flag-output.md` documents that the pinned poly model has no instance-local mismatch term (`mis_r` defaults to 0 and the Pelgrom-style sigma ships commented out), and that the local-spread contribution of the timing resistance stays unverified until a characterized bound exists. This record changes nothing there.

## Departures

- **The reports are not graded with `klt yield`.** The requirements here are about the spread across seeds and about agreement between two runs; `klt yield`'s per-sample `min`/`max` limits cannot express either. `check.py` grades them instead. The tool gap is filed as `2AMLogic/klayout-tools#11144` (open).
- **The switches are set from the netlist, not from a request field.** `klt sim` has `monte_carlo.mismatch_scale` for `sw_stat_mismatch` but no field for `sw_stat_global`, so each case netlist sets both switches with `.param` cards after the defaults. The two probe nodes confirm the evaluated values, so no requirement is dropped.
- **Several submits, not one.** The README's single `--batch-set` submit launched two of its five members (`global_only` and `replay`). The fleet refused the other three with `batch_no_capacity` (shared vCPU budget) at every attempt of their 600 s wait, so they ended `not_launched`. Each was then submitted again, one request per submit with a longer `--wait-for-capacity`, and each launched when the fleet's budget opened: `both_on` and `both_off` about two hours after the first submit, `mismatch_only` half an hour later still. Jobs left queued by a refused submit were cancelled with `klt sim --cancel`. Every report in this record is from a fleet job; nothing was run locally.

## Limits of this record

One temperature, one current and one geometry per device; the MOS and resistor families only; 20 seeds. It shows that each source acts in this setup. It does not size either one, and it is not a statistical run of the detector.

## `check.py` output

`python3 -m sim.mc_model_check.check sim/mc_model_check/records/20261225-222447-d23ae45`, at this commit:

```
| case | quantity | min (V) | max (V) | max - min (V) |
|---|---|---|---|---|
| both_off | v_gate1 | 0.841586041 | 0.841586041 | 0 |
| both_off | v_gate2 | 0.841586041 | 0.841586041 | 0 |
| both_off | v_gate_diff | 0.000000000 | 0.000000000 | 0 |
| both_off | v_res | 0.507416510 | 0.507416510 | 0 |
| global_only | v_gate1 | 0.788176316 | 0.871528767 | 0.0834 |
| global_only | v_gate2 | 0.788176316 | 0.871528767 | 0.0834 |
| global_only | v_gate_diff | 0.000000000 | 0.000000000 | 0 |
| global_only | v_res | 0.454966890 | 0.554311298 | 0.0993 |
| mismatch_only | v_gate1 | 0.838571933 | 0.847955675 | 0.00938 |
| mismatch_only | v_gate2 | 0.837547185 | 0.850389141 | 0.0128 |
| mismatch_only | v_gate_diff | -0.007840447 | 0.007347059 | 0.0152 |
| mismatch_only | v_res | 0.507416510 | 0.507416510 | 0 |
| both_on | v_gate1 | 0.785474903 | 0.868668960 | 0.0832 |
| both_on | v_gate2 | 0.789210126 | 0.876520057 | 0.0873 |
| both_on | v_gate_diff | -0.007851096 | 0.007339562 | 0.0152 |
| both_on | v_res | 0.454966890 | 0.554311298 | 0.0993 |
| replay | v_gate1 | 0.785474903 | 0.868668960 | 0.0832 |
| replay | v_gate2 | 0.789210126 | 0.876520057 | 0.0873 |
| replay | v_gate_diff | -0.007851096 | 0.007339562 | 0.0152 |
| replay | v_res | 0.454966890 | 0.554311298 | 0.0993 |

Tolerance: 1e-06 V. Largest range with both switches off: 0 V.
Largest replay deviation: 0 V.
Resistor local variation: NONE (v_res repeats with mismatch only). It is not covered; see spec/decisions/0004-flag-output.md.

Result: PASS
```


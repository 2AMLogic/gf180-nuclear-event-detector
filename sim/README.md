# sim

Testbenches and PVT corner results (ngspice). `harness/` carries the generic
sim-harness-core scaffold (see `harness/README.md`); what is generic and what
is specific to this block is tabulated there (§ "Generic core vs specific to
this block").

## One command

From the repo root:

```
./sim/smoke.sh
```

runs the harness's own acceptance proof and exits 0 only if all steps hold:

1. **corner-bundle unit tests** (`python3 -m unittest discover -s
   sim/tests`) — every corner's composed deck carries one `.lib` card per
   device family (MOS, resistor, BJT, diode, MOS cap, MIM cap); no
   simulator or PDK needed.
2. **5 V selftest** (`python3 -m sim.harness.cli selftest sim/smoke-5v`) —
   the normal grid must meet the MOS, diode and resistor process-spread
   floors. With every family forced to typical, all three spreads must
   fall below their floors.
3. **Recorded 5 V run** (`python3 -m sim.harness.cli run sim/smoke-5v`) —
   checks the full default PVT matrix (5 corners × 3 temperatures × 3
   supplies) against the manifest and writes an append-only record under
   `sim/smoke-5v/records/<record-id>.md` with raw decks and logs in
   `sim/smoke-5v/corners/<record-id>/`.

CI runs exactly this script on every PR and every push to `main`
(`.github/workflows/smoke.yml`). Its pin step reads the three provisioning
inputs — the ngspice major, the open_pdks revision and the PDK variant — with
`python3 -m sim.ci_pin_check`: the pins go through the harness's own
`load_pins()` validation and the `python_min` floor through the harness's own
comparator, with the Python the job runs on and before anything is provisioned
(pinned by `tests/test_ci_pin_check.py`). Before the gate, and on every run,
CI also proves the PDK it restored or installed with
`python3 -m sim.ci_pdk_check`: the install the harness resolves must be the
configured variant under `PDK_ROOT` — never a fallback elsewhere on the
runner — at the revision `toolchain.json` pins, read through the harness's own
`find_pdk()` and `load_pins()` (pinned by `tests/test_ci_pdk_check.py`, no
PDK needed). Under the hood the CLI is the generic harness:
`python3 -m sim.harness.cli list|run|selftest` (see `harness/README.md`).

## Experiments

- `smoke/` holds the [records](smoke/records/), [corner decks and logs](smoke/corners/)
  and [netlist snapshots](smoke/netlist-snapshots/) from the retired 3.3 V
  bench. The 5 V bench covers the same harness checks in the block's
  [ratified supply domain](../spec/decisions/0007-supply-domain.md).
- `smoke-5v/` — the neutral 5 V harness smoke bench: a diode-connected 6 V
  NMOS (`nfet_06v0`) operating point plus a reverse-biased 6 V
  junction-diode leakage measurement and an n-poly resistor, over the default
  five corners. It proves the harness resolves 6 V-domain devices and
  switches the non-MOS model sections (diode, resistor) at every corner —
  each corner is a bundle of one `.lib` section per device family, so
  `ss`/`ff` skew those families too.
- `probes/` — committed single-operating-point probes that back a figure
  quoted in a spec decision record (currently `headroom_vgs.sh`, cited by
  `spec/decisions/0002-threshold.md`, `rint_series.sh`, cited by
  `spec/decisions/0004-flag-output.md`, and `gm_cj.sh`, cited by
  `spec/decisions/0003-speed.md`, `0001-sensing-element.md` and `0006-immunity.md`). One `ngspice -b` per call; not
  testbenches and not grid runs.
- `mc_model_check/` — Monte Carlo **model check**, not a claim about the
  detector: two matched 6 V NMOS and one poly resistor show that global and
  local variation each act in the joint-population model setup (see its
  README). Run through `klt sim`; graded by `check.py`. The record
  `records/20261225-222447-d23ae45/` passes: global and local variation each
  act, and the resistor has no local term. The tests grade that record,
  negative controls included.
- [`tb_immunity/`](tb_immunity/README.md) grades the three supply disturbances
  in row 6. Power-up record `20270102-113550-3bc726f` **passes** at 180 of 180
  points, at both step limits, on the current detector (#141). It supersedes
  `20270101-190026-cc973a1`, which passed on the detector before #141. The step and sine-ripple fixtures start
  with the rail settled and TEST at 0 V. The trimmed detector's archive, taken
  before `RQPD`, reports 180 passing steps and 450 passing ripple points. **Grid
  verification is incomplete** because the archive lacks per-unit fleet provenance.
  [Evidence correction](tb_immunity/records/20261230-062222-d7255c4-worker-provenance.md)
- `tb_threshold/` — detection threshold, target-spec row 2: DC rising and
  falling trips of the captured netlist at 10 µA and 1 mA over the 45-point
  grid, deterministic only. It is a `klt sim` request (DC sweeps per corner),
  not a `tb.json` fragment; see *Replaying `tb_threshold`*.
  Record [`20261229-092817-21146d8`](tb_threshold/records/20261229-092817-21146d8.md)
  grades the current detector over the deterministic 45-point grid (batch job
  `klt-sim-6339c02f7045`): **pass**, 0 of 90 setting/point rows miss. Worst
  `M_global` 0.932 (floor 0.92), worst hysteresis 0.338 x `I_set` (floor 0.30).
  It supersedes `20261229-004958-243a650` (fail, previous circuit); the causes
  and the change are in [`studies/threshold_transfer/`](studies/threshold_transfer/).
  Row 2's fixed-corner mismatch and joint-population runs are still open.
  `corners/20261225-105021-ae8cb1a/` holds only an earlier control and
  cross-check, which are not grid evidence. For the original JSON labels on
  trip currents, see the
  [archived report unit correction](tb_threshold/corners/20261229-004958-243a650/README.md).
  Its statistical extension is `tb_threshold/mc.py` (see *Statistical runs*
  below). **No selection or Monte Carlo request is committed**: the timing-pair
  trim (#105) changed the detector after that deterministic record, so the
  sample conditions cannot be derived until the grid is re-run. There is no
  statistical result; the latest statistical record's status is `error`.
- [`tb_flag_reset/`](tb_flag_reset/README.md) measures the 10 nF latch reset
  drive against the latch's switching requirement (#118).
- [`tb_response/`](tb_response/README.md) measures row 3 pulse capture and delay using
  the rising trip recorded for each setting and corner on the same detector.
  The pre-trim archive verifies the worker PDK for 33 qualifying pulses and
  their 33 half-step repeats. All 33 missed capture or exceeded the width
  limit. Worker evidence for the other 656 units is pending.
  [45-corner provenance correction](tb_response/records/20261230-043842-36e98b4-worker-provenance.json)
- `tb_flag/` measures the row 4 open-drain low voltage, contiguous pulse
  width and release against decision 0004. The nominal and fleet replay
  commands are under *Replaying `tb_flag`* below.
- [`tb_bit/`](tb_bit/README.md) exercises the internal TEST injection at both
  threshold and timing endpoints. The
  [45-point fleet record](tb_bit/records/20270102-114949-a5392ca.md) on the
  current detector **passes** all 360 normal and stressed cases, with no case
  missing or in error (#141). Widths are 7.92 to 12.32 µs at 10 pF and
  7.79 to 12.11 ms at 10 nF. The limiting delay is 129.9 ns against
  200 ns (`ss_125c_5.50v`, 10 µA, 10 pF, stress TEST). The smallest
  delivered/trip ratio is 1.68 against 1.25. The characterization passes and the
  disconnected control gives no assertion. It supersedes
  [`20261231-004840-ee9ed41`](tb_bit/records/20261231-004840-ee9ed41.md), which
  failed 36 cases on the 10 pF width at the nine `ss` points.

The standby and sensing-bias benches use a generated manifest and SPICE fragment.
Record [`20270102-161935-b1040b6`](tb_sense_bias/records/20270102-161935-b1040b6.md)
(`tb_sense_bias`, **pass**) grades row 1 on the current detector (#141) over
the full grid: 45 of 45 points, smallest net charge transfer 0.997 against 0.9,
lowest `V(SENSE)` 1.335 V (`ss` / 125 °C / 4.5 V). In its
[selftest](tb_sense_bias/records/20270102-161935-b1040b6-selftest.md), 192 of
192 measurements move across corners in the normal grid and none in the
sabotaged one. It supersedes `20270101-192207-ba10e25` (pass, on the detector
before #141, no selftest), which superseded `20261229-024233-d866546` (pass,
before the #94, #105 and #100 changes). That one superseded
`20261228-123012-631d066` (fail), which graded the previous input stage (issue
#90; see `studies/input_stage/`).

Record `20261228-133613-631d066` (`tb_standby`, fail) was taken on that
previous input stage. Record `20270102-114438-3bc726f` supersedes it and
**passes** at all 45 points on the current detector (#141). Every setting
settles with `FLAG` released, and the smallest margin is 241.7 µA (`ff` /
−40 °C / 5.5 V at 1 mA, limit 1490 µA). In its
[selftest](tb_standby/records/20270102-114438-3bc726f-selftest.md), 207 of 253
measurements move in the normal grid and none in the sabotaged one. The other
46 are the `settled` and `budgetmiss` flags, which hold their passing value at
every point.

The December 16 record `20261216-014222-8d697b7` graded the
archived versions of both benches. Earlier records stay as evidence.

The timing-resistor trim (#105) changed the detector after the `tb_threshold`
and `tb_response` records named in this file.
Where they say "current detector" they mean the one before the trim. Those
records have not been retaken on the trimmed circuit.

The latch pull-down `RQPD` (#100) changed the detector again, to netlist
SHA-256 `521abb1a…dcc7f5`. The faster timer comparator and the power-up clamp
(#141) changed it to the **current** netlist,
`967746787c28a80afc72fb0cf726430d450022a325b0bdc3131d0420b576af38`. These
records were taken on it:

| Bench | Record | Result |
|---|---|---|
| `tb_sense_bias` grid (row 1) | [`20270102-161935-b1040b6`](tb_sense_bias/records/20270102-161935-b1040b6.md) | pass, 45 of 45 points |
| `tb_sense_bias` selftest | [`20270102-161935-b1040b6-selftest`](tb_sense_bias/records/20270102-161935-b1040b6-selftest.md) | pass, control rejected as intended |
| `tb_flag` grid (row 4) | [`20270102-112049-3bc726f`](tb_flag/records/20270102-112049-3bc726f.md) | pass, 45 of 45 points |
| `tb_bit` grid (row 5) | [`20270102-114949-a5392ca`](tb_bit/records/20270102-114949-a5392ca.md) | pass, 360 of 360 cases |
| `tb_immunity` power-up (row 6) | [`20270102-113550-3bc726f`](tb_immunity/records/20270102-113550-3bc726f.md) | pass, 180 of 180 points |
| `tb_standby` grid (rows 7 and 8) | [`20270102-114438-3bc726f`](tb_standby/records/20270102-114438-3bc726f.md) | pass, 45 of 45 points |
| `tb_standby` selftest | [`20270102-114438-3bc726f-selftest`](tb_standby/records/20270102-114438-3bc726f-selftest.md) | pass, control rejected as intended |
| `tb_flag_reset` | [`20270102-112413-3bc726f`](tb_flag_reset/records/20270102-112413-3bc726f.md) | pass, 45 of 45 points |
| `tb_flag` nominal and width control | [`20270102-112113-3bc726f-nominal`](tb_flag/records/20270102-112113-3bc726f-nominal.json) | pass, control rejected as intended |
| `tb_flag` release control | [`20270102-112210-3bc726f-release-control`](tb_flag/records/20270102-112210-3bc726f-release-control.json) | pass |

Every other record named in this file predates it and has not been retaken,
including `tb_threshold`, `tb_response` and the supply-step and ripple grid.
Where this file says "current detector" for one of them, it means the detector
at that time.

- `tb_standby/` — rows 7 and 8 (records 0007, 0008): the inactive supply
  current at 23 `R_set` settings. The bench checks settling over its final
  50 µs and grades the budget at settled settings with FLAG released. It
  refines the original sweep near the smallest margin and a bias transition.
  Every interval between samples is unverified.
- `tb_sense_bias/` — row 1 (record 0001): the junction's quiescent reverse
  bias and capacitance, and the modelled photocurrent pulse (three peaks of
  the threshold range, both ends of the rise and decay ranges) measured at
  the mirror input, with the comparator-input response.

## Design benches are generated, and embed the detector

The harness refuses `.include` in a bench fragment (it owns every include),
so a design bench cannot pull in `design/gf180_nuclear_event_detector.spice`.
Each bench's `generate.py` embeds that derived subcircuit verbatim in its
fragment, followed by the bench's own stimulus, fixture and ammeters, and
writes the manifest beside it:

```bash
python3 sim/tb_standby/generate.py            # rewrite tb.json and the fragment
python3 sim/tb_sense_bias/generate.py --check # exit 0 if current, 1 if stale
```

`--check` re-derives both files from the committed detector netlist and
compares byte for byte (`sim/tests/test_design_benches.py` pins it, no
simulator needed), so both benches consume one source, and a schematic edit
that is re-derived without regenerating the benches fails CI. The fragment's
header carries the detector file's SHA-256; the harness freezes the fragment
into each record's bundle and snapshots it, so a record names the subcircuit
it ran.

Each bench may also carry a `summarize.py`: a `summarize(record, results,
tb)` hook whose Markdown lines the CLI appends to the record's Evidence
section, computed from the same results the verdict was read from (the
per-point margin and pulse tables). Its own SHA-256 is recorded beside them.

## Where the grid runs

`run` and `selftest` take `--backend local|batch`. `local` (the default, and
what `smoke.sh` and CI use) runs one `ngspice -b` per point in process.
`batch` (`sim/harness/fleet.py`) composes the same decks and submits the
whole grid as one `klt sim` deck-list job on the SPICE batch fleet, then
judges each returned unit by the same rule as a local point:

```bash
python3 -m sim.harness.cli run sim/tb_standby --backend batch --max-workers 8 --unit-timeout 3400
python3 -m sim.harness.cli selftest sim/tb_sense_bias --backend batch --corners tt,ff --max-workers 8 --unit-timeout 1200
```

Only the targets the worker must resolve itself are made portable -- the PDK
`.include`/`.lib` lines become `$PDK_ROOT/<variant>/...` and the frozen
fragment's path becomes `frozen/<name>`; anything else is refused before
upload, and the report's per-unit deck digest is checked against the retained
deck. A record from a fleet run names the job, the instance, the worker's
engine and its PDK stamp. The stamp must cover the executed models and match
the locally resolved PDK revision. Both batch commands check the worker's
engine against the ngspice pin. An explicit drift override records the
version discrepancy. `klt sim`'s own `--require-pdk-match`
is not used, because a deck-list unit that includes a file of its own is
reported not comparable under it. `--capacity-wait` (default 600 s) bounds a
launch refused for capacity; a refusal -- `klt`'s `batch_no_capacity` or
`batch_concurrency_cap`, read from its saved error envelope or its stderr --
is transient (exit 4, the code named) and never falls back to a local grid.
With `--submit-only`, exit 4 means the command launched nothing, so repeating
it in full is safe. A blocking command can also exit 4 after other jobs ran: a
shard collected beside a refused one, or a selftest grid that finished beside a
refused one. Nothing is recorded, and a full retry of that command runs and pays
for those jobs again.
A launch `klt` could not confirm (`batch_launch_unknown`) exits 1 even beside
a refused shard or grid: its job may still start, so collect or cancel the
job the message names before submitting the grid again. A split refusal also
exits 1 if its shard map is missing or fails to account for every shard.
In a blocking report, a shard held back before launch by a runner version
mismatch (`failed` with `runner_version_refusal`) counts as a known failure.
A refusal beside a confirmed launch of the same command (`partial_launch`)
also exits 1 and is not to be repeated as is: see
[When a submission is refused](#when-a-submission-is-refused).
The request as submitted, `klt`'s report and
transcript, and each unit's completion record are kept beside the points'
logs (`fleet-request.json`, `fleet/`). The report must contain exactly one
unit per submitted deck. A batch selftest stores its completion records in
`fleet/normal-units/` and `fleet/sabotaged-units/`.

## Replay the design benches

From the repository root with the pinned ngspice and PDK (`sim/toolchain.json`,
`sim/pdk.json`):

```bash
python3 sim/tb_standby/generate.py --check && python3 sim/tb_sense_bias/generate.py --check
python3 -m sim.harness.cli selftest sim/tb_standby --backend batch --corners tt,ff --max-workers 8 --unit-timeout 3400 --max-units-per-job 8
python3 -m sim.harness.cli selftest sim/tb_sense_bias --backend batch --corners tt,ff --max-workers 8 --unit-timeout 1200 --max-units-per-job 8
python3 -m sim.harness.cli run sim/tb_standby --backend batch --max-workers 8 --unit-timeout 3400 --max-units-per-job 8
python3 -m sim.harness.cli run sim/tb_sense_bias --backend batch --max-workers 8 --unit-timeout 1200 --max-units-per-job 8
```

These are the options the two December 28 records ran with (submitted with
`--submit-only` and collected with `--attach-from`, see below; the
`tb_sense_bias` record `20261229-024233-d866546` used 16 units per job, a
1,800 s unit timeout and `--capacity-wait 3600`, and the current one ran as a
single 45-unit job with a 1,200 s timeout): eight workers, two-corner
negative controls, and `--max-units-per-job 8`, which splits a grid into
concurrent fleet jobs of at most eight points under the fleet's 3,600 s job
ceiling; the record then lists every job. The unit timeout is per bench.
`tb_sense_bias` fits 1,200 s (slowest point 433 s). The corrected `tb_standby`
does not: ten of its 45 points ran past 1,200 s (two at 4.50 V, three at
5.00 V, five at 5.50 V) and the slowest (`fs_125c_5.50v`) took 2,224 s, so it
needs the 3,400 s timeout shown. For a correction, append
`--supersedes <id of the record being replaced>` to each `run` command. A
successful `selftest` saves `selftest-result.md` in the printed workspace. Use
`python3 -m sim.harness.selftest_summary <workspace>` to print it for the
new record's companion. Older workspaces without this validated result
require collection or a fresh selftest.

`run` mints a new append-only record under `<bench>/records/` and exits with
the record's verdict (0 for `pass` or `characterized`, 1 for `fail` or
`error`): a failing record is evidence and is committed as such. A record is
never edited; a rerun after a design change mints a new one with
`--supersedes <prior record id>`. On a host that is meant to simulate, drop
`--backend batch` to run the same decks locally.

New fleet submissions run one ngspice thread per unit (`set num_threads=1`),
because a worker runs units side by side. With ngspice's default, the first eight
`tb_flag` units of a submission all hit the 600 s unit timeout; with one
thread the whole grid simulated. The unit times quoted above predate this.

### Collecting jobs in a later session

On a batch submit host, set `bench` to either design bench. These two commands
return after launch. Each prints its scratch workspace and job IDs. Keep each
workspace on persistent storage, including the submitted `.spice` decks and
its `frozen/` and `fleet/` trees.
`--workdir DIR` selects the parent directory.

```bash
bench=sim/tb_standby
batch=(--backend batch --max-workers 8 --unit-timeout 3400 --max-units-per-job 8)  # 1200 for tb_sense_bias
python3 -m sim.harness.cli run "$bench" "${batch[@]}" --submit-only
python3 -m sim.harness.cli selftest "$bench" "${batch[@]}" --corners tt,ff --submit-only
```

In the collection session, repeat the bench and batch options. Set
`grid_workspace` and `selftest_workspace` to the two paths printed at
submission. The grid command writes the superseding record. The selftest
command grades both its normal and sabotaged jobs and prints a **new**
workspace containing the validated `selftest-result.md`.

```bash
# the record being replaced; for tb_sense_bias: 20270102-161935-b1040b6
prior_record=20270102-114438-3bc726f
python3 -m sim.harness.cli run "$bench" "${batch[@]}" --attach-from "$grid_workspace" \
  --supersedes "$prior_record"
python3 -m sim.harness.cli selftest "$bench" "${batch[@]}" --corners tt,ff \
  --attach-from "$selftest_workspace"
```

Collection uses KLT's `--attach` and starts zero jobs. It validates the original
frozen manifest, fragment and request, and preserves the original deck bytes
for jobs submitted with either thread setting. It verifies each worker's deck
and included-fragment digests along with the worker PDK and engine.
A previous blocking run can be collected from its `corners/<record-id>/` bundle
(run) or scratch workspace (selftest) if its job receipt or shard map survives.
An unfinished shard prevents a record. The KLT transcript in `fleet/` and the
original shard map identify launches that still need attention.

#### When a submission is refused

The exit code of a refused `--submit-only` says whether the whole command may
be submitted again. `run` and `selftest` start a new workspace every time, so
a repeated command launches every one of its jobs again.

| Exit | Code in the message | What was launched | A full retry |
| --- | --- | --- | --- |
| 4 | `batch_no_capacity` or `batch_concurrency_cap`, `Transient` | Nothing. | Safe. |
| 1 | `partial_launch`, with the refusal code | At least one job is confirmed and may be running. | Not until every launched job is cancelled. |
| 1 | `batch_launch_unknown` | A job may still start, or the shard map does not say what was launched. Any job known to be launched is named as well. | Not until each named job is collected or cancelled, and a map the message calls unclear has been checked against the fleet's jobs. |

A partial launch is a split grid with a shard `klt` confirmed beside one it
refused, or a selftest with one grid submitted and the other refused. The
message names each confirmed job by shard or by grid, and the file that
records it in the printed workspace: `fleet/out/batch-shards.json` (its
`launched` rows; a refused shard is back to `submitted` and is listed as not
started), or `fleet/normal-submission.json` or
`fleet/sabotaged-submission.json`. Nothing is resubmitted, simulated locally
or recorded. Check a job from that workspace with the request it belongs to,
and cancel it the same way:

```bash
klt sim fleet-request.json --job-status <job id>   # normal-/sabotaged-fleet-request.json for a selftest grid
klt sim fleet-request.json --cancel <job id>
```

**Check the map before continuing a split submission.** Each planned shard
needs a distinct index and job ID, and the slices must cover the requested
decks in order. If the map is missing or incomplete, check the fleet's jobs
against the original request. Starting KLT without the map can run paid work
twice. The transcript in `fleet/*klt-stderr.txt` keeps KLT's full error,
including advice for a single grid. Follow the harness's recovery instructions
for the whole command.

Collection with `--attach-from` starts no jobs. A selftest workspace can be
collected only once **both** grids are fully launched. The harness gives a
KLT command for each grid that needs one only when every such grid has a
complete map and all launch outcomes are known. If an unsplit grid was
refused, cancel the launched jobs before submitting the selftest again.

For an interrupted or partially launched **split detached submission** with
an intact map and known launch outcomes, use the original request and output
directory to start the remaining eligible shards. Run this example from the
submission workspace.

```bash
klt sim fleet-request.json --backend batch --format json --submit-only \
  --wait-for-capacity 600 -o fleet/out
```

For a selftest use the corresponding `normal-fleet-request.json` with
`fleet/normal-out`, or `sabotaged-fleet-request.json` with `fleet/sabotaged-out`.
The split request specifies a 3,600 s wall-time budget per job. KLT uses
that explicit budget even when the sum of the concurrent units' timeouts
is larger.

That resubmission launches only shards that were never launched. A shard
whose Spot instance was reclaimed mid-run (`klt sim --job-status <job id>`
reads `interrupted`) is not relaunched by it, `klt sim --resume` refuses the
retained shard map of these decks because they load worker-resolved `.lib`
sections, and the fleet's own reconcile did not relaunch two such shards
within 50 minutes while the records above were taken. When that happens,
submit the grid again with `--submit-only` and collect the new workspace; an
unfinished shard in the old one prevents its record.

## Replaying `tb_flag`

A 1 µs TEST pulse at the 10 µA setting drives the comparator after 2 µs
of reset-initialized operation. The bench checks Q, QB and FLAG throughout
that initial period. To qualify the trigger, TRIG must start low, rise
through 0.3 VDD by FLAG assertion and reach 0.7 VDD during TEST on the
same excursion. At each endpoint the bench measures the minimum FLAG voltage
during the first pulse, times the interval between the first falling and
next rising 0.3 VDD crossings, and checks for 0.7 VDD before another
assertion. Both receiver levels use instantaneous VDD. A separate operating
point holds the latch on to measure settled low voltage with the same 10 kΩ
pull-up to VDD.

### Pre-layout capacitance budgets

| Node | Nominal total | Pad | Estimated DUT pin at nominal | Other fixture | External component |
|---|---:|---:|---:|---:|---:|
| CSET | 10 pF | 2.966 pF | 0.106 pF | 0.50 pF | 6.428 pF |
| CSET | 10,000 pF | 2.966 pF | 0.106 pF | 0.50 pF | 9,996.428 pF |
| FLAG | 10 pF | 2.79 pF | 0.076 pF | 2.134 pF | 5 pF receiver |

The shorter timer input pair (#141) cut the CSET pin estimate from 1.697 pF.
Records before #141 used 4.837 pF and 9,994.837 pF external parts.

The external timing parts stay fixed on the grid. The CSET pad estimate is
the midpoint of the 2.845–3.087 pF `in_s` PAD range in decision 0004.
At each point a separate transient holds the latch on and drives CSET
from zero to the operating reference voltage and back. Both ramps take
200 µs. Subtracting the two signed pin-current integrals cancels the
steady conductive current over the same bias range. Dividing by twice
the measured voltage swing gives the pin capacitance estimate. A 1 MHz
admittance measurement at the asserted FLAG pin sets the remaining receiver
fixture capacitance to reach 10 pF. The pulse runs disconnect the measurement
sources and release the latch holds.

The record reports the effective resistance from the DC terminal voltage
and current of the operating series pair. With `r = R_int / 1 MΩ` and
`c = C_total / C_nom`, each endpoint has three signed errors in points of
the fixed 10 µs or 10 ms nominal. The limits on `100(r − 1)`,
`100r(c − 1)` and `100(W/W0 − rc)` are ±24, ±4 and ±2 respectively.
The 10 ms simulation runs twice at every point, with 5 µs and 1 µs
maximum steps. The grid record reports their width difference and the
worst measured width and allocations.

Pad, component and fixture tolerances and the frequency dependence of the
pin loads remain unverified. The midpoint pad alone has a ±0.121 pF
spread in the cited Liberty data. The resistance voltage coefficient,
instance-local spread and physical junction leakage at the VDD-tied well
(decision 0007) also remain unverified.

### Current grid result: pass (#141)

[`20270102-112049-3bc726f`](tb_flag/records/20270102-112049-3bc726f.md) meets
every row 4 check at all 45 points on detector `96774678…76af38`. It supersedes
`20261230-054929-6b992f9` (fail). The limits, loads, receiver and solver
settings are unchanged. Only the nominal pin estimate moved with the circuit.

| Check | 10 pF, before (`20261230-054929-6b992f9`) | 10 pF, now | 10 nF, now (both steps) |
|---|---:|---:|---:|
| Width, 7–13 µs or 7–13 ms | 9.03 to 13.96 µs, 9 misses | **7.92 to 12.32 µs** | 7.79 to 12.11 ms |
| Width at the nine `ss` points | 13.36 to 13.96 µs | **12.05 to 12.32 µs** | — |
| Resistance share (±24 points) | -21.69 to +21.66 | -21.69 to +21.66 | -21.69 to +21.66 |
| Capacitance share (±4 points) | -1.32 to +0.96 | -0.02 to +0.03 | within ±0.001 |
| Residual (±2 points) | +10.46 to +19.25, 45 misses | **+0.90 to +1.58** | -0.65 to -0.34 |
| Largest low, settled or pulse (≤1.0 V) | 0.066 V | 0.066 V | 0.066 V |
| Released to 0.7 VDD | 45/45 | 45/45 | 90/90 |

The limiting point is `ss` / 125 °C / 5.5 V for both the width (0.68 µs of
margin) and the residual (0.42 points, 42 ns). The 5 µs minus 1 µs width is
-0.040 to +0.012 µs. At tt / 5 V / 27 °C the
[nominal run](tb_flag/records/20270102-112113-3bc726f-nominal.json) measures
9.988 µs and 9.825 ms. Its two control fixtures measure 10.000 and 14.000 ms,
and the second fails the width and resistance checks as intended.

The comparator change is in the
[timer study](studies/timer_comparator/README.md#adoption-with-a-power-up-clamp-141).
The sections below describe earlier detectors.

### Measured result on the trimmed detector (#105)

This detector has both timing-resistor body lengths trimmed by 0.974
(#105; netlist SHA-256
`17ba477f8e32d89e129b9d4b3dbd1273f08e22909d8d81adbb42977317e5dacc`).
At tt / 5 V / 27 °C the driver held on measured 0.03861 V, both pulses
released, and the widths were 11.2807 µs at 10 pF and 9.85286 ms at 10 nF.
The 10 pF residual was +14.10 points against its ±2-point allocation (#96);
the 10 nF checks passed. The two control widths were 9.99997 ms and
13.99998 ms, and the raised fixture failed the width and resistance checks as
intended. [Nominal measurements](tb_flag/records/20261229-195846-ed62732-nominal.json)
and [raw logs](tb_flag/corners/20261229-195846-ed62732-nominal/).

### Earlier grid results: fail

Two 45-point fleet grids used the same fixture, PDK
(`open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`) and engine
(ngspice 47). They differ only in the two resistor lengths.
[Baseline](tb_flag/records/20261229-195907-9794d00.md) is the detector before
the trim (netlist `3e4c34f26e5ff1fd9a79880856d6c09c39c90ce4adc7c73196db9286ea2bbde4`).
[Trimmed](tb_flag/records/20261229-195907-f11758b.md) is the current detector.
It supersedes the pre-#94 record
[`20261229-112721-3d0bc2c`](tb_flag/records/20261229-112721-3d0bc2c.md).
All 45 points simulated in both.
Each record's R column is the signed share at each point, so `R_int` in MΩ is
1 + R/100.

| Check | Baseline, 10 pF / 10 nF | Trimmed, 10 pF / 10 nF |
|---|---|---|
| Resistance share `r - 1` (±24 points) | 42/45 / 42/45, -19.60 to +24.90 | **45/45 / 45/45**, -21.69 to +21.66 |
| Capacitance share (±4 points) | 45/45, -1.36 to +0.99 / within ±0.002 | 45/45, -1.32 to +0.96 / within ±0.002 |
| Residual (±2 points) | 0/45, +10.57 to +19.46 / 45/45 | 0/45, +10.46 to +19.25 / 44 measured, all pass |
| Width within ±30 % | 36/45, 9.26 to 14.30 µs / 45/45, 8.02 to 12.47 ms | 36/45, 9.03 to 13.96 µs / 44/45, 7.81 to 12.15 ms |
| `V_OL` settled / pulse (at most 1.0 V) | max 0.066 / 0.065 V | max 0.066 / 0.065 V |
| Release to 0.7 VDD | 45/45 / 45/45 | 45/45 / **44/45** |
| 10 nF width, 5 µs step minus 1 µs step | -0.65 to +0.04 µs | -0.49 to +0.02 µs (43 points) |

- The trimmed resistance range is from `ff_27c_4.50v` to `ss_125c_5.50v`,
  leaving 2.31 points to the lower bound and 2.34 to the upper.
- The nine 10 pF width misses are the nine `ss` points in both grids. The
  10 pF residual is examined under #96 below and tracked by #114.
- In the trimmed grid, FLAG stayed low at 10 nF in the 5 µs run of
  `ff_-40c_4.50v` and in the 1 µs run of `ff_125c_5.00v`. The other step size
  at each of those points released. The affected width, residual and step
  difference are unmeasured in that record.

### Flag latch at its balance point

In both unreleased runs `Q` and `QB` are equal at mid-level, the unstable
balance point of the NOR latch. The baseline circuit does the same at other
maximum steps, and both circuits release in every probed case at
`reltol=1e-4`. [Probe](tb_flag/records/20261229-204919-a1bccec-latch.md);
replay with `python3 -m sim.tb_flag.latch_probe`. So the trim did not
introduce this. The follow-up below traces it to the solver tolerance. Silicon
behaviour is unverified.

### Release fix and reset margin (#118)

The reset drive is adequate in simulation: it outlasts the latch's requirement
by at least 150 ns over the 45 points
([`tb_flag_reset`](tb_flag_reset/README.md)). The stuck state comes from the
solver tolerance, so the circuit is unchanged and the row 4 10 nF runs now use
`reltol=1e-4`.
[`20261230-054929-6b992f9`](tb_flag/records/20261230-054929-6b992f9.md)
is the row 4 record on the trimmed detector. It supersedes `20261230-005836-ca44d63`, which
superseded the trimmed grid above but checked only that FLAG reached the high
level once. It is `fail`:

- All 90 10 nF transients (45 points at 5 µs and 1 µs) release, with no 10 nF
  check missed. FLAG stays at or above 0.7 VDD from its first qualifying high
  to the 20 ms observation end. The smallest hold margin is 0.9 mV at 5 µs and
  5.0 mV at 1 µs; the minimum includes that first sample just past the
  threshold, so it depends on the step sequence. The 5 µs minus 1 µs width is
  -0.073 to +0.004 µs.
- `V_OL` settled and pulse are at most 0.066 V at both endpoints.
- At 10 pF the residual allocation misses at all 45 points and the width at the
  nine `ss` points (#96, #114). All widths equal those of the superseded record.

### Release-checker control (#154)

`python3 -m sim.tb_flag.release_control` runs four cases at `ff_-40c_4.50v`,
10 nF, 5 µs maximum step, on the local ngspice. It exits 0 when
`released_long` accepts the bench and rejects two injected faults: a clamped
timer, which never releases, and a late re-assertion, which releases and is
pulled low at 15 ms. Each of the three must simulate, assert and run to 20 ms,
and a fault counts as rejected only when `released_long` itself fails. The
fourth case repeats the bench at ngspice's default `reltol=1e-3`. It is
recorded with the others and is not required.

| Record | Detector | Bench | Clamped timer | Late re-assertion | `reltol=1e-3` | Control |
|---|---|---|---|---|---|---|
| [`20270102-112210-3bc726f-release-control`](tb_flag/records/20270102-112210-3bc726f-release-control.json), [raw logs](tb_flag/corners/20270102-112210-3bc726f-release-control/) | fast timer and clamp, `96774678…76af38` | released, +0.039 V | rejected, never released | rejected, -3.146 V | released, +0.757 V | pass |
| [`20270102-024818-2eec447-release-control`](tb_flag/records/20270102-024818-2eec447-release-control.json), [raw logs](tb_flag/corners/20270102-024818-2eec447-release-control/) | with `RQPD`, `521abb1a…dcc7f5` | released, +0.239 V | rejected, never released | rejected, -3.146 V | released, +0.263 V | pass |
| [`20261230-release-control-first-high`](tb_flag/records/20261230-release-control-first-high.json) | before `RQPD`, `17ba477f…e5dacc` | released, +0.244 V | rejected, never released | rejected, -3.146 V | stuck, rejected | pass |

The voltages are the hold margin: the minimum of FLAG minus 0.7 VDD from the
first qualifying high to 20 ms.

Until #154 the control also required the `reltol=1e-3` case to be rejected.
That held on the detector before `RQPD`, where the run leaves the latch at its
balance point. On the detector with `RQPD` the same run releases, so the
control exited 1 while the checker still caught both faults. Whether that run
sticks depends on the solver's step sequence, which a circuit change moves, so
it is now an observation. The earlier record passes under either rule and
stays the evidence for the earlier detector.

The control covers one point and one step. It does not show that `reltol=1e-3`
releases at other points or steps, and it is not a row 4 result. On the
current detector it often does not release: see
[`tb_flag_reset`](tb_flag_reset/README.md#result-on-the-fast-timer-adequately-driven-with-less-margin-141). Failures of other
checks stay in each case's list and do not change its outcome. On the detector
with `RQPD` and the slow timer the 10 pF residual misses its ±2-point allocation at +10.46 points
in the bench, late re-assertion and `reltol=1e-3` cases (#96, #114), and the
clamped timer also fails the 10 pF release and both widths.

### Timing resistor length

The [operating-point study](tb_flag/records/20261229-171244-a88ad0d-rint.md)
compared length scales 1, 0.987 and 0.974 at seven points before the trim was
adopted. The 0.987 scale follows decision 0004's nominal-centering estimate.
0.974 balances the two extremes around 1 MΩ and was taken for its larger
minimum margin. Replay it at `a88ad0d`.

These are pre-layout estimates. The resistance voltage coefficient,
instance-local spread and VDD-tied well leakage (decision 0007) are
unverified, as are the pad, component and fixture tolerances and the frequency
dependence of the pin loads. The midpoint pad alone has a ±0.121 pF spread in
the cited Liberty data. Full row 4 verification also needs the statistical and
physical evidence of decisions 0004 and 0007.

### Where the 10 pF residual comes from (#96)

The diagnostic measures the pulse at tt / 27 °C / 5 V on detector
`3e4c34f2…2bbde4`, the baseline before the #105 resistor trim. Its numbers,
including the sizing trials, have not been re-measured on the trimmed pair. Revision `d10145c` samples voltage and charge over the
same ramp interval and re-derives each sizing trial from a schematic copy. [Corrected record](tb_flag/records/20261229-213235-d10145c-residual.json)
and [raw logs](tb_flag/corners/20261229-213235-d10145c-residual/) supersede
the [earlier diagnostic](tb_flag/records/20261229-194642-d771530-residual.json).

The fixture, reset, TEST stimulus, 10 kΩ pull-up and 10 pF `FLAG` load are
those of the row 4 bench. The residual is `W - R_int x C_total`, and the
terms below add up to it at each endpoint.

| Term (µs) | 10 pF | 10 nF |
|---|---:|---:|
| `FLAG` falls through 0.3 VDD to timing node release | -0.004 | -0.004 |
| Ramp to `VREF`: swing differs from the `R_int` voltage | +0.032 | -1.021 |
| Ramp to `VREF`: stretch current differs from the `R_int` current | -0.029 | -26.713 |
| Ramp to `VREF`: effective capacitance differs from the estimate | -0.041 | -1.801 |
| **`CSET` crosses `VREF` to `RCMP` reaching 0.2 VDD (timer comparator)** | **+1.395** | **+7.790** |
| `RCMP` to `Q` falling (latch) | +0.036 | +2.950 |
| `Q` falls to `FLAG` rising through 0.3 VDD | +0.036 | +0.068 |
| Residual | +1.425 (+14.245 pp) | -18.73 (-0.187 pp) |

- The timer comparator delay is 1.395 of the 1.425 µs at 10 pF. The
  allocation of ±2 points is ±0.2 µs there. When `RCMP` reaches 0.2 VDD,
  the instantaneous `CSET − VREF` is +144 mV at 10 pF and +0.749 mV at
  10 nF. Both are transient overdrives. A static trip offset would require
  a DC measurement.
- The ramp begins when `QB` falls through 0.5 VDD and ends when `CSET`
  crosses `VREF`. At 10 pF, `CSET` is +0.309 mV before TEST, −2.881 mV
  at release and 1.011794 V at the crossing. Starting the voltage swing
  at release accounts for +0.032 µs. After release, `CSET` dips to
  −5.423 mV. The probe divides the integrated stretch current by the voltage
  rise over that same interval to obtain an effective capacitance of
  9.960 pF. Its −0.041 µs term includes any charge injection after the
  release crossing. Separating that charge from physical capacitance
  requires measuring the other branch currents.
- Repeating 10 pF at maximum steps of 10 ns, 1 ns and 200 ps gave widths of
  11.5591, 11.5602 and 11.5603 µs, and residuals of +14.245 to +14.257 points.
  The numerical step accounts for about 0.001 µs.
- At all three 10 pF steps the settled and pulse low levels stayed at or
  below 0.039 V and `FLAG` released to 0.7 VDD. The 11.56 µs width is
  inside the 7–13 µs window. Only the residual fails at this point.
- The nominal result matches the
  [first capture](tb_flag/records/20261229-025150-24d9f34-nominal.json)
  (11.5592 µs, +14.246 points). Between that capture and the measured
  detector, the input stage and detection comparator changed (#90, #94); no
  timing or stretcher device did.

Each 10 pF sizing trial starts from the same captured schematic. Changing
a device width also updates its source and drain areas, perimeters and
resistance squares in the bench copy.

| Trial (bench copy only) | Tail current (µA) | Total `CSET` (pF) | Comparator delay (µs) | Width (µs) | Residual (µs) |
|---|---:|---:|---:|---:|---:|
| schematic | 0.41 | 10.00 | 1.395 | 11.559 | 1.425 |
| tail width x4 | 1.64 | 10.07 | 0.928 | 11.179 | 0.978 |
| tail width x16 | 6.54 | 10.15 | 0.606 | 10.961 | 0.676 |
| second stage widths /4 | 0.41 | 10.00 | 1.055 | 11.223 | 1.088 |
| second stage pull-up width x4 | 0.41 | 10.00 | 1.374 | 11.533 | 1.398 |
| mirror length /4 | 0.41 | 10.00 | 1.318 | 11.486 | 1.355 |
| input pair length /4 | 0.41 | 8.73 | 1.011 | 9.947 | 1.098 |
| tail x16, mirror and input lengths /4 | 6.56 | 8.76 | 0.345 | 9.310 | 0.431 |

The smallest trial residual is 0.431 µs, above the 0.2 µs allocation.
The tail and input pair changes also move the `CSET` pin capacitance.
These pre-trim trials cover the nominal 0.1 V/µs ramp. They left two
questions for the trimmed-detector study below.

- Which internal node of the comparator sets the delay. The trials show it
  responds to tail current, input capacitance and second-stage size, but the
  record does not split the delay between the two stages.
- Whether a redesigned timer comparator can hold the total delay terms within
  0.2 µs over the 45-point grid (the recorded grid's 10 pF residual reaches
  +19.25 points on the trimmed pair) inside the rows 7 and 8 current budgets and the `CSET`
  capacitance budget.

Replay the pre-trim study at `d10145c` with `python3 -m sim.tb_flag.residual_probe`.

### Timer comparator stage delays on the trimmed detector (#114)

On detector `17ba477f…e5dacc`, time the first falling 1.0 V crossing at
`OT1`, the gate of the second-stage pull-down. At the rising `CSET = VREF`
crossing, `OT1` is still 2.818 V at tt and 2.947 V at ss. When it reaches
1.0 V, `RCMP` is only 3.1 and 4.6 mV respectively. This boundary measures
the gate slew before appreciable output rise. The comparator endpoint is
the first rising `RCMP = 0.2 × VDD` crossing after TEST.

| 10 pF, maximum step 200 ps | CSET crossing to OT1 (µs) | OT1 to RCMP (µs) | End to end (µs) | Receiver residual (µs) |
|---|---:|---:|---:|---:|
| [tt / 27 °C / 5 V](tb_flag/records/20261230-013311-0d50a80-tt-stages.json) | 1.24743 | 0.13288 | 1.38031 | +1.41011 |
| [ss / 125 °C / 5.5 V](tb_flag/records/20261230-013312-0d50a80-ss-stages.json) | 1.69577 | 0.18372 | 1.87949 | +1.92720 |

The first interval accounts for about 90% of the comparator delay at both
points. The two intervals sum to the end-to-end delay within 0.2 ns at each
point. Changing the maximum step from 10 ns to 1 ns and then 200 ps changes
either interval by at most 0.13 ns. The 10 pF residual allocation is ±0.2 µs.

Replay from `0d50a80` with `python3 -m sim.tb_flag.residual_probe --stage-point tt`
and `--stage-point ss`. Both records identify the frozen fixture and detector,
loads, simulator and PDK. The crossing measurements are retained in the
[tt log](tb_flag/corners/20261230-013311-0d50a80-tt-stages/design.log.gz) and
[ss log](tb_flag/corners/20261230-013312-0d50a80-ss-stages/design.log.gz).

The [timer sizing study](studies/timer_comparator/README.md) compares four
bench-only changes on this detector, including the tradeoff between receiver
width and an unintended FLAG assertion during power-up.

### Run commands

Run these from the repository root.

```bash
python3 sim/tb_flag/generate.py --check
python3 -m sim.tb_flag.nominal
python3 -m sim.harness.cli run sim/tb_flag --backend batch --max-workers 16 --unit-timeout 300 --capacity-wait 2400
```

The nominal command runs tt / 5 V / 27 °C using a frozen copy of the
validated fragment for each case. It prints the design measurements and
two 10 nF control runs using the same receiver and width checker. In the
control fragments only the lengths of the two series timing resistors
change. The command checks the calibrated fixture
against all limits, raises the resistance and requires a width failure at
1.400 ±0.001 times nominal. It exits successfully when the simulations
complete and the negative control behaves as required. The design's
electrical verdict is in its own result. Use `--record NEW.json` to
save a fresh nominal record. The batch command writes the 45-point record
and retains the decks, toolchain provenance and worker logs.

## Replaying `tb_threshold`

From the repository root on a configured batch submit host with the pinned
PDK and ngspice, create a fresh output directory for the three reports.

```bash
python3 sim/tb_threshold/bench.py requests --check     # requests match bench.py
cd sim/tb_threshold
id=$(date -u +%Y%m%d-%H%M%S)-$(git rev-parse --short HEAD)
mkdir "corners/$id"
klt sim testbench/grid.request.json --backend batch --require-pdk-match \
  --wait-for-capacity 600 --report-out "$PWD/corners/$id/grid.report.json"
klt sim testbench/control.request.json --backend local \
  --report-out "$PWD/corners/$id/control.report.json"
klt sim testbench/crosscheck.request.json --backend local \
  --report-out "$PWD/corners/$id/crosscheck.report.json"
python3 bench.py record "$id"
```

The grid goes to the batch fleet. The control (an ideal fixture, no PDK) and
the cross-check (one corner) are single units. `bench.py` grades row 2 from
the `klt sim` reports. A completed sweep with no trip or release is an
electrical miss. A missing rising trip also leaves its two voltage probes
unavailable. A failed probe at an observed trip, an incomplete sweep, or an
omitted corner is recorded as an error.

### Statistical runs (`tb_threshold/mc.py`, row 2's >= 300-sample part)

`mc.py` extends `bench.py` without changing it. The deterministic record names
the conditions; every statistical run is one `klt sim` Monte Carlo request at
one condition, so no population is ever pooled with another:

The commands below need a deterministic record of the current detector: re-run
the grid (above), set `DETERMINISTIC_RECORD` in `mc.py` to it, and commit what
`select` and `requests` write. Both `requests` and `grade` recompute the
selection from that grid, the current detector and the saved tie tolerance.
`grade` also checks the request files against the generator before reading
the fleet reports.

```bash
python3 -m sim.tb_threshold.mc select            # testbench/mc/selection.json from the deterministic record
python3 -m sim.tb_threshold.mc requests          # testbench/mc/<run>.request.json, seeds fixed beforehand
python3 -m sim.tb_threshold.mc select --check && python3 -m sim.tb_threshold.mc requests --check
```

`select` takes, per setting, corner and active limit (accuracy low and high,
hysteresis), the supply and temperature with the smallest margin in record
`DETERMINISTIC_RECORD`, keeping every point tied within one graded sweep
step (`0.0005 x I_set`). Each distinct supply/temperature pair chosen by a
fixed corner at a setting gets one joint run there. On the pre-trim grid
(`20261229-092817-21146d8`), the default tolerance gives 30 fixed-corner runs
and 6 joint conditions. At `--tie-tol 1e-6` the counts are 23 and 6. Run *i*
draws seeds `110000 + 1000 i + k`, k = 0..299 (`seed_mode: sequential`); the
global-only replay of a joint run shares its seeds, and two one-seed repeats
replay k = 17 of a fixed-corner and of a joint run. The bench is
`testbench/tb_mc_body.spice` (the deterministic fixture plus a canary matched
pair and switch probe nodes), included by `tb_mc_fixed.spice` (`sw_stat_global`
0, the corner's normal sections, `mismatch_scale: 1`) and `tb_mc_joint.spice`
(`sw_stat_global` 1, the statistical sections, probes of the drawn global
parameters). `klt sim` has no request field for `sw_stat_global`, so the case
netlists set it; the `up.sw_global` measurement reads the evaluated value back.

Submit to the batch fleet and keep each request's output directory, then
collect each finished job as a gzipped report under `corners/<id>/`:

```bash
cd sim/tb_threshold/testbench/mc
klt sim <run>.request.json --backend batch --require-pdk-match --wait-for-capacity 600 \
    --submit-only -o ../../_build/mc-fleet/<run> --format json
klt sim --job-status <job id> --format json
klt sim <run>.request.json --backend batch --require-pdk-match --attach <job id> \
    -o ../../_build/mc-fleet/<run> --report-out ../../corners/<id>/<run>.report.json.gz --format json
```

Write the job ids and their states to `corners/<id>/jobs.json` (a
`{run: {job_id, state}}` map, under a `jobs` key as in the first record) so
the record can name a run that never launched, then grade:

```bash
python3 -m sim.tb_threshold.mc grade <id> --klt-yield "uvx --from klayout-tools[yield] klt yield"
```

`grade` refuses a report that is not a fleet run of its committed request
(KLT simulation request identity, reported measurement limits, netlist
digests, `monte_carlo` settings, worker PDK stamp, and each seed's process,
ordered model sections, temperature and supply). Collection needs a KLT
report with `environment.request_identity` and per-sample `process_sections`.
The grader runs `klt yield` on each population report and each derived
`M_local` sample set, and writes `records/<id>.md`. A completed trip that
misses the rise or hysteresis limit counts as a failure and contributes to
the worst case. The resistor voltage and paired transfer ratios are reported
against the factor allocations in decision 0002. A sample
with a missing value or a failed step is an error, never dropped. The record
is also `error`, whatever the samples did, if a required run (the one-seed
repeats included) has no report, the draw is not held between the sweeps, a
switch reads back wrong, the witness does not vary in a run with mismatch on, a
joint sample has no replay pair with equal globals, a repeated seed exceeds its
tolerances, or `klt yield` exits non-zero or omits a graded measurement. A job the
fleet accepted but did not launch (`batch_no_capacity`) leaves the record
`error` with the job named: the grid is never run locally.

## Records are append-only evidence

A record is never edited or deleted; a correction is a later record whose
`supersedes` names the one it replaces and says why. Each archived 3.3 V
run retains its manifest and SPICE fragment in
`smoke/corners/<record-id>/frozen/`. New smoke runs write their evidence
under `smoke-5v/`.

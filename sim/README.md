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
2. **selftest per bench** (`python3 -m sim.harness.cli selftest sim/smoke`
   and `sim/smoke-5v`) — the negative control: each bench runs normally,
   then sabotaged (every family forced to typical), and must show real
   process movement normally and a collapsed spread sabotaged — per
   measurement floor, so the non-MOS families are covered too. Nothing is
   written.
3. **recorded smoke run per bench** (`python3 -m sim.harness.cli run …`) —
   the neutral bench over the full default PVT matrix (5 corners × 3
   temperatures × 3 supplies), checked against its manifest `checks`,
   writing an append-only evidence record under
   `<bench>/records/<record-id>.md` with raw decks and logs beside it in
   `<bench>/corners/<record-id>/`.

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

- `smoke/` — the neutral 3.3 V harness smoke bench: a diode-connected 3.3 V
  NMOS (`nfet_03v3`) operating point, device-level and generic **on
  purpose**. It is a harness check, not a block claim: a green run proves
  PDK resolution, corner switching, PVT sweeping and evidence recording
  work; it makes no statement about this repository's block.
- `smoke-5v/` — the neutral 5 V harness smoke bench: a diode-connected 6 V
  NMOS (`nfet_06v0`) operating point plus a reverse-biased 6 V
  junction-diode leakage measurement and an n-poly resistor, over the same
  five corners. It proves the harness resolves 6 V-domain devices and
  switches the non-MOS model sections (diode, resistor) at every corner —
  each corner is a bundle of one `.lib` section per device family, so
  `ss`/`ff` genuinely skew those families too. Same harness-check rules:
  its diode/resistor process floors are what the selftest's sabotaged run
  (all families forced typical) must break.
- `probes/` — committed single-operating-point probes that back a figure
  quoted in a spec decision record (currently `headroom_vgs.sh`, cited by
  `spec/decisions/0002-threshold.md`, `rint_series.sh`, cited by
  `spec/decisions/0004-flag-output.md`, and `gm_cj.sh`, cited by
  `spec/decisions/0003-speed.md`, `0001-sensing-element.md` and `0006-immunity.md`). One `ngspice -b` per call; not
  testbenches and not grid runs.
- `mc_model_check/` — Monte Carlo **model check**, not a claim about the
  detector: two matched 6 V NMOS and one poly resistor show that global and
  local variation each act in the joint-population model setup (see its
  README). Run through `klt sim`; graded by `check.py`. **No record is
  committed yet, so the grading path is unexercised:** the tests that grade a
  record, including the negative controls, are skipped. A green test run is
  not a passing model check.

- `tb_threshold/` — detection threshold, target-spec row 2: DC rising and
  falling trips of the captured netlist at 10 µA and 1 mA over the 45-point
  grid, deterministic only. It is a `klt sim` request (DC sweeps per corner),
  not a `tb.json` fragment; see *Replaying `tb_threshold`*.
  **The 45-point grid has not been run: there is no grid report or record yet,
  and row 2 is unmeasured** (the batch fleet refused the launches with
  `batch_no_capacity`, issue #74). `corners/20261225-105021-ae8cb1a/` holds only
  the control and the one-corner cross-check, which are not grid evidence.

## Replaying `tb_threshold`

From the repository root, with `<id>` = `<UTC YYYYMMDD-HHMMSS>-<short commit>`:

```bash
python3 sim/tb_threshold/bench.py requests --check     # requests match bench.py
cd sim/tb_threshold
klt sim testbench/grid.request.json --backend batch --require-pdk-match \
  --wait-for-capacity 600 --report-out "$PWD/corners/<id>/grid.report.json"
klt sim testbench/control.request.json --backend local \
  --report-out "$PWD/corners/<id>/control.report.json"
klt sim testbench/crosscheck.request.json --backend local \
  --report-out "$PWD/corners/<id>/crosscheck.report.json"
python3 bench.py record <id>                           # grades and writes records/<id>.md
```

The grid goes to the batch fleet. The control (an ideal fixture, no PDK) and
the cross-check (one corner) are single units. `klt sim` does not grade row 2:
`bench.py` applies the limits, and a missing trip or release is a failure.

## Records are append-only evidence

A record is never edited or deleted; a correction is a later record whose
`supersedes` names the one it replaces and says why. The committed
`smoke/records/` + `smoke/corners/` and `smoke-5v/records/` +
`smoke-5v/corners/` entries are the standing proof that this
harness ran green at that commit; later runs mint new record ids.

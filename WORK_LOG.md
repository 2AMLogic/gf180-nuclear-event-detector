# Work Log

Chronological record of merged PRs and closed issues, maintained by the Guide role.

## Archives

_None yet._

## Entries

### 2026-12-30

- **PR #117**: test(tb_threshold): statistical runs for row 2 - condition selection, 44 klt sim Monte Carlo requests, klt yield grader (fleet jobs pending)
- **Issue #105** (closed): R_int exceeds its ±24-point allocation at ss / 125 °C (row 4 grid)
- **Issue #110** (closed): Measure threshold spread from device mismatch with the statistical runs row 2 requires

### 2026-12-29

- **PR #115**: test(sim): attribute the 10 pF flag-width residual to the timer comparator delay
- **PR #119**: design: trim the timing resistor pair to meet the row 4 resistance allocation
- **PR #113**: test: measure built-in TEST injection and flag timing
- **PR #111**: test: measure timing-resistor trims at the limiting flag corners
- **PR #106**: test(sim): record the 45-point flag-output grid (row 4: fail)
- **PR #104**: Fix the row 2 transfer factor and hysteresis misses with a cascoded comparator mirror
- **PR #97**: feat(sim): grade flag output levels and programmed pulse widths
- **PR #103**: Document which sensing input the power-up and threshold grids used
- **PR #95**: sim: record the 45-corner detection-threshold grid (row 2 deterministic: fail)
- **PR #98**: design: common-gate sensing input so SENSE stays reverse biased; row 1 passes 45/45 (#90)
- **PR #101**: sim: run and record the power-up flag grid (row 6 power-up case: fail)
- **Issue #96** (closed): Investigate the 10 pF flag-width residual above its two-point allocation
- **Issue #91** (closed): Build the flag-output bench: low level, pulse width and release
- **Issue #94** (closed): Fix the detection-threshold transfer factor and hysteresis misses found by the 45-point grid
- **Issue #102** (closed): Mark the tb_immunity power-up record as taken on the old sensing circuit
- **Issue #89** (closed): Run the 45-corner detection-threshold grid that #74 set up but never ran
- **Issue #90** (closed): Change the sensing input so the junction stays reverse biased during large pulses
- **Issue #92** (closed): Run the power-up flag test grid that #75 set up but never ran

### 2026-12-28

- **PR #88**: Record corrected tb_standby and tb_sense_bias grids over the 45-point PVT matrix
- **PR #66**: feat(sim): add sensing-bias and standby benches with archived grid records
- **Issue #56** (closed): T1 item 1 & rows 1/7/8 bring-up: capture 5 V gf180mcuD detector schematic + derived SPICE netlist, attest item 1, and run tb_sense_bias + tb_standby
- **Issue #58** (closed): Verify GF180 sensing bias and standby current across the 5 V PVT grid

### 2026-12-26

- **PR #84**: fix(signoff): accept a PR merge whose base moved past the event base SHA
- **PR #86**: sim(mc_model_check): commit the first variation-source model-check record
- **Issue #82** (closed): signoff records check hard-errors when the base branch moved after the event's base.sha
- **Issue #76** (closed): Show that global and local variation each act in the Monte Carlo model setup, as the spec requires

### 2026-12-25

- **PR #79**: feat(sim): add the variation-source model check bench (no record yet)
- **PR #81**: feat(sim): add tb_threshold bench (row 2 DC trips)
- **PR #78**: sim: tb_immunity power-up bench (row 6, record 0006)
- **Issue #75** (closed): Check that FLAG stays released through 1 ms and 100 ms supply ramps at both threshold settings
- **Issue #74** (closed): Add tb_threshold: rising and falling DC trips at 10 uA and 1 mA over the 45-point grid

### 2026-12-21

- **PR #69**: docs: write the roadmap

### 2026-12-17

- **PR #67**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-16

- **PR #65**: test: route native xschem exports through klt netlist
- **PR #62**: feat(design): capture detector schematic and attest T1 design sources
- **Issue #63** (closed): Route the native xschem export in design/tests through klt netlist
- **Issue #57** (closed): Capture the 5 V GF180 detector schematic and attest T1 design sources

### 2026-12-15

- **PR #60**: feat(signoff): attest T1 item 10 with records and claims CI gates
- **Issue #55** (closed): T1 item 10: close repo-hygiene gaps, add signoff freshness and DR-0010 claims CI gates, and attest item 10

### 2026-12-13

- **PR #53**: feat(signoff): add analog T1 baseline manifest, report, and tests
- **Issue #52** (closed): T1 baseline — separate harness smoke coverage from design evidence

### 2026-12-10

- **PR #50**: docs(spec): add record 0011 correcting 0003 pairing, 0006 rationale
- **Issue #48** (closed): spec: reconcile DR-0003 capture temperature pairing and DR-0006 immunity rationale (follow-up from #6)
- **PR #6**: spec: add target spec and decision records, sync README target table
- **Issue #1** (closed): Draft and ratify the target spec

### 2026-12-08

- **PR #46**: ci(smoke): read the provisioning pins and enforce the Python floor through the harness
- **Issue #42** (closed): Reuse harness Python floor validation in smoke CI

### 2026-12-07

- **PR #45**: ci(smoke): run the harness unit tests before toolchain provisioning
- **Issue #43** (closed): CI never runs the harness unit suite (sim/tests), so its characterization tests pin nothing
- **PR #41**: refactor(sim): reuse PVT identity and supply rails in conformance
- **Issue #40** (closed): Reuse PVT point normalization and supply rails in matrix conformance
- **PR #39**: ci(smoke): verify the PDK install via the harness's resolution
- **Issue #38** (closed): Reuse harness PDK resolution in the smoke cache check

### 2026-12-05

- **PR #35**: Install Repo Skills 0.27.8

### 2026-11-30

- **Issue #32** (closed): Guide docs-maintenance tick emits 'written (render-hash none)' — defeats the Judge docs-only fast path

### 2026-11-29

- **PR #27**: fix: route selftest grid checks through report.analyze_grid
- **Issue #26** (closed): Route selftest grid checks through report.analyze_grid
- **PR #29**: chore: cache-gate smoke.yml provisioning and build ngspice without X11
- **Issue #28** (closed): Simplify smoke.yml provisioning: drop unused X11/GUI build stack and gate warm-cache apt and ciel installs

### 2026-11-22

- **PR #21**: refactor: evaluate a finished grid once per recorded run
- **Issue #19** (closed): Evaluate simulation results once per recorded run
- **PR #20**: sim(harness): sweep diode/resistor/capacitor corner sections at every corner, prove it on a 5 V bench
- **Issue #16** (closed): sim harness: include diode, resistor and capacitor model sections at every corner, and prove it on 6 V-domain devices
- **PR #17**: chore(loom): resync installed Loom to v0.20.8 (clears the dispatch hold)

### 2026-11-19

- **PR #14**: ci(smoke): bound ngspice-build and ciel steps with step timeouts and curl limits
- **Issue #13** (closed): smoke.yml: ngspice-build and ciel steps still have no step-level timeout (same unbounded-step class as #11)
- **PR #12**: ci: bound the smoke apt step so a mirror stall fails fast
- **Issue #11** (closed): ci flake: smoke job cancelled by the 30-minute timeout in `Install build prerequisites` (apt update stalls 29m43s)
- **PR #10**: ci: validate smoke pin values before $GITHUB_ENV write; guard smoke.sh cd
- **Issue #9** (closed): Harden sim/smoke.sh and smoke.yml against two mechanical failure modes (shellcheck SC2164, GITHUB_ENV value injection)
- **PR #7**: feat(sim): bootstrap the verification harness — smoke bench, pins, one-command gate, CI
- **Issue #2** (closed): Bootstrap the verification harness
- **Issue #8** (closed): CLAUDE.md still says the repo is private pending a classification ruling
- **PR #5**: docs: describe the block as a general-purpose science instrument

# 0003 — Response time

- **Date:** 2026-11-19
- **Status:** proposed (flips to `RATIFIED` in the carrying PR, after the two independent reviews — see [target-spec.md](../target-spec.md))
- **Decides:** the response-time budget from photocurrent threshold crossing to flag assertion.
- **Grades:** target-spec.md row 3 (Response time).

## Context

The system around the part acts on the flag, so the flag must arrive quickly and predictably — at every corner point, not just typical. The path is sensing-node settling, the comparison against the programmed threshold, the decision logic, and the start of the pulse stretch.

## Options considered

1. **≤ 200 ns at every grid point** (the DRAFT value) with a ≤ 50 ns stretch goal.
2. **A looser ≤ 500 ns budget** as the primary value — easier at the slow corners.
3. **A best-effort statement with no bound** — rejected: not verifiable, and this repository ships no claim without a testbench.

## Choice

Option 1 keeps the DRAFT time budget. For a qualifying pulse, measure **≤ 200 ns from the photocurrent's rising crossing of the realized trip `I_rise` to flag assertion** at every point of the default grid. The stretch goal is ≤ 50 ns with the same measurement.

- Use the rising trip measured by [0002](0002-threshold.md) at the same programmed setting and grid point. The pulse qualifies at a peak of at least `1.25 × I_rise`. This 25 % overdrive defines the verification stimulus. It gives finite time above trip even at the highest permitted realized threshold. For example, a 100 µA setting can have a 125 µA trip. In that case, a qualifying pulse peaks at 156.25 µA or higher.
- Use the pulse from [0001](0001-sensing-element.md) with a rise time constant ≤ 1 ns and a decay time constant of 5 ns – 1 µs. Measure time above trip between the rising and falling `I_rise` crossings. The bound covers the full shape sweep, including the 5 ns decay, with capture held by the stretcher after the pulse decays. Below the qualifying peak or outside the pulse-shape range, detection and latency are unspecified.
- Flag assertion is the falling crossing of the level defined by [0004](0004-flag-output.md), under its specified pull-up and load.

## Fallback

**≤ 500 ns at every grid point**, activated by a new decision record if the grid shows the 200 ns bound missed at the slow corners after design iteration — recorded, not silently relaxed.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`: the 6.0 V MOS model families (`nfet_06v0`, `pfet_06v0`, `sm141064.ngspice` lines 130–132) are the transistors on the decision path; their `tt/ff/ss/fs/sf` sections are the corners the bound is graded over.
- In-repo: the default grid in `sim/harness/corners.py` (five MOS corners × −40/27/125 °C × 4.5/5.0/5.5 V) is the grid the bound is measured on.

## Verification

Set `nominal_supply_v: 5.0` and `supply_tolerance: 0.10` explicitly in the `tb_response` manifest; the harness default nominal supply is 1.8 V and is never relied on (the 5 V smoke manifest `sim/smoke-5v/testbench/tb.json` shows the override).

`tb_response` (target-spec row 3) uses each programmed setting from `tb_threshold` at every grid point. Include the minimum qualifying peak and both decay endpoints in the pulse sweep. Record the reference trip, actual pulse peak, time above trip and crossing-to-assertion delay. A qualifying pulse with no flag assertion within the budget is a failed point.

## Consequences

- Built-in test ([0005](0005-built-in-test.md)) uses the same delay bound and flag assertion level, with its own start event.
- The flag width starts at the same falling crossing used to stop the response clock.

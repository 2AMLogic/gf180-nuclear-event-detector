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
- Use the pulse from [0001](0001-sensing-element.md) with a decay time constant of 5 ns – 1 µs and a rise time constant of 1 ns and of 0.1 ns, the latter being the **graded limiting rise** (see the next bullet; the pulse model's `τ_rise → 0` end is faster still and is recorded, not graded). Measure time above trip between the rising and falling `I_rise` crossings. The bound covers the full shape sweep, including the 5 ns decay, with capture held by the stretcher after the pulse decays. Below the qualifying peak or outside the pulse-shape range (a rise time constant below 0.1 ns, or a decay time constant outside 5 ns – 1 µs), detection and latency are unspecified.
- **Peak alone does not guarantee a flag at the fast end of the sweep, and the rise time sets how little charge the fast end carries.** The sense node carries the junction capacitance, so presenting a 25 % overdrive at the mirror input means moving that node by `0.25 × I_set / g_m`, i.e. charging `C_j` by that amount: `C_j × 0.25 × I_set / g_m`. From the `diode_nw2ps_06v0` card (`cjo`, `cjsw`, `pb`, `php`, `mj`, `mjsw`), `C_j` at 5 V reverse, square geometry, is about 113 fF at 1,000 µm² and about 831 fF at 10,000 µm². For the 5 ns-decay qualifying pulse (peak = 1.25 × trip) the time above trip and the excess charge above trip depend on the rise time constant, and the fast-rise end is the limiting case, not the 1 ns end: 1 ns rise → 3.15 ns above trip, 0.50 × `I_rise` × ns (5.0 fC at the 10 µA setting); 0.1 ns rise (graded limiting rise) → 1.48 ns, 0.21 × `I_rise` × ns (2.1 fC); `τ_rise → 0` → `τ_decay · ln 1.25` = 1.12 ns, 0.134 × `I_rise` × ns (1.3 fC). The sense-node time constant `C_j / g_m` is therefore comparable to or longer than the window being measured. The mirror's `g_m` is a design property, not specified here; the bound stays as drafted and the testbench records the pole and the charge margin at each graded rise time for every point instead of assuming them.
- **The fast-rise limit constrains the target area as well, and the stretch area is not jointly pursuable with this row's fast end as drafted.** Charge needed against charge available at the 10 µA setting (`C_j` as above): at the **1,000 µm² target area** the need is about 0.94 fC at `g_m` = 300 µS and about 4.0 fC at 70 µS, against 2.1 fC available at the graded 0.1 ns rise (1.3 fC at `τ_rise → 0`) — so the target area needs a mirror `g_m` of roughly 140 µS or more at the graded rise (roughly 210 µS at `τ_rise → 0`), and a 70 µS mirror fails it. At the 10,000 µm² stretch area the need is about 6.9 fC at 300 µS (and needs `g_m` of about 1 mS to fit the 2.1 fC available), so the margin is below 1 for any plausible `g_m` and a pulse with the 5 ns decay may produce no flag at all. These are the spec's own derivation for how the row 1 area and a mirror `g_m` constrain each other, not new targets: the 200 ns bound and the 1,000 µm² area are unchanged. The testbench grades the bound at both rise times and records the margin; pursuing the area stretch requires either a recorded measurement showing the 5 ns point still passes at that area, or a new decision record that raises the decay-time lower bound; it is never pursued by silently excluding the 5 ns point.
- Flag assertion is the falling crossing of the level defined by [0004](0004-flag-output.md), under its specified pull-up and load.

## Fallback

**≤ 500 ns at every grid point**, activated by a new decision record if the grid shows the 200 ns bound missed at the slow corners after design iteration — recorded, not silently relaxed.

## Evidence (public primary sources, accessed 2026-11-19)

- gf180mcu PDK (https://github.com/google/gf180mcu-pdk), variant `gf180mcuD`: the 6.0 V MOS model families (`nfet_06v0`, `pfet_06v0`, `sm141064.ngspice` lines 130–132) are the transistors on the decision path; the 6.0 V families ship only the `_t` model section, and the five top-level `.LIB typical|ff|ss|fs|sf` sections (which apply per-section `.param` offsets to it) are the corners the bound is graded over.
- In-repo: the default grid in `sim/harness/corners.py` (five MOS corners × −40/27/125 °C × 4.5/5.0/5.5 V) is the grid the bound is measured on.

## Verification

Set `nominal_supply_v: 5.0` and `supply_tolerance: 0.10` explicitly in the `tb_response` manifest; the harness default nominal supply is 1.8 V and is never relied on (the 5 V smoke manifest `sim/smoke-5v/testbench/tb.json` shows the override).

`tb_response` (target-spec row 3) uses each programmed setting from `tb_threshold` at every grid point. Include the minimum qualifying peak, both decay endpoints and both graded rise times (1 ns and 0.1 ns) in the pulse sweep. Record the reference trip, actual pulse peak, time above trip, the excess charge above trip, the sense-node `C_j / g_m` at that point, and crossing-to-assertion delay. A qualifying pulse with no flag assertion within the budget is a failed point.

## Consequences

- Built-in test ([0005](0005-built-in-test.md)) uses the same delay bound and flag assertion level, with its own start event.
- The flag width starts at the same falling crossing used to stop the response clock.

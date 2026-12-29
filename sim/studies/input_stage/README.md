# Input-stage study (issue #90)

Why the sensing input changed, and what the change costs. This is a design
study. Row 1 is graded by the `tb_sense_bias` record, not by these files.

| File | What it holds | Replay |
|---|---|---|
| `results.md` | `vmin`, `vmaxr`, `tq`, `tqn` for the 12 pulses, three candidates, three corners | `study.py run <variant>` for each, then `study.py table` |
| `old_vs_new.md` | the three row 1 bounds per pulse over all 45 points, old record against new | `compare.py <record id>` |
| `standby.md` | standby current, old and new, one typical and one worst corner | `standby_probe.py run`, then `table` |

## Candidates

- **`present`**: an auxiliary amplifier holds `SENSE` by driving the mirror
  gate. The amplifier has to move that gate during the pulse.
- **`fast_amp`**: the same, with 16 times the amplifier tail current.
- **`common_gate`** (chosen): an NMOS with a fixed gate voltage between `SENSE`
  and a diode-connected mirror input. Pulse current reaches the mirror through
  the channel, with no amplifier in the signal path.

In `results.md`, `fast_amp` lifts the 100 uA pulses above ground but leaves the
1 mA pulses below it at all three corners, as far as `present` does at
`ss_-40c_4.50v`. `common_gate` meets all four quantities at all 36
pulse-and-corner cases. A clamp beside the old input was not simulated.

## What the change does not show

- **Response time (row 3).** The mirror gate is now a diode-connected node with
  about 7 uA of standing current. Its pole is slowest at the 10 uA setting and
  has not been measured. `tb_response` does not exist yet.
- **Threshold, immunity, built-in test (rows 2, 5, 6).** No bench result for
  the new circuit is recorded here.
- **Junction bias.** `SENSE` now sits near 1.4 V to 2 V instead of about one
  `V_GS` below VDD, so the junction capacitance is higher. Record 0001 bounds
  the bias only by `0 < V(SENSE) <= VDD`.
- **Mismatch.** `VCG` and the `MIB`/`MIBC` cancellation have only been
  simulated at the process corners, not with local mismatch.

## The `tqn` measurement

`tq` integrates the mirror-input current above its level 1 ps before the pulse.
If that level is still drifting, the drift is counted as transferred charge. The
new circuit shows this at the smallest pulses (`tq` above 1). `tqn` subtracts
the same integral taken on a detector at the same setting with no pulse.
`tb_sense_bias` grades both at 0.90. No limit or pulse shape changed.

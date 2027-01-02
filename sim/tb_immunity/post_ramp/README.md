# Latch response after power-up

The latch pull-down `RQPD` (issue #100) holds `FLAG` released through a
power-up ramp. This check shows that it does not do so by disabling the
latch: after a power-up from 0 V, a photocurrent pulse above the trip still
asserts `FLAG`, and `FLAG` releases again, at both programming endpoints.

## Fixture

`tt.spice` (tt, 27 °C, 5.0 V) and `ss.spice` (ss, −40 °C, 5.5 V, the worst
point of power-up record `20261229-034830-8d8bdad`) share `pulse.inc`. The
supply starts at 0 V with every node discharged (`uic`), rises to its final
value in 100 ms, then holds. Two independent detectors share the ideal
supply, one at `R_set` 100 kΩ (10 µA) and one at 1 kΩ (1 mA). Each drives a
10 kΩ pull-up and a 10 pF load and has 10 nF on `CSET`. At 111 ms a 1 µs
photocurrent pulse with 5 ns edges flows from `SENSE` to ground, at
`KPULSE` = 2 times the programmed threshold. The step limit is 5 µs.

A deck exits 0 only when, at both settings, `FLAG / VDD`

- stays at or above 0.7 from the end of the ramp to the pulse (100 ms to
  111 ms),
- falls through 0.3 within 1.01 µs of the pulse onset,
- rises through 0.7 again within 23 ms, and
- stays at or above 0.7 over the final millisecond (134 ms to 135 ms).

A missing crossing or an incomplete transient exits 1. `tt_no_pulse.spice`
is the negative control: the typical deck with `KPULSE` = 0. It must exit 1
at the missing assertion.

## Replay

`klt sim` does not stage an include from above a deck's directory, so the
decks include a copy of the detector staged beside them. From the repository
root on a batch submit host:

```sh
work=sim/tb_immunity/_build/post-ramp
mkdir -p "$work"
cp sim/tb_immunity/post_ramp/*.spice sim/tb_immunity/post_ramp/pulse.inc \
   sim/tb_immunity/post_ramp/request.json "$work"/
cp design/gf180_nuclear_event_detector.spice "$work"/detector.spice
klt sim "$work/request.json" --backend batch --wait-for-capacity 600 \
  -o "$work/out" --report-out "$work/report.json" --format json
```

Each unit's measurements (`before_min`, `assert_ns`, `release_ms`,
`final_min`, once per setting) are in its `stdout.bin`. On a host that is
meant to simulate, one deck also runs from the staged directory with
`PDK_ROOT="$HOME/.ciel" ngspice -b tt.spice`.

## Recorded result

On detector `521abb1a…dcc7f5` (fleet job `klt-sim-a1555bde2d86`, ngspice-47,
gf180mcuD at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`), both decks
exit 0 and the control exits 1 at the missing assertion.

| Point | Setting | Pulse | Asserts after (ns) | Releases after (ms) |
| --- | ---: | ---: | ---: | ---: |
| tt, 27 °C, 5.0 V | 10 µA | 20 µA | 94.08 | 9.857 |
| tt, 27 °C, 5.0 V | 1 mA | 2 mA | 10.02 | 9.857 |
| ss, −40 °C, 5.5 V | 10 µA | 20 µA | 106.92 | 11.956 |
| ss, −40 °C, 5.5 V | 1 mA | 2 mA | 9.50 | 11.953 |

The lowest `FLAG / VDD` before the pulse is 0.999999 in all four cases. The
[supersession note](../records/20270101-190026-cc973a1-supersedes.md) of the
power-up record holds the full table, the provenance and the raw evidence.
This check uses one step limit and two points; it is not a grid.

The check was repeated on detector `96774678…76af38`, which has the faster
timer comparator and the power-up clamp `MQCL` (issue #141). Both decks exit 0
and the control exits 1. The
[later supersession note](../records/20270102-113550-3bc726f-supersedes.md)
holds that table.

# Latch response after power-up

Run from this directory with ngspice and the PDK in `sim/toolchain.json`.
`PDK_ROOT` contains the `gf180mcuD` directory.

```sh
PDK_ROOT="$HOME/.ciel" ngspice -b tt.spice
PDK_ROOT="$HOME/.ciel" ngspice -b ss.spice
```

Both decks use the same pulse fixture. The supply starts at 0 V, rises to
its final value in 100 ms, then holds. Two independent detectors share the
ideal supply. Each drives a 10 kΩ pull-up and 10 pF load with 10 nF on
`CSET`. At 111 ms, a 1 µs photocurrent pulse with 5 ns edges flows from
`SENSE` to ground. Its amplitude is twice the programmed threshold.

The deck checks that `FLAG/VDD` stays above or equal to 0.7 for the 11 ms
before the pulse, falls through 0.3 during the pulse, rises through 0.7
after the pulse, and stays above or equal to 0.7 for the final millisecond.
A missing crossing fails the run. Assertion and release times below are
relative to pulse onset.

## Measurements on December 29, 2026

Detector SHA-256 `898c64e816b36e6fbcbfa51ceca0ea798763c9e6a4de9ce4b4d9f865ba9df9c3`,
ngspice 47, gf180mcuD at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

| Point | Setting | Pulse | Assertion (ns) | Release (ms) |
| --- | ---: | ---: | ---: | ---: |
| tt, 27 °C, 5.0 V | 10 µA | 20 µA | 84.94 | 10.118 |
| tt, 27 °C, 5.0 V | 1 mA | 2 mA | 9.95 | 10.118 |
| ss, −40 °C, 5.5 V | 10 µA | 20 µA | 89.58 | 12.268 |
| ss, −40 °C, 5.5 V | 1 mA | 2 mA | 9.39 | 12.268 |

The minimum pre-pulse ratio was 0.999999 at all four settings and corners.
Removing the photocurrent in a scratch typical deck made it exit 1 at the
missing assertion.

### Startup diagnosis

At 10 µA on the post-#98 input without `RQPD`, the 1 ms ramp at ff,
125 °C, 5.0 V first turned on the output NMOS at VDD = 0.478 V.
`RCMP` first went high at VDD = 0.703 V. At the old worst point (100 ms,
ss, −40 °C, 5.5 V), that same post-#98 input already passed a primary-step
probe. The two waveforms distinguish a latch powering up in the set state
from the later toggling in the pre-#98 record.

With `RQPD`, the stock no-pulse deck gave the following spot measurements.

| Point and ramp | Setting | Max overdrive, primary / fine (V) | Min in-band FLAG/VDD, primary / fine |
| --- | ---: | ---: | ---: |
| ff, 125 °C, 5.0 V, 1 ms | 10 µA | −0.471318 / −0.471228 | 0.999886 / 0.999886 |
| ss, −40 °C, 5.5 V, 100 ms | 10 µA | −0.927707 / −0.927707 | 0.999999 / 0.999999 |

At the typical control point, the stock forced-asserted controls failed
both limits (4.274 V overdrive, minimum ratio 0.00772), and the
forced-released controls passed (−0.726 V, 0.999889) at both settings.

### Standby current

The `tb_standby` fixture settled with `FLAG` released at all 23 settings at
each point. The second point had the least settled margin in the earlier
full standby record `20261228-133613-631d066`. Both minimum margins below
occur at 1 mA, where the row 7 limit is 1490 µA.

| Point | Supply current at 10 µA (µA) | Supply current at 1 mA (µA) | Minimum margin (µA) |
| --- | ---: | ---: | ---: |
| tt, 27 °C, 5.0 V | 119.0 | 1169.3 | 320.7 |
| ff, −40 °C, 5.5 V | 144.7 | 1225.3 | 264.7 |

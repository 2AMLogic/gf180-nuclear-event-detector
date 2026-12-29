# Row 2 transfer and hysteresis misses (issue #94)

A study: single-point runs, not a row verdict. The row's grid evidence is
record `tb_threshold/records/20261229-092817-21146d8.md`.

## Cause

The comparator path had three unequal drain-voltage pairs
(`sim/probes/threshold_transfer.py` defines each term):

| Term | Devices | Unequal drains |
|---|---|---|
| `pm` > 1 | `MPSEN` / `MPIN` | `MPSEN` near VDD - CMPP, `MPIN` diode-connected |
| `nm` > 1 | `MNOUT` / `MNIN` | `MNOUT` at CMPN (about 2 V), `MNIN` diode-connected |
| `b` < 1 | `MIBC` / `MIB` | `MIBC` at CMPP, `MIB` at SENSE |

`pm` and `nm` divide both the rising trip and the hysteresis width. `b` adds an
offset that matters only at 10 uA, where `MIB` is about half of `I_set`. The
reference copy `r` (`MPOUT`) and `V_R` (lower at 125 C) add to both.

At fs 125 C 5.5 V, 10 uA, the previous netlist read `M_global` 0.771. Setting
one term at a time to 1 recovers 0.086 (`pm`), 0.073 (`nm`), 0.026 (`b`) and
0.028 (`r`). Its hysteresis read 0.281 and would read 0.344 with `pm = nm = 1`.
The gains are taken one at a time, so they do not add exactly.

## Change

- `MNIC`/`MNOC` cascode the NMOS mirror, so `nm` is 1 within 0.5 %. `MIBC`
  and `MPSEN` now sit one gate-source voltage above CMPP, which also brings
  `b` towards 1 at 10 uA.
- `MPOUT` 2 to 2.08 um and `MIBC` 1.75 to 1.82 um trim what remains, mainly `pm`.
- `MH` 14 to 15 um adds hysteresis margin.
- `MNIN`/`MNOUT` 10/2 to 20/1 um, `MNIC`/`MNOC` 14/0.7 um and `MHSW` 20 to 8 um
  keep the added capacitance from slowing the 10 uA response. A first trial
  with 40/2 um devices took 508 ns where the previous netlist took 288 ns
  (tt, 10 uA, 1.25 x trip).

The trims offset `pm` and `b` and do not remove them. `b` at 1 mA moved from
1.00 to 1.07, where `MIB` is under 1 % of `I_set`. Mismatch is not measured
here: `MNIN`/`MNOUT` keep their gate area, but `MNIC`/`MNOC` are new devices.

## Probe, previous netlist (`git show f9f34c0:design/gf180_nuclear_event_detector.spice`)

netlist SHA-256 71382243209d346b1af28a33a1559d59d15ef1dcdc3e49fd70b3a77a491d7287

| Setting | Point | M_global | from terms | pm | nm | b | r | gain from pm=1 | nm=1 | b=1 | r=1 | hyst/I_set | h | V_R | hyst at pm=nm=1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 10 uA | tt 27 C 5.0 V | 0.8519 | 0.8526 | 1.0487 | 1.0609 | 0.9638 | 0.9987 | +0.0688 | +0.0546 | +0.0193 | +0.0012 | 0.3398 | 0.3761 | 1.0116 | 0.3796 |
| 10 uA | fs 125 C 5.5 V | 0.7712 | 0.7777 | 1.0618 | 1.0872 | 0.9553 | 0.9681 | +0.0856 | +0.0731 | +0.0256 | +0.0277 | 0.2813 | 0.3578 | 0.9768 | 0.3443 |
| 10 uA | ss 125 C 5.5 V | 0.8176 | 0.8195 | 1.0554 | 1.0632 | 0.9714 | 0.9626 | +0.0721 | +0.0542 | +0.0131 | +0.0333 | 0.2964 | 0.3497 | 0.9733 | 0.3381 |
| 1000 uA | tt 27 C 5.0 V | 0.9494 | 0.9496 | 1.0216 | 1.0034 | 1.0031 | 0.9732 | +0.0206 | +0.0032 | -0.0000 | +0.0262 | 0.3394 | 0.3406 | 1.0114 | 0.3431 |
| 1000 uA | fs 125 C 5.5 V | 0.9234 | 0.9249 | 1.0261 | 1.0078 | 0.9992 | 0.9563 | +0.0243 | +0.0072 | +0.0000 | +0.0422 | 0.3089 | 0.3296 | 0.9765 | 0.3179 |
| 1000 uA | ss 125 C 5.5 V | 0.9266 | 0.9270 | 1.0210 | 1.0031 | 1.0141 | 0.9491 | +0.0195 | +0.0029 | -0.0001 | +0.0497 | 0.3099 | 0.3238 | 0.9731 | 0.3129 |

The values in issue #94 and record `20261229-004958-243a650` were taken before
the #90 input change. The netlist above is the one after it, so its figures
are lower than that record's (0.771 against 0.839 at the worst point).

## Probe, this change

netlist SHA-256 3e4c34f26e5ff1fd9a79880856d6c09c39c90ce4adc7c73196db9286ea2bbde4

| Setting | Point | M_global | from terms | pm | nm | b | r | gain from pm=1 | nm=1 | b=1 | r=1 | hyst/I_set | h | V_R | hyst at pm=nm=1 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 10 uA | tt 27 C 5.0 V | 0.9962 | 0.9964 | 1.0375 | 1.0012 | 1.0317 | 1.0380 | +0.0583 | +0.0012 | -0.0170 | -0.0366 | 0.3914 | 0.4023 | 1.0116 | 0.4061 |
| 10 uA | fs 125 C 5.5 V | 0.9319 | 0.9339 | 1.0499 | 1.0048 | 1.0145 | 1.0069 | +0.0770 | +0.0046 | -0.0084 | -0.0066 | 0.3468 | 0.3827 | 0.9768 | 0.3679 |
| 10 uA | ss 125 C 5.5 V | 0.9573 | 0.9578 | 1.0421 | 1.0014 | 1.0371 | 1.0019 | +0.0606 | +0.0014 | -0.0172 | -0.0018 | 0.3469 | 0.3743 | 0.9733 | 0.3618 |
| 1000 uA | tt 27 C 5.0 V | 1.0087 | 1.0088 | 1.0061 | 0.9985 | 1.0698 | 1.0129 | +0.0062 | -0.0015 | -0.0004 | -0.0129 | 0.3704 | 0.3645 | 1.0114 | 0.3670 |
| 1000 uA | fs 125 C 5.5 V | 0.9802 | 0.9807 | 1.0162 | 0.9996 | 1.0550 | 0.9957 | +0.0160 | -0.0004 | -0.0003 | +0.0043 | 0.3384 | 0.3527 | 0.9765 | 0.3398 |
| 1000 uA | ss 125 C 5.5 V | 0.9857 | 0.9862 | 1.0052 | 0.9987 | 1.0787 | 0.9895 | +0.0051 | -0.0012 | -0.0004 | +0.0105 | 0.3394 | 0.3466 | 0.9731 | 0.3354 |

## Transients

`transient.py OLD NEW`; 71382243 is the previous netlist.

### Response: I_rise/I_set, then TRIG / FLAG delay in ns at each overdrive

| Setting | Point | Netlist | trip | x1.25 | x1.5 | x3 |
|---|---|---|---|---|---|---|
| 10 uA | tt 27 C 5.0 V | 71382243 | 0.862 | 288 / 292 | 167 / 170 | 53 / 56 |
| 10 uA | tt 27 C 5.0 V | 3e4c34f2 | 1.008 | 299 / 302 | 165 / 168 | 51 / 54 |
| 10 uA | ss 125 C 4.5 V | 71382243 | 0.831 | 315 / 322 | 181 / 189 | 59 / 66 |
| 10 uA | ss 125 C 4.5 V | 3e4c34f2 | 0.951 | 319 / 326 | 178 / 185 | 57 / 64 |
| 10 uA | ss -40 C 4.5 V | 71382243 | 0.923 | 248 / 252 | 144 / 148 | 46 / 50 |
| 10 uA | ss -40 C 4.5 V | 3e4c34f2 | 1.060 | 270 / 275 | 150 / 155 | 47 / 52 |
| 10 uA | fs 125 C 5.5 V | 71382243 | 0.753 | 373 / 377 | 215 / 220 | 69 / 73 |
| 10 uA | fs 125 C 5.5 V | 3e4c34f2 | 0.910 | 366 / 370 | 203 / 207 | 63 / 68 |
| 1000 uA | tt 27 C 5.0 V | 71382243 | 0.960 | 6 / 10 | 4 / 9 | 2 / 7 |
| 1000 uA | tt 27 C 5.0 V | 3e4c34f2 | 1.020 | 6 / 10 | 4 / 8 | 2 / 7 |
| 1000 uA | ss 125 C 4.5 V | 71382243 | 0.919 | 7 / 14 | 5 / 12 | 3 / 10 |
| 1000 uA | ss 125 C 4.5 V | 3e4c34f2 | 0.980 | 7 / 14 | 5 / 12 | 3 / 11 |
| 1000 uA | ss -40 C 4.5 V | 71382243 | 0.979 | 6 / 10 | 4 / 8 | 2 / 7 |
| 1000 uA | ss -40 C 4.5 V | 3e4c34f2 | 1.048 | 6 / 10 | 4 / 8 | 2 / 7 |
| 1000 uA | fs 125 C 5.5 V | 71382243 | 0.902 | 8 / 13 | 5 / 10 | 3 / 8 |
| 1000 uA | fs 125 C 5.5 V | 3e4c34f2 | 0.957 | 7 / 12 | 5 / 10 | 3 / 8 |

### Power-up: FLAG / VDD after a 1 ms and a 100 ms ramp

| Setting | Point | Netlist | 1 ms | 100 ms |
|---|---|---|---|---|
| 10 uA | tt 27 C 5.0 V | 71382243 | 1.000 | 1.000 |
| 10 uA | tt 27 C 5.0 V | 3e4c34f2 | 1.000 | 1.000 |
| 10 uA | ss -40 C 4.5 V | 71382243 | 1.000 | 1.000 |
| 10 uA | ss -40 C 4.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 10 uA | ff 125 C 5.5 V | 71382243 | 1.000 | 1.000 |
| 10 uA | ff 125 C 5.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 10 uA | fs 125 C 5.5 V | 71382243 | 1.000 | 1.000 |
| 10 uA | fs 125 C 5.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 10 uA | sf -40 C 4.5 V | 71382243 | 1.000 | 1.000 |
| 10 uA | sf -40 C 4.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 1000 uA | tt 27 C 5.0 V | 71382243 | 1.000 | 1.000 |
| 1000 uA | tt 27 C 5.0 V | 3e4c34f2 | 1.000 | 1.000 |
| 1000 uA | ss -40 C 4.5 V | 71382243 | 1.000 | 1.000 |
| 1000 uA | ss -40 C 4.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 1000 uA | ff 125 C 5.5 V | 71382243 | 1.000 | 1.000 |
| 1000 uA | ff 125 C 5.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 1000 uA | fs 125 C 5.5 V | 71382243 | 1.000 | 1.000 |
| 1000 uA | fs 125 C 5.5 V | 3e4c34f2 | 1.000 | 1.000 |
| 1000 uA | sf -40 C 4.5 V | 71382243 | 1.000 | 1.000 |
| 1000 uA | sf -40 C 4.5 V | 3e4c34f2 | 1.000 | 1.000 |

The 10 uA delays at 1.25 x trip exceed row 3's 200 ns on both netlists. This
is not the `tb_response` stimulus and row 3 has no bench yet.

## Standby current

Mean VDD current 2.5 ms to 3 ms after a 1 ms ramp, `FLAG` released, at tt 27 C
5 V, ff 125 C 5.5 V and ss -40 C 4.5 V, both settings: the change is between
-0.2 and -0.1 uA (95.7 to 1173.4 uA on the new netlist). `tb_standby` has not
been run on either of the last two netlists.

## Not re-run on this netlist

`tb_sense_bias` (record `20261229-024233-d866546`), `tb_flag` and `tb_immunity`
records were taken on the previous netlist. A `tb_sense_bias` fleet rerun was
attempted on 2026-12-29 and stopped at its 45 minute limit: the three jobs
never launched for lack of fleet capacity and were cancelled.

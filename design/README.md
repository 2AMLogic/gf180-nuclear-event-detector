# design/

Schematic source of the detector and the SPICE subcircuit derived from it.

```
design/
  gf180_nuclear_event_detector.sch     xschem schematic -- THE SOURCE OF TRUTH
  derive_netlist.py                    deterministic sch -> spice derivation (stdlib only)
  gf180_nuclear_event_detector.spice   GENERATED -- do not edit
  tests/test_derive_netlist.py         the derivation's own regressions
```

The schematic is captured on the gf180mcuD 6.0 V device families that
`spec/target-spec.md` and records 0001-0008 ratify: `nfet_06v0`,
`pfet_06v0`, the 6.0 V diodes `diode_nw2ps_06v0` and `diode_pd2nw_06v0`,
the 6.0 V-area resistors `ppolyf_u_1k_6p0` and `pplus_u`, and the MIM
capacitor `cap_mim_2f0_m3m4_noshield` (record 0004's sanctioned internal
capacitor). Every MOS and resistor geometry is inside the model bins of the
pinned library (MOS width at most 100 µm per instance, parallel devices
through `m`; length at least 0.6 µm).

## Subcircuit interface

```
.subckt gf180_nuclear_event_detector VDD GND SENSE R_SET TEST CSET FLAG
```

| Pin | Direction | Meaning | External component the testbench supplies |
| --- | --- | --- | --- |
| `VDD` | inout | 5 V supply (4.5 V - 5.5 V operating band, record 0007) | supply |
| `GND` | inout | ground, also the sensing junction's anode | supply return |
| `SENSE` | inout | sensing-junction cathode (record 0001). A subcircuit port so a bench can drive the modelled photocurrent in parallel with the junction; no package pin is implied | photocurrent source, positive from `SENSE` to ground |
| `R_SET` | inout | setting-resistor terminal held at `V_ref` | `R_set` from `R_SET` to ground: 100 kΩ sets 10 µA, 1 kΩ sets 1 mA |
| `TEST` | in | built-in-test input, active high (record 0005) | logic-level source |
| `CSET` | inout | timing node (record 0004) | `C_total` from `CSET` to ground |
| `FLAG` | out | active-low open-drain flag (record 0004) | 10 kΩ pull-up to VDD and 10 pF at the pin |

The pin order above is the contract: a bench instantiates the subcircuit as
`XDUT <vdd> <gnd> <sense> <r_set> <test> <cset> <flag>
gf180_nuclear_event_detector`.

**Electrical tool inputs.** The subcircuit is a flat `.subckt`/`.ends` block
and nothing else: it carries no `.include`, `.lib`, `.temp`, `.control`,
`.endc` or `.end`, because the harness owns those (`sim/harness/testbench.py`
refuses them in a bench fragment). The bench supplies the pinned library the
same way every committed deck does: `.include .../libs.tech/ngspice/design.ngspice`
then one `.lib .../sm141064.ngspice <section>` per device family (MOS
`typical`/`ff`/`ss`/`fs`/`sf`, `res_*`, `bjt_*`, `diode_*`, `moscap_*`,
`mimcap_*`), as in `sim/smoke-5v/corners/*/tt_27c_5.00v.spice`. The PDK is the
`gf180mcuD` variant at the open_pdks revision pinned in `sim/toolchain.json`.

**Replay.** From the repository root, with nothing but Python 3:

```bash
python3 design/derive_netlist.py --stdout     # print the derivation
python3 design/derive_netlist.py              # rewrite the committed netlist
python3 design/derive_netlist.py --check      # exit 0 if current, 1 if stale, 2 if underivable
```

`--check` re-derives the netlist from the schematic in memory and compares it
byte for byte with the committed file. The item 1 attestation runs it as its
freshness check (`signoff/item-1-inventory.json`), so a schematic edit that is
not followed by a re-derivation fails `klt signoff --attest 1 ... --check`
and the signoff CI step.

## How the schematic is drawn, and how it is derived

The sheet is flat: PDK device symbols only, placed unrotated, each pin
carrying a short wire stub to a named pin label (`devices/lab_pin.sym`), and
the seven ports declared once at the top left (`devices/iopin.sym`,
`devices/ipin.sym`, `devices/opin.sym`, in subcircuit pin order). A designer
edits the sheet in xschem; the derivation follows the same connectivity rules
xschem applies:

- a device pin, a wire end and a pin label that share a point are one net,
  and every wire joins its two end points;
- a net takes its name from the label on it. Exactly one name per net: an
  unnamed net, a net with two names, or a label touching nothing is refused
  rather than given a generated name, so the derived file never depends on
  where something was drawn;
- `devices/ipin.sym` / `opin.sym` / `iopin.sym` declare the ports, in file
  order, by name;
- a `T {...}` text record whose text is `== section ==` becomes a comment in
  the netlist at its position, so the netlist is grouped the way the sheet is;
- device order in the netlist is instance order in the sheet.

`derive_netlist.py` accepts only the symbols in its `SYMBOLS` table, whose
pin positions and pin order are copied from the PDK's device symbols at the
pinned revision. On a host with the PDK, re-check the table against the
symbols (the two directories are the xschem library and the PDK's
`libs.tech/xschem`):

```bash
python3 design/derive_netlist.py --verify-symbols \
  <xschem>/share/xschem/xschem_library <pdk-root>/gf180mcuD/libs.tech/xschem
```

Device cards follow the PDK symbol formats. MOS cards carry `w`, `l`, `nf`
and `m` plus `ad/as`, `pd/ps`, `nrd/nrs` and `sa/sb/sd`. The derivation
uses the symbol defaults or the instance's overrides and substitutes that
instance's dimensions into the geometry expressions. Resistor and MIM
capacitor cards carry their dimensions and multiplier. Diodes carry area,
perimeter and multiplier and retain their `D...` names. The derivation adds
the `X` prefix to subcircuit instances.

Unsupported netlisting properties, including `spice_ignore`, stop the
derivation with an error. Run the derivation tests from the repository root.

```bash
python3 -m unittest discover -s design/tests -v
```

With xschem and the pinned PDK installed, the suite also checks the symbol
table. With `klt` on `PATH`, it compares the derived MOS cards with a native
export from `klt netlist`. The export needs a writable home directory for
xschem to initialize `~/.xschem`.

For nonstandard installs, set `XSCHEM_BINARY`, `XSCHEM_SHAREDIR`, or
`GF180_PDK_PATH` to the executable, xschem share directory, or
`gf180mcuD` variant directory respectively.

## What the capture implements

| Block (sheet section) | Devices | Ratified decision | Topology captured |
| --- | --- | --- | --- |
| Sensing junction | `DSENSE` | 0001 | `diode_nw2ps_06v0`, 32 µm x 32 µm = 1024 µm², anode at ground, cathode at `SENSE`. |
| Common-gate high-side mirror input | `MPIN`, `MPSEN`, `MCG`, `MIB`, `MIBC`, `MCGB`, `RCG`, `CCG` | 0001, 0003 | The diode-connected `MPIN` supplies `SENSE` from VDD through the common-gate NMOS `MCG`, which holds `SENSE` one `V_GS` below `VCG`, so a pulse raises its current through `SENSE` itself with no amplifier to slew. `VCG` (about 3 V) is a copy of the `MB3` current (`MCGB`) in `RCG`, three times `RREF`, decoupled by `CCG`. `MIB` draws a quiescent bias of about 7 µA so `MCG` stays on with no photocurrent. `MPSEN` mirrors the input current at 1/5 into the comparator, and `MIBC` removes the 1/5 copy of the bias there. |
| Hysteretic current comparator | `MNIN`, `MNIC`, `MNOUT`, `MNOC`, `MPOUT`, `MHSW`, `MH`, `MINVP`, `MINVN` | 0002 | The 1/5 sense current is sunk from `CMPN` against the 1/5 reference current sourced by `MPOUT`; an inverter gives `TRIG`. `MNIC` and `MNOC` cascode the NMOS mirror: `MNIC` sits on the diode-connected `MNIN`, so `MNOUT` sees the same drain voltage as `MNIN`, and `MPSEN` and `MIBC` sit one gate-source voltage higher. While `TRIG` is high, `MH` sinks a further 0.375 of the reference copy (sized): rising trip near `I_set`, falling trip near 0.63 `I_set`. The `MPOUT` and `MIBC` widths are trimmed against the remaining drain-voltage terms (issue #94). |
| Built-in test | `MTSW`, `MTEST` | 0005 | With `TEST` high, `MTSW` connects the `MTEST` current sink to `SENSE`, so the injection passes through the sense mirror and comparator. `MTEST` is sized at 56 times the 1/20 reference copy, a nominal 2.8 × `I_set` at `SENSE`. |
| Reference current servo | `MR`, `MR2`, `MNR`, `MPRU`, `OTA_R` | 0002 | `OTA_R` holds the `R_SET` pin at `V_ref`, so the pin current is `V_ref / R_set`. `MR2`/`MNR` feed a 1/20 copy to the NMOS mirror that ratios the hysteresis and test currents. |
| 1.0 V reference | `MB1`-`MB3`, `DB1`, `DB2`, `RBA`, `RBB`, `RPTAT`, `RREF`, `OTA_BG`, `MPSU`, `MNSUD`, `MNSU` | 0002, 0004 | Current-mode bandgap: `OTA_BG` equalises the two `P+/Nwell` diode branches (1 and 16 units), giving a CTAT current in `RBA`/`RBB` and a PTAT current in `RPTAT`; their sum in `RREF` is `V_ref`. `MPSU`/`MNSUD`/`MNSU` start it and are cut off by `V_ref` once it runs. `MBB`/`MNB` and `MBP`/`MNBP` provide the NMOS (`NB`) and PMOS (`GBP`) bias copies the other blocks use. |
| Timing current | `RPINT`, `RNINT`, `MPI`, `MTC`, `MTIU`, `OTA_I` | 0004, 0007 | `OTA_I` holds the top of `R_int` at `V_ref`, so `MPI` carries `V_ref / R_int` = 1 µA; `MTC` mirrors it into `CSET`. `R_int` is the record's compensated series pair, `ppolyf_u_1k_6p0` (1139.58 µm) + `pplus_u` (4295.34 µm), both 2 µm wide and trimmed by 0.974 from the record's estimate (issue #105); the p+ well is at VDD (record 0007's conditional exception). |
| Stretcher | `MRST`, `OTA_T`, `MTPU`, `MNQ1`-`MPBQ2`, `RQPD`, `MPQH`, `MNQH`, `MQCL`, `MFLAG` | 0004 | One-shot: `TRIG` sets a NOR latch (`Q`), which turns on the open-drain `MFLAG` and releases `CSET`; the 1 µA charges `CSET` from ground until `OTA_T` sees `V_ref`, which resets the latch and closes `MRST`. Width is `R_int · C_total`. |

The four `OTA_*` groups share one two-stage topology: a PMOS-input pair
with an NMOS mirror load, then an NMOS common-source output
with a PMOS load from `GBP` (rail-to-rail output, output-side input
non-inverting). `COR`, `COB` and `COI` are its MIM Miller capacitors; the
bandgap's copy has a resistor tail because it cannot depend on the bias it
starts. `OTA_R`, `OTA_B` and `OTA_I` use long channels (40 µm input pair).
`OTA_T` runs open loop as the timer comparator and is sized for speed (issue
#141): 2 µm input and 1 µm mirror lengths, a 96 µm wide tail (32 times the
others' tail width), a 4 µm wide second-stage pull-down and a 40 µm wide
pull-up. `MPRU` and `MTIU` hold the two servo pass devices off until their
amplifiers are biased, and `MTPU` pulls up the timer comparator's
reset output during startup. Before either NOR gate can drive strongly,
`RQPD` gives `Q` a DC path to ground. This biases the latch toward the
released state even before the comparator can reset it. The 500-square
high-resistance poly strip (nominally 500 kΩ) loads the high state by about
10 µA at 5 V. Its terminals are at ground potential when `Q` is low.
The faster timer comparator can drop its reset output while the supply is
still too low for the NOR gates to hold `Q`, which `RQPD` alone does not
prevent. `MQCL` therefore clamps `Q` to ground until the reference is up
(issue #141). `MPQH` pulls its gate, `QHOLD`, to the full supply and `MNQH`
pulls it low once `V_ref` exceeds an NMOS threshold. In normal operation
`QHOLD` rests within a few millivolts of ground and the clamp is off.

## Status of this capture

This is the first capture of the design. For rows 1, 7 and 8,
`sim/tb_sense_bias` and `sim/tb_standby` grade the detector. Their December 16
records describe the earlier pulse window and standby sweep. Issue #58 tracks
the full-grid measurements and negative controls for the corrected benches.
The design is expected to iterate against those records, and a miss found by
a bench is recorded and handled through its row's fallback path, never by
editing the spec.

A nominal TEST bring-up used ngspice with the pinned typical sections,
27 °C, 5 V, `C_total` 100 pF and the record 0004 output fixture. The deck
initialized the flag latch to reset, used Gear integration, and measured
the mean current through a zero-volt source in series with the TEST switch
during the fifth through ninth microseconds after the TEST edge. At
`R_set` 100 kΩ, 10 kΩ and 1 kΩ, the branch drew 32.16 µA, 286.68 µA and
2.754 mA. Those currents are 3.22×, 2.87× and 2.75× the respective
programmed values (`1.0 V / R_set`). At those same points, `FLAG` crossed
0.3 × VDD about 20–32 ns after the TEST midpoint and stayed low about 107 µs.
Full record 0005 grading remains open. At 1 mA, the
uninitialized DC operating point can leave the latch in an asserted state.
A power-up from 0 V is a transient, graded by `sim/tb_immunity`: with `RQPD`
and `MQCL` the flag stays released at all 180 points of record
`20270102-113550-3bc726f` (issue #141), and a pulse after the ramp still
asserts and releases it (`sim/tb_immunity/post_ramp/`).

The first capture regulated `SENSE` with an auxiliary amplifier driving the
gate of `MPIN`. Record `20261228-123012-631d066` showed large pulses pulling
`SENSE` below ground, and issue #90 replaced that input with the common-gate
one above; record `20261229-024233-d866546` passes row 1 on it, and the
comparison is in `sim/studies/input_stage/`. The nominal TEST
currents and widths in the previous paragraph, the 20 ns rectangular-pulse
observation of that capture, and every `tb_standby` and `tb_threshold` result
taken before the change describe the old circuit. `tb_response` still needs to
exercise the record 0003 endpoint of a 5 ns decay time constant; the pole at
the mirror gate node `PG` is unmeasured.

Other known gaps, each an item for its own record's bench: `SENSE` sits
near 1.4 V to 2 V, set by `VCG` less the `MCG` gate-source voltage, so the
junction sees much less than the rail and its capacitance is correspondingly
higher than at 5 V; the `MIB`/`MIBC` bias cancellation is a further systematic
term in the threshold; `MPIN` and `MPSEN` see different drain voltages, a
systematic term in record 0002's `M_global` that the `MPOUT` and `MIBC` width
trims offset rather than remove (`sim/probes/threshold_transfer.py`); the reference's spread over the
grid, its temperature behaviour and the timing resistance's voltage
coefficient are unmeasured (records 0002 and 0004); the `pplus_u` well-bias
qualification record 0007 requires has not been done; the MIM capacitors are
about 0.02 mm² of the record 0009 area budget before layout; and the
`TEST` pin has no internal pull-down.

The native xschem 3.4.7 regression compares all 75 MOS instances, including
the model, pin order, nets and every effective MOS parameter. It also
exports a fixture with instance overrides, rotation and mirroring.

## Editing the schematic

Open it with the PDK on the symbol path (see `sim/README.md` for the PDK
resolution the harness uses), change or add devices, label every net, then:

```bash
python3 design/derive_netlist.py            # rewrite the netlist
python3 design/derive_netlist.py --check    # must print "matches"
```

and commit the schematic and the netlist together. Re-attest item 1 after a
design change (`signoff/README.md`, *Minting the item 1 attestation*).

#!/usr/bin/env bash
# Single-operating-point probe behind spec/decisions/0002-threshold.md's
# headroom argument: V_GS of a diode-connected nfet_06v0 at a forced drain
# current. NOT a grid run (one `ngspice -b` per call).
# usage: headroom_vgs.sh <corner: typical|ff|ss|fs|sf> <temp_C> <I_amps> <instance params...>
# e.g.   headroom_vgs.sh typical 27 1e-3 w=100u l=0.6u m=4
# PDK variant dir: $GF180_PDK_PATH, else ~/.ciel/gf180mcuD (see sim/pdk.json).
set -euo pipefail
corner=$1; temp=$2; i=$3; shift 3
pdk=${GF180_PDK_PATH:-$HOME/.ciel/gf180mcuD}
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
cat > "$d/p.sp" <<DECK
* diode-connected nfet_06v0, forced drain current
.include $pdk/libs.tech/ngspice/design.ngspice
.lib $pdk/libs.tech/ngspice/sm141064.ngspice $corner
.temp $temp
iforce 0 d $i
xm d d 0 0 nfet_06v0 $*
.control
op
print v(d)
.endc
.end
DECK
ngspice -b "$d/p.sp" 2>&1 | grep -E "^v\(d\)|valid modelname|Error" || echo "no result"

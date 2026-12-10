#!/usr/bin/env bash
# Single-operating-point probes behind spec/decisions/0003-speed.md's
# C_sense / g_m estimate. NOT grid runs (one `ngspice -b` per call).
#   gm_cj.sh gm <mos corner: typical|ff|ss|fs|sf> <temp_C> <I_amps> <instance params...>
#       operating-point g_m (in uS) of a DIODE-CONNECTED nfet_06v0 at a forced
#       drain current (drain tied to gate: the mirror-input connection).
#       e.g. gm_cj.sh gm typical 27 10e-6 w=10u l=0.6u   -> 148.05
#            gm_cj.sh gm ss 125 10e-6 w=10u l=0.6u       -> 114.90
#   gm_cj.sh gm-pmos <mos corner: typical|ff|ss|fs|sf> <temp_C> <I_amps> <instance params...>
#       operating-point g_m (in uS) of the diode-connected high-side
#       pfet_06v0, with source and bulk tied to a 5 V supply.
#       e.g. gm_cj.sh gm-pmos typical 27 10e-6 w=10u l=0.6u -> 92.81
#            gm_cj.sh gm-pmos ss 125 10e-6 w=10u l=0.6u     -> 70.66
#   gm_cj.sh cj <diode corner: diode_typical|diode_ss|diode_ff> <temp_C> <model> <area_um2> [reverse_V=5]
#       small-signal junction capacitance (in fF) of a square-geometry diode
#       (perimeter = 4*sqrt(area)) at the given reverse bias, from a 1 MHz AC run.
#       e.g. gm_cj.sh cj diode_typical 27 diode_nw2ps_06v0 1000   -> ~113
#            gm_cj.sh cj diode_ss 27 diode_nw2ps_06v0 1000        -> ~124.4
#            gm_cj.sh cj diode_typical 27 diode_nd2ps_06v0 1000   -> ~508
# PDK variant dir: $GF180_PDK_PATH, else ~/.ciel/gf180mcuD (see sim/pdk.json).
set -euo pipefail
mode=$1; shift
pdk=${GF180_PDK_PATH:-$HOME/.ciel/gf180mcuD}
# Toolchain pin (sim/toolchain.json): refuse a PDK that is not the pinned open_pdks revision.
want=$(sed -n 's/.*"pdk_version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$(dirname "${BASH_SOURCE[0]}")/../toolchain.json")
have=$(head -n 1 "$pdk/SOURCES" 2>/dev/null || true)
if [ -z "$want" ] || [ "$have" != "$want" ]; then
    printf 'PDK revision mismatch: %s has "%s", sim/toolchain.json pins "%s".\n' "$pdk" "$have" "$want" >&2
    exit 1
fi
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
num='[+-]?[0-9]*\.?[0-9]+([eE][+-]?[0-9]+)?'
case $mode in
gm|gm-pmos)
    corner=$1; temp=$2; i=$3; shift 3
    if [ "$mode" = gm-pmos ]; then
        model=pfet_06v0
        source_node=s
        supply='vsupply s 0 5'
        current_nodes='d 0'
    else
        model=nfet_06v0
        source_node=0
        supply=
        current_nodes='0 d'
    fi
    cat > "$d/p.sp" <<DECK
* Diode-connected $model, forced drain current, operating-point gm
.include $pdk/libs.tech/ngspice/design.ngspice
.lib $pdk/libs.tech/ngspice/sm141064.ngspice $corner
.temp $temp
$supply
iforce $current_nodes $i
xm d d $source_node $source_node $model $*
.control
op
print @m.xm.m0[gm]
quit
.endc
.end
DECK
    ;;
cj)
    corner=$1; temp=$2; model=$3; area=$4; vr=${5:-5}
    perim=$(awk -v a="$area" 'BEGIN{printf "%.6f", 4*sqrt(a)}')
    cat > "$d/p.sp" <<DECK
* reverse-biased diode, small-signal capacitance at 1 MHz
.include $pdk/libs.tech/ngspice/design.ngspice
.lib $pdk/libs.tech/ngspice/sm141064.ngspice $corner
.temp $temp
vr a 0 dc $vr ac 1
d1 0 a $model area=${area}p pj=${perim}u
.control
ac lin 1 1meg 1meg
let c = -imag(i(vr)) / (2*pi*1meg)
print c
quit
.endc
.end
DECK
    ;;
*) echo "usage: gm_cj.sh gm|gm-pmos|cj ..." >&2; exit 2 ;;
esac
output=$(ngspice -b "$d/p.sp" 2>&1) || { printf '%s\n' "$output" >&2; exit 1; }
line=$(grep -Eix "(@m\.xm\.m0\[gm\]|c)[[:space:]]*=[[:space:]]*${num}[[:space:]]*" <<< "$output" | head -1) || true
[ -n "$line" ] || { printf 'No measurement from ngspice.\n%s\n' "$output" >&2; exit 1; }
val=${line##*=}
if [ "$mode" = gm ] || [ "$mode" = gm-pmos ]; then awk -v v="$val" 'BEGIN{printf "%.2f\n", v*1e6}'
else awk -v v="$val" 'BEGIN{printf "%.1f\n", v*1e15}'; fi

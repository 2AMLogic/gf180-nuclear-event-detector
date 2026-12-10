#!/usr/bin/env bash
# Single-operating-point probe behind spec/decisions/0004-flag-output.md's
# timing-resistance estimate: R_int of a series ppolyf_u_1k_6p0 + pplus_u
# pair at a forced 1 uA. NOT a grid run (one `ngspice -b` per call).
# usage: rint_series.sh <res corner: res_typical|res_ss|res_ff> <temp_C> <poly_L_um> <pplus_L_um>
# Both resistors are 2 um wide. Prints R in ohms.
# PDK variant dir: $GF180_PDK_PATH, else ~/.ciel/gf180mcuD (see sim/pdk.json).
set -euo pipefail
corner=$1; temp=$2; lp=$3; ln=$4
pdk=${GF180_PDK_PATH:-$HOME/.ciel/gf180mcuD}
# Toolchain pin (sim/toolchain.json): refuse a PDK that is not the pinned open_pdks revision.
want=$(sed -n 's/.*"pdk_version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$(dirname "${BASH_SOURCE[0]}")/../toolchain.json")
have=$(head -n 1 "$pdk/SOURCES" 2>/dev/null || true)
if [ -z "$want" ] || [ "$have" != "$want" ]; then
    printf 'PDK revision mismatch: %s has "%s", sim/toolchain.json pins "%s".\n' "$pdk" "$have" "$want" >&2
    exit 1
fi
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
cat > "$d/p.sp" <<DECK
* series poly (1k, 6.0 V family) + p+ diffusion resistor, forced 1 uA
.include $pdk/libs.tech/ngspice/design.ngspice
.lib $pdk/libs.tech/ngspice/sm141064.ngspice $corner
.temp $temp
iforce 0 a 1u
x1 a b 0 ppolyf_u_1k_6p0 r_width=2u r_length=${lp}u
x2 b 0 0 pplus_u r_width=2u r_length=${ln}u
.control
op
print v(a)
quit
.endc
.end
DECK
output=$(ngspice -b "$d/p.sp" 2>&1) || { printf '%s\n' "$output" >&2; exit 1; }
v=$(grep -Eo '^v\(a\)[[:space:]]*=[[:space:]]*[+-]?[0-9.]+([eE][+-]?[0-9]+)?' <<< "$output" | sed 's/.*=[[:space:]]*//') || true
[ -n "$v" ] || { printf 'No R measurement from ngspice.\n%s\n' "$output" >&2; exit 1; }
awk -v v="$v" 'BEGIN{printf "%.1f\n", v/1e-6}'

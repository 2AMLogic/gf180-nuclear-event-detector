#!/usr/bin/env bash
#
# sim/smoke.sh -- the ONE command that proves this repo's sim harness works,
# from a clean checkout, with no configuration beyond a ngspice + PDK install
# (see sim/toolchain.json for the pins, sim/pdk.json for the PDK identity).
#
#   1. Corner-bundle unit tests (no simulator, no PDK): every corner's
#      composed deck carries one .lib card per device family -- diode,
#      resistor, MIM capacitor included -- in declaration order.
#   2. Harness selftest (the negative control): runs the 5 V bench's
#      PVT grid normally, then sabotaged (every family forced to typical),
#      and fails unless real corner switching measurably moved the result
#      and the sabotaged run's process sensitivity collapsed -- per
#      measurement floor, so the non-MOS families are covered too, not just
#      MOS. This step writes scratch output only.
#   3. Recorded smoke run: the same neutral bench over the full
#      default matrix, checked against its sanity band + process-sensitivity
#      floor, writing an append-only evidence record under
#      sim/smoke-5v/records/<record-id>.md with its raw decks and logs beside
#      it in sim/smoke-5v/corners/<record-id>/.
#
# CI runs this script (.github/workflows/smoke.yml). The bench exercises
# corner switching for a 6 V NMOS, a reverse-biased junction diode and a
# poly resistor. Its measurements verify the harness.

set -uo pipefail

SIM_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SIM_DIR}/.." && pwd)"
cd "${REPO_ROOT}" || exit 1

JOBS="${SMOKE_JOBS:-2}"
BENCH=sim/smoke-5v

echo "==== 1/3: corner-bundle unit tests (.lib card per family at every corner) ===="
if ! python3 -m unittest discover -s sim/tests; then
  echo "FAIL: corner-bundle unit tests did not pass -- the per-family .lib cards are not proven" >&2
  exit 1
fi

echo
echo "==== 2/3: ${BENCH} selftest (normal + sabotaged corners) ===="
if ! python3 -m sim.harness.cli selftest "${BENCH}" --jobs "${JOBS}"; then
  echo "FAIL: harness selftest did not pass for ${BENCH} -- corner switching is not proven; no evidence written" >&2
  exit 1
fi

echo
echo "==== 3/3: ${BENCH} recorded run (append-only evidence record) ===="
if ! python3 -m sim.harness.cli run "${BENCH}" --jobs "${JOBS}"; then
  echo "FAIL: recorded smoke run did not pass its checks for ${BENCH}" >&2
  exit 1
fi

echo
echo "smoke: PASS (unit tests + ${BENCH} selftest and recorded run)"

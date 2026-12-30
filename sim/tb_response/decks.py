"""Row 3 stimuli, matched to the row 2 deterministic rising-trip record."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from sim import bench_common as bc
from sim.harness.corners import PvtPoint, build_grid, resolve_corners, supply_points
from sim.tb_flag.generate import CSET_PIN, FLAG_PIN
from sim.tb_threshold import bench as threshold

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "manifest.json").read_bytes())
DEFAULT_THRESHOLD = MANIFEST["threshold_record"]
NOMINAL_SUPPLY_V = MANIFEST["nominal_supply_v"]
SUPPLY_TOLERANCE = MANIFEST["supply_tolerance"]
GRID = build_grid(resolve_corners(["mos"]), threshold.TEMPERATURES_C,
                  supply_points(NOMINAL_SUPPLY_V, SUPPLY_TOLERANCE))
ONSET = 100e-9
STOP = 25e-6
NOMINAL_WIDTH = 10e-6
LIMIT = 200e-9
ROUTING_F = 10e-15
SHAPES = {"r01_d5": (0.1e-9, 5e-9), "r01_d1000": (0.1e-9, 1e-6),
          "r1_d5": (1e-9, 5e-9), "r1_d1000": (1e-9, 1e-6)}
OP_VALUES = ("sense_trip", "pg_trip", "cj_f", "csense_f", "geff_s", "flag_pin_f",
             "flag_external_f")


def threshold_trips(record_id, detector):
    if not re.fullmatch(r"[\w-]+", record_id):
        raise ValueError("invalid threshold record ID")
    note = (threshold.HERE / "records" / f"{record_id}.md").read_text()
    digest = bc.sha256(detector)
    if f"- Detector netlist SHA-256: `{digest}`" not in note.splitlines():
        raise ValueError(f"threshold record {record_id} does not match detector SHA-256 {digest}")
    snapshot = threshold.HERE / "netlist-snapshots" / f"{record_id}.spice"
    if not snapshot.read_bytes().startswith(detector.encode()):
        raise ValueError("threshold detector snapshot differs")
    report_path = threshold.HERE / "corners" / record_id / "grid.report.json"
    report = json.loads(report_path.read_bytes())
    detector_path = bc.DETECTOR.relative_to(bc.REPO_ROOT).as_posix()
    closure = report["environment"].get("netlist_closure") or []
    hashes = [entry.get("sha256") for entry in closure
              if entry.get("scope") == "repo" and entry.get("path") == detector_path]
    if hashes != [digest]:
        raise ValueError(f"threshold grid netlist closure does not identify {detector_path} at {digest}")
    trips = {}
    for corner in report["corners"]:
        point = threshold.point_of(corner)
        if point in trips or corner["status"] not in ("pass", "fail"):
            raise ValueError(f"duplicate or incomplete threshold corner {point}")
        trips[point] = {}
        for setting in threshold.SETTINGS:
            name = f"{setting}_fine_up.irise"
            hits = [m for m in corner["measurements"] if m["name"] == name]
            if len(hits) != 1 or hits[0]["unit"] != "A" or hits[0]["status"] != "pass":
                raise ValueError(f"missing usable threshold {point} {name}")
            trip = hits[0]["value"]
            if type(trip) not in (float, int) or not math.isfinite(trip) or trip <= 0:
                raise ValueError(f"invalid rising trip {point} {name}: {trip}")
            trips[point][setting] = trip
    if set(trips) != {(p.corner.name, p.temp_c, p.vdd) for p in GRID}:
        raise ValueError("threshold record must contain the full 45-point matrix")
    return trips


@dataclass(frozen=True)
class Case:
    point: PvtPoint
    setting: str
    shape: str
    trip: float
    kind: str

    @property
    def id(self):
        return f"{self.point.corner_id}_{self.setting}_{self.shape}_{self.kind}"

    @property
    def peak(self):
        return self.trip * (0.9 if self.kind == "control" else 1.25)


def cases(trips, nominal=False):
    for point in GRID:
        key = point.corner.name, point.temp_c, point.vdd
        typical = key == ("tt", 27, NOMINAL_SUPPLY_V)
        if nominal and not typical:
            continue
        for setting, trip in trips[key].items():
            for shape in SHAPES:
                for kind in ("primary", "half"):
                    yield Case(point, setting, shape, trip, kind)
            if typical:
                yield Case(point, setting, "r1_d1000", trip, "control")


def time_marks(rise, decay, divisor):
    """Force steps on the fast edge and apex even when the DUT barely responds."""
    apex = math.log(decay / rise) / (1 / rise - 1 / decay)
    marks = {0.0, apex}
    last = 0.0
    for end, step in ((10 * rise, rise / 16), (max(10 * rise, min(10 * decay, 50e-9)),
                                               min(decay / 20, 1e-9))):
        count = math.ceil((end - last) / step) * divisor
        marks.update(last + (end - last) * i / count for i in range(1, count + 1))
        last = end
    return sorted(set(f"{ONSET + mark:.14g}" for mark in marks), key=float)


def deck(case, detector, pdk):
    p = case.point
    rise, decay = SHAPES[case.shape]
    tpeak = math.log(decay / rise) / (1 / rise - 1 / decay)
    scale = case.peak / (math.exp(-tpeak / decay) - math.exp(-tpeak / rise))
    divisor = 2 if case.kind == "half" else 1
    step = 5e-9 / divisor
    root = f"$PDK_ROOT/{pdk.variant}"
    libs = "\n".join(f'.lib "{root}/{pdk.model_lib_rel}" {s}' for s in p.corner.sections)
    marks = "\n".join(f"+ {t} {i % 2}" for i, t in enumerate(time_marks(rise, decay, divisor)))
    # Ground the other SENSE-device terminals for the diagonal nodal C measurement.
    # At AC only: the capacitors are open at DC and removed for the transient.
    clamp_nodes = ("xdut.pg", "xdut.vcg", "xdut.nb", "xdut.cmt")
    clamps = "\n".join(f"Cprobe{i} {node} 0 1e-24" for i, node in enumerate(clamp_nodes))
    clamp_on = "\n".join(f"alter cprobe{i} = 1" for i in range(len(clamp_nodes)))
    clamp_off = "\n".join(f"alter cprobe{i} = 1e-24" for i in range(len(clamp_nodes)))
    return f"""* tb_response {case.id} ; positive photocurrent flows from SENSE to ground
.include "{root}/{pdk.design_include_rel}"
{libs}
.temp {p.temp_c}
.options method=gear
{detector}
Vdd vdd 0 {p.vdd}
XDUT vdd 0 sense rset 0 cset pin_f {bc.SUBCKT}
Rset rset 0 {threshold.SETTINGS[case.setting][0]}
Vpu pu vdd dc 0 ac 1
Rpu pu flag 10k
Vpf flag pin_f 0
Cf flag 0 {10 - FLAG_PIN:g}p
Ct cset 0 {10 - CSET_PIN:g}p
Crouting sense 0 {ROUTING_F}
Vph sense ph 0
Iph ph 0 dc 0 EXP(0 {scale:.16g} {ONSET} {rise} {ONSET} {decay})
* Unconnected time marks constrain integration without driving the DUT.
Vmark marks 0 PWL(0 0
{marks}
+ )
Ical sense 0 dc 0 ac 0
{clamps}
Rhold vdd xdut.q 1
Rholdb xdut.qb 0 1
.ic v(xdut.q)=0 v(xdut.qb)={p.vdd}
.control
set num_threads=1
set numdgt=14
set wr_singlescale
* Same asserted-state FLAG pin measurement as tb_flag.
ac lin 1 1meg 1meg
let m_flag_pin_f = imag(i(vpf)/v(pin_f))/(2*pi*1e6)
let m_flag_external_f = 10e-12 - m_flag_pin_f
alter cf = $&m_flag_external_f
let m_flag_external_f = @cf[capacitance]
print m_flag_pin_f m_flag_external_f
alter @vpu[acmag] = 0
alter rhold = 1e16
alter rholdb = 1e16
alter @ical[dc] = {case.trip}
alter @ical[acmag] = 1
op
let m_sense_trip = v(sense)
let m_pg_trip = v(xdut.pg)
let m_cj_f = @d.xdut.dsense[cd]
print m_sense_trip m_pg_trip m_cj_f
ac lin 1 1k 1k
let m_geff_s = real(-1/v(sense))
print m_geff_s
{clamp_on}
ac lin 1 1meg 1meg
let m_csense_f = imag(-1/v(sense))/(2*pi*1e6)
print m_csense_f
{clamp_off}
alter @ical[dc] = 0
save i(vph) v(sense) v(xdut.pg) v(xdut.trig) v(xdut.q) v(flag)
tran {step} {STOP} 0 {step}
* Extend an unreleased excursion before grading a missing release.
if v(flag)[length(time)-1] lt {0.7 * p.vdd}
  tran {step} 100u 0 {step}
end
wrdata wave.txt i(vph) v(sense) v(xdut.pg) v(xdut.trig) v(xdut.q) v(flag)
quit
.endc
.end
"""

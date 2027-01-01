* Zero-voltage start, a 100 ms power-up followed by a KPULSE x I_set pulse at 111 ms.
* detector.spice is a copy of design/gf180_nuclear_event_detector.spice staged
* beside the decks (see README.md): klt sim does not stage an include from
* above the deck's directory.
Vdd vdd 0 PWL(0 0 100m {VFINAL})
.include "detector.spice"

.subckt loaded_detector vdd flag params: rset=100k iph=20u
XDUT vdd 0 sense setting 0 cset flag gf180_nuclear_event_detector
Rset setting 0 {rset}
Cset cset 0 10n
Rpu vdd flag 10k
Cl flag 0 10p
Ipulse sense 0 PULSE(0 {iph} 111m 5n 5n 1u 1)
.ends loaded_detector
Xlo vdd flag_lo loaded_detector rset=100k iph={KPULSE*10u}
Xhi vdd flag_hi loaded_detector rset=1k iph={KPULSE*1m}

.control
set num_threads=1
set numdgt=10
save v(vdd) v(flag_lo) v(flag_hi)
tran 5u 135m 0 5u uic
if time[length(time)-1] < 0.134999999
  echo Incomplete transient
  quit 1
end
let elapsed_ns = (time - 111m) * 1e9
let elapsed_ms = (time - 111m) * 1e3
foreach setting lo hi
  echo Output $setting
  let before_min = -1
  let assert_ns = -1
  let release_ms = -1
  let final_min = -1
  let ratio = v(flag_{$setting})/(v(vdd)+1e-30)
  meas tran before_min min ratio from=100m to=111m
  meas tran assert_ns find elapsed_ns when ratio=0.3 fall=1 td=111m
  meas tran release_ms find elapsed_ms when ratio=0.7 rise=1 td=111m
  meas tran final_min min ratio from=134m to=135m
  if before_min < 0.7 or final_min < 0.7
    echo FLAG failed to stay released at setting $setting
    quit 1
  end
  if assert_ns <= 0 or assert_ns > 1010
    echo Missing assertion during the pulse at setting $setting
    quit 1
  end
  if release_ms <= 0.00101 or release_ms >= 23
    echo Missing release after the pulse at setting $setting
    quit 1
  end
end
quit 0
.endc

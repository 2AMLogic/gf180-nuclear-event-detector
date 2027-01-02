v {xschem version=3.1.0 file_version=1.2
* gf180-nuclear-event-detector -- detector schematic (source of truth).
* Derived netlist: design/derive_netlist.py. Connectivity is by named pin labels.
}
G {}
K {}
V {}
S {}
E {}
T {Ports, in subcircuit pin order: VDD GND SENSE R_SET TEST CSET FLAG} 0 -220 0 0 0.4 0.4 {}
C {devices/iopin.sym} 0 -110 0 0 {name=P1 lab=VDD}
C {devices/iopin.sym} 260 -110 0 0 {name=P2 lab=GND}
C {devices/iopin.sym} 520 -110 0 0 {name=P3 lab=SENSE}
C {devices/iopin.sym} 780 -110 0 0 {name=P4 lab=R_SET}
C {devices/ipin.sym} 1040 -110 0 0 {name=P5 lab=TEST}
C {devices/iopin.sym} 1300 -110 0 0 {name=P6 lab=CSET}
C {devices/opin.sym} 1560 -110 0 0 {name=P7 lab=FLAG}

T {== Sensing junction: Nwell/P-substrate diode, 1024 um^2, cathode at SENSE (record 0001) ==} 0 220 0 0 0.4 0.4 {}
C {symbols/diode_nw2ps_06v0.sym} 0 440 0 0 {name=DSENSE
model=diode_nw2ps_06v0
r_w=32u
r_l=32u
}
N 0 410 0 370 {lab=GND}
C {devices/lab_pin.sym} 0 370 1 0 {name=l0_p lab=GND}
N 0 470 0 510 {lab=SENSE}
C {devices/lab_pin.sym} 0 510 1 1 {name=l0_m lab=SENSE}

T {== Common-gate high-side mirror input (records 0001, 0003): MCG holds SENSE and passes its current to the diode-connected MPIN ==} 0 660 0 0 0.4 0.4 {}
C {symbols/pfet_06v0.sym} 0 880 0 0 {name=MPIN
model=pfet_06v0
W=10u
L=1.5u
m=12
}
N 20 910 20 950 {lab=PG}
C {devices/lab_pin.sym} 20 950 1 1 {name=l1_D lab=PG}
N -20 880 -60 880 {lab=PG}
C {devices/lab_pin.sym} -60 880 0 1 {name=l1_G lab=PG}
N 20 850 20 810 {lab=VDD}
C {devices/lab_pin.sym} 20 810 1 0 {name=l1_S lab=VDD}
N 20 880 60 880 {lab=VDD}
C {devices/lab_pin.sym} 60 880 0 0 {name=l1_B lab=VDD}

C {symbols/pfet_06v0.sym} 260 880 0 0 {name=MPSEN
model=pfet_06v0
W=12u
L=1.5u
m=2
}
N 280 910 280 950 {lab=CMPC}
C {devices/lab_pin.sym} 280 950 1 1 {name=l2_D lab=CMPC}
N 240 880 200 880 {lab=PG}
C {devices/lab_pin.sym} 200 880 0 1 {name=l2_G lab=PG}
N 280 850 280 810 {lab=VDD}
C {devices/lab_pin.sym} 280 810 1 0 {name=l2_S lab=VDD}
N 280 880 320 880 {lab=VDD}
C {devices/lab_pin.sym} 320 880 0 0 {name=l2_B lab=VDD}

C {symbols/nfet_06v0.sym} 520 880 0 0 {name=MCG
model=nfet_06v0
W=100u
L=0.8u
m=4
}
N 540 850 540 810 {lab=PG}
C {devices/lab_pin.sym} 540 810 1 0 {name=l3_D lab=PG}
N 500 880 460 880 {lab=VCG}
C {devices/lab_pin.sym} 460 880 0 1 {name=l3_G lab=VCG}
N 540 910 540 950 {lab=SENSE}
C {devices/lab_pin.sym} 540 950 1 1 {name=l3_S lab=SENSE}
N 540 880 580 880 {lab=GND}
C {devices/lab_pin.sym} 580 880 0 0 {name=l3_B lab=GND}

C {symbols/nfet_06v0.sym} 780 880 0 0 {name=MIB
model=nfet_06v0
W=1.75u
L=2u
m=5
}
N 800 850 800 810 {lab=SENSE}
C {devices/lab_pin.sym} 800 810 1 0 {name=l4_D lab=SENSE}
N 760 880 720 880 {lab=NB}
C {devices/lab_pin.sym} 720 880 0 1 {name=l4_G lab=NB}
N 800 910 800 950 {lab=GND}
C {devices/lab_pin.sym} 800 950 1 1 {name=l4_S lab=GND}
N 800 880 840 880 {lab=GND}
C {devices/lab_pin.sym} 840 880 0 0 {name=l4_B lab=GND}

C {symbols/nfet_06v0.sym} 1040 880 0 0 {name=MIBC
model=nfet_06v0
W=1.82u
L=2u
}
N 1060 850 1060 810 {lab=CMPC}
C {devices/lab_pin.sym} 1060 810 1 0 {name=l5_D lab=CMPC}
N 1020 880 980 880 {lab=NB}
C {devices/lab_pin.sym} 980 880 0 1 {name=l5_G lab=NB}
N 1060 910 1060 950 {lab=GND}
C {devices/lab_pin.sym} 1060 950 1 1 {name=l5_S lab=GND}
N 1060 880 1100 880 {lab=GND}
C {devices/lab_pin.sym} 1100 880 0 0 {name=l5_B lab=GND}

C {symbols/pfet_06v0.sym} 1300 880 0 0 {name=MCGB
model=pfet_06v0
W=10u
L=4u
m=2
}
N 1320 910 1320 950 {lab=VCG}
C {devices/lab_pin.sym} 1320 950 1 1 {name=l6_D lab=VCG}
N 1280 880 1240 880 {lab=PGB}
C {devices/lab_pin.sym} 1240 880 0 1 {name=l6_G lab=PGB}
N 1320 850 1320 810 {lab=VDD}
C {devices/lab_pin.sym} 1320 810 1 0 {name=l6_S lab=VDD}
N 1320 880 1360 880 {lab=VDD}
C {devices/lab_pin.sym} 1360 880 0 0 {name=l6_B lab=VDD}

C {symbols/ppolyf_u_1k_6p0.sym} 1560 880 0 0 {name=RCG
W=2u
L=432u
model=ppolyf_u_1k_6p0
}
N 1560 850 1560 810 {lab=VCG}
C {devices/lab_pin.sym} 1560 810 1 0 {name=l7_P lab=VCG}
N 1560 910 1560 950 {lab=GND}
C {devices/lab_pin.sym} 1560 950 1 1 {name=l7_M lab=GND}
N 1540 880 1500 880 {lab=GND}
C {devices/lab_pin.sym} 1500 880 0 1 {name=l7_B lab=GND}

C {symbols/cap_mim_analog.sym} 1820 880 0 0 {name=CCG
W=40u
L=40u
model=cap_mim_2f0_m3m4_noshield
}
N 1820 850 1820 810 {lab=VCG}
C {devices/lab_pin.sym} 1820 810 1 0 {name=l8_G lab=VCG}
N 1820 910 1820 950 {lab=GND}
C {devices/lab_pin.sym} 1820 950 1 1 {name=l8_B lab=GND}

T {== Hysteretic current comparator (record 0002): TRIG asserts when 1/5 of the mirrored sense current exceeds 1/5 of I_set ==} 0 1320 0 0 0.4 0.4 {}
C {symbols/nfet_06v0.sym} 0 1540 0 0 {name=MNIN
model=nfet_06v0
W=20u
L=1u
}
N 20 1510 20 1470 {lab=CMPP}
C {devices/lab_pin.sym} 20 1470 1 0 {name=l10_D lab=CMPP}
N -20 1540 -60 1540 {lab=CMPP}
C {devices/lab_pin.sym} -60 1540 0 1 {name=l10_G lab=CMPP}
N 20 1570 20 1610 {lab=GND}
C {devices/lab_pin.sym} 20 1610 1 1 {name=l10_S lab=GND}
N 20 1540 60 1540 {lab=GND}
C {devices/lab_pin.sym} 60 1540 0 0 {name=l10_B lab=GND}

C {symbols/nfet_06v0.sym} 260 1540 0 0 {name=MNOUT
model=nfet_06v0
W=20u
L=1u
}
N 280 1510 280 1470 {lab=CMPX}
C {devices/lab_pin.sym} 280 1470 1 0 {name=l11_D lab=CMPX}
N 240 1540 200 1540 {lab=CMPP}
C {devices/lab_pin.sym} 200 1540 0 1 {name=l11_G lab=CMPP}
N 280 1570 280 1610 {lab=GND}
C {devices/lab_pin.sym} 280 1610 1 1 {name=l11_S lab=GND}
N 280 1540 320 1540 {lab=GND}
C {devices/lab_pin.sym} 320 1540 0 0 {name=l11_B lab=GND}

C {symbols/pfet_06v0.sym} 520 1540 0 0 {name=MPOUT
model=pfet_06v0
W=2.08u
L=3u
m=6
}
N 540 1570 540 1610 {lab=CMPN}
C {devices/lab_pin.sym} 540 1610 1 1 {name=l12_D lab=CMPN}
N 500 1540 460 1540 {lab=PGR}
C {devices/lab_pin.sym} 460 1540 0 1 {name=l12_G lab=PGR}
N 540 1510 540 1470 {lab=VDD}
C {devices/lab_pin.sym} 540 1470 1 0 {name=l12_S lab=VDD}
N 540 1540 580 1540 {lab=VDD}
C {devices/lab_pin.sym} 580 1540 0 0 {name=l12_B lab=VDD}

C {symbols/nfet_06v0.sym} 780 1540 0 0 {name=MHSW
model=nfet_06v0
W=8u
L=1u
}
N 800 1510 800 1470 {lab=CMPN}
C {devices/lab_pin.sym} 800 1470 1 0 {name=l13_D lab=CMPN}
N 760 1540 720 1540 {lab=TRIG}
C {devices/lab_pin.sym} 720 1540 0 1 {name=l13_G lab=TRIG}
N 800 1570 800 1610 {lab=CMPH}
C {devices/lab_pin.sym} 800 1610 1 1 {name=l13_S lab=CMPH}
N 800 1540 840 1540 {lab=GND}
C {devices/lab_pin.sym} 840 1540 0 0 {name=l13_B lab=GND}

C {symbols/nfet_06v0.sym} 1040 1540 0 0 {name=MH
model=nfet_06v0
W=15u
L=3u
}
N 1060 1510 1060 1470 {lab=CMPH}
C {devices/lab_pin.sym} 1060 1470 1 0 {name=l14_D lab=CMPH}
N 1020 1540 980 1540 {lab=IREFP}
C {devices/lab_pin.sym} 980 1540 0 1 {name=l14_G lab=IREFP}
N 1060 1570 1060 1610 {lab=GND}
C {devices/lab_pin.sym} 1060 1610 1 1 {name=l14_S lab=GND}
N 1060 1540 1100 1540 {lab=GND}
C {devices/lab_pin.sym} 1100 1540 0 0 {name=l14_B lab=GND}

C {symbols/pfet_06v0.sym} 1300 1540 0 0 {name=MINVP
model=pfet_06v0
W=5u
L=1u
}
N 1320 1570 1320 1610 {lab=TRIG}
C {devices/lab_pin.sym} 1320 1610 1 1 {name=l15_D lab=TRIG}
N 1280 1540 1240 1540 {lab=CMPN}
C {devices/lab_pin.sym} 1240 1540 0 1 {name=l15_G lab=CMPN}
N 1320 1510 1320 1470 {lab=VDD}
C {devices/lab_pin.sym} 1320 1470 1 0 {name=l15_S lab=VDD}
N 1320 1540 1360 1540 {lab=VDD}
C {devices/lab_pin.sym} 1360 1540 0 0 {name=l15_B lab=VDD}

C {symbols/nfet_06v0.sym} 1560 1540 0 0 {name=MINVN
model=nfet_06v0
W=5u
L=1u
}
N 1580 1510 1580 1470 {lab=TRIG}
C {devices/lab_pin.sym} 1580 1470 1 0 {name=l16_D lab=TRIG}
N 1540 1540 1500 1540 {lab=CMPN}
C {devices/lab_pin.sym} 1500 1540 0 1 {name=l16_G lab=CMPN}
N 1580 1570 1580 1610 {lab=GND}
C {devices/lab_pin.sym} 1580 1610 1 1 {name=l16_S lab=GND}
N 1580 1540 1620 1540 {lab=GND}
C {devices/lab_pin.sym} 1620 1540 0 0 {name=l16_B lab=GND}

C {symbols/nfet_06v0.sym} 0 1710 0 0 {name=MNIC
model=nfet_06v0
W=14u
L=0.7u
}
N 20 1680 20 1640 {lab=CMPC}
C {devices/lab_pin.sym} 20 1640 1 0 {name=l90_D lab=CMPC}
N -20 1710 -60 1710 {lab=CMPC}
C {devices/lab_pin.sym} -60 1710 0 1 {name=l90_G lab=CMPC}
N 20 1740 20 1780 {lab=CMPP}
C {devices/lab_pin.sym} 20 1780 1 1 {name=l90_S lab=CMPP}
N 20 1710 60 1710 {lab=GND}
C {devices/lab_pin.sym} 60 1710 0 0 {name=l90_B lab=GND}

C {symbols/nfet_06v0.sym} 260 1710 0 0 {name=MNOC
model=nfet_06v0
W=14u
L=0.7u
}
N 280 1680 280 1640 {lab=CMPN}
C {devices/lab_pin.sym} 280 1640 1 0 {name=l91_D lab=CMPN}
N 240 1710 200 1710 {lab=CMPC}
C {devices/lab_pin.sym} 200 1710 0 1 {name=l91_G lab=CMPC}
N 280 1740 280 1780 {lab=CMPX}
C {devices/lab_pin.sym} 280 1780 1 1 {name=l91_S lab=CMPX}
N 280 1710 320 1710 {lab=GND}
C {devices/lab_pin.sym} 320 1710 0 0 {name=l91_B lab=GND}

T {== Built-in test: TEST draws a nominal 2.8 x I_set from SENSE (record 0005) ==} 0 1760 0 0 0.4 0.4 {}
C {symbols/nfet_06v0.sym} 0 1980 0 0 {name=MTSW
model=nfet_06v0
W=40u
L=1u
}
N 20 1950 20 1910 {lab=SENSE}
C {devices/lab_pin.sym} 20 1910 1 0 {name=l17_D lab=SENSE}
N -20 1980 -60 1980 {lab=TEST}
C {devices/lab_pin.sym} -60 1980 0 1 {name=l17_G lab=TEST}
N 20 2010 20 2050 {lab=CMT}
C {devices/lab_pin.sym} 20 2050 1 1 {name=l17_S lab=CMT}
N 20 1980 60 1980 {lab=GND}
C {devices/lab_pin.sym} 60 1980 0 0 {name=l17_B lab=GND}

C {symbols/nfet_06v0.sym} 260 1980 0 0 {name=MTEST
model=nfet_06v0
W=70u
L=3u
m=8
}
N 280 1950 280 1910 {lab=CMT}
C {devices/lab_pin.sym} 280 1910 1 0 {name=l18_D lab=CMT}
N 240 1980 200 1980 {lab=IREFP}
C {devices/lab_pin.sym} 200 1980 0 1 {name=l18_G lab=IREFP}
N 280 2010 280 2050 {lab=GND}
C {devices/lab_pin.sym} 280 2050 1 1 {name=l18_S lab=GND}
N 280 1980 320 1980 {lab=GND}
C {devices/lab_pin.sym} 320 1980 0 0 {name=l18_B lab=GND}

T {== Reference current servo: I_set = V_ref / R_set, R_set external from R_SET to ground (record 0002) ==} 0 2200 0 0 0.4 0.4 {}
C {symbols/pfet_06v0.sym} 0 2420 0 0 {name=MPRU
model=pfet_06v0
W=0.5u
L=50u
}
N 20 2450 20 2490 {lab=PGR}
C {devices/lab_pin.sym} 20 2490 1 1 {name=l19_D lab=PGR}
N -20 2420 -60 2420 {lab=GND}
C {devices/lab_pin.sym} -60 2420 0 1 {name=l19_G lab=GND}
N 20 2390 20 2350 {lab=VDD}
C {devices/lab_pin.sym} 20 2350 1 0 {name=l19_S lab=VDD}
N 20 2420 60 2420 {lab=VDD}
C {devices/lab_pin.sym} 60 2420 0 0 {name=l19_B lab=VDD}

C {symbols/pfet_06v0.sym} 260 2420 0 0 {name=MR
model=pfet_06v0
W=10u
L=3u
m=6
}
N 280 2450 280 2490 {lab=R_SET}
C {devices/lab_pin.sym} 280 2490 1 1 {name=l20_D lab=R_SET}
N 240 2420 200 2420 {lab=PGR}
C {devices/lab_pin.sym} 200 2420 0 1 {name=l20_G lab=PGR}
N 280 2390 280 2350 {lab=VDD}
C {devices/lab_pin.sym} 280 2350 1 0 {name=l20_S lab=VDD}
N 280 2420 320 2420 {lab=VDD}
C {devices/lab_pin.sym} 320 2420 0 0 {name=l20_B lab=VDD}

C {symbols/pfet_06v0.sym} 520 2420 0 0 {name=MR2
model=pfet_06v0
W=1u
L=3u
m=3
}
N 540 2450 540 2490 {lab=IREFP}
C {devices/lab_pin.sym} 540 2490 1 1 {name=l21_D lab=IREFP}
N 500 2420 460 2420 {lab=PGR}
C {devices/lab_pin.sym} 460 2420 0 1 {name=l21_G lab=PGR}
N 540 2390 540 2350 {lab=VDD}
C {devices/lab_pin.sym} 540 2350 1 0 {name=l21_S lab=VDD}
N 540 2420 580 2420 {lab=VDD}
C {devices/lab_pin.sym} 580 2420 0 0 {name=l21_B lab=VDD}

C {symbols/nfet_06v0.sym} 780 2420 0 0 {name=MNR
model=nfet_06v0
W=10u
L=3u
}
N 800 2390 800 2350 {lab=IREFP}
C {devices/lab_pin.sym} 800 2350 1 0 {name=l22_D lab=IREFP}
N 760 2420 720 2420 {lab=IREFP}
C {devices/lab_pin.sym} 720 2420 0 1 {name=l22_G lab=IREFP}
N 800 2450 800 2490 {lab=GND}
C {devices/lab_pin.sym} 800 2490 1 1 {name=l22_S lab=GND}
N 800 2420 840 2420 {lab=GND}
C {devices/lab_pin.sym} 840 2420 0 0 {name=l22_B lab=GND}

C {symbols/pfet_06v0.sym} 1040 2420 0 0 {name=MORM
model=pfet_06v0
W=20u
L=40u
}
N 1060 2450 1060 2490 {lab=ORM}
C {devices/lab_pin.sym} 1060 2490 1 1 {name=l23_D lab=ORM}
N 1020 2420 980 2420 {lab=VREF}
C {devices/lab_pin.sym} 980 2420 0 1 {name=l23_G lab=VREF}
N 1060 2390 1060 2350 {lab=ORS}
C {devices/lab_pin.sym} 1060 2350 1 0 {name=l23_S lab=ORS}
N 1060 2420 1100 2420 {lab=VDD}
C {devices/lab_pin.sym} 1100 2420 0 0 {name=l23_B lab=VDD}

C {symbols/pfet_06v0.sym} 1300 2420 0 0 {name=MORP
model=pfet_06v0
W=20u
L=40u
}
N 1320 2450 1320 2490 {lab=OR1}
C {devices/lab_pin.sym} 1320 2490 1 1 {name=l24_D lab=OR1}
N 1280 2420 1240 2420 {lab=R_SET}
C {devices/lab_pin.sym} 1240 2420 0 1 {name=l24_G lab=R_SET}
N 1320 2390 1320 2350 {lab=ORS}
C {devices/lab_pin.sym} 1320 2350 1 0 {name=l24_S lab=ORS}
N 1320 2420 1360 2420 {lab=VDD}
C {devices/lab_pin.sym} 1360 2420 0 0 {name=l24_B lab=VDD}

C {symbols/nfet_06v0.sym} 1560 2420 0 0 {name=MORNM
model=nfet_06v0
W=20u
L=10u
}
N 1580 2390 1580 2350 {lab=ORM}
C {devices/lab_pin.sym} 1580 2350 1 0 {name=l25_D lab=ORM}
N 1540 2420 1500 2420 {lab=ORM}
C {devices/lab_pin.sym} 1500 2420 0 1 {name=l25_G lab=ORM}
N 1580 2450 1580 2490 {lab=GND}
C {devices/lab_pin.sym} 1580 2490 1 1 {name=l25_S lab=GND}
N 1580 2420 1620 2420 {lab=GND}
C {devices/lab_pin.sym} 1620 2420 0 0 {name=l25_B lab=GND}

C {symbols/nfet_06v0.sym} 1820 2420 0 0 {name=MORNP
model=nfet_06v0
W=20u
L=10u
}
N 1840 2390 1840 2350 {lab=OR1}
C {devices/lab_pin.sym} 1840 2350 1 0 {name=l26_D lab=OR1}
N 1800 2420 1760 2420 {lab=ORM}
C {devices/lab_pin.sym} 1760 2420 0 1 {name=l26_G lab=ORM}
N 1840 2450 1840 2490 {lab=GND}
C {devices/lab_pin.sym} 1840 2490 1 1 {name=l26_S lab=GND}
N 1840 2420 1880 2420 {lab=GND}
C {devices/lab_pin.sym} 1880 2420 0 0 {name=l26_B lab=GND}

C {symbols/pfet_06v0.sym} 0 2640 0 0 {name=MORT
model=pfet_06v0
W=3u
L=4u
}
N 20 2670 20 2710 {lab=ORS}
C {devices/lab_pin.sym} 20 2710 1 1 {name=l27_D lab=ORS}
N -20 2640 -60 2640 {lab=GBP}
C {devices/lab_pin.sym} -60 2640 0 1 {name=l27_G lab=GBP}
N 20 2610 20 2570 {lab=VDD}
C {devices/lab_pin.sym} 20 2570 1 0 {name=l27_S lab=VDD}
N 20 2640 60 2640 {lab=VDD}
C {devices/lab_pin.sym} 60 2640 0 0 {name=l27_B lab=VDD}

C {symbols/nfet_06v0.sym} 260 2640 0 0 {name=MOR2N
model=nfet_06v0
W=20u
L=1u
}
N 280 2610 280 2570 {lab=PGR}
C {devices/lab_pin.sym} 280 2570 1 0 {name=l28_D lab=PGR}
N 240 2640 200 2640 {lab=OR1}
C {devices/lab_pin.sym} 200 2640 0 1 {name=l28_G lab=OR1}
N 280 2670 280 2710 {lab=GND}
C {devices/lab_pin.sym} 280 2710 1 1 {name=l28_S lab=GND}
N 280 2640 320 2640 {lab=GND}
C {devices/lab_pin.sym} 320 2640 0 0 {name=l28_B lab=GND}

C {symbols/pfet_06v0.sym} 520 2640 0 0 {name=MOR2P
model=pfet_06v0
W=10u
L=4u
}
N 540 2670 540 2710 {lab=PGR}
C {devices/lab_pin.sym} 540 2710 1 1 {name=l29_D lab=PGR}
N 500 2640 460 2640 {lab=GBP}
C {devices/lab_pin.sym} 460 2640 0 1 {name=l29_G lab=GBP}
N 540 2610 540 2570 {lab=VDD}
C {devices/lab_pin.sym} 540 2570 1 0 {name=l29_S lab=VDD}
N 540 2640 580 2640 {lab=VDD}
C {devices/lab_pin.sym} 580 2640 0 0 {name=l29_B lab=VDD}

C {symbols/cap_mim_analog.sym} 780 2640 0 0 {name=COR
model=cap_mim_2f0_m3m4_noshield
W=100u
L=100u
}
N 780 2610 780 2570 {lab=OR1}
C {devices/lab_pin.sym} 780 2570 1 0 {name=l30_G lab=OR1}
N 780 2670 780 2710 {lab=PGR}
C {devices/lab_pin.sym} 780 2710 1 1 {name=l30_B lab=PGR}

T {== 1.0 V reference: current-mode bandgap on P+/Nwell diodes with a V_ref-shunted start-up; bias copies for NB and GBP (records 0002, 0004) ==} 0 2860 0 0 0.4 0.4 {}
C {symbols/pfet_06v0.sym} 0 3080 0 0 {name=MB1
model=pfet_06v0
W=10u
L=4u
m=2
}
N 20 3110 20 3150 {lab=BGA}
C {devices/lab_pin.sym} 20 3150 1 1 {name=l31_D lab=BGA}
N -20 3080 -60 3080 {lab=PGB}
C {devices/lab_pin.sym} -60 3080 0 1 {name=l31_G lab=PGB}
N 20 3050 20 3010 {lab=VDD}
C {devices/lab_pin.sym} 20 3010 1 0 {name=l31_S lab=VDD}
N 20 3080 60 3080 {lab=VDD}
C {devices/lab_pin.sym} 60 3080 0 0 {name=l31_B lab=VDD}

C {symbols/pfet_06v0.sym} 260 3080 0 0 {name=MB2
model=pfet_06v0
W=10u
L=4u
m=2
}
N 280 3110 280 3150 {lab=BGB}
C {devices/lab_pin.sym} 280 3150 1 1 {name=l32_D lab=BGB}
N 240 3080 200 3080 {lab=PGB}
C {devices/lab_pin.sym} 200 3080 0 1 {name=l32_G lab=PGB}
N 280 3050 280 3010 {lab=VDD}
C {devices/lab_pin.sym} 280 3010 1 0 {name=l32_S lab=VDD}
N 280 3080 320 3080 {lab=VDD}
C {devices/lab_pin.sym} 320 3080 0 0 {name=l32_B lab=VDD}

C {symbols/pfet_06v0.sym} 520 3080 0 0 {name=MB3
model=pfet_06v0
W=10u
L=4u
m=2
}
N 540 3110 540 3150 {lab=VREF}
C {devices/lab_pin.sym} 540 3150 1 1 {name=l33_D lab=VREF}
N 500 3080 460 3080 {lab=PGB}
C {devices/lab_pin.sym} 460 3080 0 1 {name=l33_G lab=PGB}
N 540 3050 540 3010 {lab=VDD}
C {devices/lab_pin.sym} 540 3010 1 0 {name=l33_S lab=VDD}
N 540 3080 580 3080 {lab=VDD}
C {devices/lab_pin.sym} 580 3080 0 0 {name=l33_B lab=VDD}

C {symbols/pfet_06v0.sym} 780 3080 0 0 {name=MBB
model=pfet_06v0
W=10u
L=4u
m=4
}
N 800 3110 800 3150 {lab=NB}
C {devices/lab_pin.sym} 800 3150 1 1 {name=l34_D lab=NB}
N 760 3080 720 3080 {lab=PGB}
C {devices/lab_pin.sym} 720 3080 0 1 {name=l34_G lab=PGB}
N 800 3050 800 3010 {lab=VDD}
C {devices/lab_pin.sym} 800 3010 1 0 {name=l34_S lab=VDD}
N 800 3080 840 3080 {lab=VDD}
C {devices/lab_pin.sym} 840 3080 0 0 {name=l34_B lab=VDD}

C {symbols/pfet_06v0.sym} 1040 3080 0 0 {name=MBP
model=pfet_06v0
W=10u
L=4u
}
N 1060 3110 1060 3150 {lab=GBP}
C {devices/lab_pin.sym} 1060 3150 1 1 {name=l35_D lab=GBP}
N 1020 3080 980 3080 {lab=GBP}
C {devices/lab_pin.sym} 980 3080 0 1 {name=l35_G lab=GBP}
N 1060 3050 1060 3010 {lab=VDD}
C {devices/lab_pin.sym} 1060 3010 1 0 {name=l35_S lab=VDD}
N 1060 3080 1100 3080 {lab=VDD}
C {devices/lab_pin.sym} 1100 3080 0 0 {name=l35_B lab=VDD}

C {symbols/nfet_06v0.sym} 1300 3080 0 0 {name=MNB
model=nfet_06v0
W=48.5u
L=2u
}
N 1320 3050 1320 3010 {lab=NB}
C {devices/lab_pin.sym} 1320 3010 1 0 {name=l36_D lab=NB}
N 1280 3080 1240 3080 {lab=NB}
C {devices/lab_pin.sym} 1240 3080 0 1 {name=l36_G lab=NB}
N 1320 3110 1320 3150 {lab=GND}
C {devices/lab_pin.sym} 1320 3150 1 1 {name=l36_S lab=GND}
N 1320 3080 1360 3080 {lab=GND}
C {devices/lab_pin.sym} 1360 3080 0 0 {name=l36_B lab=GND}

C {symbols/nfet_06v0.sym} 1560 3080 0 0 {name=MNBP
model=nfet_06v0
W=2u
L=2u
}
N 1580 3050 1580 3010 {lab=GBP}
C {devices/lab_pin.sym} 1580 3010 1 0 {name=l37_D lab=GBP}
N 1540 3080 1500 3080 {lab=NB}
C {devices/lab_pin.sym} 1500 3080 0 1 {name=l37_G lab=NB}
N 1580 3110 1580 3150 {lab=GND}
C {devices/lab_pin.sym} 1580 3150 1 1 {name=l37_S lab=GND}
N 1580 3080 1620 3080 {lab=GND}
C {devices/lab_pin.sym} 1620 3080 0 0 {name=l37_B lab=GND}

C {symbols/diode_pd2nw_06v0.sym} 1820 3080 0 0 {name=DB1
model=diode_pd2nw_06v0
r_w=2u
r_l=2u
}
N 1820 3050 1820 3010 {lab=BGA}
C {devices/lab_pin.sym} 1820 3010 1 0 {name=l38_p lab=BGA}
N 1820 3110 1820 3150 {lab=GND}
C {devices/lab_pin.sym} 1820 3150 1 1 {name=l38_m lab=GND}

C {symbols/diode_pd2nw_06v0.sym} 0 3300 0 0 {name=DB2
model=diode_pd2nw_06v0
r_w=8u
r_l=8u
}
N 0 3270 0 3230 {lab=BGC}
C {devices/lab_pin.sym} 0 3230 1 0 {name=l39_p lab=BGC}
N 0 3330 0 3370 {lab=GND}
C {devices/lab_pin.sym} 0 3370 1 1 {name=l39_m lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 260 3300 0 0 {name=RBA
model=ppolyf_u_1k_6p0
W=2u
L=160u
}
N 260 3330 260 3370 {lab=GND}
C {devices/lab_pin.sym} 260 3370 1 1 {name=l40_M lab=GND}
N 260 3270 260 3230 {lab=BGA}
C {devices/lab_pin.sym} 260 3230 1 0 {name=l40_P lab=BGA}
N 240 3300 200 3300 {lab=GND}
C {devices/lab_pin.sym} 200 3300 0 1 {name=l40_B lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 520 3300 0 0 {name=RBB
model=ppolyf_u_1k_6p0
W=2u
L=160u
}
N 520 3330 520 3370 {lab=GND}
C {devices/lab_pin.sym} 520 3370 1 1 {name=l41_M lab=GND}
N 520 3270 520 3230 {lab=BGB}
C {devices/lab_pin.sym} 520 3230 1 0 {name=l41_P lab=BGB}
N 500 3300 460 3300 {lab=GND}
C {devices/lab_pin.sym} 460 3300 0 1 {name=l41_B lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 780 3300 0 0 {name=RPTAT
model=ppolyf_u_1k_6p0
W=2u
L=24u
}
N 780 3330 780 3370 {lab=BGC}
C {devices/lab_pin.sym} 780 3370 1 1 {name=l42_M lab=BGC}
N 780 3270 780 3230 {lab=BGB}
C {devices/lab_pin.sym} 780 3230 1 0 {name=l42_P lab=BGB}
N 760 3300 720 3300 {lab=GND}
C {devices/lab_pin.sym} 720 3300 0 1 {name=l42_B lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 1040 3300 0 0 {name=RREF
model=ppolyf_u_1k_6p0
W=2u
L=144u
}
N 1040 3330 1040 3370 {lab=GND}
C {devices/lab_pin.sym} 1040 3370 1 1 {name=l43_M lab=GND}
N 1040 3270 1040 3230 {lab=VREF}
C {devices/lab_pin.sym} 1040 3230 1 0 {name=l43_P lab=VREF}
N 1020 3300 980 3300 {lab=GND}
C {devices/lab_pin.sym} 980 3300 0 1 {name=l43_B lab=GND}

C {symbols/pfet_06v0.sym} 1300 3300 0 0 {name=MPSU
model=pfet_06v0
W=0.3u
L=50u
}
N 1320 3330 1320 3370 {lab=SU}
C {devices/lab_pin.sym} 1320 3370 1 1 {name=l44_D lab=SU}
N 1280 3300 1240 3300 {lab=GND}
C {devices/lab_pin.sym} 1240 3300 0 1 {name=l44_G lab=GND}
N 1320 3270 1320 3230 {lab=VDD}
C {devices/lab_pin.sym} 1320 3230 1 0 {name=l44_S lab=VDD}
N 1320 3300 1360 3300 {lab=VDD}
C {devices/lab_pin.sym} 1360 3300 0 0 {name=l44_B lab=VDD}

C {symbols/nfet_06v0.sym} 1560 3300 0 0 {name=MNSUD
model=nfet_06v0
W=5u
L=5u
}
N 1580 3270 1580 3230 {lab=SU}
C {devices/lab_pin.sym} 1580 3230 1 0 {name=l45_D lab=SU}
N 1540 3300 1500 3300 {lab=SU}
C {devices/lab_pin.sym} 1500 3300 0 1 {name=l45_G lab=SU}
N 1580 3330 1580 3370 {lab=BGA}
C {devices/lab_pin.sym} 1580 3370 1 1 {name=l45_S lab=BGA}
N 1580 3300 1620 3300 {lab=GND}
C {devices/lab_pin.sym} 1620 3300 0 0 {name=l45_B lab=GND}

C {symbols/nfet_06v0.sym} 1820 3300 0 0 {name=MNSU
model=nfet_06v0
W=10u
L=1u
}
N 1840 3270 1840 3230 {lab=SU}
C {devices/lab_pin.sym} 1840 3230 1 0 {name=l46_D lab=SU}
N 1800 3300 1760 3300 {lab=VREF}
C {devices/lab_pin.sym} 1760 3300 0 1 {name=l46_G lab=VREF}
N 1840 3330 1840 3370 {lab=GND}
C {devices/lab_pin.sym} 1840 3370 1 1 {name=l46_S lab=GND}
N 1840 3300 1880 3300 {lab=GND}
C {devices/lab_pin.sym} 1880 3300 0 0 {name=l46_B lab=GND}

C {symbols/pfet_06v0.sym} 0 3520 0 0 {name=MOBM
model=pfet_06v0
W=20u
L=40u
}
N 20 3550 20 3590 {lab=OBM}
C {devices/lab_pin.sym} 20 3590 1 1 {name=l47_D lab=OBM}
N -20 3520 -60 3520 {lab=BGA}
C {devices/lab_pin.sym} -60 3520 0 1 {name=l47_G lab=BGA}
N 20 3490 20 3450 {lab=OBS}
C {devices/lab_pin.sym} 20 3450 1 0 {name=l47_S lab=OBS}
N 20 3520 60 3520 {lab=VDD}
C {devices/lab_pin.sym} 60 3520 0 0 {name=l47_B lab=VDD}

C {symbols/pfet_06v0.sym} 260 3520 0 0 {name=MOBP
model=pfet_06v0
W=20u
L=40u
}
N 280 3550 280 3590 {lab=OB1}
C {devices/lab_pin.sym} 280 3590 1 1 {name=l48_D lab=OB1}
N 240 3520 200 3520 {lab=BGB}
C {devices/lab_pin.sym} 200 3520 0 1 {name=l48_G lab=BGB}
N 280 3490 280 3450 {lab=OBS}
C {devices/lab_pin.sym} 280 3450 1 0 {name=l48_S lab=OBS}
N 280 3520 320 3520 {lab=VDD}
C {devices/lab_pin.sym} 320 3520 0 0 {name=l48_B lab=VDD}

C {symbols/nfet_06v0.sym} 520 3520 0 0 {name=MOBNM
model=nfet_06v0
W=20u
L=10u
}
N 540 3490 540 3450 {lab=OBM}
C {devices/lab_pin.sym} 540 3450 1 0 {name=l49_D lab=OBM}
N 500 3520 460 3520 {lab=OBM}
C {devices/lab_pin.sym} 460 3520 0 1 {name=l49_G lab=OBM}
N 540 3550 540 3590 {lab=GND}
C {devices/lab_pin.sym} 540 3590 1 1 {name=l49_S lab=GND}
N 540 3520 580 3520 {lab=GND}
C {devices/lab_pin.sym} 580 3520 0 0 {name=l49_B lab=GND}

C {symbols/nfet_06v0.sym} 780 3520 0 0 {name=MOBNP
model=nfet_06v0
W=20u
L=10u
}
N 800 3490 800 3450 {lab=OB1}
C {devices/lab_pin.sym} 800 3450 1 0 {name=l50_D lab=OB1}
N 760 3520 720 3520 {lab=OBM}
C {devices/lab_pin.sym} 720 3520 0 1 {name=l50_G lab=OBM}
N 800 3550 800 3590 {lab=GND}
C {devices/lab_pin.sym} 800 3590 1 1 {name=l50_S lab=GND}
N 800 3520 840 3520 {lab=GND}
C {devices/lab_pin.sym} 840 3520 0 0 {name=l50_B lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 1040 3520 0 0 {name=ROBTAIL
model=ppolyf_u_1k_6p0
W=2u
L=740u
}
N 1040 3550 1040 3590 {lab=OBS}
C {devices/lab_pin.sym} 1040 3590 1 1 {name=l51_M lab=OBS}
N 1040 3490 1040 3450 {lab=VDD}
C {devices/lab_pin.sym} 1040 3450 1 0 {name=l51_P lab=VDD}
N 1020 3520 980 3520 {lab=GND}
C {devices/lab_pin.sym} 980 3520 0 1 {name=l51_B lab=GND}

C {symbols/nfet_06v0.sym} 1300 3520 0 0 {name=MOB2N
model=nfet_06v0
W=20u
L=1u
}
N 1320 3490 1320 3450 {lab=PGB}
C {devices/lab_pin.sym} 1320 3450 1 0 {name=l52_D lab=PGB}
N 1280 3520 1240 3520 {lab=OB1}
C {devices/lab_pin.sym} 1240 3520 0 1 {name=l52_G lab=OB1}
N 1320 3550 1320 3590 {lab=GND}
C {devices/lab_pin.sym} 1320 3590 1 1 {name=l52_S lab=GND}
N 1320 3520 1360 3520 {lab=GND}
C {devices/lab_pin.sym} 1360 3520 0 0 {name=l52_B lab=GND}

C {symbols/pfet_06v0.sym} 1560 3520 0 0 {name=MOB2P
model=pfet_06v0
W=10u
L=4u
}
N 1580 3550 1580 3590 {lab=PGB}
C {devices/lab_pin.sym} 1580 3590 1 1 {name=l53_D lab=PGB}
N 1540 3520 1500 3520 {lab=GBP}
C {devices/lab_pin.sym} 1500 3520 0 1 {name=l53_G lab=GBP}
N 1580 3490 1580 3450 {lab=VDD}
C {devices/lab_pin.sym} 1580 3450 1 0 {name=l53_S lab=VDD}
N 1580 3520 1620 3520 {lab=VDD}
C {devices/lab_pin.sym} 1620 3520 0 0 {name=l53_B lab=VDD}

C {symbols/cap_mim_analog.sym} 1820 3520 0 0 {name=COB
model=cap_mim_2f0_m3m4_noshield
W=70u
L=70u
}
N 1820 3490 1820 3450 {lab=OB1}
C {devices/lab_pin.sym} 1820 3450 1 0 {name=l54_G lab=OB1}
N 1820 3550 1820 3590 {lab=PGB}
C {devices/lab_pin.sym} 1820 3590 1 1 {name=l54_B lab=PGB}

T {== Timing current: I_timing = V_ref / R_int = 1 uA, R_int = compensated poly + p+ series pair, lengths trimmed by 0.974 (records 0004, 0007) ==} 0 3960 0 0 0.4 0.4 {}
C {symbols/ppolyf_u_1k_6p0.sym} 0 4180 0 0 {name=RPINT
model=ppolyf_u_1k_6p0
W=2u
L=1139.58u
}
N 0 4210 0 4250 {lab=RINTM}
C {devices/lab_pin.sym} 0 4250 1 1 {name=l55_M lab=RINTM}
N 0 4150 0 4110 {lab=RINT}
C {devices/lab_pin.sym} 0 4110 1 0 {name=l55_P lab=RINT}
N -20 4180 -60 4180 {lab=GND}
C {devices/lab_pin.sym} -60 4180 0 1 {name=l55_B lab=GND}

C {symbols/pplus_u.sym} 260 4180 0 0 {name=RNINT
model=pplus_u
W=2u
L=4295.34u
}
N 260 4210 260 4250 {lab=GND}
C {devices/lab_pin.sym} 260 4250 1 1 {name=l56_M lab=GND}
N 260 4150 260 4110 {lab=RINTM}
C {devices/lab_pin.sym} 260 4110 1 0 {name=l56_P lab=RINTM}
N 240 4180 200 4180 {lab=VDD}
C {devices/lab_pin.sym} 200 4180 0 1 {name=l56_B lab=VDD}

C {symbols/pfet_06v0.sym} 520 4180 0 0 {name=MTIU
model=pfet_06v0
W=0.5u
L=50u
}
N 540 4210 540 4250 {lab=TIG}
C {devices/lab_pin.sym} 540 4250 1 1 {name=l57_D lab=TIG}
N 500 4180 460 4180 {lab=GND}
C {devices/lab_pin.sym} 460 4180 0 1 {name=l57_G lab=GND}
N 540 4150 540 4110 {lab=VDD}
C {devices/lab_pin.sym} 540 4110 1 0 {name=l57_S lab=VDD}
N 540 4180 580 4180 {lab=VDD}
C {devices/lab_pin.sym} 580 4180 0 0 {name=l57_B lab=VDD}

C {symbols/pfet_06v0.sym} 780 4180 0 0 {name=MPI
model=pfet_06v0
W=2u
L=30u
}
N 800 4210 800 4250 {lab=RINT}
C {devices/lab_pin.sym} 800 4250 1 1 {name=l58_D lab=RINT}
N 760 4180 720 4180 {lab=TIG}
C {devices/lab_pin.sym} 720 4180 0 1 {name=l58_G lab=TIG}
N 800 4150 800 4110 {lab=VDD}
C {devices/lab_pin.sym} 800 4110 1 0 {name=l58_S lab=VDD}
N 800 4180 840 4180 {lab=VDD}
C {devices/lab_pin.sym} 840 4180 0 0 {name=l58_B lab=VDD}

C {symbols/pfet_06v0.sym} 1040 4180 0 0 {name=MTC
model=pfet_06v0
W=2u
L=30u
}
N 1060 4210 1060 4250 {lab=CSET}
C {devices/lab_pin.sym} 1060 4250 1 1 {name=l59_D lab=CSET}
N 1020 4180 980 4180 {lab=TIG}
C {devices/lab_pin.sym} 980 4180 0 1 {name=l59_G lab=TIG}
N 1060 4150 1060 4110 {lab=VDD}
C {devices/lab_pin.sym} 1060 4110 1 0 {name=l59_S lab=VDD}
N 1060 4180 1100 4180 {lab=VDD}
C {devices/lab_pin.sym} 1100 4180 0 0 {name=l59_B lab=VDD}

C {symbols/pfet_06v0.sym} 1300 4180 0 0 {name=MOIM
model=pfet_06v0
W=20u
L=40u
}
N 1320 4210 1320 4250 {lab=OIM}
C {devices/lab_pin.sym} 1320 4250 1 1 {name=l60_D lab=OIM}
N 1280 4180 1240 4180 {lab=VREF}
C {devices/lab_pin.sym} 1240 4180 0 1 {name=l60_G lab=VREF}
N 1320 4150 1320 4110 {lab=OIS}
C {devices/lab_pin.sym} 1320 4110 1 0 {name=l60_S lab=OIS}
N 1320 4180 1360 4180 {lab=VDD}
C {devices/lab_pin.sym} 1360 4180 0 0 {name=l60_B lab=VDD}

C {symbols/pfet_06v0.sym} 1560 4180 0 0 {name=MOIP
model=pfet_06v0
W=20u
L=40u
}
N 1580 4210 1580 4250 {lab=OI1}
C {devices/lab_pin.sym} 1580 4250 1 1 {name=l61_D lab=OI1}
N 1540 4180 1500 4180 {lab=RINT}
C {devices/lab_pin.sym} 1500 4180 0 1 {name=l61_G lab=RINT}
N 1580 4150 1580 4110 {lab=OIS}
C {devices/lab_pin.sym} 1580 4110 1 0 {name=l61_S lab=OIS}
N 1580 4180 1620 4180 {lab=VDD}
C {devices/lab_pin.sym} 1620 4180 0 0 {name=l61_B lab=VDD}

C {symbols/nfet_06v0.sym} 1820 4180 0 0 {name=MOINM
model=nfet_06v0
W=20u
L=10u
}
N 1840 4150 1840 4110 {lab=OIM}
C {devices/lab_pin.sym} 1840 4110 1 0 {name=l62_D lab=OIM}
N 1800 4180 1760 4180 {lab=OIM}
C {devices/lab_pin.sym} 1760 4180 0 1 {name=l62_G lab=OIM}
N 1840 4210 1840 4250 {lab=GND}
C {devices/lab_pin.sym} 1840 4250 1 1 {name=l62_S lab=GND}
N 1840 4180 1880 4180 {lab=GND}
C {devices/lab_pin.sym} 1880 4180 0 0 {name=l62_B lab=GND}

C {symbols/nfet_06v0.sym} 0 4400 0 0 {name=MOINP
model=nfet_06v0
W=20u
L=10u
}
N 20 4370 20 4330 {lab=OI1}
C {devices/lab_pin.sym} 20 4330 1 0 {name=l63_D lab=OI1}
N -20 4400 -60 4400 {lab=OIM}
C {devices/lab_pin.sym} -60 4400 0 1 {name=l63_G lab=OIM}
N 20 4430 20 4470 {lab=GND}
C {devices/lab_pin.sym} 20 4470 1 1 {name=l63_S lab=GND}
N 20 4400 60 4400 {lab=GND}
C {devices/lab_pin.sym} 60 4400 0 0 {name=l63_B lab=GND}

C {symbols/pfet_06v0.sym} 260 4400 0 0 {name=MOIT
model=pfet_06v0
W=3u
L=4u
}
N 280 4430 280 4470 {lab=OIS}
C {devices/lab_pin.sym} 280 4470 1 1 {name=l64_D lab=OIS}
N 240 4400 200 4400 {lab=GBP}
C {devices/lab_pin.sym} 200 4400 0 1 {name=l64_G lab=GBP}
N 280 4370 280 4330 {lab=VDD}
C {devices/lab_pin.sym} 280 4330 1 0 {name=l64_S lab=VDD}
N 280 4400 320 4400 {lab=VDD}
C {devices/lab_pin.sym} 320 4400 0 0 {name=l64_B lab=VDD}

C {symbols/nfet_06v0.sym} 520 4400 0 0 {name=MOI2N
model=nfet_06v0
W=20u
L=1u
}
N 540 4370 540 4330 {lab=TIG}
C {devices/lab_pin.sym} 540 4330 1 0 {name=l65_D lab=TIG}
N 500 4400 460 4400 {lab=OI1}
C {devices/lab_pin.sym} 460 4400 0 1 {name=l65_G lab=OI1}
N 540 4430 540 4470 {lab=GND}
C {devices/lab_pin.sym} 540 4470 1 1 {name=l65_S lab=GND}
N 540 4400 580 4400 {lab=GND}
C {devices/lab_pin.sym} 580 4400 0 0 {name=l65_B lab=GND}

C {symbols/pfet_06v0.sym} 780 4400 0 0 {name=MOI2P
model=pfet_06v0
W=10u
L=4u
}
N 800 4430 800 4470 {lab=TIG}
C {devices/lab_pin.sym} 800 4470 1 1 {name=l66_D lab=TIG}
N 760 4400 720 4400 {lab=GBP}
C {devices/lab_pin.sym} 720 4400 0 1 {name=l66_G lab=GBP}
N 800 4370 800 4330 {lab=VDD}
C {devices/lab_pin.sym} 800 4330 1 0 {name=l66_S lab=VDD}
N 800 4400 840 4400 {lab=VDD}
C {devices/lab_pin.sym} 840 4400 0 0 {name=l66_B lab=VDD}

C {symbols/cap_mim_analog.sym} 1040 4400 0 0 {name=COI
model=cap_mim_2f0_m3m4_noshield
W=70u
L=70u
}
N 1040 4370 1040 4330 {lab=OI1}
C {devices/lab_pin.sym} 1040 4330 1 0 {name=l67_G lab=OI1}
N 1040 4430 1040 4470 {lab=TIG}
C {devices/lab_pin.sym} 1040 4470 1 1 {name=l67_B lab=TIG}

T {== Stretcher: timer comparator, one-shot latch, open-drain FLAG (record 0004) ==} 0 4620 0 0 0.4 0.4 {}
C {symbols/nfet_06v0.sym} 0 4840 0 0 {name=MRST
model=nfet_06v0
W=10u
L=1u
}
N 20 4810 20 4770 {lab=CSET}
C {devices/lab_pin.sym} 20 4770 1 0 {name=l68_D lab=CSET}
N -20 4840 -60 4840 {lab=QB}
C {devices/lab_pin.sym} -60 4840 0 1 {name=l68_G lab=QB}
N 20 4870 20 4910 {lab=GND}
C {devices/lab_pin.sym} 20 4910 1 1 {name=l68_S lab=GND}
N 20 4840 60 4840 {lab=GND}
C {devices/lab_pin.sym} 60 4840 0 0 {name=l68_B lab=GND}

C {symbols/pfet_06v0.sym} 260 4840 0 0 {name=MOTM
model=pfet_06v0
W=20u
L=2u
}
N 280 4870 280 4910 {lab=OTM}
C {devices/lab_pin.sym} 280 4910 1 1 {name=l69_D lab=OTM}
N 240 4840 200 4840 {lab=VREF}
C {devices/lab_pin.sym} 200 4840 0 1 {name=l69_G lab=VREF}
N 280 4810 280 4770 {lab=OTS}
C {devices/lab_pin.sym} 280 4770 1 0 {name=l69_S lab=OTS}
N 280 4840 320 4840 {lab=VDD}
C {devices/lab_pin.sym} 320 4840 0 0 {name=l69_B lab=VDD}

C {symbols/pfet_06v0.sym} 520 4840 0 0 {name=MOTP
model=pfet_06v0
W=20u
L=2u
}
N 540 4870 540 4910 {lab=OT1}
C {devices/lab_pin.sym} 540 4910 1 1 {name=l70_D lab=OT1}
N 500 4840 460 4840 {lab=CSET}
C {devices/lab_pin.sym} 460 4840 0 1 {name=l70_G lab=CSET}
N 540 4810 540 4770 {lab=OTS}
C {devices/lab_pin.sym} 540 4770 1 0 {name=l70_S lab=OTS}
N 540 4840 580 4840 {lab=VDD}
C {devices/lab_pin.sym} 580 4840 0 0 {name=l70_B lab=VDD}

C {symbols/nfet_06v0.sym} 780 4840 0 0 {name=MOTNM
model=nfet_06v0
W=20u
L=1u
}
N 800 4810 800 4770 {lab=OTM}
C {devices/lab_pin.sym} 800 4770 1 0 {name=l71_D lab=OTM}
N 760 4840 720 4840 {lab=OTM}
C {devices/lab_pin.sym} 720 4840 0 1 {name=l71_G lab=OTM}
N 800 4870 800 4910 {lab=GND}
C {devices/lab_pin.sym} 800 4910 1 1 {name=l71_S lab=GND}
N 800 4840 840 4840 {lab=GND}
C {devices/lab_pin.sym} 840 4840 0 0 {name=l71_B lab=GND}

C {symbols/nfet_06v0.sym} 1040 4840 0 0 {name=MOTNP
model=nfet_06v0
W=20u
L=1u
}
N 1060 4810 1060 4770 {lab=OT1}
C {devices/lab_pin.sym} 1060 4770 1 0 {name=l72_D lab=OT1}
N 1020 4840 980 4840 {lab=OTM}
C {devices/lab_pin.sym} 980 4840 0 1 {name=l72_G lab=OTM}
N 1060 4870 1060 4910 {lab=GND}
C {devices/lab_pin.sym} 1060 4910 1 1 {name=l72_S lab=GND}
N 1060 4840 1100 4840 {lab=GND}
C {devices/lab_pin.sym} 1100 4840 0 0 {name=l72_B lab=GND}

C {symbols/pfet_06v0.sym} 1300 4840 0 0 {name=MOTT
model=pfet_06v0
W=96u
L=4u
}
N 1320 4870 1320 4910 {lab=OTS}
C {devices/lab_pin.sym} 1320 4910 1 1 {name=l73_D lab=OTS}
N 1280 4840 1240 4840 {lab=GBP}
C {devices/lab_pin.sym} 1240 4840 0 1 {name=l73_G lab=GBP}
N 1320 4810 1320 4770 {lab=VDD}
C {devices/lab_pin.sym} 1320 4770 1 0 {name=l73_S lab=VDD}
N 1320 4840 1360 4840 {lab=VDD}
C {devices/lab_pin.sym} 1360 4840 0 0 {name=l73_B lab=VDD}

C {symbols/nfet_06v0.sym} 1560 4840 0 0 {name=MOT2N
model=nfet_06v0
W=4u
L=1u
}
N 1580 4810 1580 4770 {lab=RCMP}
C {devices/lab_pin.sym} 1580 4770 1 0 {name=l74_D lab=RCMP}
N 1540 4840 1500 4840 {lab=OT1}
C {devices/lab_pin.sym} 1500 4840 0 1 {name=l74_G lab=OT1}
N 1580 4870 1580 4910 {lab=GND}
C {devices/lab_pin.sym} 1580 4910 1 1 {name=l74_S lab=GND}
N 1580 4840 1620 4840 {lab=GND}
C {devices/lab_pin.sym} 1620 4840 0 0 {name=l74_B lab=GND}

C {symbols/pfet_06v0.sym} 1820 4840 0 0 {name=MOT2P
model=pfet_06v0
W=40u
L=4u
}
N 1840 4870 1840 4910 {lab=RCMP}
C {devices/lab_pin.sym} 1840 4910 1 1 {name=l75_D lab=RCMP}
N 1800 4840 1760 4840 {lab=GBP}
C {devices/lab_pin.sym} 1760 4840 0 1 {name=l75_G lab=GBP}
N 1840 4810 1840 4770 {lab=VDD}
C {devices/lab_pin.sym} 1840 4770 1 0 {name=l75_S lab=VDD}
N 1840 4840 1880 4840 {lab=VDD}
C {devices/lab_pin.sym} 1880 4840 0 0 {name=l75_B lab=VDD}

C {symbols/pfet_06v0.sym} 0 5060 0 0 {name=MTPU
model=pfet_06v0
W=0.5u
L=50u
}
N 20 5090 20 5130 {lab=RCMP}
C {devices/lab_pin.sym} 20 5130 1 1 {name=l76_D lab=RCMP}
N -20 5060 -60 5060 {lab=VREF}
C {devices/lab_pin.sym} -60 5060 0 1 {name=l76_G lab=VREF}
N 20 5030 20 4990 {lab=VDD}
C {devices/lab_pin.sym} 20 4990 1 0 {name=l76_S lab=VDD}
N 20 5060 60 5060 {lab=VDD}
C {devices/lab_pin.sym} 60 5060 0 0 {name=l76_B lab=VDD}

C {symbols/nfet_06v0.sym} 260 5060 0 0 {name=MNQ1
model=nfet_06v0
W=3u
L=1u
}
N 280 5030 280 4990 {lab=Q}
C {devices/lab_pin.sym} 280 4990 1 0 {name=l77_D lab=Q}
N 240 5060 200 5060 {lab=RCMP}
C {devices/lab_pin.sym} 200 5060 0 1 {name=l77_G lab=RCMP}
N 280 5090 280 5130 {lab=GND}
C {devices/lab_pin.sym} 280 5130 1 1 {name=l77_S lab=GND}
N 280 5060 320 5060 {lab=GND}
C {devices/lab_pin.sym} 320 5060 0 0 {name=l77_B lab=GND}

C {symbols/nfet_06v0.sym} 520 5060 0 0 {name=MNQ2
model=nfet_06v0
W=3u
L=1u
}
N 540 5030 540 4990 {lab=Q}
C {devices/lab_pin.sym} 540 4990 1 0 {name=l78_D lab=Q}
N 500 5060 460 5060 {lab=QB}
C {devices/lab_pin.sym} 460 5060 0 1 {name=l78_G lab=QB}
N 540 5090 540 5130 {lab=GND}
C {devices/lab_pin.sym} 540 5130 1 1 {name=l78_S lab=GND}
N 540 5060 580 5060 {lab=GND}
C {devices/lab_pin.sym} 580 5060 0 0 {name=l78_B lab=GND}

C {symbols/pfet_06v0.sym} 780 5060 0 0 {name=MPQ1
model=pfet_06v0
W=6u
L=1u
}
N 800 5090 800 5130 {lab=NQM}
C {devices/lab_pin.sym} 800 5130 1 1 {name=l79_D lab=NQM}
N 760 5060 720 5060 {lab=RCMP}
C {devices/lab_pin.sym} 720 5060 0 1 {name=l79_G lab=RCMP}
N 800 5030 800 4990 {lab=VDD}
C {devices/lab_pin.sym} 800 4990 1 0 {name=l79_S lab=VDD}
N 800 5060 840 5060 {lab=VDD}
C {devices/lab_pin.sym} 840 5060 0 0 {name=l79_B lab=VDD}

C {symbols/pfet_06v0.sym} 1040 5060 0 0 {name=MPQ2
model=pfet_06v0
W=6u
L=1u
}
N 1060 5090 1060 5130 {lab=Q}
C {devices/lab_pin.sym} 1060 5130 1 1 {name=l80_D lab=Q}
N 1020 5060 980 5060 {lab=QB}
C {devices/lab_pin.sym} 980 5060 0 1 {name=l80_G lab=QB}
N 1060 5030 1060 4990 {lab=NQM}
C {devices/lab_pin.sym} 1060 4990 1 0 {name=l80_S lab=NQM}
N 1060 5060 1100 5060 {lab=VDD}
C {devices/lab_pin.sym} 1100 5060 0 0 {name=l80_B lab=VDD}

C {symbols/nfet_06v0.sym} 1300 5060 0 0 {name=MNBQ1
model=nfet_06v0
W=3u
L=1u
}
N 1320 5030 1320 4990 {lab=QB}
C {devices/lab_pin.sym} 1320 4990 1 0 {name=l81_D lab=QB}
N 1280 5060 1240 5060 {lab=TRIG}
C {devices/lab_pin.sym} 1240 5060 0 1 {name=l81_G lab=TRIG}
N 1320 5090 1320 5130 {lab=GND}
C {devices/lab_pin.sym} 1320 5130 1 1 {name=l81_S lab=GND}
N 1320 5060 1360 5060 {lab=GND}
C {devices/lab_pin.sym} 1360 5060 0 0 {name=l81_B lab=GND}

C {symbols/nfet_06v0.sym} 1560 5060 0 0 {name=MNBQ2
model=nfet_06v0
W=3u
L=1u
}
N 1580 5030 1580 4990 {lab=QB}
C {devices/lab_pin.sym} 1580 4990 1 0 {name=l82_D lab=QB}
N 1540 5060 1500 5060 {lab=Q}
C {devices/lab_pin.sym} 1500 5060 0 1 {name=l82_G lab=Q}
N 1580 5090 1580 5130 {lab=GND}
C {devices/lab_pin.sym} 1580 5130 1 1 {name=l82_S lab=GND}
N 1580 5060 1620 5060 {lab=GND}
C {devices/lab_pin.sym} 1620 5060 0 0 {name=l82_B lab=GND}

C {symbols/pfet_06v0.sym} 1820 5060 0 0 {name=MPBQ1
model=pfet_06v0
W=6u
L=1u
}
N 1840 5090 1840 5130 {lab=NQBM}
C {devices/lab_pin.sym} 1840 5130 1 1 {name=l83_D lab=NQBM}
N 1800 5060 1760 5060 {lab=TRIG}
C {devices/lab_pin.sym} 1760 5060 0 1 {name=l83_G lab=TRIG}
N 1840 5030 1840 4990 {lab=VDD}
C {devices/lab_pin.sym} 1840 4990 1 0 {name=l83_S lab=VDD}
N 1840 5060 1880 5060 {lab=VDD}
C {devices/lab_pin.sym} 1880 5060 0 0 {name=l83_B lab=VDD}

C {symbols/pfet_06v0.sym} 0 5280 0 0 {name=MPBQ2
model=pfet_06v0
W=6u
L=1u
}
N 20 5310 20 5350 {lab=QB}
C {devices/lab_pin.sym} 20 5350 1 1 {name=l84_D lab=QB}
N -20 5280 -60 5280 {lab=Q}
C {devices/lab_pin.sym} -60 5280 0 1 {name=l84_G lab=Q}
N 20 5250 20 5210 {lab=NQBM}
C {devices/lab_pin.sym} 20 5210 1 0 {name=l84_S lab=NQBM}
N 20 5280 60 5280 {lab=VDD}
C {devices/lab_pin.sym} 60 5280 0 0 {name=l84_B lab=VDD}

C {symbols/nfet_06v0.sym} 260 5280 0 0 {name=MFLAG
model=nfet_06v0
W=20u
L=1u
m=2
}
N 280 5250 280 5210 {lab=FLAG}
C {devices/lab_pin.sym} 280 5210 1 0 {name=l85_D lab=FLAG}
N 240 5280 200 5280 {lab=Q}
C {devices/lab_pin.sym} 200 5280 0 1 {name=l85_G lab=Q}
N 280 5310 280 5350 {lab=GND}
C {devices/lab_pin.sym} 280 5350 1 1 {name=l85_S lab=GND}
N 280 5280 320 5280 {lab=GND}
C {devices/lab_pin.sym} 320 5280 0 0 {name=l85_B lab=GND}

C {symbols/ppolyf_u_1k_6p0.sym} 520 5280 0 0 {name=RQPD
W=1u
L=500u
model=ppolyf_u_1k_6p0
}
N 520 5250 520 5210 {lab=Q}
C {devices/lab_pin.sym} 520 5210 1 0 {name=l86_P lab=Q}
N 520 5310 520 5350 {lab=GND}
C {devices/lab_pin.sym} 520 5350 1 1 {name=l86_M lab=GND}
N 500 5280 460 5280 {lab=GND}
C {devices/lab_pin.sym} 460 5280 0 1 {name=l86_B lab=GND}

C {symbols/pfet_06v0.sym} 780 5280 0 0 {name=MPQH
model=pfet_06v0
W=0.3u
L=50u
}
N 800 5310 800 5350 {lab=QHOLD}
C {devices/lab_pin.sym} 800 5350 1 1 {name=l92_D lab=QHOLD}
N 760 5280 720 5280 {lab=GND}
C {devices/lab_pin.sym} 720 5280 0 1 {name=l92_G lab=GND}
N 800 5250 800 5210 {lab=VDD}
C {devices/lab_pin.sym} 800 5210 1 0 {name=l92_S lab=VDD}
N 800 5280 840 5280 {lab=VDD}
C {devices/lab_pin.sym} 840 5280 0 0 {name=l92_B lab=VDD}

C {symbols/nfet_06v0.sym} 1040 5280 0 0 {name=MNQH
model=nfet_06v0
W=10u
L=1u
}
N 1060 5250 1060 5210 {lab=QHOLD}
C {devices/lab_pin.sym} 1060 5210 1 0 {name=l93_D lab=QHOLD}
N 1020 5280 980 5280 {lab=VREF}
C {devices/lab_pin.sym} 980 5280 0 1 {name=l93_G lab=VREF}
N 1060 5310 1060 5350 {lab=GND}
C {devices/lab_pin.sym} 1060 5350 1 1 {name=l93_S lab=GND}
N 1060 5280 1100 5280 {lab=GND}
C {devices/lab_pin.sym} 1100 5280 0 0 {name=l93_B lab=GND}

C {symbols/nfet_06v0.sym} 1300 5280 0 0 {name=MQCL
model=nfet_06v0
W=5u
L=1u
}
N 1320 5250 1320 5210 {lab=Q}
C {devices/lab_pin.sym} 1320 5210 1 0 {name=l94_D lab=Q}
N 1280 5280 1240 5280 {lab=QHOLD}
C {devices/lab_pin.sym} 1240 5280 0 1 {name=l94_G lab=QHOLD}
N 1320 5310 1320 5350 {lab=GND}
C {devices/lab_pin.sym} 1320 5350 1 1 {name=l94_S lab=GND}
N 1320 5280 1360 5280 {lab=GND}
C {devices/lab_pin.sym} 1360 5280 0 0 {name=l94_B lab=GND}

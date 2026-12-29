# Trip-current units in archived reports

Read `irise` and `ifall` in `grid.report.json` and `irise` in
`control.report.json` as **amperes**. Each DC `WHEN` measurement returns the
value of the swept current source `Iph` at the crossing. The original request
supplied the incorrect label `"unit": "V"`. The earlier control report from
`20261225-105021-ae8cb1a` has the same label on `irise`.

The archived JSON preserves the simulator output. The Markdown record already
uses amperes for both currents. The corrected grid and control requests emit
`"unit": "A"` for trip currents. Replaying the ideal control gives 10 and 15 µA
at the low setting and 1 and 1.5 mA at the high setting.

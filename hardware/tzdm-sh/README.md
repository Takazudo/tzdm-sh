# tzdm-sh

Sample and hold with slew for Eurorack 3U. J1 is TRIG, SW1 SAMPLE, J2 IN, RV1 SLEW, J3 OUT. Digital work on physical hold.

| Path | Content |
| --- | --- |
| `cad/layout.py` | Positions, tracks and panel holes: the only maintained geometry |
| `cad/panel.py` | Names on the panel and the signal path of its lines. Positions come from `layout.py`, the look from `hardware/shared/panel/` |
| `cad/build.py` | Writes the board, the panel, `drawings/`, `fab/` and `assembly/` |
| `cad/tzdm-sh.kicad_sch`, `.kicad_pro` | Come from `hardware/shared/gen/` |
| `cad/width_study.py` | Why the module is 3HP wide |
| `cad/route/` | The autorouter session that the routing started from |
| `test/` | Copper, guard ring and fit checks |

```sh
/usr/bin/python3 hardware/tzdm-sh/cad/build.py                 # rebuild everything, needs KiCad 10.0.9
/usr/bin/python3 hardware/tzdm-sh/cad/build.py --renders DIR   # pictures of the 3D board
python3 hardware/tzdm-sh/test/fit.py --report                  # every fit value with its allowance
```

Gerbers, parts list and placement file in `cad/fab/` are for review only. They are not an order package.

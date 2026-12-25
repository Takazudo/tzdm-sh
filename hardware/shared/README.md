# Shared hardware

| Path | Purpose |
| --- | --- |
| `gen/spec.py` | Parts, sheets and nets: the only circuit source |
| `gen/generate.py` | Writes the sheets `power`, `supply-5v`, `control` and `signal`, and the schematic of the module (`--check` compares) |
| `gen/library.py` | Symbols, footprints and package models (`--check` compares with the receipt; `--osc PATH` rebuilds from a checkout of tzdm-osc) |
| `gen/verify.py` | ERC and circuit rules (`--mutate` proves that faults are rejected) |
| `gen/board_tools.py` | Board building: part placement on both sides, tracks, vias, ground pour, silk, panel holes, stable save, DRC |
| `panel/` | Panel generator, an unchanged copy from [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/panels). `python3 hardware/shared/panel/sync.py --check` compares it. Change it in central, not here |
| `gen/exports.py` | Review Gerbers, parts list, placement file, assembly drawing, layer SVG, render |
| `gen/model_geometry.py` | Jack, slider, button, header, socket and cable shapes from their drawings, part envelopes, clearance and conflict helpers, assembly GLB, CAD receipts |
| `sim/run.py` | Calculated limits and ngspice runs of the signal path and the control path; writes `sim/results.json` |
| `test/test_tools.py` | End-to-end trial of the tools on throwaway boards; also the shortest usage example |

Run with KiCad 10.0.9, `/usr/bin/python3` (for `pcbnew`), numpy 2.5.3 and trimesh 5.2.6. The simulation needs ngspice 42.

## Sheets that another module can take

`control.kicad_sch` holds the trigger input and the SAMPLE button with their pulses. It needs VCC, +5 V and GND, and gives
one signal, `SAMPLE`. In `spec.py` it is `_control()`. A module that needs only one of them takes these parts:

- Trigger input: J1, R8 to R13, D4, U4, C17 and C18. `TRIG_G` is high while the voltage at the jack is high.
- Button: SW1, R14, R15 and C19. `BTN` rises 0.1 ms after the press and falls about 10 ms after the last contact.

The button's footprint is `SW_CK_PTS645_SMTR92`; its body and stem are `button_features()` in `model_geometry.py`.
`supply-5v.kicad_sch` is the sheet of tzdm-noise without a change.

## Frame and sides

Front view, millimetres, X right, Y down. Board files are shifted by `board_tools.ORIGIN` (100, 100). Jacks, slider and
button are on the front, every other part is on the rear. A jack at rotation 0 has its origin on the barrel axis, the
sleeve pad above it and the tip pad below. The origin of the slider is the middle of its travel, that of the button its stem axis. A rear
part mirrors its local Y before it turns, as KiCad stores it: `model_geometry.xform()`.

`model_geometry.placed_features()` gives every body, terminal and cable envelope in board coordinates, with Z as the
height above the front face. `conflicts()` lists the ones that come too close.

## Simulation

`sim/run.py --check` runs offline and fails when the circuit has changed after the recorded run. The full run downloads
the TI models of the OPAx197 and the LM13700 and checks their hashes. TI does not allow them to be redistributed, so never commit them. The
diodes are data-sheet fits copied from tzdm-osc. No model of the CD74HC221 is used: the script applies its data-sheet
thresholds and pulse width to the simulated inputs.

## Holds

The jack holes come from the maker's drawing; no real jack has been tried in them. The footprint is a copy of the
central one: change it in [tzdm-central](https://github.com/Takazudo/tzdm-central/tree/main/catalog), not here. Nut, washer, terminal and cable bend sizes and the travel of the button are trial values.

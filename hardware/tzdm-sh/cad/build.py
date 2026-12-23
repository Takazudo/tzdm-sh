#!/usr/bin/env python3
"""Write every generated board and panel file from layout.py (KiCad's python + trimesh).

    /usr/bin/python3 hardware/tzdm-sh/cad/build.py [--renders DIR]

--renders also writes KiCad pictures to DIR. They are for looking at and are not committed.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
CAD = Path(__file__).resolve().parent
sys.path[:0] = [str(CAD), str(CAD.parents[1] / 'shared/gen'), str(CAD.parents[1] / 'shared/panel')]
import pcbnew  # noqa: E402

import board_tools as T  # noqa: E402
import exports as X  # noqa: E402
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import panel_art as A  # noqa: E402
from panel import PANEL as FACE  # noqa: E402

PCB, PANEL = CAD / f'{L.VARIANT}.kicad_pcb', CAD / f'{L.VARIANT}-panel.kicad_pcb'
LAYERS = {L.F: pcbnew.F_Cu, L.B: pcbnew.B_Cu}


def draw_board():
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION)
    T.place_parts(board, L.VARIANT, L.positions())
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    T.gnd_pour(board, x0 + L.POUR_INSET, y0 + L.POUR_INSET, x1 - L.POUR_INSET, y1 - L.POUR_INSET)
    plane = T.pour(board, L.HELD, *L.HELD_PLANE, (pcbnew.F_Cu,), priority=1)
    plane.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    for points in L.GUARD_RING:  # graphics, because its ends lead nowhere on purpose; the solder mask is open over it
        for a, b in zip(points, points[1:]):
            T.line(board, pcbnew.B_Cu, a, b, L.GUARD_W, L.HELD)
            T.line(board, pcbnew.B_Mask, a, b, L.GUARD_W)
    silk(board)
    return board


def silk(board):
    """Rear marks. Test points are existing pads: the label stands beside the pad with that net."""
    for ref, (x, y, angle) in {'J1': (3.3, 12.2, 0), 'SW1': (1.05, 31.5, 90), 'J2': (3.2, 39.5, 0), 'RV1': (13.6, 66.9, 90), 'J3': (11.3, 107.6, 0)}.items():
        T.text(board, f'{ref} {T.spec.FRONT_NAMES[ref]}', x, y, angle=angle)
    T.text(board, f'{L.VARIANT} {L.REVISION}', L.CX, 113.0, size=1.2, thickness=0.18)
    T.text(board, 'C9 C10 U3 AREA:', L.CX, 115.3)
    T.text(board, 'LEAVE NO FLUX', L.CX, 116.9)
    T.text(board, 'UP', 10.0, 12.6, size=1.2, thickness=0.18)
    for wing in (-0.7, 0.7):
        T.line(board, pcbnew.B_SilkS, (10.0, 10.2), (10.0 + wing, 11.2))
    T.text(board, '+5V', 11.6, 51.4, angle=270)
    T.text(board, 'VCC', 11.35, 58.75)
    T.line(board, pcbnew.B_SilkS, (10.65, 59.5), (10.65, 59.95))
    T.text(board, 'VEE', 10.35, 86.85)
    T.text(board, 'GND', 13.0, 82.1)
    T.text(board, 'PULSE', 12.0, 73.9, angle=270)
    T.line(board, pcbnew.B_SilkS, (11.45, 71.15), (12.45, 71.15))  # keeps RED apart from PULSE
    T.text(board, '1', L.HEADER_X - 3.0, L.HEADER_Y + 5.08)
    T.text(board, '+12 V', 10.45, 55.3, angle=270)
    T.text(board, '-12 V RED', 11.95, 66.4, angle=270)
    T.text(board, 'STRIPE', 10.45, 66.4, angle=270)


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for ref, (x, y, _) in (L.JACKS | L.BUTTON | L.POT).items():
        T.npth(panel, f'B{ref}', x, y, L.BORES[ref[:-1]], ref)
    for ref, (x, y) in L.FIX.items():
        A.slot_on(panel, ref, x, y, L.FIX_L, L.FIX_D)
    A.print_on(panel, FACE)
    return panel


# The mask opening over the guard ring clips the outline marks of the parts that stand on the ring.
OPEN_MASK = """(rule "outline marks over the open guard ring"
  (condition "A.Reference == 'C9' || A.Reference == 'C10' || A.Reference == 'U3'") (constraint silk_clearance) (severity ignore))
"""


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS + OPEN_MASK)


def build() -> None:
    write(draw_board())
    T.panel_project(PANEL.with_suffix('.kicad_pro'))
    T.save(draw_panel(), PANEL, None)


def export() -> None:
    drawings, fab = CAD / 'drawings', CAD / 'fab'
    drawings.mkdir(exist_ok=True)
    fab.mkdir(exist_ok=True)
    X.gerbers(PCB, fab / 'gerber')
    X.gerbers(PANEL, fab / 'panel-gerber')
    X.bom(PCB, fab / f'{L.VARIANT}-bom.csv')
    X.placement(PCB, fab / f'{L.VARIANT}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.VARIANT}-assembly.svg', L.VARIANT)
    X.layer_svg(PCB, drawings / 'board-front-copper.svg', 'F.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-rear-copper.svg', 'B.Cu,Edge.Cuts', mirror=True)
    (drawings / 'panel-front.svg').write_text(A.svg(FACE))
    G.write_glb(PCB, A.meshes(FACE, L.BOARD_T + G.P['body_depth']), CAD / f'assembly/{L.VARIANT}-assembly.glb', X.parts(PCB), L.BOARD_T, L.PANEL_T,
                nuts=A.nut_colours(FACE))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--renders', type=Path)
    a = ap.parse_args()
    build()
    export()
    if a.renders:
        a.renders.mkdir(parents=True, exist_ok=True)
        for pcb, name in ((PCB, 'board'), (PANEL, 'panel')):
            for side, view in (('top', 'front'), ('bottom', 'rear')):
                X.render(pcb, a.renders / f'{name}-{view}.png', side, 600, 1800)


if __name__ == '__main__':
    main()

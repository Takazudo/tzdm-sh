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
# The inner ground plane reaches every ground pad with two spokes or more; the outer pours only help it.
ONE_SPOKE = '(rule "one spoke is enough beside the ground plane" (condition "(A.Type == \'Zone\' && A.Layer != \'In2.Cu\') || (B.Type == \'Zone\' && B.Layer != \'In2.Cu\')") (constraint min_resolved_spokes 1))\n'
LAYERS = {L.F: pcbnew.F_Cu, L.IN1: pcbnew.In1_Cu, L.IN2: pcbnew.In2_Cu, L.B: pcbnew.B_Cu}


def draw_board():
    board = T.new_board(L.BOARD_T, L.VARIANT, L.REVISION, len(L.LAYERS))
    T.place_parts(board, L.VARIANT, L.positions())
    (x0, x1), (y0, y1) = L.BOARD_X, L.BOARD_Y
    T.outline(board, x0, y0, x1, y1)
    tracks, vias = L.copper()
    for net, layer, width, points in tracks:
        T.track(board, net, points, LAYERS[layer], width)
    for net, x, y in vias:
        T.via(board, net, x, y)
    T.gnd_pour(board, x0 + L.POUR_INSET, y0 + L.POUR_INSET, x1 - L.POUR_INSET, y1 - L.POUR_INSET, LAYERS.values())
    plane = T.pour(board, L.HELD, *L.HELD_PLANE, (pcbnew.In2_Cu,), priority=1)
    plane.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    for points in L.GUARD_RING:  # graphics, because its ends lead nowhere on purpose; the solder mask is open over it
        for a, b in zip(points, points[1:]):
            T.line(board, pcbnew.B_Cu, a, b, L.GUARD_W, L.HELD)
            T.line(board, pcbnew.B_Mask, a, b, L.GUARD_W)
    silk(board)
    return board


# Names of the panel parts, marks of the power cable and warnings: (text, x, y, angle)
LABELS = [
    ('+12 V', 12.0, 54.2, 90),
    ('-12 V RED', 12.0, 61.4, 90),
    ('STRIPE', 13.65, 61.9, 90),
    ('SLEW', 13.65, 54.4, 90),
    ('TRIG', 7.5, 17.2, 90),
    ('SAMPLE', 2.8, 27.45, 90),
    ('IN', 5.7, 40.9, 90),
    ('OUT', 7.4, 111.45, 90),
    ('UP', 9.85, 10.45, 0),
    ('NO FLUX AT', 11.5, 113.1, 90),
    ('C9 C10 U3', 13.0, 113.1, 90),
    ('tzdm-sh r1', 9.5, 113.3, 90),
]
# Test points are existing pads. A short line leads from the name to its pad: (x, y, angle, line start, line end)
TEST_POINTS = {
    'VCC': (1.2, 108.88, 90, (1.54, 110.71), (1.54, 111.04)),
    'VEE': (10.7, 103.6, 90, (11.55, 103.01), (11.92, 103.01)),
    '+5V': (12.48, 31.9, 0, (10.55, 32.15), (10.23, 32.15)),
    'GND': (10.68, 15.6, 0, (12.19, 16.45), (12.19, 16.79)),
    'PULSE': (5.6, 44.52, 90, (6.46, 42.38), (8.19, 42.38)),
}
ARROW = (12.15, 10.45)               # points to the panel top


def silk(board):
    """Rear marks."""
    for text, x, y, angle in LABELS:
        T.text(board, text, x, y, angle=angle)
    for name, (x, y, angle, start, end) in TEST_POINTS.items():
        T.text(board, name, x, y, angle=angle)
        T.line(board, pcbnew.B_SilkS, start, end)
    x, y = ARROW
    T.line(board, pcbnew.B_SilkS, (x, y - 0.7), (x, y + 0.7))
    for wing in (-0.6, 0.6):
        T.line(board, pcbnew.B_SilkS, (x, y - 0.7), (x + wing, y))


def draw_panel():
    if faults := A.check(FACE):
        raise SystemExit('FAIL panel print: ' + '; '.join(faults))
    panel = T.new_board(L.PANEL_T, f'{L.VARIANT} panel', L.REVISION)
    T.outline(panel, 0, 0, L.PANEL_W, L.PANEL_H)
    for part in FACE.parts:
        if part.window:
            A.window_on(panel, part)
        else:
            T.npth(panel, f'B{part.ref}', part.x, part.y, L.BORES[part.ref[:-1]], part.ref)
    A.screws_on(panel, FACE)
    A.print_on(panel, FACE)
    return panel


# The mask opening over the guard ring clips the outline marks of the parts that stand on the ring.
OPEN_MASK = """(rule "outline marks over the open guard ring"
  (condition "A.Reference == 'C9' || A.Reference == 'C10' || A.Reference == 'U3'") (constraint silk_clearance) (severity ignore))
"""


def write(board, path: Path = PCB) -> None:
    T.save(board, path, T.INTERLOCKED_JACKS + ONE_SPOKE + OPEN_MASK)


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
    X.check_placement(PCB, fab / f'{L.VARIANT}-bom.csv', fab / f'{L.VARIANT}-placement.csv')
    X.assembly_drawing(PCB, drawings / f'{L.VARIANT}-assembly.svg', L.VARIANT)
    X.layer_svg(PCB, drawings / 'board-front-copper.svg', 'F.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-in1-copper.svg', 'In1.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-in2-copper.svg', 'In2.Cu,Edge.Cuts')
    X.layer_svg(PCB, drawings / 'board-rear-copper.svg', 'B.Cu,Edge.Cuts', mirror=True)
    (drawings / 'panel-front.svg').write_text(A.svg(FACE))
    G.write_glb(PCB, A.meshes(FACE, L.BOARD_T + G.FRONT_Z), CAD / f'assembly/{L.VARIANT}-assembly.glb', X.parts(PCB), L.BOARD_T, L.PANEL_T,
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

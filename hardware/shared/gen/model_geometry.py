#!/usr/bin/env python3
"""Part geometry: placed features for fit checks, the KiCad jack model and the assembly GLB.

    python3 model_geometry.py --receipt [--check]   # circuit/cad-receipts/geom-*.receipt.json

Features live in the footprint frame (x right, y down; h = height above the face the part sits on, h < 0 goes
through the board). placed_features() moves them to board coordinates, where z is the height above the board's
front face: rear parts sit at z < -board thickness. Fidelity labels:
  derived   parametric from a dimension on the manufacturer drawing
  envelope  a labelled bounding volume (surface-mount parts: courtyard x maximum height) or project trial size
  family    a KiCad library package model, for display only
Nothing here is vendor CAD or fit proof. Importable with plain python3; write_glb() needs KiCad's python + trimesh.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = ROOT / 'hardware/shared/lib/packages'
RECEIPTS = ROOT / 'circuit/cad-receipts'
DRAWING = {'source_id': 'src-wqp518ma-drawing', 'document': 'Qingpu drawing WQP-WQP518MA VER 1 (LCSC mirror)',
           'sha256': '579fcc1a49665b088530ecf4569badcfba5dd953afc1cc4f673ae54ff53f4eef',
           'locator': 'PDF index 0, PAGE 1 OF 1: front view, side view, PCB LAYOUT (TOP VIEW); title block TOLERANCE +/-0.15'}

# name: (mm, status, locator). 'trial' values have no supplier source.
PARAMS = {
    'body_w': (9.0, 'dimensioned', 'front view, 9'),
    'axis_to_tip_side': (6.0, 'dimensioned', 'front view, 6 from the axis to the body edge on the tip side'),
    'axis_to_sleeve_side': (4.5, 'dimensioned', 'front view, 4.5 from the axis to the body edge on the sleeve side'),
    'body_depth': (9.0, 'dimensioned', 'side view, body 9'),
    'collar_h': (1.0, 'dimensioned', 'side view, 1.00 collar'),
    'bushing_h': (5.5, 'dimensioned', 'side view, 5.5 bushing including the collar'),
    'thread_d': (6.0, 'dimensioned', 'side view, thread dia 6'),
    'terminal_len': (3.5, 'dimensioned', 'side view, 3.5 terminals behind the body'),
    'sleeve_tab_w': (0.8, 'dimensioned', 'front view, sleeve tab 0.8 wide'),
    'sleeve_tab_out': (1.5, 'dimensioned', 'front view, sleeve tab 1.5 beyond the body'),
    'tolerance': (0.15, 'dimensioned', 'title block TOLERANCE +/-0.15'),
    'washer_h': (0.3, 'trial', 'UNSOURCED, project trial'),
    'nut_h': (1.8, 'trial', 'UNSOURCED, project trial'),
    'nut_d': (8.0, 'trial', 'UNSOURCED, project trial'),
}
P = {k: v[0] for k, v in PARAMS.items()}
HEADER_PARAMS = {
    'length': (20.3, 'dimensioned', 'XUNPU B + 7.6 = 20.30 +/-0.3'),
    'width': (8.9, 'dimensioned', 'XUNPU top view, 8.90 +/-0.15'),
    'body_h': (8.9, 'dimensioned', 'XUNPU front view, 8.90 +/-0.15'),
    'cavity': (6.5, 'dimensioned', 'XUNPU front view, 6.50 from the rim to the floor'),
    'tail': (3.2, 'dimensioned', 'XUNPU front view, 3.20 +/-0.25'),
    'contact': (0.64, 'dimensioned', 'XUNPU 0.64 SQ'),
    'socket_length': (17.38, 'dimensioned', 'Wurth Open view L +/-0.15'),
    'socket_width': (6.0, 'dimensioned', 'Wurth bottom view 6.0 body width'),
    'socket_h': (15.7, 'scaled', 'Wurth Close view: body 6.9 plus strain relief 8.8 from the line work; hold +/-0.9'),
    'bend': (10.0, 'trial', 'UNSOURCED, project trial cable bend above the strain relief (12 worst)'),
}
HP = {k: v[0] for k, v in HEADER_PARAMS.items()}
HEADER_DOCS = {
    'src-idc2-54-01-05pzs-drawing': '6f20837d258eca403f1293ee810dce4edfd65b1278723b3ccd79851bca26cc60',
    'src-61201023021-ds': '261f22de9c40c0fbcee220d51adb132114c6bc2d45d9c75bbb358244b5105cde'}
POT_PARAMS = {
    'body_w': (9.8, 'dimensioned', 'terminal view, 9.8 body width'),
    'axis_to_top': (5.5, 'dimensioned', 'terminal view, 5.5 shaft axis to body top'),
    'axis_to_bottom': (5.5, 'scaled', 'terminal view line work, 5.5 below the axis'),
    'housing_depth': (6.8, 'dimensioned', 'side view, 6.8 from the seating face to the housing front'),
    'rivet_h': (0.8, 'dimensioned', 'side view, 0.8 rivets ahead of the housing front'),
    'block_w': (9.0, 'scaled', 'terminal view line work, width of the terminal block'),
    'block_out': (6.4, 'scaled', 'terminal view line work, shaft axis to the outer face of the terminal block'),
    'block_from': (2.5, 'scaled', 'side view line work, height of the terminal block above the seating face'),
    'block_to': (6.3, 'scaled', 'side view line work, upper end of the terminal block'),
    'collar_d': (7.0, 'dimensioned', 'top view, dia 7.0'),
    'collar_h': (8.2, 'dimensioned', 'side view, 8.2 from the seating face to the front of the collar'),
    'shaft_d': (6.0, 'dimensioned', 'side view, dia 6.0 +0/-0.1; the knurled shaft is the knob'),
    'shaft_l': (25.0, 'dimensioned', 'side view, L = 25 +/-0.5 from the seating face'),
    'terminal_len': (3.5, 'dimensioned', 'side view, 3.5 behind the seating face; the mounting tabs reach 3.8'),
}
RP = {k: v[0] for k, v in POT_PARAMS.items()}
POT_DOCS = {'src-rv09af-40-25k-a1m-ds': '6324b7db30a8e96f6e3cc216f1d6f574b4736b7c8446d044fa734376a92046a4'}
BUTTON_PARAMS = {
    'body': (6.2, 'dimensioned', '13.0 mm height drawing, 6.2 x 6.2'),
    'body_h': (3.45, 'dimensioned', '13.0 mm height drawing, 3.45'),
    'rivet_h': (0.3, 'dimensioned', '13.0 mm height drawing, (0.3) above the body'),
    'height': (13.0, 'dimensioned', '13.0 mm height drawing, 13 +/-0.1 from the board'),
    'stem_d': (3.5, 'dimensioned', '13.0 mm height drawing, dia 3.5; the line work narrows to about 3.1 at the end'),
    'lead_span': (9.0, 'dimensioned', '13.0 mm height drawing, 9 over the leads'),
    'lead_pitch': (4.5, 'dimensioned', '13.0 mm height drawing, 4.5'),
    'lead_w': (0.7, 'dimensioned', '13.0 mm height drawing, 0.7 +/-0.1'),
    'lead_t': (0.3, 'dimensioned', '13.0 mm height drawing, 0.3 +0/-0.02'),
    'travel': (0.3, 'trial', 'UNSOURCED, project trial; the data sheet gives no travel'),
}
BP = {k: v[0] for k, v in BUTTON_PARAMS.items()}
BUTTON_DOCS = {'src-pts645sm13smtr92-drawing': 'a99dd963d4d0f7263ac0f80cf8d4aa14d812bb206aa5061bd30bb394eaa4eb90'}

# Maximum height above the board, mm, from the data sheet of each fitted part (owner bundles).
HEIGHTS = {'OPA4197IPWR': 1.20, 'TMUX6112PWR': 1.20, 'LM393BIPWR': 1.20, 'CD74HC221M96': 1.75, 'UA78L05ACDR': 1.75,
           'BAV199-7-F': 1.12, 'BAT54S,215': 1.12, 'BAV70,215': 1.12, 'SS14-E3/61T': 2.44, '1206L016WR': 1.45, 'RC1206FR-071KL': 0.70,
           **{f'RC0603FR-07{v}L': 0.55 for v in ('100R', '750R', '1K', '4K7', '10K', '20K', '37K4', '100K', '1M')},
           **{mpn: 0.95 for mpn in ('CL10C102JB8NNNC', 'GRM1885C1H103JA01D', 'CC0603KRX7R9BB104', 'CL10A105KB8NNNC')},
           'CGA5L2C0G1H104JT0Y0N': 1.80, 'CL31A106KBHNNNE': 1.80}
BODY = ('rect', -P['body_w'] / 2, -P['axis_to_sleeve_side'], P['body_w'] / 2, P['axis_to_tip_side'])


@functools.cache
def _footprint(name: str):
    return parse((ROOT / f'hardware/shared/lib/{spec.LIB}.pretty/{name}.kicad_mod').read_text())


def pads(footprint: str = spec.JACK_FP) -> dict[str, dict]:
    """Library pads in the footprint frame: {name: {shape, at, size, drill}}; drill 0 for surface-mount pads."""
    out = {}
    for pad in children(_footprint(footprint), 'pad'):
        at, size, drill = (child(pad, k) for k in ('at', 'size', 'drill'))
        hole = [float(v) for v in drill[1:] if v != 'oval'] if drill else [0.0]
        out[pad[1]] = dict(shape=pad[3], at=(float(at[1]), float(at[2])), size=(float(size[1]), float(size[2])),
                           drill=max(hole), hole=(hole[0], hole[-1]))
    return out


def courtyard(footprint: str):
    """Bounding rectangle of the front courtyard."""
    points = []
    for item in _footprint(footprint):
        if isinstance(item, list) and item[0].startswith('fp_') and (child(item, 'layer') or ['', ''])[1] == 'F.CrtYd':
            corners = [child(item, 'start'), child(item, 'end'), *children(child(item, 'pts') or [], 'xy')]
            points += [(float(p[1]), float(p[2])) for p in corners if p]
    xs, ys = zip(*points)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def jack_shell() -> list[dict]:
    """Drawing-derived features, which do not depend on the footprint."""
    d, w = P['body_depth'], P['sleeve_tab_w'] / 2
    return [dict(name='body', shape=BODY, h=(0.0, d), fid='derived'),
            dict(name='collar', shape=('circle', 0.0, 0.0, P['thread_d']), h=(d, d + P['collar_h']), fid='derived'),
            dict(name='thread', shape=('circle', 0.0, 0.0, P['thread_d']), h=(d + P['collar_h'], d + P['bushing_h']), fid='derived'),
            # The drawing dimensions the tab at the body face only; its bend toward the board is not dimensioned.
            dict(name='sleeve-tab', shape=('rect', -w, BODY[2] - P['sleeve_tab_out'], w, BODY[2]), h=(0.0, P['sleeve_tab_out']), fid='derived')]


def features() -> list[dict]:
    """The jack itself, without panel hardware."""
    out = jack_shell()
    for name, pad in sorted(pads().items()):
        # Terminal sections are unproven. A terminal that fits cannot be larger than its hole, so the envelope is the drill.
        out.append(dict(name=f'terminal-{name}', shape=('circle', *pad['at'], pad['drill']),
                        h=(-P['terminal_len'], 0.0), fid='envelope'))
    return out


def hardware(panel_t: float) -> list[dict]:
    """Trial washer and nut in front of a panel of the given thickness that the body front seats on."""
    h0 = P['body_depth'] + panel_t
    ring = ('circle', 0.0, 0.0, P['nut_d'])
    return [dict(name='washer', shape=ring, h=(h0, h0 + P['washer_h']), fid='envelope'),
            dict(name='nut', shape=ring, h=(h0 + P['washer_h'], h0 + P['washer_h'] + P['nut_h']), fid='envelope')]


def _middle(footprint: str):
    xs, ys = zip(*(p['at'] for p in pads(footprint).values()))
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _box(w: float, l: float, centre):
    return ('rect', centre[0] - w / 2, centre[1] - l / 2, centre[0] + w / 2, centre[1] + l / 2)


def header_features() -> list[dict]:
    """Shrouded power header with the mated cable socket and the room its cable needs. The key is inside the shroud."""
    centre, floor, c = _middle(spec.HEADER_FP), HP['body_h'] - HP['cavity'], HP['contact']
    cable = _box(HP['socket_width'], HP['socket_length'], centre)
    top = floor + HP['socket_h']
    return [dict(name='insulator', shape=_box(HP['width'], HP['length'], centre), h=(0.0, HP['body_h']), fid='derived'),
            *(dict(name=f'tail-{n}', shape=_box(c, c, p['at']), h=(-HP['tail'], 0.0), fid='derived') for n, p in pads(spec.HEADER_FP).items()),
            dict(name='idc-socket', shape=cable, h=(floor, top), fid='envelope', group='harness'),
            dict(name='cable-bend', shape=cable, h=(top, top + HP['bend']), fid='envelope', group='harness')]


def pot_features() -> list[dict]:
    """SLEW: housing, terminal block, collar, shaft and the terminals behind the board face. The shaft axis is the origin."""
    w, d, block = RP['body_w'] / 2, RP['housing_depth'], RP['block_w'] / 2
    housing = ('rect', -w, -RP['axis_to_top'], w, RP['axis_to_bottom'])
    own = [dict(name='housing', shape=housing, h=(0.0, d), fid='derived'),
           dict(name='rivets', shape=housing, h=(d, d + RP['rivet_h']), fid='derived'),
           dict(name='block', shape=('rect', -block, RP['axis_to_bottom'], block, RP['block_out']), h=(RP['block_from'], RP['block_to']), fid='derived'),
           dict(name='collar', shape=('circle', 0.0, 0.0, RP['collar_d']), h=(d, RP['collar_h']), fid='derived'),
           dict(name='shaft', shape=('circle', 0.0, 0.0, RP['shaft_d']), h=(RP['collar_h'], RP['shaft_l']), fid='derived')]
    return own + [dict(name=f'terminal-{n}', shape=_box(*p['hole'], p['at']), h=(-RP['terminal_len'], 0.0), fid='envelope')
                  for n, p in pads(spec.POT_FP).items()]


def button_features() -> list[dict]:
    """SAMPLE: body, rivets, stem at its rest height and four gull-wing leads. The stem axis is the origin."""
    b, x, half = BP['body'], BP['lead_span'] / 2, BP['lead_w'] / 2
    own = [dict(name='body', shape=_box(b, b, (0.0, 0.0)), h=(0.0, BP['body_h']), fid='derived'),
           dict(name='rivets', shape=_box(4.6, 4.6, (0.0, 0.0)), h=(BP['body_h'], BP['body_h'] + BP['rivet_h']), fid='envelope'),
           dict(name='stem', shape=('circle', 0.0, 0.0, BP['stem_d']), h=(BP['body_h'] + BP['rivet_h'], BP['height']), fid='derived')]
    def lead(sx, sy):
        near, far = sorted((sx * b / 2, sx * x))
        return ('rect', near, sy * BP['lead_pitch'] / 2 - half, far, sy * BP['lead_pitch'] / 2 + half)
    return own + [dict(name=f'lead-{n}', shape=lead(sx, sy), h=(0.0, BP['lead_t']), fid='derived')
                  for n, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1)), 1)]


THROUGH = {spec.HEADER_FP: header_features, spec.POT_FP: pot_features, spec.BUTTON_FP: button_features}


def outline(footprint: str):
    """Body outline of a part in its footprint frame, for drawings: the courtyard for surface-mount parts."""
    return BODY if footprint == spec.JACK_FP else THROUGH[footprint]()[0]['shape'] if footprint in THROUGH else courtyard(footprint)


def placed_features(part: dict, board_t: float, panel_t: float | None = None) -> list[dict]:
    """Features of one entry of exports.parts() in board coordinates: name, shape, z range, group, fid.

    Every body sits on its own face of the board; terminals and header tails go through it. A surface-mount part is its
    courtyard at the maximum height. panel_t adds the trial washer and nut in front of a panel of that thickness."""
    mpn, rear = part['mpn'], part['rear']
    if mpn == 'WQP518MA':
        local = features() + ([dict(f, group='hardware') for f in hardware(panel_t)] if panel_t is not None else [])
    elif part['footprint'] in THROUGH:
        local = THROUGH[part['footprint']]()
    else:
        local = [dict(name='package', shape=courtyard(part['footprint']), h=(0.0, HEIGHTS[mpn]), fid='envelope')]
    out = []
    for f in local:
        a, b = f['h']
        out.append(dict(ref=f.get('ref', part['ref']), name=f['name'], fid=f['fid'], group=f.get('group', 'rear' if rear else 'front'),
                        shape=place(f['shape'], part['x'], part['y'], part['rot'], rear), z=(-board_t - b, -board_t - a) if rear else (a, b)))
    return out


def conflicts(features: list[dict], gap: float = 0.0) -> list[str]:
    """Features of different parts closer than gap in the plane while they overlap in height."""
    out = []
    for i, a in enumerate(features):
        for b in features[i + 1:]:
            if a['ref'] != b['ref'] and min(a['z'][1], b['z'][1]) - max(a['z'][0], b['z'][0]) > 1e-6:
                space = clearance(a['shape'], b['shape'])
                if space < gap - 1e-6:
                    out.append(f'{a["ref"]} {a["name"]} to {b["ref"]} {b["name"]}: {space:.3f} mm, needs {gap:.3f}')
    return out


def pad_shape(name: str, footprint: str = spec.JACK_FP):
    """Copper outline of a pad in the footprint frame, for clearance checks and drawings."""
    pad = pads(footprint)[name]
    (x, y), (sx, sy) = pad['at'], pad['size']
    if pad['shape'] == 'circle':
        return ('circle', x, y, sx)
    return ('rect', x - sx / 2, y - sy / 2, x + sx / 2, y + sy / 2)  # exact for rect pads, conservative for others


# --- placement and planar clearance ---------------------------------------------------------------------------

def xform(px, py, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame point to board coordinates. A rear part mirrors its local y before it turns, as KiCad stores it."""
    if rear:
        py = -py
    a = math.radians(rot)
    c, s = round(math.cos(a)), round(math.sin(a))
    if abs(c) + abs(s) != 1 or abs(math.cos(a) - c) > 1e-9:
        raise ValueError(f'rotation {rot} is not a multiple of 90')
    return x + px * c + py * s, y - px * s + py * c


def place(shape, x: float, y: float, rot: float, rear: bool = False):
    """Footprint-frame shape to board coordinates (KiCad rotation, multiples of 90)."""
    point = lambda px, py: xform(px, py, x, y, rot, rear)
    if shape[0] == 'circle':
        return ('circle', *point(shape[1], shape[2]), shape[3])
    (ax, ay), (bx, by) = point(shape[1], shape[2]), point(shape[3], shape[4])
    return ('rect', min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


def grow(shape, by: float):
    if shape[0] == 'circle':
        return (*shape[:3], shape[3] + 2 * by)
    return ('rect', shape[1] - by, shape[2] - by, shape[3] + by, shape[4] + by)


def clearance(a, b) -> float:
    """Signed planar gap of two shapes; negative means overlap."""
    if a[0] == b[0] == 'circle':
        return math.hypot(a[1] - b[1], a[2] - b[2]) - (a[3] + b[3]) / 2
    if a[0] == 'circle':
        a, b = b, a
    r = b[3] / 2 if b[0] == 'circle' else 0.0
    box = (b[1], b[2], b[1], b[2]) if b[0] == 'circle' else b[1:]
    dx, dy = max(a[1] - box[2], box[0] - a[3]), max(a[2] - box[3], box[1] - a[4])
    return (math.hypot(max(dx, 0.0), max(dy, 0.0)) if max(dx, dy) > 0 else max(dx, dy)) - r


# --- meshes ---------------------------------------------------------------------------------------------------

COLOURS = {'body': (52, 52, 56), 'collar': (188, 190, 194), 'thread': (188, 190, 194), 'sleeve': (188, 190, 194),
           'washer': (150, 152, 156), 'nut': (150, 152, 156), 'insulator': (30, 30, 32), 'housing': (60, 90, 80), 'plate': (188, 190, 194), 'shaft': (205, 205, 200), 'rivets': (30, 30, 32), 'stem': (30, 30, 32), 'idc': (96, 100, 108), 'cable': (150, 154, 160)}
TERMINAL = (214, 168, 96)


def polygon(shape, sections=48):
    if shape[0] == 'rect':
        _, x0, y0, x1, y1 = shape
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    _, x, y, d = shape
    return [(x + d / 2 * math.cos(2 * math.pi * i / sections), y + d / 2 * math.sin(2 * math.pi * i / sections)) for i in range(sections)]


def prism_faces(n: int):
    """Triangles of an n-gon prism whose vertices are the bottom ring then the top ring, for a ring that runs
    clockwise seen from above (+h) in an x-right, y-down frame."""
    out = []
    for i in range(n):
        j = (i + 1) % n
        out += [(i, n + j, j), (i, n + i, n + j)]
    for i in range(1, n - 1):
        out += [(0, i, i + 1), (n, n + i + 1, n + i)]
    return out


def wrl(footprint: str) -> str:
    """KiCad VRML model (0.1 inch units, x right, y up, z out of the board) of what a front part shows above the board."""
    k, out = 1 / 2.54, ['#VRML V2.0 utf8', '# Generated by hardware/shared/gen/model_geometry.py from the manufacturer drawing; not vendor CAD']
    for f in jack_shell() if footprint == spec.JACK_FP else [f for f in THROUGH[footprint]() if f['h'][0] >= 0]:
        ring = polygon(f['shape'])
        points = [(x * k, -y * k, h * k) for h in f['h'] for x, y in ring]
        rgb = ' '.join(f'{c / 255:.3f}' for c in COLOURS.get(f['name'].split('-')[0], TERMINAL))
        # The y flip turns the winding inside out, so swap two corners of every triangle.
        faces = ', '.join(f'{a}, {c}, {b}, -1' for a, b, c in prism_faces(len(ring)))
        out.append(f'Shape {{ appearance Appearance {{ material Material {{ diffuseColor {rgb} }} }}\n geometry IndexedFaceSet {{ solid FALSE\n'
                   f'  coord Coordinate {{ point [ {", ".join(" ".join(f"{v:.5f}" for v in p) for p in points)} ] }}\n'
                   f'  coordIndex [ {faces} ] }} }}')
    return '\n'.join(out) + '\n'


def prism(shape, y0: float, y1: float, colour):
    """A feature as a mesh. y0 < y1: heights in the model frame."""
    import numpy as np
    import trimesh
    ring = polygon(shape)
    v = np.array([(px, y, pz) for y in (y0, y1) for px, pz in ring]) / 1000
    mesh = trimesh.Trimesh(vertices=v, faces=np.array(prism_faces(len(ring))), process=False)
    mesh.visual.vertex_colors = np.tile((*colour, 255), (len(v), 1))
    return mesh


def write_glb(board: Path, panel: list | Path, out: Path, parts: dict[str, dict], board_t: float, panel_t: float,
              limit=5_000_000, nuts: dict[str, tuple] | None = None) -> None:
    """Board, panel, parts, trial hardware and power cable in one GLB. parts: exports.parts(board); board and panel
    files must share their coordinates. Frame: metres, x right, y out of the board front, z = KiCad y.
    Part nodes are named REF~feature~group~fidelity.

    panel: meshes in this frame, or the file of a bare panel. nuts: colours of the dress nuts by reference."""
    import numpy as np
    import trimesh
    scene = trimesh.Scene()
    front = P['body_depth']  # the jack bodies seat on the panel rear
    with tempfile.TemporaryDirectory() as d:
        for name, pcb, lift in (('board', board, 0.0), ('panel', panel, board_t + front)):
            if isinstance(pcb, list):        # metal and print of the finished panel, from hardware/shared/panel
                for mesh in pcb:
                    scene.add_geometry(mesh, geom_name=name)
                continue
            glb = Path(d) / f'{name}.glb'
            subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '-f', '--no-components', '--include-pads', '--include-soldermask',
                            '--include-silkscreen', '-o', str(glb), str(pcb)], check=True, capture_output=True)
            for mesh in trimesh.load(str(glb), force='scene').dump():
                mesh.apply_translation([0, lift / 1000, 0])
                scene.add_geometry(mesh, geom_name=name)
    for part_ref, part in sorted(parts.items()):
        solids = placed_features(part, board_t, panel_t)
        for f in solids:
            if f['name'] == 'package':
                continue
            mesh = prism(f['shape'], board_t + f['z'][0], board_t + f['z'][1], ((nuts or {}).get(f['ref']) if f['name'] == 'nut' else None) or COLOURS.get(f['name'].split('-')[0], TERMINAL))
            name = f'{f["ref"]}~{f["name"]}~{f["group"]}~{f["fid"]}'
            scene.add_geometry(mesh, geom_name=name, node_name=name)
        model = PACKAGES / f'{part["footprint"]}.glb'
        if model.exists():
            mesh = trimesh.load(str(model), force='scene').dump(concatenate=True)
            v = np.array(mesh.vertices)          # mm: x, height, KiCad y
            px, pz = xform(v[:, 0], v[:, 2], part['x'], part['y'], part['rot'], part['rear'])
            mesh.vertices = np.column_stack([px, -v[:, 1] if part['rear'] else board_t + v[:, 1], pz]) / 1000
            name = f'{part_ref}~package~{"rear" if part["rear"] else "front"}~family'
            scene.add_geometry(mesh, geom_name=name, node_name=name)
    data = scene.export(file_type='glb')
    data = re.sub(rb'"generated_at":"[^"]*"', lambda m: re.sub(rb'\d', b'0', m[0]), data)
    if len(data) >= limit:
        raise SystemExit(f'{out}: {len(data)} bytes, over the {limit} limit')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)


# --- receipt --------------------------------------------------------------------------------------------------

def receipt() -> dict:
    canon = json.dumps(features(), sort_keys=True)
    digest = lambda b: hashlib.sha256(b).hexdigest()
    lib = f'hardware/shared/lib/{spec.LIB}'
    footprint, model = f'{lib}.pretty/{spec.JACK_FP}.kicad_mod', f'{lib}.3dshapes/{spec.JACK_FP}.wrl'
    trial = [k for k, v in PARAMS.items() if v[1] == 'trial']
    return {
        'receipt_version': 1,
        'identity': {'asset_id': 'geom-wqp518ma', 'record_id': 'rec-wqp518ma', 'manufacturer': 'Qingpu', 'mpn': 'WQP518MA',
                     'package': spec.JACK_FP, 'variant_notes': 'Parametric geometry for fit checks and views; not vendor CAD'},
        'acquisition': {'provider': 'project-generated (hardware/shared/gen/model_geometry.py)', 'library_release_tag': None,
                        'source_url': None, 'acquired_on': None, 'original_filenames': [], 'sha256': {}},
        'representation': {'files': [model], 'formats': ['wrl', 'features written into the variant assembly GLBs'],
                           'units': 'mm (footprint frame: x right, y down, origin on the barrel axis); WRL in KiCad 0.1 inch units',
                           'original_paths': []},
        'fidelity': {'class': 'derived',
                     'reason': 'Primitives from the dimensions under derivation.parameters. Features marked envelope are labelled '
                               f'bounding volumes. Trial parameters without a supplier source: {", ".join(trial)}.',
                     'evidence': [f"{DRAWING['document']}: {DRAWING['locator']}"]},
        'derivation': {'derived': True,
                       'input_sha256': {DRAWING['source_id']: DRAWING['sha256'], footprint: digest((ROOT / footprint).read_bytes())},
                       'tool': 'hardware/shared/gen/model_geometry.py', 'tool_version': 'committed with this receipt',
                       'parameters': {k: {'value': v[0], 'status': v[1], 'locator': v[2]} for k, v in PARAMS.items()},
                       'output_sha256': {model: digest(wrl(spec.JACK_FP).encode()), 'features (canonical JSON)': digest(canon.encode())}},
        'cad_use': {'symbol': None, 'footprint': f'{spec.LIB}:{spec.JACK_FP}',
                    'model_path': f'${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{spec.JACK_FP}.wrl',
                    'transform': {'offset': ['0', '0', '0'], 'rotation': ['0', '0', '0'], 'scale': ['1', '1', '1']},
                    'seating_plane': 'h = 0 is the board front face; the body front at 9.0 seats on the panel rear'},
        'checks': {'performed': ['drawing dimensions against the parameters', 'pad positions against the drawing'],
                   'remaining_physical_checks': ['terminal fit in the drilled holes', 'panel stack, nut, washer and panel hole',
                                                 'sleeve tab bend']},
        'publication': {'preview_selected': False, 'download_published': False,
                        'permitted_scope': 'project-authored geometry; no vendor file copied'},
    }


def part_receipt(footprint: str) -> dict:
    """Receipt of the header, the pot or the button."""
    asset, record, maker, mpn, what, params, documents, evidence, remaining = PART_RECEIPTS[footprint]
    digest = lambda b: hashlib.sha256(b).hexdigest()
    path = f'hardware/shared/lib/{spec.LIB}.pretty/{footprint}.kicad_mod'
    open_values = [k for k, v in params.items() if v[1] != 'dimensioned']
    shape = f'hardware/shared/lib/{spec.LIB}.3dshapes/{footprint}.wrl'
    model = f'${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{footprint}.wrl' if (ROOT / shape).exists() else None
    return {
        'receipt_version': 1,
        'identity': {'asset_id': asset, 'record_id': record, 'manufacturer': maker, 'mpn': mpn, 'package': footprint, 'variant_notes': f'{what}; not vendor CAD'},
        'acquisition': {'provider': 'project-generated (hardware/shared/gen/model_geometry.py)', 'library_release_tag': None,
                        'source_url': None, 'acquired_on': None, 'original_filenames': [], 'sha256': {}},
        'representation': {'files': [], 'formats': ['features written into the variant assembly GLBs'],
                           'units': 'mm (footprint frame: x right, y down; h above the mounting face)', 'original_paths': []},
        'fidelity': {'class': 'derived',
                     'reason': 'Primitives from the dimensions under derivation.parameters. Features marked envelope are labelled '
                               f'bounding volumes. Not printed on a drawing: {", ".join(open_values)}.',
                     'evidence': evidence},
        'derivation': {'derived': True, 'input_sha256': {**documents, path: digest((ROOT / path).read_bytes())},
                       'tool': 'hardware/shared/gen/model_geometry.py', 'tool_version': 'committed with this receipt',
                       'parameters': {k: {'value': v[0], 'status': v[1], 'locator': v[2]} for k, v in params.items()},
                       'output_sha256': {'features (canonical JSON)': digest(json.dumps(THROUGH[footprint](), sort_keys=True).encode())}},
        'cad_use': {'symbol': None, 'footprint': f'{spec.LIB}:{footprint}', 'model_path': model,
                    'transform': {'offset': ['0', '0', '0'], 'rotation': ['0', '0', '0'], 'scale': ['1', '1', '1']},
                    'seating_plane': 'h = 0 is the face of the board that the part sits on'},
        'checks': {'performed': ['pad positions against the footprint'], 'remaining_physical_checks': remaining},
        'publication': {'preview_selected': False, 'download_published': False,
                        'permitted_scope': 'project-authored geometry; no vendor file copied'},
    }


_WURTH = 'Wurth Elektronik 61201023021 rev 001.001: page 1/6. The socket is a fit reference, not a fitted part.'
PART_RECEIPTS = {
    spec.HEADER_FP: ('geom-idc2-54-01-05pzs', 'rec-idc2-54-01-05pzs', 'XUNPU', 'IDC2.54-01-05PZS', 'Shrouded header with the envelope of a mated Wurth 61201023021 cable socket',
                       HEADER_PARAMS, HEADER_DOCS,
                       ['XUNPU drawing IDC2.54-01-NPZS rev A (LCSC mirror): SHEET 1F1', _WURTH, 'Dimensions as read for Takazudo/tzdm-osc@3aed1b9 (geom-idc2-54-01-05pzs receipt)'],
                       ['side of the key slot against pin 1', 'height of a mated cable']),
    spec.POT_FP: ('geom-rv09af-40-25k', 'rec-rv09af-40-25k-a1m', 'Alpha', 'RV09AF-40-25K-A1M', 'Small 9 mm pot with a 25 mm knurled shaft and no knob',
                  POT_PARAMS, POT_DOCS, ['Alpha specification SP26010053 of the linear 1 MOhm part, drawing SLH-214-101: side view, terminal view, P.C.B. mounting hole detail'],
                  ['fit of one real part in the drilled holes', 'shaft wobble in the panel hole']),
    spec.BUTTON_FP: ('geom-pts645sm13smtr92', 'rec-pts645sm13smtr92', 'C&K', 'PTS645SM13SMTR92 LFS', 'Tact switch with a 13 mm stem',
                     BUTTON_PARAMS, BUTTON_DOCS, ['C&K PTS645 Series data sheet, page B-92: 13.0 MM HEIGHT ONLY and PCB LAYOUT'],
                     ['stem position in the panel hole after hand soldering', 'height above the panel at rest and pressed']),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--receipt', action='store_true', required=True)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    stale = 0
    for data in (receipt(), *map(part_receipt, PART_RECEIPTS)):
        path = RECEIPTS / f'{data["identity"]["asset_id"]}.receipt.json'
        text = json.dumps(data, indent=2) + '\n'
        if not a.check:
            path.write_text(text)
        elif not path.exists() or path.read_text() != text:
            print(f'FAIL {path.name} is stale')
            stale = 1
    if a.check and not stale:
        print('PASS geometry receipts are current')
    return stale


if __name__ == '__main__':
    raise SystemExit(main())

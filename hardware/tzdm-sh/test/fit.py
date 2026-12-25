#!/usr/bin/env python3
"""Mechanical fit of the committed board and panel files. Standard library only.

    python3 hardware/tzdm-sh/test/fit.py [--mutate] [--report]

Positions are read back from the .kicad_pcb files, not from layout.py. Every limit below is a calculation from drawings,
maximum part heights and project trial values; none of it is fit proof.
"""
from __future__ import annotations

import argparse
import copy
import math
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
CAD = HERE.parent / 'cad'
sys.path[:0] = [str(CAD), str(HERE.parents[1] / 'shared/gen')]
import layout as L  # noqa: E402
import model_geometry as G  # noqa: E402
import spec  # noqa: E402
from core import child, children, parse  # noqa: E402

G.HEIGHTS['TALL'] = 10.4  # only for a mutation
ORIGIN = 100.0          # board_tools.ORIGIN, which needs pcbnew to import
BODY_TOL = G.P['tolerance']
AXIS_ERR = 0.10         # jack or card placement error, as used for tzdm-ao
ROUTE_TOL = 0.20        # routed board edge
BORE_TOL = 0.10
CARD_MAX_H = 110.0
EDGE_COPPER = 0.30
HOLE_TO_HOLE = 0.45
SCREW_HEAD_D = 6.0      # trial M3 oval head
PLUG_D, PLUG_D_WIDE = 8.0, 10.0  # trial plug barrels; only the first is a limit
PLUG_ALLOW = 0.6        # combined barrel diameter and position allowance, as used for tzdm-ao
WEB_MIN = 1.0           # trial panel material beside a hole
SLOT_WEB_MIN = 0.5      # trial panel material between a screw slot and the panel side
PANEL_T_TOL = 0.10      # relative
NUT_TOL = 0.10
SPARE_THREAD_MIN = 0.3  # trial: the whole nut is on the thread, with some thread left
SLOT = L.HP * L.HP_PITCH
SLOT_SIDE = (SLOT - L.PANEL_W) / 2  # half of the gap to the next panel
SOCKET_TOL = 0.075      # half of the +/-0.15 on the socket width
SOLDER_GAP = 0.5        # trial room around hand-soldered pads
COURTYARD = 0.25        # KiCad's courtyards leave this much around a part and its pads
SHROUD_TOL = 0.15       # XFCN drawing, width
SHROUD_H_TOL = 0.25     # XFCN drawing, height above the board
SHROUD_L_TOL = 0.20     # half of the +/-0.4 on the length
SIDE_GAP = 0.2          # trial room between a rear part and the side of the shroud
FRONT_TOL = 0.25        # Bourns, each side of the slider body: +/-0.5 on the size; more than the jacks and the button need
SLIDER_LENGTH_TOL = 0.5 # Bourns, on the body depth, the lever height and the terminals
LEVER_TOL = 0.05        # Bourns, each side of the lever: +/-0.1 on the size
LEVER_OUT = 4.0         # trial: slider lever left in front of the panel for a finger
STEM_TOL = 0.1          # C&K, height; also used for the stem diameter
STEM_OUT = 0.8          # trial: the pressed stem still stands out of the panel this much
FINGER = 4.0            # trial room for a finger
DECOUPLING_MAX = 3.0    # brief: 100 nF within 3 mm of the supply pin
NEAR_MAX = 4.0          # trial: timing parts to the one-shot, regulator input capacitor to its pin
HOLD_MAX = 5.0          # trial: hold capacitor to the switch and to the op amp


def _rect(tree):
    xs, ys = [], []
    for s in children(tree, 'gr_line'):
        if child(s, 'layer')[1] == 'Edge.Cuts':
            for p in (child(s, 'start'), child(s, 'end')):
                xs.append(float(p[1]) - ORIGIN)
                ys.append(float(p[2]) - ORIGIN)
    return ('rect', min(xs), min(ys), max(xs), max(ys))


def _windows(tree) -> list:
    """Bounding boxes of the closed openings inside the outline, from left to right."""
    point = lambda p: tuple(round(float(v) - ORIGIN, 3) for v in p[1:3])
    pieces = [[point(q) for k in ('start', 'mid', 'end') if (q := child(s, k))] for kind in ('gr_line', 'gr_arc') for s in children(tree, kind) if child(s, 'layer')[1] == 'Edge.Cuts']
    loops: list[set] = []
    for piece in pieces:
        joined = [l for l in loops if l & {piece[0], piece[-1]}]
        loops = [l for l in loops if l not in joined] + [set(piece).union(*joined)]
    boxes = sorted((min(x), min(y), max(x), max(y)) for l in loops for x, y in [zip(*l)])
    return [('rect', *b) for b in boxes if b[0] > 0]


def _parts(tree):
    out = {}
    for fp in children(tree, 'footprint'):
        name = {p[1]: p[2] for p in children(fp, 'property')}
        at = [float(v) for v in child(fp, 'at')[1:]]
        ref = name['Reference']
        out[ref] = dict(ref=ref, x=at[0] - ORIGIN, y=at[1] - ORIGIN, rot=(at + [0.0])[2], value=name['Value'], mpn=name.get('MPN', ''),
                        rear=child(fp, 'layer')[1] == 'B.Cu', footprint=fp[1].split(':')[-1],
                        nets={p[1]: (child(p, 'net') or [''])[-1] for p in children(fp, 'pad')},
                        drill=[float(child(p, 'drill')[1]) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] != 'oval'],
                        slot=[tuple(map(float, child(p, 'drill')[2:4])) for p in children(fp, 'pad') if child(p, 'drill') and child(p, 'drill')[1] == 'oval'])
    return out


def _only(items: list):
    if len(items) != 1:
        raise SystemExit(f'FAIL the panel has {len(items)} slider slots')
    return items[0]


def read() -> dict:
    """Everything the checks need, from the two board files."""
    board, panel = (parse((CAD / f'{L.VARIANT}{s}.kicad_pcb').read_text()) for s in ('', '-panel'))
    thickness = lambda t: float(child(child(t, 'general'), 'thickness')[1])
    holes, parts = _parts(panel), _parts(board)
    return dict(card=_rect(board), face=_rect(panel), card_t=thickness(board), panel_t=thickness(panel),
                parts=parts, window=_only(_windows(panel)), bores={p['value']: (p['x'], p['y'], p['drill'][0]) for r, p in holes.items() if r.startswith('B')},
                fix={r: (round(p['x'], 3), round(p['y'], 3), *p['slot'][0]) for r, p in holes.items() if r.startswith('H')})


def inside(shape, rect) -> float:
    """Smallest distance from a shape to the inside of a rectangle; negative when it sticks out."""
    if shape[0] == 'circle':
        r = shape[3] / 2
        shape = ('rect', shape[1] - r, shape[2] - r, shape[1] + r, shape[2] + r)
    return min(shape[1] - rect[1], shape[2] - rect[2], rect[3] - shape[3], rect[4] - shape[4])


def solids(d: dict) -> list[dict]:
    """Every body, terminal and cable envelope of the module in board coordinates."""
    return [f for p in d['parts'].values() for f in G.placed_features(p, d['card_t'], d['panel_t'])]


def pad(p: dict, name: str):
    return G.place(G.pad_shape(name, p['footprint']), p['x'], p['y'], p['rot'], p['rear'])


def middle(shape) -> tuple[float, float]:
    return (shape[1], shape[2]) if shape[0] == 'circle' else ((shape[1] + shape[3]) / 2, (shape[2] + shape[4]) / 2)


def measure(d: dict) -> list[tuple[str, float, float, str]]:
    """(check, nominal, what is left after the allowance, meaning of the allowance). Left over below 0 fails."""
    rows = []

    def row(name, nominal, allowance, why):
        rows.append((name, round(nominal, 3) + 0.0, round(nominal - allowance, 3) + 0.0, why))

    parts, every, card, face = d['parts'], solids(d), d['card'], d['face']
    body = {(f['ref'], f['name']): f for f in every}
    jacks = [ref for ref, p in parts.items() if p['mpn'] == 'HYCW-PJ301CM-146B']
    header, shroud, cable = parts['P1'], body['P1', 'insulator'], body['P1', 'idc-socket']
    fronts = {**{ref: body[ref, 'body']['shape'] for ref in jacks}, 'SW1': body['SW1', 'body']['shape'], 'RV1': body['RV1', 'body']['shape']}
    package = {f['ref']: G.grow(f['shape'], -COURTYARD) for f in every if f['name'] == 'package'}
    copper = {ref: [pad(p, n) for n in G.pads(p['footprint'])] for ref, p in parts.items()}
    by_hand = {ref: c for ref, c in copper.items() if parts[ref]['footprint'] in (spec.JACK_FP, spec.SLIDER_FP)}
    pairs = [(a, b) for a in fronts for b in fronts if a < b]
    circle = lambda x, y, dia: ('circle', x, y, dia)
    sides = lambda s: min(s[1] - face[1], face[3] - s[3])

    # Front parts, card and panel
    row('front body to the next front body', min(G.clearance(fronts[a], fronts[b]) for a, b in pairs), 2 * FRONT_TOL + 2 * AXIS_ERR,
        'body 0.25 and position 0.10, both parts')
    row('front body to the solder joints of another part', min(
        G.clearance(b, c) for r, b in fronts.items() for q, cs in by_hand.items() if q != r for c in cs), FRONT_TOL + AXIS_ERR, 'body 0.25, position 0.10')
    row('front body to the button pads', min(G.clearance(b, c) for r, b in fronts.items() if r != 'SW1' for c in copper['SW1']), FRONT_TOL + AXIS_ERR,
        'body 0.25, position 0.10')
    row('pad copper to the card edge', min(inside(c, card) for cs in copper.values() for c in cs), EDGE_COPPER, 'copper to edge 0.30')
    row('front body inside the card ends', min(min(b[2] - card[2], card[4] - b[4]) for b in fronts.values()), FRONT_TOL, 'body 0.25')
    row('card height below 110', CARD_MAX_H - (card[4] - card[2]), ROUTE_TOL, 'routed edge 0.20')
    row('card inside the 15.24 slot', sides(card) + SLOT_SIDE, ROUTE_TOL + AXIS_ERR, 'routed edge 0.20, position 0.10')
    row('front body inside the panel sides', min(sides(b) for b in fronts.values()), FRONT_TOL + AXIS_ERR, 'body 0.25, position 0.10')
    row('panel width inside 3HP', SLOT - (face[3] - face[1]), 0.0, 'none')

    if set(d['bores']) != set(fronts) - {'RV1'} or {r: h[2:] for r, h in d['fix'].items()} != dict.fromkeys(L.FIX, (L.FIX_L, L.FIX_D)):
        raise SystemExit('FAIL panel holes do not match the front parts and two screw slots')
    hole = lambda r: d['bores'][r][:2] if r in d['bores'] else middle(d['window'])
    off = {r: max(abs(a - parts[r][k]) for a, k in zip(hole(r), 'xy')) for r in fronts}
    row('panel hole centre to the axis of its part (0.01 limit)', 0.01 - max(off.values()), 0.0, 'none')
    free = lambda r, dia: d['bores'][r][2] / 2 - dia / 2 - off[r]
    row('jack thread in its panel hole, radial', min(free(r, G.P['thread_d']) for r in jacks), (BORE_TOL + BODY_TOL) / 2 + AXIS_ERR,
        'hole 0.10 and thread 0.15 on diameter, position 0.10')
    row('jack step beyond the edge of its panel hole, at the corners', math.hypot(G.P['step_w'], G.P['step_l']) / 2 - max(d['bores'][r][2] for r in d['bores'] if r.startswith('J')) / 2,
        (L.JACK_BORE_D - G.P['thread_d'] + BORE_TOL) / 2 + BODY_TOL + 0.5, 'thread at the side of its hole 0.55, step 0.15, trial 0.5')
    window, travel = d['window'], G.LP['travel']
    row('slider lever to the side of its slot', (window[3] - window[1] - G.LP['lever_w']) / 2 - off['RV1'], BORE_TOL / 2 + LEVER_TOL + 2 * AXIS_ERR,
        'slot 0.05, lever 0.05, position 0.20')
    row('slider lever to the end of its slot', (window[4] - window[2] - travel - G.LP['lever_base_l']) / 2 - off['RV1'],
        BORE_TOL / 2 + LEVER_TOL + FRONT_TOL + 2 * AXIS_ERR, 'slot 0.05, lever 0.05, travel 0.25, position 0.20; lever with its 6.6 foot')
    row('button stem in its panel hole, radial', free('SW1', G.BP['stem_d']), (BORE_TOL + STEM_TOL) / 2 + 2 * AXIS_ERR,
        'hole 0.10 and stem 0.10 on diameter, position 0.20')
    bores = [circle(*h) for h in d['bores'].values()] + [window]
    slots = [('rect', x - length / 2, y - width / 2, x + length / 2, y + width / 2) for x, y, length, width in d['fix'].values()]
    row('panel material beside a hole', min(inside(h, face) for h in bores), WEB_MIN, 'trial minimum 1.0')
    row('panel material beside a screw slot', min(inside(s, face) for s in slots), SLOT_WEB_MIN + BORE_TOL / 2, 'trial minimum 0.5 at the round end of the slot')
    row('panel material between holes', min(G.clearance(a, b) for i, a in enumerate(bores + slots) for b in (bores + slots)[:i]), WEB_MIN, 'trial minimum 1.0')

    # Hands, plugs, lever and screws
    heads = [circle(x, y, SCREW_HEAD_D) for x, y, *_ in d['fix'].values()]
    around = lambda refs, dia: [circle(parts[r]['x'], parts[r]['y'], dia) for r in refs]
    nuts, stem, plugs = around(jacks, G.P['washer_d']), around(['SW1'], G.BP['stem_d'])[0], {w: around(jacks, w) for w in (PLUG_D, PLUG_D_WIDE)}
    rv, half = parts['RV1'], (travel + G.LP['lever_l']) / 2
    lever = ('rect', rv['x'] - G.LP['lever_w'] / 2, rv['y'] - half, rv['x'] + G.LP['lever_w'] / 2, rv['y'] + half)  # over the whole travel
    row('screw head inside the panel sides', min(min(s[1] - 3 - face[1], face[3] - s[1] - 3) for s in heads), AXIS_ERR, 'position 0.10')
    row('washer inside the panel sides', min(min(n[1] - n[3] / 2 - face[1], face[3] - n[1] - n[3] / 2) for n in nuts), AXIS_ERR, 'position 0.10')
    row('screw head to a washer or 10 mm plug', min(G.clearance(a, b) for a in heads for b in nuts + plugs[PLUG_D_WIDE]), PLUG_ALLOW, 'trial 0.6')
    row('button stem to a 10 mm plug', min(G.clearance(stem, p) for p in plugs[PLUG_D_WIDE]), FINGER, 'trial 4.0 for a finger')
    row('slider lever to a 10 mm plug', min(G.clearance(lever, p) for p in plugs[PLUG_D_WIDE]), FINGER, 'trial 4.0 for a finger')
    row('10 mm plug to a plug in the same module next door', SLOT - PLUG_D_WIDE, PLUG_ALLOW, 'trial 0.6')
    row('slider lever to the same lever next door', SLOT - G.LP['lever_w'], FINGER, 'trial 4.0 for a finger')

    # Rear parts, header and cable
    row('rear part to a pad that is soldered by hand', min(G.clearance(s, c) for s in package.values() for cs in by_hand.values() for c in cs), SOLDER_GAP, 'trial 0.5')
    row('shroud to a pad that is soldered by hand', min(G.clearance(shroud['shape'], c) for cs in by_hand.values() for c in cs), SHROUD_L_TOL + SOLDER_GAP, 'body 0.20, trial 0.5')
    row('surface-mount bodies inside the card', min(inside(s, card) for s in package.values()), ROUTE_TOL, 'routed edge 0.20; their copper is in the row above')
    row('shroud inside the card', min(shroud['shape'][1] - card[1], card[3] - shroud['shape'][3]), SHROUD_TOL / 2 + AXIS_ERR, 'body 0.075, position 0.10')
    row('rear part beside the shroud', min(G.clearance(s, shroud['shape']) for s in package.values()), SHROUD_L_TOL + SIDE_GAP, 'body 0.20, trial 0.2')
    height = {f['ref']: -f['z'][0] - d['card_t'] for f in every if f['name'] == 'package'}
    row('tallest surface-mount part below the shroud', G.HP['total_h'] - max(height.values()), SHROUD_H_TOL, 'shroud 0.25; maximum part height')
    hit = G.conflicts(every)
    row('colliding bodies, terminals and cable in this module' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    beside_us = [dict(f, ref='next ' + f['ref'], shape=(f['shape'][0], f['shape'][1] + SLOT, f['shape'][2], f['shape'][3] + SLOT, f['shape'][4])
                      if f['shape'][0] == 'rect' else ('circle', f['shape'][1] + SLOT, *f['shape'][2:])) for f in every]
    hit = [c for c in G.conflicts(every + beside_us) if c.count('next ') == 1]
    row('collisions with the same module next door' + (f' ({hit[0]})' if hit else ''), -float(len(hit)), 0.0, 'none')
    row('cable socket inside the panel sides', sides(cable['shape']), SOCKET_TOL + AXIS_ERR, 'socket 0.075, position 0.10')

    # Electrical placement
    to = lambda ref, pin, other, its: math.dist(middle(pad(parts[ref], pin)), middle(pad(parts[other], its)))
    supply = (('U2', '4', 'C5', '1'), ('U2', '11', 'C6', '2'), ('U3', '13', 'C7', '1'), ('U3', '4', 'C8', '2'), ('U4', '8', 'C17', '1'), ('U5', '16', 'C20', '1'),
              ('U6', '11', 'C12', '1'), ('U6', '6', 'C13', '2'))
    row('100 nF within 3 mm of its supply pin', DECOUPLING_MAX - max(G.clearance(pad(parts[a], m), pad(parts[b], n)) for a, m, b, n in supply), 0.0,
        'between pad edges')
    timing = (('U5', '14', 'C21', '1'), ('U5', '15', 'C21', '2'), ('U5', '15', 'R16', '2'), ('U5', '6', 'C22', '1'), ('U5', '7', 'C22', '2'), ('U5', '7', 'R17', '2'))
    row('timing parts within 4 mm of the one-shot pins', NEAR_MAX - max(to(*s) for s in timing), 0.0, 'pad centres')
    row('regulator input capacitor within 4 mm of its pin', NEAR_MAX - to('U1', '8', 'C3', '1'), 0.0, 'pad centres')
    row('hold capacitors within 5 mm of the switch and the op amp', HOLD_MAX - max(to(u, p, c, '1') for u, p in (('U2', '5'), ('U3', '2')) for c in ('C9', 'C10')),
        0.0, 'pad centres')
    ground = lambda ref: [middle(pad(parts[ref], pin))[1] for (r, pin), net in spec.nets().items() if r == ref and net == spec.GND]
    pulse_side, hold_side = [r for r, p in spec.placed().items() if p['sheet'] in ('control', 'supply-5v') and r != 'R18'], ('C9', 'C10', 'U2', 'U3')
    row('header ground pins between the control parts and the hold parts', min(
        min(ground('P1')) - max(y for r in pulse_side for y in ground(r)), min(y for r in hold_side for y in ground(r)) - max(ground('P1'))), 0.0,
        'the ground current of the one-shot runs away from the hold capacitors')

    last, up = {k: v.split('/')[-1] for k, v in rv['nets'].items()}, middle(pad(rv, '1'))[1] - middle(pad(rv, '3'))[1]
    row('slider with its fast end at the bottom and the lamp anode at pin B',
        up if (last['1'], last['3'], last['B'], last['E']) == ('FAST', 'SLOW', 'LAMP', spec.GND) and 'unconnected' in last['L'] else -1.0, 0.0, 'up is slower; the dummy pin L stays free')

    # Stack
    front = G.FRONT_Z
    row('drawn panel thickness', 0.001 - abs(d['panel_t'] - L.PANEL_T), 0.0, 'none')
    row('drawn card thickness', 0.001 - abs(d['card_t'] - L.BOARD_T), 0.0, 'none')
    row('jack terminal beyond the card rear', G.P['terminal_len'] - d['card_t'], BODY_TOL + d['card_t'] * 0.1 + 0.5,
        'terminal 0.15, card 10 %, trial 0.5 solder length')
    row('slider front behind the panel', front - G.LP['body_depth'], SLIDER_LENGTH_TOL + BODY_TOL, 'slider body 0.50, jack body 0.15')
    for t in (L.PANEL_T,):
        tol = BODY_TOL + t * PANEL_T_TOL
        row(f'spare thread in front of the nut, {t} panel', G.P['bushing_h'] - G.P['collar_h'] - t - G.P['washer_h'] - G.P['nut_h'],
            tol + NUT_TOL + SPARE_THREAD_MIN, 'thread 0.15, panel 10 %, nut 0.10, trial 0.3 left')
        row(f'pressed button above a {t} panel', G.BP['height'] - G.BP['travel'] - front - t, tol + STEM_TOL + STEM_OUT,
            'jack body 0.15, panel 10 %, stem 0.10, trial 0.8 left')
        row(f'slider lever above a {t} panel', G.LP['body_depth'] + G.LP['lever_h'] - front - t, tol + 2 * SLIDER_LENGTH_TOL + LEVER_OUT,
            'jack body 0.15, panel 10 %, slider body and lever 0.50 each, trial 4.0 for a finger')
    return rows


def reported(d: dict) -> list[str]:
    """Values without a pass limit."""
    f = {(f['ref'], f['name']): f for f in solids(d)}
    deep = lambda key: G.FRONT_Z - f[key]['z'][0]
    cable, front = f['P1', 'idc-socket']['shape'], G.FRONT_Z
    out = lambda top: f'{top - front - L.PANEL_T:.1f} over the {L.PANEL_T} panel'
    return [f'depth behind the panel: {deep(("P1", "idc-socket")):.1f} to the top of the mated cable socket, {deep(("P1", "cable-bend")):.1f} with '
            f'the {G.HP["bend"]:.0f} mm trial cable bend; {deep(("P1", "insulator")):.1f} to the shroud',
            f'cable socket X {cable[1]:.2f} to {cable[3]:.2f}, Y {cable[2]:.2f} to {cable[4]:.2f}; its key stays inside the shroud',
            f'button stem: {out(G.BP["height"])}; {out(G.BP["height"] - G.BP["travel"])} when pressed ({G.BP["travel"]} mm trial travel)',
            f'slider lever: {out(G.LP["body_depth"] + G.LP["lever_h"])}',
            f'fixing hole X {d["fix"]["H1"][0]:.2f}: on the 5.08 grid that starts at 7.50, {d["fix"]["H1"][0] - (d["face"][1] + d["face"][3]) / 2:+.2f} from the panel middle']


def failures(d: dict) -> list[str]:
    return [f'{name}: {left:+.3f} left' for name, _, left, _ in measure(d) if left < -1e-6]


def _shift(d, ref, dx=0.0, dy=0.0, **fields):
    p = d['parts'][ref]
    d['parts'][ref] = dict(p, x=p['x'] + dx, y=p['y'] + dy, **fields)


def _by(shape, dx, dy):
    return ('rect', shape[1] + dx, shape[2] + dy, shape[3] + dx, shape[4] + dy)


def _move(d, ref, dx=0.0, dy=0.0):
    """A front part together with its panel hole."""
    _shift(d, ref, dx, dy)
    if ref == 'RV1':
        d['window'] = _by(d['window'], dx, dy)
        return
    x, y, dia = d['bores'][ref]
    d['bores'][ref] = (x + dx, y + dy, dia)


def _hole(d, ref, dia):
    d['bores'][ref] = (*d['bores'][ref][:2], dia)


def _set(d, key, **fields):
    names = ('_', 'x0', 'y0', 'x1', 'y1')
    d[key] = tuple(fields.get(n, v) for n, v in zip(names, d[key]))


def _slot(d, ref, dx=0.0, dy=0.0):
    x, y, *size = d['fix'][ref]
    d['fix'][ref] = (x + dx, y + dy, *size)


MUTATIONS = {
    'a button against the IN jack': ('front body to the next', lambda d: _move(d, 'SW1', dy=6.0)),
    'a slider over the IN jack joints': ('solder joints of another part', lambda d: _move(d, 'RV1', dy=-1.5)),
    'a jack on the button pads': ('front body to the button pads', lambda d: _move(d, 'J1', dy=4.4)),
    'jacks moved up': ('pad copper to the card edge', lambda d: _move(d, 'J1', dy=-0.5)),
    'OUT past the card end': ('front body inside the card ends', lambda d: _move(d, 'J3', dy=9.1)),
    'a card that is too tall': ('card height', lambda d: _set(d, 'card', y1=d['card'][4] + 0.2)),
    'a card that is too wide': ('card inside the 15.24 slot', lambda d: _set(d, 'card', x1=d['card'][3] + 0.3)),
    'a slider moved sideways': ('front body inside the panel sides', lambda d: _move(d, 'RV1', dx=-2.8)),
    'a panel wider than 3HP': ('panel width', lambda d: _set(d, 'face', x1=15.3)),
    'a shifted panel hole': ('panel hole centre', lambda d: d['bores'].update(J3=(7.5, *d['bores']['J3'][1:]))),
    'a small jack hole': ('jack thread', lambda d: _hole(d, 'J3', 6.2)),
    'a wide jack hole': ('jack step', lambda d: _hole(d, 'J3', 9.0)),
    'a narrow slider slot': ('side of its slot', lambda d: d.update(window=G.grow(d['window'], -0.2))),
    'a short slider slot': ('end of its slot', lambda d: d.update(window=G.grow(d['window'], -0.4))),
    'a slider turned round': ('slider with its fast end', lambda d: _shift(d, 'RV1', rot=180.0)),
    'a small button hole': ('button stem in its', lambda d: _hole(d, 'SW1', 3.8)),
    'a screw slot at the side': ('beside a screw slot', lambda d: _slot(d, 'H2', dx=-0.45)),
    'a screw slot near a front part': ('screw head to a washer', lambda d: _slot(d, 'H1', dy=12.0)),
    'a button close to a plug': ('button stem to a 10 mm plug', lambda d: _move(d, 'J2', dy=-3.5)),
    'a slider close to a plug': ('slider lever to a 10 mm plug', lambda d: _move(d, 'J3', dy=-15.0)),
    'a part on a jack terminal': ('rear part to a pad', lambda d: _shift(d, 'R15', dx=1.0)),
    'a shroud past the card side': ('shroud inside the card', lambda d: _shift(d, 'P1', dx=-1.2)),
    'a shroud on a slider pin': ('shroud to a pad', lambda d: _shift(d, 'P1', dy=-0.5)),
    'a part past the card side': ('surface-mount bodies inside', lambda d: _shift(d, 'C6', dx=-0.6)),
    'a capacitor against the shroud': ('rear part beside the shroud', lambda d: _shift(d, 'R3', dx=-2.0)),
    'a tall part': ('tallest surface-mount', lambda d: _shift(d, 'C6', mpn='TALL')),
    'two rear parts on one place': ('colliding bodies', lambda d: _shift(d, 'C5', dy=1.6)),
    'a module that reaches next door': ('next door', lambda d: _shift(d, 'C8', dx=2.5)),
    'a cable past the panel side': ('cable socket inside', lambda d: _shift(d, 'P1', dx=-3.0)),
    'a distant 100 nF capacitor': ('100 nF within', lambda d: _shift(d, 'C7', dx=-7.0)),
    'a distant timing part': ('timing parts', lambda d: _shift(d, 'R17', dy=3.0)),
    'a distant regulator capacitor': ('regulator input capacitor', lambda d: _shift(d, 'C3', dy=-3.0)),
    'a distant hold capacitor': ('hold capacitors within', lambda d: _shift(d, 'C10', dy=-3.0)),
    'a one-shot beside the hold capacitors': ('header ground pins', lambda d: _shift(d, 'U5', dy=60.0)),
    'a thick panel': ('drawn panel thickness', lambda d: d.update(panel_t=3.0)),
    'a thick card': ('terminal beyond the card', lambda d: d.update(card_t=3.0)),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    ap.add_argument('--report', action='store_true', help='print every value as a Markdown table')
    a = ap.parse_args()
    good = read()
    rows = measure(good)
    if a.report:
        print('| Check | Nominal | Left after allowance | Allowance |\n| --- | --- | --- | --- |')
        for name, nominal, left, why in rows:
            print(f'| {name[0].upper() + name[1:]} | {nominal:.3f} | {left:.3f} | {why} |')
    for line in reported(good):
        print('REPORT', line)
    if bad := failures(good):
        print('\n'.join(f'FAIL {b}' for b in bad))
        return 1
    print(f'PASS fit: {len(rows)} checks on the committed board and panel')
    for label, (want, change) in MUTATIONS.items() if a.mutate else ():
        d = copy.deepcopy(good)
        change(d)
        hit = [f for f in failures(d) if want in f]
        if not hit:
            print(f'FAIL accepts {label}: {failures(d)}')
            return 1
        print(f'PASS rejects {label}: {hit[0]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Copper of the board from geometry alone: connectivity, guard ring and pulse track (KiCad's python).

For the connectivity, net names on tracks, vias, pads and zones are ignored: two items are joined when their copper touches on a layer or
through a plated hole. This proves the connections and their isolation without trusting the labels that the design rule
check uses.
"""
from __future__ import annotations

from pathlib import Path

import pcbnew

LAYERS = (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu)
PLANE = pcbnew.In2_Cu
PLANE_MIN = 0.8  # share of the card that the ground plane must cover, in one piece and without tracks
HOLD, HELD, PULSE, GND = '/signal/HOLD', '/signal/HELD', '/SAMPLE', 'GND'
QUIET = (GND, 'VCC', 'VEE')
STEP = 0.04      # grid of the guard check, mm
OPENING = 0.22   # the ring counts as closed where it comes this close to a chip pad; the board minimum is 0.15
NEIGHBOURS = {('U2', '4'), ('U3', '1'), ('U3', '3')}  # chip pads beside the hold node, with no room for a guard between


def copper_graphics(board) -> list:
    return [d for d in board.GetDrawings() if d.GetLayer() in LAYERS]


def islands(board) -> list[set]:
    """Sets of (reference, pad) that share copper, one per connected piece."""
    items = []  # (pad key or None, {layer: shape})
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            items.append(((fp.GetReference(), pad.GetNumber()), {l: pad.GetEffectiveShape(l) for l in LAYERS if pad.IsOnLayer(l)}))
    for t in board.GetTracks():
        items.append((None, {l: t.GetEffectiveShape(l) for l in LAYERS if t.IsOnLayer(l)}))
    for d in copper_graphics(board):
        items.append((None, {d.GetLayer(): d.GetEffectiveShape()}))
    for zone in board.Zones():
        for layer in LAYERS:
            if zone.IsOnLayer(layer):
                fill = zone.GetFilledPolysList(layer)
                items += [(None, {layer: fill.UnitSet(i)}) for i in range(fill.OutlineCount())]
    pour = lambda s: isinstance(s, pcbnew.SHAPE_POLY_SET)
    # Pieces of one pour never touch. Asking the pour about a pad is a hundred times slower than asking the pad about the pour.
    touch = lambda a, b: False if pour(a) and pour(b) else b.Collide(a, 0) if pour(a) else a.Collide(b, 0)
    parent = list(range(len(items)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for layer in LAYERS:
        boxes = sorted(((lambda b: (b.GetLeft(), b.GetRight(), b.GetTop(), b.GetBottom()))(shapes[layer].BBox()), i) for i, (_, shapes) in enumerate(items) if layer in shapes)
        active = []
        for (x0, x1, y0, y1), i in boxes:
            active = [o for o in active if o[0][1] >= x0]
            for (_, _, v0, v1), j in active:
                if v1 >= y0 and v0 <= y1 and root(i) != root(j) and touch(items[i][1][layer], items[j][1][layer]):
                    parent[root(i)] = root(j)
            active.append(((x0, x1, y0, y1), i))
    out: dict[int, set] = {}
    for i, (key, _) in enumerate(items):
        out.setdefault(root(i), set()).update([key] if key else [])
    return list(out.values())


def check(path: Path, nets: dict) -> list[str]:
    """nets: spec.nets(variant), {(ref, pin): net name or None}. Every net must be exactly one piece of copper."""
    board = pcbnew.LoadBoard(str(path))
    want: dict[str, set] = {}
    for pin, net in nets.items():
        want.setdefault(net or f'unconnected {pin[0]}.{pin[1]}', set()).add(pin)
    have = islands(board)
    out = [f'copper: {name} is not one separate piece' for name, pins in want.items() if pins not in have]
    if not all(have):
        out.append('copper: a piece without any pad')
    box = board.GetBoardEdgesBoundingBox()
    card = box.GetWidth() / 1e6 * box.GetHeight() / 1e6
    pieces = [f.Outline(i).Area() / 1e12 for z in board.Zones() if z.IsOnLayer(PLANE) and z.GetNetname() == GND
              for f in [z.GetFilledPolysList(PLANE)] for i in range(f.OutlineCount())]
    if max(pieces, default=0) < PLANE_MIN * card:
        out.append(f'copper: the ground plane covers {max(pieces, default=0):.0f} of {card:.0f} mm2')
    if any(t.GetLayer() == PLANE and t.GetClass() != 'PCB_VIA' for t in board.GetTracks()):
        out.append('copper: a track runs on the ground plane')
    return out + guard(board) + pulse(board)


def _shapes(board, layer) -> list[tuple]:
    """(net, (reference, pad) or None, shape) of everything on a copper layer."""
    out = [(p.GetNetname(), (f.GetReference(), p.GetNumber()), p.GetEffectiveShape(layer)) for f in board.GetFootprints() for p in f.Pads() if p.IsOnLayer(layer)]
    out += [(t.GetNetname(), None, t.GetEffectiveShape(layer)) for t in board.GetTracks() if t.IsOnLayer(layer)]
    out += [(d.GetNetname(), None, d.GetEffectiveShape()) for d in copper_graphics(board) if d.GetLayer() == layer]
    return out + [(z.GetNetname(), None, z.GetFilledPolysList(layer)) for z in board.Zones() if z.IsOnLayer(layer)]


def guard(board) -> list[str]:
    """Walk over the bare board from the hold node. The walk must end at the guard, except at the pads in NEIGHBOURS."""
    mm = pcbnew.FromMM
    rear = _shapes(board, pcbnew.B_Cu)
    hold = [s for net, _, s in rear if net == HOLD]
    if any(t.GetClass() == 'PCB_VIA' and t.GetNetname() == HOLD for t in board.GetTracks()) or any(n == HOLD for l in LAYERS[:-1] for n, _, _ in _shapes(board, l)):
        return ['guard: the hold node leaves the rear layer']
    box = hold[0].BBox()
    for s in hold[1:]:
        box.Merge(s.BBox())
    box.Inflate(mm(1.2))
    others = [(net, pad, s) for net, pad, s in rear if net != HOLD and s.BBox().Intersects(box)]
    x0, y0, nx, ny = box.GetX(), box.GetY(), box.GetWidth() // mm(STEP), box.GetHeight() // mm(STEP)
    point = lambda c: pcbnew.VECTOR2I(x0 + c[0] * mm(STEP), y0 + c[1] * mm(STEP))
    todo = [(i, j) for i in range(nx) for j in range(ny) if any(s.Collide(point((i, j)), 0) for s in hold)]
    under = [net for net, _, s in _shapes(board, PLANE) if net not in (HELD, GND) and any(s.Collide(point(c), 0) for c in todo[::5])]
    seen, met, open_ = set(todo), set(), False
    while todo:
        c = todo.pop()
        if not (0 < c[0] < nx - 1 and 0 < c[1] < ny - 1):
            open_ = True
            break
        for n in ((c[0] + 1, c[1]), (c[0] - 1, c[1]), (c[0], c[1] + 1), (c[0], c[1] - 1)):
            if n not in seen:
                seen.add(n)
                near = {(net, pad) for net, pad, s in others if s.Collide(point(n), mm(OPENING / 2))}
                met |= near
                if not near:
                    todo.append(n)
    out = ['guard: the ring around the hold node is open'] if open_ else []
    out += [f'guard: {net} {pad or ""} is inside the ring' for net, pad in sorted(met, key=str) if net != HELD and pad not in NEIGHBOURS]
    out += [f'guard: {net} runs under the hold node' for net in under]
    ends = lambda layer: {tuple(sorted(((d.GetStart().x, d.GetStart().y), (d.GetEnd().x, d.GetEnd().y)))) for d in board.GetDrawings()
                          if d.GetLayer() == layer and d.GetClass() == 'PCB_SHAPE'}
    if not ends(pcbnew.B_Cu) or ends(pcbnew.B_Cu) - ends(pcbnew.B_Mask):
        out.append('guard: solder mask covers the ring')
    return out


def pulse(board) -> list[str]:
    """The long tracks of the sample pulse need the ground plane under them on the next layer, or ground or a supply rail
    on both sides within 0.5 mm of the track edge."""
    mm, need = pcbnew.FromMM, 0.9
    quiet = {l: [s for net, _, s in _shapes(board, l) if net in QUIET] for l in LAYERS}
    good = total = 0
    for t in board.GetTracks():
        if t.GetNetname() != PULSE or t.GetClass() != 'PCB_TRACK' or t.GetLength() < mm(2):
            continue
        own = LAYERS.index(t.GetLayer())
        beneath = [s for i in (own - 1, own + 1) if 0 <= i < len(LAYERS) for s in quiet[LAYERS[i]]]
        a, b, n = t.GetStart(), t.GetEnd(), int(t.GetLength() // mm(0.5))
        ux, uy, reach = (b.x - a.x) / t.GetLength(), (b.y - a.y) / t.GetLength(), t.GetWidth() / 2 + mm(0.25)
        for i in range(n + 1):
            x, y = a.x + (b.x - a.x) * i / n, a.y + (b.y - a.y) * i / n
            covered = any(s.Collide(pcbnew.VECTOR2I(int(x), int(y)), 0) for s in beneath)
            for side in (-1, 1):
                p = pcbnew.VECTOR2I(int(x - side * uy * reach), int(y + side * ux * reach))
                total += 1
                good += covered or any(s.Collide(p, mm(0.25)) for s in quiet[LAYERS[own]])
    return [] if total and good >= need * total else [f'pulse: ground or a rail under or beside {good} of {total} points of the track']

#!/usr/bin/env python3
"""End-to-end check of the shared board tools on throwaway boards (KiCad's python + trimesh).

    /usr/bin/python3 hardware/shared/test/test_tools.py [--keep DIR]

Builds a widely spaced trial board and panel in a temporary copy of the hardware folder: jacks, pot and button on the
front, the other parts on the rear, ground poured and one net routed. It then requires that only the unrouted nets
are reported, that the board nets match the specification, that a second build has identical bytes, that the
assembly model, parts list and placement file hold every part, and that a missing track, a short between two jacks and
a part under a jack terminal are reported. The trial spacing is not a design: the real geometry
lives in hardware/tzdm-sh/cad.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]


def build(T, cad: Path, variant: str, fault: str = ''):
    placed, nets = T.spec.placed(variant), T.spec.nets(variant)
    front = [r for r, p in placed.items() if p['footprint'] in T.spec.FRONT]
    rear = [r for r in placed if r not in front]
    positions = {r: (8.0, 10.0 + 18.0 * i, 0.0) for i, r in enumerate(front)}
    # Rear parts in columns beside the front parts, turned through all four directions.
    positions |= {r: (28.0 + 24.0 * (i % 5), 24.0 + 24.0 * (i // 5), 90.0 * (i % 4)) for i, r in enumerate(rear)}
    height = max(y for _, y, _ in positions.values()) + 22.0
    board = T.new_board(1.6, f'{variant} tool trial', 'trial')
    T.place_parts(board, variant, positions)
    T.outline(board, 0, 0, 142, height)
    pads = {(fp.GetReference(), p.GetNumber()): (p.GetPosition().x / 1e6 - T.ORIGIN[0], p.GetPosition().y / 1e6 - T.ORIGIN[1])
            for fp in board.GetFootprints() for p in fp.Pads()}
    if fault != 'open':
        (ax, ay), (bx, by) = pads['J1', 'T'], pads['R8', '1']
        T.track(board, nets['J1', 'T'], [(ax, ay), (15.0, ay), (15.0, by - 3.0), (bx, by - 3.0), (bx, by)])
    if fault == 'short':
        (ax, ay), (bx, by) = pads['J2', 'T'], pads['J3', 'T']
        T.track(board, nets['J2', 'T'], [(ax, ay), (2.0, ay), (2.0, by), (bx, by)])
    T.gnd_pour(board, 0.5, 0.5, 141.5, height - 0.5)
    for i in range(int(height // 8) - 1):
        T.via(board, T.spec.GND, 140.0, 8.0 * i + 6.0)
    T.text(board, 'SH', 136, 2.0)
    pcb, panel = cad / f'{variant}.kicad_pcb', cad / f'{variant}-panel.kicad_pcb'
    T.save(board, pcb, T.INTERLOCKED_JACKS)
    face = T.new_board(1.6, f'{variant} panel trial', 'trial')
    T.outline(face, -1, -1, 143, height + 1)
    for n, r in enumerate(front, 1):
        T.npth(face, f'H{n}', *positions[r][:2], 6.2, r)
    T.panel_project(panel.with_suffix('.kicad_pro'))
    T.save(face, panel, None)
    return pcb, panel


UNROUTED = 'unconnected_items: '


def exercise(T, X, G, verify, work: Path, variant: str) -> None:
    cad = work / 'hardware' / variant / 'cad'
    project = (cad / f'{variant}.kicad_pro').read_bytes()
    pcb, panel = build(T, cad, variant)
    drc = T.drc(pcb)
    findings = [f for f in drc if not f.startswith(UNROUTED)] + T.drc(panel, parity=False)
    findings += verify.check_nets(variant, T.pad_nets(pcb))
    findings += [f for f in drc if f.startswith(UNROUTED) and ('[GND]' in f or ('of J1' in f and 'of R8' in f))]
    if findings:
        raise SystemExit(f'FAIL {variant}:\n  ' + '\n  '.join(findings))
    first = (pcb.read_bytes(), panel.read_bytes())
    build(T, cad, variant)
    assert (pcb.read_bytes(), panel.read_bytes()) == first, 'second build differs'
    assert (cad / f'{variant}.kicad_pro').read_bytes() == project, 'project file changed'
    out = work / 'out' / variant
    out.mkdir(parents=True)
    placed, kinds = X.parts(pcb), {r: p['MPN'] for r, p in T.spec.placed(variant).items()}
    assert {r: p['mpn'] for r, p in placed.items()} == kinds, 'parts on the board differ from the specification'
    solids = [f for p in placed.values() for f in G.placed_features(p, 1.6, 1.6)]
    assert not G.conflicts(solids), G.conflicts(solids)
    under = dict(placed['R8'], x=placed['J1']['x'], y=placed['J1']['y'] + 4.92)
    if not any('terminal-T' in c for c in G.conflicts(G.placed_features(under, 1.6) + solids)):
        raise SystemExit(f'FAIL {variant}: a part under a jack terminal was not reported')
    for name in ('a.glb', 'b.glb'):
        G.write_glb(pcb, panel, out / name, placed, 1.6, 1.6)
    glb = (out / 'a.glb').read_bytes()
    assert glb == (out / 'b.glb').read_bytes(), 'second model differs'
    nodes = {n.get('name', '') for n in json.loads(glb[20:20 + struct.unpack('<I', glb[12:16])[0]])['nodes']}
    first_solid = {'WQP518MA': 'body~front', 'RV09AF-40-25K-A1M': 'housing~front', 'PTS645SM13SMTR92 LFS': 'body~front', 'IDC2.54-01-05PZS': 'insulator~rear'}
    want = {f'{r}~{first_solid[p["mpn"]]}~derived' if p['mpn'] in first_solid else f'{r}~package~rear~family' for r, p in placed.items()}
    assert want <= nodes, f'missing from the model: {sorted(want - nodes)}'
    assert any('B_Paste' in f for f in X.gerbers(pcb, out / 'gerber')), 'no rear paste layer'
    X.bom(pcb, out / 'bom.csv')
    by_hand = [row for row in (out / 'bom.csv').read_text().splitlines() if 'by hand' in row]
    assert len(by_hand) == 4, f'jacks, pot, button and header are soldered by hand, the parts list says {by_hand}'
    X.placement(pcb, out / 'placement.csv')
    listed = {row.split(',')[0] for row in (out / 'placement.csv').read_text().splitlines()[1:]}
    assert listed == {r for r, p in T.spec.placed(variant).items() if p['footprint'] not in T.spec.HAND_SOLDERED}, 'the placement file does not list exactly the surface-mount parts'
    X.assembly_drawing(pcb, out / 'assembly.svg', variant)
    X.layer_svg(pcb, out / 'rear.svg', 'B.Cu,B.Silkscreen,Edge.Cuts', mirror=True)
    X.render(pcb, out / 'rear.png', 'bottom', 600, 900)
    print(f'PASS {variant}: only unrouted nets reported, parity clean, rebuild identical, {len(placed)} parts in the model and lists')
    for fault, want in {'open': (UNROUTED, 'of J1', 'of R8'), 'short': ('/IN_TIP]', '/OUT]')}.items():
        broken, _ = build(T, cad, variant, fault)
        if not any(all(w in f for w in want) for f in T.drc(broken)):
            raise SystemExit(f'FAIL {variant}: {fault} was not reported')
    print(f'PASS {variant}: rejects a missing track, a short between two jacks and a part under a jack terminal')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--keep', type=Path, help='new directory to keep the trial files in')
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as d:
        work = a.keep or Path(d) / 'work'
        shutil.copytree(ROOT / 'hardware', work / 'hardware')
        sys.path.insert(0, str(work / 'hardware/shared/gen'))
        import board_tools
        import exports
        import model_geometry
        import verify
        exercise(board_tools, exports, model_geometry, verify, work, board_tools.spec.VARIANT)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

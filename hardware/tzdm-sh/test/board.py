#!/usr/bin/env python3
"""Board checks with KiCad: rebuild, design rules, nets, copper isolation, guard ring and failing mutations.

    /usr/bin/python3 hardware/tzdm-sh/test/board.py
"""
from __future__ import annotations

import filecmp
from pathlib import Path
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[3]
VARIANT = 'tzdm-sh'
SOURCES = {'layout.py', 'panel.py', 'build.py', 'width_study.py', 'width-study.md', 'fp-lib-table', 'sym-lib-table',
           f'{VARIANT}.kicad_pro', f'{VARIANT}.kicad_sch'}


def tree(cad: Path) -> set[str]:
    return {f.relative_to(cad).as_posix() for f in cad.rglob('*') if f.is_file() and f.suffix not in ('.pyc', '.kicad_prl', '.lck')}


def main() -> int:
    committed = REPO / 'hardware' / VARIANT / 'cad'
    with tempfile.TemporaryDirectory() as d:
        shutil.copytree(REPO / 'hardware', Path(d) / 'hardware')
        cad = Path(d) / 'hardware' / VARIANT / 'cad'
        for name in tree(cad) - SOURCES:
            (cad / name).unlink()
        sys.path[:0] = [str(cad), str(cad.parent / 'test')]
        import pcbnew

        import build as B
        import copper
        T, L = B.T, B.L

        B.build()
        B.export()
        if tree(cad) != tree(committed):
            raise SystemExit(f'FAIL generated files differ: {sorted(tree(cad) ^ tree(committed))}')
        _, changed, errors = filecmp.cmpfiles(cad, committed, sorted(tree(cad)), shallow=False)
        if changed or errors:
            raise SystemExit(f'FAIL rebuild differs from the committed files: {changed + errors}')
        print(f'PASS rebuild: {len(tree(cad) - SOURCES)} generated files are identical, with the assembly model and part lists')

        import verify
        nets = T.spec.nets(VARIANT)
        findings = (T.drc(B.PCB) + T.drc(B.PANEL, parity=False) + verify.check_nets(VARIANT, T.pad_nets(B.PCB))
                    + copper.check(B.PCB, nets))
        if findings:
            raise SystemExit('FAIL\n  ' + '\n  '.join(findings))
        print('PASS design rules with schematic parity: 0 violations, 0 unconnected; pad nets pass the circuit rules')
        print(f'PASS copper traced without net names: {len(set(nets.values()) - {None})} separate nets, every open pin alone, ground plane on In2')
        print('PASS guard ring closed around the hold node up to three chip pads, mask open over it; ground or a rail under or beside the pulse track')

        front, rear = B.LAYERS[L.F], B.LAYERS[L.B]
        pad = lambda ref, name: B.G.xform(*B.G.pads()[name]['at'], *L.JACKS[ref])

        def bridge(pcb):  # drawn on one net, so only its copper tells
            T.track(pcb, '/control/TRIG_TIP', [pad('J1', 'T'), (1.0, 24.0), (1.0, 47.0), pad('J2', 'T')], front)

        def cut(net, layer):
            def change(pcb):
                for t in list(pcb.GetTracks()):
                    if t.GetNetname() == net and t.GetClass() == 'PCB_TRACK' and t.GetLayer() == layer:
                        pcb.Delete(t)
            return change

        def no_ground(pcb):
            for z in list(pcb.Zones()):
                pcb.Delete(z)

        def on_plane(pcb):
            T.track(pcb, 'GND', [(1.0, 20.0), (1.0, 24.0)], B.LAYERS[L.IN2])

        def open_switch(pcb):
            (x, switch), (_, tip) = pad('J3', 'TN'), pad('J3', 'T')
            T.track(pcb, '/signal/OUT', [(x, switch), (3.0, switch + 2), (3.0, tip - 1.5), (x, tip)], front)

        def ring(layer, pick):
            def change(pcb):
                for d in [d for d in pcb.GetDrawings() if d.GetLayer() == layer and d.GetClass() == 'PCB_SHAPE'][pick]:
                    pcb.Delete(d)
            return change

        # label: (change, finding, design rules see it too)
        faults = {'a bridge from TRIG to IN': (bridge, '/control/TRIG_TIP is not', True),
                  'a cut hold node': (cut(L.HOLD, rear), f'{L.HOLD} is not', True),
                  'a cut output feedback': (cut('/signal/FB', rear), '/signal/FB is not', True),
                  'chips without their 5 V': (cut('+5V', rear), '+5V is not', True),
                  'an op amp without its negative supply': (cut('VEE', front), 'VEE is not', True),
                  'missing ground copper': (no_ground, 'ground plane covers', True),
                  'a track on the ground plane': (on_plane, 'a track runs on the ground plane', False),
                  'a connected switch pad': (open_switch, 'J3.TN', True),
                  'a gap in the guard ring': (ring(pcbnew.B_Cu, slice(9, 10)), 'inside the ring', False),
                  'solder mask over the guard ring': (ring(pcbnew.B_Mask, slice(3, 4)), 'solder mask covers', False),
                  'a pulse track without ground near it': (no_ground, 'pulse: ground or a rail', True)}
        for label, (change, want, both) in faults.items():
            pcb = B.draw_board()
            change(pcb)
            B.write(pcb)
            seen, rules = [f for f in copper.check(B.PCB, nets) if want in f], T.drc(B.PCB)
            if not seen or (both and not rules):
                raise SystemExit(f'FAIL accepts {label}: copper {seen}, design rules {rules}')
            print(f'PASS rejects {label}: {seen[0]}; design rules report {len(rules)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

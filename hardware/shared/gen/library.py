#!/usr/bin/env python3
"""Project symbol, footprint and 3D model library.

    python3 library.py --sources DIR        # rebuild from checkouts of the source repositories below DIR
    python3 library.py --check              # offline: committed files match the receipt and the generated files
    python3 library.py --check --sources DIR   # also rebuild from the checkouts and compare

Most symbols, footprints and package models are copies from tzdm-osc with only the library name changed: pads and drills are
untouched. The slider, the LM13700 and the transistor pair come from tzdm-ar and the lamp diode from tzdm-fold in the same way. The symbols
of the regulator, the one-shot, the double diode and the button and the footprints of the button and the power header are drawn here, and the
models of the jack, the slider, the button and the header come from model_geometry.py.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_geometry  # noqa: E402
import spec  # noqa: E402
from core import block  # noqa: E402

LIBDIR = HERE.parent / 'lib'
SOURCE = {'repository': 'https://github.com/Takazudo/tzdm-osc', 'commit': '87f8784da3b4b57fe1f4a2c9a7a963c74fe0aa1e'}
# Symbols and files that come from another module than SOURCE.
JACK = {'repository': 'https://github.com/Takazudo/tzdm-central', 'commit': '70f7b1be24107650977f50a60f91b6d41b603843',
        'symbol': 'catalog/symbols/PJ301CM.kicad_sym', 'footprint': f'catalog/footprints/{spec.JACK_FP}.kicad_mod'}
OTHERS = {
    'tzdm-ar': {'commit': '4aa363bd57974b4f38a6c7af1dca574870dfb565', 'symbols': ('LM13700', 'BCM857BS', 'PTL30'),
                'files': (f'{spec.LIB}.pretty/{spec.SLIDER_FP}.kicad_mod', f'{spec.LIB}.pretty/SOT-363_SC-70-6.kicad_mod',
                          f'{spec.LIB}.3dshapes/IC_SOT-363_SC-70-6.wrl', 'packages/SOT-363_SC-70-6.glb')},
    'tzdm-fold': {'commit': '02cf27f460a49e0f0f934b142dc9784971832e57', 'symbols': ('BAV99',), 'files': ()}}
THERE = 'hardware/shared/lib'
SYM, RECEIPT = f'{spec.LIB}.kicad_sym', 'library-receipts.json'
SYMBOLS = ('OPA4197IPWR', 'TMUX6112PWR', 'LM393BIPWR', 'BAV199-7-F', 'BAT54S', 'D_Schottky', 'Polyfuse', 'Conn_02x05_Odd_Even',
           'R', 'C', 'PWR_FLAG')
BUTTON, HEADER = (f'{spec.LIB}.pretty/{fp}.kicad_mod' for fp in (spec.BUTTON_FP, spec.HEADER_FP))
FOOTPRINTS = sorted({p.footprint.split(':')[1] for s in spec.SHEETS for p in s.parts if p.footprint} - {spec.BUTTON_FP, spec.HEADER_FP})
IC_WRLS = ('IC_TSSOP-14_4.4x5.0', 'IC_TSSOP-16_4.4x5.0', 'IC_SOIC-8_3.9x4.9', 'IC_SOIC-16_3.9x9.9', 'IC_SOT-23')
DRAWN_WRLS = {f'{spec.LIB}.3dshapes/{fp}.wrl': fp for fp in spec.DRAWN}
# KiCad 10.0.9 package models as merged meshes for the 3D views; the front parts and the header are drawn by model_geometry.py.
MESHES = [f for f in FOOTPRINTS if f not in spec.DRAWN]

_FONT = '(effects (font (size 1.27 1.27)){})'


def _symbol(name: str, reference: str, description: str, units: list[tuple[str, list[tuple]]]) -> str:
    """units: (graphics, pins); pins: (number, name, electrical type, x, y, angle)."""
    hide = _FONT.format(' (hide yes)')
    pin = lambda n, label, kind, x, y, angle: (f'      (pin {kind} line (at {x:g} {y:g} {angle}) (length 2.54) (name "{label}" {_FONT.format("")})'
                                               f' (number "{n}" {_FONT.format("")}))')
    text = [f'(symbol "{name}"', '    (pin_names (offset 1.016))', '    (exclude_from_sim no) (in_bom yes) (on_board yes)',
            f'    (property "Reference" "{reference}" (at 0 2.54 0) {_FONT.format("")})', f'    (property "Value" "{name}" (at 0 -2.54 0) {_FONT.format("")})',
            *(f'    (property "{k}" "{v}" (at 0 0 0) {hide})' for k, v in (('Footprint', ''), ('Datasheet', ''), ('Description', description)))]
    for n, (graphics, pins) in enumerate(units, 1):
        text += [f'    (symbol "{name}_{n}_1"', f'      {graphics}', *(pin(*p) for p in pins), '    )']
    return '\n'.join([*text, '  )'])


def _box(x: float, y: float) -> str:
    return f'(rectangle (start {-x:g} {y:g}) (end {x:g} {-y:g}) (stroke (width 0.254) (type default)) (fill (type background)))'


def _line(*points) -> str:
    xy = ' '.join(f'(xy {x:g} {y:g})' for x, y in points)
    return f'(polyline (pts {xy}) (stroke (width 0.254) (type default)) (fill (type none)))'


# TI SLVS010X, D package: 1 output, 2, 3, 6 and 7 common, 8 input, 4 and 5 not connected.
REGULATOR = _symbol('UA78L05ACDR', 'U', '+5 V 100 mA linear regulator, SOIC-8', [(_box(10.16, 5.08), [
    ('8', 'IN', 'power_in', -12.7, 2.54, 0), ('1', 'OUT', 'power_out', 12.7, 2.54, 180),
    *((n, 'COM', 'power_in', x, -7.62, 90) for n, x in zip('2367', (-6.35, -3.81, -1.27, 1.27))),
    ('4', 'NC', 'no_connect', 12.7, 0, 180), ('5', 'NC', 'no_connect', 12.7, -2.54, 180)])])


def _half(a, b, r, q, nq, cx, rcx):
    return (_box(7.62, 7.62), [(a, '~{A}', 'input', -10.16, 5.08, 0), (b, 'B', 'input', -10.16, 0, 0), (r, '~{R}', 'input', -10.16, -5.08, 0),
                               (q, 'Q', 'output', 10.16, 5.08, 180), (nq, '~{Q}', 'output', 10.16, 2.54, 180),
                               (cx, 'CX', 'passive', 10.16, -2.54, 180), (rcx, 'RXCX', 'passive', 10.16, -5.08, 180)])


# TI SCHS166F page 1, pinout: 1Q is pin 13 and 2Q is pin 5.
ONESHOT = _symbol('CD74HC221', 'U', 'Dual monostable multivibrator with reset, not retriggerable, SOIC-16', [
    _half('1', '2', '3', '13', '4', '14', '15'), _half('9', '10', '11', '5', '12', '6', '7'),
    (_box(3.81, 5.08), [('16', 'VCC', 'power_in', 0, 7.62, 270), ('8', 'GND', 'power_in', 0, -7.62, 90)])])
# Nexperia BAV70, SOT23: anodes on 1 and 2, common cathode on 3.
JOIN = _symbol('BAV70', 'D', 'Two switching diodes, common cathode, SOT-23', [(_box(5.08, 5.08), [
    ('1', 'A1', 'passive', -7.62, 2.54, 0), ('2', 'A2', 'passive', -7.62, -2.54, 0), ('3', 'K', 'passive', 7.62, 0, 180)])])
# C&K PTS645 page B-92, schematic: 1 and 2 are joined, 3 and 4 are joined.
SWITCH = _symbol('PTS645_SMT', 'SW', 'Push button, normally open, four pads', [(_line((-2.54, 0), (2.54, 2.54)), [
    ('1', '1', 'passive', -5.08, 0, 0), ('2', '2', 'passive', -5.08, -5.08, 0), ('3', '3', 'passive', 5.08, 0, 180), ('4', '4', 'passive', 5.08, -5.08, 180)])])
OWN_SYMBOLS = (REGULATOR, ONESHOT, JOIN, SWITCH)


def _drawn_footprint(name: str, about: str, body: tuple, edge: tuple, text_y: float, marks: list[str], pads: list[tuple]) -> bytes:
    """A surface-mount footprint. body, edge: half sizes of the outline and the courtyard; pads: (number, x, y, width, height)."""
    def rect(layer, a, b, width):
        c = [(-a, -b), (a, -b), (a, b), (-a, b)]
        return [f'  (fp_line (start {p[0]:.3f} {p[1]:.3f}) (end {q[0]:.3f} {q[1]:.3f}) (stroke (width {width}) (type solid)) (layer "{layer}"))' for p, q in zip(c, c[1:] + c[:1])]
    text = lambda key, value, at, layer: f'  (property "{key}" "{value}" (at 0 {at:.3f} 0) (layer "{layer}") (effects (font (size 1 1) (thickness 0.15))))'
    out = [f'(footprint "{name}"', '  (version 20260206)', '  (generator "tzdm_sh_library")', '  (generator_version "10.0")', '  (layer "F.Cu")',
           f'  (descr "{about}")', text('Reference', 'REF**', -text_y, 'F.SilkS'),
           text('Value', name, text_y, 'F.Fab'), '  (attr smd)', *rect('F.Fab', *body, 0.1), *rect('F.CrtYd', *edge, 0.05), *marks]
    out += [f'  (pad "{n}" smd rect (at {x:g} {y:g}) (size {w:g} {h:g}) (layers "F.Cu" "F.Mask" "F.Paste"))' for n, x, y, w, h in pads]
    model = f'  (model "${{KIPRJMOD}}/../../shared/lib/{spec.LIB}.3dshapes/{name}.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    return ('\n'.join([*out, '  (embedded_fonts no)', model, ')']) + '\n').encode()


def button_footprint() -> bytes:
    """C&K PTS645 page B-92, PCB layout: pads 9.5 overall and 6.4 inside in X, 5.8 overall and 3.2 inside in Y. Origin on the stem axis."""
    x, y, w, h = (9.5 + 6.4) / 4, (5.8 + 3.2) / 4, (9.5 - 6.4) / 2, (5.8 - 3.2) / 2
    return _drawn_footprint(spec.BUTTON_FP, 'C&K PTS645 surface-mount tact switch, 13 mm stem; stem-axis origin', (3.1, 3.1), (9.5 / 2 + 0.25, 3.1 + 0.25), 4.6,
                            ['  (fp_circle (center 0 0) (end 1.75 0) (stroke (width 0.1) (type solid)) (fill none) (layer "F.Fab"))'],
                            [(n, sx * x, sy * y, w, h) for n, (sx, sy) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1)), 1)])


def header_footprint() -> bytes:
    """XFCN BH254VS-xxP sheet 1/1, P.C.B layout. Origin in the middle; odd pins and the key slot on the left, pin 1 at the top."""
    h = model_geometry.HP
    x, corner = (h['pad_span'] - h['pad_l']) / 2, (-h['width'] / 2, -h['length'] / 2)
    mark = (f'  (fp_line (start {corner[0]:.3f} {corner[1] + 1.27:.3f}) (end {corner[0] + 1.27:.3f} {corner[1]:.3f}) (stroke (width 0.1) (type solid)) (layer "F.Fab"))')
    return _drawn_footprint(spec.HEADER_FP, 'XFCN BH254VS-10P shrouded surface-mount 2x5 header, 2.54 mm; origin in the middle', (h['width'] / 2, h['length'] / 2),
                            (h['pad_span'] / 2 + 0.05, h['length'] / 2 + 0.25), 11.6, [mark],
                            [(2 * row + side + 1, x * (2 * side - 1), (row - 2) * h['pitch'], h['pad_l'], h['pad_w']) for row in range(5) for side in (0, 1)])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def drawn() -> dict[str, bytes]:
    return {BUTTON: button_footprint(), HEADER: header_footprint()} | {k: model_geometry.wrl(fp).encode() for k, fp in DRAWN_WRLS.items()}


def build(checkouts: Path) -> dict[str, bytes]:
    def show(path, repository='tzdm-osc', commit=SOURCE['commit']):
        return subprocess.run(['git', '-C', str(checkouts / repository), 'show', f'{commit}:{path}'], check=True, capture_output=True).stdout
    # file here: (repository, path there)
    home = {f: name for name, other in OTHERS.items() for f in other['files']}
    copied = [f'{spec.LIB}.pretty/{f}.kicad_mod' for f in FOOTPRINTS] + [f'{spec.LIB}.3dshapes/{f}.wrl' for f in IC_WRLS] + [f'packages/{f}.glb' for f in MESHES]
    sources = {SYM: ('tzdm-osc', f'{THERE}/tzdm-osc.kicad_sym')}
    for f in dict.fromkeys([*copied, *home]):
        name = home.get(f, 'tzdm-osc')
        sources[f] = (name, f'{THERE}/{f.replace(spec.LIB, name)}')
    jack_file = f'{spec.LIB}.pretty/{spec.JACK_FP}.kicad_mod'
    sources[jack_file] = ('tzdm-central', JACK['footprint'])
    commits = {'tzdm-central': JACK['commit'], 'tzdm-osc': SOURCE['commit'], **{name: other['commit'] for name, other in OTHERS.items()}}
    raw = {k: show(path, name, commits[name]) for k, (name, path) in sources.items()}
    out = {k: v.replace(sources[k][0].encode(), spec.LIB.encode()) if k.endswith('.kicad_mod') else v for k, v in raw.items()}
    symbols = [block(raw[SYM].decode(), f'(symbol "{name}"').replace('tzdm-osc', spec.LIB) for name in SYMBOLS]
    other_symbols = {}
    for name, other in OTHERS.items():
        path = f'{THERE}/{name}.kicad_sym'
        library = show(path, name, other['commit'])
        symbols += [block(library.decode(), f'(symbol "{symbol}"').replace(name, spec.LIB) for symbol in other['symbols']]
        other_symbols[name] = {'symbols': list(other['symbols']), 'from': path, 'source_sha256': sha(library)}
    jack = show(JACK['symbol'], 'tzdm-central', JACK['commit'])
    symbols += [block(jack.decode(), '(symbol "PJ301CM"').replace('tzdm-central', spec.LIB)]
    other_symbols['tzdm-central'] = {'symbols': ['PJ301CM'], 'from': JACK['symbol'], 'source_sha256': sha(jack)}
    symbols += OWN_SYMBOLS
    out[SYM] = ('(kicad_symbol_lib\n  (version 20241209)\n  (generator "tzdm_sh_library")\n  (generator_version "10.0")\n  '
                + '\n  '.join(symbols) + '\n)\n').encode()
    # Footprints must exist before the models are drawn from them.
    (LIBDIR / BUTTON).parent.mkdir(parents=True, exist_ok=True)
    for k, v in out.items():
        if k.endswith('.kicad_mod'):
            (LIBDIR / k).write_bytes(v)
    (LIBDIR / BUTTON).write_bytes(button_footprint())
    (LIBDIR / HEADER).write_bytes(header_footprint())
    out |= drawn()
    origin = {name: json.loads(show(f'{THERE}/{RECEIPT}', name, commit))['files'] for name, commit in commits.items() if name != 'tzdm-central'}
    receipt = {'source': SOURCE, 'other_sources': {name: {'repository': f'https://github.com/Takazudo/{name}', 'commit': other['commit']} for name, other in OTHERS.items()}
               | {'tzdm-central': {'repository': JACK['repository'], 'commit': JACK['commit']}},
               'files': {}}
    for k, v in sorted(out.items()):
        entry = {'sha256': sha(v)}
        if k in sources:
            change = 'selected symbols, library name; regulator, one-shot, double diode and button symbols drawn by library.py' if k == SYM else 'library name only' if v != raw[k] else 'none'
            name, path = sources[k]
            entry |= {'from': path, 'source_sha256': sha(raw[k]), 'change': change}
            if name != 'tzdm-osc':
                entry['repository'] = f'https://github.com/Takazudo/{name}'
            if k == SYM:
                entry['other_symbols'] = other_symbols
        else:
            entry['generated_by'] = f'hardware/shared/gen/{"library" if k in (BUTTON, HEADER) else "model_geometry"}.py'
        if k.startswith('packages/'):
            entry |= {f: origin[sources[k][0]][k][f] for f in ('fidelity', 'licence', 'step', 'step_sha256')}
        receipt['files'][k] = entry
    return out | {RECEIPT: (json.dumps(receipt, indent=2) + '\n').encode()}


def check() -> list[str]:
    receipt = json.loads((LIBDIR / RECEIPT).read_text())
    problems = [f'{k}: differs from the receipt' for k, v in receipt['files'].items() if sha((LIBDIR / k).read_bytes()) != v['sha256']]
    present = {str(p.relative_to(LIBDIR)) for p in LIBDIR.rglob('*') if p.is_file()}
    problems += [f'{k}: not in the receipt' for k in sorted(present - set(receipt['files']) - {RECEIPT})]
    problems += [f'{k}: differs from its generator' for k, v in drawn().items() if (LIBDIR / k).read_bytes() != v]
    library = (LIBDIR / SYM).read_text()
    problems += [f'{SYM}: a symbol differs from library.py' for symbol in OWN_SYMBOLS if symbol not in library]
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--sources', type=Path)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if not a.check and not a.sources:
        ap.error('--sources DIR is required to rebuild')
    if a.check:
        problems = check()
        if a.sources:
            problems += [f'{k}: differs from a rebuild' for k, v in build(a.sources).items() if (LIBDIR / k).read_bytes() != v]
        for p in problems:
            print('FAIL', p)
        if not problems:
            print('PASS library matches its receipt' + (' and a rebuild from its sources' if a.sources else ''))
        return 1 if problems else 0
    files = build(a.sources)
    for k, v in files.items():
        (LIBDIR / k).parent.mkdir(parents=True, exist_ok=True)
        (LIBDIR / k).write_bytes(v)
    print(f'{len(files)} files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Schematic gate, from KiCad's own ERC and netlist exports.

    python3 verify.py [--mutate]

check_nets() traces the circuit from the jacks and the header with the data sheet pin numbers below, without reading
the specification: it also runs on a board's pad nets. The netlist is then compared with the specification, and every
part with the component inventory. --mutate breaks a copy once per rule and requires the matching finding.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

REPO = HERE.parents[2]
KICAD = '10.0.9'
INVENTORY = REPO / '.claude/skills/component-spec-audit/references/inventory.json'

# Data sheet pins. OPA4197 PW package (TI SBOS737): out, in-, in+ per section; V+ 4, V- 11.
OPA = {'A': ('1', '2', '3'), 'B': ('7', '6', '5'), 'C': ('8', '9', '10'), 'D': ('14', '13', '12')}
OPA_VP, OPA_VM = '4', '11'
CATHODE, ANODE = '1', '2'                           # D_SMA footprint: pad 1 is the cathode band
SERIES = {'low': '1', 'high': '2', 'node': '3'}     # BAV199 (DS30232) and BAT54S (Nexperia): anode, cathode, common
JOIN = {'anodes': ('1', '2'), 'cathode': '3'}       # Nexperia BAV70, SOT23
HEADER = {'-12': ('1', '2'), 'gnd': ('3', '4', '5', '6', '7', '8'), '+12': ('9', '10')}  # Doepfer A-100 10-pin bus
REG = {'out': '1', 'common': ('2', '3', '6', '7'), 'in': '8', 'nc': ('4', '5')}                # TI SLVS010X, D package
SWITCH = {1: ('3', '1', '2'), 2: ('14', '16', '15'), 3: ('11', '9', '10'), 4: ('6', '8', '7')}  # TI SCDS383F, PW: source, select, drain
SWITCH_VDD, SWITCH_VSS, SWITCH_GND, SWITCH_NC = '13', '4', '5', '12'
COMPARATOR = {1: ('1', '2', '3'), 2: ('7', '6', '5')}                                       # TI LM393B, PW: out, in-, in+
COMPARATOR_VP, COMPARATOR_GND = '8', '4'
# TI SCHS166F page 1: 1Q is pin 13 and 2Q is pin 5. The original draft had each Q swapped with its inverse.
ONESHOT = {1: dict(a='1', b='2', reset='3', q='13', nq='4', cx='14', rc='15'), 2: dict(a='9', b='10', reset='11', q='5', nq='12', cx='6', rc='7')}
ONESHOT_VCC, ONESHOT_GND = '16', '8'
BUTTON = {'one': ('1', '2'), 'other': ('3', '4')}   # C&K PTS645 page B-92: 1-2 joined, 3-4 joined
SLIDER = {'low': '1', 'wiper': '2', 'high': '3', 'lamp-a': 'B', 'lamp-k': 'E', 'free': 'L'}   # Bourns PTL data sheet, page 4, Circuit: B (+), E (-), L dummy
OTA = {1: dict(bias='1', diode='2', plus='3', minus='4', out='5', buffer=('7', '8')), 2: dict(bias='16', diode='15', plus='14', minus='13', out='12', buffer=('10', '9'))}
OTA_VP, OTA_VM = '11', '6'                          # TI LM13700, SOIC-16
PAIR = {1: ('2', '1', '6'), 2: ('5', '4', '3')}     # Nexperia BCM857BS: base, emitter, collector
KINDS = {line[4]: kind for kind, line in spec.LINES.items()}
FIELDS = ('MPN', 'Manufacturer', 'LCSC')


def kicad(*args) -> str:
    r = subprocess.run(['kicad-cli', *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f'kicad-cli {" ".join(map(str, args))} failed: {r.stdout}{r.stderr}')
    return r.stdout.strip()


def read_netlist(path: Path):
    """({net name: set of (ref, pin)}, {ref: (MPN, manufacturer, LCSC code, footprint)})."""
    root = ET.parse(path).getroot()
    nets = {n.get('name'): {(x.get('ref'), x.get('pin')) for x in n.iter('node')} for n in root.iter('net')}
    parts = {c.get('ref'): (*(c.findtext(f'fields/field[@name="{f}"]') or '' for f in FIELDS), c.findtext('footprint').split(':')[-1])
             for c in root.iter('comp')}
    return nets, parts


class Trace:
    """Follows nets through parts, and collects findings instead of stopping."""

    def __init__(self, nets, kinds):
        self.nets, self.kinds, self.errors = nets, kinds, []
        self.at = {node: name for name, nodes in nets.items() for node in nodes}

    def need(self, ok, message):
        if not ok:
            self.errors.append(message)
        return ok

    def on(self, net, kind):
        """Pins of one kind of part on a net."""
        return sorted(n for n in self.nets.get(net, ()) if self.kinds.get(n[0]) == kind)

    def through(self, net, kind, label):
        """(reference, net on the other side) of the only two-pin part of this kind on a net."""
        found = self.on(net, kind)
        if not self.need(len(found) == 1, f'{label}: expected one {kind} on {net}, found {[r for r, _ in found]}'):
            return None, None
        ref, pin = found[0]
        return ref, self.at.get((ref, '2' if pin == '1' else '1'))

    def between(self, a, b, kind, label):
        """The only two-pin part of this kind on net a, which must end on net b."""
        ref, end = self.through(a, kind, label)
        self.need(ref is None or end == b, f'{label}: the {kind} on {a} ends on {end}, not {b}')
        return ref

    def members(self, net, want, label):
        self.need(self.nets.get(net, set()) == set(want),
                  f'{label}: {net} holds {sorted(self.nets.get(net, set()) ^ set(want), key=str)} more or less than expected')


def check_nets(variant: str, nets: dict[str, set], kinds: dict[str, str] | None = None) -> list[str]:
    """Findings of the circuit rules on {net name: {(ref, pin)}}, from a schematic or from board pads."""
    kinds = kinds or {ref: KINDS[p['MPN']] for ref, p in spec.placed(variant).items()}
    t = Trace(nets, kinds)
    gnd, vcc, vee = spec.GND, spec.VCC, spec.VEE
    header = [r for r, k in kinds.items() if k == 'header']
    t.need(len(header) == 1, f'expected one header, found {header}')
    rail = {name: {t.at.get((header[0], p)) for p in pins} for name, pins in HEADER.items()}
    t.need(rail['gnd'] == {gnd}, f'header ground pins are on {rail["gnd"]}')
    for name, supply, first, second in (('+12', vcc, ANODE, CATHODE), ('-12', vee, CATHODE, ANODE)):
        if not t.need(len(rail[name]) == 1, f'header {name} V pins are on {rail[name]}'):
            continue
        raw = next(iter(rail[name]))
        ref, middle = t.through(raw, 'schottky', f'{name} V entry')
        if ref is None:
            continue
        t.need(t.at.get((ref, first)) == raw and t.at.get((ref, second)) == middle, f'{name} V entry: {ref} is reversed')
        t.members(raw, [(header[0], p) for p in HEADER[name]] + [(ref, first)], f'{name} V entry')
        fuse, end = t.through(middle, 'fuse', f'{name} V entry')
        t.need(end == supply, f'{name} V entry: the fuse feeds {end}, not {supply}')
        t.members(middle, [(ref, second), (fuse, '1')], f'{name} V entry')
        bulk = [r for r, _ in t.on(supply, '10u') if {t.at.get((r, '1')), t.at.get((r, '2'))} == {supply, gnd}]
        t.need(len(bulk) == 1, f'{supply} has bulk capacitors {bulk}')

    only = lambda kind: next(iter(sorted(r for r, k in kinds.items() if k == kind)))
    amp, reg, switch, comp, shot, button, pot, join, ota, pair, bypass = map(only, (
        'opamp', 'regulator', 'switch', 'comparator', 'oneshot', 'button', 'slider', 'join', 'ota', 'pair', 'lamp-diode'))
    p5 = spec.P5V
    at = lambda ref, pin: t.at.get((ref, pin))
    pins = lambda net, ref: [(ref, p) for p in '12' if at(ref, p) == net]
    is_open = lambda net: net is None or (len(nets[net]) == 1 and net.startswith('unconnected-'))

    def near(net, kind, end, label):
        """A two-pin part from net to end, as a pin list for members()."""
        return pins(net, t.between(net, end, kind, label))

    def several(net, kind, count, end, label):
        """count equal parts from net to end."""
        found = t.on(net, kind)
        ends = {at(r, '2' if p == '1' else '1') for r, p in found}
        t.need(len(found) == count and ends == {end}, f'{label}: {[r for r, _ in found]} end on {sorted(map(str, ends))}, needs {count} x {kind} to {end}')
        return found

    def clamp(net, kind, low, high, label):
        found = [r for r, p in t.on(net, kind) if p == SERIES['node']]
        if not t.need(len(found) == 1, f'{label}: no {kind} clamp on {net}'):
            return []
        have = (at(found[0], SERIES['low']), at(found[0], SERIES['high']))
        t.need(have == (low, high), f'{label}: the clamp goes to {have}')
        return [(found[0], SERIES['node'])]

    def section(name, chip, table, pin, net):
        found = [n for n, row in table.items() if at(chip, row[pin]) == net]
        t.need(len(found) == 1, f'{name}: {net} meets {chip} sections {found}, needs one')
        return found[0] if found else next(iter(table))

    # +5 V: VCC, 100 ohm, regulator. The control sheet and the speed of SLEW use it.
    feed = at(reg, REG['in'])
    r_feed, end = t.through(vcc, '100', '+5 V supply')
    t.need(end == feed, f'+5 V supply: the filter feeds {end}, not {reg} pin {REG["in"]}')
    t.members(feed, [(reg, REG['in']), *pins(feed, r_feed), *near(feed, '1u', gnd, '+5 V supply, regulator input')], '+5 V supply, regulator input')
    t.need(at(reg, REG['out']) == p5, f'+5 V supply: {reg} pin {REG["out"]} is on {at(reg, REG["out"])}')
    for pin in REG['common']:
        t.need(at(reg, pin) == gnd, f'+5 V supply: {reg} pin {pin} is on {at(reg, pin)}')
    five = [(reg, REG['out']), *near(p5, '10u', gnd, '+5 V supply, output'), *near(p5, '100n', gnd, '+5 V decoupling of the one-shot'), (shot, ONESHOT_VCC)]

    # Jacks
    for jack in spec.JACKS:
        t.need(at(jack, 'S') == gnd, f'{jack}: sleeve is on {at(jack, "S")}')
    for jack in ('J1', 'J2'):
        t.need(at(jack, 'TN') == gnd, f'{jack}: switch contact is on {at(jack, "TN")}, an open input must read 0 V')
    t.need(is_open(at('J3', 'TN')), f'J3: switch contact is on {at("J3", "TN")}')

    # TRIG: 100k load, 100k series, clamp to GND and VCC, comparator with hysteresis
    tip = at('J1', 'T')
    loads = {at(r, '2' if p == '1' else '1'): (r, p) for r, p in t.on(tip, '100k')}
    t.need(len(t.on(tip, '100k')) == 2 and gnd in loads, f'TRIG: the 100k resistors at the jack end on {sorted(map(str, loads))}')
    t.members(tip, [('J1', 'T'), *t.on(tip, '100k')], 'TRIG tip')
    plus = next((n for n in loads if n != gnd), None)
    half = section('TRIG', comp, COMPARATOR, 2, plus)
    gate, ref = (at(comp, COMPARATOR[half][n]) for n in (0, 1))
    series = [n for n in t.on(plus, '100k')]
    t.members(plus, [*series, *clamp(plus, 'clamp-schottky', gnd, vcc, 'TRIG'), (comp, COMPARATOR[half][2]), *near(plus, '1M', gate, 'TRIG hysteresis')], 'TRIG comparator input')
    spare = COMPARATOR[3 - half]
    t.members(ref, [(comp, COMPARATOR[half][1]), *near(ref, '20k', p5, 'TRIG threshold'), *near(ref, '10k', gnd, 'TRIG threshold'),
                    *near(ref, '100n', gnd, 'TRIG threshold filter'), (comp, spare[1])], 'TRIG threshold')
    t.need(at(comp, spare[2]) == gnd and is_open(at(comp, spare[0])), f'spare comparator: output on {at(comp, spare[0])}, inputs on {at(comp, spare[1])} and {at(comp, spare[2])}')
    t.need(at(comp, COMPARATOR_VP) == vcc and at(comp, COMPARATOR_GND) == gnd, f'{comp} supply pins are wrong')
    first = section('one-shot, TRIG', shot, {n: (h['b'],) for n, h in ONESHOT.items()}, 0, gate)
    second = 3 - first
    pull = near(gate, '4.7k', p5, 'comparator pull-up to +5 V')
    t.members(gate, [(comp, COMPARATOR[half][0]), *pull, *t.on(gate, '1M'), (shot, ONESHOT[first]['b'])], 'comparator output')

    # SAMPLE button: +5 V, contact, 1k, 100k and 100n to ground
    sides = [{at(button, p) for p in pair} for pair in BUTTON.values()]
    t.need(sides[0] == {p5}, f'button: pads {BUTTON["one"]} are on {sides[0]}, need +5 V')
    contact, node = next(iter(sides[1])), at(shot, ONESHOT[second]['b'])
    t.members(contact, [*((button, p) for p in BUTTON['other']), *near(contact, '1k', node, 'button charge')], 'button contact')
    t.members(node, [*t.on(node, '1k'), *near(node, '100k', gnd, 'button discharge'), *near(node, '100n', gnd, 'button debounce'), (shot, ONESHOT[second]['b'])], 'button input of the one-shot')

    # One-shot: both halves, joined by the double diode
    out = at(join, JOIN['cathode'])
    t.need(at(shot, ONESHOT_VCC) == p5 and at(shot, ONESHOT_GND) == gnd, f'{shot} supply pins are wrong')
    for n, name in ((first, 'TRIG'), (second, 'button')):
        h = ONESHOT[n]
        t.need(at(shot, h['a']) == gnd, f'one-shot, {name}: the A input pin {h["a"]} is on {at(shot, h["a"])}, not {gnd}')
        t.need(at(shot, h['reset']) == p5, f'one-shot, {name}: the reset pin {h["reset"]} is on {at(shot, h["reset"])}, not {p5}')
        t.need(is_open(at(shot, h['nq'])), f'one-shot, {name}: the inverted output pin {h["nq"]} is on {at(shot, h["nq"])}')
        pulse, cx, rc = (at(shot, h[k]) for k in ('q', 'cx', 'rc'))
        anode = [(join, p) for p in JOIN['anodes'] if at(join, p) == pulse]
        t.need(len(anode) == 1, f'one-shot, {name}: output pin {h["q"]} is on {pulse}, which is not one anode of {join}')
        t.members(pulse, [(shot, h['q']), *anode], f'one-shot, {name}: pulse')
        t.members(cx, [(shot, h['cx']), *near(cx, '10n', rc, f'one-shot, {name}: timing capacitor')], f'one-shot, {name}: CX')
        resistor = near(rc, '37.4k', p5, f'one-shot, {name}: timing resistor')
        t.members(rc, [(shot, h['rc']), *t.on(rc, '10n'), *resistor], f'one-shot, {name}: RXCX')
    channel = section('sample pulse', switch, SWITCH, 1, out)
    t.members(out, [(join, JOIN['cathode']), *near(out, '10k', gnd, 'sample pulse pull-down'), (switch, SWITCH[channel][1])], 'sample pulse')
    t.members(p5, [*five, *t.on(p5, '20k'), *t.on(p5, '4.7k'), *t.on(p5, '37.4k'), *((button, p) for p in BUTTON['one']),
                   *((shot, ONESHOT[n]['reset']) for n in (1, 2)), *((pair, PAIR[n][1]) for n in PAIR), *t.on(p5, '12.1k')], '+5 V')

    # IN: 1M at the jack, 4.7k, clamp to the rails, follower
    tip = at('J2', 'T')
    r_in, plus = t.through(tip, '4.7k', 'IN')
    t.members(tip, [('J2', 'T'), *near(tip, '1M', gnd, 'IN load'), *pins(tip, r_in)], 'IN tip')
    used = {}

    def amplifier(name, net):
        s = section(name, amp, OPA, 2, net)
        t.need(s not in used, f'{name} shares an op amp section with {used.get(s)}')
        used[s] = name
        o, i, p = OPA[s]
        return at(amp, o), at(amp, i), [(amp, o), (amp, i)], (amp, p)
    drive, sense, follower, plus_pin = amplifier('IN', plus)
    t.need(drive == sense, f'IN: the first amplifier is not a follower: {drive}, {sense}')
    t.members(plus, [*pins(plus, r_in), *clamp(plus, 'clamp', vee, vcc, 'IN'), plus_pin], 'IN amplifier input')
    r_limit, source = t.through(drive, '750', 'switch current limit')
    t.members(drive, [*follower, *pins(drive, r_limit)], 'IN amplifier output')

    # Switch: spare channels on ground, hold capacitors on the drain
    s, _, d = SWITCH[channel]
    t.members(source, [*pins(source, r_limit), (switch, s)], 'switch source')
    for n in set(SWITCH) - {channel}:
        t.need({at(switch, p) for p in SWITCH[n]} == {gnd}, f'spare switch channel {n} is on {[at(switch, p) for p in SWITCH[n]]}')
    supply = [at(switch, p) for p in (SWITCH_VDD, SWITCH_VSS, SWITCH_GND)]
    t.need(supply == [vcc, vee, gnd], f'{switch} supply pins are on {supply}')
    hold = at(switch, d)
    held, sense, follower, plus_pin = amplifier('HOLD', hold)
    t.need(held == sense, f'HOLD: the amplifier is not a follower: {held}, {sense}')
    t.members(hold, [(switch, d), *several(hold, '10n', 2, gnd, 'HOLD'), plus_pin], 'HOLD')

    # SLEW: the steering amplifier compares the held value with the output of the transconductance amplifier, whose current charges 100n
    steer, move, _, plus_pin = amplifier('SLEW steering', held)
    steer_out, steer_minus = next(((amp, o), (amp, i)) for o, i, p in OPA.values() if (amp, p) == plus_pin)
    t.members(held, [*follower, plus_pin], 'HOLD follower output, which is the guard')
    h = OTA[section('SLEW current', ota, {n: (o['out'],) for n, o in OTA.items()}, 0, move)]
    other = next(o for o in OTA.values() if o is not h)
    own = {name: (ota, h[name]) for name in ('bias', 'plus', 'minus', 'out')}
    r_loop, middle = t.through(move, '1k', 'SLEW loop stability')
    t.members(move, [steer_minus, own['out'], *pins(move, r_loop)], 'SLEW current')
    r_low, slew = t.through(middle, '750', 'SLEW loop stability')
    t.members(middle, [*t.on(middle, '1k'), *pins(middle, r_low)], 'SLEW loop stability, middle')
    drive, sense, _, plus_pin = amplifier('OUT', slew)
    t.members(slew, [*t.on(slew, '750'), *near(slew, '100n-c0g', gnd, 'SLEW'), plus_pin], 'SLEW')
    steered = at(ota, h['plus'])
    t.members(steer, [steer_out, *near(steer, '130k', steered, 'SLEW steering')], 'SLEW steering output')
    t.members(steered, [own['plus'], *t.on(steered, '130k'), *near(steered, '470', gnd, 'SLEW steering')], 'SLEW steering divider')
    balance = at(ota, h['minus'])
    t.members(balance, [own['minus'], *near(balance, '470', gnd, 'SLEW steering, balance')], 'SLEW steering, balance')

    # SLEW speed: matched PNP pair on +5 V, slider between the reference base and a divider to +5 V
    speed = at(ota, h['bias'])
    low, wiper, high = (at(pot, SLIDER[k]) for k in ('low', 'wiper', 'high'))
    out_half = section('SLEW speed', pair, PAIR, 2, speed)
    ref_half = 3 - out_half
    t.members(speed, [own['bias'], (pair, PAIR[out_half][2])], 'SLEW speed current')
    for n in PAIR:
        t.need(at(pair, PAIR[n][1]) == p5, f'SLEW speed: emitter {n} is on {at(pair, PAIR[n][1])}')
    t.members(low, [(pair, PAIR[ref_half][0]), (pair, PAIR[ref_half][2]), *near(low, '5.6k', gnd, 'SLEW speed, reference'), (pot, SLIDER['low']),
                    *near(low, '10k', high, 'SLEW range')], 'SLEW slider, lower end is the fastest')
    t.members(high, [(pot, SLIDER['high']), *t.on(high, '10k'), *near(high, '12.1k', p5, 'SLEW range')], 'SLEW slider, upper end')
    t.members(wiper, [(pot, SLIDER['wiper']), (pair, PAIR[out_half][0])], 'SLEW slider, wiper')

    # Lamp in the slider: the other half turns the voltage at OUT into a current
    lamp, level, limit = at(ota, other['out']), at(ota, other['plus']), at(ota, other['bias'])
    t.need(at(ota, other['minus']) == gnd, f'lamp: the inverting input is on {at(ota, other["minus"])}')
    t.need(at(pot, SLIDER['lamp-a']) == lamp and at(pot, SLIDER['lamp-k']) == gnd, 'lamp: the lamp is not between the current output and ground')
    t.need(is_open(at(pot, SLIDER['free'])), 'SLEW slider: the dummy pin L is connected')
    t.members(lamp, [(ota, other['out']), (pot, SLIDER['lamp-a']), (bypass, SERIES['high']), (bypass, SERIES['node'])], 'lamp')
    t.need(at(bypass, SERIES['low']) == gnd, f'lamp: the reverse diode is on {at(bypass, SERIES["low"])}')
    t.members(level, [(ota, other['plus']), *near(level, '100k', at('J3', 'T'), 'lamp level'), *near(level, '1k', gnd, 'lamp level')], 'lamp level')
    t.members(limit, [(ota, other['bias']), *near(limit, '20k', vcc, 'lamp current limit')], 'lamp current limit')
    t.need(all(is_open(at(ota, p)) for o in OTA.values() for p in (o['diode'], *o['buffer'])), f'{ota}: a diode or buffer pin is connected')
    t.need(at(ota, OTA_VP) == vcc and at(ota, OTA_VM) == vee, f'{ota} supply pins are wrong')

    # OUT: 1k inside the loop, 10k from the jack, 1n compensation
    tip = at('J3', 'T')
    output = next(p for p in ((amp, OPA[n][0]) for n, name in used.items() if name == 'OUT'))
    t.members(drive, [output, *near(drive, '1k-1206', tip, 'OUT short protection'), *near(drive, '1n', sense, 'OUT compensation')], 'OUT amplifier output')
    t.members(tip, [('J3', 'T'), *t.on(tip, '1k-1206'), *near(tip, '10k', sense, 'OUT feedback from the jack'), *t.on(tip, '100k')], 'OUT tip')
    minus = next((amp, OPA[n][1]) for n, name in used.items() if name == 'OUT')
    t.members(sense, [minus, *t.on(sense, '10k'), *t.on(sense, '1n')], 'OUT inverting input')

    # Spare amplifier and supplies
    for n in set(OPA) - set(used):
        o, i, p = OPA[n]
        t.need(at(amp, p) == gnd and at(amp, o) == at(amp, i), f'spare amplifier {n}: input on {at(amp, p)}, output {at(amp, o)}, inverting input {at(amp, i)}')
        t.members(at(amp, o), [(amp, o), (amp, i)], f'spare amplifier {n}')
    t.need(at(amp, OPA_VP) == vcc and at(amp, OPA_VM) == vee, f'{amp} supply pins are wrong')
    for net, count in ((vcc, 4), (vee, 3)):
        n = sum(1 for r, _ in t.on(net, '100n') if gnd in (at(r, '1'), at(r, '2')))
        t.need(n == count, f'{net} has {n} decoupling capacitors, needs {count}')
    passive = lambda net, *names: [n for n in nets.get(net, ()) if kinds.get(n[0]) in ('fuse', '10u', '100n', *names)]
    t.members(vee, [*passive(vee), (amp, OPA_VM), (ota, OTA_VM), (switch, SWITCH_VSS), *((r, SERIES['low']) for r, k in kinds.items() if k == 'clamp')], 'VEE')
    t.members(vcc, [*passive(vcc, '100', '20k'), (amp, OPA_VP), (ota, OTA_VP), (switch, SWITCH_VDD), (comp, COMPARATOR_VP),
                    *((r, SERIES['high']) for r, k in kinds.items() if k in ('clamp', 'clamp-schottky'))], 'VCC')
    return [f'{variant}: {e}' for e in t.errors]


def inventory(variant: str) -> dict[str, tuple]:
    out = {}
    for line in json.loads(INVENTORY.read_text())['lines']:
        out |= {p['refdes']: (line['mpn'], line['manufacturer'], line['lcsc']) for p in line['placements'] if p['board'] == variant and not p['dnp']}
    return out


def check(root: Path, variant: str, erc=True) -> list[str]:
    sch = root / 'hardware' / variant / 'cad' / f'{variant}.kicad_sch'
    errors = []
    with tempfile.TemporaryDirectory() as d:
        if erc:
            kicad('sch', 'erc', '--severity-all', '--format', 'json', '-o', f'{d}/erc.json', sch)
            report = json.loads(Path(f'{d}/erc.json').read_text())
            errors += [f'{variant}: ERC {v["type"]}: {v["description"]}' for s in report['sheets'] for v in s['violations']]
        kicad('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', f'{d}/net.xml', sch)
        nets, parts = read_netlist(Path(f'{d}/net.xml'))
    unknown = {r: p[0] for r, p in parts.items() if p[0] not in KINDS}
    if unknown:
        return errors + [f'{variant}: unknown parts {unknown}']
    errors += check_nets(variant, nets, {r: KINDS[p[0]] for r, p in parts.items()})
    at = {node: name for name, nodes in nets.items() for node in nodes}
    for pin, want in spec.nets(variant).items():
        have = at.pop(pin, None)
        if have != want and not (want is None and (have or '').startswith('unconnected-')):
            errors.append(f'{variant}: {pin} is on {have}, the specification says {want}')
    errors += [f'{variant}: unexpected pin {pin}' for pin in at]
    if (want := {r: (p['MPN'], p['Manufacturer'], p['LCSC'], p['footprint']) for r, p in spec.placed(variant).items()}) != parts:
        errors.append(f'{variant}: parts differ from the specification: {sorted(set(parts.items()) ^ set(want.items()))}')
    have = {r: p[:3] for r, p in parts.items()}
    if (listed := inventory(variant)) != have:
        errors.append(f'{variant}: parts differ from the inventory: {sorted(set(have.items()) ^ set(listed.items()))}')
    return errors


def move(node, net):
    """Mutation: put one pin on another net. Nets are named by one of their pins."""
    def change(nets):
        target = next(k for k, v in nets.items() if net in v or k == net)
        for nodes in nets.values():
            nodes.discard(node)
        nets[target].add(node)
    return change


def swap(ref):
    def change(nets):
        a, b = (next(k for k, v in nets.items() if (ref, p) in v) for p in '12')
        nets[a].remove((ref, '1')), nets[b].remove((ref, '2')), nets[a].add((ref, '2')), nets[b].add((ref, '1'))
    return change


def join(a, b):
    def change(nets):
        x, y = (next(k for k, v in nets.items() if n in v) for n in (a, b))
        nets[x] |= nets.pop(y)
    return change


def exchange(a, b):
    """Two pins trade their nets."""
    def change(nets):
        x, y = (next(k for k, v in nets.items() if n in v) for n in (a, b))
        nets[x].remove(a), nets[y].remove(b), nets[x].add(b), nets[y].add(a)
    return change


# rule: (expected finding, change to the netlist)
MUTATIONS = {
    'swapped one-shot outputs, as in the original draft': (r'inverted output pin 4 is on', exchange(('U5', '13'), ('U5', '4'))),
    'swapped button pulse outputs': (r'inverted output pin 12 is on', exchange(('U5', '5'), ('U5', '12'))),
    'an A input off ground': (r'A input pin 1 is on', move(('U5', '1'), 'VCC')),
    'the other A input off ground': (r'A input pin 9 is on', move(('U5', '9'), ('U5', '16'))),
    'a reset on ground': (r'reset pin 11 is on', move(('U5', '11'), 'GND')),
    'swapped timing pins': (r'timing resistor', exchange(('U5', '14'), ('U5', '15'))),
    'the button on the TRIG half': (r'TRIG|button', join(('U5', '2'), ('U5', '10'))),
    'swapped diode pins': (r'one-shot|sample pulse', exchange(('D5', '1'), ('D5', '3'))),
    'the comparator pulled up to VCC': (r'comparator pull-up to \+5 V: the 4.7k', move(('R11', '1'), 'VCC')),
    'swapped comparator inputs': (r'TRIG', exchange(('U4', '2'), ('U4', '3'))),
    'a spare comparator input open': (r'spare comparator', move(('U4', '5'), ('U4', '7'))),
    'no hysteresis': (r'TRIG hysteresis', move(('R10', '1'), 'GND')),
    'a TRIG clamp to VEE': (r'TRIG: the clamp goes to', move(('D4', '1'), 'VEE')),
    'an IN clamp without VEE': (r'IN: the clamp goes to', move(('D3', '1'), 'GND')),
    'a button on ground': (r'button: pads', lambda n: (move(('SW1', '1'), 'GND')(n), move(('SW1', '2'), 'GND')(n))),
    'a button across joined pads': (r'button', exchange(('SW1', '2'), ('SW1', '3'))),
    'something else on the hold node': (r'HOLD: .*holds', move(('R18', '1'), ('C9', '1'))),
    'one hold capacitor': (r'HOLD: .*needs 2 x 10n', move(('C10', '1'), 'GND')),
    'the hold capacitors on the switch source': (r'switch source|HOLD', exchange(('U3', '2'), ('U3', '3'))),
    'no switch current limit': (r'switch current limit|IN amplifier output', join(('R4', '1'), ('R4', '2'))),
    'a spare switch channel off ground': (r'spare switch channel 3', move(('U3', '10'), ('U3', '3'))),
    'a floating spare select': (r'spare switch channel 4', move(('U3', '8'), ('U3', '1'))),
    'a hold amplifier with gain': (r'HOLD: the amplifier is not a follower', move(('U2', '6'), 'GND')),
    'a steering amplifier with swapped inputs': (r'SLEW steering|guard', exchange(('U2', '12'), ('U2', '13'))),
    'swapped inputs of the current source': (r'SLEW steering', exchange(('U6', '3'), ('U6', '4'))),
    'SLEW fastest at the wrong end': (r'SLEW slider, lower end is the fastest', exchange(('RV1', '1'), ('RV1', '3'))),
    'an open slider end': (r'SLEW slider, upper end', move(('RV1', '3'), ('U5', '4'))),
    'a transistor pair off +5 V': (r'SLEW speed: emitter', move(('Q1', '4'), ('U2', '4'))),
    'the SLEW capacitor before the loop resistors': (r'SLEW', move(('C11', '1'), ('R5', '1'))),
    'a reversed lamp': (r'lamp: the lamp is not between', exchange(('RV1', 'B'), ('RV1', 'E'))),
    'a lamp on the dummy pin L': (r'lamp: the lamp is not between', exchange(('RV1', 'B'), ('RV1', 'L'))),
    'a reversed lamp diode': (r'lamp', exchange(('D6', '1'), ('D6', '2'))),
    'swapped LM13700 supplies': (r'U6 supply pins are wrong', exchange(('U6', '11'), ('U6', '6'))),
    'OUT feedback before the 1k': (r'OUT feedback from the jack', move(('R7', '1'), ('U2', '8'))),
    '+5 V from VCC': (r'\+5 V', join(('U1', '1'), ('U2', '4'))),
    '+5 V used in the signal path': (r'\+5 V: \+5V holds', move(('R2', '2'), ('U1', '1'))),
    'swapped regulator pins': (r'U1 pin 1 is on', exchange(('U1', '1'), ('U1', '8'))),
    'a reversed Schottky on +12 V': (r'\+12 V entry: D1 is reversed', swap('D1')),
    'a reversed Schottky on -12 V': (r'-12 V entry: D2 is reversed', swap('D2')),
    'swapped header rails': (r'entry: D[12] is reversed', lambda n: (exchange(('P1', '1'), ('P1', '9'))(n), exchange(('P1', '2'), ('P1', '10'))(n))),
    'a header ground pin on a rail': (r'header ground pins', move(('P1', '3'), ('P1', '1'))),
    'swapped op amp supplies': (r'U2 supply pins are wrong', exchange(('U2', '4'), ('U2', '11'))),
    'swapped switch supplies': (r'U3 supply pins are on', exchange(('U3', '13'), ('U3', '4'))),
    'an open TRIG switch contact': (r'J1: switch contact is on', move(('J1', 'TN'), ('U5', '4'))),
    'a connected OUT switch contact': (r'J3: switch contact is on', move(('J3', 'TN'), 'GND')),
    'a sleeve off ground': (r'J2: sleeve is on', move(('J2', 'S'), ('J2', 'T'))),
    'a missing decoupling capacitor': (r'VEE has 2 decoupling', move(('C8', '2'), 'GND')),
}


def mutate() -> int:
    variant = spec.VARIANT
    clean: dict[str, set] = {}
    for pin, net in spec.nets(variant).items():
        clean.setdefault(net or f'unconnected-({pin[0]}-{pin[1]})', set()).add(pin)
    assert not check_nets(variant, clean)
    for label, (pattern, change) in MUTATIONS.items():
        nets = {k: set(v) for k, v in clean.items()}
        change(nets)
        found = [e for e in check_nets(variant, nets) if re.search(pattern, e)]
        if not found:
            print(f'FAIL accepts {label}: {check_nets(variant, nets)}')
            return 1
        print(f'PASS rejects {label}: {found[0]}')
    # The same rules on edited schematic files, to prove that the KiCad export path reaches them.
    files = {
        'a schematic with an open net': (r'HOLD', 'signal', '(label "HOLD"', '(label "OPEN"', 0),
        'a schematic with another resistor': (r'differ from the inventory', 'signal', '"RC1206FR-071KL"', '"RC0603FR-0710KL"', 0),
    }
    for label, (pattern, sheet, old, new, nth) in files.items():
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(REPO / 'hardware', Path(d) / 'hardware', ignore=shutil.ignore_patterns('fab', 'assembly', 'drawings', '*.glb'))
            path = Path(d) / f'hardware/shared/{sheet}.kicad_sch'
            pieces = path.read_text().split(old)
            path.write_text(old.join(pieces[:nth + 1]) + new + old.join(pieces[nth + 1:]))
            found = [e for e in check(Path(d), variant, erc=False) if re.search(pattern, e)]
        if not found:
            print(f'FAIL accepts {label}')
            return 1
        print(f'PASS rejects {label}: {found[0][:160]}')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--mutate', action='store_true')
    a = ap.parse_args()
    if (v := kicad('version')) != KICAD:
        raise SystemExit(f'requires KiCad {KICAD}, found {v}')
    with ThreadPoolExecutor() as pool:
        errors = [e for found in pool.map(lambda v: check(REPO, v), spec.VARIANTS) for e in found]
    for e in errors:
        print('FAIL', e)
    if errors:
        return 1
    print('PASS schematic: ERC empty, circuit rules, specification and inventory agree')
    return mutate() if a.mutate else 0


if __name__ == '__main__':
    raise SystemExit(main())

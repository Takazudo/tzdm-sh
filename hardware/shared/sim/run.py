#!/usr/bin/env python3
"""Simulate and calculate the sample and hold, and write results.json.

    python3 hardware/shared/sim/run.py            # fetch the TI model if needed, run every gate, write results.json
    python3 hardware/shared/sim/run.py --check    # offline: the recorded results belong to the current circuit

ngspice runs two decks that are built from gen/spec.py: the signal path with the TI op amp model and a simple switch model,
and the control path up to the inputs of the one-shot. The one-shot is a rule in Python with the thresholds and the pulse
width of its data sheet. TI's licence does not allow redistribution, so the op amp model stays in the git-ignored cache and
only its URL and hashes are recorded here. Needs ngspice 42.
"""
from __future__ import annotations

import argparse
import cmath
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent / 'gen'), str(HERE)]
import spec  # noqa: E402
from verify import BUTTON, COMPARATOR, ONESHOT, OPA, OPA_VM, OPA_VP, REG, SERIES, SWITCH  # noqa: E402

RESULTS = HERE / 'results.json'
CACHE = ROOT / '.circuit-cache/models/SBOMA34'
MODEL = {'part': 'OPA4197IPWR (the model covers OPAx197)', 'title': 'TI OPAx197 PSpice Model (Rev. D), Final 1.3',
         'url': 'https://www.ti.com/lit/zip/SBOMA34',
         'zip_sha256': '9e55fcaa23d54cee025dda3fa9872b11c41c531f82e0802c2b93d51e943666e5',
         'file': 'OPAx197.LIB', 'file_sha256': 'fc5b020e63346e511bd808bf41c856b0150b000bcf8a41fe00eeececb1f422a5'}
# The model's noise generators have zero DC, AC and transient output but stall ngspice's operating point search.
NOISE = re.compile(r'(?s)\.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0\.1 GLF=0\.1352 RNV=35\.8\n.*?\.ENDS  VNSE_OPAx197')
NOISELESS = '.SUBCKT VNSE_OPAx197 1 2 PARAMS: FLW=0.1 GLF=0.1352 RNV=35.8\nVNOISELESS 1 2 0\n.ENDS  VNSE_OPAx197'

# OPA4197 limits at 25 C (SBOS737C). IB_TYP and IB_MAX are the PW package row.
VOS_MAX, IB_TYP, IB_MAX, CMRR_MIN = 100e-6, 5e-12, 20e-12, 1e-6
SWING, IQ_MAX = 0.5, 4 * 1.5e-3
FUSE_R = 4.5                              # 1206L016 R1max, one hour after reflow or a trip
R_1206_W = 0.25                           # RC1206 rating at 70 C
# TMUX6112 (SCDS383F). The +/-12 V peak of Figure 6-1 is 185 ohm typical; the +/-15 V table has a maximum of 1.14 times the typical value.
RON_MAX, RON_MIN = 211.0, 75.0            # the minimum is Figure 6-3 at -40 C
SWITCH_A = 25e-3                          # recommended channel current
ID_OFF = {'typical, 25 C': 5e-12, 'limit, 25 C': 20e-12, 'limit, 85 C': 140e-12}
CDS_OFF = 0.36e-12                        # from -85 dB off isolation at 1 MHz into 50 ohm parallel to 50 ohm
QINJ_FLAT, QINJ_WIDE = 1.0e-12, 4.4e-12   # largest reading of Figure 6-7 (hold on the drain) and Figure 6-8 (hold on the source)
SEL_HIGH = 2.0
CLAMP_LEAK = 5e-9                         # BAV199 at 25 C, 75 V
CAP_OHM = 10e9                            # C0G below 47 nF: insulation resistance limit at 25 C and the rated 50 V
# CD74HC221 (SCHS166F). Width = K x R x C. The table gives +/-10 % around 0.7 at 10 kohm and 0.1 uF. Figure 6 has four curves without
# names; between 4.75 and 5.25 V they read 0.64 to 0.80, so the range below takes the whole figure and adds the table's 10 %.
K_NOMINAL, K_RANGE = 0.7, (0.64 * 0.9, 0.795 * 1.1)
R_TOL, C_TOL = 0.01, 0.05
VIH, VIL = 0.7, 0.3                       # guaranteed input levels, share of the supply
VOH_DROP = 0.1 + 0.855                    # VOH at light load and the BAV70 forward voltage limit at 10 mA
REG_A, REG_MIN_IN, REG_THETA = 6e-3, 7.0, 115          # UA78L05: bias current maximum, recommended minimum input, SOIC-8 K/W
BAT54_A, LM393_LOW = 200e-3, -0.3         # clamp rating; lowest allowed comparator input
CABLES = (0, 100e-12, 330e-12, 1e-9, 3.3e-9, 10e-9)
POT, POT_TOL = 1e6, 0.3                   # Alpha RV09AF 1 Mohm: +/-30 %, 5 ohm or less left at the end stop
SETTINGS = {'minimum': 0.0, 'maximum': POT, 'maximum, pot +30 %': POT * (1 + POT_TOL)}
PULSE_AT = 1e-3
MODELS = ('diodes.lib', 'run.py')


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def circuit_digest() -> str:
    """Hash of everything the results are built from: values, nets, models and this script."""
    parts = {r: p['value'] for r, p in spec.placed().items()}
    nets = sorted((r, p, n or '') for (r, p), n in spec.nets().items())
    return sha(json.dumps([parts, nets, MODEL['file_sha256'], *(sha((HERE / f).read_bytes()) for f in MODELS)]).encode())


def model() -> Path:
    zipped = CACHE / 'SBOMA34.zip'
    if not zipped.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(MODEL['url'], headers={'User-Agent': 'Mozilla/5.0'})
        data = urllib.request.urlopen(request, timeout=60).read()
        if sha(data) == MODEL['zip_sha256']:
            zipped.write_bytes(data)
    else:
        data = zipped.read_bytes()
    if sha(data) != MODEL['zip_sha256']:
        raise SystemExit('NOT RUN: the TI model archive differs from the recorded hash; review the new revision')
    text = zipfile.ZipFile(io.BytesIO(data)).read(MODEL['file'])
    if sha(text) != MODEL['file_sha256']:
        raise SystemExit('NOT RUN: the TI model file differs from the recorded hash')
    patched, count = NOISE.subn(NOISELESS, text.decode('latin-1').replace('\r\n', '\n'))
    if count != 1:
        raise SystemExit('NOT RUN: the noise generator patch does not apply')
    out = CACHE / 'patched.lib'
    out.write_text(patched, encoding='latin-1')
    return out


def node(net: str | None) -> str:
    return '0' if net == spec.GND else re.sub(r'\W+', '_', net or 'nc').strip('_').lower()


def value(text: str) -> float:
    number, unit = re.match(r'([\d.]+)([pnukM]?)', text).groups()
    return float(number) * {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'k': 1e3, 'M': 1e6, '': 1}[unit]


VALUES = {ref: value(p['value']) for ref, p in spec.placed().items() if ref[0] in 'RC' and ref[1].isdigit()}
AT = {pin: node(net) for pin, net in spec.nets().items()}
IN, IN_BUF, HOLD, HELD, SLEW, OUT = AT['J2', 'T'], AT['U2', '1'], AT['U3', '2'], AT['U2', '7'], AT['RV1', '2'], AT['J3', 'T']
DRIVES = {'IN': ('1', IN_BUF), 'HOLD': ('7', HELD), 'OUT': ('8', AT['U2', '8'])}


def signal_deck(library: Path, control: str, vin='DC 0', gate='DC 0', rail=12.0, ron=RON_MAX, pot=0.0, load=(100e3, 0), loop=None, extra=()) -> str:
    """The signal and power sheets. gate: voltage at SEL1; load: (ohm, farad) at OUT; loop: amplifier that gets the loop-gain injection sources."""
    lines = ['* tzdm-sh signal path', f'.include "{library}"', f'.include "{HERE / "diodes.lib"}"',
             # Gear: trapezoidal integration collapses on the model's 1 F internal nodes (found in tzdm-ao).
             '.options method=gear abstol=1e-12', f'.model S_TMUX SW (VT={SEL_HIGH / 2:g} VH=0.1 RON={ron:g} ROFF=1e15)',
             f'VIN {IN} 0 {vin}', f'VSEL {AT["U3", "1"]} 0 {gate}', f'RLOAD {OUT} 0 {load[0]:g}', *extra]
    if load[1]:
        lines.append(f'CLOAD {OUT} 0 {load[1]:g}')
    for ref, p in spec.placed().items():
        kind, at = p['MPN'], lambda pin: AT[ref, pin]
        if p['sheet'] not in ('signal', 'power') or kind == 'WQP518MA':
            continue
        if ref == 'P1':
            lines += [f'VRAIL{pin} {at(pin)} 0 DC {dc}' for pin, dc in (('9', rail), ('1', -rail))]
        elif kind == 'TMUX6112PWR':
            s, sel, d = (at(pin) for pin in SWITCH[1])
            lines += [f'S1 {s} {d} {sel} 0 S_TMUX', f'CDS {s} {d} {CDS_OFF:g}']
        elif kind == 'OPA4197IPWR':
            for s, (o, i, q) in OPA.items():
                own = f'{at(o)}_amp' if loop and o == DRIVES[loop][0] else None
                # Seen from the output, the follower's own feedback must also start behind the injection point.
                lines.append(f'X{s} {at(q)} {at(i)} {at(OPA_VP)} {at(OPA_VM)} {own or at(o)} OPAx197')
                if own:
                    lines += [f'VINJ {own} {at(o)} DC 0 AC 1', f'IINJ 0 {at(o)} DC 0 AC 0']
        elif kind == 'BAV199-7-F':
            low, high, mid = (at(SERIES[k]) for k in ('low', 'high', 'node'))
            lines += [f'X{ref}L {low} {mid} BAV199_LEAK', f'X{ref}H {mid} {high} BAV199_LEAK']
        elif kind == 'SS14-E3/61T':
            lines.append(f'D{ref} {at("2")} {at("1")} D_SS14_TYP')
        elif kind == '1206L016WR':
            lines.append(f'R{ref} {at("1")} {at("2")} {FUSE_R}')
        elif ref == 'RV1':
            lines += [f'RV1A {at("1")} {at("2")} {max(pot, 0.01):g}', f'RV1B {at("2")} {at("3")} 0.01']
        else:
            lines.append(f'{ref} {at("1")} {at("2")} {VALUES[ref]:g}')
    return '\n'.join([*lines, '.control', 'set numdgt=12', control, '.endc', '.end']) + '\n'


def control_deck(control: str, trig='DC 0', contact='DC 0', vcc=11.4) -> str:
    """TRIG and the button up to the B inputs of the one-shot. contact: 1 while the button is closed."""
    o, i, q = COMPARATOR[1]
    lines = ['* tzdm-sh control path', f'.include "{HERE / "diodes.lib"}"', f'VCC vcc 0 DC {vcc:g}', 'V5 5v 0 DC 5', f'VTRIG {AT["J1", "T"]} 0 {trig}',
             f'VCONTACT contact 0 {contact}', '.model S_CONTACT SW (VT=0.5 VH=0.1 RON=0.1 ROFF=1e11)',
             f'S1 {AT["SW1", BUTTON["one"][0]]} {AT["SW1", BUTTON["other"][0]]} contact 0 S_CONTACT', f'SU4 {AT["U4", o]} 0 {AT["U4", i]} {AT["U4", q]} S_LM393']
    for ref, p in spec.placed().items():
        at = lambda pin: AT[ref, pin]
        if p['sheet'] == 'control' and ref in VALUES and ref not in ('R16', 'R17', 'C21', 'C22', 'R18'):
            lines.append(f'{ref} {at("1")} {at("2")} {VALUES[ref]:g}')
        elif p['MPN'] == 'BAT54S,215':
            low, high, mid = (at(SERIES[k]) for k in ('low', 'high', 'node'))
            lines += [f'VCLAMP {mid} clamp DC 0', f'D{ref}L {low} clamp D_BAT54', f'D{ref}H clamp {high} D_BAT54']
    return '\n'.join([*lines, '.control', 'set numdgt=9', control, '.endc', '.end']) + '\n'


def spice(text: str) -> list[list[list[float]]]:
    """Rows of numbers of every out* file that the deck wrote with wrdata."""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / '.spiceinit').write_text('set ngbehavior=psa\nset num_threads=1\nset noaskquit\n')
        (Path(d) / 'deck.cir').write_text(text)
        r = subprocess.run(['ngspice', '-b', 'deck.cir'], cwd=d, capture_output=True, text=True, timeout=300, env=dict(os.environ, HOME=d))
        files = sorted(Path(d).glob('out*'))
        if not files or re.search(r'(?m)^Error|Timestep too small|aborted', r.stdout + r.stderr):
            raise RuntimeError('ngspice failed:\n' + (r.stdout + r.stderr)[-2500:])
        return [[[float(v) for v in line.split()] for line in f.read_text().splitlines() if line.strip()] for f in files]


def transient(build, stop: float, names, step: float, **kw):
    """Rows of (time, values...). The op amp model sometimes needs another time grid to converge."""
    probes = ' '.join(f'v({n})' if '(' not in n else n for n in names)
    for factor in (1, 0.7, 0.45, 0.3):
        try:
            rows = spice(build(f'tran {step * factor:g} {stop:g} 0 {step * factor:g}\nwrdata out {probes}', **kw))[0]
            return [[r[0], *r[1::2]] for r in rows]
        except RuntimeError as problem:
            failure = problem
    raise failure


def when(rows, time: float) -> list[float]:
    """Linear interpolation in the rows of transient()."""
    for a, b in zip(rows, rows[1:]):
        if b[0] >= time:
            k = (time - a[0]) / (b[0] - a[0])
            return [x + k * (y - x) for x, y in zip(a, b)]
    return rows[-1]


def pwl(*points) -> str:
    return 'PWL(' + ' '.join(f'{t:g} {v:g}' for t, v in points) + ')'


def sel(*pulses) -> str:
    """SEL1 driven to 4 V during (start, width) pulses."""
    points = [(0, 0)]
    for start, width in pulses:
        points += [(start, 0), (start + 50e-9, 4), (start + width, 4), (start + width + 50e-9, 0)]
    return pwl(*points)


def pulses(rows, column: int, supply=5.0, high=VIH, low=VIL, width=300e-6) -> list[float]:
    """Start times of the one-shot: a rising edge at the B input, ignored while a pulse is running (not retriggerable)."""
    up, starts = rows[0][column] > high * supply, []
    for r in rows:
        if not up and r[column] > high * supply:
            up = True
            if not starts or r[0] > starts[-1] + width:
                starts.append(r[0])
        elif up and r[column] < low * supply:
            up = False
    return starts


def pulse_width(k: float, r=0.0, c=0.0) -> float:
    return k * VALUES['R16'] * (1 + r) * VALUES['C21'] * (1 + c)


def sampled(library, before: float, after: float, width: float, **kw):
    """Hold a first value, change IN, then take one sample: (error when the switch opens, peak switch current, OUT long after it)."""
    start, second = 0.2e-3, 1.2e-3
    rows = transient(lambda control, **k: signal_deck(library, control, vin=pwl((0, before), (0.9e-3, before), (0.901e-3, after)),
                                                      gate=sel((start, 0.4e-3), (second, width)), **k),
                     second + width + 0.1e-3, (IN_BUF, HOLD, AT['U3', '3']), 1e-6, **kw)
    buffered, hold, source = when(rows, second + width)[1:]
    current = max(abs(r[3] - r[1]) for r in rows if r[0] > 1e-6) / VALUES['R4']
    return hold - buffered, current


def slew_time(library, pot: float) -> float:
    """10 to 90 % time at OUT after the held value steps by 10 V."""
    tau = (VALUES['R5'] + pot) * sum(VALUES[f'C{n}'] for n in range(11, 14))
    stop = 2e-3 + 6 * tau
    rows = transient(lambda control, **k: signal_deck(library, control, vin=pwl((0, 0), (1e-3, 0), (1.001e-3, 10)), gate='DC 4', **k),
                     stop, (OUT,), max(2e-6, tau / 200), pot=pot)
    cross = lambda level: next(b[0] - (b[1] - level) / (b[1] - a[1]) * (b[0] - a[0]) for a, b in zip(rows, rows[1:]) if b[1] >= level)
    return cross(9) - cross(1)


def loop_gain(library, name: str, **kw):
    """(phase margin, crossover) by Middlebrook's double injection at the amplifier output."""
    d = DRIVES[name][1]
    control = (f'ac dec 100 100 100meg\nlet tv=-v({d}_amp)/v({d})\nwrdata out1 tv\n'
               f'alter vinj ac=0\nalter iinj ac=1\nac dec 100 100 100meg\nlet ti=-i(vinj)/(i(vinj)+1)\nwrdata out2 ti')
    v, i = spice(signal_deck(library, control, loop=name, **kw))
    phase, last = 0.0, None
    for (f, a, b), (_, c, e) in zip(v, i):
        tv, ti = complex(a, b), complex(c, e)
        t = (tv * ti - 1) / (tv + ti + 2)
        phase = cmath.phase(t) if last is None else phase + cmath.phase(t / last)
        last = t
        if abs(t) < 1:
            return math.degrees(phase) + 180, f
    raise RuntimeError('no crossover')


def feedthrough(library) -> list[float]:
    """Hold capacitors and OUT for a 10 V, 1 kHz sine at IN with the switch open and SLEW at its fastest."""
    rows = spice(signal_deck(library, f'ac lin 1 1k 1k\nwrdata out v({HOLD}) v({OUT})', vin='DC 0 AC 10', extra=(f'RHOLD {HOLD} 0 1e13',)))[0]
    return [abs(complex(*rows[0][i:i + 2])) for i in (1, 4)]


def shorted(library, volts: float):
    """(change of the held value, change on the slew capacitors, power in the output resistor) when OUT goes to GND while a value is held."""
    short = ('.model S_SHORT SW (VT=0.5 VH=0.1 RON=1m ROFF=1e12)', f'SSHORT {OUT} 0 short 0 S_SHORT', f'VSHORT short 0 {pwl((0, 0), (12e-3, 0), (12.01e-3, 1))}')
    rows = transient(lambda control, **k: signal_deck(library, control, vin=pwl((0, 0), (0.05e-3, 0), (0.15e-3, volts)), gate=sel((0.2e-3, 0.4e-3)),
                                                      rail=12.6, extra=short, **k), 15e-3, (HOLD, HELD, SLEW, AT['U2', '8']), 5e-6)
    normal, after = when(rows, 11.99e-3)[1:], rows[-1][1:]
    moved = [abs(a - b) for a, b in zip(normal, after)]
    return max(moved[:2]), moved[2], after[3] ** 2 / VALUES['R6']


def supplies(library, rail: float) -> dict[str, float]:
    names = {'vcc': 'vcc', 'vee': 'vee', 'i+12': 'i(vrail9)', 'i-12': 'i(vrail1)'}
    row = transient(lambda control, **k: signal_deck(library, control, gate='DC 4', **k), 3e-3, tuple(names.values()), 10e-6, rail=rail)[-1]
    return dict(zip(names, row[1:]))


def trigger(name: str):
    """(rows, expected samples) of the TRIG cases; columns: time, B input, comparator input, clamp current."""
    gate = lambda high: 'PULSE(0 %g 1m 1u 1u 5m 10m)' % high
    cases = {'0 to 5 V gate': (gate(5), 3), '0 to 10 V gate': (gate(10), 3),
             'ramp, 1 V/ms up and down': (pwl((0, 0), (1e-3, 0), (9e-3, 8), (11e-3, 8), (19e-3, 0), (30e-3, 0)), 1),
             'ramp with 100 mV peak ripple': (None, 1), '+/-12 V square': ('PULSE(-12 12 1m 1u 1u 5m 10m)', 3)}
    source, expected = cases[name]
    if source is None:
        base = pwl((0, 0), (1e-3, 0), (9e-3, 8), (11e-3, 8), (19e-3, 0), (30e-3, 0))
        source = f'{base}\nVRIPPLE {AT["J1", "T"]} ramp SIN(0 0.1 3k)'
    build = lambda control, **k: control_deck(control, trig=source, **k)
    if 'VRIPPLE' in source:
        build = lambda control, **k: control_deck(control, trig=source, **k).replace(f'VTRIG {AT["J1", "T"]} 0', 'VTRIG ramp 0')
    return transient(build, 30e-3, (AT['U4', '1'], AT['U4', '3'], 'i(vclamp)'), 2e-6), expected


def bounce(gap: float):
    """Button closed at 1 ms, bouncing for 5 ms with openings of the given length, released at 40 ms with 5 ms of bounce."""
    points, t, state = [(0, 0)], 1e-3, 0
    for start, final in ((1e-3, 1), (40e-3, 0)):
        t, state = start, final
        while t < start + 5e-3 - 1e-9:
            points += [(t, 1 - state), (t + 1e-6, state)]
            t, state = t + (gap if state == 0 else min(gap, 0.3e-3)), 1 - state
        points += [(start + 5e-3, points[-1][1]), (start + 5e-3 + 1e-6, final)]
    return transient(lambda control, **k: control_deck(control, contact=pwl(*points), **k), 90e-3, (AT['U5', ONESHOT[2]['b']],), 10e-6)


def control_gates(gate) -> dict:
    cases = ('0 to 5 V gate', '0 to 10 V gate', 'ramp, 1 V/ms up and down', 'ramp with 100 mV peak ripple', '+/-12 V square')
    gaps = (0.1e-3, 0.5e-3, 1e-3, 2.5e-3)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        trig, press = dict(zip(cases, pool.map(trigger, cases))), dict(zip(gaps, pool.map(bounce, gaps)))
    counts = {name: (len(pulses(rows, 1)), want) for name, (rows, want) in trig.items()}
    hard = trig['+/-12 V square'][0]
    lowest, highest = min(r[2] for r in hard), max(r[2] for r in hard)
    current = max(max(abs(r[3]) for r in rows) for rows, _ in trig.values())
    ramp = trig['ramp, 1 V/ms up and down'][0]
    flips = [b[0] for a, b in zip(ramp, ramp[1:]) if (a[1] > 2.5) != (b[1] > 2.5)]
    rising, falling = (flips[0] - 1e-3) * 1e3, 8 - (flips[1] - 11e-3) * 1e3
    gate('TRIG', 'one sample per rising edge for 0-5 V, 0-10 V and a 1 V/ms ramp, none from a falling edge; +/-12 V inside all ratings',
         ', '.join(f'{name}: {n} of {want}' for name, (n, want) in counts.items()) + f'; clamp {current * 1e3:.2f} mA, comparator input {lowest:.2f} to {highest:.2f} V',
         all(n == want for n, want in counts.values()) and current < BAT54_A and lowest >= LM393_LOW,
         thresholds=f'{rising:.2f} V rising, {falling:.2f} V falling')
    samples = {gap: len(pulses(rows, 1)) for gap, rows in press.items()}
    # The guaranteed levels are far apart: a real Schmitt input falls back only well below its rising threshold.
    dip = min(min(r[1] for r in rows if 3e-3 < r[0] < 39e-3) for rows in press.values())
    tau = VALUES['R15'] * VALUES['C19']
    gate('SAMPLE', 'one sample per press with 5 ms of modelled bounce, with TRIG low and high',
         ', '.join(f'{gap * 1e3:g} ms openings: {n}' for gap, n in samples.items()), set(samples.values()) == {1},
         note=f'The button has its own half of the one-shot, so the level of TRIG does not matter. The input falls to {dip:.2f} V in the longest modelled opening. '
              f'An opening shorter than {tau * math.log(4.95 / (VIH * 5)) * 1e3:.1f} ms cannot leave the guaranteed high level; a longer one could take the sample again.')
    return {'TRIG thresholds (V)': {'rising': round(rising, 2), 'falling': round(falling, 2)}}


def gates(library: Path | None) -> dict:
    table = {}

    def gate(name, limit, result, passed, **detail):
        table[name] = {'limit': limit, 'result': result, 'status': 'PASS' if passed else 'FAIL', **detail}
    widths = [pulse_width(k, s * R_TOL, s * C_TOL) for k, s in zip(K_RANGE, (-1, 1))]
    gate('Pulse width over part tolerances and a +5 V of 4.75 to 5.25 V, calculated', '200 to 350 us', f'{widths[0] * 1e6:.0f} to {widths[1] * 1e6:.0f} us',
         widths[0] >= 200e-6 and widths[1] <= 350e-6, nominal=f'{pulse_width(K_NOMINAL) * 1e6:.0f} us',
         note='K of 0.64 to 0.795 covers all four curves of the data sheet figure, which do not name their capacitors; the 10 % of the table is added to both ends.')
    level = 4.4 - VOH_DROP + 0.1
    gate('Level at SEL1 during the pulse, calculated', f'{SEL_HIGH:g} V or more', f'{level:.2f} V', level >= SEL_HIGH, note='At a 4.5 V supply.')
    errors = {'op amp offsets, three': 3 * VOS_MAX, 'common-mode rejection, three amplifiers over 10 V': 3 * 10 * CMRR_MIN,
              'clamp leakage in the 4.7 k': CLAMP_LEAK * VALUES['R3'], 'bias current in the SLEW pot at maximum': IB_MAX * (POT * (1 + POT_TOL) + VALUES['R5']),
              'bias current in the 4.7 k and the 10 k': IB_MAX * (VALUES['R3'] + VALUES['R7'])}
    total = sum(errors.values())
    hold = VALUES['C9'] + VALUES['C10']
    gate('DC error IN to OUT, calculated, 25 C, from a 0 ohm source', '0.5 mV or less without charge injection', f'{total * 1e3:.2f} mV', total <= 0.5e-3,
         parts={k: f'{v * 1e6:.1f} uV' for k, v in errors.items()})
    volts = 10.0
    droop = {k: (i + (IB_TYP if 'typical' in k else IB_MAX)) / hold for k, i in ID_OFF.items() if '25 C' in k}
    gate('Droop, calculated from typical data sheet values, 25 C', '1 mV/s or less', f'{droop["typical, 25 C"] * 1e3:.2f} mV/s', droop['typical, 25 C'] <= 1e-3,
         note='Switch and op amp input only. Leakage of the board and the capacitors is not in it.')
    report = {
        'charge injection step on the hold capacitors (mV)': {'hold on the drain, as built': round(QINJ_FLAT / hold * 1e3, 3),
                                                              'hold on the source, for comparison': round(QINJ_WIDE / hold * 1e3, 3),
                                                              'note': 'Largest reading of the two typical figures over -5 to +8 V at +/-15 V supplies; nearly the same at every voltage on the drain.'},
        'droop limits (mV/s), not passed or failed': {
            'switch and op amp, 25 C limits': round(droop['limit, 25 C'] * 1e3, 1),
            'switch 85 C limit alone': round(ID_OFF['limit, 85 C'] / hold * 1e3, 1),
            'op amp, limit of the full temperature range to 125 C (15 nA)': round(15e-9 / hold * 1e3),
            'capacitor insulation limit, 25 C, 10 V held': round(2 * volts / CAP_OHM / hold * 1e3)}}
    report |= control_gates(gate)
    load_5v = {'one-shot, 85 C limit': 80e-6, 'comparator pull-up': 5.25 / VALUES['R11'], 'threshold divider': 5.25 / (VALUES['R12'] + VALUES['R13']),
               'timing resistors': 2 * 5.25 / VALUES['R16'], 'switch pull-down': 5.25 / VALUES['R18'], 'button': 5.25 / (VALUES['R14'] + VALUES['R15'])}
    load = sum(load_5v.values())
    spice_gates = {
        'step': ('Sampling a 10 V step, shortest pulse, highest switch resistance at 25 C', 'within 0.5 mV when the switch opens'),
        'current': ('Peak switch current, 20 V step', '25 mA or less'),
        'feed': ('Feedthrough of a 10 V, 1 kHz sine at IN while holding', '1 mV or less at OUT'),
        'slew': ('SLEW 10 to 90 %, nominal pot', '1.5 ms or less at minimum, 0.5 to 0.8 s at maximum'),
        'loop': ('Loop phase margin, each amplifier, OUT with 0 to 10 nF', '45 degrees or more'),
        'short': ('OUT shorted to GND', f'held value moves by 0.1 mV or less; 1 k below {R_1206_W} W'),
        'range': ('Range, +/-10 V at 11.4 V rails', 'sampling error 1 mV or less'),
        'five': ('+5 V at its calculated load and an 11.4 V bus', f'regulator input {REG_MIN_IN:g} V or more')}
    if library is None:
        for name, limit in spice_gates.values():
            table[name] = {'limit': limit, 'result': 'the TI model could not be fetched', 'status': 'NOT RUN'}
        return {'gates': table, 'report': report}
    jobs, pool = {}, ThreadPoolExecutor(os.cpu_count())
    slow_caps = 1 + C_TOL
    for a, b in ((0, 10), (10, 0), (-5, 5), (5, -5)):
        # The tolerance of R4 and of the hold capacitors goes into the switch resistance, which keeps the time constant exact.
        ron = (VALUES['R4'] * (1 + R_TOL) + RON_MAX) * slow_caps - VALUES['R4']
        jobs['step', a, b] = pool.submit(sampled, library, a, b, widths[0], ron=ron)
    for a, b in ((-10, 10), (10, -10)):
        jobs['current', a, b] = pool.submit(sampled, library, a, b, widths[1], ron=RON_MIN)
        jobs['range', b] = pool.submit(sampled, library, 0, b, pulse_width(K_NOMINAL), rail=11.4)
        jobs['short', b] = pool.submit(shorted, library, b)
    jobs['feed'] = pool.submit(feedthrough, library)
    for name, pot in SETTINGS.items():
        jobs['slew', name] = pool.submit(slew_time, library, pot)
    for cable in CABLES:
        jobs['loop', 'OUT', f'{cable * 1e9:g} nF at OUT'] = pool.submit(loop_gain, library, 'OUT', gate='DC 4', load=(100e3, cable))
    for state, level_ in (('switch closed', 'DC 4'), ('switch open', 'DC 0')):
        jobs['loop', 'IN', state] = pool.submit(loop_gain, library, 'IN', gate=level_, ron=RON_MIN, extra=(f'RHOLD {HOLD} 0 1e13',))
    for name, pot in SETTINGS.items():
        jobs['loop', 'HOLD', f'SLEW at {name}'] = pool.submit(loop_gain, library, 'HOLD', gate='DC 4', pot=pot)
    for rail in (11.4, 12.0, 12.6):
        jobs['supplies', rail] = pool.submit(supplies, library, rail)
    r = {k if isinstance(k, tuple) else (k,): j.result() for k, j in jobs.items()}
    pick = lambda kind: {k[1:]: v for k, v in r.items() if k[0] == kind}

    def add(key, result, passed, **detail):
        gate(*spice_gates[key], result, passed, **detail)
    (a, b), (error, _) = max(pick('step').items(), key=lambda kv: abs(kv[1][0]))
    add('step', f'{abs(error) * 1e3:.2f} mV', abs(error) <= 0.5e-3, worst=f'{a:g} to {b:g} V, {widths[0] * 1e6:.0f} us, {RON_MAX:g} ohm, resistor +1 %, capacitors +5 %')
    peak = max(i for _, i in pick('current').values())
    add('current', f'{peak * 1e3:.1f} mA', peak <= SWITCH_A, note=f'{RON_MIN:g} ohm: the lowest reading, at -40 C.')
    held, out = r['feed',]
    add('feed', f'{out * 1e3:.2f} mV peak', out <= 1e-3, note=f'{held * 1e3:.2f} mV on the hold capacitors, before the slew filter. Coupling inside the switch only; the board can add to it.')
    times = pick('slew')
    add('slew', f'{times["minimum",] * 1e3:.2f} ms and {times["maximum",]:.2f} s', times['minimum',] <= 1.5e-3 and 0.5 <= times['maximum',] <= 0.8,
        **{'at maximum with the pot 30 % high': f'{times["maximum, pot +30 %",]:.2f} s', 'pot tolerance': 'the 30 % of the pot moves the maximum by the same share'})
    margins = pick('loop')
    (name, state), (pm, fc) = min(margins.items(), key=lambda kv: kv[1][0])
    add('loop', f'{pm:.1f} degrees', pm >= 45, worst=f'{name}, {state}, crossover {fc / 1e6:.2f} MHz')
    moved, slewed, watts = (max(v) for v in zip(*pick('short').values()))
    add('short', f'{moved * 1e3:.4f} mV; {watts * 1e3:.0f} mW', moved <= 1e-4 and watts <= R_1206_W,
        note=f'The slew capacitors move by {slewed * 1e3:.2f} mV during the short, through the input current of the overdriven output amplifier.')
    error = max(abs(e) for e, _ in pick('range').values())
    add('range', f'{error * 1e3:.2f} mV', error <= 1e-3)
    low, high, nominal = (r['supplies', v] for v in (11.4, 12.6, 12.0))
    feed = lambda v: v['vcc'] - VALUES['R1'] * (REG_A + load)
    heat = (feed(high) - 5) * load + feed(high) * REG_A
    add('five', f'{feed(low):.2f} V', feed(low) >= REG_MIN_IN, load=f'{load * 1e3:.1f} mA, both pulses at once and both contacts closed',
        note=f'At a 12.6 V bus the regulator turns {heat * 1e3:.0f} mW into heat, {heat * REG_THETA:.0f} K above the air.')
    report |= {'phase margin (degrees)': {n: {s: round(v[0], 1) for (m, s), v in margins.items() if m == n} for n in DRIVES},
               'supply current at 12 V (mA)': {
                   '+12 V, op amp model typical, with the +5 V budget': round((abs(nominal['i+12']) + REG_A + load) * 1e3, 1), '-12 V, op amp model typical': round(abs(nominal['i-12']) * 1e3, 1),
                   '+12 V, budget: data sheet maxima': round((IQ_MAX + REG_A + load + 0.8e-3 + 0.1e-3) * 1e3, 1), '-12 V, budget': round((IQ_MAX + 0.1e-3) * 1e3, 1)}}
    return {'gates': table, 'report': report}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    if a.check:
        data = json.loads(RESULTS.read_text())
        if data['circuit_sha256'] != circuit_digest():
            print('FAIL the circuit changed after the simulation: run hardware/shared/sim/run.py')
            return 1
        bad = {k: g['status'] for k, g in data['gates'].items() if g['status'] != 'PASS'}
        print(f'FAIL simulation gates {bad}' if bad else f'PASS {len(data["gates"])} recorded simulation gates belong to this circuit')
        return 1 if bad else 0
    try:
        library = model()
    except (OSError, SystemExit) as problem:
        library = None
        print(problem)
    version = re.search(r'ngspice-(\d+)', subprocess.run(['ngspice', '--version'], capture_output=True, text=True).stdout)[1]
    out = {'circuit_sha256': circuit_digest(), 'ngspice': version, 'model': MODEL,
           'model_note': 'The noise generators inside the op amp model are removed for convergence. Diodes are data-sheet fits, the switch is a resistance with a small capacitance across it, and the one-shot is a rule in Python. 25 C, typical op amp.',
           **gates(library)}
    RESULTS.write_text(json.dumps(out, indent=2) + '\n')
    for name, g in out['gates'].items():
        print(g['status'], name + ':', g['result'], g.get('worst', ''))
    return 0 if all(g['status'] == 'PASS' for g in out['gates'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())

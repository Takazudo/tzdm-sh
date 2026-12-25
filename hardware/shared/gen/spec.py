"""The circuit: one signal sheet, one control sheet, one +5 V sheet and one power entry sheet.

This is the only maintained electrical source. Every pin of every part is listed; None is a deliberate no-connect.
Orderable identities live here once; the evidence for them is in the component owner bundles.
"""
from __future__ import annotations

from core import Instance, Part, Sheet, designator

LIB = 'tzdm-sh'
VARIANT = 'tzdm-sh'
JACK_FP, SLIDER_FP, BUTTON_FP = 'Jack_3.5mm_HOAUC_PJ301CM', 'Slider_Bourns_PTL30', 'SW_CK_PTS645_SMTR92'
HEADER_FP = 'IDC-Header_2x05_P2.54mm_Vertical_SMD_XFCN_BH254VS-10P'
FRONT = (JACK_FP, SLIDER_FP, BUTTON_FP)                 # on the front of the board; every other part is on the rear
DRAWN = (*FRONT, HEADER_FP)                             # models from model_geometry.py, not KiCad package models
GND, VCC, VEE, P5V = 'GND', 'VCC', 'VEE', '+5V'
GLOBAL = (GND, VCC, VEE, P5V)
JACKS = {'J1': 'TRIG', 'J2': 'IN', 'J3': 'OUT'}
FRONT_NAMES = {**JACKS, 'SW1': 'SAMPLE', 'RV1': 'SLEW'}

# kind: (symbol, prefix, value, footprint, MPN, manufacturer, LCSC code; empty = none)
LINES = {
    'jack': ('PJ301CM', 'J', 'PJ301CM', JACK_FP, 'HYCW-PJ301CM-146B', 'HOAUC', 'C56407603'),
    'slider': ('PTL30', 'RV', '10k linear, red lamp', SLIDER_FP, 'PTL30-10R0-103B2', 'Bourns', 'C17590043'),
    'button': ('PTS645_SMT', 'SW', 'PTS645SM13SMTR92', BUTTON_FP, 'PTS645SM13SMTR92 LFS', 'C&K', 'C285488'),
    'opamp': ('OPA4197IPWR', 'U', 'OPA4197IPWR', 'TSSOP-14_4.4x5mm_P0.65mm', 'OPA4197IPWR', 'Texas Instruments', 'C2057327'),
    'ota': ('LM13700', 'U', 'LM13700MX/NOPB', 'SOIC-16_3.9x9.9mm_P1.27mm', 'LM13700MX/NOPB', 'Texas Instruments', 'C174050'),
    'pair': ('BCM857BS', 'Q', 'BCM857BS,115', 'SOT-363_SC-70-6', 'BCM857BS,115', 'Nexperia', 'C105887'),
    'switch': ('TMUX6112PWR', 'U', 'TMUX6112PWR', 'TSSOP-16_4.4x5mm_P0.65mm', 'TMUX6112PWR', 'Texas Instruments', 'C2673384'),
    'comparator': ('LM393BIPWR', 'U', 'LM393BIPWR', 'TSSOP-8_4.4x3mm_P0.65mm', 'LM393BIPWR', 'Texas Instruments', 'C2869777'),
    'oneshot': ('CD74HC221', 'U', 'CD74HC221M96', 'SOIC-16_3.9x9.9mm_P1.27mm', 'CD74HC221M96', 'Texas Instruments', 'C133954'),
    'regulator': ('UA78L05ACDR', 'U', 'UA78L05ACDR', 'SOIC-8_3.9x4.9mm_P1.27mm', 'UA78L05ACDR', 'Texas Instruments', 'C87360'),
    'clamp': ('BAV199-7-F', 'D', 'BAV199', 'SOT-23', 'BAV199-7-F', 'Diodes Incorporated', 'C155248'),
    'clamp-schottky': ('BAT54S', 'D', 'BAT54S', 'SOT-23', 'BAT54S,215', 'Nexperia', 'C47546'),
    'join': ('BAV70', 'D', 'BAV70', 'SOT-23', 'BAV70,215', 'Nexperia', 'C2501'),
    'lamp-diode': ('BAV99', 'D', 'BAV99', 'SOT-23', 'BAV99,215', 'Nexperia', 'C2500'),
    'schottky': ('D_Schottky', 'D', 'SS14', 'D_SMA', 'SS14-E3/61T', 'Vishay', 'C47460'),
    'fuse': ('Polyfuse', 'F', '160mA 30V PTC', 'R_1206_3216Metric', '1206L016WR', 'Littelfuse', 'C151161'),
    'header': ('Conn_02x05_Odd_Even', 'P', 'BH254VS-10P', HEADER_FP, 'BH254VS-10P', 'XFCN', 'C492446'),
    '100': ('R', 'R', '100 1%', 'R_0603_1608Metric', 'RC0603FR-07100RL', 'YAGEO', 'C105588'),
    '470': ('R', 'R', '470 1%', 'R_0603_1608Metric', 'RC0603FR-07470RL', 'YAGEO', 'C114669'),
    '750': ('R', 'R', '750 1%', 'R_0603_1608Metric', 'RC0603FR-07750RL', 'YAGEO', 'C114635'),
    '1k': ('R', 'R', '1k 1%', 'R_0603_1608Metric', 'RC0603FR-071KL', 'YAGEO', 'C22548'),
    '4.7k': ('R', 'R', '4.7k 1%', 'R_0603_1608Metric', 'RC0603FR-074K7L', 'YAGEO', 'C99782'),
    '5.6k': ('R', 'R', '5.6k 1%', 'R_0603_1608Metric', 'RC0603FR-075K6L', 'YAGEO', 'C114627'),
    '10k': ('R', 'R', '10k 1%', 'R_0603_1608Metric', 'RC0603FR-0710KL', 'YAGEO', 'C98220'),
    '12.1k': ('R', 'R', '12.1k 1%', 'R_0603_1608Metric', 'RC0603FR-0712K1L', 'YAGEO', 'C123417'),
    '20k': ('R', 'R', '20k 1%', 'R_0603_1608Metric', 'RC0603FR-0720KL', 'YAGEO', 'C105575'),
    '37.4k': ('R', 'R', '37.4k 1%', 'R_0603_1608Metric', 'RC0603FR-0737K4L', 'YAGEO', 'C163425'),
    '100k': ('R', 'R', '100k 1%', 'R_0603_1608Metric', 'RC0603FR-07100KL', 'YAGEO', 'C14675'),
    '130k': ('R', 'R', '130k 1%', 'R_0603_1608Metric', 'RC0603FR-07130KL', 'YAGEO', 'C163432'),
    '1M': ('R', 'R', '1M 1%', 'R_0603_1608Metric', 'RC0603FR-071ML', 'YAGEO', 'C105578'),
    '1k-1206': ('R', 'R', '1k 1%', 'R_1206_3216Metric', 'RC1206FR-071KL', 'YAGEO', 'C131398'),
    '1n': ('C', 'C', '1n 50V C0G', 'C_0603_1608Metric', 'CL10C102JB8NNNC', 'Samsung Electro-Mechanics', 'C163508'),
    '10n': ('C', 'C', '10n 50V C0G', 'C_0603_1608Metric', 'GRM1885C1H103JA01D', 'Murata', 'C85973'),
    '100n': ('C', 'C', '100n 50V X7R', 'C_0603_1608Metric', 'CC0603KRX7R9BB104', 'YAGEO', 'C14663'),
    '100n-c0g': ('C', 'C', '100n 50V C0G', 'C_1206_3216Metric', 'CGA5L2C0G1H104JT0Y0N', 'TDK', 'C338082'),
    '1u': ('C', 'C', '1u 50V X5R', 'C_0603_1608Metric', 'CL10A105KB8NNNC', 'Samsung Electro-Mechanics', 'C15849'),
    '10u': ('C', 'C', '10u 50V X5R', 'C_1206_3216Metric', 'CL31A106KBHNNNE', 'Samsung Electro-Mechanics', 'C13585'),
}


def _part(kind: str, ordinal: int, column: float, row: float, pins: dict[str, str | None], role: str, unit: int = 1) -> Part:
    symbol, prefix, value, fp, mpn, maker, lcsc = LINES[kind]
    return Part(symbol, prefix, ordinal, round(38.1 + 50.8 * column, 4), round(38.1 + 45.72 * row, 4), pins, value, f'{LIB}:{fp}',
                {'MPN': mpn, 'Manufacturer': maker, 'LCSC': lcsc, 'Role': role}, unit)


def _two(kind: str, ordinal: int, column: float, row: float, one: str, two: str, role: str) -> Part:
    return _part(kind, ordinal, column, row, {'1': one, '2': two}, role)


def _flag(ordinal: int, column: float, row: float, net: str) -> Part:
    return Part('PWR_FLAG', '#FLG', ordinal, round(38.1 + 50.8 * column, 4), round(38.1 + 45.72 * row, 4), {'1': net}, 'PWR_FLAG', flag=True)


def _power() -> Sheet:
    pins = {'1': 'NEG_RAW', '2': 'NEG_RAW', **{str(n): GND for n in range(3, 9)}, '9': 'POS_RAW', '10': 'POS_RAW'}
    return Sheet('power', 'Power entry', (
        _part('header', 1, 0, 1, pins, 'Eurorack 10-pin: 1-2 -12 V (red stripe), 3-8 GND, 9-10 +12 V'),
        _two('schottky', 1, 1.5, 0, 'POS_D', 'POS_RAW', '+12 V reverse polarity'),
        _two('fuse', 1, 2.5, 0, 'POS_D', VCC, '+12 V resettable fuse'),
        _two('10u', 1, 3.5, 0, VCC, GND, 'VCC bulk'),
        _two('schottky', 2, 1.5, 1.5, 'NEG_RAW', 'NEG_D', '-12 V reverse polarity'),
        _two('fuse', 2, 2.5, 1.5, 'NEG_D', VEE, '-12 V resettable fuse'),
        _two('10u', 2, 3.5, 1.5, GND, VEE, 'VEE bulk'),
        *(_flag(n, n - 0.5, 3, net) for n, net in enumerate((GND, VCC, VEE), 1))))


def _supply() -> Sheet:
    """As the sheet supply-5v of tzdm-noise at 5e3008f."""
    ground = {p: GND for p in '2367'}
    return Sheet('supply-5v', '+5 V supply', (
        _two('100', 1, 0, 0, VCC, 'REG_IN', '+5 V supply filter'),
        _two('1u', 3, 1, 0, 'REG_IN', GND, 'regulator input'),
        _part('regulator', 1, 2.5, 0, {'8': 'REG_IN', **ground, '1': P5V, '4': None, '5': None}, '+5 V regulator'),
        _two('10u', 4, 4, 0, P5V, GND, '+5 V bulk'),
        _flag(4, 0.5, 1, 'REG_IN')))


def _control() -> Sheet:
    """TRIG and the button to one sample pulse. Needs VCC and +5 V only, so that another module can take the sheet."""
    comparator = lambda unit, column, row, pins: _part('comparator', 4, column, row, pins, 'TRIG comparator, second half tied off', unit)
    oneshot = lambda unit, column, row, pins: _part('oneshot', 5, column, row, pins, 'pulse per half: 1 TRIG, 2 SAMPLE button', unit)
    return Sheet('control', 'Trigger input, SAMPLE button and pulse', (
        _part('jack', 1, 0, 0, {'T': 'TRIG_TIP', 'S': GND, 'TN': GND}, 'TRIG'),
        _two('100k', 8, 1, 0, 'TRIG_TIP', GND, 'TRIG load'),
        _two('100k', 9, 1.5, 0, 'TRIG_TIP', 'TRIG_P', 'TRIG series'),
        _part('clamp-schottky', 4, 2.3, 0, {'1': GND, '2': VCC, '3': 'TRIG_P'}, 'TRIG clamp, 0 V to VCC'),
        comparator(1, 3.5, 0, {'1': 'TRIG_G', '2': 'CREF', '3': 'TRIG_P'}),
        _two('1M', 10, 4.3, 0, 'TRIG_G', 'TRIG_P', 'TRIG hysteresis'),
        _two('4.7k', 11, 4.8, 0, P5V, 'TRIG_G', 'comparator pull-up to +5 V'),
        _two('20k', 12, 0, 1, P5V, 'CREF', 'TRIG threshold'),
        _two('10k', 13, 0.5, 1, 'CREF', GND, 'TRIG threshold'),
        _two('100n', 18, 1, 1, 'CREF', GND, 'TRIG threshold filter'),
        comparator(2, 2.3, 1, {'7': None, '6': 'CREF', '5': GND}),
        comparator(3, 3.5, 1, {'8': VCC, '4': GND}),
        _two('100n', 17, 4.3, 1, VCC, GND, 'VCC decoupling of U4'),
        _part('button', 1, 0, 2, {'1': P5V, '2': P5V, '3': 'BTN_C', '4': 'BTN_C'}, 'SAMPLE'),
        _two('1k', 14, 1, 2, 'BTN_C', 'BTN', 'button charge, 0.1 ms'),
        _two('100k', 15, 1.5, 2, 'BTN', GND, 'button discharge, 10 ms'),
        _two('100n', 19, 2, 2, 'BTN', GND, 'button debounce'),
        oneshot(1, 3.5, 2, {'1': GND, '2': 'TRIG_G', '3': P5V, '13': 'P1', '4': None, '14': 'CX1', '15': 'RC1'}),
        _two('37.4k', 16, 4.5, 2, P5V, 'RC1', 'TRIG pulse width'),
        _two('10n', 21, 5, 2, 'CX1', 'RC1', 'TRIG pulse width'),
        oneshot(2, 3.5, 3, {'9': GND, '10': 'BTN', '11': P5V, '5': 'P2', '12': None, '6': 'CX2', '7': 'RC2'}),
        _two('37.4k', 17, 4.5, 3, P5V, 'RC2', 'button pulse width'),
        _two('10n', 22, 5, 3, 'CX2', 'RC2', 'button pulse width'),
        oneshot(3, 0, 3, {'16': P5V, '8': GND}),
        _two('100n', 20, 0.8, 3, P5V, GND, '+5 V decoupling of U5'),
        _part('join', 5, 5.8, 2.5, {'1': 'P1', '2': 'P2', '3': 'SAMPLE'}, 'either pulse closes the switch'),
        _two('10k', 18, 6.5, 2.5, 'SAMPLE', GND, 'switch open without a pulse')), ('SAMPLE',))


# OPA4197 TSSOP-14 sections: (output, inverting, non-inverting)
SECTIONS = {1: ('1', '2', '3'), 2: ('7', '6', '5'), 3: ('8', '9', '10'), 4: ('14', '13', '12')}
# LM13700 halves: (bias, diode bias, non-inverting, inverting, output, buffer in, buffer out); section 3 is the supply pair 11 and 6.
OTA = {1: ('1', '2', '3', '4', '5', '7', '8'), 2: ('16', '15', '14', '13', '12', '10', '9')}
# BCM857BS transistors: (base, emitter, collector)
PAIR = {1: ('2', '1', '6'), 2: ('5', '4', '3')}
# TMUX6112 channels: (source, select, drain)
CHANNELS = {1: ('3', '1', '2'), 2: ('14', '16', '15'), 3: ('11', '9', '10'), 4: ('6', '8', '7')}


def _signal() -> Sheet:
    def amp(unit, column, row, out, inv, non):
        o, i, p = SECTIONS[unit]
        return _part('opamp', 2, column, row, {o: out, i: inv, p: non}, 'input, hold, steering and output amplifiers', unit)

    def channel(unit, column, row, source, select, drain):
        s, sel, d = CHANNELS[unit]
        return _part('switch', 3, column, row, {s: source, sel: select, d: drain}, 'sampling switch, channel 1', unit)

    def half(unit, column, row, nets, role):
        return _part('ota', 6, column, row, dict(zip(OTA[unit], nets)), role, unit)

    def transistor(unit, column, row, base, emitter, collector, role):
        return _part('pair', 1, column, row, dict(zip(PAIR[unit], (base, emitter, collector))), role, unit)
    return Sheet('signal', 'Sample, hold and slew', (
        _part('jack', 2, 0, 0, {'T': 'IN_TIP', 'S': GND, 'TN': GND}, 'IN'),
        _two('1M', 2, 0.8, 0, 'IN_TIP', GND, 'IN load, on the jack side'),
        _two('4.7k', 3, 1.3, 0, 'IN_TIP', 'IN_P', 'IN series'),
        _part('clamp', 3, 2.1, 0, {'1': VEE, '2': VCC, '3': 'IN_P'}, 'IN clamp to the rails'),
        amp(1, 3.3, 0, 'IN_BUF', 'IN_BUF', 'IN_P'),
        _two('750', 4, 4.2, 0, 'IN_BUF', 'SW_IN', 'switch current limit'),
        # The hold capacitors are on the drain: the data sheet charge injection measured there hardly changes with the voltage.
        channel(1, 5.2, 0, 'SW_IN', 'SAMPLE', 'HOLD'),
        _two('10n', 9, 0, 1, 'HOLD', GND, 'hold'),
        _two('10n', 10, 0.5, 1, 'HOLD', GND, 'hold'),
        amp(2, 1.5, 1, 'HELD', 'HELD', 'HOLD'),
        # SLEW: the amplifier steers the current of the transconductance amplifier until its output equals the held value, so OUT moves at a
        # constant speed. R5 and R19 in series with C11 keep this loop stable at every speed.
        amp(4, 2.7, 1, 'STEER', 'MOVE', 'HELD'),
        _two('130k', 20, 3.6, 1, 'STEER', 'STEER_P', 'SLEW steering'),
        _two('470', 21, 4.1, 1, 'STEER_P', GND, 'SLEW steering'),
        _two('470', 22, 4.6, 1, 'STEER_N', GND, 'SLEW steering, bias current balance'),
        half(1, 5.7, 1, ('SPEED', None, 'STEER_P', 'STEER_N', 'MOVE', None, None), 'SLEW current'),
        _two('1k', 5, 6.8, 1, 'MOVE', 'MOVE_R', 'SLEW loop stability'),
        _two('750', 19, 7.3, 1, 'MOVE_R', 'SLEW', 'SLEW loop stability'),
        _two('100n-c0g', 11, 7.8, 1, 'SLEW', GND, 'slew'),
        # Speed: the matched pair makes the current fall by the same factor for every step of the slider.
        transistor(1, 0.3, 4, 'FAST', P5V, 'FAST', 'SLEW speed, reference'),
        _two('5.6k', 23, 1.1, 4, 'FAST', GND, 'SLEW speed, reference current'),
        _part('slider', 1, 2.1, 4, {'1': 'FAST', '2': 'SPEED_B', '3': 'SLOW', 'L': None, 'E': GND, 'B': 'LAMP'}, 'SLEW'),   # lamp: Bourns PTL data sheet, page 4, Circuit; L is a dummy terminal
        _two('10k', 24, 3.1, 4, 'SLOW', 'FAST', 'SLEW range'),
        _two('12.1k', 25, 3.6, 4, P5V, 'SLOW', 'SLEW range'),
        transistor(2, 4.5, 4, 'SPEED_B', P5V, 'SPEED', 'SLEW speed, output'),
        # The lamp in the slider follows OUT.
        _two('100k', 26, 0.2, 5, 'OUT', 'LAMP_P', 'lamp level'),
        _two('1k', 27, 0.7, 5, 'LAMP_P', GND, 'lamp level'),
        half(2, 1.8, 5, ('LAMP_I', None, 'LAMP_P', GND, 'LAMP', None, None), 'lamp current'),
        _two('20k', 28, 2.9, 5, VCC, 'LAMP_I', 'lamp current limit'),
        _part('lamp-diode', 6, 3.8, 5, {'1': GND, '2': 'LAMP', '3': 'LAMP'}, 'reverse current past the lamp'),
        _part('ota', 6, 4.9, 5, {'11': VCC, '6': VEE}, 'SLEW and lamp currents', 3),
        _two('100n', 12, 5.6, 5, VCC, GND, 'VCC decoupling of U6'),
        _two('100n', 13, 6.1, 5, GND, VEE, 'VEE decoupling of U6'),
        amp(3, 0.3, 2, 'DRV', 'FB', 'SLEW'),
        _two('1n', 16, 1.3, 2, 'DRV', 'FB', 'OUT loop compensation'),
        _two('1k-1206', 6, 1.9, 2, 'DRV', 'OUT', 'OUT short protection'),
        _two('10k', 7, 2.5, 2, 'OUT', 'FB', 'OUT feedback from the jack'),
        _part('jack', 3, 3.4, 2, {'T': 'OUT', 'S': GND, 'TN': None}, 'OUT'),
        _part('opamp', 2, 1.3, 3, {'4': VCC, '11': VEE}, 'input, hold, steering and output amplifiers', 5),
        _two('100n', 5, 1.8, 3, VCC, GND, 'VCC decoupling of U2'),
        _two('100n', 6, 2.3, 3, GND, VEE, 'VEE decoupling of U2'),
        *(channel(n, 1.2 + n, 3, GND, GND, GND) for n in (2, 3, 4)),
        _part('switch', 3, 6.1, 3, {'13': VCC, '4': VEE, '5': GND, '12': None}, 'sampling switch, channel 1', 5),
        _two('100n', 7, 6.8, 3, VCC, GND, 'VCC decoupling of U3'),
        _two('100n', 8, 6.8, 2, GND, VEE, 'VEE decoupling of U3')), ('SAMPLE',))


SHEETS = (_power(), _supply(), _control(), _signal())
VARIANTS = {VARIANT: ('tzdm-sh: sample and hold with slew', tuple(
    Instance(s.name, s.name, {}, {port: port for port in s.ports}) for s in SHEETS))}


def _parts(variant: str):
    sheets = {s.name: s for s in SHEETS}
    return [(designator(p, inst), inst, p) for inst in VARIANTS[variant][1] for p in sheets[inst.sheet].parts if not p.flag]


def placed(variant: str = VARIANT) -> dict[str, dict]:
    """{reference: {kind fields}} of every part with a footprint, for boards, parts lists and checks."""
    return {ref: dict(value=p.value, footprint=p.footprint.split(':')[1], sheet=inst.sheet, **p.attributes) for ref, inst, p in _parts(variant)}


def nets(variant: str = VARIANT) -> dict[tuple[str, str], str | None]:
    """(reference, pin) to KiCad net name; None is unconnected."""
    def name(inst, net):
        if net is None or net in GLOBAL:
            return net
        return f'/{inst.wiring[net]}' if net in inst.wiring else f'/{inst.name}/{net}'
    return {(ref, pin): name(inst, net) for ref, inst, p in _parts(variant) for pin, net in p.pins.items()}

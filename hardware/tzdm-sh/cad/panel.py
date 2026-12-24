"""Names and signal path printed on the panel. The positions come from layout.py; panel_art.py draws the rest."""
from __future__ import annotations

import layout as L
import panel_art as A

JOIN = (L.CX, 60.6)
PANEL = A.Panel(
    'sh', L.PANEL_W, L.PANEL_H,
    [A.Part(r, 'out' if r == 'J3' else 'in', x, y, {'J1': 'TRIG', 'J2': 'IN', 'J3': 'OUT'}[r], L.JACK_BORE_D) for r, (x, y, _) in L.JACKS.items()]
    + [A.Part('SW1', 'button', *L.BUTTON['SW1'][:2], 'SAMPLE', L.BUTTON_BORE_D, dy=4.2), A.Part('RV1', 'window', *L.SLIDERS['RV1'][:2], 'SLEW', window=(L.SLOT_W, L.SLOT_L, L.SLOT_W / 2), dy=L.SLOT_L / 2 + 2.1)],
    [['J2', JOIN, 'RV1'], ['RV1', 'J3']])

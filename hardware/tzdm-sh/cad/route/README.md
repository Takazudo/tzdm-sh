# Routing session

The committed board and `../layout.py` are the reference. This directory only records where the routing came from.

- The supply rails, the hold node and its guard ring were drawn by hand first.
- Freerouting 2.1.0 then routed the other signals: `start.ses` is its result.
- After that, parts were moved, the remaining nets were routed and most signals were redrawn by hand in `../layout.py`.
  So the session no longer matches the placement in every place.

`import_session.py OUTPUT.kicad_pcb` opens the session on the current placement, for viewing.

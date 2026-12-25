---
name: component-bourns-ptl30-10r0-103b2
description: "Resolve the exact Bourns PTL30-10R0-103B2 10 k linear 30 mm slide potentiometer with a red lamp in the lever (LCSC C17590043): identity, order codes, pins, lamp, limits, open checks. Use whenever PTL30-10R0-103B2, a panel slider, its footprint, its lamp, a substitution or bring-up is relevant."
---

# PTL30-10R0-103B2 evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A data sheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-ptl30-10r0-103b2](/docs/components/records/ptl30-10r0-103b2/): Bourns PTL30-10R0-103B2 (30 mm slide potentiometer, 45 x 9 mm body, 10 mm lever (THT))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages show only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- The lamp stands between B (+) and E (-), and L is a dummy terminal: data sheet page 4, figure Circuit. B is 40 mm away from E, in the row with terminal 3. The hole drawing on page 2 has only the names. Light the lamp of one real part before any board is ordered.
- The lamp is specified at 20 mA only. The modules give it about 1 mA; judge the brightness on a real part.
- JLCPCB lists the part for wave soldering and can order it from DigiKey (17 and 700 in stock on 2026-12-24). Ask before an order if it accepts the slider on a board with small parts close to its pads.

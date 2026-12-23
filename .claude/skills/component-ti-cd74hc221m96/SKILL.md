---
name: component-ti-cd74hc221m96
description: "Resolve the exact Texas Instruments CD74HC221M96 dual one-shot (LCSC C133954): identity, order codes, pins, limits, project nets and open checks. Use whenever CD74HC221M96, its footprint, a substitution or bring-up is relevant."
---

# CD74HC221M96 evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-cd74hc221m96](/docs/components/records/cd74hc221m96/): Texas Instruments CD74HC221M96 (SOIC-16 (D))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- Q and inverted Q are easy to confuse: 1Q is pin 13 and 2Q is pin 5. Pins 4 and 12 are the inverted outputs.
- The K factor figure has four curves without names. The pulse width budget covers all of them.
- The data sheet gives no thresholds for the Schmitt trigger at the B inputs, only the common VIH and VIL.

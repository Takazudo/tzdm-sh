---
name: component-ti-lm13700mx-nopb
description: "Resolve the exact Texas Instruments LM13700MX/NOPB dual transconductance amplifier (LCSC C174050): identity, order codes, pins, limits, project nets and open checks. Use whenever LM13700MX/NOPB, its footprint, a substitution or bring-up is relevant."
---

# LM13700MX/NOPB evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-lm13700mx-nopb](/docs/components/records/lm13700mx-nopb/): Texas Instruments LM13700MX/NOPB (SOIC-16 (D))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- See the OPEN coverage entries.
- The output current varies from 0.7 to 1.3 times the typical value from part to part, and the slew times with it.
- The output reaches 10 V at 11.4 V rails in the model of the maker. The data sheet states the range at +/-15 V only.

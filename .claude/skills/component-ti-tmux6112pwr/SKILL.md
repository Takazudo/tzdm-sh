---
name: component-ti-tmux6112pwr
description: "Resolve the exact Texas Instruments TMUX6112PWR quad analog switch (LCSC C2673384): identity, order codes, pins, limits, project nets and open checks. Use whenever TMUX6112PWR, its footprint, a substitution or bring-up is relevant."
---

# TMUX6112PWR evidence owner

Run `pnpm circuit:check`, read every local JSON record, and cite fact/source IDs with conditions and exact locators. Keep each record aligned with its inventory line and direct-routing fixture. Preserve `SOURCE UNAVAILABLE`, `UNSOURCED` and `NEEDS BENCH`; never replace exact-orderable evidence with memory, family data or same-name vendor data. A datasheet does not qualify procurement, physical fit or the circuit.

## Human component reference

- [rec-tmux6112pwr](/docs/components/records/tmux6112pwr/): Texas Instruments TMUX6112PWR (TSSOP-16 (PW))

See the [component catalog](/docs/components/catalog/) and [cross-component rules](/docs/components/integration/). The generated pages project only records selected in `circuit/publication/selection.json`; these JSON files remain the evidence source.

## Open review points

- The +/-12 V behaviour is read from typical curves; the data sheet guarantees +/-15 V only.
- The hold capacitors are on the drain, because the charge measured there hardly changes with the voltage.

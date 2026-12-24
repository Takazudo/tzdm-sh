# tzdm-sh

**Look at [tzdm-central](https://github.com/Takazudo/tzdm-central#readme) first.** It has the index of all tzdm modules, the shared parts and circuits, the common dimensions and rules, and the combined holds. This repository holds only what belongs to tzdm-sh.

Sample and hold with slew for Takazudo Modular (tzdm), Eurorack 3U. A trigger or a button press samples the input for about a quarter of a millisecond, and the output holds that voltage until the next one. SLEW, a slider with a lamp in the lever, makes the output glide to each new value.

Circuit, board and panel are drawn and checked, and the circuit is simulated. Nothing is ordered, built or measured.

- [Documentation site with 3D viewer](https://tzdm-sh.zudolab.dev/) ([source](doc/src/content/docs/project/index.mdx), [deployment](circuit/WORKFLOW.md#deployment))
- [Hardware](hardware/tzdm-sh/README.md), [shared hardware and tools](hardware/shared/README.md)
- [Workflow](circuit/WORKFLOW.md)

```sh
pnpm install
pnpm dev                       # documentation site
bash verification/validate.sh  # offline checks
bash verification/kicad.sh     # KiCad 10.0.9 checks
python3 hardware/shared/sim/run.py  # simulation: ngspice 42, downloads the TI model
node verification/browser.mjs  # page screenshots, after pnpm build; needs Playwright
```

# npktext-shape

A text shaper for the [npkgui](https://github.com/shaglama/npkgui) stack, in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick), without C libraries. It will read OpenType fonts and turn text into positioned glyphs, for every script of Unicode, and give the outlines and colours of these glyphs to a renderer.

**Next in line.** The [execution order](https://github.com/shaglama/npkgui/blob/main/roadmap/EXECUTION-ORDER.md) shows what comes before it.

## What it will do

- TrueType, CFF, variable fonts, collections, WOFF and WOFF2.
- Shaping like HarfBuzz: ligatures, kerning, marks, Arabic, the scripts of India and Southeast Asia, emoji. HarfBuzz 15.2 is the reference in its tests.
- Colour glyphs as paint commands and as pictures.
- Fonts are untrusted input: every access is checked, and work and memory have limits. No floating point.

Text arrives in runs from [npktext-bidi](https://github.com/shaglama/npktext-bidi), [npkcompress](https://github.com/shaglama/npkcompress) unpacks web fonts, and [npkrender-scene](https://github.com/shaglama/npkrender-scene) draws the glyphs.

## What's here

| | |
|---|---|
| [Blueprint](research/NPKTEXT-SHAPE-MASTER-BLUEPRINT.md) | The design, the interfaces that others rely on, the work packages and their acceptance tests |
| [Phase 0](roadmap/PHASE0-CHECKLIST.md) | Where to begin |
| `src/seed` | Small programs that pin down the riskiest arithmetic of the plan |

`scripts/verify_seed.sh` builds the seed with `npkc`, runs it at `-O0` and `-O2`, and has NIKOS check it where that is installed. It
needs Linux on x86-64 and LLVM 20.1.8.

## License

Apache-2.0. See [LICENSE](LICENSE).

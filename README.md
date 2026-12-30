# npktext-shape

[![CI](https://github.com/shaglama/npktext-shape/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npktext-shape/actions/workflows/ci.yml)

A text shaper for the [npkgui](https://github.com/shaglama/npkgui) stack, in [Nitpick](https://github.com/alternative-intelligence-cp/nitpick), without C libraries. It will read OpenType fonts and turn text into positioned glyphs, for every script of Unicode, and give the outlines and colours of these glyphs to a renderer.

**In work.** The [execution order](https://github.com/shaglama/npkgui/blob/main/roadmap/EXECUTION-ORDER.md) shows which parts exist.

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

## Tests

```sh
python3 tests/assets.py                 # fetches fonts and HarfBuzz into ~/.cache/npktext-shape
python3 tests/suite.py --references     # builds HarfBuzz, and installs fontTools there
scripts/ci.sh                           # every gate
```

It needs Linux on x86-64, LLVM 20.1.8, and [npkcompress](https://github.com/shaglama/npkcompress) and
[npktext-bidi](https://github.com/shaglama/npktext-bidi) checked out next to this repository.

## License

Apache-2.0. See [LICENSE](LICENSE), and [NOTICE](NOTICE) for HarfBuzz, whose algorithms the shaping follows.

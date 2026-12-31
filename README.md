# npktext-shape

[![CI](https://github.com/shaglama/npktext-shape/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/shaglama/npktext-shape/actions/workflows/ci.yml)

Turns text into glyphs with places, for every script of Unicode 18, and reads the OpenType fonts that it takes for that: TrueType, CFF, variable and colour fonts,
collections, WOFF and WOFF2. It is the text shaper of the [npkgui](https://github.com/shaglama/npkgui) stack, written in
[Nitpick](https://github.com/alternative-intelligence-cp/nitpick) without libc, C libraries or floating point.

It gives what HarfBuzz 15.2 gives: the same glyphs, clusters, flags, advances and offsets. Fonts are untrusted input: every access is checked, a damaged font
never ends the program, and work and memory have limits.

## What it does

| | |
| :--- | :--- |
| **Shaping** | Latin, Greek, Cyrillic, CJK and all others without rules of their own; Hangul with old letters; Hebrew; Arabic and Syriac; the nine scripts of India by the old and the new rules; about 90 scripts by the Universal Shaping Engine; Khmer, Myanmar, Thai and Lao; emoji sequences |
| **OpenType layout** | All lookups of `GSUB` and `GPOS`, `GDEF`, features for all of a text or a part, languages like `zh-Hant-HK`, feature variations; the older `kern` table; help for fonts that have no rules for marks, spaces or Arabic |
| **Lines** | Flags that say where a line can break without shaping again, where pieces can be put together, and where Arabic words can be made longer |
| **Fonts** | `.ttf`, `.otf`, `.ttc`, `.woff`, `.woff2`; names, metrics, characters with variation sequences |
| **Variable fonts** | `fvar`, `avar` 1 and 2, `gvar`, `HVAR`, `MVAR`, CFF2, `GDEF` and `GPOS` differences |
| **Outlines** | `glyf` with composites, CFF and CFF2, as lines and curves in 1/64 of a font unit |
| **Colour** | COLR 0 and 1 as paint commands, SVG documents, and the bytes of PNG and JPEG pictures (`CBDT`, `sbix`) |

Not here: hinting, vertical text, Apple's own layout tables, Graphite, and the mathematics table, whose bytes and glyphs the caller can get. Section 4.9 of the
[blueprint](research/NPKTEXT-SHAPE-MASTER-BLUEPRINT.md) has the full list, with what happens in each case.

## Use

Import the one public file by relative path from a sibling checkout:

```nitpick
use "../../npktext-shape/src/api/npktext_shape_api.npk".*;

// How wide a line of text is in bold, in font units.
func:line_width = int64(move buffer:font_file, fixed uint8[]:utf8) {
    ShapeSession:s = raw session_init(DEFAULT_SHAPE_LIMITS);
    FaceId:face = relay face_open(@s, move(font_file), 0i32);
    VariationAxisCoord[1]:bold = [VariationAxisCoord{ axis_tag: raw ot_tag(119u8, 103u8, 104u8, 116u8), value_q16: 45875200i32 }];        // wght, 700 in 16.16
    FontId:font = relay font_create(@s, face, bold[0i64...1i64]);
    ShapeProps:p = ShapeProps{ dir: Direction.Ltr, script: raw guess_script(utf8), languages: [0u32, 0u32, 0u32], cluster_level: ClusterLevel.MonotoneGraphemes, flags: 0u32 };
    Feature[1]:small_capitals = [Feature{ tag: raw ot_tag(115u8, 109u8, 99u8, 112u8), value: 1u32, byte_lo: 0u32, byte_hi: WHOLE_RUN }];
    ShapeOutcome:r = relay shape(@s, font, utf8, 0i64, utf8.len, p, small_capitals[0i64...1i64]);
    int64:width = 0i64;
    int64:i = 0i64;
    while (i < r.glyph_count) decreases (r.glyph_count - i) {
        GlyphInfo[1]:glyph = [NO_GLYPH];             // glyph_id, and cluster_byte_off: which text it stands for
        GlyphPos[1]:place = [NO_POSITION];           // x_advance, x_offset, y_offset
        discard(raw shape_output(@s, i, glyph[0i64...1i64], place[0i64...1i64]));
        width = width + (place[0i64].x_advance => int64);
        i = i + 1i64;
    }
    pass width;
};
```

| | |
| :--- | :--- |
| Session | `session_init` |
| Fonts | `face_count`, `face_open`, `face_open_sibling`, `face_close`, `face_name`, `face_axes`, `font_create`, `font_close`, `font_metrics` |
| Shaping | `shape`, `shape_output`, `guess_script`, `language_tags`, `lig_carets` |
| Characters | `nominal_glyph`, `variation_glyph`, `lookup_script`, `script_extensions` |
| Glyphs | `glyph_h_advance`, `glyph_extents`, `glyph_outline`, `glyph_color_kind`, `glyph_paint`, `glyph_bitmap`, `glyph_svg_document` |
| Raw bytes | `face_table`, `face_table_len`, `face_bytes` |

What to know before relying on it:

- **A run has one font, script, language and direction.** Cut the text into runs first, for directions with [npktext-bidi](https://github.com/shaglama/npktext-bidi).
  Give `shape` the whole paragraph and the part that the run is: letters can join across its ends.
- **Everything is in font units.** One result serves all sizes: a length in pixels is `units * size / units_per_em`.
- **Glyphs come in the order in which they are drawn from left to right.** They stay in the session until the next call of `shape`; `shape_output` copies them out.
- **`shape` always gives glyphs.** When a font asks for too much work, `SHAPE_BUDGET_EXHAUSTED` is set, and the glyphs come without its rules. Limits are in `ShapeLimits`.
- **Functions that fill a slice say how much there is.** When that is more than there was room for, call them again with more.
- **A session is for one thread.** It takes over the bytes of the font, and keeps plans for the scripts and features that were used.

## How it is tested

HarfBuzz 15.2.0, built from its pinned source, is the reference in all of this, and [fontTools](https://github.com/fonttools/fonttools) for the bytes of tables:

| | |
| :--- | :--- |
| Runs of text at random, in every script, with 623 real fonts and 1,600 made ones with rules at random | 1.4 million, all glyphs, clusters, flags and places equal |
| Lookups applied to glyphs | 6.6 million texts equal |
| Lines of HarfBuzz's own tests | 99.9 %; the rest differ by rounding at sizes other than the font's own |
| Outlines | 1.2 million glyphs within 1/100 of a font unit |
| Characters: categories, decompositions, scripts, languages, syllables | all 1,114,112 |
| Paragraphs cut where the glyphs allow it | 10,000 in more than four million pieces, each shaped alone with the same result |
| Fonts that mean harm | 100,000 damaged ones and 542 from HarfBuzz's fuzzers: no trap, no lost memory |
| Proofs | NIKOS, on 44 harnesses that give tables and texts of any content to the parsers, lookups and shapers: every memory access, division and shift is safe |

Eight faults of HarfBuzz 15.2.0 came to light on the way. `HARFBUZZ_ERRORS` in [suite.py](tests/suite.py) lists them; the reference is built without them.

Shaping takes 2 to 3.3 times as long as with HarfBuzz. Plain text in a font for programs takes a way that is three times as fast.

```sh
python3 tests/assets.py                 # fetches fonts and HarfBuzz into ~/.cache/npktext-shape
python3 tests/suite.py --references     # builds HarfBuzz, and installs fontTools there
scripts/ci.sh                           # every gate
```

It needs Linux on x86-64, LLVM 20.1.8, and [npkcompress](https://github.com/shaglama/npkcompress) and [npktext-bidi](https://github.com/shaglama/npktext-bidi) checked out
next to this repository. The proofs need NIKOS; without it `NPKTEXT_SHAPE_ALLOW_NO_NIKOS=1` leaves them out.

`scripts/build.sh -o DIR src/bin/npk_hb_shape.npk` builds a tool in the manner of `hb-shape`:

```text
$ npk_hb_shape NotoSans.ttf "office" --variations=wght=700
```

## Where things are

| | |
| :--- | :--- |
| [src/api](src/api/npktext_shape_api.npk) | What other repositories use |
| `src/sfnt` | Files, tables, metrics, variations, outlines, colours |
| `src/layout`, `src/buffer` | `GDEF`, `GSUB`, `GPOS`, and the glyphs that they work on |
| `src/shapers` | The rules of the scripts, plans, and `shape` itself |
| `src/ucd` | Unicode's data, generated by `tools` |
| [Blueprint](research/NPKTEXT-SHAPE-MASTER-BLUEPRINT.md) | The design, the interfaces that others rely on, the work packages and their acceptance tests |

## License

Apache-2.0. See [LICENSE](LICENSE), and [NOTICE](NOTICE) for HarfBuzz, whose algorithms the shaping follows.

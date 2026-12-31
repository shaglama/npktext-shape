Model: Neon
Date: 2026-12-27
Project: `npktext-shape` — Zero-Float, Memory-Safe OpenType 1.9.1 / ISO 14496-22 Font Parser, Complex-Script Shaper & Outline Engine in Nitpick
Target Repository: `https://github.com/shaglama/npktext-shape` (initial commit `c7bd6c318bd0ff32146dcdff42f56fd32cf34dc1`, `Apache-2.0`; note hyphenated repo name on GitHub)
Companion Repositories: `npktext-bidi` (`389a115`), `npkcompress` (`e934f11`), `npkimg` (`91ed846`), `npkgui` (`80aed38`)
Mandate: `safety > correctness > performance > all else` (`100% --extra-picky=no-wildx`, zero-libc, zero-float deterministic `F2Dot14`/`Q16.16` core, HarfBuzz 15.2.0 differential parity, Z3/`npkprove` + NIKOS `SAFE`)

# `npktext-shape` Master Engineering Blueprint & Agent Execution Plan

## 1. Executive Architectural Mandate & 2026 Industry Landscape

> **Repository Naming Note for Dispatch**: While informally referred to as `npktextshape`, the live GitHub repository created under `shaglama/` is **`https://github.com/shaglama/npktext-shape`** (initial commit `c7bd6c318bd0ff32146dcdff42f56fd32cf34dc1`, `Apache-2.0`), matching `shaglama/npktext-bidi` (`389a115`). All scripts and `nitpick.toml` manifests below target `shaglama/npktext-shape` while keeping Nitpick module identifiers underscore-clean (`mod:npktext_shape;`).

`npktext-shape` is Nitpick's native, zero-libc, HarfBuzz-caliber OpenType font parser, variable-font variation evaluator, complex-script shaping engine (`GSUB`/`GPOS`/`GDEF`), and vector/color-glyph extractor (`glyf`, `CFF`/`CFF2`, `COLR` v0/v1, `CPAL`, `SVG `, `CBDT`/`CBLC`, `sbix`). It sits directly downstream of `npktext-bidi` (consuming monodirectional logical UTF-8 `BidiRun` slices), delegates compressed `WOFF`/`WOFF2`/`SVG ` streams to `npkcompress`, returns `CBDT`/`CBLC`/`sbix` PNG/JPEG bitmap strikes as bytes for the caller to decode with `npkimg`, and emits positioned glyph buffers plus clean vector `OutlineSink` / color `PaintSink` commands directly to `npkgui`.

### Why `npktext-shape` Surpasses Both C++ HarfBuzz/FreeType and 2026 Rust Stacks

As of December 2026, the open-source typography landscape has undergone a major shift:
- **HarfBuzz 15.2.0 (Nov 20, 2026)** remains the conformance gold standard (6,863 in-tree shaping tests: `in-house` 5,834, `text-rendering-tests` 753, `aots` 276), and **Google Fonts' Rust stack (`Fontations`: `read-fonts` + `skrifa`, paired with `HarfRust` 0.16.2—formerly `harfruzz`—after `rustybuzz` was declared unmaintained (`RUSTSEC-2026-0206`, July 11, 2026) and archived)** has replaced FreeType inside Chromium.
- However, C and C++ font engines continue to suffer catastrophic memory-safety vulnerabilities on untrusted `.ttf`/`.otf`/`.woff2` files:
  - **FreeType `CVE-2025-27363`** (CISA KEV, CVSS 8.1, exploited in the wild): signed-`short`-to-`unsigned long` wraparound plus a static value, while parsing TrueType GX / variable-font subglyphs -> undersized heap allocation -> OOB write RCE (FreeType 2.13.0 and older).
  - **Apple CoreText / FontParser `CVE-2025-43445` (ZDI-25-1006) & `CVE-2026-84524`**: unvalidated data in glyph/font-file parsing -> OOB reads (crash or memory disclosure, usable with other bugs for code execution).
  - **HarfBuzz 12.x–15.2.0**: `hb_font_set_face()` Use-After-Free (fixed in 15.0.0; the deprecated call does nothing since 15.2.0), misaligned pointer use (fixed in 12.1.0), NULL deref on OOM (fixed in 12.3.1), unbounded `COLR` sweep-gradient memory (fixed in 14.4.0), and a heap overflow in the experimental GPU library on malicious `COLR` fonts (fixed in 14.5.1).
- Meanwhile, even `Fontations` and `HarfRust` hit `no_std` floating-point math issues (`fontations#2060` trig in `VARC`), real-world descending-`loca` font quirks (`fontations#2528`), `COLRv1` negative radial gradient radius edge cases (`fontations#2557`), an exponential-time Type 1 parser on unclosed procedures (`fontations#2330`), and work budgets that multiplied across `VARC` and `glyf`/`CFF` until they were unified (`fontations#2033`).

Checked in review: HarfBuzz 15.2.0 (20 November 2026, carrying Unicode 18.0 data), the limit constants of its `src/hb-limits.hh` quoted below, the default and Arabic feature orders, and the three CVE ids. Not re-verified: HarfRust's version, the RustSec id, the `fontations#` and `HarfRust #` issue numbers and the per-suite test counts. Where a rule or gate below mentions one of those, the rule is written out in full and stands without it, and the binding oracle everywhere is `hb-shape` built from the HarfBuzz 15.2.0 tag.

`npktext-shape` is architected to eliminate **all** of these classes from Line 1:
1. **Unified Zero-Copy SFNT + Shaping + Outline Extraction (Zero FreeType Circularity)**: A single bounds-proved big-endian `SfntCursor` parses tables in place, without copying them out of the font file, serving both OpenType shaping (`GSUB`/`GPOS`) and `glyf`/`CFF`/`CFF2`/`COLR` vector extraction for `npkgui`. The session owns the file's bytes (section 4.2): a Nitpick slice cannot be kept past the call that received it.
2. **100% Zero-Float Fixed-Point Determinism (`F2Dot14`, `Fixed 16.16`, `Q26.6`)**: Every variable-font axis normalization (`fvar` + `avar` v1.0 & optional `avar` v2.0 `ItemVariationStore`), `HVAR`/`MVAR`/`gvar` IUP delta interpolation, `GPOS` anchor/pair/cursive positioning (saturating `int32` per `HarfRust #420`), and composite-glyph `2x2` affine transform executes in pure integer `int64` arithmetic. `-O0` and `-O2` produce bit-for-bit identical glyph IDs, advances, offsets, and outline coordinates across x86-64, ARM64, and RISC-V.
3. **Multi-Layered Malicious-Font DoS Firewall**: Enforces HarfBuzz 15.2.0's verified security constants (`HB_MAX_NESTING_LEVEL = 64`, `HB_BUFFER_MAX_LEN_FACTOR = 512`, `HB_MAX_CONTEXT_LENGTH = 64`), recursive-Extension-lookup rejection, `GPOS` Type 3 cursive parent-chain cycle detection (`steps <= buf.len`), `COLRv1` cycle-checked pre-pass (**paint nothing** on cyclic graphs, the whole-glyph fallback OpenType 1.9.1 permits), `CFF`/`CFF2` `MAX_CHARSTRING_OPS`, and monotonic `TickBudget` accounting across every binary search and lookup probe.
4. **Ragel-Free Table-Driven Complex-Script DFAs in `.npk` RODATA**: Unlike HarfBuzz and HarfRust (which require external Ragel C/Rust codegen for Indic, USE, Myanmar, and Khmer syllable machines), `npktext-shape` compiles deterministic, bounds-proved table DFAs (`fixed uint16[]` transition tables generated by a zero-dependency Python offline tool from Unicode 18.0.0 UCD properties) directly into Nitpick source.

---

## 2. Mandatory Nitpick Language, Build & Verification Rules for Agents

Agents implementing Work Packages in `shaglama/npktext-shape` MUST follow these verified `npkc` (`--extra-picky=no-wildx`) rules:
1. **Syntax & Declarations**: Start files with `mod:<name>;`; include `=` and trailing `;` on `struct`, `enum`, `trait`, and `impl`; terminate **every** `enum` variant with `;`; annotate every `enum` stored inside a `#[derive(Copy)]` struct with `#[derive(Copy)]` (`D-327` / `NITPICK-TYPE-087`).
2. **Signatures & Calls**: Use `NIL(...)` + `pass NIL;` (`void` is illegal outside `extern`); never write explicit `Result<T>` return types; unwrap `never fails` calls with `raw fn(...)` and propagate fallible calls with `relay fn(...)`.
3. **Safety & Control Flow**: Single variable per line; zero implicit casts (`=>` widen, `=>!` explicit modular narrow); `is (c) : a : b` conditionals; qualified `(Enum.Variant)` arms and **`(*) { ... }`** wildcard in `pick` (never `_`); mandatory `decreases <expr>` on every `while` loop; **zero recursion** (all `GSUB`/`GPOS` nested contextual lookups, `glyf` composite components, `CFF` subroutines, and `COLRv1` paint DAG walks use explicit fixed-capacity iterative stacks!); exhaustive 14-arm `func:failsafe` (`D-179`); `exit` only in `main` and `failsafe`; avoid reserved keyword `limit` (`max_ticks` / `limits`).
4. **NIKOS Two-Stage Bitcode Pipeline**: Run the pipeline `scripts/verify_seed.sh` runs, with the same passes: `opt -passes=sroa,early-cse,correlated-propagation` -> `ikos-pp -opt=basic` -> `ikos-analyzer -d=var-pack-dbm-congruence -a=boa -a=dbz -a=nullity -a=prover`, requiring `0` errors and `0` warnings (SROA is critical so relational guards like `span = def_q16 - min_q16; if (span <= 0) ... num / span` remain in SSA registers rather than `alloca` slots!). A pass covers the entry point analysed with the inputs its harness supplies and does not model Nitpick traps; `npkc --obligations` covers those.
5. **Borrowed Slices and Output**: A slice is a second-class borrow (`TYPE_REFERENCE.md` section 9.2.1): it is passed down and returned only when rooted at a parameter, and a `ShapeSession` cannot keep a caller's slice past the call (`NITPICK-BORROW-002`). So a face is opened from an owning `buffer` that the session takes over, text is passed to every `shape` call, and every function that returns a list writes into a caller-provided slice and returns a count. There are no closures: sinks are command arrays, not callbacks.
6. **Allocation Failure Is a Trap**: `HeapOom` reaches `failsafe` and ends the process, so every size taken from a font or from the caller is compared with `ShapeLimits` before anything is allocated.

---

## 3. Repository Architecture & Frozen 15-Port Interface Contract (`PORT-SHAPE-01..15`)

### 3.1 Repository Directory Tree (`shaglama/npktext-shape`)

```text
npktext-shape/
├── LICENSE                              # Existing Apache-2.0 (commit c7bd6c3)
├── NOTICE                               # HarfBuzz's licence: its algorithms are followed step by step
├── README.md                            # Architecture, script coverage & npkgui integration guide
├── nitpick.toml                         # Pinned LLVM 20.1.8, Z3 4.16.0 / npkprove
├── tools/
│   ├── gen_unicode_shaping_tables.py    # Offline generator: Unicode 18.0.0 ccc/decomp/comp, Joining_Type, Indic_Syllabic_Category, USE categories -> src/ucd/{norm,script_join}_tables_u18.npk
│   └── gen_syllable_dfas.py             # Offline deterministic DFA compiler (Indic2, USE, Myanmar, Khmer) -> src/ucd/syllable_dfa_tables_u18.npk (zero Ragel!)
├── scripts/
│   ├── build.sh                         # Out-of-tree --extra-picky=no-wildx static builder
│   ├── ci.sh                            # Every gate; --part K/N for one machine of several
│   ├── nikos_gate.py                    # Prepares the IR for NIKOS, and judges its verdicts (used by verify_nikos.sh)
│   ├── verify_seed.sh                   # Phase-0 seed + -O0/-O2 parity + NIKOS SAFE gate
│   └── verify_nikos.sh                  # NIKOS on one harness of a program
├── src/
│   ├── contracts/
│   │   ├── handles.npk                  # PORT-SHAPE-01: FaceId, FontId (int64, 0 = NO_*)
│   │   ├── errors.npk                   # PORT-SHAPE-01: the named errors of section 3.3
│   │   ├── arrays.npk                   # Lists of a given length
│   │   ├── ot_types.npk                 # PORT-SHAPE-01: Tag, GlyphId, ScriptTag, LangTag, Direction, Feature, VariationAxisCoord, Fixed16, F2Dot14
│   │   ├── buffer_types.npk             # PORT-SHAPE-02: ClusterLevel, GlyphFlags (UNSAFE_TO_BREAK, UNSAFE_TO_CONCAT), GlyphInfo, GlyphPos, ShapeLimits
│   │   ├── outline_paint_sink.npk       # PORT-SHAPE-03: OutlineCmd (MoveTo/LineTo/QuadTo/CubicTo/Close, in 1/64 of a font unit), ColorPaintCmd (COLRv0/v1) for npkgui
│   │   └── ext_ports.npk                # PORT-SHAPE-03: The only file that imports other repositories: npktext-bidi (RunDir, lookup_mirror_cp) and npkcompress (zlib, gzip, Brotli). npkimg is not imported: bitmap strikes are returned as bytes
│   ├── session/
│   │   ├── shape_session.npk            # Reusable ShapeSession arena + LRU ShapePlan cache + TickBudget
│   │   ├── scratch.npk                  # Memory for outlines that a session keeps from glyph to glyph
│   │   ├── shaping_state.npk            # Types of what a session keeps for shaping: what is known of a face's lookups, plans, the working buffer
│   │   └── sfnt_cursor.npk              # PORT-SHAPE-04: Big-endian numbers of a table, 0 outside of it, and binary searches that end in any table
│   ├── ucd/
│   │   ├── norm_tables_u18.npk          # PORT-SHAPE-05: Unicode 18.0.0 ccc, canonical/HarfBuzz compose & decompose, Default_Ignorable, General_Category, Extended_Pictographic
│   │   ├── script_join_tables_u18.npk   # PORT-SHAPE-05: Script & Script_Extensions per code point, ISO 15924 <-> OT script tags, BCP 47 -> OT language tags, Arabic Joining_Type & ALAPH/DALATH_RISH groups, Indic & USE syllabic/positional categories
│   │   ├── syllable_dfa_tables_u18.npk  # PORT-SHAPE-05: Generated Indic2, USE, Myanmar & Khmer syllable DFA transition tables
│   │   └── ucd_lookup.npk               # PORT-SHAPE-05: The functions that read the tables: char_props, compose, decompose, lookup_script, script_extensions, script_tags, language_tags, next_syllable
│   ├── sfnt/
│   │   ├── directory_woff.npk           # PORT-SHAPE-04: SFNT (.ttf/.otf), TTC (.ttc), WOFF1 (zlib) & WOFF2 (Brotli + transformed glyf/loca & hmtx) unpacker
│   │   ├── metrics_cmap.npk             # PORT-SHAPE-06: head, maxp, hhea, hmtx, OS/2, post, name, kern (fmt 0/2/3), cmap (fmt 0, 4, 6, 10, 12, 13, 14 UVS!); vhea/vmtx deferred (section 4.9)
│   │   ├── variations.npk               # PORT-SHAPE-07: fvar, avar (v1.0 & optional v2.0), ItemVariationStore, DeltaSetIndexMap, HVAR, MVAR (VVAR deferred, section 4.9)
│   │   ├── outlines_glyf.npk            # PORT-SHAPE-08: loca + glyf (simple + iterative depth-64 composite + gvar packed deltas & IUP!)
│   │   ├── outlines_cff.npk             # PORT-SHAPE-08: CFF & CFF2 Type 2 charstring VM (bounded stack, subr depth <= 10, 200,000 steps, blend operator), and glyph_outline
│   │   ├── extents.npk                  # The box around a glyph's outline
│   │   └── color_emoji.npk              # PORT-SHAPE-09: CPAL, COLR v0 & cycle-safe COLR v1 DAG, SVG (gunzipped via npkcompress), CBDT/CBLC & sbix strikes located and returned as bytes
│   ├── layout/
│   │   ├── gdef_common.npk              # PORT-SHAPE-10: ScriptList/FeatureList/LookupList, FeatureVariations, Coverage (1/2), ClassDef (1/2), GDEF (classes, LigCaretList, MarkSets), glyph filters
│   │   ├── matching.npk                 # PORT-SHAPE-10: lookup flags, the search for the next glyph that a lookup sees, and matching the glyphs of a rule
│   │   ├── lookups.npk                  # PORT-SHAPE-11, PORT-SHAPE-12: what is known of a table's lookups beforehand, contextual rules (GSUB 5..7, GPOS 7..9) with an iterative depth <= 64, and a pass over the buffer
│   │   ├── gsub_engine.npk              # PORT-SHAPE-11: GSUB Types 1..4 and 8 + ligature and cluster rules
│   │   └── gpos_engine.npk              # PORT-SHAPE-12: GPOS Types 1..6 (saturating i32, Pair fmt 1/2, cycle-guarded Cursive 3, Mark-to-Base/Lig/Mark 4..6), and the end positions
│   ├── buffer/
│   │   ├── hb_buffer.npk                # Unified shaping Buffer, ClusterLevel (0/1/2) merge semantics, UNSAFE_TO_BREAK / UNSAFE_TO_CONCAT bit propagation
│   │   ├── glyph_props.npk              # What the scratch fields of a glyph say: its category, class, ligature, and place among marks
│   │   └── normalize.npk                # HarfBuzz-exact compose/decompose, Hangul Jamo L+V+T <-> LV/LVT, UVS fmt 14 & Default_Ignorable pipeline
│   ├── shapers/
│   │   ├── feature_map.npk              # PORT-SHAPE-13: from the features that a shaper and the user want to lookups in stages and bits in glyph masks
│   │   ├── plan_compiler.npk            # PORT-SHAPE-13: Stage-paused ShapePlan compiler & session cache, shaper dispatch, and which plain characters no lookup can begin with
│   │   ├── shape_run.npk                # PORT-SHAPE-13: `shape`, `shape_output` and `guess_script`: the way of a run through all steps, and the simple-text fast path
│   │   ├── default_hangul_hebrew.npk    # PORT-SHAPE-13: Hangul Jamo and their features (Latin, Cyrillic, Greek, CJK and Hebrew need no steps of their own here; Hebrew's order of marks is in normalize.npk)
│   │   ├── fallback.npk                 # PORT-SHAPE-13: the `kern` table, widths of spaces that the font lacks, and marks without width
│   │   ├── fallback_marks.npk           # PORT-SHAPE-13: places for marks in fonts without rules for them
│   │   ├── arabic_joining.npk           # PORT-SHAPE-13: 7-state Arabic/Syriac Joining_Type machine (isol/init/medi/med2/fina/fin2/fin3 + hardened stch)
│   │   ├── arabic_fallback.npk          # PORT-SHAPE-13: a `GSUB` table for Arabic fonts without one, from Unicode's presentation forms or for the code page 1256
│   │   ├── syllables.npk                # PORT-SHAPE-14: what shapers by syllables share: finding syllables, long ones in pieces, dotted circles, vowels that look like others
│   │   ├── indic2_shaper.npk            # PORT-SHAPE-14: Table-DFA Indic2 shaper (dev2/bng2/gur2/gjr2/ory2/tml2/tel2/knd2/mlm2: Reph, Rakar, pre-base matra)
│   │   ├── use_shaper.npk               # PORT-SHAPE-14: Universal Shaping Engine (USE), for about 90 scripts and the newest rules of the Indic ones
│   │   └── southeast_asia.npk           # PORT-SHAPE-14: Khmer, Myanmar, and Thai/Lao with the SARA AM reorderer and the marks of old Thai fonts
│   ├── api/
│   │   └── npktext_shape_api.npk        # One import for consumers, plus PORT-SHAPE-15: raw table access and glyph-level queries for external layout (OpenType MATH in npkdocview)
│   ├── seed/
│   │   └── npktext_shape_seed.npk          # Phase-0 executable contract & NIKOS proof harness
│   └── bin/
│       ├── files.npk                    # Files and arguments for the command line and the test programs
│       └── npk_hb_shape.npk             # WP-26: `hb-shape` compatible `[gid=cluster@dx,dy+ax,ay|...]` CLI for HarfBuzz differential testing
└── tests/
    ├── check_npktext_shape_plan.py      # Contract, port, and file-ownership checker
    ├── assets.lock, assets.py           # WP-00: SHA-256 and source of every external test file, and the script that fetches them; nothing external is committed
    ├── suite.py, *.npk                  # What the drivers and test programs share: building, running many cases in one process, the proof gate, and HarfBuzz as a shared library
    ├── reference.py                     # HarfBuzz through ctypes, and the fonts that the drivers compare on
    ├── hb_internals.cc                  # Doors to inner parts of HarfBuzz (its buffer, its character categories, its lookups), linked into that library
    ├── harfbuzz_exclusions.txt          # WP-26, appended by WP-27..31: test lines outside the first release, one reason each (AT-SHP-23)
    ├── harfbuzz_diff_oracle.py          # WP-26: runs npk_hb_shape against HarfBuzz 15.2.0 over the .tests files of its test/shape/data (in-house, aots, text-rendering-tests) at the pinned commit
    ├── malicious_font_fuzzer.py         # WP-31: Negative-count, billion-laughs GSUB-2, cyclic Cursive/COLRv1, descending-loca & CFF2 bomb suite
    └── wpNN_*.npk / wpNN_*.py           # Each work package's own test programs and drivers (see section 5.2)
```

### 3.2 Frozen 15-Port Contract Table (`PORT-SHAPE-01..15`)

| Port ID | Subsystem Boundary | Owner WP | Contract Surface (`src/` Path) | Downstream Consumers |
| :--- | :--- | :--- | :--- | :--- |
| `PORT-SHAPE-01` | Core `int64` Handles, OpenType Tags, Fixed-Point Scalars (`Fixed16`, `F2Dot14`), `ShapeSession` | `WP-01` | `src/contracts/{handles,ot_types}.npk`, `src/session/shape_session.npk` | All tracks, `npkgui` |
| `PORT-SHAPE-02` | `GlyphInfo`, `GlyphPos`, `ClusterLevel`, `GlyphFlags` (`UNSAFE_TO_BREAK`/`CONCAT`), `ShapeLimits` | `WP-02` | `src/contracts/buffer_types.npk`, `src/buffer/hb_buffer.npk` | Layout, Shapers, `npkgui` |
| `PORT-SHAPE-03` | `OutlineCmd` & `ColorPaintCmd` Command Arrays + the Wrappers Around `npktext-bidi` and `npkcompress` (this repository imports those two; they do not import it) | `WP-03` | `src/contracts/{outline_paint_sink,ext_ports}.npk` | `npkgui` rasterizer/GPU, WOFF/Emoji tables |
| `PORT-SHAPE-04` | Zero-Copy Big-Endian `SfntCursor`, Monotonic Binary Search & SFNT/TTC/WOFF1/WOFF2 Container Reader | `WP-05` | `src/session/sfnt_cursor.npk`, `src/sfnt/directory_woff.npk` | All SFNT & Layout parsers |
| `PORT-SHAPE-05` | Unicode 18.0.0 Static RODATA Normalization, `Joining_Type`, Indic & USE Shaping Property Tries + Syllable DFA Tables | `WP-07` | `src/ucd/{norm_tables_u18,script_join_tables_u18,syllable_dfa_tables_u18}.npk` | Normalizer & Complex Script Shapers, `npkgui` itemizer (`lookup_script`, `script_extensions`) |
| `PORT-SHAPE-06` | Static Metrics (`head`/`hhea`/`hmtx`/`OS/2`/`post`), `name`, `kern` (fmt 0/2/3) & `cmap` (fmt `0`, `4`, `6`, `10`, `12`, `13`, `14` UVS) | `WP-09` | `src/sfnt/metrics_cmap.npk` | Buffer mapper, `GPOS` fallback, `npkgui` |
| `PORT-SHAPE-07` | Pure-Integer Variable Font Engine (`fvar`, `avar` v1/v2, `ItemVariationStore`, `HVAR`/`MVAR`), Font Instances and Their Metrics and Advances | `WP-11` | `src/sfnt/variations.npk` | Metrics, `GPOS` `Device`/VarIdx, `glyf`/`CFF2` |
| `PORT-SHAPE-08` | Vector Outline Extractors (`loca`+`glyf`+`gvar` IUP & `CFF`/`CFF2` Type 2 VM -> `OutlineCmd` Sink) | `WP-14` | `src/sfnt/{outlines_glyf,outlines_cff}.npk` | `npkgui` glyph rasterizer / Slug / MSDF |
| `PORT-SHAPE-09` | Color & Emoji Tables (`CPAL`, Cycle-Safe `COLR` v0/v1, `SVG ` via `npkcompress`, `CBDT`/`sbix` Strikes Returned as Bytes) | `WP-16` | `src/sfnt/color_emoji.npk` | `npkgui` color emoji pipeline |
| `PORT-SHAPE-10` | `GDEF` (`GlyphClassDef`, `LigCaretList`, `MarkSets`), `Coverage`, `ClassDef`, `FeatureVariations` & Lookup-Flag `SkippingIterator` | `WP-18` | `src/layout/gdef_common.npk`, `src/layout/matching.npk` | `GSUB`, `GPOS`, `npkgui` intra-ligature carets |
| `PORT-SHAPE-11` | `GSUB` Engine (Lookup Types `1..8`, Iterative Nesting `<= 64`, `512x` Growth Cap, Cluster Merging) | `WP-21` | `src/layout/gsub_engine.npk`, `src/layout/lookups.npk` | `ShapePlan` executor |
| `PORT-SHAPE-12` | `GPOS` Engine (Lookup Types `1..9`, Saturating `int32`, Cycle-Safe Cursive & Mark Propagation) | `WP-24` | `src/layout/gpos_engine.npk`, `src/layout/lookups.npk` | `ShapePlan` executor |
| `PORT-SHAPE-13` | The `shape` Entry Point, `ShapePlan` Cache, Simple-Text Fast Path + HarfBuzz Normalizer + Default / Hangul / Hebrew / Arabic Joining Shapers | `WP-27` (`shape` itself is callable from `WP-26`) | `src/buffer/normalize.npk`, `src/shapers/{shape_run,plan_compiler,feature_map,default_hangul_hebrew,fallback,fallback_marks,arabic_joining,arabic_fallback}.npk` | `npkgui`, `npkterm`, `npkdocview`, `npksvg` (through its hook) |
| `PORT-SHAPE-14` | Ragel-Free Table-DFA Complex Shapers: Indic2 (`dev2..mlm2`), `USE` (SEA/Tibetan/Emoji ZWJ), Myanmar, Khmer, Thai/Lao. No new functions: `shape` picks them by the script | `WP-30` | `src/shapers/{syllables,indic2_shaper,use_shaper,southeast_asia}.npk` | Same consumers as `PORT-SHAPE-13` |
| `PORT-SHAPE-15` | Font-Level Queries for External Layout Engines: Raw Table Bytes by Tag and Glyph Extents by Glyph ID (with `PORT-SHAPE-07`/`08`/`13`, what the `MATH` typesetter in `npkdocview` needs) | `WP-31` | `src/api/npktext_shape_api.npk` | `npkdocview` (`PORT-DOC-07`, `WP-DOC-09`), `npkgui` |

### 3.3 Public Surface Other Repositories Code Against

`PORT-SHAPE-04`, `05`, `07`, `10`, `11` and `12` are also used inside this repository; consumers call only what is listed here. All lengths are in font design units with y up; `shape` does no scaling (section 4.1). Byte offsets are relative to the first byte of the paragraph slice passed to `shape`.

```nitpick
#[derive(Copy)] pub struct:FaceId = { int64:i; };   // 0 = NO_FACE. One font of a file; a collection index is chosen at open.
#[derive(Copy)] pub struct:FontId = { int64:i; };   // 0 = NO_FONT. A face at one set of variation coordinates.
#[derive(Copy)] pub enum:Direction    = { Ltr; Rtl; };                                 // vertical directions are deferred (section 4.9)
#[derive(Copy)] pub enum:ColorKind    = { Plain; ColrV0; ColrV1; Svg; Bitmap; };
#[derive(Copy)] pub enum:BitmapFormat = { Png; Jpeg; Tiff; Other; };
#[derive(Copy)] pub struct:Feature = { uint32:tag; uint32:value; uint32:byte_lo; uint32:byte_hi; };
    // value 0 = off, 1 = on, k = the k-th alternate of a GSUB type 3 lookup. byte_lo = 0 and byte_hi = 0xFFFFFFFF: the whole run.
#[derive(Copy)] pub struct:VariationAxisCoord = { uint32:axis_tag; int32:value_q16; };  // user scale, 16.16
#[derive(Copy)] pub struct:AxisInfo = { uint32:axis_tag; int32:min_q16; int32:default_q16; int32:max_q16; uint16:name_id; bool:is_hidden; };
#[derive(Copy)] pub struct:ShapeProps = {
    Direction:dir;
    uint32:script;          // ISO 15924 tag ('Latn', 'Arab', 'Zmth' for math); the caller's itemizer decides it
    uint32[3]:languages;    // OpenType language-system tags, the first that the font has counts; 0 = none. From `language_tags`
    ClusterLevel:cluster_level;
    uint32:flags;           // SHAPE_PRESERVE_DEFAULT_IGNORABLES = 1, SHAPE_REMOVE_DEFAULT_IGNORABLES = 2, SHAPE_PRODUCE_UNSAFE_TO_CONCAT = 4, SHAPE_NO_FAST_PATH = 8, SHAPE_PRODUCE_SAFE_TO_INSERT_TATWEEL = 16, SHAPE_NO_DOTTED_CIRCLES = 32
};
#[derive(Copy)] pub struct:ShapeOutcome = { int64:glyph_count; uint32:flags; };
    // SHAPE_FAST_PATH = 1, SHAPE_BUDGET_EXHAUSTED = 2
#[derive(Copy)] pub struct:FontMetrics = {
    int32:units_per_em; int32:ascender; int32:descender; int32:line_gap;
    int32:x_height; int32:cap_height;
    int32:underline_offset; int32:underline_size; int32:strikeout_offset; int32:strikeout_size;
    uint16:weight_class; uint16:width_class; bool:italic; bool:monospace;
};
#[derive(Copy)] pub struct:GlyphExtents   = { int32:x_min; int32:y_min; int32:x_max; int32:y_max; };
#[derive(Copy)] pub struct:EmbeddedBitmap = { int64:byte_lo; int64:byte_hi; BitmapFormat:format; int32:ppem; int32:origin_x; int32:origin_y; };
#[derive(Copy)] pub struct:ShapeLimits = {
    int64:max_font_bytes;            // default 256 MiB: the file, and separately the unpacked size of a WOFF or WOFF2
    int64:max_run_bytes;             // default 1 MiB of text per shape call
    int64:max_ops_factor;            // default 65536: work budget = max(524288, factor * input length), capped at 0x3FFFFFFF
    int64:max_len_factor;            // default 512: glyph cap = max(65536, factor * input length), capped at 0x3FFFFFFF
    int64:max_plans;                 // default 256 cached shape plans, least recently used evicted
    int64:max_faces;                 // default 1024
};
```

```text
PORT-SHAPE-01  session_init(ShapeLimits) -> ShapeSession
PORT-SHAPE-04  face_count(fixed uint8[]:font_file) -> int32
               face_open(ShapeSession->, buffer:font_file, int32:index) -> FaceId              // the session takes the bytes over
               face_open_sibling(ShapeSession->, FaceId, int32:index) -> FaceId                // another font of the same collection, sharing its bytes
               face_close(ShapeSession->, FaceId) -> NIL
PORT-SHAPE-05  lookup_script(uint32:cp) -> uint32                                              // ISO 15924 tag
               script_extensions(uint32:cp, uint32[]:out) -> int64
PORT-SHAPE-06  nominal_glyph(ShapeSession->, FaceId, uint32:cp) -> uint32                      // 0 = not mapped
               variation_glyph(ShapeSession->, FaceId, uint32:cp, uint32:selector) -> uint32   // 0 = no entry for the pair
               face_name(ShapeSession->, FaceId, uint16:name_id, uint8[]:out_utf8) -> int64
PORT-SHAPE-07  face_axes(ShapeSession->, FaceId, AxisInfo[]:out) -> int64
               font_create(ShapeSession->, FaceId, fixed VariationAxisCoord[]:coords) -> FontId
               font_close(ShapeSession->, FontId) -> NIL
               font_metrics(ShapeSession->, FontId) -> FontMetrics                             // static values plus MVAR
               glyph_h_advance(ShapeSession->, FontId, uint32:gid) -> int32                    // hmtx plus HVAR
PORT-SHAPE-08  glyph_outline(ShapeSession->, FontId, uint32:gid, OutlineCmd[]:out) -> int64
PORT-SHAPE-09  glyph_color_kind(ShapeSession->, FaceId, uint32:gid) -> ColorKind
               glyph_paint(ShapeSession->, FontId, uint32:gid, uint16:palette, ColorPaintCmd[]:out) -> int64
               glyph_bitmap(ShapeSession->, FaceId, uint32:gid, int32:ppem) -> EmbeddedBitmap
               glyph_svg_document(ShapeSession->, FaceId, uint32:gid, uint8[]:out) -> int64
               face_bytes(ShapeSession->, FaceId, int64:byte_lo, int64:byte_hi, uint8[]:out) -> int64
PORT-SHAPE-10  lig_carets(ShapeSession->, FontId, uint32:gid, Direction, int32[]:out) -> int64
PORT-SHAPE-13  shape(ShapeSession->, FontId, fixed uint8[]:paragraph_utf8, int64:run_byte_lo, int64:run_byte_hi,
                     ShapeProps, fixed Feature[]:features) -> ShapeOutcome
               shape_output(ShapeSession->, int64:first, GlyphInfo[]:out_info, GlyphPos[]:out_pos) -> int64
               guess_script(fixed uint8[]:utf8) -> uint32
PORT-SHAPE-15  face_table(ShapeSession->, FaceId, uint32:tag, int64:offset, uint8[]:out) -> int64
               face_table_len(ShapeSession->, FaceId, uint32:tag) -> int64                     // -1 = absent
               glyph_extents(ShapeSession->, FontId, uint32:gid) -> GlyphExtents
```

Conventions:
- A function with an `out` slice returns the number of entries the full answer has. When that exceeds `out.len`, what is in `out` is of no use (some functions have written nothing, some the first entries) and the caller retries with a larger slice (`glyph_outline`, `glyph_paint`, `glyph_svg_document`, `lig_carets`, `face_axes`, `face_name`). `shape_output`, `face_table` and `face_bytes` page instead: they write at most `out.len` entries starting at `first`/`offset`/`byte_lo` and return how many they wrote.
- `shape` leaves its result in the session until the next `shape` call; `shape_output` copies it out. The paragraph slice is passed whole so that the characters on either side of the run are available as context (Arabic joining across a style change, the `UNSAFE_TO_BREAK` check of `AT-SHP-22`).
- `shape` does not fail on a hostile font. When the work budget or the glyph cap is hit it stops applying lookups, gives the glyphs it has their nominal advances, and sets `SHAPE_BUDGET_EXHAUSTED`. A caller always gets glyphs to draw.
- Named errors: `ShapeBadFont` (`face_open`: the directory or a required table is unusable; the face is not created), `ShapeTooLarge` (a size exceeds `ShapeLimits`; nothing is allocated), `ShapeStaleHandle`, `ShapeBadRange` (offsets outside the slice, not on a code-point boundary, or `lo > hi`), `ShapeNoSlot` (`max_faces` reached).
- `glyph_bitmap` returns a byte range of the font file, read with `face_bytes`; the caller decodes it with `npkimg` (`decode_font_bitmap_strike`). `glyph_svg_document` returns the SVG text, already gunzipped; the caller renders it with `npksvg`.
- `lig_carets` returns `0` when the font has no `LigCaretList` entry for the glyph, which is the common case: the caller then divides the ligature's advance evenly among the graphemes of its cluster.
- `guess_script` returns the script of the first character whose `Script` is not `Common`, `Inherited` or `Unknown`, as `hb_buffer_guess_segment_properties` does. It exists for the command-line tool and for one-run callers; it is not itemization.

---

## 4. Deep Technical Specifications, Fixed-Point Math & DoS Defenses

### 4.1 Exact Shaping Buffer & Cluster Contract (`PORT-SHAPE-02`, `npkgui` Integration)

```nitpick
#[derive(Copy)]
pub enum:ClusterLevel = {
    MonotoneGraphemes;   // Level 0 (HarfBuzz default): merges marks/ZWJ into base cluster; strictly monotonic
    MonotoneCharacters;  // Level 1 (npkgui default!): keeps marks distinct from base until ligature/decomp; strictly monotonic
    Characters;          // Level 2: never merges clusters (non-monotonic)
};

// Bitflags on GlyphInfo.mask_flags:
pub fixed uint32:GLYPH_FLAG_UNSAFE_TO_BREAK  = 1u32;
pub fixed uint32:GLYPH_FLAG_UNSAFE_TO_CONCAT = 2u32;
pub fixed uint32:GLYPH_FLAG_SAFE_TO_INSERT_TATWEEL = 4u32;

#[derive(Copy)]
pub struct:GlyphInfo = {
    uint32:glyph_id;           // Input: Unicode codepoint; Post-cmap: 16-bit OpenType GlyphID (0 = .notdef)
    uint32:cluster_byte_off;   // Monotonic UTF-8 byte offset into caller's paragraph buffer!
    uint32:mask_flags;         // During shaping: feature mask bits. After shaping: only the GLYPH_FLAG_*
    uint32:var1;               // Shaper scratch; unspecified after shape() returns
    uint32:var2;               // Shaper scratch; unspecified after shape() returns
};

#[derive(Copy)]
pub struct:GlyphPos = {
    int32:x_advance;           // Font design units (saturating i32!)
    int32:y_advance;
    int32:x_offset;
    int32:y_offset;
    int32:var;                 // GPOS scratch (attachment chain and type); unspecified after shape() returns
};
```

- **Scratch fields**: both structs are 20 bytes, the layout of `hb_glyph_info_t` and `hb_glyph_position_t`. HarfBuzz parity needs, per glyph and moving with it through every `GSUB` insertion, deletion and merge: Unicode properties (general category, flags, combining class: 16 bits), `GDEF` glyph properties (16 bits), ligature id and component (8 bits), syllable (8 bits) and the shaper's own category and position (16 bits), plus the `GPOS` attachment chain and type. Two 16-bit fields cannot hold that, and parallel arrays would have to be permuted in step with the buffer. Consumers read `glyph_id`, `cluster_byte_off`, `mask_flags` and the four position fields only.
- **Units**: `shape` always works in font design units, as `hb-shape` does by default, and ignores `Device` tables (pixel-size hinting adjustments); `VariationIndex` deltas are applied. A shaped run is therefore independent of text size and one cached result serves every zoom level. The caller scales: `px_q6 = (units * ppem_q6 + upem / 2) / upem`, in `int64`.
- **Default ignorables and joiners**: after `GSUB`, a default-ignorable character that was not substituted becomes the font's space glyph with zero advance (it keeps its cluster, so caret mapping is unaffected; with no space glyph in the font it is deleted); `SHAPE_PRESERVE_DEFAULT_IGNORABLES` keeps its own glyph and `SHAPE_REMOVE_DEFAULT_IGNORABLES` deletes it and merges its cluster. Lookups skip `ZWJ` and `ZWNJ` under HarfBuzz's `auto_zwj` / `auto_zwnj` rules. A variation selector is consumed when `cmap` format 14 has an entry for the pair (a non-default entry gives the glyph, a default entry means the base character's own glyph) and is otherwise an ordinary default ignorable. Choosing text or emoji presentation is font selection and belongs to the caller (section 4.7).

- **Fast GUI Line-Wrapping via `UNSAFE_TO_BREAK` & `UNSAFE_TO_CONCAT`**:
  - The two flags follow HarfBuzz exactly. When a lookup applies across `[start_idx, end_idx)` (a ligature, a kerning pair with a non-zero value, a contextual match including its backtrack and lookahead), `npktext-shape` sets `GLYPH_FLAG_UNSAFE_TO_BREAK` on the cluster boundaries inside that span. When a match attempt looks past its first glyph and fails (a ligature probe that does not complete, a class pair whose value is zero, a context that stops matching), it sets only `GLYPH_FLAG_UNSAFE_TO_CONCAT` on the glyphs it inspected. `UNSAFE_TO_BREAK` implies `UNSAFE_TO_CONCAT`. As in HarfBuzz, `UNSAFE_TO_CONCAT` is computed only when the caller passes `SHAPE_PRODUCE_UNSAFE_TO_CONCAT`, because recording every failed probe costs time; `UNSAFE_TO_BREAK` is always computed. Flagging failed probes as unsafe to break would still be correct but would make most boundaries after an `f` unsafe and defeat the reuse below.
  - **Payoff for `npkgui`**: `npkgui` shapes an entire `BidiRun` once. When testing candidate word-wrap breakpoints, if `!has_flag(glyph, UNSAFE_TO_BREAK)`, `npkgui` **slices the shaped glyph array in `O(1)` without re-running `npktext-shape`**! Only when a wrap falls on an `UNSAFE_TO_BREAK` cluster (e.g., hyphenating inside an `ffi` ligature or contextual Arabic pair) does `npkgui` re-shape that local sub-segment.
  - **Longer Arabic words**: with `SHAPE_PRODUCE_SAFE_TO_INSERT_TATWEEL`, `GLYPH_FLAG_SAFE_TO_INSERT_TATWEEL` marks the glyphs before which a tatweel (`U+0640`) can be put to justify a line without changing other glyphs. These places are unsafe to break.
- **Exact RTL Buffer Lifecycle (Zero Double-Reversal)**:
  1. Receive logical-order UTF-8 slice `[run.byte_start, run.byte_end)` and `Direction.Rtl` from `npktext-bidi`.
  2. Follow HarfBuzz's order (`hb_ot_shape_internal`). If the run's direction is not the script's native horizontal direction (Latin forced RTL by an override, for example), reverse the buffer by graphemes first and shape in the native direction; step 3 then reverses only when that native direction is `Rtl`. (Digit-only runs of a natively RTL script count as LTR.)
     Next apply `L4` mirroring per character when the requested direction is `Rtl`: if the font maps the `BidiMirroring.txt` code point, substitute it; otherwise keep the character and set the `rtlm` feature mask on it. Then normalize, map `cmap`, and execute **all `GSUB` lookups in logical order** (preserving monotonically *increasing* `cluster_byte_off` during `GSUB`!).
  3. Run `GPOS` on the buffer in that same logical order (cursive and mark offset propagation take the direction as an argument), then, for a run shaped right-to-left, reverse the buffer **once**, at the end of positioning (`hb_ot_position`, HarfBuzz 15.2.0), leaving `cluster_byte_off` monotonically *non-increasing* in visual left-to-right output order!

### 4.2 Bounds-Proved Zero-Copy `SfntCursor` & Malicious Binary-Search Hardening (`PORT-SHAPE-04`)

- **Eliminating `CVE-2025-27363` & `CVE-2026-84524`**:
  - A table is a view of its bytes (`fixed uint8[]`), and a place in it is an `int64` offset from its beginning. `src/session/sfnt_cursor.npk` reads every number (`u8_at`, `u16_at`, `i16_at`, `u24_at`, `u32_at`, `i32_at`, `tag_at`); whatever lies outside of the table reads as `0`, HarfBuzz's "null" object, so a hostile offset can neither trap nor leave the table. Nothing keeps a cursor: Nitpick lends a slice to a function, not to a struct.
  - `has_records(table, at, count, size)` and `records_there(...)` compare by **division and subtraction**, so that no `offset + count * size` can wrap around.
  - `CVE-2025-27363` was not an offset wrap but a signed 16-bit count converted to an unsigned size: every `i16` count or index is checked `>= 0` and against its table's length before it is widened into a size, an allocation or a loop bound.
- **Untrusted `Coverage` / `ClassDef` / `cmap` Binary-Search Invariant**:
  - Malicious fonts purposefully supply unsorted or overlapping `RangeRecord` arrays (`startGlyphID > endGlyphID` or `range[i].start <= range[i-1].end`) to trigger infinite loops or OOB delta lookups (`cmap` format 4 `idRangeOffset` exploit!).
  - Every binary search loop uses `while (lo < hi) decreases (hi - lo)` (`mid = lo + ((hi - lo) >> 1i64)`), charges `TickBudget`, checks `rec.start <= rec.end` explicitly on the matched record, and validates the computed index (`glyph_index < num_glyphs`) before returning.
- **Real-World `loca` Tolerance (`fontations#2528` Lesson)**:
  - Follow FreeType's `tt_face_get_location`, and never reject the whole face for one bad entry:
    - Any nonzero `head.indexToLocFormat` means long (32-bit) offsets.
    - `loca[gid] > glyf_table.len`: glyph `gid` is empty.
    - `loca[gid + 1] > glyf_table.len`: for the last glyph, clamp to `glyf_table.len`; for any other glyph, `gid` is empty.
    - `loca[gid + 1] < loca[gid]` (glyphs stored out of order): the glyph is still valid. Its data runs from `loca[gid]` with `glyf_table.len` as the upper bound, and its own header and counts decide how much is read.
- **Who Owns the Font's Bytes**:
  - `face_open` takes over an owning `buffer` that holds the whole file; the caller reads the file, this library does no I/O. `.ttf`, `.otf` and `.ttc` are parsed in place. For `.woff` and `.woff2` the tables are unpacked through `npkcompress` into a second session-owned buffer and the compressed original is released. Further fonts of a collection share the bytes (`face_open_sibling`).
  - The cost: a CJK collection of more than 100 MB is resident in full. Opening a face over a caller-owned file mapping would avoid that; it needs a mapping primitive the stack does not have yet and is not in the first release.
- **Directory Hardening**:
  - At most 1,024 table records. A table whose offset lies outside of the file is absent, and one that is too long ends where the file ends, as in HarfBuzz; `head` and `maxp` must be present and well-formed or `face_open` fails with `ShapeBadFont`. Every other table is optional and its absence has a defined result (no `cmap`: every character is `.notdef`; no `hmtx`: every advance is half an em, as in HarfBuzz).
  - Tables may overlap or share bytes: every table is a read-only view and nothing is written through one, so overlap is accepted. With duplicate tags the first record wins. Checksums are not verified.
  - Sizes declared by `WOFF` and `WOFF2` headers (`totalSfntSize`, each table's `origLength` and `transformLength`) are untrusted: each is compared with `max_font_bytes` before anything is allocated, and so is what is made of them (`totalSfntSize` itself is ignored: files with a wrong one are common); the decompressor is given exactly the declared output size and producing more is an error, and the `WOFF2` `glyf`/`loca` and `hmtx` reconstruction checks `numGlyphs` and every contour and point count against the bytes left in its sub-streams before each loop.

### 4.3 Pure-Integer Variable Font Math (`PORT-SHAPE-07`, Verified in Phase-0 Seed)

- **Axis Normalization (`fvar` + `avar`)**:
  - Works in 16.16, as the OpenType variations overview requires: `mag_q16 = ((abs(user_q16 - def_q16) << 16) + (span_q16 >> 1)) / span_q16` in `int64`, sign reapplied, clamped to `[-65536, +65536]`.
  - Applies `avar` v1.0 piecewise segments to that 16.16 value (with HarfBuzz's answers for fonts that have too few pairs, pairs out of order, or several for one place). Also supports optional `avar` v2.0 (`ItemVariationStore`-backed multi-axis remapping per HarfBuzz 15.2.0 / boring-expansion-spec when `avar.majorVersion == 2`).
  - Converts to `F2Dot14` (`[-16384, +16384]`, where `16384 == 1.0`) last, with `(v_q16 + 2) >> 2` (arithmetic shift). `FeatureVariations` conditions compare against exactly this value. Dividing straight into 2.14 is one unit off for some inputs (weight 104 on a `100/400/900` axis gives `-16166`; the required value is `-16165`); the seed's `normalize_axis_f2dot14` takes the 16.16 path.
- **`ItemVariationStore` Multi-Axis Scalar Product**:
  - Keeps the region scalar with 30 bits behind the point (OpenType asks for at least 16; the seed's `ivs_axis_scalar_q16` is the single-axis case in 16.16). Per axis, `scalar = ((scalar * num) + (den >> 1)) / den` in `int64`, where `num / den` is `(coord - start) / (peak - start)` or `(end - coord) / (end - peak)`, short-circuiting immediately to `0i64` whenever any axis returns `0i64`.
  - Accumulates `delta * scalar` over all regions in `int64`, stops at `±2^61` so that no sum of a hostile font overflows, and rounds once at the end: `(acc + 2^29) >> 30`. HarfBuzz rounds with `floor(x + 0.5)`, so a half goes up, also below zero; every rounding here does the same.
- **`gvar` Packed Deltas & IUP (`Interpolation of Untouched Points`)**:
  - Applies tuple deltas to touched `(x, y)` contour + 4 phantom metric points in `int64` with 20 bits behind the point (a sum or transform stops at `±2^44`), then runs exact integer OpenType **IUP-x and IUP-y** across untouched contour points between touched neighbors along each contour.

### 4.4 `GSUB`, `GPOS`, `COLRv1` & `CFF2` Anti-Bomb Firewall (`PORT-SHAPE-08..12`)

| Attack Vector | Real-World Failure Mode | Mandatory `npktext-shape` Structural Guard |
| :--- | :--- | :--- |
| **"Billion Laughs" `GSUB` Type 2** (Chained Multiple Substitution `1 -> N`) | `64`-deep nested contextual lookups expanding 1 glyph to $16^{64}$ glyphs -> multi-GB OOM crash. | `HB_MAX_NESTING_LEVEL = 64` iterative lookup stack; `max_buffer_len = max(65536, input_len * 512)` (`HB_BUFFER_MAX_LEN_MIN`, `HB_BUFFER_MAX_LEN_FACTOR = 512`); unified `TickBudget` (`max_ops = max(524288, input_len * 65536)`, `HB_BUFFER_MAX_OPS_MIN` / `_FACTOR`), both capped at `0x3FFFFFFF`. |
| **Recursive `GSUB` Type 7 / `GPOS` Type 9 Extension** | Extension subtable pointing to `extensionLookupType == 7` (or `9`) -> infinite loop / stack overflow. | Reject `extensionLookupType == 7` in `GSUB` and `extensionLookupType == 9` in `GPOS` immediately (`HarfRust` 2026-06-20 parity). |
| **Cyclic `GPOS` Type 3 Cursive / Type 6 Mark-to-Mark Chains** | Glyph `A` attaches to parent `B` and `B` attaches to `A` -> infinite hang during offset propagation. | Iterative parent walk bounded by `steps < buf.len` + cycle break (zero recursion!). |
| **`GPOS` Positioning Integer Overflow** | Adversarial `ValueRecord` / variable deltas overflow signed `int32` (`HarfRust #420`, Aug 2026). | Widen all `GPOS` delta accumulations to `int64` and clamp to `[INT32_MIN, INT32_MAX]` (`sat_add_i32`). |
| **Cyclic or Exponential `COLRv1` Paint DAG** | `PaintColrLayers` / `PaintColrGlyph` cycle or diamond DAG blowup. | Iterative pre-flight DAG validator with `visited_active` cycle bitset (`depth <= 64`, `max_paint_nodes = 16384`, HarfBuzz's `HB_MAX_GRAPH_EDGE_COUNT`). **If a cycle or budget overflow is detected, emit `0` paint commands for that glyph**! OpenType 1.9.1 prefers skipping only the offending sub-graph (HarfBuzz 15.2.0 does that) but lets an application ignore the whole color glyph; this library takes the second option so a sink never receives a partial glyph. Do not clamp a negative radial-gradient radius to `0`: the gradient is painted only where the interpolated radius `r(w) > 0`, so truncate the color line there (`fontations#2557`). |
| **Cyclic `glyf` Composite / `CFF`/`CFF2` Subroutine Bombs** | Self-referencing or diamond-nested composite glyph, or `callsubr` fan-out (`read-fonts` caps it at depth `10` and `1,000,000` operations, `fontations#2426`). | Iterative component stack capped at `depth <= 64`, `16384` components and `200000` points per glyph; `CFF`/`CFF2` operand stack capped at `513` numbers, `callsubr` depth `<= 10`, and `max_charstring_ops = 200000` (`HB_CFF_MAX_OPS`). |
| **Mark-Skipping Scans** | A lookup with `IGNORE_MARKS` placed before 100,000 combining marks: every match attempt walks the marks again, quadratic in the run. | Every step of the `SkippingIterator` charges one tick, a match spans at most `HB_MAX_CONTEXT_LENGTH = 64` glyphs, and an exhausted budget ends lookup application for the run (`SHAPE_BUDGET_EXHAUSTED`). |
| **Counts and Sizes That Lie** (`gvar` point and delta runs, `CFF` INDEX counts, `cmap` format 12 group counts, coverage and class range counts) | A count larger than the table, or a packed run that asks for more points than the glyph has. | Each count is multiplied by its record size in `int64` and compared with the bytes that remain before the loop starts. `gvar` packed runs stop at the end of their tuple's data; a tuple that names a point the glyph does not have is skipped, and the glyph is drawn without that tuple. |
| **Offset Loops and Overlapping Tables** | An offset that points back at its own parent; two tables sharing bytes. | No parser follows offsets in an open-ended chain: Extension is unwrapped once, `COLR` runs under the DAG validator, composites and subroutines under their depth and count caps, and every other structure is entered from a validated parent a bounded number of times. Overlap is harmless to read-only views (section 4.2). |

**What bounds every loop.** Each `while` takes its `decreases` measure from one of three sources: a count already checked against the bytes that remain, the remaining length of the input, or an explicit fuel counter (`TickBudget`, a depth cap, a per-glyph cap). No loop is bounded only by a number read from the font and not yet checked. `ShapeLimits` holds the caller-adjustable values with HarfBuzz's defaults; a toolkit that shapes untrusted fonts interactively may lower `max_ops_factor`, and the command-line tool keeps the defaults so that results stay comparable with `hb-shape`.

### 4.5 Ragel-Free Table-Driven Complex-Script Shapers (`PORT-SHAPE-13..14`)

1. **Default, Hangul & Hebrew (`default_hangul_hebrew.npk`)**:
   - Standard feature pipeline (`rvrn`, pause, `ltra`/`ltrm` or `rtla`/`rtlm`, `frac`/`numr`/`dnom`, `rand`, the shaper's own features, then `abvm`/`blwm`/`ccmp`/`locl`/`mark`/`mkmk`/`rlig` and, in horizontal text, `calt`/`clig`/`curs`/`dist`/`kern`/`liga`/`rclt`; vertical text gets `vert` instead).
   - **Hangul**: Algorithmic Unicode §3.12 decomposition/composition (`SBase = 0xAC00`, `LCount = 19`, `VCount = 21`, `TCount = 28`, `NCount = 588`, `SCount = 11172`), scoping `ljmo`/`vjmo`/`tjmo` and `calt`-suppression strictly to Hangul Jamo characters (HarfBuzz 14.3.0 parity).
2. **Arabic & Syriac (`arabic_joining.npk`)**:
   - Exact 7-state HarfBuzz joining state machine (`arabic_state_table`) with six input columns: `Joining_Type` `U`, `L`, `R`, `D` (`C` counts as `D`; `T` transparent marks are skipped) plus the `Joining_Group` columns `ALAPH` and `DALATH_RISH`, without which `med2`/`fin2`/`fin3` cannot be chosen. It assigns per-glyph action tags (`isol`, `init`, `medi`, `med2`, `fina`, `fin2`, `fin3`), with staged execution, a pause after each stage: `stch`; `ccmp` + `locl`; `isol`; `fina`; `fin2`; `fin3`; `medi`; `med2`; `init`; `rlig` (pause after it for the Arabic script only); `calt`; `liga` + `clig` + `mset`; plus bounded Syriac Abbreviation Mark (`SAM` `stch`) stretching.
   - N'Ko, Mongolian and the other joining scripts outside Arabic/Syriac go through `USE`, which takes its `isol`/`init`/`medi`/`fina` masks from this machine.
3. **Indic2 (`dev2`, `bng2`, `gur2`, `gjr2`, `ory2`, `tml2`, `tel2`, `knd2`, `mlm2` — `indic2_shaper.npk`)**:
   - Offline generator `tools/gen_syllable_dfas.py` compiles the exact Indic consonant/vowel/standalone/broken-cluster regular expressions into a flat `fixed uint16[]` DFA transition table (`state * NUM_INDIC_CATS + cat -> next_state_and_accept_tag`).
   - Executes exact 3-phase Indic shaping:
     - Syllable segmentation, `locl` + `ccmp`, then initial reordering (base consonant search, pre-base `Matra` to the syllable start, `Reph` and below/post-base consonants to their pre-`GSUB` positions);
     - The basic features one at a time, a pause after each: `nukt`, `akhn`, `rphf`, `rkrf`, `pref`, `blwf`, `abvf`, `half`, `pstf`, `vatu`, `cjct`; then final reordering (pre-base `Matra` next to the base, `Reph` target position per script/font rule, pre-base-reordering `Ra`, `Halant`/explicit virama boundaries);
     - Final GSUB, all together (`init`, `pres`, `abvs`, `blws`, `psts`, `haln`, `calt`, `clig`; `liga` is off) + `GPOS` (`dist`, `abvm`, `blwm`, `kern`, `mark`, `mkmk`).
4. **Universal Shaping Engine (`USE`, `use_shaper.npk`), Myanmar, Khmer, Thai/Lao (`southeast_asia.npk`) & Emoji ZWJ**:
   - Same Ragel-free `fixed uint16[]` table-DFA architecture for `USE` (covering Tibetan, Javanese, Balinese, Buginese, Sundanese, Chakma, Siddham, Grantha, N'Ko, Mongolian, and Indic fonts whose chosen script tag ends in `3`, such as `dev3`), dedicated `mym2` (Myanmar) and `khmr` (Khmer coeng) syllable DFAs, and Thai/Lao `SARA AM` (`U+0E33` / `U+0EB3`) decomposition & nikahit-before-tone-mark reordering.
   - **Emoji `ZWJ` / Skin-Tone Modifier / Regional Indicator Flag / Keycap / Tag** sequences are not a `USE` syllable type: they stay in the Default shaper. `shape_run.npk` has the grapheme-continuation pass that makes each sequence one cluster before shaping; the font's own `ccmp`/`liga` lookups form the ligature glyph.
5. **Which Shaper a Script Has**:
   - `shape` decides by `ShapeProps.script` and the tag under which the font's `GSUB` has its rules, as HarfBuzz does: a font that has rules only for any script (`DFLT`) or for Latin gets the Default shaper for all but Arabic, Hangul, Hebrew, Thai, Lao and Khmer; a tag that ends in `3` means `USE`; Myanmar fonts with the old tag `mymr` get the Default shaper. A script that needs no steps of its own has the Default shaper too.
   - The packages came one after the other: `WP-26` (Default, Hangul, Hebrew), `WP-27` (Arabic, Syriac, which completes `PORT-SHAPE-13`), `WP-28`, `WP-29`, `WP-30` (`PORT-SHAPE-14`). Each adds its wishes, its masks and its pauses to `plan_compiler.npk` and `shape_run.npk`.
6. **Fallbacks**:
   - Included, in `WP-26`: glyph classes synthesized from General_Category when the font has no `GDEF` `GlyphClassDef` (HarfBuzz's `hb_synthesize_glyph_classes`); the legacy `kern` table (formats 0, 2 and 3, crosswise values too), applied only when the chosen script and language have no `GPOS` `kern` feature; widths for the fixed-width space characters `U+2000..U+200A`, `U+202F`, `U+205F`, `U+3000` when the font lacks them; places for marks above, below and beside their base, from the boxes of the outlines and the combining classes, for fonts whose `GPOS` has no lookups for the script.
   - One difference from HarfBuzz: it measures the pictures of `CBDT`, `sbix` and `COLR` for those places, this library measures outlines alone.
   - Included, in `WP-27`: Arabic in fonts without `isol`, `init`, `medi` and `fina`. When such a font has the presentation forms of Unicode, or looks like one for the Windows code page 1256, a small `GSUB` table is made for it, kept with the face, and applied by the same engine.
7. **Where the Syllable Machines and Category Tables Come From**:
   - The regular expressions are those of HarfBuzz 15.2.0's `hb-ot-shaper-{indic,use,myanmar,khmer}-machine.rl`, and the category tables are the UCD properties plus the override lists in HarfBuzz's `gen-indic-table.py`, `gen-use-table.py` and `gen-vowel-constraints.py` (MIT licence; the generated files carry the attribution). The UCD alone does not reproduce them, which is why `AT-SHP-06` compares the categories with HarfBuzz's generated tables.
   - A Ragel scanner takes the longest match and falls back to the last accepting state. The table runner must do the same: remember the position and tag of the last accept, and rewind to it when the machine has no transition.
   - `tools/gen_unicode_shaping_tables.py` also generates the BCP 47 to OpenType language-tag table from HarfBuzz's `hb-ot-tag-table.hh`, with its rules for names with a script, a region or a variant: `zh-Hant-HK` has other tags than `zh`.

### 4.6 Shape Plans, Font Instances & the Simple-Text Fast Path (`PORT-SHAPE-13`, `WP-26`)

- **Font instance (`FontId`)**: a face plus normalized coordinates (`F2Dot14` per axis, after `avar`). It owns what depends on the coordinates: the `FeatureVariations` record index for `GSUB` and for `GPOS`, `1,024` advances that are found by glyph number when the font is at other coordinates than its own, and, for the fast path, the advances of the 95 printable ASCII characters, filled through the same `hmtx` + `HVAR` (or `gvar` phantom-point) function the full pipeline uses. A static font has one instance with no coordinates.
- **Shape plan**: the ordered lookup list with masks and pauses for one (face, script, language, direction, feature tags and values, `GSUB` variations index, `GPOS` variations index). In stages, lookups run in the order of the table, each once; bits in the masks are given out as in HarfBuzz, which shows when two features share a lookup of alternates. The key holds the two variations indices, not the coordinates: animating a weight axis changes the coordinates every frame but rarely crosses a `FeatureVariations` condition, so the plan is reused, as in HarfBuzz. A consumer that expects a cache "keyed by variation coordinates" gets this by passing its `FontId`. The cache is per session, holds `max_plans` plans, evicts the least recently used, and `face_close` drops that face's plans. Byte ranges of ranged features are not part of the key; they become per-glyph masks at shape time. Newer `FeatureVariations` (version 1.1) choose single lookups by the coordinates; for a face with such a table the plan belongs to one font instance.
- **Inert glyph set**: compiling a plan for the Default shaper and left-to-right text also notes the glyph of each of the 95 printable ASCII characters, or that it isn't inert. It is when the glyph's `GDEF` class is not Mark and the glyph is in the first-glyph coverage of no lookup the plan applies: every `GSUB` and `GPOS` subtable with Extension unwrapped, and the left glyph of every pair when the legacy `kern` table is in use. Every lookup of every type begins by looking the current glyph up in a coverage table, so a run made only of inert glyphs cannot be changed by any lookup, whatever its neighbours are.
- **Lookup filters**: when a face's layout tables are first used, each lookup and each subtable gets a small filter over the glyph ids of its first-glyph coverage (three 64-bit masks indexed by different shifts of the glyph id, the idea of HarfBuzz's set digest; 24 bytes each). A glyph that fails the filter skips the lookup without a coverage search. The filter has no false negatives, so it cannot change a result; without it every glyph pays a binary search in every lookup of the plan.
- **Fast path**: `shape` takes it when the plan's shaper is the Default shaper, the direction is `Ltr`, every byte of the run is printable ASCII (`0x20..0x7E`) and every glyph it maps to is inert. Features for a part of the run don't matter, because no lookup of the plan, theirs included, can begin at such a glyph. It writes one glyph per byte (cached glyph id and advance, the byte's offset as its cluster, flags `0`) and sets `SHAPE_FAST_PATH`: no normalization, no lookup. If the test fails anywhere, the whole run takes the full pipeline; splitting the run there would be wrong, because a lookup that starts on a later glyph may look back over inert ones. Printable ASCII has no marks, no default ignorables and nothing to compose, so the result is identical to the full pipeline's, and `AT-SHP-25` checks that on every run that takes the path.
- **What it covers**: fully, a monospaced font with no layout tables; in a programming font with ligatures, every run without the punctuation that starts a ligature or alternate; in a kerned text font, little, because most letters start a kerning pair, and there the answer is the caller's cache of shaped words. A plan may widen the inert set by proving that a covered glyph's lookups cannot match when the next glyph is ASCII (for example `ccmp` on `i` and `j`, which needs a following mark); the equality check of `AT-SHP-25` is what any such refinement must pass.
- **Advice to callers that shape at volume** (`npkterm`, the code editor): shape units no longer than a word or a stretch of cells with the same attributes, so that one `->` does not take a whole line off the fast path, and cache shaped units by font and text. `npkterm` owns cell widths (`wcwidth`); it places each cluster at its cell and uses the advance only to detect a glyph wider than its cells. `FontMetrics.monospace` (from `post.isFixedPitch`) and `glyph_h_advance` give it the cell width.
- **Long runs**: a run longer than `max_run_bytes` fails with `ShapeTooLarge` before anything is allocated. The caller splits it at a space or line-break opportunity; if, shaped with `SHAPE_PRODUCE_UNSAFE_TO_CONCAT`, the glyphs on both sides of the seam come back without `GLYPH_FLAG_UNSAFE_TO_CONCAT`, the pieces are exactly what one call would have produced, otherwise it moves the seam.

### 4.7 Ownership of Unicode Data, Itemization and Emoji

One owner each. The lower tier owns what it needs and the higher tier imports it.

| Item | Owner | Notes |
| :--- | :--- | :--- |
| Bidi_Class, paired brackets, mirroring pairs | `npktext-bidi` `PORT-BIDI-03` | This repository calls `lookup_mirror_cp` for `L4` and carries no mirroring table. This and the `RunDir` type are all it takes from `npktext-bidi`. |
| General_Category, combining class, decomposition and composition, Default_Ignorable, Script, Script_Extensions, Joining_Type and Joining_Group, Indic and USE categories, Extended_Pictographic | This repository, `PORT-SHAPE-05` | `lookup_script(cp)` and `script_extensions(cp, out)` are exported for the itemizer. `npkgui` does not generate a second Script table. |
| Grapheme_Cluster_Break, Indic_Conjunct_Break, Line_Break, East_Asian_Width, Emoji_Presentation, Emoji_Modifier_Base | `npkgui` (`uax_tables_u18.npk`); `npkterm` for cell width | Not needed for shaping. A grapheme table that folds Extended_Pictographic into its class values is derived data from the same UCD files, not a second owner. |
| Script itemization (resolving Common and Inherited, paired punctuation), font fallback, text or emoji presentation, where to split a long run | `npkgui` `PORT-GUI-03` and `PORT-GUI-05` | `shape` takes the script as input and never changes it. `guess_script` is a convenience for one-run callers. |
| Grapheme clusters for carets, selection and line breaking | `npkgui` `PORT-GUI-04` (UAX #29) | The caller's caret stops are its grapheme boundaries that are also cluster boundaries in the shaped output. |
| Keeping a sequence in one shaping cluster | This repository (`WP-29` for the emoji part, `WP-26` for marks) | HarfBuzz's continuation marking: marks, `ZWJ` followed by an Extended_Pictographic character, emoji modifiers `U+1F3FB..U+1F3FF`, the second of a regional-indicator pair, tag characters `U+E0020..U+E007F`, the halfwidth voiced sound marks. It is deliberately less than UAX #29 and serves only to keep a sequence together when an RTL buffer is reversed and when clusters merge. |
| OpenType `MATH` parsing and math layout | `npkdocview` `PORT-DOC-07` and `PORT-DOC-08` | This repository supplies bytes and glyph services (section 4.8). |
| Embedding levels and visual order | `npktext-bidi` | `shape` receives one direction per run. |

Every table in the stack is generated from Unicode 18.0.0. A version change is made in all repositories together.

### 4.8 Font-Level Queries for External Layout (`PORT-SHAPE-15`, `WP-31`)

`npkdocview` lays out mathematics from the font's `MATH` table and owns that parser. What it needs from this repository:
- **Table bytes**: `face_table_len` and `face_table` give any table by tag, copied out in pages, because a view of session-owned bytes cannot be handed to another repository to keep. For WOFF and WOFF2 these are the unpacked bytes.
- **Glyph services by glyph id**, since `MathVariants` and `GlyphAssembly` name glyphs, not characters: `glyph_h_advance` (`PORT-SHAPE-07`), `glyph_outline` (`PORT-SHAPE-08`) and `glyph_extents`, the ink box (the `glyf` header box when the instance has no variation, otherwise the bounds of the varied outline; for `CFF` and `CFF2`, the bounds found by running the charstring).
- **Math shaping**: `shape` with script `Zmth` (OpenType tag `math`) runs the Default shaper. `ssty` (value 1 for script size, 2 for script-script size), `flac` and `dtls` are ordinary entries of `features`; a feature value above 1 selects that alternate in a type 3 lookup and counts as "on" for every other type, as in HarfBuzz.

### 4.9 Out of Scope for the First Release

Listed so that each absence is a decision a consumer can plan around. Each item is skipped safely (the table is ignored, or the request is refused with a named error) and never half-parsed.

| Not in the first release | Effect |
| :--- | :--- |
| TrueType bytecode hinting (`fpgm`, `prep`, `cvt `, glyph instructions), `CFF` hints beyond parsing and skipping the operators, auto-hinting, `gasp`, `hdmx`, `VDMX`, `LTSH`, `Device` tables | Outlines and positions are unhinted at every size. `npkgui` relies on anti-aliasing, subpixel positioning and its optional stem darkening. |
| Vertical layout: top-to-bottom directions, `vhea`, `vmtx`, `VORG`, `VVAR`, `vert`, `vrt2`, `vkrn` | `Direction` has `Ltr` and `Rtl` only. `WP-08` and `WP-11` do not read the vertical tables; the `vert` mention in section 4.5 describes HarfBuzz's pipeline and is not implemented. |
| Apple AAT (`morx`, `mort`, `kerx`, `ankr`, `trak`, `feat`, `ltag`, state machines in `kern`) | A font with only AAT layout is shaped from `cmap` and `hmtx` alone. AAT test directories are excluded from `AT-SHP-23`. |
| Graphite (`Silf`), `JSTF`, `BASE` | No justification alternates. The caller aligns baselines between scripts from ascent and descent. |
| `MATH` parsing | Owned by `npkdocview` (section 4.8). |
| Boxes of pictures for fallback mark positioning | In a font of pictures alone that has no `GPOS`, marks stay where they are. |
| `cmap` formats 2 and 8 | Skipped, as in HarfBuzz. A font with nothing else maps every character to `.notdef`. |
| `EBDT`/`EBLC` monochrome and grey bitmaps, bitmap-only fonts, Type 1 and other non-SFNT files, `VARC`, rendering of `SVG ` glyphs (the document is returned, section 3.3) | `face_open` fails with `ShapeBadFont` on a non-SFNT file; the tables are ignored. |

---

## 5. Master Granular Execution Plan (`32` WPs, `15` Ports, `26` Acceptance Gates)

### 5.1 Execution Topologies: 6-Way Parallel Swarm OR Single-Writer Linear Duet

- **Stage 0 (`WP-00..WP-03`, Sequential)**: Build/NIKOS scripts, frozen `PORT-SHAPE-01..03` contracts, `ShapeSession` arena, `hb_buffer.npk` core container, and NIKOS-verified Phase-0 seed.
- **Stages 1–3 (`WP-04..WP-30`, 6 Zero-Collision Parallel Worker Tracks `A..F`)**:
  - **Track A (`src/session/sfnt_cursor.npk`, `src/sfnt/{directory_woff,metrics_cmap,variations}.npk`)**: `WP-04..WP-05`, `WP-08..WP-11` (`PORT-SHAPE-04`, `PORT-SHAPE-06`, `PORT-SHAPE-07`).
  - **Track B (`tools/*`, `src/ucd/*`)**: `WP-06..WP-07` (`PORT-SHAPE-05` Unicode 18.0.0 normalization/joining/Indic/USE tables & Ragel-free DFA compiler).
  - **Track C (`src/sfnt/{outlines_glyf,outlines_cff,color_emoji}.npk`)**: `WP-12..WP-16` (`PORT-SHAPE-08` `glyf`/`gvar`/`CFF`/`CFF2` outlines + `PORT-SHAPE-09` `COLR` v0/v1, `SVG `, `CBDT`/`sbix`).
  - **Track D (`src/layout/gdef_common.npk`, `src/layout/matching.npk`, `src/layout/lookups.npk`, `src/layout/gsub_engine.npk`)**: `WP-17..WP-21` (`PORT-SHAPE-10` `GDEF`/Common + `PORT-SHAPE-11` `GSUB` Types `1..8`).
  - **Track E (`src/layout/gpos_engine.npk`)**: `WP-22..WP-24` (`PORT-SHAPE-12` `GPOS` Types `1..9`).
  - **Track F (`src/buffer/normalize.npk`, `src/shapers/*`)**: `WP-25..WP-30` (`PORT-SHAPE-13` & `PORT-SHAPE-14` Normalizer, `ShapePlan`, the `shape` entry point and fast path, Default/Hangul/Hebrew/Arabic, Indic2, USE/SEA/Emoji), plus `src/bin/npk_hb_shape.npk` and `tests/harfbuzz_diff_oracle.py`, which `WP-26` writes because `AT-SHP-18..21` need them.
- **Stage 4 (`WP-31`, Convergence)**: Public facade `npktext_shape_api.npk` with `PORT-SHAPE-15`, the malicious-font fuzz suite, the full run of the differential oracle against `hb-shape` 15.2.0 over HarfBuzz's `in-house`, `aots` and `text-rendering-tests` suites (every `.tests` line found at the pinned tag; the script reports the count), and NIKOS `SAFE` signoff.
- **Needs across tracks and repositories**:
  - Track D starts when Track A has landed `WP-05`; `WP-18` also needs `WP-10` (the `ItemVariationStore` evaluator, for variable carets). Neither waits for `WP-11`.
  - Tracks C and E and `WP-25` start when Stage 1 is complete. `WP-26` needs `WP-21`, `WP-24` and `WP-25`.
  - `src/contracts/ext_ports.npk` binds `lookup_mirror_cp` (`npktext-bidi` `PORT-BIDI-03`) and one-shot zlib, gzip and Brotli decoding (`npkcompress` `PORT-CMP-11`) in Stage 0: both repositories were finished before this one was started, so no stubs were written.
  - A consumer can integrate at `WP-27` (`PORT-SHAPE-13` complete: `shape` with Default, Hangul, Hebrew, Arabic and Syriac, every other script with the Default shaper), importing the port files directly; `WP-28..31` change no signature.

### 5.2 Master Work-Package Table (`WP-00..WP-31`)

| WP ID | Stage / Track | Model Tier | Owned Paths (Zero Collision) | Ports (`Consumes -> Provides`) | Granular Deliverable & Verification Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `nitpick.toml`, `scripts/build.sh`, `scripts/verify_seed.sh`, `scripts/verify_nikos.sh`, `scripts/ci.sh`, `tests/assets.lock`, `tests/assets.py`, `tests/suite.py`, `tests/check_npktext_shape_plan.py` | `NONE -> NONE` | Out-of-tree `npkc --extra-picky=no-wildx` builder + SROA->`ikos-pp`->`ikos-analyzer` NIKOS script + plan checker; the asset fetcher (HarfBuzz at tag `15.2.0` with its `test/shape/data` and `test/fuzzing/fonts`, and each font a gate names, every file pinned by URL and SHA-256 in `tests/assets.lock`), HarfBuzz built from it as a shared library, which the drivers call in process, and fontTools in a virtual environment (`AT-SHP-01`, `AT-SHP-02`). |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/contracts/ot_types.npk`, `src/session/shape_session.npk`, `src/seed/npktext_shape_seed.npk` | `NONE -> PORT-SHAPE-01` | Frozen `int64` handles, OpenType tags, `Fixed16`/`F2Dot14`, `ShapeSession` with its files, faces and font instances (the plan cache comes with `WP-26`), and the budget of a call, and NIKOS-verified Phase-0 seed (`AT-SHP-01..03`). |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/buffer_types.npk`, `src/buffer/hb_buffer.npk` | `PORT-SHAPE-01 -> PORT-SHAPE-02` | Unified `Buffer` (`GlyphInfo[]`, `GlyphPos[]`, out-buffer ping-pong swap), `ClusterLevel` `0/1/2` mergers, `UNSAFE_TO_BREAK`/`CONCAT` bit helpers, `ShapeLimits` and `session_init`, which adds the two buffers to the session (`AT-SHP-04`). |
| `WP-03` | `Stage 0` | `TIER-M` | `src/contracts/outline_paint_sink.npk`, `src/contracts/ext_ports.npk` | `PORT-SHAPE-01, PORT-SHAPE-02 -> PORT-SHAPE-03` | `OutlineCmd` & `ColorPaintCmd` command records for `npkgui` + `ext_ports.npk`, the only file that imports `npktext-bidi` (`RunDir`, `lookup_mirror_cp`) and `npkcompress` (zlib, gzip, Brotli decoding), bound from the start, because both repositories were finished first; `npkimg` is not imported (`AT-SHP-04`). |
| `WP-04` | `Stage 1 / Track A` | `TIER-M` | `src/session/sfnt_cursor.npk` | `PORT-SHAPE-01 -> NONE` | Subtraction-guarded big-endian `SfntCursor` (`u8`/`u16`/`i16`/`u24`/`u32`/`Tag`/`F2Dot14`) + monotonic-checked binary-search primitives (`AT-SHP-05`). |
| `WP-05` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/directory_woff.npk` | `PORT-SHAPE-01, PORT-SHAPE-03 -> PORT-SHAPE-04` | SFNT (`.ttf`/`.otf`), `ttcf` Collection (`.ttc`), `WOFF1` (zlib) & `WOFF2` (Brotli + transformed `glyf`/`loca` and `hmtx` reconstruction via `PORT-SHAPE-03`), with `face_count`, `face_open`, `face_open_sibling`, `face_close` and the directory checks of section 4.2. SFNT and TTC land first; the WOFF parts land when `ext_ports.npk` is bound (`AT-SHP-05`). |
| `WP-06` | `Stage 1 / Track B` | `TIER-H` | `tools/gen_unicode_shaping_tables.py`, `tools/gen_syllable_dfas.py` | `NONE -> NONE` | Zero-dependency Python 3 Unicode 18.0.0 property trie compiler & Ragel-free Indic2 / USE / Myanmar / Khmer deterministic DFA compiler (`AT-SHP-06`). |
| `WP-07` | `Stage 1 / Track B` | `TIER-M` | `src/ucd/norm_tables_u18.npk`, `src/ucd/script_join_tables_u18.npk`, `src/ucd/syllable_dfa_tables_u18.npk` | `PORT-SHAPE-01 -> PORT-SHAPE-05` | Compact static RODATA tables for `ccc`, HarfBuzz compose/decompose exceptions, ISO 15924<->OT tags, `Joining_Type` + `ALAPH`/`DALATH_RISH` groups, Indic & USE categories, and the generated syllable DFAs (`AT-SHP-06`). |
| `WP-08` | `Stage 1 / Track A` | `TIER-M` | `src/sfnt/metrics_cmap.npk` (Part 1: Metrics & kern) | `PORT-SHAPE-01, PORT-SHAPE-04 -> NONE` | `head`, `maxp`, `hhea`, `hmtx`, `OS/2`, `post`, `name`, and legacy `kern` format 0/2 reader (`vhea`/`vmtx` deferred, section 4.9). Ascender, descender and line gap come from the `OS/2` typographic fields when `fsSelection` bit 7 (`USE_TYPO_METRICS`) is set, otherwise from `hhea`, and from the `OS/2` typographic fields when the `hhea` values are all zero. `face_name` prefers the Windows Unicode record in language `0x0409`, then any Unicode record, then Mac Roman (`AT-SHP-07`). |
| `WP-09` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/metrics_cmap.npk` (Part 2: cmap) | `PORT-SHAPE-01, PORT-SHAPE-04 -> PORT-SHAPE-06` | Hardened `cmap` subtable selector & readers for Format `4` (`idRangeOffset`-safe), Format `12`, Format `13`, and Format `14` (UVS default/non-default): `nominal_glyph`, `variation_glyph`. The selector takes what HarfBuzz takes: `(3,0)` for symbol fonts (whose characters are also at `U+F000`, or at the private codes of Arabic fonts for Windows 3.1), then the first of `(3,10)`, `(0,6)`, `(0,4)`, `(3,1)`, `(0,3)`, `(0,2)`, `(0,1)`, `(0,0)`, then the Macintosh ones (Mac Roman, or ASCII alone); a subtable that isn't whole or has another format than `0`, `4`, `6`, `10`, `12` or `13` is passed over (`AT-SHP-07`). |
| `WP-10` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/variations.npk` (Part 1: fvar/avar/IVS) | `PORT-SHAPE-01, PORT-SHAPE-04 -> NONE` | Pure-integer `fvar` normalization, `avar` v1.0 & optional v2.0, `ItemVariationStore` region scalar evaluator & `DeltaSetIndexMap` (`AT-SHP-08`). |
| `WP-11` | `Stage 1 / Track A` | `TIER-M` | `src/sfnt/variations.npk` (Part 2: HVAR/MVAR, font instances) | `PORT-SHAPE-01, PORT-SHAPE-04, PORT-SHAPE-06 -> PORT-SHAPE-07` | Fast variable advance/side-bearing & font-wide metric delta evaluators (`HVAR`, `MVAR`; `VVAR` deferred), `face_axes`, `font_create`, `font_close`, and the instance form `font_metrics` built on `WP-08`'s static readers (`AT-SHP-08`). `glyph_h_advance` is in `outlines_glyf.npk`, because a font without `HVAR` has its advances in the outlines. |
| `WP-12` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_glyf.npk` (Part 1: Simple & Composite) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-06 -> NONE` | Tolerant `loca` + TrueType `glyf` simple contour quadratic B-spline midpoint expander + iterative depth-`64` `F2Dot14` affine composite walker (`AT-SHP-09`). |
| `WP-13` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_glyf.npk` (Part 2: gvar & IUP) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> NONE` | `gvar` packed tuple-variation decoder + exact integer `IUP-x`/`IUP-y` untouched-point interpolation & phantom-point advance fallback (`AT-SHP-09`). |
| `WP-14` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_cff.npk` | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> PORT-SHAPE-08` | `CFF` & `CFF2` INDEX parser + Type 2 charstring interpreter (stack `<=513` numbers with 20 bits behind the point, subr depth `<=10`, `MAX_CHARSTRING_OPS`, `CFF2` `blend` var-deltas -> `OutlineCmd`), and `glyph_outline`, which uses `glyf`, else `CFF2`, else `CFF` (`AT-SHP-10`). |
| `WP-15` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/color_emoji.npk` (Part 1: CPAL & COLR v0/v1) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> NONE` | `CPAL` palettes, `COLR` v0 layers, and `COLR` v1 32-format Paint DAG walker with pre-flight cycle/budget abort (**paint nothing** on cycle!) (`AT-SHP-11`). |
| `WP-16` | `Stage 2 / Track C` | `TIER-M` | `src/sfnt/color_emoji.npk` (Part 2: SVG, CBDT & sbix) | `PORT-SHAPE-03, PORT-SHAPE-04 -> PORT-SHAPE-09` | `SVG ` document lookup with gzip decompression through `ext_ports.npk` (`glyph_svg_document`) + `CBDT`/`CBLC` & `sbix` strike selection (the smallest strike whose ppem is at least the request, else the largest) returning the embedded image's byte range and format (`glyph_bitmap`, `face_bytes`), and `glyph_color_kind`. Nothing is decoded here and `npkimg` is not imported (`AT-SHP-11`). |
| `WP-17` | `Stage 1 / Track D` | `TIER-M` | `src/layout/gdef_common.npk` (Part 1: Common Tables) | `PORT-SHAPE-01, PORT-SHAPE-04 -> NONE` | `ScriptList`/`LangSys` (`dev3`->`dev2`->`deva`->`DFLT`->`dflt`->`latn`), `FeatureList`, `LookupList`, `FeatureVariations` (`ConditionSet`, compared with the instance's normalized `F2Dot14` coordinates; nothing in `variations.npk` is called), `Coverage` (1/2), `ClassDef` (1/2) (`AT-SHP-12`). |
| `WP-18` | `Stage 1 / Track D` | `TIER-M` | `src/layout/gdef_common.npk` (Part 2: GDEF), `src/layout/matching.npk` | `PORT-SHAPE-01, PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07 -> PORT-SHAPE-10` | `GDEF` (`GlyphClassDef`, `AttachList`, `LigCaretList` fmt 1/2/3 with `VariationIndex`, `MarkAttachClassDef`, `MarkGlyphSetsDef`, `ItemVarStore`), `lig_carets` + lookup-flag `SkippingIterator` (`IGNORE_MARKS`, `MARK_ATTACHMENT_TYPE`, `USE_MARK_FILTERING_SET`) shared by `GSUB` and `GPOS`, and the per-lookup filters of section 4.6. Of `PORT-SHAPE-07` it needs only `WP-10`'s evaluator (`AT-SHP-12`). |
| `WP-19` | `Stage 2 / Track D` | `TIER-H` | `src/layout/gsub_engine.npk` (Part 1: Types 1..4) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> NONE` | `GSUB` Single (1), Multiple (2 with `512x` buffer growth cap!), Alternate (3: a feature value `k` above `1` selects the `k`-th alternate; `rand` picks one with HarfBuzz's generator, restarted for each `shape` call and to be copied from the pinned source), and Ligature (4 with `lig_id`/`lig_comp` & `ClusterLevel` merge) (`AT-SHP-13`). |
| `WP-20` | `Stage 2 / Track D` | `TIER-H` | `src/layout/lookups.npk` (Part 1: contexts, `GSUB` types 5..6) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> NONE` | Iterative depth-`64` Context (5) & Chaining Context (6) (`AT-SHP-13`, `AT-SHP-14`). |
| `WP-21` | `Stage 2 / Track D` | `TIER-M` | `src/layout/gsub_engine.npk` (Part 2: Type 8), `src/layout/lookups.npk` (Part 2: Type 7, passes over the buffer) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> PORT-SHAPE-11` | Non-recursive Extension (7) + right-to-left Reverse Chaining Single (8) + automatic `UNSAFE_TO_BREAK` / `UNSAFE_TO_CONCAT` flagging (`AT-SHP-14`). |
| `WP-22` | `Stage 2 / Track E` | `TIER-H` | `src/layout/gpos_engine.npk` (Part 1: ValueRecord & Types 1..2) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> NONE` | Saturating-`int32` `ValueRecord` + `VariationIndex` delta applier (`Device` tables are parsed and ignored, section 4.1), `GPOS` Single (1) & Pair (2 fmt 1 & `ClassDef` fmt 2) + `UNSAFE_TO_BREAK` (`AT-SHP-15`). |
| `WP-23` | `Stage 2 / Track E` | `TIER-H` | `src/layout/gpos_engine.npk` (Part 2: Cursive & Marks 3..6) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> NONE` | `Anchor` fmt 1/2/3, cycle-guarded (`steps < buf.len`) Cursive (3 with `RIGHT_TO_LEFT`), Mark-to-Base (4), Mark-to-Ligature (5), Mark-to-Mark (6) (`AT-SHP-15`, `AT-SHP-16`). |
| `WP-24` | `Stage 2 / Track E` | `TIER-M` | `src/layout/gpos_engine.npk` (Part 3: Post) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> PORT-SHAPE-12` | Iterative Context (7), Chaining Context (8), non-recursive Extension (9), final cursive chain + mark offset propagation (`AT-SHP-16`). |
| `WP-25` | `Stage 2 / Track F` | `TIER-H` | `src/buffer/normalize.npk`, `src/buffer/glyph_props.npk` | `PORT-SHAPE-02, PORT-SHAPE-05, PORT-SHAPE-06 -> NONE` | HarfBuzz-compatible normalizer (`ccc` canonical sort, script compose/decompose preferences, Hangul Jamo `L+V+T`, `cmap` fmt 14 UVS & `Default_Ignorable`) (`AT-SHP-17`). |
| `WP-26` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/{feature_map,plan_compiler,shape_run,default_hangul_hebrew,fallback,fallback_marks}.npk`, `src/session/shaping_state.npk`, `src/sfnt/extents.npk`, `src/bin/npk_hb_shape.npk`, `tests/harfbuzz_diff_oracle.py`, `tests/harfbuzz_exclusions.txt` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> NONE` | Cached stage-paused `ShapePlan` compiler (key, inert-glyph set and cache of section 4.6); `shape`, `shape_output` and `guess_script`, with script dispatch that uses the Default shaper until a script's own arrives; the simple-text fast path; glyph-class synthesis, widths of marks set to zero, legacy `kern`, spaces and places of marks (section 4.5 item 6); `L4` mirroring through `ext_ports.npk`; Default (Latin/Cyrillic/Greek/CJK), Hangul (`calt`-scoped), and Hebrew fallback shapers; the `hb-shape`-compatible tool and the oracle script (`AT-SHP-18`, `AT-SHP-25`). |
| `WP-27` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/arabic_joining.npk`, `src/shapers/arabic_fallback.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> PORT-SHAPE-13` | 7-state Arabic/Syriac joining machine (`isol..fin3` + hardened `stch`), whose `isol`/`init`/`medi`/`fina` masks `WP-29` reuses for the joining `USE` scripts (N'Ko, Mongolian); adds the Arabic and Syriac arm to the dispatch in `plan_compiler.npk`, which completes `PORT-SHAPE-13` (`AT-SHP-19`). |
| `WP-28` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/indic2_shaper.npk`, `src/shapers/syllables.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> NONE` | Table-DFA Indic2 shaper (`dev2..mlm2` + legacy `deva..mlym`): syllable segmentation, `Reph`, `Rakar`, pre-base matra & `halant` reordering; adds its dispatch arm (`AT-SHP-20`). |
| `WP-29` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/use_shaper.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..13 -> NONE` | Table-DFA Universal Shaping Engine (`USE`: Tibetan, Javanese, Balinese, Chakma, N'Ko, Mongolian, etc.); emoji sequences with fonts of pictures; adds the `USE` dispatch arm (`AT-SHP-21`). |
| `WP-30` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/southeast_asia.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> PORT-SHAPE-14` | Table-DFA Myanmar (`mym2`), Khmer (`khmr` coeng), and Thai/Lao (`SARA AM` decomposition/reordering) shapers; adds their dispatch arms (`AT-SHP-21`). |
| `WP-31` | `Stage 4` | `TIER-H` | `src/api/npktext_shape_api.npk`, `tests/malicious_font_fuzzer.py`, `README.md` | `PORT-SHAPE-01..14 -> PORT-SHAPE-15` | Public facade: one file that re-exports the functions of section 3.3 (or wraps each in a one-line `pub func` if the language has no re-export) and adds `face_table`, `face_table_len` and `glyph_extents`; malicious-font fuzzer; the full oracle run; `README.md`; NIKOS `SAFE` signoff (`AT-SHP-22..24`, `AT-SHP-26`). |

**Shared files and order.** A file named in more than one row has one writer at a time, in this order, each part merged before the next starts: `metrics_cmap.npk` `WP-08` then `WP-09`; `variations.npk` `WP-10`, `WP-11`; `outlines_glyf.npk` `WP-12`, `WP-13`; `color_emoji.npk` `WP-15`, `WP-16`; `gdef_common.npk` `WP-17`, `WP-18`; `gsub_engine.npk` `WP-19`, `WP-21`; `gpos_engine.npk` `WP-22`, `WP-23`, `WP-24`; `lookups.npk` `WP-20`, `WP-21` (types 7..9 of `GPOS` are the same code as types 5..7 of `GSUB`); `plan_compiler.npk` `WP-26`, then one dispatch arm each from `WP-27`, `WP-28`, `WP-29`, `WP-30`; `tests/harfbuzz_exclusions.txt` `WP-26`, then appended by `WP-27..31`; `shape_session.npk` `WP-01`, then `WP-02`; `ext_ports.npk` `WP-03` alone.

**Session records.** The session stores face, font-instance and plan records and the two buffers. Their types are declared in `src/contracts/handles.npk` and `src/contracts/buffer_types.npk`, so the session can hold them without importing the files that fill them, and Stage 0 declares the fields sections 3.3, 4.2 and 4.6 name. A later work package that needs another field adds it in a commit of its own to the contracts file, merged before its other work continues; the integrator admits one such commit at a time.

**Who writes the functions of section 3.3.** The work package that provides a port writes that port's functions in that port's file; the row says which where it is not obvious. `WP-31` only gathers them.

**Tests.** Each work package puts its test programs, fixture builders and word lists in files `tests/wpNN_*`, which it alone owns. Stage 2 has no `shape`, so `WP-17..24` are tested below it: `tests/wp18_tables.py` compares what the tables say, and `tests/wp24_lookups.py` applies lookups to texts of glyphs, both next to HarfBuzz through doors in `tests/hb_internals.cc`. The texts are made from the rules of every lookup of every font, those of the AOTS suite among them, and of 1,500 fonts whose tables are made at random with all types and formats. The `.tests` lines themselves run with the tool of `WP-26`.

---

## 6. Machine-Checkable Acceptance Gates (`AT-SHP-01..26`)

**References and inputs.** The binding shaping reference is `hb-shape` of the HarfBuzz `15.2.0` tag. Its one source file `harfbuzz.cc` is built as a shared library by `tests/suite.py`, and the drivers call it through `ctypes`, at the font's design size; `hb-shape` itself needs GLib and is not built. Where a gate says `hb-shape` with some options, it means that library with the same settings. The reference for font data (table bytes, `cmap`, metrics, variation results, outlines, paint trees, `GDEF`) is fontTools, which the drivers call in process. Where a gate names `skrifa`, `read-fonts` or FreeType, that is an optional second check for a machine that has them and does not decide the gate. Every font a gate names is the file pinned in `tests/assets.lock`. A font made for a test is built with fontTools by a script in the work package's test directory, so each reproducer is regenerated and none is stored. Where a gate says a shaper matches `hb-shape` on a font, the input is a word list committed in the work package's test directory (at least 2,000 words per script, source and licence in its header) and every code-point prefix of every word, which are the states a user passes through while typing; every line must match. For the Default, Hangul and Hebrew shapers `tests/wp26_shape.py` goes further than a word list: it makes the texts from the characters of each of 623 fonts, with features, languages, directions, cluster levels, flags and neighbours at random. The pinned `.tests` lines for those scripts are run as well and their pass rate is printed; they become binding in `AT-SHP-23`. No gate uses an absolute time.

| Gate ID | Stage | Concrete Pass / Fail Verification Criterion |
| :--- | :--- | :--- |
| `AT-SHP-01` | `Stage 0` | `scripts/verify_seed.sh` compiles `src/seed/npktext_shape_seed.npk` (`--extra-picky=no-wildx`) to zero-libc static ELFs with `-O0 == -O2` exit `0`. |
| `AT-SHP-02` | `Stage 0` | `check_npktext_shape_plan.py` reads the tables of sections 3.2 and 5.2 and fails unless every path has one owning work package or is a shared file listed with its order under section 5.2, every port `PORT-SHAPE-01..15` has one providing work package, every gate `AT-SHP-01..26` is named by a work package and every work package `WP-00..WP-31` names a gate. |
| `AT-SHP-03` | `Stage 0` | NIKOS (`SROA -> ikos-pp -> ikos-analyzer`) proves `npk.npktext_shape_seed.nikos_proof_harness` `SAFE` (`0` unsafe checks, `0` warnings). |
| `AT-SHP-04` | `Stage 0` | `Buffer` preserves monotonic `cluster_byte_off` across `1->N`, `N->1`, and `M->N` edits under `ClusterLevel.MonotoneGraphemes` & `MonotoneCharacters`: a test program applies `100,000` edit sequences from a fixed seed and checks after each edit that clusters do not decrease and that a merged span carries the smallest cluster of its members. The driver runs the same random programs of edits on HarfBuzz's own `hb_buffer_t` (through `tests/hb_internals.cc`) and compares glyphs, clusters, flags and the work that is left. `tests/wp03_ports.py` unpacks zlib, gzip and Brotli streams through `ext_ports.npk`. |
| `AT-SHP-05` | `Stage 1` | `SfntCursor` & SFNT/TTC/WOFF reader reject every out-of-range or wraparound offset/length and negative 16-bit count case (the `CVE-2025-27363` / `CVE-2026-84524` classes) with `0` traps. Input: fixtures built in `tests/wp05_directory.py` by setting each offset, length and count field of a valid font in turn to `0`, one below, at and one above its valid bound, `0x7FFFFFFF` and `0xFFFFFFFF`. Valid `.ttf`/`.otf`/`.ttc`/`.woff`/`.woff2` files give, for every table, the bytes fontTools gives, except the `glyf`, `loca` and `hmtx` tables of a WOFF2 file, which are compared after parsing because that format does not promise the original bytes. |
| `AT-SHP-06` | `Stage 1` | Generated Unicode 18.0.0 normalization/joining/Indic/USE tables & table DFAs compile with `0` Ragel/C dependencies and match the Unicode 18.0.0 UCD properties for every code point. For every code point the general category, both combining classes, the joining type, the decomposition, the script, and the Indic and USE categories equal what the pinned HarfBuzz's own functions return (called through `tests/hb_internals.cc`). Each generated DFA segments every category string of length up to `4`, and `1,000,000` random strings of length up to `32` that mostly follow the grammar, exactly as HarfBuzz's Ragel machine does. |
| `AT-SHP-07` | `Stage 1` | `cmap` formats `4`, `12`, `13`, `14` give, for every code point `0..0x10FFFF` and every variation sequence, the glyph fontTools gives (`getBestCmap` and the format 14 subtable) on Noto Sans, Noto Sans CJK, Noto Color Emoji and a generated format 13 font, and the glyph HarfBuzz gives on every font of its shaping tests and on the hostile ones that have a usable directory; on generated tables with unsorted `endCode`, overlapping groups and `idRangeOffset` values that point outside the table, every lookup ends without a trap and returns `0` or a glyph id below `numGlyphs`. Static metrics, advances, names and `kern` pairs equal fontTools' values on the same fonts. |
| `AT-SHP-08` | `Stage 1` | Variable fonts, at every axis minimum, default and maximum and at `64` seeded positions per font, on Inter Variable, Roboto Flex, Source Sans 3 Variable and two Noto fonts, at 16 positions on every variable font of HarfBuzz's shaping tests, and with made `avar` tables of both versions: normalized coordinates (`fvar`+`avar`) within `1/16384`, and `HVAR` advances and `MVAR` metrics within `<= 1` unit, of HarfBuzz's. **`0` floating-point instructions** in the LLVM IR emitted for `variations.npk`, checked by searching it for `float`, `double` and the floating-point instructions. |
| `AT-SHP-09` | `Stage 2` | `glyf` + `gvar` (with `IUP` and depth-`64` composites): for every glyph of the pinned TrueType fonts, of Noto Sans, Noto Sans Devanagari, Inter Variable and Roboto Flex at the positions of `AT-SHP-08`, and of every TrueType font of HarfBuzz's shaping tests, the same command sequence as HarfBuzz's drawing of that instance, with every coordinate within `1/32` font unit, and the advances of fonts without `HVAR`. Generated recursive-composite fonts end at the depth and component caps with an empty outline and no trap. In a generated font whose `loca` entries descend (`loca[i+1] < loca[i]`; reported as `fontations#2528`, unverified id), glyph `i` is the valid glyph stored at `loca[i]`, read with the end of the `glyf` table as its bound, which is what FreeType does. |
| `AT-SHP-10` | `Stage 2` | `CFF` & `CFF2` Type 2 VM gives, for every glyph of Source Sans 3 and Noto Sans CJK (`CFF`), of Source Sans 3 Variable (`CFF2`, at the positions of `AT-SHP-08`), of every PostScript font of HarfBuzz's shaping tests, and of a generated font whose glyphs are made of two standard characters (`endchar` with four numbers), the commands HarfBuzz draws, coordinates within `1/32` font unit after `blend`; a generated `callsubr` bomb stops at `MAX_CHARSTRING_OPS` with an empty outline and no trap. |
| `AT-SHP-11` | `Stage 2` | `COLR` v0/v1: for every color glyph of Noto Color Emoji (the `COLRv1` build), of the layered fonts of HarfBuzz's tests, and of 300 made fonts whose random graphs use all paint formats, their variable forms, clip boxes and a variation store, at the ends of the axes, the paint commands are those HarfBuzz gives its paint functions (operations, glyph ids, colours, modes; numbers within `0.02` units). Whether a graph is bounded follows the specification, which HarfBuzz 15.2.0 has the wrong way round for mixed paints. Generated cyclic `COLRv1` graphs emit **0 commands**. `glyph_bitmap` returns the byte range and format fontTools reports for that glyph and strike in Noto Color Emoji's `CBDT` build and the bitmap fonts of HarfBuzz's tests, `CBDT` and `sbix`, and `glyph_svg_document` returns the document fontTools returns for an `SVG ` font (pinned from the HarfBuzz test data, or generated when it has none). |
| `AT-SHP-12` | `Stage 1` | For every font of the pinned set and of HarfBuzz's tests, for 396 fonts with made `GDEF` and `GSUB` tables, and for variable ones at several positions, these equal HarfBuzz's: the kind and mark class of every glyph, the mark sets it is in, its carets (`LigCaretList` formats 1..3, within `<= 1` unit), the glyphs that every lookup can begin with, its flag and number of subtables, the features that hold at the position (`FeatureVariations`, condition formats 1..5) with their lookups, and for every script and language, and for ones that a font doesn't have, the choice that is made and its features. `GDEF` tables on HarfBuzz's list of harmful ones aren't used. |
| `AT-SHP-13` | `Stage 2` | `GSUB` Types `1..4`: after the lookups, glyphs, clusters, masks with their flags and what a glyph knows of its ligature are bit for bit HarfBuzz's, for 100 to 200 texts per lookup of every font of `AT-SHP-12` and of 1,500 made fonts, with joiners, marks, syllables, older ligatures, alternates (random ones too) and one to five lookups in a row. A made font with `64` lookups that double the text is capped at `max(65536, 512 * input_len)` glyphs, with the budget flag set and no trap. |
| `AT-SHP-14` | `Stage 2` | `GSUB` Types `5..8`: the same for rules in all three formats, with others nested in them, and for reverse chaining; rules that call themselves, or two others 60 deep, stop as HarfBuzz's do. The `UNSAFE_TO_BREAK`/`UNSAFE_TO_CONCAT` bits are part of the comparison; HarfBuzz 15.2.0 leaves the second one out when the input of a chaining rule doesn't fit, which the reference build corrects. An Extension whose `extensionLookupType` is `7` is passed over. |
| `AT-SHP-15` | `Stage 2` | `GPOS` Types `1..2` + VarIdx: advances and offsets are HarfBuzz's for the same texts and fonts, also at positions of variable fonts, with values in all formats. Positions saturate: a Single adjustment of `32767` units is applied to one glyph `70,000` times and the advance is `INT32_MAX` with no trap (the overflow class reported as `HarfRust #420`, unverified id). |
| `AT-SHP-16` | `Stage 2` | `GPOS` Types `3..9`: the same for cursive joining, marks on bases, ligatures and marks, and rules; made texts of up to `1,000` glyphs that hang on one another in long chains and in rings, forwards and backwards, end like HarfBuzz's, with no trap. `100` damaged versions of each of about 1,000 fonts cause none either. |
| `AT-SHP-17` | `Stage 2` | Normalizer: a driver in `tests/wp25_normalize.py` (decode, normalize, map through `cmap`, print glyph ids) gives the glyphs, clusters and masks of HarfBuzz's normalizer for every column of every line of Unicode 18.0.0 `NormalizationTest.txt` and for texts at random, with 16 generated fonts that have no layout tables, among them ones with all characters, without precomposed characters, without combining marks and with a `cmap` format 14 subtable, and with every font of HarfBuzz's shaping tests; by the rules of every shaper. |
| `AT-SHP-18` | `Stage 3` | Default (Latin/Cyrillic/Greek/CJK), Hangul, and Hebrew shapers give the glyphs, clusters, flags, advances and offsets of `hb_shape` 15.2.0 for runs at random with every pinned font, every font of HarfBuzz's shaping tests, and `1,500` fonts made with rules at random, features of all names and feature variations of both versions: in both directions, at all cluster levels, with features switched on and off for all or a part of the run, and at three positions of variable fonts. Damaged fonts give the same at `-O0` and `-O2`, without a trap. |
| `AT-SHP-19` | `Stage 3` | The Arabic and Syriac shaper gives what `hb_shape` 15.2.0 gives, checked as in `AT-SHP-18` and by the same driver: with Amiri, Scheherazade New, Noto Nastaliq Urdu, Noto Sans Syriac and every font of HarfBuzz's tests that has these scripts, with fonts made with rules at random for all forms and for `stch`, and with `100` made fonts that have only presentation forms or the glyphs of the code page 1256; with the flag for tatweels too. |
| `AT-SHP-20` | `Stage 3` | The shaper for the nine scripts of India, by the new rules (`dev2` and the like) and the old ones, gives what `hb_shape` 15.2.0 gives, checked as in `AT-SHP-18` and by the same driver: with Noto Sans Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada and Malayalam, every font of HarfBuzz's tests that has one of these scripts, and fonts made with rules at random for all of its features; on random texts and on syllables that make each rule of its two orders matter. |
| `AT-SHP-21` | `Stage 3` | The `USE`, Myanmar, Khmer, Thai and Lao shapers give what `hb_shape` 15.2.0 gives, checked as in `AT-SHP-18` and by the same driver: with Noto Sans Myanmar, Khmer, Thai, Lao, Javanese, N'Ko and Mongolian, Noto Serif Tibetan, every font of HarfBuzz's tests with any such script, and fonts made with rules at random for characters of every script that is shaped by syllables. Emoji sequences with Noto Color Emoji in both kinds of pictures are among the texts. |
| `AT-SHP-22` | `Stage 4` | **Line-Break Safe-Cut Gate** (`tests/wp31_cuts.py`): `10,000` paragraphs of `20..200` words, made by a seeded generator for `29` fonts and their scripts, are shaped as a whole. Every piece between two clusters without `UNSAFE_TO_BREAK`, shaped alone with the text around it as context, gives **100.00% identical** glyphs, clusters and places (glyph flags and scratch fields are not compared). And the beginning of a paragraph up to a cluster without `UNSAFE_TO_CONCAT`, together with the end of another one from such a cluster on, gives what the two gave before. Words are of the script, begin with a letter, and have no broken syllables. This found five places where HarfBuzz 15.2.0 forgets a flag; this library sets it. |
| `AT-SHP-23` | `Stage 4` | **HarfBuzz 15.2.0 Differential Conformance Gate**: `tests/harfbuzz_diff_oracle.py` runs every line of every `.tests` file under `in-house`, `aots` and `text-rendering-tests` of the pinned `test/shape/data` through `npk_hb_shape`, whose output has to be the text that the line expects. The files on HarfBuzz's own list `DISABLED` are left out: it doesn't pass them either. A line is applicable unless `tests/harfbuzz_exclusions.txt` matches it; each entry there carries one reason: an AAT table, a vertical direction, something that section 4.9 defers, or an option the tool does not implement. Pass: `>= 99.5%` of applicable lines equal, with the numbers of lines excluded per reason, passed and failed printed. The few that fail ask for a size other than the design size: HarfBuzz rounds each number to it before it shapes, this library shapes in font units. HarfRust is not a reference for this gate. |
| `AT-SHP-24` | `Stage 4` | `malicious_font_fuzzer.py` takes the fonts of the pinned `test/fuzzing/fonts` plus `100,000` fonts made from the pinned test fonts with a fixed seed (bits flipped, count and offset fields written over, tables cut, swapped or lengthened). For each it calls `face_open` and, when the face is accepted, shapes three fixed strings, takes the outlines, boxes and advances of `2,000` glyphs and every colour glyph's paint, picture or document, and closes the face. Pass: `0` traps; `-O0` and `-O2` give the same; the session's own byte counter returns to its value before `face_open`; no font takes `100x` the processor time of the font that it was made from, or of the median. Every program is built with `--extra-picky=no-wildx`, and all harnesses are NIKOS `SAFE` (`0` warnings). |
| `AT-SHP-25` | `Stage 3` | **Fast-Path and Throughput Gate** (`WP-26`): every run that takes the fast path gives output equal to the same call with `SHAPE_NO_FAST_PATH`, over the Latin word list and `1,000,000` seeded printable-ASCII lines, on Noto Sans, a pinned monospaced programming font with ligatures and a generated font with `cmap` and `hmtx` only. On the generated font 100% of the lines take the path; after an `f` + `i` `liga` is added to it, exactly the lines containing `f` leave it. On the lines that take the path, throughput is `>= 2x` that of the same calls with `SHAPE_NO_FAST_PATH` (same process, same text, median of `9` repetitions). The full pipeline on the Latin word list with Noto Sans takes at most `4x` the processor time of HarfBuzz, and so do Noto Sans and Roboto Flex at another weight, measured as the time for many rounds less that for one, in one script run. Fast-path hit rates on the named fonts are printed, not gated. |
| `AT-SHP-26` | `Stage 4` | **External-Layout Queries Gate** (`PORT-SHAPE-15`, `WP-31`): `face_table_len` and `face_table` return, for every table of every pinned font and of a WOFF2 file, the bytes fontTools returns (the three transformed WOFF2 tables compared as in `AT-SHP-05`), read in one call and in pages of `4,096` bytes; `glyph_extents` is within `<= 1` unit of HarfBuzz's box for every glyph of these fonts, at four positions of variable ones; a tour through all public functions ends without a trap for every font; the example of `README.md` builds and gives HarfBuzz's width; on a pinned OpenType math font that has them, `shape` with script `Zmth` and each of `ssty=1`, `ssty=2`, `flac` and `dtls` matches `hb-shape --script=Zmth` with the same feature. |

---

## 7. Live-Verified Phase-0 Seed (`src/seed/npktext_shape_seed.npk`)

The following Phase-0 seed was compiled and verified live against `npkc` (`--extra-picky=no-wildx`, `42` obligation rows emitted, static zero-libc ELFs at `-O0` and `-O2` both exiting `0`) and NIKOS-clean (`SROA -> ikos-pp -> ikos-analyzer` with `var-pack-dbm-congruence`: **`166` checks: `51` ok, `115` unreachable, `0` errors, `0` warnings**). This covers the calls the harness makes with fixed arguments, not every input, and NIKOS does not model Nitpick traps such as `IntOverflow`; discharge `npkc --obligations` for those.

```nitpick
// Phase-0 Executable Seed & NIKOS Formal Soundness Harness for npktext-shape (shaglama/npktext-shape).
mod:npktext_shape_seed;

pub fixed int64:HB_MAX_NESTING_LEVEL  = 64i64;
pub fixed int64:HB_BUFFER_MAX_FACTOR  = 512i64;     // HarfBuzz 15.2.0: length cap = max(65536, 512 * input length)
pub fixed int64:F2DOT14_ONE           = 16384i64;

#[derive(Copy)] pub struct:FontId      = { int64:i; };
#[derive(Copy)] pub struct:ShapePlanId = { int64:i; };
#[derive(Copy)] pub struct:BufferId    = { int64:i; };

pub fixed FontId:NO_FONT            = FontId{ i: 0i64 };
pub fixed ShapePlanId:NO_SHAPE_PLAN = ShapePlanId{ i: 0i64 };
pub fixed BufferId:NO_BUFFER        = BufferId{ i: 0i64 };

// OpenType 4-byte big-endian tag constructor (`'G','S','U','B'` -> `0x47535542`).
pub func:ot_tag = uint32(uint8:a, uint8:b, uint8:c, uint8:d) pure never fails {
    pass (((a => uint32) << 24u32) | ((b => uint32) << 16u32) | ((c => uint32) << 8u32) | (d => uint32));
};

// Pure-integer OpenType 1.9.1 `fvar` axis normalization from `Fixed 16.16` user/min/def/max into `F2Dot14` `[-16384, +16384]`.
// Divides in 16.16 and converts last with `(v + 2) >> 2`, as the OpenType variations overview requires; dividing straight into 2.14
// is one unit off for some inputs. `avar`, when present, applies to the 16.16 value before the final conversion.
pub func:normalize_axis_f2dot14 = int64(int64:user_q16, int64:min_q16, int64:def_q16, int64:max_q16) pure never fails {
    if ((min_q16 > def_q16) || (def_q16 > max_q16)) { pass 0i64; }
    if ((min_q16 < (0i64 - 2147483648i64)) || (max_q16 > 2147483647i64)) { pass 0i64; }
    int64:u = is (user_q16 < min_q16) : min_q16 : (is (user_q16 > max_q16) : max_q16 : user_q16);
    if (u == def_q16) { pass 0i64; }
    if (u < def_q16) {
        int64:span = def_q16 - min_q16;
        if (span <= 0i64) { pass 0i64; }
        int64:num = (def_q16 - u) * 65536i64;
        int64:mag = (num + (span >> 1i64)) / span;
        int64:clamped = is (mag > 65536i64) : 65536i64 : mag;
        pass (((0i64 - clamped) + 2i64) >> 2i64);
    }
    int64:rspan = max_q16 - def_q16;
    if (rspan <= 0i64) { pass 0i64; }
    int64:rnum = (u - def_q16) * 65536i64;
    int64:rmag = (rnum + (rspan >> 1i64)) / rspan;
    int64:rclamped = is (rmag > 65536i64) : 65536i64 : rmag;
    pass ((rclamped + 2i64) >> 2i64);
};

// Pure-integer OpenType `ItemVariationStore` single-axis region scalar in 16.16 `[0, 65536]` (OpenType asks for at least
// 16 fractional bits); the coordinates are `F2Dot14`.
pub func:ivs_axis_scalar_q16 = int64(int64:coord, int64:start_c, int64:peak_c, int64:end_c) pure never fails {
    if ((start_c < (0i64 - 32768i64)) || (end_c > 32768i64) || (peak_c < (0i64 - 32768i64)) || (peak_c > 32768i64)) { pass 0i64; }
    if ((start_c > peak_c) || (peak_c > end_c)) { pass 65536i64; }
    if ((start_c < 0i64) && (end_c > 0i64) && (peak_c != 0i64)) { pass 65536i64; }
    if (peak_c == 0i64) { pass 65536i64; }
    if ((coord < start_c) || (coord > end_c)) { pass 0i64; }
    if (coord == peak_c) { pass 65536i64; }
    if (coord < peak_c) {
        if (coord <= start_c) { pass 0i64; }
        int64:dl = peak_c - start_c;
        if (dl <= 0i64) { pass 0i64; }
        pass ((((coord - start_c) * 65536i64) + (dl >> 1i64)) / dl);
    }
    if (coord >= end_c) { pass 0i64; }
    int64:dr = end_c - peak_c;
    if (dr <= 0i64) { pass 0i64; }
    pass ((((end_c - coord) * 65536i64) + (dr >> 1i64)) / dr);
};

pub func:nikos_proof_harness = int32() never fails {
    uint32:gsub_tag = raw ot_tag(71u8, 83u8, 85u8, 66u8); // 'GSUB'
    if (gsub_tag != 1196643650u32) { pass 1i32; }
    // Weight axis [100, 400, 900] in 16.16: user=650 -> +0.5 -> +8192 in F2Dot14
    int64:n = raw normalize_axis_f2dot14(650i64 << 16i64, 100i64 << 16i64, 400i64 << 16i64, 900i64 << 16i64);
    if (n != 8192i64) { pass 2i32; }
    // Weight 104 -> -0.986667: -64662 in 16.16, -16165 in F2Dot14 (a direct 2.14 division would say -16166)
    int64:light = raw normalize_axis_f2dot14(104i64 << 16i64, 100i64 << 16i64, 400i64 << 16i64, 900i64 << 16i64);
    if (light != (0i64 - 16165i64)) { pass 4i32; }
    int64:s = raw ivs_axis_scalar_q16(8192i64, 0i64, 16384i64, 16384i64);
    if (s != 32768i64) { pass 3i32; }
    pass 0i32;
};

func:main = int32(cstring[]:argv) {
    if (argv.len < 0i64) { exit 2i32; }
    exit (raw nikos_proof_harness());
};

// Exit codes: nitpick-libs/PLAYBOOK.md section 3 (DriverLeak = 103 is this stack's own; the PLAYBOOK assigns none).
func:failsafe = int32(Error:e) {
    pick (e) {
        (OutOfBounds)       { exit 94i32; },
        (IntOverflow)       { exit 93i32; },
        (DivByZero)         { exit 97i32; },
        (DivOverflow)       { exit 98i32; },
        (ShiftRange)        { exit 115i32; },
        (LimitViolated)     { exit 109i32; },
        (DecreasesViolated) { exit 108i32; },
        (HeapOom)           { exit 92i32; },
        (HeapBadRequest)    { exit 91i32; },
        (StackExhausted)    { exit 106i32; },
        (MachineFault)      { exit 107i32; },
        (Unreachable)       { exit 95i32; },
        (WildLeak)          { exit 96i32; },
        (DriverLeak)        { exit 103i32; },
        (*)                 { exit 99i32; }
    }
    exit 9i32;
};
```

---

## 8. Primary Standards & Reference Citations

- **OpenType Specification v1.9.1 & Variable Font Common Table Formats**: [https://learn.microsoft.com/en-us/typography/opentype/spec/](https://learn.microsoft.com/en-us/typography/opentype/spec/) & [otvaroverview](https://learn.microsoft.com/en-us/typography/opentype/spec/otvaroverview)
- **HarfBuzz 15.2.0 (Nov 2026) & Cluster Architecture**: [https://github.com/harfbuzz/harfbuzz/blob/main/NEWS](https://github.com/harfbuzz/harfbuzz/blob/main/NEWS) & [Working with HarfBuzz Clusters](https://harfbuzz.github.io/working-with-harfbuzz-clusters.html)
- **HarfRust 0.16.2 (`harfbuzz/harfrust`; version and advisory id not re-verified, section 1) & Google Fonts `Fontations`**: [https://github.com/harfbuzz/harfrust](https://github.com/harfbuzz/harfrust), [https://github.com/googlefonts/fontations](https://github.com/googlefonts/fontations), & [RUSTSEC-2026-0206 (`rustybuzz` archived)](https://github.com/harfbuzz/rustybuzz)
- **Unicode Text Rendering Tests & Adobe OpenType Test Suite (AOTS)**: [https://github.com/unicode-org/text-rendering-tests](https://github.com/unicode-org/text-rendering-tests)
- **Font Parsing CVEs Mitigated by Design**: [CVE-2025-27363 (FreeType KEV)](https://nvd.nist.gov/vuln/detail/CVE-2025-27363), [CVE-2025-43445 (ZDI-25-1006 CoreText)](https://www.zerodayinitiative.com/advisories/ZDI-25-1006/), [CVE-2026-84524 (Apple FontParser)](https://nvd.nist.gov/vuln/detail/CVE-2026-84524)

Model: Neon
Date: 2026-12-27
Project: `npktext-shape` — Zero-Float, Memory-Safe OpenType 1.9.1 / ISO 14496-22 Font Parser, Complex-Script Shaper & Outline Engine in Nitpick
Target Repository: `https://github.com/shaglama/npktext-shape` (initial commit `c7bd6c318bd0ff32146dcdff42f56fd32cf34dc1`, `Apache-2.0`; note hyphenated repo name on GitHub)
Companion Repositories: `npktext-bidi` (`389a115`), `npkcompress` (`e934f11`), `npkimg` (`91ed846`), `npkgui` (`80aed38`)
Mandate: `safety > correctness > performance > all else` (`100% --extra-picky=no-wildx`, zero-libc, zero-float deterministic `F2Dot14`/`Q16.16` core, HarfBuzz 15.2.0 / HarfRust 0.16.2 differential parity, Z3/`npkprove` + NIKOS `SAFE`)

# `npktext-shape` Master Engineering Blueprint & Agent Execution Plan

## 1. Executive Architectural Mandate & 2026 Industry Landscape

> **Repository Naming Note for Dispatch**: While informally referred to as `npktextshape`, the live GitHub repository created under `shaglama/` is **`https://github.com/shaglama/npktext-shape`** (initial commit `c7bd6c318bd0ff32146dcdff42f56fd32cf34dc1`, `Apache-2.0`), matching `shaglama/npktext-bidi` (`389a115`). All scripts and `nitpick.toml` manifests below target `shaglama/npktext-shape` while keeping Nitpick module identifiers underscore-clean (`mod:npktext_shape;`).

`npktext-shape` is Nitpick's native, zero-libc, HarfBuzz-caliber OpenType font parser, variable-font variation evaluator, complex-script shaping engine (`GSUB`/`GPOS`/`GDEF`), and vector/color-glyph extractor (`glyf`, `CFF`/`CFF2`, `COLR` v0/v1, `CPAL`, `SVG `, `CBDT`/`CBLC`, `sbix`). It sits directly downstream of `npktext-bidi` (consuming monodirectional logical UTF-8 `BidiRun` slices), delegates compressed `WOFF`/`WOFF2`/`SVG ` streams to `npkcompress` and `CBDT`/`CBLC`/`sbix` PNG/JPEG bitmap strikes to `npkimg`, and emits positioned glyph buffers plus clean vector `OutlineSink` / color `PaintSink` commands directly to `npkgui`.

### Why `npktext-shape` Surpasses Both C++ HarfBuzz/FreeType and 2026 Rust Stacks

As of December 2026, the open-source typography landscape has undergone a major shift:
- **HarfBuzz 15.2.0 (Nov 20, 2026)** remains the conformance gold standard (6,863 in-tree shaping tests: `in-house` 5,834, `text-rendering-tests` 753, `aots` 276), and **Google Fonts' Rust stack (`Fontations`: `read-fonts` + `skrifa`, paired with `HarfRust` 0.16.2—formerly `harfruzz`—after `rustybuzz` was declared unmaintained (`RUSTSEC-2026-0206`, July 11, 2026) and archived)** has replaced FreeType inside Chromium.
- However, C and C++ font engines continue to suffer catastrophic memory-safety vulnerabilities on untrusted `.ttf`/`.otf`/`.woff2` files:
  - **FreeType `CVE-2025-27363`** (CISA KEV, CVSS 8.1, exploited in the wild): signed-`short`-to-`unsigned long` wraparound plus a static value, while parsing TrueType GX / variable-font subglyphs -> undersized heap allocation -> OOB write RCE (FreeType 2.13.0 and older).
  - **Apple CoreText / FontParser `CVE-2025-43445` (ZDI-25-1006) & `CVE-2026-84524`**: unvalidated data in glyph/font-file parsing -> OOB reads (crash or memory disclosure, usable with other bugs for code execution).
  - **HarfBuzz 12.x–15.2.0**: `hb_font_set_face()` Use-After-Free (fixed in 15.0.0; the deprecated call does nothing since 15.2.0), misaligned pointer use (fixed in 12.1.0), NULL deref on OOM (fixed in 12.3.1), unbounded `COLR` sweep-gradient memory (fixed in 14.4.0), and a heap overflow in the experimental GPU library on malicious `COLR` fonts (fixed in 14.5.1).
- Meanwhile, even `Fontations` and `HarfRust` hit `no_std` floating-point math issues (`fontations#2060` trig in `VARC`), real-world descending-`loca` font quirks (`fontations#2528`), `COLRv1` negative radial gradient radius edge cases (`fontations#2557`), an exponential-time Type 1 parser on unclosed procedures (`fontations#2330`), and work budgets that multiplied across `VARC` and `glyf`/`CFF` until they were unified (`fontations#2033`).

`npktext-shape` is architected to eliminate **all** of these classes from Line 1:
1. **Unified Zero-Copy SFNT + Shaping + Outline Extraction (Zero FreeType Circularity)**: A single bounds-proved big-endian `SfntCursor` parses tables once without heap-copying font files, serving both OpenType shaping (`GSUB`/`GPOS`) and `glyf`/`CFF`/`CFF2`/`COLR` vector extraction for `npkgui`.
2. **100% Zero-Float Fixed-Point Determinism (`F2Dot14`, `Fixed 16.16`, `Q26.6`)**: Every variable-font axis normalization (`fvar` + `avar` v1.0 & optional `avar` v2.0 `ItemVariationStore`), `HVAR`/`VVAR`/`MVAR`/`gvar` IUP delta interpolation, `GPOS` anchor/pair/cursive positioning (saturating `int32` per `HarfRust #420`), and composite-glyph `2x2` affine transform executes in pure integer `int64` arithmetic. `-O0` and `-O2` produce bit-for-bit identical glyph IDs, advances, offsets, and outline coordinates across x86-64, ARM64, and RISC-V.
3. **Multi-Layered Malicious-Font DoS Firewall**: Enforces HarfBuzz 15.2.0's verified security constants (`HB_MAX_NESTING_LEVEL = 64`, `HB_BUFFER_MAX_LEN_FACTOR = 512`, `HB_MAX_CONTEXT_LENGTH = 64`), recursive-Extension-lookup rejection, `GPOS` Type 3 cursive parent-chain cycle detection (`steps <= buf.len`), `COLRv1` cycle-checked pre-pass (**paint nothing** on cyclic graphs, the whole-glyph fallback OpenType 1.9.1 permits), `CFF`/`CFF2` `MAX_CHARSTRING_OPS`, and monotonic `TickBudget` accounting across every binary search and lookup probe.
4. **Ragel-Free Table-Driven Complex-Script DFAs in `.npk` RODATA**: Unlike HarfBuzz and HarfRust (which require external Ragel C/Rust codegen for Indic, USE, Myanmar, and Khmer syllable machines), `npktext-shape` compiles deterministic, bounds-proved table DFAs (`fixed uint16[]` transition tables generated by a zero-dependency Python offline tool from Unicode 18.0.0 UCD properties) directly into Nitpick source.

---

## 2. Mandatory Nitpick Language, Build & Verification Rules for Agents

Agents implementing Work Packages in `shaglama/npktext-shape` MUST follow these verified `npkc` (`--extra-picky=no-wildx`) rules:
1. **Syntax & Declarations**: Start files with `mod:<name>;`; include `=` and trailing `;` on `struct`, `enum`, `trait`, and `impl`; terminate **every** `enum` variant with `;`; annotate every `enum` stored inside a `#[derive(Copy)]` struct with `#[derive(Copy)]` (`D-327` / `NITPICK-TYPE-087`).
2. **Signatures & Calls**: Use `NIL(...)` + `pass NIL;` (`void` is illegal outside `extern`); never write explicit `Result<T>` return types; unwrap `never fails` calls with `raw fn(...)` and propagate fallible calls with `relay fn(...)`.
3. **Safety & Control Flow**: Single variable per line; zero implicit casts (`=>` widen, `=>!` explicit modular narrow); `is (c) : a : b` conditionals; qualified `(Enum.Variant)` arms and **`(*) { ... }`** wildcard in `pick` (never `_`); mandatory `decreases <expr>` on every `while` loop; **zero recursion** (all `GSUB`/`GPOS` nested contextual lookups, `glyf` composite components, `CFF` subroutines, and `COLRv1` paint DAG walks use explicit fixed-capacity iterative stacks!); exhaustive 14-arm `func:failsafe` (`D-179`); `exit` only in `main` and `failsafe`; avoid reserved keyword `limit` (`max_ticks` / `limits`).
4. **NIKOS Two-Stage Bitcode Pipeline**: Always run `opt` (`sroa`, `instcombine<no-verify-fixpoint>`, `early-cse`, `simplifycfg`, `lower-switch`, `dce`) -> `ikos-pp -opt=basic` -> `ikos-analyzer -d=var-pack-dbm-congruence -a=boa -a=dbz -a=nullity -a=prover`, requiring **`0` definite unsafe checks, `0` warnings, and `SAFE`** (SROA is critical so relational guards like `span = def_q16 - min_q16; if (span <= 0) ... num / span` remain in SSA registers rather than `alloca` slots!).

---

## 3. Repository Architecture & Frozen 14-Port Interface Contract (`PORT-SHAPE-01..14`)

### 3.1 Repository Directory Tree (`shaglama/npktext-shape`)

```text
npktext-shape/
├── LICENSE                              # Existing Apache-2.0 (commit c7bd6c3)
├── README.md                            # Architecture, script coverage & npkgui integration guide
├── nitpick.toml                         # Pinned LLVM 20.1.8, Z3 4.16.0 / npkprove
├── tools/
│   ├── gen_unicode_shaping_tables.py    # Offline generator: Unicode 18.0.0 ccc/decomp/comp, Joining_Type, Indic_Syllabic_Category, USE categories -> src/ucd/{norm,script_join}_tables_u18.npk
│   └── gen_syllable_dfas.py             # Offline deterministic DFA compiler (Indic2, USE, Myanmar, Khmer) -> src/ucd/syllable_dfa_tables_u18.npk (zero Ragel!)
├── scripts/
│   ├── build.sh                         # Out-of-tree --extra-picky=no-wildx static builder
│   ├── verify_seed.sh                   # Phase-0 seed + -O0/-O2 parity + NIKOS SAFE gate
│   └── verify_nikos.sh                  # Full library NIKOS + obligation verifier
├── src/
│   ├── contracts/
│   │   ├── handles.npk                  # PORT-SHAPE-01: FontId, FaceId, PlanId, BufferId (int64, 0 = NO_*)
│   │   ├── ot_types.npk                 # PORT-SHAPE-01: Tag, GlyphId, ScriptTag, LangTag, Direction, Feature, VariationAxisCoord, Fixed16, F2Dot14
│   │   ├── buffer_types.npk             # PORT-SHAPE-02: ClusterLevel, GlyphFlags (UNSAFE_TO_BREAK, UNSAFE_TO_CONCAT), GlyphInfo, GlyphPos, ShapeLimits
│   │   ├── outline_paint_sink.npk       # PORT-SHAPE-03: OutlineCmd (MoveTo/LineTo/QuadTo/CubicTo/Close), ColorPaintCmd (COLRv0/v1, SVG, Bitmap) for npkgui
│   │   └── ext_ports.npk                # PORT-SHAPE-03: Adapter hooks to npktext-bidi (BidiRun), npkcompress (WOFF/WOFF2/SVG), npkimg (CBDT/sbix)
│   ├── session/
│   │   ├── shape_session.npk            # Reusable ShapeSession arena + LRU ShapePlan cache + TickBudget
│   │   └── sfnt_cursor.npk              # PORT-SHAPE-04: Zero-copy big-endian bounds-checked SfntCursor + monotonic binary-search helper
│   ├── ucd/
│   │   ├── norm_tables_u18.npk          # PORT-SHAPE-05: Unicode 18.0.0 ccc, canonical/HarfBuzz compose & decompose, Default_Ignorable, General_Category
│   │   ├── script_join_tables_u18.npk   # PORT-SHAPE-05: ISO 15924 <-> OT tags, Arabic Joining_Type & ALAPH/DALATH_RISH groups, Indic & USE syllabic/positional categories
│   │   └── syllable_dfa_tables_u18.npk  # PORT-SHAPE-05: Generated Indic2, USE, Myanmar & Khmer syllable DFA transition tables
│   ├── sfnt/
│   │   ├── directory_woff.npk           # PORT-SHAPE-04: SFNT (.ttf/.otf), TTC (.ttc), WOFF1 (zlib) & WOFF2 (Brotli + transformed glyf/loca & hmtx) unpacker
│   │   ├── metrics_cmap.npk             # PORT-SHAPE-06: head, maxp, hhea, hmtx, vhea, vmtx, OS/2, post, name, kern (fmt 0/2), cmap (fmt 4, 12, 13, 14 UVS!)
│   │   ├── variations.npk               # PORT-SHAPE-07: fvar, avar (v1.0 & optional v2.0), ItemVariationStore, DeltaSetIndexMap, HVAR, VVAR, MVAR
│   │   ├── outlines_glyf.npk            # PORT-SHAPE-08: loca + glyf (simple + iterative depth-64 composite + gvar packed deltas & IUP!)
│   │   ├── outlines_cff.npk             # PORT-SHAPE-08: CFF & CFF2 Type 2 charstring VM (bounded stack, subr depth <= 10, MAX_CHARSTRING_OPS, blend operator)
│   │   └── color_emoji.npk              # PORT-SHAPE-09: CPAL, COLR v0 & cycle-safe COLR v1 DAG, SVG (via npkcompress), CBDT/CBLC & sbix (via npkimg)
│   ├── layout/
│   │   ├── gdef_common.npk              # PORT-SHAPE-10: ScriptList/FeatureList/LookupList, FeatureVariations, Coverage (1/2), ClassDef (1/2), GDEF (classes, LigCaretList, MarkSets), lookup-flag SkippingIterator
│   │   ├── gsub_engine.npk              # PORT-SHAPE-11: GSUB Types 1..8 (iterative depth <= 64, 512x len cap, non-recursive Ext 7, Reverse Chaining 8) + cluster rules
│   │   └── gpos_engine.npk              # PORT-SHAPE-12: GPOS Types 1..9 (saturating i32, Pair fmt 1/2, cycle-guarded Cursive 3, Mark-to-Base/Lig/Mark 4..6)
│   ├── buffer/
│   │   ├── hb_buffer.npk                # Unified shaping Buffer, ClusterLevel (0/1/2) merge semantics, UNSAFE_TO_BREAK / UNSAFE_TO_CONCAT bit propagation
│   │   └── normalize.npk                # HarfBuzz-exact compose/decompose, Hangul Jamo L+V+T <-> LV/LVT, UVS fmt 14 & Default_Ignorable pipeline
│   ├── shapers/
│   │   ├── plan_compiler.npk            # PORT-SHAPE-13: Stage-paused ShapePlan compiler & session cache
│   │   ├── default_hangul_hebrew.npk    # PORT-SHAPE-13: Latin/Cyrillic/Greek/CJK, Hangul Jamo calt-scoped shaper, Hebrew mark/dagesh fallback
│   │   ├── arabic_joining.npk           # PORT-SHAPE-13: 7-state Arabic/Syriac Joining_Type machine (isol/init/medi/med2/fina/fin2/fin3 + hardened stch)
│   │   ├── indic2_shaper.npk            # PORT-SHAPE-14: Table-DFA Indic2 shaper (dev2/bng2/gur2/gjr2/ory2/tml2/tel2/knd2/mlm2: Reph, Rakar, pre-base matra)
│   │   └── use_sea_emoji.npk            # PORT-SHAPE-14: Universal Shaping Engine (USE), Emoji sequence cluster merge, Myanmar, Khmer, and Thai/Lao SARA AM reorderer
│   ├── api/
│   │   └── npktext_shape_api.npk        # Top-level shaping, line-break safe-cut check, ligature caret & glyph outline/color API for npkgui
│   ├── seed/
│   │   └── npktext_shape_seed.npk          # Phase-0 executable contract & NIKOS proof harness
│   └── bin/
│       └── npk_hb_shape.npk             # Drop-in `hb-shape` compatible `[gid=cluster@dx,dy+ax,ay|...]` CLI for HarfBuzz differential testing!
└── tests/
    ├── check_npktext_shape_plan.py      # Contract, port, and zero-collision track checker
    ├── harfbuzz_diff_oracle.py          # Runs npk_hb_shape vs HarfBuzz 15.2.0 / HarfRust 0.16.2 across the 6,863 in-house + AOTS + text-rendering-tests cases
    └── malicious_font_fuzzer.py         # CVE-2025-27363, billion-laughs GSUB-2, cyclic Cursive/COLRv1, descending-loca & CFF2 bomb suite
```

### 3.2 Frozen 14-Port Contract Table (`PORT-SHAPE-01..14`)

| Port ID | Subsystem Boundary | Owner WP | Contract Surface (`src/` Path) | Downstream Consumers |
| :--- | :--- | :--- | :--- | :--- |
| `PORT-SHAPE-01` | Core `int64` Handles, OpenType Tags, Fixed-Point Scalars (`Fixed16`, `F2Dot14`), `ShapeSession` | `WP-01` | `src/contracts/{handles,ot_types}.npk`, `src/session/shape_session.npk` | All tracks, `npkgui` |
| `PORT-SHAPE-02` | `GlyphInfo`, `GlyphPos`, `ClusterLevel`, `GlyphFlags` (`UNSAFE_TO_BREAK`/`CONCAT`), `ShapeLimits` | `WP-02` | `src/contracts/buffer_types.npk`, `src/buffer/hb_buffer.npk` | Layout, Shapers, `npkgui` |
| `PORT-SHAPE-03` | `OutlineCmd` & `ColorPaintCmd` Sinks + `npktext-bidi` / `npkcompress` / `npkimg` Adapter Contracts | `WP-03` | `src/contracts/{outline_paint_sink,ext_ports}.npk` | `npkgui` rasterizer/GPU, WOFF/Emoji tables |
| `PORT-SHAPE-04` | Zero-Copy Big-Endian `SfntCursor`, Monotonic Binary Search & SFNT/TTC/WOFF1/WOFF2 Container Reader | `WP-05` | `src/session/sfnt_cursor.npk`, `src/sfnt/directory_woff.npk` | All SFNT & Layout parsers |
| `PORT-SHAPE-05` | Unicode 18.0.0 Static RODATA Normalization, `Joining_Type`, Indic & USE Shaping Property Tries + Syllable DFA Tables | `WP-07` | `src/ucd/{norm_tables_u18,script_join_tables_u18,syllable_dfa_tables_u18}.npk` | Normalizer & Complex Script Shapers |
| `PORT-SHAPE-06` | Metrics (`head`/`hhea`/`hmtx`/`OS/2`/`post`), `kern` (fmt 0/2) & `cmap` (fmt `4`, `12`, `13`, `14` UVS) | `WP-09` | `src/sfnt/metrics_cmap.npk` | Buffer mapper, `GPOS` fallback, `npkgui` |
| `PORT-SHAPE-07` | Pure-Integer Variable Font Engine (`fvar`, `avar` v1/v2, `ItemVariationStore`, `HVAR`/`VVAR`/`MVAR`) | `WP-11` | `src/sfnt/variations.npk` | Metrics, `GPOS` `Device`/VarIdx, `glyf`/`CFF2` |
| `PORT-SHAPE-08` | Vector Outline Extractors (`loca`+`glyf`+`gvar` IUP & `CFF`/`CFF2` Type 2 VM -> `OutlineCmd` Sink) | `WP-14` | `src/sfnt/{outlines_glyf,outlines_cff}.npk` | `npkgui` glyph rasterizer / Slug / MSDF |
| `PORT-SHAPE-09` | Color & Emoji Tables (`CPAL`, Cycle-Safe `COLR` v0/v1, `SVG ` via `npkcompress`, `CBDT`/`sbix` via `npkimg`) | `WP-16` | `src/sfnt/color_emoji.npk` | `npkgui` color emoji pipeline |
| `PORT-SHAPE-10` | `GDEF` (`GlyphClassDef`, `LigCaretList`, `MarkSets`), `Coverage`, `ClassDef`, `FeatureVariations` & Lookup-Flag `SkippingIterator` | `WP-18` | `src/layout/gdef_common.npk` | `GSUB`, `GPOS`, `npkgui` intra-ligature carets |
| `PORT-SHAPE-11` | `GSUB` Engine (Lookup Types `1..8`, Iterative Nesting `<= 64`, `512x` Growth Cap, Cluster Merging) | `WP-21` | `src/layout/gsub_engine.npk` | `ShapePlan` executor |
| `PORT-SHAPE-12` | `GPOS` Engine (Lookup Types `1..9`, Saturating `int32`, Cycle-Safe Cursive & Mark Propagation) | `WP-24` | `src/layout/gpos_engine.npk` | `ShapePlan` executor |
| `PORT-SHAPE-13` | `ShapePlan` Cache + HarfBuzz Normalizer + Default / Hangul / Hebrew / Arabic Joining Shapers | `WP-27` | `src/buffer/normalize.npk`, `src/shapers/{plan_compiler,default_hangul_hebrew,arabic_joining}.npk` | Top-level shaper |
| `PORT-SHAPE-14` | Ragel-Free Table-DFA Complex Shapers: Indic2 (`dev2..mlm2`), `USE` (SEA/Tibetan/Emoji ZWJ), Myanmar, Khmer, Thai/Lao | `WP-30` | `src/shapers/{indic2_shaper,use_sea_emoji}.npk` | Top-level shaper |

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

#[derive(Copy)]
pub struct:GlyphInfo = {
    uint32:glyph_id;           // Input: Unicode codepoint; Post-cmap: 16-bit OpenType GlyphID (0 = .notdef)
    uint32:cluster_byte_off;   // Monotonic UTF-8 byte offset into caller's paragraph buffer!
    uint32:mask_flags;         // User feature mask bits + GLYPH_FLAG_UNSAFE_TO_BREAK / UNSAFE_TO_CONCAT
    uint16:glyph_props;        // Cached GDEF class (Base/Ligature/Mark/Component) + lig_id/lig_comp
    uint16:syllable_var;       // Shaper scratch: syllable index & category during Indic/USE/Arabic GSUB
};

#[derive(Copy)]
pub struct:GlyphPos = {
    int32:x_advance;           // Design units or Q26.6 scaled pixels (saturating i32!)
    int32:y_advance;
    int32:x_offset;
    int32:y_offset;
};
```

- **Fast GUI Line-Wrapping via `UNSAFE_TO_BREAK` & `UNSAFE_TO_CONCAT`**:
  - Whenever any `GSUB` or `GPOS` contextual lookup (or kerning pair / failing ligature match probe!) inspects lookahead/backtrack across `[start_idx, end_idx)`, `npktext-shape` sets `GLYPH_FLAG_UNSAFE_TO_BREAK` (and `UNSAFE_TO_CONCAT` when reverse chaining `GSUB` Type 8 or negative context applies) on the spanned cluster boundaries.
  - **Payoff for `npkgui`**: `npkgui` shapes an entire `BidiRun` once. When testing candidate word-wrap breakpoints, if `!has_flag(glyph, UNSAFE_TO_BREAK)`, `npkgui` **slices the shaped glyph array in `O(1)` without re-running `npktext-shape`**! Only when a wrap falls on an `UNSAFE_TO_BREAK` cluster (e.g., hyphenating inside an `ffi` ligature or contextual Arabic pair) does `npkgui` re-shape that local sub-segment.
- **Exact RTL Buffer Lifecycle (Zero Double-Reversal)**:
  1. Receive logical-order UTF-8 slice `[run.byte_start, run.byte_end)` and `Direction.Rtl` from `npktext-bidi`.
  2. Follow HarfBuzz's order (`hb_ot_shape_internal`). If the run's direction is not the script's native horizontal direction (Latin forced RTL by an override, for example), reverse the buffer by graphemes first and shape in the native direction; step 3 then reverses only when that native direction is `Rtl`. (Digit-only runs of a natively RTL script count as LTR.)
     Next apply `L4` mirroring per character when the requested direction is `Rtl`: if the font maps the `BidiMirroring.txt` code point, substitute it; otherwise keep the character and set the `rtlm` feature mask on it. Then normalize, map `cmap`, and execute **all `GSUB` lookups in logical order** (preserving monotonically *increasing* `cluster_byte_off` during `GSUB`!).
  3. Run `GPOS` on the buffer in that same logical order (cursive and mark offset propagation take the direction as an argument), then, for a run shaped right-to-left, reverse the buffer **once**, at the end of positioning (`hb_ot_position`, HarfBuzz 15.2.0), leaving `cluster_byte_off` monotonically *non-increasing* in visual left-to-right output order!

### 4.2 Bounds-Proved Zero-Copy `SfntCursor` & Malicious Binary-Search Hardening (`PORT-SHAPE-04`)

- **Eliminating `CVE-2025-27363` & `CVE-2026-84524`**:
  - `SfntCursor` wraps `{ uint8[]:data; int64:base; int64:limit_off; }` where `0 <= base <= limit_off <= data.len` is invariant. Sub-table slicing `sub_cursor(cur, rel_off, byte_len)` checks `(rel_off < 0i64) || (byte_len < 0i64) || (rel_off > (cur.limit_off - cur.base)) || (byte_len > ((cur.limit_off - cur.base) - rel_off))` using **subtraction rather than addition** so `offset + length` wraparound is mathematically impossible!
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

### 4.3 Pure-Integer Variable Font Math (`PORT-SHAPE-07`, Verified in Phase-0 Seed)

- **Axis Normalization (`fvar` + `avar`)**:
  - Works in 16.16, as the OpenType variations overview requires: `mag_q16 = ((abs(user_q16 - def_q16) << 16) + (span_q16 >> 1)) / span_q16` in `int64`, sign reapplied, clamped to `[-65536, +65536]`.
  - Applies `avar` v1.0 piecewise segments to that 16.16 value (validating monotonic non-retrograde `AxisValueMap` records and mandatory `-1 -> -1, 0 -> 0, +1 -> +1` anchors). Also supports optional `avar` v2.0 (`ItemVariationStore`-backed multi-axis remapping per HarfBuzz 15.2.0 / boring-expansion-spec when `avar.majorVersion == 2`).
  - Converts to `F2Dot14` (`[-16384, +16384]`, where `16384 == 1.0`) last, with `(v_q16 + 2) >> 2` (arithmetic shift). `FeatureVariations` conditions compare against exactly this value. Dividing straight into 2.14 is one unit off for some inputs (weight 104 on a `100/400/900` axis gives `-16166`; the required value is `-16165`); the seed's `normalize_axis_f2dot14` takes the 16.16 path.
- **`ItemVariationStore` Multi-Axis Scalar Product**:
  - Keeps the region scalar in 16.16 (`65536 == 1.0`; OpenType asks for at least 16 fractional bits, so a 2.14 scalar is not precise enough; the seed's `ivs_axis_scalar_q16` is the single-axis case). Per axis, `scalar = ((scalar * num) + (den >> 1)) / den` in `int64`, where `num / den` is `(coord - start) / (peak - start)` or `(end - coord) / (end - peak)`, short-circuiting immediately to `0i64` whenever any axis returns `0i64`.
  - Accumulates `delta * scalar` over all regions in `int64` (48.16) and rounds once at the end: `(acc + 32768i64) >> 16i64`.
- **`gvar` Packed Deltas & IUP (`Interpolation of Untouched Points`)**:
  - Applies tuple deltas to touched `(x, y)` contour + 4 phantom metric points in `int64` fixed-point, then runs exact integer OpenType **IUP-x and IUP-y** across untouched contour points between touched neighbors along each contour.

### 4.4 `GSUB`, `GPOS`, `COLRv1` & `CFF2` Anti-Bomb Firewall (`PORT-SHAPE-08..12`)

| Attack Vector | Real-World Failure Mode | Mandatory `npktext-shape` Structural Guard |
| :--- | :--- | :--- |
| **"Billion Laughs" `GSUB` Type 2** (Chained Multiple Substitution `1 -> N`) | `64`-deep nested contextual lookups expanding 1 glyph to $16^{64}$ glyphs -> multi-GB OOM crash. | `HB_MAX_NESTING_LEVEL = 64` iterative lookup stack; `max_buffer_len = max(65536, input_len * 512)` (`HB_BUFFER_MAX_LEN_MIN`, `HB_BUFFER_MAX_LEN_FACTOR = 512`); unified `TickBudget` (`max_ops = max(524288, input_len * 65536)`, `HB_BUFFER_MAX_OPS_MIN` / `_FACTOR`), both capped at `0x3FFFFFFF`. |
| **Recursive `GSUB` Type 7 / `GPOS` Type 9 Extension** | Extension subtable pointing to `extensionLookupType == 7` (or `9`) -> infinite loop / stack overflow. | Reject `extensionLookupType == 7` in `GSUB` and `extensionLookupType == 9` in `GPOS` immediately (`HarfRust` 2026-06-20 parity). |
| **Cyclic `GPOS` Type 3 Cursive / Type 6 Mark-to-Mark Chains** | Glyph `A` attaches to parent `B` and `B` attaches to `A` -> infinite hang during offset propagation. | Iterative parent walk bounded by `steps < buf.len` + cycle break (zero recursion!). |
| **`GPOS` Positioning Integer Overflow** | Adversarial `ValueRecord` / variable deltas overflow signed `int32` (`HarfRust #420`, Aug 2026). | Widen all `GPOS` delta accumulations to `int64` and clamp to `[INT32_MIN, INT32_MAX]` (`sat_add_i32`). |
| **Cyclic or Exponential `COLRv1` Paint DAG** | `PaintColrLayers` / `PaintColrGlyph` cycle or diamond DAG blowup. | Iterative pre-flight DAG validator with `visited_active` cycle bitset (`depth <= 64`, `max_paint_nodes = 16384`, HarfBuzz's `HB_MAX_GRAPH_EDGE_COUNT`). **If a cycle or budget overflow is detected, emit `0` paint commands for that glyph**! OpenType 1.9.1 prefers skipping only the offending sub-graph (HarfBuzz 15.2.0 does that) but lets an application ignore the whole color glyph; this library takes the second option so a sink never receives a partial glyph. Do not clamp a negative radial-gradient radius to `0`: the gradient is painted only where the interpolated radius `r(w) > 0`, so truncate the color line there (`fontations#2557`). |
| **Cyclic `glyf` Composite / `CFF`/`CFF2` Subroutine Bombs** | Self-referencing or diamond-nested composite glyph, or `callsubr` fan-out (`read-fonts` caps it at depth `10` and `1,000,000` operations, `fontations#2426`). | Iterative component stack capped at `depth <= 64`, `16384` components and `200000` points per glyph; `CFF`/`CFF2` operand stack capped at `513` integers (`Q16.16`), `callsubr` depth `<= 10`, and `max_charstring_ops = 200000` (`HB_CFF_MAX_OPS`). |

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
4. **Universal Shaping Engine (`USE`), Myanmar, Khmer, Thai/Lao & Emoji ZWJ (`use_sea_emoji.npk`)**:
   - Same Ragel-free `fixed uint16[]` table-DFA architecture for `USE` (covering Tibetan, Javanese, Balinese, Buginese, Sundanese, Chakma, Siddham, Grantha, N'Ko, Mongolian, and Indic fonts whose chosen script tag ends in `3`, such as `dev3`), dedicated `mym2` (Myanmar) and `khmr` (Khmer coeng) syllable DFAs, and Thai/Lao `SARA AM` (`U+0E33` / `U+0EB3`) decomposition & nikahit-before-tone-mark reordering.
   - **Emoji `ZWJ` / Skin-Tone Modifier / Regional Indicator Flag / Keycap / Tag** sequences are not a `USE` syllable type: they stay in the Default shaper. This file only supplies the grapheme-continuation pass that merges each sequence into one cluster before shaping; the font's own `ccmp`/`liga` lookups form the ligature glyph.

---

## 5. Master Granular Execution Plan (`32` WPs, `14` Ports, `24` Acceptance Gates)

### 5.1 Execution Topologies: 6-Way Parallel Swarm OR Single-Writer Linear Duet

- **Stage 0 (`WP-00..WP-03`, Sequential)**: Build/NIKOS scripts, frozen `PORT-SHAPE-01..03` contracts, `ShapeSession` arena, `hb_buffer.npk` core container, and NIKOS-verified Phase-0 seed.
- **Stages 1–3 (`WP-04..WP-30`, 6 Zero-Collision Parallel Worker Tracks `A..F`)**:
  - **Track A (`src/session/sfnt_cursor.npk`, `src/sfnt/{directory_woff,metrics_cmap,variations}.npk`)**: `WP-04..WP-05`, `WP-08..WP-11` (`PORT-SHAPE-04`, `PORT-SHAPE-06`, `PORT-SHAPE-07`).
  - **Track B (`tools/*`, `src/ucd/*`)**: `WP-06..WP-07` (`PORT-SHAPE-05` Unicode 18.0.0 normalization/joining/Indic/USE tables & Ragel-free DFA compiler).
  - **Track C (`src/sfnt/{outlines_glyf,outlines_cff,color_emoji}.npk`)**: `WP-12..WP-16` (`PORT-SHAPE-08` `glyf`/`gvar`/`CFF`/`CFF2` outlines + `PORT-SHAPE-09` `COLR` v0/v1, `SVG `, `CBDT`/`sbix`).
  - **Track D (`src/layout/gdef_common.npk`, `src/layout/gsub_engine.npk`)**: `WP-17..WP-21` (`PORT-SHAPE-10` `GDEF`/Common + `PORT-SHAPE-11` `GSUB` Types `1..8`).
  - **Track E (`src/layout/gpos_engine.npk`)**: `WP-22..WP-24` (`PORT-SHAPE-12` `GPOS` Types `1..9`).
  - **Track F (`src/buffer/normalize.npk`, `src/shapers/*`)**: `WP-25..WP-30` (`PORT-SHAPE-13` & `PORT-SHAPE-14` Normalizer, `ShapePlan`, Default/Hangul/Hebrew/Arabic, Indic2, USE/SEA/Emoji).
- **Stage 4 (`WP-31`, Convergence)**: Public facade `npktext_shape_api.npk`, `npk_hb_shape.npk` CLI, HarfBuzz 15.2.0 / HarfRust 0.16.2 differential oracle (`6,863` tests: `in-house` + `aots` + `text-rendering-tests`), malicious-font fuzz suite, and NIKOS `SAFE` signoff.

### 5.2 Master Work-Package Table (`WP-00..WP-31`)

| WP ID | Stage / Track | Model Tier | Owned Paths (Zero Collision) | Ports (`Consumes -> Provides`) | Granular Deliverable & Verification Gate |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `WP-00` | `Stage 0` | `TIER-S` | `nitpick.toml`, `scripts/build.sh`, `scripts/verify_seed.sh`, `scripts/verify_nikos.sh`, `tests/check_npktext_shape_plan.py` | `NONE -> NONE` | Out-of-tree `npkc --extra-picky=no-wildx` builder + SROA->`ikos-pp`->`ikos-analyzer` NIKOS script + plan checker (`AT-SHP-01`, `AT-SHP-02`). |
| `WP-01` | `Stage 0` | `TIER-M` | `src/contracts/handles.npk`, `src/contracts/ot_types.npk`, `src/session/shape_session.npk`, `src/seed/npktext_shape_seed.npk` | `NONE -> PORT-SHAPE-01` | Frozen `int64` handles, OpenType tags, `Fixed16`/`F2Dot14`, `ShapeSession` arena + `ShapePlan` cache slots, and NIKOS-verified Phase-0 seed (`AT-SHP-01..03`). |
| `WP-02` | `Stage 0` | `TIER-M` | `src/contracts/buffer_types.npk`, `src/buffer/hb_buffer.npk` | `PORT-SHAPE-01 -> PORT-SHAPE-02` | Unified `Buffer` (`GlyphInfo[]`, `GlyphPos[]`, out-buffer ping-pong swap), `ClusterLevel` `0/1/2` mergers, `UNSAFE_TO_BREAK`/`CONCAT` bit helpers (`AT-SHP-04`). |
| `WP-03` | `Stage 0` | `TIER-M` | `src/contracts/outline_paint_sink.npk`, `src/contracts/ext_ports.npk` | `PORT-SHAPE-01, PORT-SHAPE-02 -> PORT-SHAPE-03` | `OutlineCmd` & `ColorPaintCmd` sinks for `npkgui` + clean adapter ports to `npktext-bidi`, `npkcompress`, and `npkimg` (`AT-SHP-04`). |
| `WP-04` | `Stage 1 / Track A` | `TIER-M` | `src/session/sfnt_cursor.npk` | `PORT-SHAPE-01 -> NONE` | Subtraction-guarded big-endian `SfntCursor` (`u8`/`u16`/`i16`/`u24`/`u32`/`Tag`/`F2Dot14`) + monotonic-checked binary-search primitives (`AT-SHP-05`). |
| `WP-05` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/directory_woff.npk` | `PORT-SHAPE-01, PORT-SHAPE-03 -> PORT-SHAPE-04` | SFNT (`.ttf`/`.otf`), `ttcf` Collection (`.ttc`), `WOFF1` (zlib) & `WOFF2` (Brotli + transformed `glyf`/`loca` and `hmtx` reconstruction via `PORT-SHAPE-03`) (`AT-SHP-05`). |
| `WP-06` | `Stage 1 / Track B` | `TIER-H` | `tools/gen_unicode_shaping_tables.py`, `tools/gen_syllable_dfas.py` | `NONE -> NONE` | Zero-dependency Python 3 Unicode 18.0.0 property trie compiler & Ragel-free Indic2 / USE / Myanmar / Khmer deterministic DFA compiler (`AT-SHP-06`). |
| `WP-07` | `Stage 1 / Track B` | `TIER-M` | `src/ucd/norm_tables_u18.npk`, `src/ucd/script_join_tables_u18.npk`, `src/ucd/syllable_dfa_tables_u18.npk` | `PORT-SHAPE-01 -> PORT-SHAPE-05` | Compact static RODATA tables for `ccc`, HarfBuzz compose/decompose exceptions, ISO 15924<->OT tags, `Joining_Type` + `ALAPH`/`DALATH_RISH` groups, Indic & USE categories, and the generated syllable DFAs (`AT-SHP-06`). |
| `WP-08` | `Stage 1 / Track A` | `TIER-M` | `src/sfnt/metrics_cmap.npk` (Part 1: Metrics & kern) | `PORT-SHAPE-01, PORT-SHAPE-04 -> NONE` | `head`, `maxp`, `hhea`, `hmtx`, `vhea`, `vmtx`, `OS/2`, `post`, `name`, and legacy `kern` format 0/2 fallback reader (`AT-SHP-07`). |
| `WP-09` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/metrics_cmap.npk` (Part 2: cmap) | `PORT-SHAPE-01, PORT-SHAPE-04 -> PORT-SHAPE-06` | Hardened `cmap` subtable selector & readers for Format `4` (`idRangeOffset`-safe), Format `12`, Format `13`, and Format `14` (UVS default/non-default) (`AT-SHP-07`). |
| `WP-10` | `Stage 1 / Track A` | `TIER-H` | `src/sfnt/variations.npk` (Part 1: fvar/avar/IVS) | `PORT-SHAPE-01, PORT-SHAPE-04 -> NONE` | Pure-integer `fvar` normalization, `avar` v1.0 & optional v2.0, `ItemVariationStore` region scalar evaluator & `DeltaSetIndexMap` (`AT-SHP-08`). |
| `WP-11` | `Stage 1 / Track A` | `TIER-M` | `src/sfnt/variations.npk` (Part 2: HVAR/VVAR/MVAR) | `PORT-SHAPE-01, PORT-SHAPE-04, PORT-SHAPE-06 -> PORT-SHAPE-07` | Fast variable advance/side-bearing & font-wide metric delta evaluators (`HVAR`, `VVAR`, `MVAR`) (`AT-SHP-08`). |
| `WP-12` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_glyf.npk` (Part 1: Simple & Composite) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-06 -> NONE` | Tolerant `loca` + TrueType `glyf` simple contour quadratic B-spline midpoint expander + iterative depth-`64` `F2Dot14` affine composite walker (`AT-SHP-09`). |
| `WP-13` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_glyf.npk` (Part 2: gvar & IUP) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> NONE` | `gvar` packed tuple-variation decoder + exact integer `IUP-x`/`IUP-y` untouched-point interpolation & phantom-point advance fallback (`AT-SHP-09`). |
| `WP-14` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/outlines_cff.npk` | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> PORT-SHAPE-08` | `CFF` & `CFF2` INDEX parser + Type 2 charstring interpreter (`Q16.16` stack `<=513`, subr depth `<=10`, `MAX_CHARSTRING_OPS`, `CFF2` `blend` var-deltas -> `OutlineCmd`) (`AT-SHP-10`). |
| `WP-15` | `Stage 2 / Track C` | `TIER-H` | `src/sfnt/color_emoji.npk` (Part 1: CPAL & COLR v0/v1) | `PORT-SHAPE-03, PORT-SHAPE-04, PORT-SHAPE-07 -> NONE` | `CPAL` palettes, `COLR` v0 layers, and `COLR` v1 32-format Paint DAG walker with pre-flight cycle/budget abort (**paint nothing** on cycle!) (`AT-SHP-11`). |
| `WP-16` | `Stage 2 / Track C` | `TIER-M` | `src/sfnt/color_emoji.npk` (Part 2: SVG, CBDT & sbix) | `PORT-SHAPE-03, PORT-SHAPE-04 -> PORT-SHAPE-09` | Compressed `SVG ` glyph decompression via `npkcompress` port + `CBDT`/`CBLC` & `sbix` strike selector & PNG/JPEG decode via `npkimg` port (`AT-SHP-11`). |
| `WP-17` | `Stage 1 / Track D` | `TIER-M` | `src/layout/gdef_common.npk` (Part 1: Common Tables) | `PORT-SHAPE-01, PORT-SHAPE-04, PORT-SHAPE-07 -> NONE` | `ScriptList`/`LangSys` (`dev3`->`dev2`->`deva`->`DFLT`->`dflt`->`latn`), `FeatureList`, `LookupList`, `FeatureVariations` (`ConditionSet`), `Coverage` (1/2), `ClassDef` (1/2) (`AT-SHP-12`). |
| `WP-18` | `Stage 1 / Track D` | `TIER-M` | `src/layout/gdef_common.npk` (Part 2: GDEF & Skipper) | `PORT-SHAPE-01, PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07 -> PORT-SHAPE-10` | `GDEF` (`GlyphClassDef`, `AttachList`, `LigCaretList` fmt 1/2/3 with `VariationIndex`, `MarkAttachClassDef`, `MarkGlyphSetsDef`, `ItemVarStore`) + lookup-flag `SkippingIterator` (`IGNORE_MARKS`, `MARK_ATTACHMENT_TYPE`, `USE_MARK_FILTERING_SET`) shared by `GSUB` and `GPOS` (`AT-SHP-12`). |
| `WP-19` | `Stage 2 / Track D` | `TIER-H` | `src/layout/gsub_engine.npk` (Part 1: Types 1..4) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> NONE` | `GSUB` Single (1), Multiple (2 with `512x` buffer growth cap!), Alternate (3), and Ligature (4 with `lig_id`/`lig_comp` & `ClusterLevel` merge) (`AT-SHP-13`). |
| `WP-20` | `Stage 2 / Track D` | `TIER-H` | `src/layout/gsub_engine.npk` (Part 2: Types 5..6) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> NONE` | Iterative depth-`64` Context (5) & Chaining Context (6) (`AT-SHP-13`, `AT-SHP-14`). |
| `WP-21` | `Stage 2 / Track D` | `TIER-M` | `src/layout/gsub_engine.npk` (Part 3: Types 7..8) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-10 -> PORT-SHAPE-11` | Non-recursive Extension (7) + right-to-left Reverse Chaining Single (8) + automatic `UNSAFE_TO_BREAK` / `UNSAFE_TO_CONCAT` flagging (`AT-SHP-14`). |
| `WP-22` | `Stage 2 / Track E` | `TIER-H` | `src/layout/gpos_engine.npk` (Part 1: ValueRecord & Types 1..2) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> NONE` | Saturating-`int32` `ValueRecord` + `Device`/`VariationIndex` delta applier, `GPOS` Single (1) & Pair (2 fmt 1 & `ClassDef` fmt 2) + `UNSAFE_TO_BREAK` (`AT-SHP-15`). |
| `WP-23` | `Stage 2 / Track E` | `TIER-H` | `src/layout/gpos_engine.npk` (Part 2: Cursive & Marks 3..6) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> NONE` | `Anchor` fmt 1/2/3, cycle-guarded (`steps < buf.len`) Cursive (3 with `RIGHT_TO_LEFT`), Mark-to-Base (4), Mark-to-Ligature (5), Mark-to-Mark (6) (`AT-SHP-15`, `AT-SHP-16`). |
| `WP-24` | `Stage 2 / Track E` | `TIER-M` | `src/layout/gpos_engine.npk` (Part 3: Types 7..9 & Post) | `PORT-SHAPE-02, PORT-SHAPE-04, PORT-SHAPE-07, PORT-SHAPE-10 -> PORT-SHAPE-12` | Iterative Context (7), Chaining Context (8), non-recursive Extension (9), final cursive chain + mark offset propagation & `zero_mark_widths_by_gdef` (`AT-SHP-16`). |
| `WP-25` | `Stage 2 / Track F` | `TIER-H` | `src/buffer/normalize.npk` | `PORT-SHAPE-02, PORT-SHAPE-05, PORT-SHAPE-06 -> NONE` | HarfBuzz-compatible normalizer (`ccc` canonical sort, script compose/decompose preferences, Hangul Jamo `L+V+T`, `cmap` fmt 14 UVS & `Default_Ignorable`) (`AT-SHP-17`). |
| `WP-26` | `Stage 3 / Track F` | `TIER-M` | `src/shapers/plan_compiler.npk`, `src/shapers/default_hangul_hebrew.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> NONE` | Cached stage-paused `ShapePlan` compiler + Default (Latin/Cyrillic/Greek/CJK), Hangul (`calt`-scoped), and Hebrew fallback shapers (`AT-SHP-18`). |
| `WP-27` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/arabic_joining.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> PORT-SHAPE-13` | 7-state Arabic/Syriac joining machine (`isol..fin3` + hardened `stch`), whose `isol`/`init`/`medi`/`fina` masks `WP-29` reuses for the joining `USE` scripts (N'Ko, Mongolian) (`AT-SHP-19`). |
| `WP-28` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/indic2_shaper.npk` | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> NONE` | Table-DFA Indic2 shaper (`dev2..mlm2` + legacy `deva..mlym`): syllable segmentation, `Reph`, `Rakar`, pre-base matra & `halant` reordering (`AT-SHP-20`). |
| `WP-29` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/use_sea_emoji.npk` (Part 1: USE & Emoji) | `PORT-SHAPE-05..07, PORT-SHAPE-10..13 -> NONE` | Table-DFA Universal Shaping Engine (`USE`: Tibetan, Javanese, Balinese, Chakma, N'Ko, Mongolian, etc.) + Emoji ZWJ / skin-tone / flag cluster merge for the Default shaper (`AT-SHP-21`). |
| `WP-30` | `Stage 3 / Track F` | `TIER-H` | `src/shapers/use_sea_emoji.npk` (Part 2: Myanmar, Khmer, Thai) | `PORT-SHAPE-05..07, PORT-SHAPE-10..12 -> PORT-SHAPE-14` | Table-DFA Myanmar (`mym2`), Khmer (`khmr` coeng), and Thai/Lao (`SARA AM` decomposition/reordering) shapers (`AT-SHP-21`). |
| `WP-31` | `Stage 4` | `TIER-H` | `src/api/npktext_shape_api.npk`, `src/bin/npk_hb_shape.npk`, `tests/harfbuzz_diff_oracle.py`, `tests/malicious_font_fuzzer.py` | `PORT-SHAPE-01..14 -> NONE` | Public `npkgui` facade, `hb-shape`-compatible CLI, HarfBuzz 15.2.0 / HarfRust 0.16.2 differential oracle (`6,863` tests, AOTS included), malicious-font fuzzer & NIKOS `SAFE` signoff (`AT-SHP-22..24`). |

---

## 6. Machine-Checkable Acceptance Gates (`AT-SHP-01..24`)

| Gate ID | Stage | Concrete Pass / Fail Verification Criterion |
| :--- | :--- | :--- |
| `AT-SHP-01` | `Stage 0` | `scripts/verify_seed.sh` compiles `src/seed/npktext_shape_seed.npk` (`--extra-picky=no-wildx`) to zero-libc static ELFs with `-O0 == -O2` exit `0`. |
| `AT-SHP-02` | `Stage 0` | `check_npktext_shape_plan.py` verifies `0` file collisions across Tracks `A..F` and 100% port ownership parity across `WP-00..WP-31`. |
| `AT-SHP-03` | `Stage 0` | NIKOS (`SROA -> ikos-pp -> ikos-analyzer`) proves `npk.npktext_shape_seed.nikos_proof_harness` `SAFE` (`0` unsafe checks, `0` warnings). |
| `AT-SHP-04` | `Stage 0` | `Buffer` preserves monotonic `cluster_byte_off` across `1->N`, `N->1`, and `M->N` edits under `ClusterLevel.MonotoneGraphemes` & `MonotoneCharacters`. |
| `AT-SHP-05` | `Stage 1` | `SfntCursor` & SFNT/TTC/WOFF reader reject every out-of-range or wraparound offset/length and negative 16-bit count case (the `CVE-2025-27363` / `CVE-2026-84524` classes) with `0` traps and unpack valid `.ttf`/`.otf`/`.ttc`/`.woff` tables identically to `fontTools`. |
| `AT-SHP-06` | `Stage 1` | Generated Unicode 18.0.0 normalization/joining/Indic/USE tables & table DFAs compile with `0` Ragel/C dependencies and match Unicode 18.0.0 UCD properties `100.00%`. |
| `AT-SHP-07` | `Stage 1` | `cmap` formats `4`, `12`, `13`, `14` match `read-fonts`/`skrifa` `100%` across Noto Sans, Noto Sans CJK, Noto Color Emoji, and malformed unsorted-`endCode` fuzz tables. |
| `AT-SHP-08` | `Stage 1` | Variable-font `F2Dot14` normalization (`fvar`+`avar`) and `HVAR`/`VVAR`/`MVAR` match `skrifa`'s fixed-point results bit-exact, and HarfBuzz 15.2.0 (float scalars) within `<= 1` unit, with **`0` floating-point instructions** in `variations.ll`. |
| `AT-SHP-09` | `Stage 2` | `glyf` + `gvar` (with `IUP` and depth-`64` composites) match `skrifa` outline commands within `<= 1` font unit across Inter Variable, Roboto Flex, and recursive-composite fuzz fonts; descending-`loca` glyphs, which `skrifa` drops (`fontations#2528`), match FreeType instead. |
| `AT-SHP-10` | `Stage 2` | `CFF` & `CFF2` Type 2 VM extracts identical cubic outlines to `skrifa` on Source Sans 3 / Adobe VF fonts and halts `callsubr` bombs at `MAX_CHARSTRING_OPS`. |
| `AT-SHP-11` | `Stage 2` | `COLR` v0/v1 extracts valid Noto Color Emoji v1 paint trees, emits **0 commands** on cyclic `COLRv1` graphs, and bridges `CBDT`/`sbix` PNG glyphs through `PORT-SHAPE-03` (`npkimg`). |
| `AT-SHP-12` | `Stage 1` | `GDEF` (`GlyphClassDef`, `LigCaretList` variable carets, `MarkGlyphSetsDef`) & `FeatureVariations` match HarfBuzz 15.2.0 across Adobe AOTS `GDEF` subtests. |
| `AT-SHP-13` | `Stage 2` | `GSUB` Types `1..4` pass 100% of Adobe AOTS `GSUB` 1..4 tests and cleanly cap `GSUB` Type 2 billion-laughs expansion at `max(65536, 512 * input_len)` glyphs. |
| `AT-SHP-14` | `Stage 2` | `GSUB` Types `5..8` pass 100% of Adobe AOTS contextual/extension/reverse-chaining tests, reject recursive Extension Type 7, and propagate `UNSAFE_TO_BREAK`/`UNSAFE_TO_CONCAT`. |
| `AT-SHP-15` | `Stage 2` | `GPOS` Types `1..2` + `Device`/VarIdx use saturating `int32` positioning (`HarfRust #420` regression pass) and pass 100% of Adobe AOTS `GPOS` 1..2 tests. |
| `AT-SHP-16` | `Stage 2` | `GPOS` Types `3..9` pass 100% of Adobe AOTS cursive/mark/contextual tests and break cyclic Cursive/Mark-to-Mark parent chains in `<= buf.len` steps. |
| `AT-SHP-17` | `Stage 2` | Normalizer matches HarfBuzz's script-aware compose/decompose behavior across canonical mark ordering (`ccc`), Hangul Jamo, and UVS variation sequences. |
| `AT-SHP-18` | `Stage 3` | Default (Latin/Cyrillic/Greek/CJK), Hangul, and Hebrew shapers match `hb-shape` 15.2.0 across Noto Sans, Noto Serif Hebrew, and Noto Sans KR. |
| `AT-SHP-19` | `Stage 3` | Arabic/Syriac joining shaper matches `hb-shape` 15.2.0 across Amiri, Scheherazade New, Noto Nastaliq Urdu, and Syriac `stch` tests. |
| `AT-SHP-20` | `Stage 3` | Table-DFA Indic2 shaper matches `hb-shape` 15.2.0 across all 9 Indic scripts (`Noto Sans Devanagari`, `Bengali`, `Gurmukhi`, `Gujarati`, `Oriya`, `Tamil`, `Telugu`, `Kannada`, `Malayalam`). |
| `AT-SHP-21` | `Stage 3` | Table-DFA `USE`, Myanmar, Khmer, and Thai/Lao shapers and Emoji ZWJ clustering match `hb-shape` 15.2.0 across Noto Sans Myanmar, Khmer, Thai, Tibetan, Javanese, N'Ko, Mongolian, and Noto Color Emoji ZWJ families. |
| `AT-SHP-22` | `Stage 4` | **Line-Break Safe-Cut Gate**: For `10,000` wrapped multi-script paragraphs, slicing shaped buffers at non-`UNSAFE_TO_BREAK` clusters gives **100.00% identical** `glyph_id`, `cluster_byte_off` and `GlyphPos` values to shaping each piece from scratch with the neighboring text passed as context (glyph flags and scratch fields such as `lig_id` are excluded, as in HarfBuzz's `HB_BUFFER_FLAG_VERIFY`)! |
| `AT-SHP-23` | `Stage 4` | **HarfBuzz 15.2.0 / HarfRust 0.16.2 Differential Conformance Gate**: `npk_hb_shape` passes `>= 99.5%` of applicable OpenType tests in HarfBuzz's `in-house` + `aots` + `unicode-org/text-rendering-tests` suites (excluding out-of-scope Apple legacy AAT `morx` unless enabled). |
| `AT-SHP-24` | `Stage 4` | `malicious_font_fuzzer.py` runs OSS-Fuzz/Fontations corpus + `100,000` mutated fonts with `0` traps, `0` leaks, `0` `TickBudget` hangs; full library passes `--extra-picky=no-wildx` and NIKOS `SAFE` (`0` warnings). |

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
- **HarfRust 0.16.2 (`harfbuzz/harfrust`) & Google Fonts `Fontations`**: [https://github.com/harfbuzz/harfrust](https://github.com/harfbuzz/harfrust), [https://github.com/googlefonts/fontations](https://github.com/googlefonts/fontations), & [RUSTSEC-2026-0206 (`rustybuzz` archived)](https://github.com/harfbuzz/rustybuzz)
- **Unicode Text Rendering Tests & Adobe OpenType Test Suite (AOTS)**: [https://github.com/unicode-org/text-rendering-tests](https://github.com/unicode-org/text-rendering-tests)
- **Font Parsing CVEs Mitigated by Design**: [CVE-2025-27363 (FreeType KEV)](https://nvd.nist.gov/vuln/detail/CVE-2025-27363), [CVE-2025-43445 (ZDI-25-1006 CoreText)](https://www.zerodayinitiative.com/advisories/ZDI-25-1006/), [CVE-2026-84524 (Apple FontParser)](https://nvd.nist.gov/vuln/detail/CVE-2026-84524)

#!/usr/bin/env bash
# scripts/ci.sh [--part K/N]
#
# Every gate of npktext-shape: the Phase-0 seed, the proof gate, and one suite for each work package. What a suite checks is
# written at its top. --part 2/4 runs every fourth step, beginning with the second: four machines share the work.
#
# npkcompress and npktext-bidi have to be checked out next to this repository. NIKOS is needed too: where it is not installed, as on hosted
# runners, NPKTEXT_SHAPE_ALLOW_NO_NIKOS=1 leaves the proofs out and says so; everything else runs.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

part=1 parts=1
if (( $# > 0 )); then
    [[ $# == 2 && "$1" == --part && "$2" =~ ^([1-9])/([1-9])$ ]] && (( BASH_REMATCH[1] <= BASH_REMATCH[2] )) || {
        echo "usage: scripts/ci.sh [--part K/N]" >&2
        exit 2
    }
    part="${BASH_REMATCH[1]}" parts="${BASH_REMATCH[2]}"
fi

for sibling in npkcompress npktext-bidi; do
    [[ -d "../$sibling/src/api" ]] || {
        echo "[ci] FAIL: ../$sibling is missing: git clone https://github.com/shaglama/$sibling next to this repository" >&2
        exit 1
    }
done

has_nikos=0
if command -v "${IKOS_PP:-ikos-pp}" >/dev/null 2>&1 && command -v "${IKOS_ANALYZER:-ikos-analyzer}" >/dev/null 2>&1; then
    has_nikos=1
elif [[ "${NPKTEXT_SHAPE_ALLOW_NO_NIKOS:-0}" != "1" ]]; then
    echo "[ci] FAIL: ikos-pp / ikos-analyzer not found (set NPKTEXT_SHAPE_ALLOW_NO_NIKOS=1 to do without the proofs)" >&2
    exit 1
fi

count=0 ran=0
step() { # label, command...
    count=$((count + 1))
    (( (count - 1) % parts == part - 1 )) || return 0
    echo "=== [$count] $1 ==="
    shift
    "$@"
    ran=$((ran + 1))
}

if (( has_nikos )); then
    step "Phase-0 seed (AT-SHP-01, AT-SHP-03)" bash scripts/verify_seed.sh --require-nikos
    step "the proof gate finds planted faults" python3 -B tests/nikos_gate.py
else
    step "Phase-0 seed (AT-SHP-01), without NIKOS" bash scripts/verify_seed.sh
fi
step "the blueprint and the code agree (AT-SHP-02)" python3 -B tests/check_npktext_shape_plan.py
step "WP-01 session, handles and fixed-point numbers" python3 -B tests/wp01_session.py
step "WP-02 buffer of glyphs, next to HarfBuzz's (AT-SHP-04)" python3 -B tests/wp02_buffer.py
step "WP-03 npkcompress and npktext-bidi through one file" python3 -B tests/wp03_ports.py
step "WP-04, WP-05 SFNT, collections, WOFF and WOFF2 (AT-SHP-05)" python3 -B tests/wp05_directory.py
step "WP-06, WP-07 Unicode tables and syllable machines, next to HarfBuzz's (AT-SHP-06)" python3 -B tests/wp07_unicode.py
step "WP-08, WP-09 metrics, names, kerning and characters (AT-SHP-07)" python3 -B tests/wp09_metrics.py
step "WP-10, WP-11 variable fonts (AT-SHP-08)" python3 -B tests/wp11_variations.py
step "WP-12, WP-13 TrueType outlines (AT-SHP-09)" python3 -B tests/wp13_outlines.py
step "WP-14 PostScript outlines (AT-SHP-10)" python3 -B tests/wp14_cff.py
step "WP-15, WP-16 glyphs with colours (AT-SHP-11)" python3 -B tests/wp16_color.py
step "WP-17, WP-18 what the tables for layout say, next to HarfBuzz (AT-SHP-12)" python3 -B tests/wp18_tables.py
step "WP-19 to WP-24 the lookups of GSUB and GPOS, next to HarfBuzz's (AT-SHP-13 to 16)" python3 -B tests/wp24_lookups.py
step "WP-25 composing, decomposing and ordering of marks, next to HarfBuzz's (AT-SHP-17)" python3 -B tests/wp25_normalize.py
step "WP-26 to WP-30 whole runs of text in all scripts, next to HarfBuzz's (AT-SHP-18 to 21)" python3 -B tests/wp26_shape.py
step "WP-26 the fast path for plain text, and how long shaping takes (AT-SHP-25)" python3 -B tests/wp26_fast.py
step "WP-26 to WP-30 the lines of HarfBuzz's own tests (AT-SHP-23)" python3 -B tests/harfbuzz_diff_oracle.py
step "WP-31 lines cut where the glyphs allow it (AT-SHP-22)" python3 -B tests/wp31_cuts.py
step "WP-31 fonts that mean harm (AT-SHP-24)" python3 -B tests/malicious_font_fuzzer.py
step "WP-31 the public file, and what layout outside needs (AT-SHP-26)" python3 -B tests/wp31_api.py

echo "[ci] $ran of $count steps passed (part $part/$parts)$( (( has_nikos )) || echo ', without the proofs')"

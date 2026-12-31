#!/usr/bin/env python3
"""WP-26 and later: whole runs of text (AT-SHP-18 to 21). Random runs in the scripts that a font has go through HarfBuzz's hb_shape and through this library: with
features turned on and off, for all of the run or a part, languages, both directions, all cluster levels and flags, and at positions of variable fonts. Glyphs, clusters,
flags, advances and offsets have to be the same."""

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import ctypes
from pathlib import Path
import random
import struct
import sys
from unicodedata import category, decomposition

from suite import Program
from reference import Reference, fonts, library, tag, with_table
from wp11_variations import positions, tables
from wp18_tables import joined, made_gdef, made_layout, scripts, usable
from wp24_lookups import FEW, Maker
import numpy as np

program = Program(Path(__file__).with_suffix(".npk"))
library.hb_unicode_funcs_get_default.restype = ctypes.c_void_p
unicode = ctypes.c_void_p(library.hb_unicode_funcs_get_default())
library.hb_unicode_script.restype = ctypes.c_uint32

SCRIPTS = b"DFLT", b"dflt", b"latn", b"deva", b"dev2", b"arab"
INDIA = [(0x900 + 0x80 * i, tuple(t.split())) for i, t in enumerate((b"deva dev2", b"beng bng2", b"guru gur2", b"gujr gjr2", b"orya ory2", b"taml tml2", b"telu tel2", b"knda knd2", b"mlym mlm2"))]
# Syllables, for each of these scripts at the same places of its block: conjuncts, a first ra, signs on all sides, joiners, and what makes no sense. Those above FF are characters
SYLLABLES = [[int(c, 16) for c in w.split()] for w in """15 4D 30/30 4D 15/30 4D 15 4B 4D/15 4D 200D 30/1F 4D 200C 2F 3F/1F 4D 200D 2F 3F/2B 3F 4D/1A 4D 1A 4D/38 4D 31 4D 31 4D/24 4D 30 4D 15
24 4D 30 4D 200D 15/30 4D 200D 15/30 200D 4D 15/15 3C 3F 02/15 46 3E/15 47 3E 02/15 4D 2F 3F/30 4D 07/05 3E/15 4D 15 4D 15 3F 02/30 4D/4D 15/3F/02/4E 15/15 4E/15 4D 24 4D 30 3F/30 4D 15 4D 24 40 02
15 41 4D/15 4D 2F 4D 30 47 02/30 4D 15 4D 30 3E/15 48 02/15 46 57/2F 3C 4D 15/32 4D 32 46/30 4D 05/15 4D 32 4D 35 3F 951/15 951 3F/4E 15 4D 15 46/16 4D 200C 4D 15/25CC 3F/30 4D 25CC 4B/15 4D 2F 4D 32/15 4D 32 4D 2F/15 4D 35 4D 32 41""".replace("\n", "/").split("/")]
NAMES = ["zhmo", "zhhk", "zhtw", "zhcn", *(n + "  " for n in "ko ja de tr ro mo sr nl ca ur fa sd ks mr ne".split())]           # of languages, two letters and two for the region
APPLE = {b"morx", b"mort", b"kerx", b"trak", b"feat", b"ankr", b"lcar"}         # tables for layout that this library doesn't read
SPECIAL = [0x200C, 0x200D, 0x34F, 0xFE00, 0xFE0F, 0xAD, 0x2044, 0x301, 0x308, 0x323, 0x20, 0xA0, 0x2003, 0x2009, 0x202F, 0x2011, 0x25CC, 0x28, 0x29, 0xAB, 0x3C, 0x5D, 0x7B,
           0x1F468, 0x1F469, 0x1F3FB, 0x1F3FF, 0x2764, 0x1F1E9, 0x1F1EA, 0xE0067, 0xE007F, 0x302E, 0x302F, 0x1100, 0x1161, 0x11A8, 0xA960, 0xD7B0, 0xD7CB, 0xFF9E]
WORDS = ("office fjord affluent Tj AV To WAVE f f i ffi ffl fi 1/2 31/64 123 -> => != === www <!-- /* */ :: |> <=> *** 0xFF ... ,, -- --> (a) [b] {c} e\u0301 A\u030A o\u0323\u0302 "
         "\u05E9\u05B8\u05C1\u05DC\u05D5\u05B9\u05DD \u05D1\u05BC\u05B0 \u05E9\u05BC\u05C2 \u05D9\u05B4 \uD55C\uAE00 \uC548\uB155 \u1112\u1161\u11AB \uAC00\u11A8 \u1100\u1161\u302E "
         "\u0627\u0644\u0633\u0644\u0627\u0645 \u0639\u0644\u064A\u0643\u0645 \u0644\u0644\u0647 \u0644\u0645\u062D \u0644\u0645\u062C \u0628\u0651\u064E\u0628 \u0634\u0651\u0650\u0670 \u0644\u0622 \u06CC\u06C1 "
         "\u0628\u0640\u0640\u0628 \u0647\u200D \u0623\u064F\u0655\u0654 \u0628\u0650\u0655\u0654\u064B \u0670\u06DC \u070F\u0710\u0712\u0713\u0715\u0710 \u0715\u0710 \u0710\u0710 \u072B\u0720\u0721\u0710 \u0601\u0661\u0662").split(" ")


def sorted_out(characters: list[int]) -> dict[str, list[int]]:
    out = defaultdict(list)
    for c in characters:
        out[library.hb_unicode_script(unicode, c).to_bytes(4, "big").decode()].append(c)
    return out


def by_script(font: Reference) -> dict[str, list[int]]:
    return sorted_out(np.flatnonzero(font.characters()).tolist())


# Scripts that are shaped by syllables, or as Thai, and all of their characters
SYLLABIC = {s: c for s, c in sorted_out(range(0x700, 0x20000)).items() if s not in ("Zyyy", "Zinh", "Zzzz") and (s in ("Thai", "Laoo", "Mong", "Nkoo", "Adlm", "Phag") or any(category(chr(x)) == "Mc" for x in c))}


def script_tags(script: str) -> list[bytes]:
    """OpenType's, the best first"""
    counts, found = [ctypes.c_uint(3), ctypes.c_uint(0)], (ctypes.c_uint32 * 3)()
    library.hb_ot_tags_from_script_and_language(ctypes.c_uint32(tag(script)), None, ctypes.byref(counts[0]), found, ctypes.byref(counts[1]), None)
    return [t.to_bytes(4, "big") for t in found[:counts[0].value]]


def word(chance: random.Random, script: str, have: list[int]) -> str:
    """Something that makes sense in the script, or nearly"""
    marks, letters = [c for c in have if category(chr(c))[0] == "M"], [c for c in have if category(chr(c))[0] != "M"]
    if marks and letters and chance.random() < 0.5:
        return "".join(chr(c) for _ in range(chance.randrange(1, 4)) for c in (*chance.choices(letters, k=chance.choice((1, 1, 1, 2))), *chance.choices(marks, k=chance.randrange(6))))
    block = next((b for b, t in INDIA if t[0].decode().capitalize() == script), 0)
    if not block or chance.random() < 0.2:
        return chance.choice(WORDS)
    return "".join(chr(c if c > 0xFF else block + c) for _ in range(chance.randrange(1, 4)) for c in chance.choice(SYLLABLES))


def run(chance: random.Random, have: dict[str, list[int]], script: str, languages: list[int], features: list[int], no_marks: bool) -> list[int]:
    pools = [have.get(script, [0x61])] * 14 + [have.get("Zyyy", [0x20])] * 3 + [have.get("Zinh", [0x301]), [c for p in have.values() for c in p[:200]] or [0x61], SPECIAL]
    pools = [p for p in pools if p]
    text = ""
    for _ in range(chance.choice((1, 1, 2, 3, 5))):
        text += word(chance, script, have.get(script, [])) if chance.random() < 0.4 else "".join(chr(chance.choice(chance.choice(pools))) for _ in range(chance.choice((1, 2, 4, 8, 15))))
    around = ["".join(chr(chance.choice(chance.choice(pools))) for _ in range(chance.randrange(4))) if chance.random() < 0.2 else "" for _ in range(2)]
    if no_marks:
        text = "".join(c for c in text if category(c)[0] != "M")
    data = [t.encode("utf-8", "surrogatepass") for t in (around[0], text, around[1])]
    if chance.random() < 0.02 and not no_marks:
        data[1] += bytes(chance.randrange(256) for _ in range(4)) + b" "
    lo, hi = len(data[0]), len(data[0]) + len(data[1])
    asked = []
    for _ in range(chance.choice((0, 0, 0, 1, 2, 5))):
        whole = chance.random() < 0.6
        a, b = sorted((chance.randrange(hi + 2), chance.randrange(hi + 2)))
        asked += [chance.choice(features), chance.choice((0, 0, 1, 1, 1, 2, 3)), *((0, 0xFFFFFFFF) if whole else (a, b))]
    whole = b"".join(data)
    leftwards = chance.random() < (0.9 if script in ("Hebr", "Arab", "Syrc") else 0.15)
    return [len(whole), lo, hi, leftwards, tag(script), chance.choice(languages), chance.choice((0, 0, 1, 1, 2, 3)), chance.choice((0, 0, 0, 4, 4, 1, 2, 6, 16, 20)), len(asked) // 4, tag(chance.choice(NAMES)) if chance.random() < 0.1 else 0, *asked,
            *np.frombuffer(whole + bytes(-len(whole) % 4), np.uint32).tolist()]


def judge(name: str, place: list, runs: list, mine: np.ndarray, theirs: np.ndarray, near: int) -> tuple[int, int]:
    """Glyphs, and places that are a few units beside HarfBuzz's"""
    a = b = glyphs = apart = 0
    for r in runs:
        x, y = (w[at:at + 2 + 6 * int(w[at + 1])] for w, at in ((mine, a), (theirs, b)))
        a, b = a + len(x), b + len(y)
        glyphs += int(x[1])
        if x.tolist() == y.tolist() or not x[0] and not y[0]:
            continue
        p, q = x[2:].reshape(-1, 6), y[2:].reshape(-1, 6)
        if len(p) == len(q) and (p[:, :3] == q[:, :3]).all():
            far = np.abs(p[:, 3:].astype(np.int32) - q[:, 3:].astype(np.int32))
            if far.max() <= near:
                apart += np.count_nonzero(far)
                continue
        start = 10 + 4 * r[8]
        text = np.array(r[start:], np.uint32).tobytes()[r[1]:r[2]].decode("utf-8", "replace")
        show = lambda w: [[int(v) if i < 3 else int(v) - (int(v) >> 31 << 32) for i, v in enumerate(row)] for row in w[2:].reshape(-1, 6).tolist()]
        asked = [(f.to_bytes(4, "big").decode(), *rest) for f, *rest in np.array(r[10:start]).reshape(-1, 4).tolist()]
        sys.exit(f"{name} {place} {'<-' if r[3] else '->'} {r[4].to_bytes(4, 'big').decode()} {r[5].to_bytes(4, 'big')} level {r[6]} flags {r[7]} {asked} {r[1:3]}\n"
                 f"{text!r} {[f'{ord(c):04X}' for c in text]}\nhere     {x[0]} {show(x)}\nHarfBuzz {y[0]} {show(y)}")
    assert a == len(mine) and b == len(theirs)
    return glyphs, apart


def kern_programs(data: bytes) -> bool:
    """Whether `kern` has a state machine of Apple's"""
    at, size = tables(data).get(b"kern", (0, 0))
    t, at = data[at:at + size], 8
    if size < 8 or t[:4] != b"\0\1\0\0":
        return False
    for _ in range(int.from_bytes(t[4:8], "big")):
        if t[at + 5:at + 6] == b"\1":
            return True
        at += max(int.from_bytes(t[at:at + 4], "big"), 8)
    return False


def compare(name: str, data: bytes, count: int, chosen: tuple[str, ...] = ()) -> np.ndarray:
    chance = random.Random(name)
    apple = APPLE & set(tables(data)) | ({b"kern"} if kern_programs(data) else set())
    if apple:
        data = with_table(data, b"zzzz", b"", tuple(apple))
    plain = Reference(data)
    # HarfBuzz measures pictures to put marks on them when the font has no rules for that. This library measures outlines alone.
    pictures = {b"CBDT", b"sbix", b"COLR"} & set(tables(data)) and b"GPOS" not in tables(data)
    have = by_script(plain)
    known = {script_tag(t) for table in (b"GSUB", b"GPOS") for t, _ in scripts(data, table)}
    if chosen:
        usable_scripts = [s for s in chosen if s in have or s.lower() in known] or ["Latn"]
    else:
        usable_scripts = [s for s in have if s not in ("Zyyy", "Zinh", "Zzzz")] * 3 + ["Latn", "Zyyy"]
    languages = [0, 0, 0] + [l for table in (b"GSUB", b"GPOS") for _, ls in scripts(data, table) for l in ls]
    features = [tag(t) for t in ("liga", "kern", "calt", "smcp", "salt", "aalt", "frac", "mark", "ccmp", "rand", "locl", "zzzz")] + sorted(feature_tags(data)) * 2
    runs = [run(chance, have, chance.choice(usable_scripts), languages, features, bool(pictures)) for _ in range(count)]
    words = np.array([v for r in runs for v in r], np.uint32)
    places = [[]] + (positions(data, 2, 26)[-2:] if b"fvar" in tables(data) else [])
    total = np.zeros(4, int)
    for place in places:
        [(glyphs, *_, out)] = program.batch("runs", [(len(data), 0, len(place), data + b"".join(struct.pack("<Ii", *c) for c in place) + words.tobytes())])
        assert glyphs >= 0, name
        total += 1, len(runs), *judge(name, place, runs, np.frombuffer(out, np.uint32), Reference(data, 0, place).shaped(words), 3 if place else 0)
    return total


def made_font(name: str, data: bytes) -> bytes:
    """With rules at random for the few glyphs that its characters have, for features with well-known names"""
    chance = random.Random(name)
    axes = int.from_bytes(data[tables(data)[b"fvar"][0] + 8:][:2], "big")
    letters = chance.choice(("abcdef", "abcdef", "a\u05D0\u05D1\u05D2\u05B0\u05BC", "\u1100\u1161\u11A8\uAC00b\u302E", "\u10D0\u10D1ab\u2010-", "\u03B1\u03B9\u0430\u0438\u0308\u0345", "\u0628\u0627\u0644\u064E\u0651\u0640", "\u0710\u0712\u0715\u070F\u0730\u0716",
                            "\u0712\u070F\u0711\u0640\u0715\u0728"))
    scripts, forms = SCRIPTS, b""
    kind = chance.random()
    if kind < 0.3:                      # a script that is shaped by syllables
        script = chance.choice(sorted(SYLLABIC))
        marks = [c for c in SYLLABIC[script] if category(chr(c))[0] == "M"] or SYLLABIC[script]
        letters = "".join(map(chr, dict.fromkeys(chance.choices(SYLLABIC[script], k=4) + chance.choices(marks, k=4)))) + "\u25CC\u200C\u200D \u034F"
        scripts, forms = (*script_tags(script), b"DFLT", b"latn"), (
            b" rphf rphf rkrf pref pref abvf blwf blwf half pstf vatu cjct cfar isol init medi fina abvs blws haln pres psts nukt akhn fin2 med2 ccmp clig" * 2)
    elif kind < 0.65:                   # a script of India: ka, ra, virama, two vowel signs, nukta, and some of the others
        block, tags = chance.choice(INDIA)
        letters = "".join(chr(block + c) for c in (0x15, 0x30, 0x4D, chance.choice((0x3F, 0x46, 0x47, 0x4E)), *chance.sample((0x3E, 0x3C, 0x02, 0x24, 0x05, 0x07, 0x41, 0x4B, 0x47, 0x2F, 0x40, 0x31), 3)))
        letters += "\u25CC\u200D\u200C 2-\u0951"
        scripts, forms = (*tags, b"DFLT", b"latn"), b" nukt akhn rphf rphf rkrf pref pref blwf blwf abvf half half pstf vatu cjct init pres abvs blws psts haln" * 2
    else:
        letters += "12\u0301\u0323 \u2044\u05D0"
    characters = sorted((ord(c), 1 + i) for i, c in enumerate(letters))
    groups = [(c, c, g) for i, (c, g) in enumerate(characters) if not i or characters[i - 1][0] != c]
    cmap = joined(struct.pack(">4HI", 0, 1, 3, 10, 0), [(8, 4, struct.pack(">2H3I", 12, 0, 16 + 12 * len(groups), 0, len(groups)) + b"".join(struct.pack(">3I", *g) for g in groups))])
    data = with_table(with_table(data, b"cmap", cmap), b"GDEF", made_gdef(chance, FEW, axes))
    if chance.random() < 0.1:
        data = with_table(data, b"zzzz", b"", (b"GDEF",))
    for table, usual, mine in (b"GSUB", b"liga calt ccmp locl rlig clig rclt ss01 salt frac numr dnom rand ltra ltrm rtla rtlm aalt vert ljmo vjmo tjmo stch stch isol fina fin2 fin3 medi med2 init mset", False), \
                              (b"GPOS", b"kern kern mark mkmk dist abvm blwm ss01 cpsp", True):
        maker = Maker(name, mine)
        if chance.random() < 0.9:
            data = with_table(data, table, made_layout(chance, FEW, axes, [maker.lookup(i) for i in range(maker.count)], tuple((usual + forms).split()), scripts))
    return data


def old_arabic(name: str, data: bytes) -> bytes:
    """A font without rules, with characters that Unicode has for the forms of Arabic letters and for ligatures; or whose glyphs are the characters of the code page 1256"""
    chance = random.Random(name)
    data = with_table(data, b"zzzz", b"", (b"GSUB", b"GPOS", b"GDEF", b"kern"))
    without, same = chance.choice((0, 0.01, 0.1)), chance.choice((0.01, 0.03, 0.1))
    letters = [c for c in (*range(0x621, 0x6D4), *range(0x20, 0x40), *range(0xFB50, 0xFE00), *range(0xFE70, 0xFF00), 0xF201, 0xF211, 0xF2EE) if chance.random() >= without]
    formed = {int(decomposition(chr(c)).split()[1], 16) for c in (*range(0xFB50, 0xFBFF), *range(0xFE80, 0xFEF5)) if decomposition(chr(c))}
    letters.sort(key=lambda c: c not in formed if chance.random() < 0.97 else True)
    glyphs = {c: 10 + (chance.randrange(60) if chance.random() < same else i) for i, c in enumerate(letters)}
    if chance.random() < 0.3:
        glyphs = {ord(bytes([c]).decode("cp1256")): c for c in range(0x20, 0x100)}
        glyphs |= {c: chance.randrange(1, 255) for c in list(glyphs)[:200] if c < 0x600 and chance.random() < 0.1}
    data = with_table(data, b"cmap", joined(struct.pack(">4HI", 0, 1, 3, 10, 0), [
        (8, 4, struct.pack(">2H3I", 12, 0, 16 + 12 * len(glyphs), 0, len(glyphs)) + b"".join(struct.pack(">3I", c, c, g) for c, g in sorted(glyphs.items())))]))
    return with_table(data, b"maxp", struct.pack(">IH", 0x00005000, 65535))


def damaged(name: str, data: bytes, count: int) -> int:
    """Errors in the tables that shaping reads. Nothing may trap, and both builds have to do the same."""
    chance, cases = random.Random(name), []
    have, where = by_script(Reference(data)), [r for t, r in tables(data).items() if t in (b"GSUB", b"GPOS", b"GDEF", b"cmap", b"kern", b"hhea", b"hmtx", b"glyf", b"loca", b"CFF ", b"fvar", b"HVAR") and r[1]]
    features = sorted(feature_tags(data)) or [tag("liga")]
    for _ in range(count):
        file = bytearray(data)
        for _ in range(chance.choice((1, 1, 2, 5, 20))):
            at, size = chance.choice(where)
            file[at + (chance.randrange(min(size, 60)) if chance.random() < 0.3 else chance.randrange(size))] = chance.choice((0, 1, 2, 5, 255, chance.randrange(256)))
        runs = [run(chance, have, chance.choice([*have, "Latn"]), [0], features, False) for _ in range(10)]
        cases.append((len(file), 0, 0, bytes(file) + np.array([v for r in runs for v in r], np.uint32).tobytes()))
    program.batch("runs", cases, True)
    return len(cases)


def script_tag(t: int) -> str:
    return t.to_bytes(4, "big").decode("latin-1")


def feature_tags(data: bytes) -> set[int]:
    out = set()
    for table in b"GSUB", b"GPOS":
        if table in tables(data):
            at, size = tables(data)[table]
            t = data[at:at + size]
            first = int.from_bytes(t[6:8], "big")
            for i in range(int.from_bytes(t[first:first + 2], "big")):
                out.add(int.from_bytes(t[first + 2 + 6 * i:][:4], "big"))
    return out


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    whole = {n: f for n, f in (pinned | tests).items() if usable(n, f)}
    base = next(f for n, f in tests.items() if usable(n, f) and {b"fvar", b"glyf"} <= set(tables(f)) and len(f) < 9000)
    made = {f"made {i}": made_font(f"made {i}", base) for i in range(1500)} | {f"old Arabic {i}": old_arabic(f"old Arabic {i}", base) for i in range(100)}
    with ProcessPoolExecutor(8) as jobs:
        rows = list(jobs.map(compare, whole | made, (whole | made).values(), [2000 if n in pinned else 400 for n in whole] + [200] * len(made)))
        small = {n: f for n, f in (whole | made).items() if len(f) < 60_000 and (n not in made or int(n.split()[-1]) < 300)}
        errors = sum(jobs.map(damaged, small, small.values(), [60] * len(small), chunksize=9))
    here, room, one = "wp26_shape.", "hb_buffer.ensure=ensure_model", "metrics_cmap.cmap_glyph=glyph_model"
    wide, box = "outlines_glyf.varied_advance=advance_model", "extents.glyph_box=box_model"
    for harness, models in {
            "features": (), "hangul": (room, one), "kern": (room,), "marks": (room, one, wide, box), "box": ("outlines_glyf.load_glyph=load_model", "outlines_cff.cff_outline=drawn_model"), "text": (room,),
            "run": (room, one, wide, "normalize.normalize=normal_model", "default_hangul_hebrew.prepare_hangul=hangul_model", "lookups.apply_lookup=lookup_model", "fallback.kern_run=kern_model",
                    "gpos_engine.finish_offsets=offsets_model", "fallback_marks.place_marks=place_model", "indic2_shaper.indic_first_order=first_model", "use_shaper.note_universal_kinds=kinds_model",
                    "use_shaper.universal_syllables=cut_model", "use_shaper.order_universal=order_model", "southeast_asia.order_khmer=khmer_model",
                    "southeast_asia.order_myanmar=order_model", "southeast_asia.prepare_thai=thai_model"), "fast": (room, one, wide), "joining": (room,), "stretch": (room, wide), "own": (room, one),
            "syllables": (room,), "indic": (room, "lookups.would_replace=asked_model"), "ask": (room,), "universal": (room,),
            "southeast": (room, one)}.items():
        program.prove(f"{harness}_harness", domains="interval", models=tuple(m.replace("=", f"={here}") for m in models))
    places, runs, glyphs, apart = sum(rows)
    print(f"AT-SHP-18 to 21 PASS: {runs:,} runs with {glyphs:,} glyphs are shaped as by HarfBuzz, with {len(rows)} fonts, {len(made)} of them made, at {places} positions; "
          f"{apart} places are a few units beside its. {errors:,} damaged fonts")

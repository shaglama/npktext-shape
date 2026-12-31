#!/usr/bin/env python3
"""WP-17 and WP-18: what the tables for layout have in common (AT-SHP-12). For every font, and for variable ones at several positions, these are HarfBuzz's: the kind of
every glyph, the sets of marks it is in and its carets; which glyphs each lookup can begin with, what it skips and how many subtables it has; the features, those that
hold at the position with their lookups; and for every script and language of the font, and for others, which of them is chosen and which features it has."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import re
import struct

from assets import asset
from suite import Program
from reference import Reference, fonts, tag, with_table
from wp11_variations import positions, tables
import numpy as np

program = Program(Path(__file__).with_name("wp24_lookups.npk"))
# Fonts of HarfBuzz's tests with errors in `GSUB`, for which it doesn't use the whole table, and two that aren't fonts for text: they have no `head`
DAMAGED = "36f8e7f3b4f54efaa6bfd8225893022dc0041915.ttf", "ecc344a5fa31c4d69350231bb3b96cc693646089.ttf", "HarfBust.ttf"
NO_FONTS = "7fb6608532fe39dd993eb3fc74e84256bd2d547e.ttf", "e4c033dd26392a35b91c82f6cde82f3ea4323a1f.ttf"


def usable(name: str, data: bytes) -> bool:
    return data[:4] != b"ttcf" and Path(name).name not in DAMAGED + NO_FONTS


def scripts(data: bytes, table: bytes) -> list[tuple[int, list[int]]]:
    """The tags of the scripts of `GSUB` or `GPOS`, each with those of its languages"""
    if table not in tables(data):
        return []
    at, size = tables(data)[table]
    t = data[at:at + size]
    number = lambda p: int.from_bytes(t[p:p + 2], "big")
    out, first = [], number(4)
    for i in range(number(first)):
        name, offset = struct.unpack_from(">IH", t, first + 2 + 6 * i)
        out.append((name, [struct.unpack_from(">I", t, first + offset + 4 + 6 * k)[0] for k in range(number(first + offset + 2))]))
    return out


def questions(name: str, data: bytes) -> np.ndarray:
    chance, out = random.Random(name), []
    for k, table in enumerate((b"GSUB", b"GPOS")):
        have = scripts(data, table)
        for script, languages in have:
            others = [tag("xxxx"), 0, *(s for s, _ in have)]
            out += [(k, *chance.sample((script, chance.choice(others), chance.choice(others)), 3), l) for l in (*languages, 0, tag("ZZZ "), tag("dflt"))]
        out += [(k, tag("zzzz"), 0, 0, chance.choice((0, tag("DEU ")))), (k, tag("dev3"), tag("dev2"), tag("deva"), tag("HIN "))]
    return np.array(out, np.uint32).ravel()


def carets(words: np.ndarray, glyphs: int) -> tuple[np.ndarray, list[int]]:
    """Which of the numbers are carets, and the kinds of the glyphs"""
    out, kinds, at = np.zeros(len(words), bool), [], 0
    for _ in range(glyphs):
        n = min(int(words[at + 2]), 64)
        kinds.append(int(words[at]))
        out[at + 3:at + 3 + n] = True
        at += 3 + n
    return out, kinds


def compare(name: str, data: bytes) -> np.ndarray:
    places = positions(data, 6, 18) if b"fvar" in tables(data) else [[]]
    ask = questions(name, data)
    cases = [(len(data), 0, len(p), data + b"".join(struct.pack("<Ii", *c) for c in p) + ask.tobytes()) for p in places]
    total = np.zeros(6, int)
    for place, (glyphs, *_, out) in zip(places, program.batch("tables", cases)):
        assert glyphs >= 0, name
        mine, theirs = np.frombuffer(out, np.uint32), Reference(data, 0, place).layout(ask)
        assert len(mine) == len(theirs), (name, len(mine), len(theirs))
        where, kinds = carets(theirs, glyphs)
        wrong = np.flatnonzero((mine != theirs) & ~where)
        apart = np.abs(mine[where].astype(np.int32) - theirs[where].astype(np.int32))
        assert not len(wrong) and apart.max(initial=0) <= 1, (name, place, len(where), wrong[:9], mine[wrong[:9]], theirs[wrong[:9]], apart[apart > 1][:5])
        total += 1, glyphs, np.count_nonzero(kinds), np.count_nonzero(where), np.count_nonzero(apart), len(ask) // 5
    return total


# --- Made tables: what fonts hardly have ------------------------------------

def joined(head: bytes, parts: list[tuple[int, int, bytes | None]]) -> bytes:
    """A structure with others behind it: for each the place and the size of its offset"""
    out = bytearray(head)
    for at, size, data in parts:
        if data is not None:
            out[at:at + size] = len(out).to_bytes(size, "big")
            out += data
    return bytes(out)


def pointers(head: bytes, size: int, parts: list[bytes | None]) -> bytes:
    """One that ends with as many offsets"""
    return joined(head + bytes(size * len(parts)), [(len(head) + size * i, size, p) for i, p in enumerate(parts)])


def ranges(numbers: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for n in numbers:
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def made_coverage(chance: random.Random, glyphs: list[int]) -> bytes:
    if chance.random() < 0.5:
        return struct.pack(f">2H{len(glyphs)}H", 1, len(glyphs), *glyphs)
    out, before = b"", 0
    for a, b in ranges(glyphs):
        out += struct.pack(">3H", a, b, before)
        before += b - a + 1
    return struct.pack(">2H", 2, len(out) // 6) + out


def made_classes(chance: random.Random, glyphs: int, classes: int) -> bytes:
    if chance.random() < 0.5:
        first = chance.randrange(glyphs)
        some = [chance.randrange(classes) for _ in range(chance.randrange(1, glyphs - first + 1))]
        return struct.pack(f">3H{len(some)}H", 1, first, len(some), *some)
    spans = ranges(sorted(chance.sample(range(glyphs), chance.randrange(1, glyphs))))
    return struct.pack(">2H", 2, len(spans)) + b"".join(struct.pack(">3H", a, b, chance.randrange(classes)) for a, b in spans)


def made_store(chance: random.Random, axes: int, rows: int) -> bytes:
    ends = [0, 16384, 16384], [0, 8192, 16384], [-16384, -16384, 0], [0, 0, 0]
    regions = b"".join(struct.pack(">3h", *chance.choice(ends)) for _ in range(3 * axes))
    data = struct.pack(">6H", rows, 2, 3, 0, 1, 2) + b"".join(struct.pack(">2hb", chance.randint(-500, 500), chance.randint(-500, 500), chance.randint(-99, 99)) for _ in range(rows))
    return joined(struct.pack(">HIHI", 1, 0, 1, 0), [(2, 4, struct.pack(">2H", axes, 3) + regions), (8, 4, data)])


def made_gdef(chance: random.Random, glyphs: int, axes: int) -> bytes:
    def caret() -> bytes:
        kind = chance.randrange(3)
        if kind == 1:
            return struct.pack(">2H", 2, chance.randrange(40))
        return struct.pack(">Hh", 1, chance.randint(-900, 900)) if kind == 0 else joined(struct.pack(">HhH", 3, chance.randint(-900, 900), 0), [
            (4, 2, struct.pack(">3H", 0, chance.randrange(9), 0x8000))])
    have = sorted(chance.sample(range(glyphs), min(glyphs, 40)))
    carets = joined(struct.pack(">2H", 0, len(have)) + bytes(2 * len(have)), [
        (0, 2, made_coverage(chance, have)), *((4 + 2 * i, 2, pointers(struct.pack(">H", n), 2, [caret() for _ in range(n)])) for i, n in enumerate(chance.randrange(5) for _ in have))])
    sets = [made_coverage(chance, sorted(chance.sample(range(glyphs), chance.randrange(1, min(glyphs, 60))))) for _ in range(chance.randrange(1, 9))]
    return joined(struct.pack(">7HI", 1, 3, 0, 0, 0, 0, 0, 0), [
        (4, 2, made_classes(chance, glyphs, 5)), (8, 2, carets), (10, 2, made_classes(chance, glyphs, 9)),
        (12, 2, pointers(struct.pack(">2H", 1, len(sets)), 4, sets)), (14, 4, made_store(chance, axes, 9))])


def made_condition(chance: random.Random, axes: int, deep: int) -> bytes:
    kind = chance.choice((1, 1, 1, 2, 3, 4, 5) if deep else (1, 2))
    if kind == 1:
        return struct.pack(">2H2h", 1, chance.randrange(axes), chance.choice((-16384, -9000, 0, 5000)), chance.choice((0, 3000, 9000, 16384)))
    if kind == 2:
        return struct.pack(">HhHH", 2, chance.randint(-300, 300), 0, chance.randrange(9))
    parts = [made_condition(chance, axes, deep - 1) for _ in range(1 if kind == 5 else chance.randrange(4))]
    return pointers(struct.pack(">H", 5) if kind == 5 else struct.pack(">HB", kind, len(parts)), 3, parts)


def made_layout(chance: random.Random, glyphs: int, axes: int, own: list[bytes] = (), known: tuple[bytes, ...] = (b"liga", b"kern", b"ss01", b"calt", b"aalt", b"locl"),
                scripts: tuple[bytes, ...] = (b"DFLT", b"dflt", b"latn", b"deva", b"dev2", b"arab")) -> bytes:
    """A `GSUB` or `GPOS` with scripts, features and lookups at random, or these lookups of the caller's, and features that depend on the position"""
    features, lookups = chance.randrange(1, 12), len(own) or chance.randrange(1, 9)
    tags = sorted(chance.choices(known, k=features))
    some = lambda most: (lambda n: struct.pack(f">H{n}H", n, *(chance.randrange(most) for _ in range(n))))(chance.randrange(6))
    language = lambda: struct.pack(">2H", 0, chance.choice((65535, chance.randrange(features)))) + some(features)
    feature = lambda: bytes(2) + some(lookups)

    def script() -> bytes:
        names = sorted(chance.sample((b"DEU ", b"HIN ", b"ROM ", b"TRK ", b"dflt"), chance.randrange(4)))
        return joined(struct.pack(">2H", 0, len(names)) + b"".join(n + bytes(2) for n in names), [
            (0, 2, language() if chance.random() < 0.8 else None), *((8 + 6 * i, 2, language()) for i in range(len(names)))])

    def lookup() -> bytes:
        def single() -> bytes:
            return joined(struct.pack(">3H", 1, 0, chance.randrange(65536)), [(2, 2, made_coverage(chance, sorted(chance.sample(range(glyphs), chance.randrange(1, min(60, glyphs))))))])
        far, flag, parts = chance.random() < 0.4, chance.choice((0, 2, 8, 16, 0x300, 14)), chance.randrange(1, 4)
        return joined(struct.pack(">3H", 7 if far else 1, flag, parts) + bytes(2 * parts) + (struct.pack(">H", chance.randrange(9)) if flag & 16 else b""), [
            (6 + 2 * i, 2, joined(struct.pack(">2HI", 1, 1, 0), [(4, 4, single())]) if far else single()) for i in range(parts)])
    names = sorted(chance.sample(scripts, chance.randrange(1, len(scripts))))
    count = chance.randrange(1, 6)
    conditions = [pointers(struct.pack(">H", n), 4, [made_condition(chance, axes, 3) for _ in range(n)]) for n in (chance.randrange(1, 4) for _ in range(count))]
    changed = [sorted(chance.sample(range(features), chance.randrange(1, features + 1))) for _ in range(count)]
    others = [joined(struct.pack(">3H", 1, 0, len(c)) + b"".join(struct.pack(">HI", f, 0) for f in c), [(8 + 6 * i, 4, feature()) for i in range(len(c))]) for c in changed]
    varying = joined(struct.pack(">2HI", 1, 0, count) + bytes(8 * count), [p for i in range(count) for p in ((8 + 8 * i, 4, conditions[i]), (12 + 8 * i, 4, others[i]))])
    if own and chance.random() < 0.5:         # Newer ones say it for single lookups too. Their places count from the start of the table, which is why they are written last
        single = sorted(chance.sample(range(features), chance.randrange(1, features + 1)))
        lists = [joined(struct.pack(">3HI", 1, 0, chance.randrange(2), n) + bytes(8 * n), [p for i in range(n) for p in ((10 + 8 * i, 4, made_condition(chance, axes, 3)), (14 + 8 * i, 4, some(lookups)))])
                 for n in (chance.randrange(4) for _ in single)]
        varying = joined(struct.pack(">2HI", 1, 1, count) + bytes(8 * count) + struct.pack(">I", len(single)) + b"".join(struct.pack(">HI", f, 0) for f in single), [
            *(p for i in range(count) for p in ((8 + 8 * i, 4, conditions[i]), (12 + 8 * i, 4, others[i]))), *((14 + 8 * count + 6 * i, 4, l) for i, l in enumerate(lists))])
    return joined(struct.pack(">5HI", 1, 1, 0, 0, 0, 0), [
        (4, 2, joined(struct.pack(">H", len(names)) + b"".join(n + bytes(2) for n in names), [(6 + 6 * i, 2, script()) for i in range(len(names))])),
        (6, 2, joined(struct.pack(">H", features) + b"".join(t + bytes(2) for t in tags), [(6 + 6 * i, 2, feature()) for i in range(features)])),
        (8, 2, pointers(struct.pack(">H", lookups), 2, list(own) or [lookup() for _ in range(lookups)])), (10, 4, varying)])


def made_font(name: str, data: bytes, seed: int) -> bytes:
    chance, have = random.Random(f"{name} {seed}"), tables(data)
    glyphs = int.from_bytes(data[have[b"maxp"][0] + 4:][:2], "big")
    axes = int.from_bytes(data[have[b"fvar"][0] + 8:][:2], "big")
    return with_table(with_table(data, b"GDEF", made_gdef(chance, glyphs, axes)), b"GSUB", made_layout(chance, glyphs, axes))


def mistrusted(data: bytes) -> dict[str, bytes]:
    """Fonts with tables as long as those of a few in wide use, whose `GDEF` HarfBuzz doesn't use, and with others a byte longer"""
    source = re.search(r"GDEF::is_blocklisted.*?return true", (asset("harfbuzz") / "hb-ot-layout.cc").read_text(), re.S)[0]
    out = {}
    for sizes in re.findall(r"case HB_CODEPOINT_ENCODE3 \((\d+), (\d+), (\d+)\)", source):
        for more in 0, 1:
            font = with_table(data, b"GDEF", joined(struct.pack(">6H", 1, 0, 0, 0, 0, 0), [(4, 2, struct.pack(">5H", 2, 1, 0, 99, 3))]).ljust(int(sizes[0]), b"\0"))
            for tag, size in zip((b"GSUB", b"GPOS"), (int(sizes[1]), int(sizes[2]) + more)):
                font = with_table(font, tag, struct.pack(">5H", 1, 0, 0, 0, 0).ljust(size, b"\0"))
            out[f"sizes {sizes} + {more}"] = font
    assert len(out) == 80
    return out


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    whole = {n: f for n, f in (pinned | tests).items() if usable(n, f)}
    small = {n: f for n, f in tests.items() if usable(n, f) and {b"fvar", b"glyf"} <= set(tables(f)) and len(f) < 40_000}
    made = {f"made {i}, {n}": made_font(n, f, i) for i in range(12) for n, f in small.items()}
    whole |= made | mistrusted(next(iter(small.values())))
    with ProcessPoolExecutor(8) as jobs:
        places, glyphs, classed, found, apart, asked = sum(jobs.map(compare, whole, whole.values()))
    assert len(made) > 200 and found > 9000 and apart <= 20, (len(made), found, apart)
    program.prove("tables_harness", domains="interval")
    program.prove("lists_harness", domains="interval", models=("outlines_glyf.load_glyph=wp24_lookups.load_model",))
    print(f"AT-SHP-12 PASS: {len(whole)} fonts, {len(made)} of them with made tables, at {places} positions: {glyphs:,} glyphs, {classed:,} of them of a kind, {found:,} carets, {apart} of them a unit beside "
          f"HarfBuzz's, and {asked:,} questions about scripts")

#!/usr/bin/env python3
"""WP-25: characters become those that the font has (AT-SHP-17). For all lines of Unicode's NormalizationTest.txt, all Hangul syllables and random texts of letters, marks,
variation selectors, joiners and spaces, this library and HarfBuzz leave the same characters with the same glyphs, clusters, flags and properties: by the rules of
every shaper, with fonts that have all characters, none that are made of others, no marks, some, or variation sequences, and with real ones."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import struct
import unicodedata

from assets import asset
from suite import Program
from reference import Reference, fonts, with_table
from wp18_tables import joined, pointers, usable
import numpy as np

SHAPERS = 0, 1, 2, 4, 5, 6, 7, 8, 9             # the numbers of normalize.npk. Arabic marks have an order of their own, which WP-27 brings
program = Program(Path(__file__).with_suffix(".npk"))

POOLS = [
    [*map(ord, "aeiounAEOcCsz")] + [*range(0xC0, 0x180)] + [*range(0x1E00, 0x1EFF)] + [*range(0x300, 0x345)] * 3,
    [*range(0x370, 0x3FF)] + [*range(0x1F00, 0x1FFF)] + [0x301, 0x300, 0x308, 0x313, 0x314, 0x342, 0x345] * 20,
    [*range(0x5D0, 0x5EB)] * 3 + [*range(0x591, 0x5C8)] * 2 + [0x5F2, 0xFB2A, 0xFB2B, 0xFB49, 0x323, 0x316],
    [*range(0x900, 0x980)] * 2 + [*range(0x980, 0xA00)] * 2 + [*range(0xB80, 0xC00)] + [*range(0xD00, 0xE00)] + [0x9AF, 0x9BC, 0x93C, 0x9C7, 0x9BE] * 9,
    [*range(0x1780, 0x17E0)] + [0x17BE, 0x17BF, 0x17C0, 0x17C4, 0x17C5] * 4,
    [*range(0x1100, 0x1113)] + [*range(0x1161, 0x1176)] + [*range(0x11A7, 0x11C3)] + [*range(0xAC00, 0xD7A4, 97)],
    [*range(0x1000, 0x10A0)] + [*range(0x1A00, 0x1AB0)] + [*range(0x1B00, 0x1B7F)] + [*range(0xF00, 0xFD0)],
    [0x4E08, 0x9089, 0x9089, 0x2648, 0x1820, 0x1887, 0x41, 0xFE00, 0xFE0F, 0xFE0E, 0xE0100, 0xE0101, 0x180B, 0x180C, 0x300],
    [0x20, 0xA0, 0x2011, 0x2010, 0x1680, *range(0x2000, 0x2010), 0x202F, 0x205F, 0x3000, 0x34F, 0x200C, 0x200D, 0xAD, 0x115F, 0x61, 0x301, 0x327, 0x323],
    [0x64B, 0x64C, 0x651, 0x650, 0x670, 0x654, 0x655, 0x627, 0x648, 0x64A, 0xE31, 0xE38, 0xE3A, 0xE48, 0xEB8, 0xEC8, 0x1D165, 0x1D158, 0x1D16D, 0x1D15E, 0x110A5, 0x1133E, 0x11347]]


def some_text(chance: random.Random, have: list[int]) -> list[int]:
    pools = [chance.choice(POOLS)] * 5 + [chance.choice(POOLS), have or [0x61]]
    n = chance.choice((1, 2, 3, 4, 6, 10, 20, 60)) if chance.random() < 0.97 else 200
    out = [chance.choice(chance.choice(pools)) for _ in range(n)]
    if chance.random() < 0.1:
        marks = [c for c in out if unicodedata.category(chr(c))[0] == "M"] or [0x301]
        out += [chance.choice(marks) for _ in range(chance.randrange(20, 50))]
    return out


def made_text(chance: random.Random, characters: list[int], shaper: int | None = None) -> list[int]:
    clusters = sorted(chance.randrange(3 * len(characters)) for _ in characters)
    return [len(characters), chance.choice(SHAPERS) if shaper is None else shaper, chance.randrange(2), chance.choice((0, 0, 0, 1, 2, 3)), chance.choice((0, 4)),
            *(v for pair in zip(characters, clusters) for v in pair)]


def made_font(base: bytes, characters: list[int], sequences: dict[int, tuple[list[int], list[int]]]) -> bytes:
    """A font with these characters. `sequences`: for selectors the characters that keep their glyph, and those that get another"""
    groups: list[list[int]] = []
    for c in characters:
        if groups and groups[-1][1] == c - 1 and (c - groups[-1][0]) < 60_000:
            groups[-1][1] = c
        else:
            groups.append([c, c])
    chosen = [(3, 10, struct.pack(">2H3I", 12, 0, 16 + 12 * len(groups), 0, len(groups)) + b"".join(struct.pack(">3I", a, b, 1 + a % 5000) for a, b in groups))]
    if sequences:
        parts, head = [], b""
        for i, (selector, (plain, other)) in enumerate(sorted(sequences.items())):
            head += selector.to_bytes(3, "big") + bytes(8)
            parts += [(13 + 11 * i, 4, struct.pack(">I", len(plain)) + b"".join(c.to_bytes(3, "big") + b"\0" for c in plain)),
                      (17 + 11 * i, 4, struct.pack(">I", len(other)) + b"".join(c.to_bytes(3, "big") + struct.pack(">H", 65000 + k) for k, c in enumerate(other)))]
        body = joined(struct.pack(">HII", 14, 0, len(sequences)) + head, parts)
        chosen.insert(0, (0, 5, body[:2] + struct.pack(">I", len(body)) + body[6:]))
    cmap = joined(struct.pack(">2H", 0, len(chosen)) + b"".join(struct.pack(">2HI", p, e, 0) for p, e, _ in chosen), [(8 + 8 * i, 4, t) for i, (_, _, t) in enumerate(chosen)])
    return with_table(with_table(base, b"cmap", cmap), b"maxp", struct.pack(">IH", 0x00005000, 65535))


def compare(name: str, data: bytes, texts: list[list[int]] | None, count: int) -> tuple[int, int]:
    chance, reference = random.Random(name), Reference(data)
    if texts is None:
        have = np.flatnonzero(reference.characters()[:0x20000]).tolist()
        texts = [made_text(chance, some_text(chance, have)) for _ in range(count)]
    words = np.array([v for t in texts for v in t], np.uint32)
    [(glyphs, *_, out)] = program.batch("texts", [(len(data), data + words.tobytes())])
    mine, theirs = np.frombuffer(out, np.uint32), reference.normalized(words)
    assert glyphs >= 0, name
    changed = 0
    if len(mine) == len(theirs) and (mine == theirs).all():
        at = 0
        for t in texts:
            n = int(mine[at + 1])
            changed += n != t[0] or mine[at + 2:at + 2 + 5 * n:5].tolist() != t[5::2]
            at += 2 + 5 * n
        return len(texts), changed
    a = b = 0
    for t in texts:
        x, y = (w[at:at + 2 + 5 * int(w[at + 1])] for w, at in ((mine, a), (theirs, b)))
        show = lambda w: [[hex(v) for v in row] for row in w[2:].reshape(-1, 5).tolist()]
        assert x.tolist() == y.tolist(), f"{name} {t[:5]} {[hex(c) for c in t[5::2]]}\nhere     {x[0]} {show(x)}\nHarfBuzz {y[0]} {show(y)}"
        a, b = a + len(x), b + len(y)
    raise AssertionError(name)


if __name__ == "__main__":
    program.no_floats()
    program.prove("normalize_harness", domains="interval", models=(
        "hb_buffer.ensure=wp25_normalize.ensure_model", "metrics_cmap.cmap_glyph=wp25_normalize.glyph_model", "metrics_cmap.selected_glyph=wp25_normalize.selected_model"))
    _, tests, _ = fonts()
    whole = {n: f for n, f in tests.items() if usable(n, f)}
    base = next(f for f in whole.values() if len(f) < 3000)
    everything = [c for c in range(1, 0x110000) if not 0xD800 <= c < 0xE000]
    chance = random.Random(25)
    pool = sorted({c for p in POOLS for c in p})
    marks = {c for c in everything if unicodedata.category(chr(c))[0] == "M"}
    made = {"all characters": made_font(base, everything, {}),
            "none made of others": made_font(base, [c for c in everything if not unicodedata.decomposition(chr(c)) and not 0xAC00 <= c < 0xD7A4], {}),
            "no marks": made_font(base, [c for c in everything if c not in marks], {}),
            "variation sequences": made_font(base, everything, {s: (sorted(chance.sample(pool, 200)), sorted(chance.sample(pool, 200) + [0x9089])) for s in (0xFE00, 0xFE0F, 0xE0100, 0x180B)})}
    made |= {f"some characters {i}": made_font(base, sorted(chance.sample(pool, len(pool) * (i + 1) // 14)), {0xFE00: ([0x61], [0x62])} if i % 3 == 0 else {}) for i in range(12)}
    columns = []
    for line in (asset("ucd") / "NormalizationTest.txt").read_text().splitlines():
        if line and line[0] not in "#@":
            columns += [[int(c, 16) for c in column.split()] for column in line.split(";")[:5]]
    lines = [made_text(chance, t, 0) for t in columns] + [made_text(chance, [c], s) for c in range(0xAC00, 0xD7A4) for s in (0, 1)]
    jobs_ = [(n, f, lines, 0) for n, f in list(made.items())[:4]] + [(n + " ", f, None, 20_000) for n, f in made.items()] + [(n, f, None, 1000) for n, f in whole.items()]
    with ProcessPoolExecutor(8) as jobs:
        rows = list(jobs.map(compare, *zip(*jobs_)))
    done, changed = map(sum, zip(*rows))
    print(f"AT-SHP-17 PASS: {done:,} texts, {changed:,} of them changed, are normalized as in HarfBuzz for {len(made)} made fonts and {len(whole)} others")

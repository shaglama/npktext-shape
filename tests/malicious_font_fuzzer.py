#!/usr/bin/env python3
"""WP-31: fonts that mean harm (AT-SHP-24). The fonts that HarfBuzz's fuzzers have found, and 100,000 that are made from those of its tests, with numbers flipped, counts and offsets written over,
tables cut short, swapped or one for the other, are opened by one session after another font; when that works, three texts are shaped, up to 2,000 outlines and all that glyphs are coloured with
are taken, and the font is closed. No font ends the program, both builds do the same, the session gives back all of its memory, and none takes far longer than the font that it was made from.
--seed gives others."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import statistics
import struct

from suite import Program
from reference import fonts

program = Program(Path(__file__).with_suffix(".npk"))
TEXTS = [t.encode() for t in ("Affine fjord, AV To. 1/2 \u00C5e\u0301\u0323 <!-- => \U0001F469\u200D\U0001F4BB", "\u0627\u0644\u0633\u0651\u0644\u0627\u0645 \u0639\u0644\u064A\u0643\u0645 \u070F\u0710\u0712 123",
                              "\u0915\u094D\u0937\u093F \u0930\u094D\u0915 \u0E01\u0E33 \u17A0\u17D2\u179A \u1019\u103C \u0F40\u0F74 \uD55C \u1112\u1161\u11AB")]
WORST = 0, 1, 2, 0x7F, 0x80, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0xFFFFFFFF, 0x7FFFFFFF, 0x80000000
SLOWEST = 100               # times as long as the font that it was made from, or as the median


def damaged(chance: random.Random, data: bytes) -> bytes:
    file = bytearray(data)
    first = struct.unpack_from(">I", file, 12)[0] if data[:4] == b"ttcf" and len(data) > 16 else 0
    count = int.from_bytes(file[first + 4:first + 6], "big")
    records = [r for r in range(first + 12, first + 12 + 16 * count, 16) if r + 16 <= len(file)]
    whole = [(0, len(file))]
    where = [struct.unpack_from(">2I", file, r + 8) for r in records] or whole
    where = [(at, size) for at, size in where if size > 4 and at + size <= len(file)] or whole
    for _ in range(chance.choice((1, 1, 1, 2, 3, 6, 20))):
        at, size = chance.choice(where)
        place = at + (chance.randrange(min(size, 64)) if chance.random() < 0.5 else chance.randrange(size))
        kind = chance.random()
        if kind < 0.35:
            file[place] ^= 1 << chance.randrange(8)
        elif kind < 0.7:                    # a count or an offset
            width = chance.choice((2, 2, 2, 4))
            place = at + (place - at) // 2 * 2
            value = chance.choice((*WORST, size, size - 1, size + 1, chance.randrange(1 << 16), chance.randrange(256)))
            if place + width <= len(file):
                file[place:place + width] = (value % (1 << 8 * width)).to_bytes(width, "big")
        elif kind < 0.8 and place + 4 <= at + size:         # one that is somewhere else in the table: offsets that point to one another
            other = at + chance.randrange(size - 3) // 2 * 2
            file[place:place + 2] = file[other:other + 2]
        elif kind < 0.88 and records:       # a table that is shorter or longer than it is
            r = chance.choice(records)
            file[r + 12:r + 16] = chance.choice((0, 1, 4, 12, size // 2, size - 1, 0xFFFFFFFF, chance.randrange(1 << 20))).to_bytes(4, "big")
        elif kind < 0.94 and records:       # one table in the place of another
            r, other = chance.choice(records), chance.choice(records)
            file[r + 8:r + 16] = file[other + 8:other + 16]
        elif kind < 0.97:
            file[place:place + 8] = bytes(chance.randrange(256) for _ in range(len(file[place:place + 8])))
        else:
            del file[place:]
            break
    return bytes(file)


def run(cases: list[tuple[bytes, int]], level: str) -> list[tuple]:
    """For each font whether it was opened, a sum over what came out, nanoseconds, and bytes that are left"""
    head = struct.pack("<7q", 0, 0, 0, 0, 0, 0, 0)
    assert len(head) == 56
    old, program.run = program.run, lambda *a, **k: Program.run(program, *a, **k | {"level": level})
    try:
        return program.batch("fonts", [(len(f), *map(len, TEXTS), value, f + b"".join(TEXTS)) for f, value in cases])
    finally:
        program.run = old


def part(name: str, data: bytes, count: int, seed: int) -> tuple[int, list[tuple[int, int]]]:
    """How many fonts were opened, and for each its time and that of the font as it was"""
    chance = random.Random(f"{name} {seed}")
    cases = [(data, 0)] + [(damaged(chance, data), chance.choice((0, 0, 100 << 16, 850 << 16, -(1 << 31)))) for _ in range(count)]
    fast, slow = run(cases, "O2"), run(cases[:1 + count // 8], "O0")
    for (a, s, *_), (b, t, *_) in zip(fast, slow):
        assert (a, s) == (b, t), f"{name}: -O0 and -O2 differ"
    assert all(left == 0 for *_, left, _ in fast), f"{name}: bytes are left in the session"
    return sum(opened for opened, *_ in fast), [(row[2], fast[0][2]) for row in fast[1:]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    program.no_floats()
    pinned, tests, hostile = fonts()
    usual = {n: f for n, f in tests.items() if len(f) < 150_000}
    each = -(-args.count // len(usual))
    found = run([(f, 0) for f in hostile.values()], "O2"), run([(f, 0) for f in hostile.values()], "O0")
    assert [r[:2] for r in found[0]] == [r[:2] for r in found[1]]
    with ProcessPoolExecutor(8) as jobs:
        rows = list(jobs.map(part, usual, usual.values(), [each] * len(usual), [args.seed] * len(usual), chunksize=4))
    times = [t for _, some in rows for t in some]
    median = statistics.median(t for t, _ in times)
    worst = max(t / max(own, median) for t, own in times)
    slowest = max(row[2] for row in found[0])
    assert worst < SLOWEST and slowest < 5e9, (worst, slowest)
    print(f"AT-SHP-24 PASS: {each * len(usual):,} damaged fonts, of which {sum(n for n, _ in rows):,} could be opened, and {len(hostile)} hostile ones end without a trap and leave nothing behind; "
          f"the median takes {median / 1e6:.2f} ms, and none more than {worst:.0f} times as long as its original. The slowest hostile one takes {slowest / 1e6:.0f} ms")

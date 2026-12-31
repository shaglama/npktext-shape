#!/usr/bin/env python3
"""WP-26: the fast path for plain text (AT-SHP-25). A million lines of printable ASCII give the same with and without it, in a text font, in a font for programs with
ligatures, and in one that has nothing but characters and widths, where all take it; when that one gets a ligature of f and i, exactly the lines with an f don't. On
the path shaping takes at most half of the time, and off it at most four times that of HarfBuzz, also for other weights of variable fonts."""

import argparse
from pathlib import Path
import random
from resource import RUSAGE_CHILDREN, getrusage
import statistics
import struct
import time

from suite import Program
from reference import Reference, fonts, library, pointer, tag, with_table
from wp18_tables import joined, pointers, usable
from wp25_normalize import made_font
import numpy as np

NO_FAST_PATH = 8
WORDS = ("the quick brown fox jumps over a lazy dog while Office workers affirm that WAVE functions flow through Tokyo and Avenue; typography, kerning (AV, To, Ty), "
         "ligatures like ffi and fl, numbers 1234567890 and punctuation! are common in every paragraph of text. Zwei Wörter über Größe, déjà vu, señor, naïve façade, "
         "smörgåsbord, crème brûlée").split()
program = Program(Path(__file__).with_name("wp26_shape.npk"))


def runs(texts: list[bytes], flags: int = 0) -> np.ndarray:
    out: list[int] = []
    for t in texts:
        out += [len(t), 0, len(t), 0, tag("Latn"), 0, 0, flags, 0, 0, *np.frombuffer(t + bytes(-len(t) % 4), np.uint32).tolist()]
    return np.array(out, np.uint32)


def shaped(data: bytes, texts: np.ndarray, times: int = 1) -> np.ndarray:
    [(glyphs, *_, out)] = program.batch("runs", [(len(data), 0, 0, 0, times, 1, data + texts.tobytes())])
    assert glyphs >= 0
    return np.frombuffer(out, np.uint32)


def compare(data: bytes, texts: list[bytes]) -> list[bool]:
    """Which of the lines took the path. Without it no line does, and all else is the same."""
    fast, slow = shaped(data, runs(texts)), shaped(data, runs(texts, NO_FAST_PATH))
    assert len(fast) == len(slow)
    taken, at = [], 0
    heads = np.zeros(len(fast), bool)
    for _ in texts:
        taken.append(bool(fast[at] & 2))
        heads[at] = True
        at += 2 + 6 * int(fast[at + 1])
    assert not (slow[heads] & 2).any() and ((fast & ~(heads * np.uint32(2))) == slow).all()
    return taken


def lines(chance: random.Random, count: int) -> list[bytes]:
    return [bytes(chance.choices(range(0x20, 0x7F), k=chance.randrange(1, 12))) for _ in range(count)]


def seconds(data: bytes, texts: np.ndarray, times: int, place: list[tuple[int, int]] = ()) -> float:
    """Of the processor, for this many rounds: what one round takes with all that comes before it is taken off"""
    def one(n: int) -> float:
        before = getrusage(RUSAGE_CHILDREN).ru_utime
        program.batch("runs", [(len(data), 0, len(place), 0, n, 1, data + b"".join(struct.pack("<Ii", *c) for c in place) + texts.tobytes())])
        return getrusage(RUSAGE_CHILDREN).ru_utime - before
    return one(times + 1) - one(1)


def harfbuzz_seconds(font: Reference, texts: np.ndarray, times: int) -> float:
    room = np.zeros(1 << 18, np.uint32)
    before = time.process_time()
    library.hbx_shape_often(font.font, pointer(texts), len(texts), pointer(room), len(room), times)
    return time.process_time() - before


def ligature_font(plain: bytes) -> bytes:
    """With a glyph for f and i together"""
    glyphs = Reference(plain).characters()
    f, i = int(glyphs[ord("f")]), int(glyphs[ord("i")])
    liga = joined(struct.pack(">4H", 1, 0, 1, 0), [(2, 2, struct.pack(">3H", 1, 1, f)), (6, 2, pointers(struct.pack(">H", 1), 2, [struct.pack(">3H", 7, 2, i)]))])
    return with_table(plain, b"GSUB", joined(struct.pack(">5H", 1, 0, 0, 0, 0), [
        (4, 2, joined(struct.pack(">H4sH", 1, b"DFLT", 0), [(6, 2, joined(struct.pack(">2H", 0, 0), [(0, 2, struct.pack(">4H", 0, 65535, 1, 0))]))])),
        (6, 2, joined(struct.pack(">H4sH", 1, b"liga", 0), [(6, 2, struct.pack(">3H", 0, 1, 0))])),
        (8, 2, pointers(struct.pack(">H", 1), 2, [pointers(struct.pack(">3H", 4, 0, 1), 2, [liga])]))]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=1_000_000)
    args = parser.parse_args()
    pinned, tests, _ = fonts()
    base = next(f for n, f in tests.items() if usable(n, f) and len(f) < 3000)
    plain = made_font(with_table(base, b"zzzz", b"", (b"GSUB", b"GPOS", b"GDEF", b"kern", b"morx", b"kerx")), list(range(0x20, 0x250)), {})
    chance = random.Random(26)
    said, some = [], lines(chance, args.count)
    for name, data in ("Noto Sans", pinned["notosans"]), ("JetBrains Mono", pinned["jetbrainsmono"]):
        taken = compare(data, some + [w.encode() for w in WORDS])
        said.append(f"{sum(taken) / len(taken):.1%} of the lines in {name}")
    assert all(compare(plain, some))
    with_ligature = ligature_font(plain)
    assert compare(with_ligature, some) == [b"f" not in t for t in some]
    fast, slow = runs(some[:2000]), runs(some[:2000], NO_FAST_PATH)
    gain = statistics.median(seconds(plain, slow, 60) / seconds(plain, fast, 60) for _ in range(9))
    words = runs([w.encode() for w in WORDS])
    heavy = [(tag("wght"), 650 << 16)]

    def ratio(name: str, place: list[tuple[int, int]]) -> float:
        font = Reference(pinned[name], 0, place)
        return statistics.median(seconds(pinned[name], words, 500, place) / harfbuzz_seconds(font, words, 500) for _ in range(9))
    ratios = {"Noto Sans": ratio("notosans", []), "Noto Sans at weight 650": ratio("notosans", heavy), "Roboto Flex at weight 650": ratio("robotoflex", heavy)}
    print(f"takes the path: {', '.join(said)}")
    others = ", ".join(f"{r:.2f} times with {n}" for n, r in ratios.items())
    assert gain >= 2 and max(ratios.values()) <= 4, f"the path is {gain:.1f} times as fast as the way around it, which takes this much longer than HarfBuzz: {others}"
    print(f"AT-SHP-25 PASS: {len(some):,} lines are the same with and without the fast path, which is {gain:.1f} times as fast; other text takes longer than with HarfBuzz: {others}")

#!/usr/bin/env python3
"""WP-31: lines can be cut where the glyphs say so (AT-SHP-22). Paragraphs of words in every script are shaped as a whole. Each piece between two places that aren't unsafe to break is shaped
again, with the text around it as context, and gives the same glyphs in the same places. And the beginning of one paragraph up to a place that isn't unsafe to concatenate, put
before the end of another one from such a place on, gives what the two gave together when all of it is shaped."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import random
import struct
import sys
from unicodedata import category

from reference import Reference, fonts, tag
from wp26_shape import SYLLABIC, by_script, program, sorted_out, word
from wp26_fast import WORDS as LATIN
import numpy as np

UNSAFE_TO_BREAK, UNSAFE_TO_CONCAT = 1, 2
LEFTWARDS = "Arab", "Hebr", "Syrc", "Nkoo"
# Fonts and the scripts whose words they get
FONTS = {"notosans": "Latn Grek Cyrl", "inter": "Latn", "firacode": "Latn", "jetbrainsmono": "Latn", "sourcesans3": "Latn Grek", "amiri": "Arab Latn", "scheherazadenew": "Arab",
         "notonastaliqurdu": "Arab", "notosanssyriac": "Syrc", "notoserifhebrew": "Hebr", "notosansdevanagari": "Deva", "notosansbengali": "Beng", "notosansgurmukhi": "Guru",
         "notosansgujarati": "Gujr", "notosansoriya": "Orya", "notosanstamil": "Taml", "notosanstelugu": "Telu", "notosanskannada": "Knda", "notosansmalayalam": "Mlym",
         "notosansmyanmar": "Mymr", "notosanskhmer": "Khmr", "notosansthai": "Thai", "notosanslao": "Laoo", "notosansjavanese": "Java", "notoseriftibetan": "Tibt", "notosansnko": "Nkoo",
         "notosansmongolian": "Mong", "notosanskr": "Hang", "emoji-colr": "Zyyy"}


def candidates(chance: random.Random, script: str, have: list[int], count: int) -> list[str]:
    """No word begins with a mark or a joiner: these would belong to the word before it, but only as long as the two are together. All are of one script, as runs are."""
    out, letters = [], [c for c in have if category(chr(c))[0] == "L"] or [0x61]
    while len(out) < count:
        kind = chance.random()
        if script == "Latn" and kind < 0.8:
            w = chance.choice(LATIN)
        elif script in SYLLABIC or kind < 0.2 or not have:
            w = word(chance, script, have)
        else:
            w = "".join(map(chr, chance.choices(have, k=chance.randrange(1, 9))))
        if set(sorted_out(map(ord, w))) <= {script, "Zyyy", "Zinh"}:
            out.append(w if w and category(w[0])[0] not in "MC" else chr(chance.choice(letters)) + w)
    return out


def paragraph(chance: random.Random, words: list[str]) -> bytes:
    some = [chance.choice(words) if chance.random() < 0.95 else str(chance.randrange(10000)) for _ in range(chance.randrange(20, 201))]
    return chance.choice((" ", " ", ", ", "\u200c", "")).join(some).encode()


def run(text: bytes, lo: int, hi: int, script: str, flags: int) -> list[int]:
    return [len(text), lo, hi, script in LEFTWARDS, tag(script), 0, 0, flags, 0, 0, *np.frombuffer(text + bytes(-len(text) % 4), np.uint32).tolist()]


def shaped(data: bytes, runs: list[list[int]]) -> list[np.ndarray]:
    """For each run its glyphs in the order of the text, a row for each: number, place in the text, flags, advance and both offsets"""
    words = np.array([v for r in runs for v in r], np.uint32)
    [(*_, out)] = program.batch("runs", [(len(data), 0, 0, data + words.tobytes())])
    found, out, at = [], np.frombuffer(out, np.uint32), 0
    for r in runs:
        assert out[at] == 1, "a run had too much to do"
        n = 6 * int(out[at + 1])
        rows = out[at + 2:at + 2 + n].reshape(-1, 6)
        found.append(rows[::-1] if r[3] else rows)
        at += 2 + n
    return found


def starts(rows: np.ndarray, flag: int) -> list[int]:
    """Places in the text where a cluster begins that doesn't have this flag"""
    return np.unique(rows[(rows[:, 2] & flag) == 0, 1]).tolist()


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return a.shape == b.shape and (np.delete(a, 2, 1) == np.delete(b, 2, 1)).all()


def cut(name: str, data: bytes, script: str, count: int, part: int) -> np.ndarray:
    """Paragraphs, pieces, and joints of two paragraphs"""
    chance = random.Random(f"{name} {script} {part}")
    have = [c for c in by_script(Reference(data)).get(script, []) if script != "Zyyy" or c > 0x2000]
    # What makes no sense gets a dotted circle, and is no word.
    words, circle = candidates(chance, script, have, 1500), int(Reference(data).characters()[0x25CC])
    words = [w for w, rows in zip(words, shaped(data, [run(w.encode(), 0, len(w.encode()), script, 0) for w in words])) if not circle or circle not in rows[:, 0]]
    assert len(words) > 300, (name, script, len(words))
    texts = [paragraph(chance, words) for _ in range(count)]
    whole = shaped(data, [run(t, 0, len(t), script, 4) for t in texts])
    pieces = []
    for i, (text, rows) in enumerate(zip(texts, whole)):
        places = sorted({0, *starts(rows, UNSAFE_TO_BREAK), len(text)})
        pieces += [(i, lo, hi) for lo, hi in zip(places, places[1:])]
    for (i, lo, hi), rows in zip(pieces, shaped(data, [run(texts[i], lo, hi, script, 0) for i, lo, hi in pieces])):
        want = whole[i][(whole[i][:, 1] >= lo) & (whole[i][:, 1] < hi)]
        if not same(rows, want):
            sys.exit(f"{name} {script}: {texts[i][:lo].decode()[-12:]!r} {texts[i][lo:hi].decode()!r} {texts[i][hi:].decode()[:12]!r}\\nalone {rows.tolist()}\\nin it {want.tolist()}")
    joints = []
    for i in range(count):
        a, b = i, (i + 1) % count
        # The beginning of a paragraph is none of these places: a mark there would belong to what comes before it.
        lo, hi = ([p for p in starts(whole[k], UNSAFE_TO_CONCAT) if p] for k in (a, b))
        joints += [(a, chance.choice(lo), b, chance.choice(hi)) for _ in range(6)] if lo and hi else []
    joined = shaped(data, [run(texts[a][:p] + texts[b][q:], 0, p + len(texts[b]) - q, script, 0) for a, p, b, q in joints])
    for (a, p, b, q), rows in zip(joints, joined):
        left, right = whole[a][whole[a][:, 1] < p], whole[b][whole[b][:, 1] >= q].copy()
        right[:, 1] += np.uint32((p - q) % (1 << 32))
        if not same(rows, np.concatenate((left, right))):
            want = np.concatenate((left, right))
            at = next((i for i, (x, y) in enumerate(zip(rows, want)) if np.delete(x, 2).tolist() != np.delete(y, 2).tolist()), min(len(rows), len(want)))
            sys.exit(f"{name} {script}: {texts[a][:p].decode()[-30:]!r} and {texts[b][q:].decode()[:30]!r} give other glyphs together\nat {p}: {rows[max(at - 2, 0):at + 4].tolist()}\n"
                     f"before: {want[max(at - 2, 0):at + 4].tolist()}")
    return np.array([count, len(pieces), len(joints)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=10_000)
    args = parser.parse_args()
    pinned, _, _ = fonts()
    jobs = [(name, pinned[name], script) for name, scripts in FONTS.items() for script in scripts.split()]
    each = 60
    rounds = -(-args.count // (each * len(jobs)))
    jobs = [(*job, each, part) for part in range(rounds) for job in jobs]
    with ProcessPoolExecutor(8) as pool:
        paragraphs, pieces, joints = sum(pool.map(cut, *zip(*jobs)))
    print(f"AT-SHP-22 PASS: {paragraphs:,} paragraphs with {len(FONTS)} fonts are cut into {pieces:,} pieces that give the same when they are shaped alone, and {joints:,} times the "
          "beginning of one and the end of another give together what they gave before")

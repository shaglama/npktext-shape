#!/usr/bin/env python3
"""WP-02: the buffer of glyphs (AT-SHP-04). Programs of random edits run on HarfBuzz's own buffer and on ours: glyphs, clusters, flags and
the work that is left have to be the same after each. Clusters don't go back after edits that keep them in order."""

import argparse
import ctypes
from pathlib import Path
import struct

from suite import Program, harfbuzz
import numpy as np

parser = argparse.ArgumentParser()
parser.add_argument("--count", type=int, default=100_000)
parser.add_argument("--seed", type=int, default=2)
args = parser.parse_args()
rng = np.random.default_rng(args.seed)
program = Program(Path(__file__).with_suffix(".npk"))
program.no_floats()
program.prove("steps_harness", domains="interval", models=("hb_buffer.ensure=wp02_buffer.ensure_model",))
program.prove("ensure_harness", domains="interval")
library = ctypes.CDLL(str(harfbuzz()))
library.hbx_buffer.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
OUT = np.zeros(1 << 18, np.uint32)


def reference(code: np.ndarray) -> tuple:
    n = library.hbx_buffer(code.ctypes.data, len(code), OUT.ctypes.data, len(OUT))
    return int(OUT[0]), int(OUT[1]), int(OUT[2]), OUT[3:n].tobytes()


def some_program(steps: int, kinds: list[int] | None = None, level: int | None = None) -> np.ndarray:
    n = int(rng.integers(0, 14))
    clusters = np.sort(rng.integers(0, 30, n)) if rng.random() < 0.7 else np.sort(rng.integers(0, 30, n))[::-1]
    chars = np.stack([rng.integers(1, 60000, n), clusters], 1).ravel()
    moves = np.stack([rng.choice(kinds or 24, steps), *rng.integers(0, 1 << 16, (3, steps))], 1).ravel()
    return np.concatenate([[rng.integers(0, 4) if level is None else level, rng.choice([0, 4]), n], chars, moves]).astype(np.uint32)


programs = [some_program(int(rng.integers(1, 14))) for _ in range(args.count)]
# Long ones, in which the work or the room runs out
programs += [some_program(2000, [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 14, 16, 0]) for _ in range(60)]
programs += [some_program(30_000, [5, 6, 5, 9, 1, 16, 0]) for _ in range(6)]
answers = program.batch("edit", [(code.tobytes(),) for code in programs], True)
spent = 0
for i, (code, (*numbers, glyphs)) in enumerate(zip(programs, answers)):
    ok, length, left, want = reference(code)
    spent += not ok
    # Work that has run out is the end of the comparison: what a lookup does after that is of no use to anyone
    assert numbers[0] == ok and (not ok or (numbers[1], numbers[2], glyphs) == (length, left, want)), (
        i, code[:3 + 2 * code[2]].tolist(), code[3 + 2 * code[2]:].reshape(-1, 4).tolist()[:14], numbers, (ok, length, left),
        list(struct.iter_unpack("<3I", glyphs))[:14], list(struct.iter_unpack("<3I", want))[:14])

# --- Clusters that begin in order stay in order, whatever is replaced, inserted, merged and deleted
for level in 0, 1:
    ordered = []
    for _ in range(3000):
        n = int(rng.integers(1, 14))
        code = some_program(12, [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 16, 0, 21, 22], level)
        code[2] = n
        body = np.stack([rng.integers(1, 60000, n), np.sort(rng.integers(0, 30, n))], 1).ravel().astype(np.uint32)
        ordered.append(np.concatenate([code[:3], body, code[-48:]]))
    for *_, glyphs in program.batch("edit", [(code.tobytes(),) for code in ordered]):
        clusters = np.frombuffer(glyphs, np.uint32)[1::3].astype(int)
        assert (np.diff(clusters) >= 0).all(), clusters
print(f"AT-SHP-04 PASS: {len(programs):,} programs with {sum((len(c) - 3 - 2 * c[2]) // 4 for c in programs):,} edits leave what HarfBuzz's buffer has; {spent} of them ran out of work or room")

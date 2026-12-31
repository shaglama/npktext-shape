#!/usr/bin/env python3
"""WP-06 and WP-07: the generated tables (AT-SHP-06). Both generators make the files that are there. Every character has HarfBuzz's categories, classes,
decomposition, script and shaping categories, and the scripts that the Unicode files list; languages and scripts have HarfBuzz's tags. The syllable
machines cut every text of up to four categories, and 1,000,000 longer ones, where HarfBuzz's machines do."""

from concurrent.futures import ThreadPoolExecutor
import ctypes
import itertools
import random
import re
from pathlib import Path
import struct
import subprocess
import sys

from suite import ROOT, Program, harfbuzz
import numpy as np
sys.path.append(str(ROOT / "tools"))
from gen_syllable_dfas import MACHINES, Grammar, Machine
from gen_unicode_shaping_tables import CATEGORIES, UCD, language_rules, rows, span, tag

LAST = 0x110000
program = Program(Path(__file__).with_suffix(".npk"))
library = ctypes.CDLL(str(harfbuzz()))
rng = np.random.default_rng(7)


def numbers(values) -> ctypes.Array:
    return (ctypes.c_uint32 * len(values))(*values)


def characters() -> None:
    ours = np.frombuffer(program.run("chars"), np.uint32).reshape(LAST, 12)
    theirs = np.zeros((LAST, 12), np.uint32)
    door, at = library.hbx_character, theirs.ctypes.data
    door.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
    for c in range(LAST):
        door(c, at + 48 * c)
    # HarfBuzz decides about letters that its table hasn't (7) when it shapes: marks and formats are transparent, and nothing else joins.
    unknown = theirs[:, 1] == 7
    transparent = np.isin(theirs[:, 0], [CATEGORIES.index(g) for g in ("Mn", "Me", "Cf")])
    theirs[unknown, 1] = np.where(transparent[unknown], 6, 0)
    wrong = np.argwhere(ours != theirs)
    assert not len(wrong), [(hex(c), k, int(ours[c, k]), int(theirs[c, k])) for c, k in wrong[:9].tolist()]


def pairs() -> int:
    """Everything that decomposes composes again or doesn't, as in HarfBuzz, and so do all others of these characters."""
    door = library.hbx_compose
    ours = np.frombuffer(program.run("chars", level="O0"), np.uint32).reshape(LAST, 12)
    two = ours[ours[:, 9] != 0][:, 8:10]
    firsts, seconds = np.unique(two[:, 0]), np.unique(two[:, 1])
    more = np.stack([rng.choice(firsts, 200_000), rng.choice(seconds, 200_000)], 1)
    edges = [(a, b) for a in (0, 0x10FF, 0x1100, 0x1112, 0x1113, 0xAC00, 0xAC01, 0xAC1C, 0xD788, 0xD7A3, 0xD7A4, 0xFFFFFFFF)
             for b in (0, 0x1160, 0x1161, 0x1175, 0x1176, 0x11A7, 0x11A8, 0x11C2, 0x11C3, 0xFFFFFFFF)]
    cases = np.concatenate([two, more, np.array(edges, np.uint32)]).astype(np.uint32)
    source = program.folder / "pairs"
    source.write_bytes(cases.tobytes())
    found = np.frombuffer(program.both("compose", source), np.uint32)
    want = [door(ctypes.c_uint32(a), ctypes.c_uint32(b)) & 0xFFFFFFFF for a, b in cases.tolist()]
    assert found.tolist() == want and np.count_nonzero(found) > 12_000
    return len(cases)


def extensions() -> None:
    names = {long: short for kind, short, long, *_ in rows(UCD / "PropertyValueAliases.txt") if kind == "sc"}
    want = [["Zzzz"]] * LAST
    for cells in rows(UCD / "Scripts.txt"):
        for c in span(cells[0]):
            want[c] = [names[cells[1]]]
    for cells in rows(UCD / "ScriptExtensions.txt"):
        for c in span(cells[0]):
            want[c] = cells[1].split()
    found = np.frombuffer(program.run("extensions"), np.uint32).tolist()
    at = 0
    for c in range(LAST):
        n = found[at]
        assert n == len(want[c]) and set(found[at + 1:at + 1 + n]) == set(map(tag, want[c])), hex(c)
        at += 1 + n
    assert at == len(found)


def tags() -> int:
    """Of scripts, of all languages with two or three letters, and of names with more parts"""
    def theirs(script: int, language: bytes | None) -> list[int]:
        counts, found = [ctypes.c_uint(3), ctypes.c_uint(3)], [numbers([0] * 3), numbers([0] * 3)]
        spoken = library.hb_language_from_string(language, -1) if language else None
        library.hb_ot_tags_from_script_and_language(script, ctypes.c_void_p(spoken), ctypes.byref(counts[0]), found[0], ctypes.byref(counts[1]), found[1])
        return list(found[bool(language)])[:counts[bool(language)].value]

    library.hb_language_from_string.restype = ctypes.c_void_p
    scripts = sorted({short for kind, short, *_ in rows(UCD / "PropertyValueAliases.txt") if kind == "sc"} - {"Hrkt"} | {"Zmth"})
    letters = "abcdefghijklmnopqrstuvwxyz"
    codes = ["".join(x) for n in (2, 3) for x in itertools.product(letters, repeat=n)] + ["DE", "Zh", "sr-Latn", "deu-AT", "e", "x1", "abcd", "de1"]
    chance, rules = random.Random(7), language_rules()
    firsts = sorted({r[1].split("-")[0] for r in rules if r[0]} | {r[1] for r in rules if r[0]} | {"zh", "el", "hy", "oc", "ka", "syr", "und", "de", "xyz"})
    parts = sorted({p for r in rules for p in (r[1] + r[2]).split("-") if p} | {"cn", "sg", "at", "latn", "1901", "yue", "x", "u", "co", "a1b2c"})
    names = [r[1] if r[0] != 2 else r[1] + "xx" + r[2] for r in rules if r[0]]
    names += ["-".join((chance.choice(firsts), *chance.choices(parts, k=chance.randrange(1, 4)))) for _ in range(20_000)]
    codes += [n if chance.random() < 0.8 else n.upper() if chance.random() < 0.5 else n.replace("-", "_") for n in names if len(n.split("-")[0]) in (2, 3) or n[:2] == "i-"]
    cases = [(0, tag(s), b"") for s in scripts] + [(1, 0, c.encode()) for c in codes]
    wants = [theirs(tag(s), None) for s in scripts] + [theirs(0, c.encode()) if c[:2].lower() in ("i-", "i_") or re.fullmatch("[A-Za-z]{2,3}([-_].*)?", c) else [] for c in codes]
    for case, want, (n, *found, _) in zip(cases, wants, program.batch("tags", cases, True)):
        assert n < 4 and found[:n] == want, (case, n, found, want)
    return len(cases)


def syllables(index: int) -> int:
    """All texts of up to four categories, and random ones that mostly follow the grammar"""
    grammar = Grammar(MACHINES[index])
    numbers_ = np.array(sorted(set(grammar.categories.values()) - ({6} if MACHINES[index] == "use" else set())), np.uint8)      # HarfBuzz drops USE's CGJ before
    texts = [np.array(list(itertools.product(range(len(numbers_)), repeat=n)), np.uint8) for n in range(1, 4)]
    n = len(numbers_)
    texts.append(np.stack([(np.arange(n ** 4) // n ** k % n).astype(np.uint8) for k in range(4)], 1))
    parts, lengths = [numbers_[t].ravel() for t in texts], [np.full(len(t), t.shape[1], np.uint32) for t in texts]

    rows_, _ = Machine(grammar).determined()
    ways = [[c for c in numbers_.tolist() if row[c]] or numbers_.tolist() for row in rows_]
    most = max(map(len, ways))
    choice = np.array([(w * (most // len(w) + 1))[:most] for w in ways], np.uint8)
    after = np.array(rows_)
    count = 1_000_000
    state, text = np.ones(count, np.int64), np.zeros((count, 32), np.uint8)
    for k in range(32):
        step = choice[state, rng.integers(0, most, count)]
        step = np.where(rng.random(count) < 0.1, rng.choice(numbers_, count), step)
        text[:, k] = step
        state = after[state, step]
        state[state == 0] = 1
    size = rng.integers(1, 33, count)
    parts.append(text[np.arange(32) < size[:, None]])
    lengths.append(size.astype(np.uint32))

    whole, sizes = np.concatenate(parts), np.concatenate(lengths)
    want = np.zeros(len(whole), np.uint8)
    library.hbx_syllables(index, whole.ctypes.data_as(ctypes.c_void_p), sizes.ctypes.data_as(ctypes.c_void_p), len(sizes), want.ctypes.data_as(ctypes.c_void_p))
    source = program.folder / MACHINES[index]
    source.write_bytes(struct.pack("<I", len(sizes)) + sizes.tobytes() + whole.tobytes())
    found = np.frombuffer(program.run("syllables", index, source), np.uint8)
    wrong = np.flatnonzero(found != want)
    assert not len(wrong), (MACHINES[index], int(wrong[0]), whole[max(0, wrong[0] - 8):wrong[0] + 8].tolist())
    assert len(np.unique(want & 15)) == len(set(k for _, k in grammar.rules))
    source.unlink()
    return len(sizes)


for tool in "gen_unicode_shaping_tables", "gen_syllable_dfas":
    subprocess.run([sys.executable, "-B", ROOT / f"tools/{tool}.py", "--check"], check=True)
program.no_floats()
characters()
composed, tagged = pairs(), tags()
extensions()
with ThreadPoolExecutor(4) as jobs:
    cut = sum(jobs.map(syllables, range(4)))
program.prove(domains="interval")
print(f"WP-07 PASS: {LAST} characters, {composed} compositions, {tagged} tags, {cut} texts cut into syllables")

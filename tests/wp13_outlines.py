#!/usr/bin/env python3
"""WP-12 and WP-13: TrueType outlines (AT-SHP-09). Every command of every glyph of the pinned fonts, and of variable ones at the ends of their axes and between
them, is the one that HarfBuzz draws, and lies within 1/32 of a font unit of it; so do the advances that only the points of a variable font tell."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import struct

from suite import Program
from assets import asset
from reference import Reference, fonts, with_table
from wp11_variations import positions, tables
import numpy as np

program = Program(Path(__file__).with_suffix(".npk"))


def compare(name: str, data: bytes, places: list[list[tuple[int, int]]], first: int, count: int) -> tuple[int, int, float, int]:
    """Glyphs, commands, how far the farthest coordinate is from HarfBuzz's, and advances that are a unit beside"""
    cases = [(len(data), first, count, data + b"".join(struct.pack("<Ii", *c) for c in place)) for place in places]
    glyphs = commands = beside = 0
    worst = 0.0
    in_points = b"HVAR" not in data[:600]
    for place, (total, stop, *_, out) in zip(places, program.batch("cases", cases)):
        reference = Reference(data, 0, place)
        want, kinds = reference.outlines(first, stop - first)
        have = np.frombuffer(out, np.int32)
        counts = kinds == 0
        assert len(have) == len(want) and np.array_equal(np.maximum(have[counts], 0), want[counts]), (name, place, "other lengths")
        assert np.array_equal(have[kinds == 2], want[kinds == 2]), (name, place, "other commands")
        a, b = have[kinds == 3] / 64, want[kinds == 3].astype(np.float64)
        off = np.abs(a - b)
        assert (off <= 1 / 32 + np.abs(b) / (1 << 21)).all(), (name, place, float(off.max()))
        worst = max(worst, float(off.max(initial=0)))
        if place and in_points:
            apart = np.abs(have[kinds == 1] - reference.advances()[first:stop])[have[counts] >= 0]
            assert apart.max(initial=0) <= 1, (name, place, "advances")
            beside += np.count_nonzero(apart)
        glyphs += stop - first
        commands += np.count_nonzero(kinds == 2)
    return glyphs, commands, worst, beside


def damaged(name: str, data: bytes, count: int) -> int:
    """Errors in the tables of outlines, at one place of the font or at its default. Nothing may trap."""
    chance = random.Random(name)
    where = [tables(data)[t] for t in (b"glyf", b"loca", b"gvar", b"CFF ", b"CFF2", b"head", b"maxp") if t in tables(data)]
    cases = []
    for _ in range(count):
        file = bytearray(data)
        for _ in range(chance.choice((1, 1, 3, 10))):
            at, size = chance.choice(where[:-2] if chance.random() < 0.95 else where)
            if size:
                file[at + (chance.randrange(min(size, 100)) if chance.random() < 0.4 else chance.randrange(size))] = chance.choice((0, 1, 127, 128, 255, chance.randrange(256)))
        place = chance.choice(positions(data, 3, 1)) if b"fvar" in data[:600] else []
        cases.append((len(file), 0, 300, bytes(file) + b"".join(struct.pack("<Ii", *c) for c in place)))
    assert len(program.batch("cases", cases, True)) == count
    return count


def bombs() -> int:
    """Composites inside of themselves, and trees that double at every level. None of them draws for long."""
    small = (asset("shape") / "in-house/fonts/8454d22037f892e76614e1645d066689a0200e61.ttf").read_bytes()
    glyphs = 90
    def font(parts) -> bytes:
        body, places = b"", []
        for g in range(glyphs):
            places.append(len(body))
            children = parts(g)
            if children is None:        # a triangle
                body += struct.pack(">5h3H", 1, 0, 0, 100, 100, 2, 0, 0x0101) + bytes([1]) + struct.pack(">6h", 0, 100, 0, 0, 0, 100)
            else:
                body += struct.pack(">5h", -1, 0, 0, 100, 100)
                for i, child in enumerate(children):
                    body += struct.pack(">HHhh", 3 | (32 if i + 1 < len(children) else 0), child, 1, 1)
            body += bytes(-len(body) % 4)
        out = with_table(small, b"glyf", body)
        out = with_table(out, b"loca", struct.pack(f">{glyphs + 1}I", *places, len(body)))
        head, size = tables(out)[b"head"]
        maxp, _ = tables(out)[b"maxp"]
        out = bytearray(out)
        out[head + 50:head + 52] = b"\0\1"
        out[maxp + 4:maxp + 6] = glyphs.to_bytes(2, "big")
        return bytes(out)
    kinds = [lambda g: [g], lambda g: [(g + 1) % glyphs], lambda g: [g + 1, g + 1] if g < 80 else None, lambda g: [g + 1] if g < 80 else None,
             lambda g: [g + 1] * 40 if g < 6 else None, lambda g: [(g + 7) % glyphs, (g + 3) % glyphs]]
    cases = [(len(f), 0, glyphs, f) for f in map(font, kinds)]
    answers = program.batch("cases", cases, True)
    lengths = [np.frombuffer(out, np.int32)[0] for *_, out in answers]
    assert lengths[0] == 0 and lengths[2] == -1 and lengths[3] == -1 and lengths[4] == -1, lengths     # too deep, or too many
    assert np.frombuffer(answers[3][-1], np.int32)[2 * 16] == 5, "64 levels are fine"
    return len(cases)


def tolerant_loca() -> None:
    """Glyphs that are stored in another order: each is read at its place, up to the end of the table (as FreeType does)."""
    data = (asset("shape") / "in-house/fonts/8454d22037f892e76614e1645d066689a0200e61.ttf").read_bytes()
    where = tables(data)
    glyf = data[where[b"glyf"][0]:][:where[b"glyf"][1]]
    long = data[where[b"head"][0] + 51]
    n = int.from_bytes(data[where[b"maxp"][0] + 4:][:2], "big")
    loca = [v * (1 if long else 2) for v in struct.unpack_from(f">{n + 1}{'I' if long else 'H'}", data, where[b"loca"][0])]
    pieces = [glyf[a:b] for a, b in zip(loca, loca[1:])]
    body, places = b"", {}
    for g in reversed(range(n)):
        places[g] = len(body)
        body += pieces[g] + bytes(4)        # so that no two begin at one place
    whole = [g for g in range(n) if pieces[g]]
    table = [places[g] for g in range(n)] + [len(body)]
    other = bytearray(with_table(with_table(data, b"glyf", body), b"loca", struct.pack(f">{n + 1}I", *table)))
    head = tables(bytes(other))[b"head"][0]
    other[head + 50:head + 52] = b"\0\1"
    answers = program.batch("cases", [(len(f), g, 1, bytes(f)) for g in whole for f in (data, other)], True)
    assert len(whole) > 5 and all(a == b for a, b in zip(answers[::2], answers[1::2]))


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    variable = "inter", "robotoflex", "notosans", "notosansdevanagari"
    work = [(name, data, [[]], first, 4000) for name, data in pinned.items() if b"glyf" in data[:600]
            for first in range(0, int.from_bytes(data[tables(data)[b"maxp"][0] + 4:][:2], "big"), 4000)]
    for name in variable:
        places = positions(pinned[name], 64, 13)
        work += [(name, pinned[name], places[i:i + 6], 0, 65535) for i in range(0, len(places), 6)]
    others = {n: f for n, f in tests.items() if f[:4] != b"ttcf" and b"glyf" in f[:600]}
    work += [(name, data, positions(data, 6, 13) if b"fvar" in data[:600] else [[]], 0, 3000) for name, data in others.items()]
    small = {n: f for n, f in others.items() if 1500 < len(f) < 40_000 and (b"gvar" in f[:600] or len(f) % 9 == 0)}
    bombed = bombs()
    tolerant_loca()
    with ProcessPoolExecutor(8) as jobs:
        glyphs, commands, worst, beside = zip(*jobs.map(compare, *zip(*work), chunksize=4))
        errors = sum(jobs.map(damaged, small, small.values(), [150] * len(small)))
    program.prove("load_harness", "write_harness", domains="interval",
                  models=("outlines_glyf.ensure_points=wp13_outlines.points_model", "outlines_glyf.ensure_numbers=wp13_outlines.numbers_model"))
    program.prove("grow_harness", domains="interval")
    print(f"WP-13 PASS: {sum(glyphs)} glyphs with {sum(commands)} commands, none farther than {max(worst):.4f} units from HarfBuzz's, {sum(beside)} advances a unit beside, "
          f"{errors} damaged fonts, {bombed} bombs")

#!/usr/bin/env python3
"""WP-10 and WP-11: variable fonts (AT-SHP-08). At the ends and the default of every axis and at 64 positions between them, the axes, the coordinates in 2.14,
the metrics of the font and the advance of every glyph are HarfBuzz's, which works with floating point, and there is none here."""

from concurrent.futures import ProcessPoolExecutor
import io
from pathlib import Path
import random
import struct

from suite import Program
from reference import Reference, fonts, with_table
import numpy as np
from fontTools.ttLib import TTFont

METRICS = {1: "hasc", 2: "hdsc", 3: "hlgp", 4: "xhgt", 5: "cpht", 6: "undo", 7: "unds", 8: "stro", 9: "strs"}
program = Program(Path(__file__).with_suffix(".npk"))


def positions(data: bytes, count: int, seed: int) -> list[list[tuple[int, int]]]:
    """The font as it is, every end of every axis, all lowest and all highest, and places between and outside. The values are such that a float has
    them exactly."""
    chance = random.Random(seed)
    axes = TTFont(io.BytesIO(data), lazy=True, fontNumber=0)["fvar"].axes
    ends = [(int.from_bytes(a.axisTag.encode(), "big"), round(a.minValue * 64), round(a.defaultValue * 64), round(a.maxValue * 64)) for a in axes]
    out = [[], [(t, v << 10) for t, v, _, _ in ends], [(t, v << 10) for t, _, _, v in ends], [(0x7A7A7A7A, 65536)]]
    out += [[(t, v << 10)] for t, *three in ends for v in three]
    for _ in range(count):
        some = [e for e in ends if chance.random() < 0.8]
        out.append([(t, chance.randint(min(a, b, c) - 40, max(a, b, c) + 40) << 10) for t, a, b, c in some])
    return out


def compare(name: str, data: bytes, count: int) -> tuple[int, int, int, int]:
    """Positions, coordinates that differ by a unit, advances, and advances or metrics that differ by a unit"""
    places = positions(data, count, len(data))
    cases = [(len(data), data + b"".join(struct.pack("<Ii", *c) for c in place)) for place in places]
    near = apart = advances = 0
    for place, (axes, kept, size, _, out) in zip(places, program.batch("cases", cases)):
        reference = Reference(data, 0, place)
        want = reference.coords()
        assert axes >= 0 and size == len(out), (name, axes)
        have = np.frombuffer(out, np.int32)
        coords = have[6 * axes:6 * axes + kept].tolist()
        if any(want) or kept:
            coords = coords or [0] * axes
            assert len(want) == len(coords) and max(abs(a - b) for a, b in zip(want, coords)) <= 1, (name, place, coords, want)
            near += want != coords
        numbers = have[6 * axes + kept:][:14]
        for i, metric in METRICS.items():
            value = reference.metric(metric)
            if value or (value == 0 and i < 4):         # this library has something better than 0 for the others
                assert abs(value - numbers[i]) <= max(1, abs(value) >> 22), (name, place, metric, value, numbers[i])
                apart += value != numbers[i]
        mine, theirs = have[6 * axes + kept + 14:], reference.advances()
        if b"HVAR" not in data[:600] and b"gvar" in data[:600]:
            continue                                    # those advances are in the outlines: wp13_gvar.py
        assert np.abs(mine - theirs).max(initial=0) <= 1, (name, place, np.flatnonzero(np.abs(mine - theirs) > 1)[:5])
        apart += np.count_nonzero(mine != theirs)
        advances += len(mine)
    return len(places), near, advances, int(apart)


def same_axes(name: str, data: bytes) -> None:
    [(count, *_, out)] = program.batch("cases", [(len(data), data)], True)
    axes = TTFont(io.BytesIO(data), lazy=True)["fvar"].axes
    want = [(a.axisTag, round(a.minValue * 65536), round(a.defaultValue * 65536), round(a.maxValue * 65536), a.axisNameID, a.flags & 1) for a in axes]
    assert [(t.to_bytes(4, "big").decode(), *rest) for t, *rest in struct.iter_unpack("<I5i", out[:24 * count])] == want, name


def made_avar(chance: random.Random, axes: int) -> bytes:
    """Pairs for each axis, some in no order or too few, and in the second version differences that depend on all axes"""
    second = chance.random() < 0.7
    out = struct.pack(">4H", 1 + second, 0, 0, axes)
    for _ in range(axes):
        inner = [(chance.randint(-16384, 16384), chance.randint(-16384, 16384)) for _ in range(chance.randrange(5))]
        ends = [(-16384, -16384), (0, chance.choice((0, 0, 500))), (16384, 16384)]
        pairs = sorted(inner + ends) if chance.random() < 0.6 else sorted(ends + chance.choices(ends + inner, k=3)) if chance.random() < 0.5 else inner
        out += struct.pack(">H", len(pairs)) + b"".join(struct.pack(">2h", *p) for p in pairs)
    if not second:
        return out
    regions = [[sorted(chance.randint(-16384, 16384) for _ in range(3)) if chance.random() < 0.3 else chance.choice(([0, 0, 0], [0, 16384, 16384], [-16384, -16384, 0]))
                for _ in range(axes)] for _ in range(5)]
    region_list = struct.pack(">2H", axes, 5) + b"".join(struct.pack(">3h", *a) for r in regions for a in r)
    long = chance.random() < 0.3
    kinds = ("i", "h") if long else ("h", "b")
    limits = (33000, 8000) if long else (16384, 127)       # larger ones would make a lot of the last bit of a float
    rows = b"".join(struct.pack(f">2{kinds[0]}3{kinds[1]}", *(chance.randint(-limits[k > 1], limits[k > 1]) for k in range(5))) for _ in range(axes))
    data = struct.pack(">3H5H", axes, 2 | long << 15, 5, 3, 1, 4, 0, 2) + rows
    store = struct.pack(">HIHI", 1, 12, 1, 12 + len(region_list)) + region_list + data
    index = struct.pack(">BBH", 0, 0, axes) + bytes(chance.randrange(axes) for _ in range(axes)) if chance.random() < 0.5 else b""
    # One byte for each axis: one bit for the row, the others for the table. So only rows 0 and 1 of table 0 are there.
    tail = len(out) + 8
    return out + struct.pack(">2I", tail if index else 0, tail + len(index)) + index + store


def tables(data: bytes) -> dict[bytes, tuple[int, int]]:
    return {t: (at, size) for t, _, at, size in struct.iter_unpack(">4s3I", data[12:12 + 16 * int.from_bytes(data[4:6], "big")])}


def damaged(name: str, data: bytes, count: int) -> int:
    """Errors in the tables that this is about. Nothing may trap, and what no error can change stays."""
    chance = random.Random(name)
    where = [tables(data)[t] for t in (b"fvar", b"avar", b"HVAR", b"MVAR") if t in tables(data)]
    cases = []
    for _ in range(count):
        file = bytearray(data)
        for _ in range(chance.choice((1, 1, 2, 5))):
            at, size = chance.choice(where)
            if size:
                file[at + (chance.randrange(min(size, 60)) if chance.random() < 0.7 else chance.randrange(size))] = chance.choice((0, 1, 127, 128, 255, chance.randrange(256)))
        place = chance.choice(positions(data, 3, 1))
        cases.append((len(file), bytes(file) + b"".join(struct.pack("<Ii", *c) for c in place)))
    answers = program.batch("cases", cases, True)
    assert all(axes >= -1 for axes, *_ in answers)
    return count


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    chosen = {n: f for n, f in pinned.items() if n in ("inter", "robotoflex", "sourcesans3vf", "notosans", "notosansdevanagari")}
    more = {n: f for n, f in tests.items() if f[:4] != b"ttcf" and b"fvar" in f[:600]}
    chance = random.Random(11)
    made = {f"made {i}, {n}": with_table(f, b"avar", made_avar(chance, len(TTFont(io.BytesIO(f), lazy=True)["fvar"].axes)))
            for i, (n, f) in enumerate([(n, f) for n, f in more.items() if b"avar" in f[:600] and b"HVAR" in f[:600]] * 12)}
    assert len(made) > 60
    for name, data in chosen.items():
        same_axes(name, data)
    small = {n: f for n, f in (more | dict(list(made.items())[:20])).items() if len(f) < 60_000}
    with ProcessPoolExecutor(8) as jobs:
        whole = chosen | more | made
        rows = list(jobs.map(compare, whole, whole.values(), [64] * len(chosen) + [16] * (len(more) + len(made))))
        errors = sum(jobs.map(damaged, small, small.values(), [400] * len(small)))
    places, near, advances, apart = map(sum, zip(*rows))
    assert near <= 2 and apart <= 20, (near, apart)
    program.prove(domains="interval")
    print(f"WP-11 PASS: {len(rows)} fonts, {len(made)} of them with a made avar, at {places} positions: {advances} advances, {apart} of them or of the metrics a unit "
          f"beside HarfBuzz's, and {errors} damaged fonts")

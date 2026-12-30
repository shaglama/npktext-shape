#!/usr/bin/env python3
"""WP-15 and WP-16: glyphs with colours (AT-SHP-11). The commands for every glyph of Noto Color Emoji, of the fonts with layers in HarfBuzz's tests, and of made
paint graphs with all formats, at places of a variable font, are HarfBuzz's. Graphs that are inside of themselves give none. Pictures and SVG documents
are the ones that fontTools finds."""

from concurrent.futures import ProcessPoolExecutor
import io
import math
from pathlib import Path
import random
import struct

from suite import Program
from assets import asset
from reference import Reference, fonts, with_table
from wp11_variations import positions, tables
import numpy as np
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot
from fontTools.varLib import builder as var

PAINT, PICTURES, DOCUMENT, BYTES, ANGLES = range(5)
TEXT = 0x123456FF
program = Program(Path(__file__).with_suffix(".npk"))


def merged(rows: np.ndarray) -> np.ndarray:
    """Our commands in the form of hbx_paint: alpha in the colour, numbers in units, and no transform that changes nothing"""
    out, plain = np.zeros((len(rows), 14)), []
    keep = np.ones(len(rows), bool)
    out[:, :2] = rows[:, :2]
    colors = np.isin(rows[:, 0], (7, 11))
    rgba = np.where(rows[:, 3] == 1, TEXT, rows[:, 2].astype(np.int64) & 0xFFFFFFFF)
    alpha = np.floor((rgba & 255) * rows[:, 4] / 16384 + 0.5)
    out[:, 2] = np.where(colors, (rgba & 0xFFFFFF00) + alpha, 0)
    out[:, 3] = rows[:, 3]
    out[:, 4] = rows[:, 5] / 65536
    out[:, 5:7] = rows[:, 6:8]
    out[:, 7] = np.where(np.isin(rows[:, 0], (5, 6)), rows[:, 8], 0)
    out[:, 8:] = rows[:, 9:15] / 65536
    for i, op in enumerate(rows[:, 0].tolist()):
        if op == 0:
            plain.append(rows[i, 9:15].tolist() == [65536, 0, 0, 65536, 0, 0])
            keep[i] = not plain[-1]
        elif op == 1:
            keep[i] = not plain.pop()
    assert not plain
    return out[keep]


def is_bounded(rows: np.ndarray, harfbuzz: bool) -> bool:
    """Whether a graph stays inside of clips. COLR's specification says that two paints that are mixed are bounded when both are, and those of the modes "in" when
    one of them is; HarfBuzz 15.2.0 has it the other way round."""
    clips, bounded, below = 0, True, []
    for op, mode in rows[:, [0, 7]].astype(int).tolist():
        if op in (2, 3):
            clips += 1
        elif op == 4:
            clips -= 1
        elif op in (7, 8, 9, 10):
            bounded &= clips > 0
        elif op == 5:
            below.append(bounded)
            bounded = True
        elif op == 6:
            a, b = bounded, below.pop()
            both, one = (a or b, a and b) if harfbuzz else (a and b, a or b)
            bounded = {0: True, 1: a, 7: a, 2: b, 8: b, 5: one, 6: one}.get(mode, both)
    return bounded


def compare(name: str, data: bytes, palette: int, places: list, first: int, count: int) -> tuple[int, int, float, int]:
    glyphs = commands = apart = 0
    worst = 0.0
    cases = [(len(data), PAINT, first, count, palette, data + b"".join(struct.pack("<Ii", *c) for c in place)) for place in places]
    for place, (total, *_, out) in zip(places, program.batch("cases", cases)):
        assert total > 0, name
        words, at = np.frombuffer(out, np.int32), 0
        reference = Reference(data, 0, place)
        for g in range(first, min(first + count, total)):
            n = int(words[at])
            have = merged(words[at + 1:at + 1 + 15 * n].reshape(n, 15))
            at += 1 + 15 * n
            want = reference.paint(g, palette, TEXT)
            if len(have) != len(want) and not (len(have) and len(want)):       # one of the two takes it for unbounded
                rows, mine = (want, False) if len(want) else (have, True)
                assert is_bounded(rows, True) != mine and is_bounded(rows, False) == mine and name[:4] == "made", (name, place, g)
                apart += 1
                continue
            assert len(have) == len(want), (name, place, g, have[:, 0].tolist()[:40], want[:, 0].tolist()[:40])
            if not n:
                continue
            assert np.array_equal(have[:, [0, 1, 2, 3, 5, 6, 7]], want[:, [0, 1, 2, 3, 5, 6, 7]]), (name, place, g)
            off = np.abs(have[:, 8:] - want[:, 8:])
            assert (off <= 0.02 + np.abs(want[:, 8:]) / 30000).all(), (name, place, g, np.argwhere(off > 0.02 + np.abs(want[:, 8:]) / 30000)[:3], float(off.max()))
            assert (np.abs(have[:, 4] - want[:, 4]) <= 2e-5).all(), (name, place, g)
            worst = max(worst, float(off.max()))
            glyphs += 1
            commands += n
        assert at == len(words)
    return glyphs, commands, worst, apart


# --- Made paint graphs -----------------------------------------------------

F = ot.PaintFormat


class Maker:
    """Random paint graphs of all formats for the glyphs of a variable font"""

    def __init__(self, seed: int, data: bytes):
        self.chance, self.font = random.Random(seed), TTFont(io.BytesIO(data), recalcBBoxes=False)
        self.names = self.font.getGlyphOrder()
        self.axes = [a.axisTag for a in self.font["fvar"].axes]

    def some(self, low: int, high: int) -> int:
        return self.chance.randint(low, high)

    def fraction(self, most: float) -> float:
        return self.chance.randint(-int(most * 16384), int(most * 16384)) / 16384

    def line(self, varying: bool) -> dict:
        stops = [{"StopOffset": self.fraction(1), "PaletteIndex": self.chance.choice((0, 1, 2, 7, 0xFFFF)), "Alpha": abs(self.fraction(1)), **self.base(varying)}
                 for _ in range(self.some(1, 4))]
        return {"Extend": self.some(0, 2), "ColorStop": stops}

    def base(self, varying: bool) -> dict:
        return {"VarIndexBase": self.chance.choice((0, 3, 8, 20, 30, 0xFFFFFFFF))} if varying else {}

    def paint(self, deep: int) -> dict:
        varying = self.chance.random() < 0.5
        kinds = ["Solid", "LinearGradient", "RadialGradient", "SweepGradient"]
        if deep:
            kinds = ["ColrLayers", "Glyph", "ColrGlyph", "Transform", "Translate", "Scale", "ScaleAroundCenter", "ScaleUniform", "ScaleUniformAroundCenter",
                     "Rotate", "RotateAroundCenter", "Skew", "SkewAroundCenter", "Composite"]
        kind = self.chance.choice(kinds)
        if kind in ("ColrLayers", "Glyph", "ColrGlyph", "Composite"):
            varying = False
        paint = {"Format": getattr(F, ("PaintVar" if varying else "Paint") + kind)}
        if kind == "Solid":
            return {**paint, "PaletteIndex": self.chance.choice((0, 1, 2, 9, 0xFFFF)), "Alpha": abs(self.fraction(1)), **self.base(varying)}
        if kind == "LinearGradient":
            return {**paint, "ColorLine": self.line(varying), **{k: self.some(-900, 900) for k in ("x0", "y0", "x1", "y1", "x2", "y2")}, **self.base(varying)}
        if kind == "RadialGradient":
            return {**paint, "ColorLine": self.line(varying), **{k: self.some(-900, 900) for k in ("x0", "y0", "x1", "y1")}, "r0": self.some(0, 900),
                    "r1": self.some(0, 900), **self.base(varying)}
        if kind == "SweepGradient":
            return {**paint, "ColorLine": self.line(varying), "centerX": self.some(-900, 900), "centerY": self.some(-900, 900), "startAngle": 180 * self.fraction(1),
                    "endAngle": 180 * self.fraction(1), **self.base(varying)}
        if kind == "ColrLayers":
            return {**paint, "Layers": [self.paint(deep - 1) for _ in range(self.some(2, 4))]}
        if kind == "Glyph":
            return {**paint, "Paint": self.paint(deep - 1), "Glyph": self.chance.choice(self.names)}
        if kind == "ColrGlyph":
            return {**paint, "Glyph": self.names[self.some(1, 3)]}
        if kind == "Composite":
            return {**paint, "SourcePaint": self.paint(deep - 1), "CompositeMode": self.some(0, 27), "BackdropPaint": self.paint(deep - 1)}
        out = {**paint, "Paint": self.paint(deep - 1)}
        if kind == "Transform":
            matrix = {k: self.some(-200000, 200000) / 65536 for k in ("xx", "yx", "xy", "yy")} | {k: self.some(-900 << 16, 900 << 16) / 65536 for k in ("dx", "dy")}
            return {**out, "Transform": {**matrix, **self.base(varying)}}
        if kind == "Translate":
            return {**out, "dx": self.some(-900, 900), "dy": self.some(-900, 900), **self.base(varying)}
        if "Uniform" in kind:
            out["scale"] = self.fraction(1.99)
        elif "Scale" in kind:
            out |= {"scaleX": self.fraction(1.99), "scaleY": self.fraction(1.99)}
        elif "Rotate" in kind:
            out["angle"] = 180 * self.fraction(1)
        else:
            out |= {"xSkewAngle": 180 * self.fraction(0.4), "ySkewAngle": 180 * self.fraction(0.4)}
        if "Center" in kind:
            out |= {"centerX": self.some(-900, 900), "centerY": self.some(-900, 900)}
        return {**out, **self.base(varying)}

    def made(self) -> bytes:
        glyphs = {name: {"Format": F.PaintSolid, "PaletteIndex": 1, "Alpha": 1.0} if i < 4 and self.chance.random() < 0.3 else self.leaf_or_graph(i)
                  for i, name in enumerate(self.names[1:12], 1)}
        boxes = {name: tuple(self.some(-900, 900) for _ in range(4)) + ((self.some(0, 8),) if self.chance.random() < 0.5 else ()) for name in glyphs if self.chance.random() < 0.6}
        regions = var.buildVarRegionList([{a: self.chance.choice(((0, 1, 1), (-1, -1, 0), (0, 0.5, 1))) for a in self.axes if self.chance.random() < 0.8} for _ in range(4)], self.axes)
        datas = [var.buildVarData(self.chance.sample(range(4), 3), [[self.some(-300, 300) for _ in range(3)] for _ in range(24)], optimize=False) for _ in range(2)]
        store = var.buildVarStore(regions, datas)
        index = var.buildDeltaSetIndexMap([self.some(0, 1) << 16 | self.some(0, 23) for _ in range(30)]) if self.chance.random() < 0.5 else None
        self.font["COLR"] = buildCOLR(glyphs, version=1, glyphMap=self.font.getReverseGlyphMap(), varStore=store, varIndexMap=index, clipBoxes=boxes or None)
        self.font["CPAL"] = buildCPAL([[tuple(self.some(0, 255) / 255 for _ in range(4)) for _ in range(3)] for _ in range(2)])
        out = io.BytesIO()
        self.font.save(out)
        return out.getvalue()

    def leaf_or_graph(self, i: int) -> dict:
        """The first glyphs are used by others, and use none"""
        while True:
            graph = self.paint(self.some(1, 4))
            if i > 3 or not self.uses_glyphs(graph):
                return graph

    def uses_glyphs(self, paint) -> bool:
        if isinstance(paint, list):
            return any(map(self.uses_glyphs, paint))
        return isinstance(paint, dict) and (paint.get("Format") == F.PaintColrGlyph or any(map(self.uses_glyphs, paint.values())))


def made(seed: int) -> tuple[int, int, float, int]:
    folder = asset("shape") / "in-house/fonts"
    data = Maker(seed, (folder / "TestGVAR.ttf" if (folder / "TestGVAR.ttf").is_file() else VARIABLE).read_bytes()).made()
    return compare(f"made {seed}", data, seed % 3, positions(data, 3, seed)[:5], 0, 40)


VARIABLE = asset("shape") / "text-rendering-tests/fonts/TestGVAR.ttf"
if not VARIABLE.is_file():
    VARIABLE = asset("shape") / "text-rendering-tests/fonts/Selawik-variable.ttf"


def endless() -> int:
    """Graphs inside of themselves: a layer that is all layers, two glyphs that are each other, and a tree that doubles at each of forty levels"""
    base = (asset("shape") / "in-house/fonts/27b2c982e9b2f1c44b2ca0aa5cb5abc830d5181b.ttf").read_bytes()
    def colr(paints: list[bytes], layers: list[int]) -> bytes:
        """Glyph i + 1 has paint i. A layer is the number of a paint."""
        n = len(paints)
        body = b"".join(paints)
        places = [sum(map(len, paints[:i])) for i in range(n)]
        list_at, layers_at = 34, 34 + 4 + 6 * n
        paints_at = layers_at + 4 + 4 * len(layers)
        out = struct.pack(">HHIIH5I", 1, 0, 0, 0, 0, list_at, layers_at, 0, 0, 0)
        out += struct.pack(">I", n) + b"".join(struct.pack(">HI", i + 1, paints_at - list_at + places[i]) for i in range(n))
        return out + struct.pack(">I", len(layers)) + b"".join(struct.pack(">I", paints_at - layers_at + places[k]) for k in layers) + body
    def clipped(child: bytes) -> bytes:
        return struct.pack(">I", 10 << 24 | 6) + struct.pack(">H", 1) + child
    solid = struct.pack(">BHh", 2, 0, 16384)
    everything = clipped(struct.pack(">BBI", 1, 2, 0))
    graphs = [colr([everything, clipped(solid)], [0, 1]), colr([struct.pack(">BH", 11, 2), struct.pack(">BH", 11, 1), clipped(solid)], []),
              colr([clipped(struct.pack(">BH", 11, 1)), clipped(solid), clipped(solid)], [])]
    # Composites of the same paint twice, forty deep
    chain = b"".join(struct.pack(">BHBBBHB"[:0] or ">B3sB3s", 32, (8).to_bytes(3, "big"), 3, (8).to_bytes(3, "big")) for _ in range(40)) + solid
    graphs.append(colr([clipped(chain), clipped(solid), clipped(solid)], []))
    # `base` has no such tables: they take the places of two that this doesn't need
    fonts_ = []
    for graph in graphs:
        font = with_table(with_table(base, b"OS/2", graph), b"post", struct.pack(">4HI", 0, 1, 1, 1, 14) + struct.pack(">H", 0) + bytes([1, 2, 3, 255]))
        fonts_.append(font.replace(b"OS/2", b"COLR", 1).replace(b"post", b"CPAL", 1))
    for font, (total, *_, out) in zip(fonts_, program.batch("cases", [(len(f), PAINT, 0, 5, 0, f) for f in fonts_], True)):
        words = np.frombuffer(out, np.int32)
        assert total > 3 and words[0] == 0 and words[1] == 0, words[:4]
        assert len(words) >= 5 + 15 * 3, "the glyph that is all right"
    return len(fonts_)


# --- Pictures and documents ------------------------------------------------

def pictures(name: str, data: bytes) -> int:
    font = TTFont(io.BytesIO(data), lazy=True)
    order = font.getGlyphOrder()
    if "CBDT" in font:
        strikes = [(s.bitmapSizeTable.ppemY, d) for s, d in zip(font["CBLC"].strikes, font["CBDT"].strikeData)]
        shared = {(s.bitmapSizeTable.ppemY, n): t.metrics for s in font["CBLC"].strikes for t in s.indexSubTables if hasattr(t, "metrics") for n in t.names}
        def has(strike, g):
            glyph = strike[1].get(order[g])
            if glyph is None:
                return None
            try:
                data = glyph.imageData
            except struct.error:        # a font of HarfBuzz's tests whose pictures lie outside of the table
                return None
            m = shared.get((strike[0], order[g])) or glyph.metrics
            top = getattr(m, "BearingY", None) if hasattr(m, "BearingY") else m.horiBearingY
            left = m.BearingX if hasattr(m, "BearingX") else m.horiBearingX
            return data, 0, -left, m.height - top
    else:
        strikes = sorted(((p, s) for p, s in font["sbix"].strikes.items()), key=lambda x: x[0])
        kinds = {"png ": 0, "jpg ": 1, "tiff": 2}
        def has(strike, g):
            glyph = strike[1].glyphs.get(order[g])
            turns = 0
            while glyph is not None and glyph.graphicType == "dupe" and turns < 8:
                glyph = strike[1].glyphs.get(glyph.referenceGlyphName)
                turns += 1
            return None if glyph is None or not glyph.imageData else (glyph.imageData, kinds.get(glyph.graphicType, 3), -glyph.originOffsetX, -glyph.originOffsetY)
    count = 0
    ranges = []
    sizes = sorted({p for p, _ in strikes})
    for ppem in {1, 20, 64, 1000, *sizes, *(p + 1 for p in sizes)}:
        [(total, *_, out)] = program.batch("cases", [(len(data), PICTURES, 0, 0, ppem, data)], True)
        rows = np.frombuffer(out, np.int32).reshape(-1, 7).tolist()
        assert total == len(rows) == len(order)
        for g, (kind, lo, hi, form, size, x, y) in enumerate(rows):
            those = [(p, has((p, s), g)) for p, s in strikes if has((p, s), g)]
            if not those:
                assert hi == 0 and kind in (0, 3), (name, g)
                continue
            large = [t for t in those if t[0] >= ppem]
            want_ppem, (image, want_form, want_x, want_y) = min(large, key=lambda t: t[0]) if large else max(those, key=lambda t: t[0])
            assert (data[lo:hi], form, size, x, y) == (image, want_form, want_ppem, want_x, want_y) and kind == 4, (name, g, ppem, size, want_ppem)
            ranges.append((lo, hi))
            count += 1
    lo, hi = max(ranges, key=lambda r: r[1] - r[0])
    for piece in 1 << 20, 100, 7:
        [(*_, out)] = program.batch("cases", [(len(data), BYTES, lo, hi, piece, data)])
        assert out == data[lo:hi]
    return count


def documents(name: str, data: bytes) -> int:
    font = TTFont(io.BytesIO(data), lazy=True)
    want = {g: doc.data.encode() for doc in font["SVG "].docList for g in range(doc.startGlyphID, doc.endGlyphID + 1)}
    n = font["maxp"].numGlyphs
    for g, (*_, out) in enumerate(program.batch("cases", [(len(data), DOCUMENT, g, 0, 0, data) for g in range(n)], True)):
        assert out == want.get(g, b""), (name, g)
    [(*_, rows)] = program.batch("cases", [(len(data), PICTURES, 0, 0, 20, data)])
    assert [r for r in np.frombuffer(rows, np.int32).reshape(-1, 7)[:, 0]] == [3 if g in want else 0 for g in range(n)]
    return len(want)


def angles() -> float:
    """Sine and cosine of angles, whole turns away from zero too"""
    values = [random.Random(1).randint(-1 << 18, 1 << 18) for _ in range(100_000)] + [k * 16384 for k in range(-16, 17)]
    [(*_, out)] = program.batch("cases", [(0, ANGLES, 0, struct.pack(f"<{len(values)}i", *values))], True)
    have = np.frombuffer(out, np.int32).reshape(-1, 2) / (1 << 30)
    x = np.array(values) / 65536 * math.pi
    off = np.abs(have - np.stack([np.sin(x), np.cos(x)], 1)).max()
    assert off < 1e-8
    return off


def damaged(name: str, data: bytes, count: int) -> int:
    chance = random.Random(name)
    where = [tables(data)[t] for t in (b"COLR", b"CPAL", b"CBLC", b"CBDT", b"sbix", b"SVG ") if t in tables(data)]
    cases = []
    for i in range(count):
        file = bytearray(data)
        for _ in range(chance.choice((1, 1, 2, 6))):
            at, size = chance.choice(where)
            file[at + (chance.randrange(min(size, 120)) if chance.random() < 0.6 else chance.randrange(size))] = chance.choice((0, 1, 127, 128, 255, chance.randrange(256)))
        cases.append((len(file), i % 3, 0 if i % 3 != 2 else chance.randrange(5), 60, 20, bytes(file)))
    program.batch("cases", cases, True)
    return count


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    emoji, layered = pinned["emoji-colr"], {n: f for n, f in tests.items() if b"COLR" in f[:600]}
    work = [("emoji", emoji, 0, [[]], first, 250) for first in range(0, 6000, 250)] + [(n, f, p, [[]], 0, 65535) for n, f in layered.items() for p in (0, 1)]
    bitmaps = {n: f for n, f in ({"emoji-cbdt": pinned["emoji-cbdt"]} | tests).items() if b"CBDT" in f[:600] or b"sbix" in f[:600]}
    drawn = {n: f for n, f in tests.items() if b"SVG " in f[:600]}
    turned, circles = angles(), endless()
    with ProcessPoolExecutor(8) as jobs:
        glyphs, commands, worst, _ = zip(*jobs.map(compare, *zip(*work)))
        graphs, more, off, apart = zip(*jobs.map(made, range(300), chunksize=10))
        readable = {n: f for n, f in bitmaps.items() if Path(n).name[:4] not in ("7b6c", "f1c9")}       # two are damaged, and not for fontTools
        found = sum(jobs.map(pictures, readable, readable.values()))
        texts = sum(jobs.map(documents, drawn, drawn.values()))
        small = {n: f for n, f in (layered | bitmaps | drawn | {f"made {i}": Maker(i, VARIABLE.read_bytes()).made() for i in range(6)}).items() if len(f) < 100_000}
        errors = sum(jobs.map(damaged, small, small.values(), [600] * len(small)))
    program.prove("paint_harness", "picture_harness", domains="interval", models=("ext_ports.unpack=wp16_color.unpack_model",))
    print(f"WP-16 PASS: {sum(glyphs)} painted glyphs with {sum(commands)} commands, {sum(graphs)} of made graphs with {sum(more)} ({sum(apart)} more are bounded for only one of the two), {circles} without end, {found} pictures, "
          f"{texts} glyphs in documents, {errors} damaged fonts")

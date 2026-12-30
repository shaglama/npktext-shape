#!/usr/bin/env python3
"""WP-08 and WP-09: metrics, names, kerning and characters (AT-SHP-07). On the pinned fonts, those of HarfBuzz's tests and those that its fuzzers found, the
glyph of every character and the advances, side bearings and kerning are HarfBuzz's; names, variation sequences and the numbers of the pinned fonts
are what fontTools reads. Character maps that are out of order, overlap or point outside of the table end every lookup."""

from concurrent.futures import ProcessPoolExecutor
import ctypes
import io
from pathlib import Path
import random
import struct

from suite import Program, harfbuzz
from assets import asset, lock
import numpy as np
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import cmap_format_13

LAST = 0x110000
GLYPHS, METRICS, NAMES, SELECTED, KERNED = range(5)
program = Program(Path(__file__).with_suffix(".npk"))
library = ctypes.CDLL(str(harfbuzz()))
for name in "hb_blob_create", "hb_face_create", "hb_font_create":
    getattr(library, name).restype = ctypes.c_void_p
rng = np.random.default_rng(9)


class Reference:
    """A font in HarfBuzz"""

    def __init__(self, data: bytes, index: int = 0):
        self.data = data
        blob = library.hb_blob_create(data, len(data), 0, None, None)
        self.face = ctypes.c_void_p(library.hb_face_create(ctypes.c_void_p(blob), index))
        self.font = ctypes.c_void_p(library.hb_font_create(self.face))
        self.glyphs = library.hb_face_get_glyph_count(self.face)

    def characters(self) -> np.ndarray:
        out = np.zeros(LAST, np.uint32)
        library.hbx_nominal_glyphs(self.font, out.ctypes.data_as(ctypes.c_void_p))
        return out

    def metrics(self, count: int) -> np.ndarray:
        out = np.zeros(2 * count, np.int32)
        library.hbx_metrics(self.font, count, out.ctypes.data_as(ctypes.c_void_p))
        return out

    def kerning(self, pairs: np.ndarray) -> np.ndarray:
        out = np.zeros(len(pairs), np.int32)
        library.hbx_kerning(self.font, pairs.ctypes.data_as(ctypes.c_void_p), len(pairs), out.ctypes.data_as(ctypes.c_void_p))
        return out


def fonts() -> tuple[dict[str, bytes], dict[str, bytes], dict[str, bytes]]:
    """The pinned ones, those of HarfBuzz's tests, and the hostile ones"""
    pinned = {name: path.read_bytes() for name in lock() if name not in ("harfbuzz", "shape", "hostile", "ucd")
              for path in asset(name).iterdir() if path.suffix in (".ttf", ".otf")}
    tests = {str(path): path.read_bytes() for path in sorted(asset("shape").rglob("*")) if path.suffix in (".ttf", ".otf", ".ttc")}
    hostile = {path.name: path.read_bytes() for path in sorted(asset("hostile").iterdir()) if path.is_file() and path.name[0] != "."}
    return pinned, tests, hostile


def against_harfbuzz(names: list[str], files: list[bytes]) -> tuple[int, int, int, list[str]]:
    """The number of fonts, of kerned pairs, of fonts that HarfBuzz can't use, and what this library doesn't open"""
    count, kerned, given_up, refused = 0, 0, 0, []
    if files:
        some = files
        chars = program.batch("cases", [(GLYPHS, 0, 0, f) for f in some])
        numbers = program.batch("cases", [(METRICS, 0, 0, f) for f in some])
        references = [Reference(f) for f in some]
        pairs = [rng.integers(0, max(1, r.glyphs), (3000, 2)).astype(np.uint32) for r in references]
        for f, p in zip(some, pairs):
            taken = [(a, b) for t in TTFont(io.BytesIO(f), fontNumber=0, lazy=True)["kern"].kernTables for a, b in list(t.kernTable)[:2000]] if has_pairs(f) else []
            if taken:
                order = TTFont(io.BytesIO(f), fontNumber=0, lazy=True).getReverseGlyphMap()
                p[:len(taken)] = [(order[a], order[b]) for a, b in taken][:len(p)]
        values = program.batch("cases", [(KERNED, 0, len(f), 0, f + p.tobytes()) for f, p in zip(some, pairs)])
        for name, reference, p, (n, *_, glyphs), (_, *_, metrics), (*_, kerning) in zip(names, references, pairs, chars, numbers, values):
            if n < 0:
                refused.append(name)
                continue
            want, have = reference.characters(), np.frombuffer(glyphs, np.uint32)
            assert n == reference.glyphs or not reference.glyphs, (name, n, reference.glyphs)
            if not reference.glyphs or (have.any() and not want.any()):     # HarfBuzz gives a whole table up where this library leaves a part of it out
                given_up += 1
                continue
            want[want >= n] = 0
            if "CMAPMac" in name:       # HarfBuzz looks characters above U+FFFF up in Mac Roman without their upper bits
                want[0x10000:] = 0
            wrong = np.flatnonzero(want != have)
            assert not len(wrong), (name, hex(wrong[0]), int(have[wrong[0]]), int(want[wrong[0]]))
            have = np.frombuffer(metrics, np.int32)[14:]
            wrong = np.flatnonzero(have != reference.metrics(n))
            assert not len(wrong), (name, "metrics", wrong[:4], have[wrong[:4]], reference.metrics(n)[wrong[:4]])
            want, have = reference.kerning(p), np.frombuffer(kerning, np.int32)
            assert np.array_equal(want, have), (name, "kern", np.flatnonzero(want != have)[:4])
            kerned += np.count_nonzero(want)
            count += 1
    return count, kerned, given_up, refused


def class_kerning() -> int:
    """Format 2, which HarfBuzz only reads while it shapes: next to a reader of its own"""
    data = (asset("shape") / "in-house/fonts/e39391c77a6321c2ac7a2d644de0396470cd4bfe.ttf").read_bytes()
    font = TTFont(io.BytesIO(data), lazy=True)
    table, glyphs = font.reader["kern"], font["maxp"].numGlyphs
    want = np.zeros((glyphs, glyphs), np.int32)
    at = 8
    for _ in range(struct.unpack_from(">I", table, 4)[0]):
        size, how, kind = struct.unpack_from(">IBB", table, at)
        if kind == 2 and not how & 0xE0:
            _, left, right, values = struct.unpack_from(">4H", table, at + 8)
            classes = []
            for where in left, right:
                first, n = struct.unpack_from(">2H", table, at + where)
                classes.append([struct.unpack_from(">H", table, at + where + 4 + 2 * (g - first))[0] if first <= g < first + n else 0 for g in range(glyphs)])
            for a, l in enumerate(classes[0]):
                for b, r in enumerate(classes[1]):
                    if l + r >= values:
                        want[a, b] += struct.unpack_from(">h", table, at + l + r)[0]
        at += size
    pairs = np.array([(a, b) for a in range(glyphs) for b in range(glyphs)], np.uint32)
    [(*_, found)] = program.batch("cases", [(KERNED, 0, len(data), 2, data + pairs.tobytes())], True)
    assert np.array_equal(np.frombuffer(found, np.int32), want.ravel()) and np.count_nonzero(want) > 20
    return len(pairs)


def has_pairs(file: bytes) -> bool:
    try:
        font = TTFont(io.BytesIO(file), fontNumber=0, lazy=True)
        return "kern" in font and all(hasattr(t, "kernTable") for t in font["kern"].kernTables)
    except Exception:       # not for fontTools
        return False


def many(jobs: ProcessPoolExecutor, all_fonts: dict[str, bytes], size: int) -> tuple[int, int, int, list[str]]:
    names, files = list(all_fonts), list(all_fonts.values())
    parts = [(names[i:i + size], files[i:i + size]) for i in range(0, len(files), size)]
    *counts, refused = zip(*jobs.map(against_harfbuzz, *zip(*parts)))
    return *map(sum, counts), sum(refused, [])


def utf16(data: bytes) -> str:
    return data.decode("utf-16-be", "replace") if len(data) % 2 == 0 else data[:-1].decode("utf-16-be", "replace")


def against_fonttools(name: str, data: bytes) -> tuple[int, int]:
    """Names, numbers and variation sequences. Returns how many of the first and the last there are."""
    font = TTFont(io.BytesIO(data), lazy=True)
    [(n, *_, metrics), (*_, names)] = program.batch("cases", [(METRICS, 0, 0, data), (NAMES, 0, 0, data)])
    head, hhea, os2, post, em = font["head"], font["hhea"], font["OS/2"], font["post"], font["head"].unitsPerEm
    typographic = os2.fsSelection & 128
    up, down, gap = (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) if typographic else (hhea.ascent, hhea.descent, hhea.lineGap)
    want = [em, up, down, gap, os2.sxHeight or em // 2, os2.sCapHeight or em * 2 // 3, post.underlinePosition, post.underlineThickness, os2.yStrikeoutPosition,
            os2.yStrikeoutSize, os2.usWeightClass, os2.usWidthClass, int(os2.fsSelection & 513 != 0), int(post.isFixedPitch != 0)]
    assert list(struct.unpack_from("<14i", metrics)) == want and n == font["maxp"].numGlyphs, (name, struct.unpack_from("<14i", metrics), want)
    advances = np.frombuffer(metrics, np.int32)[14:].reshape(n, 2)
    assert [tuple(row) for row in advances.tolist()] == [font["hmtx"][g] for g in font.getGlyphOrder()], name
    at, found = 0, 0
    records = font["name"].names
    for number in range(500):
        size = int.from_bytes(names[at:at + 4], "little")
        text = names[at + 4:at + 4 + size].decode()
        at += 4 + size
        these = [r for r in records if r.nameID == number]
        windows = [r for r in these if r.platformID == 3 and r.platEncID in (0, 1, 10)]
        best = [r for r in windows if r.langID == 0x409] or windows or [r for r in these if r.platformID == 0] or [r for r in these if r.platformID == 1]
        assert text == ((utf16(best[0].string) if best[0].platformID != 1 else best[0].string.decode("mac_roman")) if best else ""), (name, number, text)
        found += bool(best)
    [selectors] = [t for t in font["cmap"].tables if t.format == 14] or [None]
    if not selectors:
        return found, 0
    order, plain = font.getReverseGlyphMap(), font.getBestCmap()
    pairs = [(c, s, order[g or plain[c]]) for s, these in selectors.uvsDict.items() for c, g in these if g or c in plain]
    known = {(c, s) for c, s, _ in pairs}
    pairs += [(c, s, 0) for c in (0x30, 0x4E00, 0x10FFFF) for s in (0xFE00, 0xE0100, 0xE01EF, 0x20) if (c, s) not in known]
    asked = np.array(pairs, np.uint32)
    [(*_, glyphs)] = program.batch("cases", [(SELECTED, 0, len(data), data + asked[:, :2].tobytes())], True)
    assert np.array_equal(np.frombuffer(glyphs, np.uint32), asked[:, 2]), name
    return found, len(pairs)


def made_maps() -> int:
    """A font with format 13, and maps with errors in the places that count"""
    font = TTFont(io.BytesIO((asset("notosansnko") / "NotoSansNKo-Regular.ttf").read_bytes()), recalcBBoxes=False)
    names = font.getGlyphOrder()
    table = cmap_format_13(13)
    table.platformID, table.platEncID, table.language, table.reserved = 3, 10, 0, 0
    table.length = table.nGroups = 0
    table.cmap = {c: names[1 + c // 700 % 90] for c in [*range(32, 70_000), *range(0x10FF00, 0x110000)]}
    font["cmap"] = newTable("cmap")
    font["cmap"].tableVersion, font["cmap"].tables = 0, [table]
    out = io.BytesIO()
    font.save(out)
    [(n, *_, glyphs)] = program.batch("cases", [(GLYPHS, 0, 0, out.getvalue())])
    order = font.getReverseGlyphMap()
    want = np.zeros(LAST, np.uint32)
    want[list(table.cmap)] = [order[g] for g in table.cmap.values()]
    assert np.array_equal(np.frombuffer(glyphs, np.uint32), want)

    chance = random.Random(5)
    small = (asset("shape") / "in-house/fonts/27b2c982e9b2f1c44b2ca0aa5cb5abc830d5181b.ttf").read_bytes()
    cases = []
    for _ in range(150):
        kind = chance.choice((4, 4, 12, 13))
        if kind == 4:
            segments = chance.randrange(1, 9)
            values = sorted(chance.randrange(65536) for _ in range(2 * segments))
            if chance.random() < 0.5:
                chance.shuffle(values)
            offsets = [chance.choice((0, 0, 2 * chance.randrange(40), 65534, 32768, chance.randrange(65536))) for _ in range(segments)]
            body = struct.pack(f">{segments}HH{segments}H{segments}H{segments}H", *values[1::2], 0, *values[::2], *(chance.randrange(65536) for _ in range(segments)), *offsets)
            body += bytes(chance.randrange(8) for _ in range(chance.randrange(60)))
            table = struct.pack(">7H", 4, 14 + len(body) & 65535, 0, 2 * segments, 0, 0, 0) + body
        else:
            groups = [(a := chance.randrange(0x110000), a + chance.randrange(-50, 5000), chance.choice((1, 2, 0, 0xFFFFFFF0, chance.randrange(9)))) for _ in range(chance.randrange(1, 20))]
            if chance.random() < 0.5:
                groups.sort()
            table = struct.pack(">HHIII", kind, 0, 16 + 12 * len(groups), 0, len(groups)) + b"".join(struct.pack(">3I", a, max(0, b), g) for a, b, g in groups)
        cases.append(with_table(small, b"cmap", struct.pack(">HHHHI", 0, 1, 3, 10, 12) + table))
    for case, (n, *_, glyphs) in zip(cases, program.batch("cases", [(GLYPHS, 0, 0, f) for f in cases], True)):
        want = Reference(case).characters()
        want[want >= n] = 0
        assert np.array_equal(np.frombuffer(glyphs, np.uint32), want)
    return 1 + len(cases)


def with_table(font: bytes, tag: bytes, data: bytes) -> bytes:
    """The font with another table in place of the one with this tag"""
    [n] = struct.unpack_from(">H", font, 4)
    out = bytearray(font + bytes(-len(font) % 4))
    for i in range(n):
        if out[12 + 16 * i:16 + 16 * i] == tag:
            struct.pack_into(">II", out, 20 + 16 * i, len(out), len(data))
    return bytes(out + data)


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, hostile = fonts()
    classes = class_kerning()
    with ProcessPoolExecutor(8) as jobs:
        made = jobs.submit(made_maps)
        read = list(jobs.map(against_fonttools, pinned, pinned.values()))
        (count, _, up, refused), (more, kerned, up2, refused2), (hurt, _, up3, refused3) = (many(jobs, some, 20 if some is not pinned else 4) for some in (pinned, tests, hostile))
    assert not refused and not up and not up2 and {Path(name).name[:4] for name in refused2} == {"7fb6", "e4c0"}, (refused, up, up2, refused2)
    program.prove("metrics_harness", "names_harness", "cmap_harness", domains="interval")
    print(f"WP-09 PASS: {count} pinned fonts, {more} of HarfBuzz's tests and {hurt} hostile ones ({up3 + len(refused3)} more can't be used), {made.result()} made maps, "
          f"{sum(r[0] for r in read)} names, {sum(r[1] for r in read)} variation sequences, {kerned} + {classes} kerned pairs")

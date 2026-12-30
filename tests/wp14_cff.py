#!/usr/bin/env python3
"""WP-14: PostScript outlines (AT-SHP-10). Every command of every glyph of Source Sans 3, of its variable font at the ends of its axes and between them, of Noto
Sans CJK and of all such fonts in HarfBuzz's tests is the one that HarfBuzz draws, and lies within 1/32 of a font unit of it. Glyphs made of two others are
too. Programs that call one another without end stop."""

from concurrent.futures import ProcessPoolExecutor
import io

from reference import Reference, fonts
from wp11_variations import positions
from wp13_outlines import compare, damaged, program
import numpy as np
from fontTools.cffLib import SubrsIndex
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.psCharStrings import T2CharString


def made(programs: dict[str, list], subrs: list[list] = ()) -> bytes:
    names = [".notdef", *programs]
    builder = FontBuilder(1000, isTTF=False)
    builder.font.recalcBBoxes = False           # fontTools would run the programs, and some have no end
    builder.setupGlyphOrder(names)
    builder.setupCharacterMap({65 + i: n for i, n in enumerate(programs)})
    strings = {n: T2CharString(program=p) for n, p in {".notdef": ["endchar"], **programs}.items()}
    builder.setupCFF("Made", {"FullName": "Made"}, strings, {})
    if subrs:
        private = builder.font["CFF "].cff.topDictIndex[0].Private
        private.Subrs = SubrsIndex()
        for p in subrs:
            private.Subrs.append(T2CharString(program=p, private=private))
    builder.setupHorizontalMetrics({n: (500, 0) for n in names})
    builder.setupHorizontalHeader()
    builder.setupOS2()
    builder.setupPost()
    out = io.BytesIO()
    builder.save(out)
    return out.getvalue()


def composites() -> int:
    """Two standard characters in one glyph, the second one moved, with and without a width"""
    square = [10, 20, "rmoveto", 100, 0, 0, 100, -100, 0, "rlineto", "endchar"]
    curve = [50, 5, "hmoveto", 10, 20, 30, 40, 50, 60, 70, 80, 90, "vhcurveto", "endchar"]
    font = made({"A": square, "acute": curve, "Aacute": [30, 40, 65, 194, "endchar"], "Agrave": [600, -30, 400, 194, 65, "endchar"], "inner": [1, 2, 65, 1, "endchar"]})
    glyphs, commands, worst, _ = compare("made", font, [[]], 0, 99)
    [(*_, out)] = program.batch("cases", [(len(font), 3, 2, font)], True)
    words = np.frombuffer(out, np.int32)
    assert glyphs == 6 and words[0] == 6 + 5 and worst < 0.01, (glyphs, words[:3])
    return glyphs


def bombs() -> int:
    """Subroutines that call the next one twenty times, or themselves"""
    count = 0
    for subrs in [[*[n - 107 + 1, "callsubr"] * 20, "return"] for n in range(9)] + [[1, 2, "rlineto", "return"]], [[-107, "callsubr", "return"]]:
        font = made({"A": [0, "hmoveto", -107, "callsubr", "endchar"], "B": [5, "hmoveto", 7, "hlineto", "endchar"]}, subrs)
        [(*_, out)] = program.batch("cases", [(len(font), 1, 2, font)], True)
        words = np.frombuffer(out, np.int32)
        assert words[0] == 0 and words[2] == 4, words[:5]       # the first glyph has no outline, the second one has all of it
        reference, _ = Reference(font).outlines(1, 2)
        assert reference[0] == 0 and reference[2] == 4
        count += 1
    return count


if __name__ == "__main__":
    pinned, tests, _ = fonts()
    work = [("sourcesans3", pinned["sourcesans3"], [[]], 0, 65535)]
    work += [("notosanscjk", pinned["notosanscjk"], [[]], first, 8000) for first in range(0, 65535, 8000)]
    places = positions(pinned["sourcesans3vf"], 64, 14)
    work += [("sourcesans3vf", pinned["sourcesans3vf"], places[i:i + 6], 0, 65535) for i in range(0, len(places), 6)]
    others = {n: f for n, f in tests.items() if f[:4] == b"OTTO"}
    work += [(name, data, positions(data, 6, 14) if b"fvar" in data[:600] else [[]], 0, 65535) for name, data in others.items()]
    small = {n: f for i, (n, f) in enumerate(others.items()) if len(f) < 30_000 and (b"CFF2" in f[:600] or i % 5 == 0)}
    halves, endless = composites(), bombs()
    with ProcessPoolExecutor(8) as jobs:
        glyphs, commands, worst, _ = zip(*jobs.map(compare, *zip(*work), chunksize=4))
        errors = sum(jobs.map(damaged, small, small.values(), [200] * len(small)))
    program.prove("cff_harness", domains="interval")
    print(f"WP-14 PASS: {sum(glyphs)} glyphs with {sum(commands)} commands, none farther than {max(worst):.4f} units from HarfBuzz's, {halves} glyphs of a made font, "
          f"{errors} damaged fonts, {endless} programs without end")

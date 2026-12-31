#!/usr/bin/env python3
"""WP-31: what layout outside of this library needs (AT-SHP-26), by the one file that other repositories import. Whole tables of all fonts come out as they are in the file, read at once and in
pages, also from collections and web fonts; the boxes of all glyphs are HarfBuzz's; formulas in a font for mathematics are shaped as by HarfBuzz; and a tour through every
function ends without a trap for every font."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from assets import asset
from suite import ROOT, Program
from reference import Reference, fonts, tag
from wp05_directory import packed
from wp11_variations import positions, tables
from wp18_tables import usable
import wp26_shape
import numpy as np

program = Program(Path(__file__).with_suffix(".npk"))
CHANGED = {"woff": (b"head",), "woff2": (b"glyf", b"loca", b"hmtx", b"head", b"DSIG")}         # what these formats don't keep byte for byte


def case(data: bytes, place: list = (), face: int = 0, last: int = 0, more: bytes = b"") -> tuple:
    return len(data), len(place), face, last, data + b"".join(struct.pack("<Ii", *c) for c in place) + more


def whole_tables(name: str, data: bytes, own: bytes, face: int, changed: tuple = ()) -> int:
    """The tables of `own`, an SFNT file or a part of one, from `data`, which can be a web font"""
    at = struct.unpack_from(">I", own, 12 + 4 * face)[0] if own[:4] == b"ttcf" else 0
    rows = {own[r:r + 4]: struct.unpack_from(">2I", own, r + 8) for r in range(at + 12, at + 12 + 16 * int.from_bytes(own[at + 4:at + 6], "big"), 16)}
    asked = [t for t in rows if t not in changed] + [b"none"]
    want = b""
    for t in asked:
        start, size = rows.get(t, (0, -1))
        want += struct.pack("<i", size) + own[start:start + max(size, 0)]
    numbers = np.array([tag(t.decode("latin-1")) if t.isascii() else int.from_bytes(t, "big") for t in asked], np.uint32).tobytes()
    for page in 4096, 0:
        [(*_, out)] = program.batch("tables", [case(data, (), face, page, numbers)])
        assert out == want, f"{name}, face {face}: {len(out)} bytes of tables, not {len(want)}"
    return len(asked) - 1


def boxes(name: str, data: bytes) -> tuple[int, int, int]:
    """Glyphs whose boxes are compared, and numbers that are 1 beside HarfBuzz's. It measures the pictures of fonts that have them, and this library the outlines."""
    if {b"COLR", b"CBDT", b"sbix"} & set(tables(data)) or not {b"glyf", b"CFF ", b"CFF2"} & set(tables(data)):
        return 0, 0, 0
    count = int.from_bytes(data[tables(data)[b"maxp"][0] + 4:][:2], "big")
    total = np.zeros(3, int)
    for place in [[]] + (positions(data, 2, 31)[-3:] if b"fvar" in tables(data) else []):
        [(*_, out)] = program.batch("boxes", [case(data, place, 0, count)])
        far = np.abs(np.frombuffer(out, np.int32) - Reference(data, 0, place).boxes(count))
        assert len(far) == 4 * count and far.max() <= 1, (name, place, far.argmax() // 4, np.frombuffer(out, np.int32)[far.argmax() // 4 * 4:][:4], Reference(data, 0, place).boxes(count)[far.argmax() // 4 * 4:][:4])
        total += 1, count, np.count_nonzero(far)
    return tuple(total)


def tour(some: list[bytes]) -> int:
    return len(program.batch("tour", [case(f, (), 0, 40) for f in some], True))


def formulas(data: bytes) -> int:
    """Texts of letters and signs for mathematics, with the features for small sizes and for letters under accents"""
    texts = ["xyzfgABC", "\u2211\u222B\u2202\u221E", "\U0001D44E\U0001D44F\U0001D453\U0001D456\U0001D457", "i\u0302j\u0302\U0001D456\u0302", "\u2032\u2033+\u2212=\u2264(a)[b]", "\u03B1\u03B2\u03B3\u0393\u210E"]
    runs = []
    for t in texts:
        b = t.encode()
        for name, value in ("", 0), ("ssty", 1), ("ssty", 2), ("flac", 1), ("dtls", 1):
            asked = [tag(name), value, 0, 0xFFFFFFFF] if name else []
            runs.append([len(b), 0, len(b), 0, tag("Zmth"), 0, 0, 4, len(asked) // 4, 0, *asked, *np.frombuffer(b + bytes(-len(b) % 4), np.uint32).tolist()])
    words = np.array([v for r in runs for v in r], np.uint32)
    [(*_, out)] = wp26_shape.program.batch("runs", [(len(data), 0, 0, data + words.tobytes())])
    theirs = Reference(data).shaped(words)
    wp26_shape.judge("mathematics", [], runs, np.frombuffer(out, np.uint32), theirs, 0)
    assert len({Reference(data).shaped(np.array(r, np.uint32)).tobytes() for r in runs}) > len(texts) + 6         # the features do something
    return len(runs)


def readme() -> None:
    """The example of README.md, in a program that is checked out next to this repository, has the width that HarfBuzz gives"""
    [example] = re.findall(r"```nitpick\n(.*?)```", (ROOT / "README.md").read_text(), re.S)
    source = Path(__file__).with_suffix(".npk").read_text()
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        for name in "npktext-shape", "npktext-bidi", "npkcompress":
            (folder / name).symlink_to(ROOT if name == "npktext-shape" else ROOT.parent / name)
        (folder / "app/src").mkdir(parents=True)
        (folder / "app/src/example.npk").write_text("mod:example;\n\n" + example + """
use "../../npktext-shape/src/bin/files.npk".*;
func:main = int32(cstring[]:argv) {
    if (argv.len < 3i64) { exit 0i32; }
    FileBytes:file = raw load_file(raw arg(argv, 1i64));
    string:text = raw arg(argv, 2i64);
    int64:n = file.bytes.len;
    buffer:own = buffer_new(n);
    int64:i = 0i64;
    while (i < n) decreases (n - i) { own[i] = file.bytes[i]; i = i + 1i64; }
    Result<int64>:r = line_width(move(own), string_bytes(text));
    if (r.is_error) { exit 3i32; }
    exit (is (r.value == raw number(raw arg(argv, 3i64))) : 0i32 : 4i32);
};
""" + source[source.index("func:failsafe"):])
        subprocess.run([ROOT / "scripts/build.sh", "-o", folder / "out", folder / "app/src/example.npk"], check=True, stdout=subprocess.DEVNULL)
        text = "Shaping \u00e9l\u00e9gant, AV"
        b = text.encode()
        run = [len(b), 0, len(b), 0, tag("Latn"), 0, 0, 0, 1, 0, tag("smcp"), 1, 0, 0xFFFFFFFF, *np.frombuffer(b + bytes(-len(b) % 4), np.uint32).tolist()]
        rows = Reference(fonts()[0]["notosans"], 0, [(tag("wght"), 700 << 16)]).shaped(np.array(run, np.uint32))
        [font] = asset("notosans").glob("*.ttf")
        subprocess.run([folder / "out/example.O2", font, text, str(rows[2:].reshape(-1, 6)[:, 3].sum())], check=True)


if __name__ == "__main__":
    program.no_floats()
    readme()
    pinned, tests, hostile = fonts()
    single = {n: f for n, f in (pinned | tests).items() if f[:4] != b"ttcf"}
    jobs = [(n, f, f, 0, ()) for n, f in single.items() if usable(n, f)]
    collections = {str(p): p.read_bytes() for p in sorted(asset("shape").rglob("*.ttc"))}
    jobs += [(n, f, f, i, ()) for n, f in collections.items() for i in range(min(int.from_bytes(f[8:12], "big"), 4))]
    jobs += [(f"{n} as {kind}", packed(pinned[n], kind), pinned[n], 0, CHANGED[kind]) for n in ("notosans", "sourcesans3", "amiri") for kind in ("woff", "woff2")]
    whole = {n: f for n, f in single.items() if usable(n, f)}
    everything = [*pinned.values(), *tests.values(), *hostile.values()]
    with ProcessPoolExecutor(8) as pool:
        read = sum(pool.map(whole_tables, *zip(*jobs), chunksize=8))
        places, glyphs, beside = map(sum, zip(*pool.map(boxes, whole, whole.values(), chunksize=8)))
        toured = sum(pool.map(tour, [everything[i::32] for i in range(32)]))
    signs = formulas(pinned["notosansmath"])
    print(f"AT-SHP-26 PASS: {read:,} tables of {len(jobs)} fonts in pages and at once, the boxes of {glyphs:,} glyphs at {places} positions, {beside:,} numbers of them 1 beside HarfBuzz's, "
          f"{signs} formulas, and a tour through {toured} fonts")

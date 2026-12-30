#!/usr/bin/env python3
"""WP-04 and WP-05: numbers in tables, and font files (AT-SHP-05). SFNT files, collections, WOFF and WOFF2 give the tables that fontTools finds;
in WOFF2 the glyphs and metrics that are stored in another form are compared after parsing. Then every offset, length and count of small fonts gets
the values around its bound and the extreme ones, and nothing may trap or leave the file."""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import functools
import io
from pathlib import Path
import random
import struct
from types import SimpleNamespace

from suite import Program
from assets import asset
import brotli
from fontTools.ttLib import TTFont, woff2
from fontTools.ttLib.sfnt import SFNTReader

woff2.brotli = SimpleNamespace(**{**vars(brotli), "compress": functools.partial(brotli.compress, quality=4)})      # it takes 20 times as long at best
program = Program(Path(__file__).with_suffix(".npk"))
REFUSED, TOO_LARGE = -1, -2
MOST = 268435456


def font(name: str) -> bytes:
    [path] = [p for p in asset(name).iterdir() if p.suffix in (".ttf", ".otf")]
    return path.read_bytes()


def tables(file: bytes, index: int = -1) -> dict[str, bytes]:
    reader = SFNTReader(io.BytesIO(file), checkChecksums=0, fontNumber=index)
    return {str(tag): reader[tag] for tag in reader.keys()}


def packed(file: bytes, flavor: str, change=("glyf", "loca", "hmtx")) -> bytes:
    out = io.BytesIO()
    if flavor == "woff2":
        woff2.compress(io.BytesIO(file), out, transform_tables=set(change))
    else:
        f = TTFont(io.BytesIO(file), recalcBBoxes=False, recalcTimestamp=False)
        f.flavor = flavor
        f.save(out, reorderTables=None)
    return out.getvalue()


def same_outlines(ours: bytes, want: bytes) -> int:
    """The glyphs and the metrics of two SFNT files"""
    a, b = (TTFont(io.BytesIO(f), lazy=True, recalcBBoxes=False) for f in (ours, want))
    assert a["maxp"].numGlyphs == b["maxp"].numGlyphs and a["hmtx"].metrics == b["hmtx"].metrics
    names = b.getGlyphOrder()
    for x, y in zip(a.getGlyphOrder(), names):
        left, right = a["glyf"][x], b["glyf"][y]
        assert left == right, y
    return len(names)


def found(answer: tuple) -> dict[str, bytes]:
    """The tables in the file that the session keeps"""
    *_, directory, _, file = answer
    [n] = struct.unpack_from(">H", file, directory + 4)
    records = [struct.unpack_from(">4s3I", file, directory + 12 + 16 * i) for i in range(n)]
    return {tag.decode(): file[at:at + size] for tag, _, at, size in records}


def web_tables(file: bytes) -> dict[str, bytes]:
    reader = woff2.WOFF2Reader(io.BytesIO(file))
    return {str(tag): reader[tag] for tag in reader.keys()}


def long(v: int) -> bytes:
    """UIntBase128"""
    out = [v & 127]
    while v := v >> 7:
        out.append(v & 127 | 128)
    return bytes(reversed(out))


def short(v: int) -> bytes:
    """255UInt16"""
    return bytes([v]) if v < 253 else bytes([255, v - 253]) if v < 506 else bytes([253]) + struct.pack(">H", v)


class Web:
    """A WOFF2 file in parts, so that they can be damaged and put together again."""

    def __init__(self, file: bytes):
        reader = woff2.WOFF2Reader(io.BytesIO(file))
        self.flavor = file[4:8]
        self.tables = [[e.flags, str(tag).encode(), e.origLength, e.length if e.transformed else None] for tag, e in reader.tables.items()]
        self.bytes = reader.transformBuffer.getvalue()
        self.faces: list[tuple[bytes, list[int]]] = []

    def beside(self, other: "Web") -> "Web":
        """A collection of both. A table that both have in common, byte by byte, is there once."""
        n = len(self.tables)
        self.faces = [(self.flavor, list(range(n))), (other.flavor, [])]
        parts = {}
        at = 0
        for i, (flags, tag, size, changed) in enumerate(self.tables):
            stored = size if changed is None else changed
            if tag not in (b"glyf", b"loca", b"hmtx"):
                parts[tag, self.bytes[at:at + stored]] = i
            at += stored
        at = 0
        for flags, tag, size, changed in other.tables:
            stored = size if changed is None else changed
            data = other.bytes[at:at + stored]
            at += stored
            if (tag, data) not in parts:
                self.tables.append([flags, tag, size, changed])
                self.bytes += data
                parts[tag, data] = len(self.tables) - 1
            self.faces[1][1].append(parts[tag, data])
        self.flavor = b"ttcf"
        return self

    def file(self, count: int | None = None, packed_size: int | None = None) -> bytes:
        directory = b""
        for flags, tag, size, changed in self.tables:
            directory += bytes([flags]) + (tag if flags & 63 == 63 else b"") + long(size) + (b"" if changed is None else long(changed))
        if self.faces:
            directory += struct.pack(">I", 0x10000) + short(len(self.faces))
            for flavor, tables in self.faces:
                directory += short(len(tables)) + flavor + b"".join(map(short, tables))
        body = brotli.compress(self.bytes, quality=4)
        return struct.pack(">4s4sIHHIIHHIIIII", b"wOF2", self.flavor, 0, len(self.tables) if count is None else count, 0, len(self.bytes) * 2,
                           len(body) if packed_size is None else packed_size, 1, 0, 0, 0, 0, 0, 0) + directory + body


# --- Whole fonts -----------------------------------------------------------

def whole_fonts() -> str:
    plain = {name: font(name) for name in ("notosans", "amiri", "robotoflex", "sourcesans3", "sourcesans3vf", "emoji-cbdt", "emoji-colr", "notosansnko")}
    collection = (asset("shape") / "in-house/fonts/TTC.ttc").read_bytes()
    [faces] = struct.unpack_from(">I", collection, 8)
    # Each: an index, a file, the number of its faces, its tables, and for WOFF2 the font that it was made from
    rows = [(0, f, 1, tables(f), None) for f in plain.values()] + [(i, collection, faces, tables(collection, i), None) for i in range(faces)]
    packing = [(name, "woff2", ("glyf", "loca", "hmtx")) for name in ("notosans", "amiri", "robotoflex", "sourcesans3", "notosansnko")]
    packing += [("amiri", "woff2", ()), ("amiri", "woff2", ("glyf", "loca"))] + [(name, "woff", ()) for name in plain]
    with ProcessPoolExecutor(6) as jobs:
        for (name, flavor, _), file in zip(packing, jobs.map(packed, *zip(*((plain[name], *how) for name, *how in packing)))):
            rows.append((0, file, 1, web_tables(file) if flavor == "woff2" else tables(file), plain[name] if flavor == "woff2" else None))
        two = [next(f for (n, flavor, _), (_, f, *_) in zip(packing, rows[len(plain) + faces:]) if n == name and flavor == "woff2") for name in ("notosansnko", "amiri")]
        both = Web(two[0]).beside(Web(two[1])).file()
        rows += [(i, both, 2, web_tables(two[i]), plain[name]) for i, name in enumerate(("notosansnko", "amiri"))]
        answers = program.batch("open", [(index, MOST, 0, file) for index, file, *_ in rows])
        outlines = []
        for (_, _, count, want, source), answer in zip(rows, answers):
            have, head = found(answer), want["head"]
            assert answer[0] == struct.unpack_from(">H", want["maxp"], 4)[0] and answer[1] == struct.unpack_from(">H", head, 18)[0] and answer[3] == count, answer[:4]
            assert have.keys() == want.keys()
            other = {"glyf", "loca", "hmtx", "head"} if source else set()
            assert [tag for tag in want if tag not in other and have[tag] != want[tag]] == []
            if source:      # `head` is the same but for the sum of the file and the kind of `loca`
                assert have["head"][:8] + have["head"][12:50] + have["head"][52:] == head[:8] + head[12:50] + head[52:]
                if "glyf" in want:
                    outlines.append((single(have), source))
        glyphs = sum(jobs.map(same_outlines, *zip(*outlines)))
    # Every face that isn't there, and a limit that is one byte too low
    small = plain["notosansnko"]
    wrong = [((1, MOST, 0, small), REFUSED), ((-1, MOST, 0, small), REFUSED), ((faces, MOST, 0, collection), REFUSED), ((2, MOST, 0, both), REFUSED),
             ((0, len(small) - 1, 0, small), TOO_LARGE), ((0, 400000, 0, two[1]), TOO_LARGE), ((0, MOST, 0, b""), REFUSED), ((0, MOST, 0, b"wOF2"), REFUSED)]
    for answer, (_, want) in zip(program.batch("open", [case for case, _ in wrong], True), wrong):
        assert answer[0] == want, (answer[:4], want)
    return f"{len(rows)} faces, {glyphs} glyphs from WOFF2"


def single(parts: dict[str, bytes]) -> bytes:
    """An SFNT file of these tables"""
    out, body = struct.pack(">IHHHH", 0x10000, len(parts), 0, 0, 0), b""
    for tag, data in sorted(parts.items()):
        out += struct.pack(">4s3I", tag.encode(), 0, 12 + 16 * len(parts) + len(body), len(data))
        body += data + bytes(-len(data) % 4)
    return out + body


# --- Damaged fonts ---------------------------------------------------------

def around(bound: int, width: int) -> set[int]:
    return {v & (1 << 8 * width) - 1 for v in (0, 1, bound - 1, bound, bound + 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x7FFF, 0x8000)}


def with_field(file: bytes, at: int, width: int, v: int) -> bytes:
    return file[:at] + v.to_bytes(width, "big") + file[at + width:]


def expected(file: bytes, directory: int) -> bytes:
    """What table_of has to find for each record: the first with its tag, cut where the file ends"""
    n = min(1024, struct.unpack_from(">H", file, directory + 4)[0], (len(file) - directory - 12) // 16)
    first, out = {}, b""
    for i in range(n):
        tag, _, at, size = struct.unpack_from(">4s3I", file, directory + 12 + 16 * i)
        out += struct.pack("<2q", *first.setdefault(tag, (0, 0) if at >= len(file) else (at, min(size, len(file) - at))))
    return out


def usable(file: bytes, directory: int, ranges: bytes) -> bool:
    """`head` and `maxp` are there, and there are glyphs"""
    have = {}
    for i, (at, size) in enumerate(struct.iter_unpack("<2q", ranges)):
        have.setdefault(file[directory + 12 + 16 * i:][:4], (at, size))
    at, size = have.get(b"maxp", (0, 0))
    known = file[at:at + 4] == b"\0\0\x50\0" or (file[at:at + 2] == b"\0\1" and size >= 32)
    return have.get(b"head", (0, 0))[1] >= 54 and size >= 6 and known and file[at + 4:at + 6] != b"\0\0"


def damaged_directories(files: list[bytes], collection: bytes) -> int:
    cases = []
    for file in files:
        [n] = struct.unpack_from(">H", file, 4)
        cases += [with_field(file, 4, 2, v) for v in around(n, 2) | around((len(file) - 12) // 16, 2)]
        for i in range(n):
            record = 12 + 16 * i
            _, _, at, size = struct.unpack_from(">4s3I", file, record)
            cases += [with_field(file, record + 8, 4, v) for v in around(len(file), 4) | around(len(file) - size, 4)]
            cases += [with_field(file, record + 12, 4, v) for v in around(len(file) - at, 4)]
            cases.append(with_field(file, record, 4, int.from_bytes(file[12 + 16 * (i - 1) % n:][:4], "big")))      # a tag that is there twice
        cases += [file[:n] for n in range(0, len(file), 7)]
    answers = program.batch("open", [(0, MOST, 1, f) for f in cases], True)
    for file, (glyphs, _, directory, _, ranges) in zip(cases, answers):
        good = len(file) >= 12 and usable(file, 0, want := expected(file, 0))
        assert (glyphs, ranges) == ((glyphs, want) if good else (REFUSED, b"")) and glyphs != 0, (glyphs, directory)

    [faces] = struct.unpack_from(">I", collection, 8)
    more = [(face, with_field(collection, 8, 4, v)) for v in around(faces, 4) | around((len(collection) - 12) // 4, 4) for face in (0, 1, faces, 65535, 2**31 - 1)]
    more += [(face, with_field(collection, 12 + 4 * face, 4, v)) for face in range(faces) for v in around(len(collection), 4) | around(len(collection) - 12, 4)]
    for (face, file), (glyphs, _, directory, count, ranges) in zip(more, program.batch("open", [(face, MOST, 1, f) for face, f in more], True)):
        [said] = struct.unpack_from(">I", file, 8)
        assert count == min(said, 65535, (len(file) - 12) // 4)
        at = int.from_bytes(file[12 + 4 * face:][:4], "big") if face < said and 16 + 4 * face <= len(file) else len(file)
        good = file[at:at + 4] in (b"OTTO", b"true", b"typ1", b"\0\1\0\0") and usable(file, at, want := expected(file, at))
        assert (glyphs, ranges) == ((glyphs, want) if good else (REFUSED, b"")), (face, glyphs, directory)
    return len(cases) + len(more)


def damaged_webs(files: list[bytes]) -> int:
    """One field of a WOFF or a WOFF2 file"""
    count = 0
    for file in files:
        woff = packed(file, "woff")
        [n] = struct.unpack_from(">H", woff, 12)
        parts = tables(woff)
        cases = [(None, with_field(woff, 12, 2, v)) for v in around(n, 2) | around((len(woff) - 44) // 20, 2)]
        for i in range(n):
            tag, at, size, whole, _ = struct.unpack_from(">4s4I", woff, 44 + 20 * i)
            for field, bound in (4, len(woff)), (4, len(woff) - size), (8, len(woff) - at), (8, whole), (12, size), (12, MOST):
                cases += [(tag.decode(), with_field(woff, 44 + 20 * i + field, 4, v)) for v in around(bound, 4)]
        for (tag, _), answer in zip(cases, program.batch("open", [(0, MOST, 0, f) for _, f in cases], True)):
            if answer[0] >= 0 and tag:      # the other tables are as they were
                have = found(answer)
                assert have.keys() == parts.keys() and all(have[t] == parts[t] for t in parts if t != tag), tag
        count += len(cases)

        web = Web(packed(file, "woff2"))
        [whole] = program.batch("open", [(0, MOST, 0, web.file())])
        cases = [(False, web.file(count=v)) for v in around(len(web.tables), 2)]
        cases += [(False, web.file(packed_size=v)) for v in around(len(brotli.compress(web.bytes, quality=4)), 4) - {len(brotli.compress(web.bytes, quality=4))}]
        for i, (flags, tag, size, changed) in enumerate(web.tables):
            for k, bound in (2, size), (3, changed):
                for v in around(bound or 0, 4) if bound is not None else ():
                    web.tables[i][k] = v
                    cases.append((k == 2 and changed is not None, web.file()))
                    web.tables[i][k] = bound
            if tag == b"glyf":
                assert changed is not None
                at = sum(size if changed is None else changed for *_, size, changed in web.tables[:i])
                fields = [(at + 2, 2), (at + 4, 2), (at + 6, 2)] + [(at + 8 + 4 * j, 4) for j in range(7)]
                before = web.bytes
                for field, width in fields:
                    for v in around(int.from_bytes(before[field:field + width], "big"), width) | around(changed - 36, width):
                        web.bytes = with_field(before, field, width, v)
                        cases.append((False, web.file()))
                web.bytes = before
        for (needless, _), answer in zip(cases, program.batch("open", [(0, MOST, 0, f) for _, f in cases], True)):
            assert not needless or answer == whole      # the length of what is made anew doesn't matter
        count += len(cases)
    return count


def many_errors(seed: int, files: list[bytes], count: int) -> int:
    """Any bytes of any file, before it is packed where it is a packed one"""
    rng = random.Random(seed)
    webs = [Web(packed(f, "woff2")) for f in files]
    webs.append(Web(packed(files[0], "woff2")).beside(Web(packed(files[1], "woff2"))))
    woffs = [packed(f, "woff") for f in files]
    cases = []
    for _ in range(count):
        kind = rng.randrange(4)
        web = rng.choice(webs)
        old = bytearray(rng.choice(files) if kind == 0 else rng.choice(woffs) if kind == 1 else web.file() if kind == 2 else web.bytes)
        head = 12 + 16 * 12 if kind < 3 else len(old)
        for _ in range(rng.choice((1, 1, 2, 4))):
            at = rng.randrange(min(head, len(old))) if rng.random() < 0.7 else rng.randrange(len(old))
            old[at] = rng.choice((0, 1, 127, 128, 255, rng.randrange(256), old[at] ^ 1 << rng.randrange(8)))
        new = bytes(old)
        if kind == 3:
            before, web.bytes = web.bytes, new
            new = web.file()
            web.bytes = before
        cases.append((rng.randrange(3) if web.faces else 0, 1 << 24, 0, new))
    good = sum(answer[0] >= 0 for answer in program.batch("open", cases, True))
    assert good > count // 20
    return count


def small_fonts() -> list[bytes]:
    """Of HarfBuzz's tests: simple and composite glyphs, and instructions"""
    folder = asset("shape") / "in-house/fonts"
    names = "27b2c982e9b2f1c44b2ca0aa5cb5abc830d5181b", "738d9f3b8c2dfd03875bf35a61d28fd78faf17c8", "8454d22037f892e76614e1645d066689a0200e61"
    return [(folder / f"{name}.ttf").read_bytes() for name in names]


if __name__ == "__main__":
    program.no_floats()
    program.prove("reads_harness", "plain_harness", "woff_harness", "web_harness", domains="interval",
                  models=("directory_woff.room_for=wp05_directory.room_model", "ext_ports.unpack=wp05_directory.unpack_model",
                          "metrics_cmap.choose_cmap=wp05_directory.choice_model"))
    program.prove("room_harness", domains="interval")
    small = small_fonts()
    collection = b"ttcf" + struct.pack(">3I", 0x10000, 2, 20) + struct.pack(">I", 20 + len(small[0]))
    at = len(collection)
    for file in small[:2]:      # offsets of tables count from the beginning of the file
        n, body = struct.unpack_from(">H", file, 4)[0], bytearray(file)
        for i in range(n):
            [offset] = struct.unpack_from(">I", body, 12 + 16 * i + 8)
            struct.pack_into(">I", body, 12 + 16 * i + 8, offset + at)
        collection += body
        at += len(body)
    with ThreadPoolExecutor(2) as jobs:
        whole, fields = jobs.submit(whole_fonts), jobs.submit(damaged_directories, small, collection)
        whole, fields = whole.result(), fields.result()
    with ProcessPoolExecutor(6) as jobs:
        webs = [jobs.submit(damaged_webs, [file]) for file in small]
        rest = [jobs.submit(many_errors, seed, small, 5000) for seed in range(8)]
        fields += sum(job.result() for job in webs)
        errors = sum(job.result() for job in rest)
    print(f"WP-05 PASS: {whole}, {fields} damaged fields, {errors} files with errors")

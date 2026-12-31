"""HarfBuzz through ctypes, and the fonts that the drivers compare on."""

import ctypes
import struct

from assets import asset, lock
from suite import harfbuzz
import numpy as np

LAST = 0x110000
library = ctypes.CDLL(str(harfbuzz()))
for name in "hb_blob_create", "hb_face_create", "hb_font_create":
    getattr(library, name).restype = ctypes.c_void_p
library.hb_font_get_var_coords_normalized.restype = ctypes.POINTER(ctypes.c_int)


def pointer(values: np.ndarray) -> ctypes.c_void_p:
    return values.ctypes.data_as(ctypes.c_void_p)


def tag(name: str) -> int:
    return int.from_bytes(name.encode(), "big")


class Reference:
    """A font in HarfBuzz, at coordinates that are (tag, value in 16.16)"""

    def __init__(self, data: bytes, index: int = 0, coords: list[tuple[int, int]] = ()):
        self.data = data
        blob = library.hb_blob_create(data, len(data), 0, None, None)
        self.face = ctypes.c_void_p(library.hb_face_create(ctypes.c_void_p(blob), index))
        self.font = ctypes.c_void_p(library.hb_font_create(self.face))
        self.glyphs = library.hb_face_get_glyph_count(self.face)
        if coords:
            wanted = np.array([(t, v / 65536) for t, v in coords], np.dtype([("tag", np.uint32), ("value", np.float32)]))
            library.hb_font_set_variations(self.font, pointer(wanted), len(wanted))

    def __del__(self):
        library.hb_font_destroy(self.font)
        library.hb_face_destroy(self.face)

    def characters(self) -> np.ndarray:
        out = np.zeros(LAST, np.uint32)
        library.hbx_nominal_glyphs(self.font, pointer(out))
        return out

    def metrics(self, count: int) -> np.ndarray:
        """Advance and left side bearing of each glyph as `hmtx` has them"""
        out = np.zeros(2 * count, np.int32)
        library.hbx_metrics(self.font, count, pointer(out))
        return out

    def kerning(self, pairs: np.ndarray) -> np.ndarray:
        out = np.zeros(len(pairs), np.int32)
        library.hbx_kerning(self.font, pointer(pairs), len(pairs), pointer(out))
        return out

    def coords(self) -> list[int]:
        """In 2.14"""
        n = ctypes.c_uint()
        found = library.hb_font_get_var_coords_normalized(self.font, ctypes.byref(n))
        return found[:n.value]

    def advances(self) -> np.ndarray:
        """At the coordinates"""
        glyphs, out = np.arange(self.glyphs, dtype=np.uint32), np.zeros(self.glyphs, np.int32)
        library.hb_font_get_glyph_h_advances(self.font, len(glyphs), pointer(glyphs), 4, pointer(out), 4)
        return out

    def outlines(self, first: int, count: int) -> tuple[np.ndarray, np.ndarray]:
        """Of each glyph how many commands it has, a 0, and for each command its number (move, line, quadratic, cubic, close) and six coordinates;
        and of all these numbers what they are: 0 a count, 1 the 0, 2 the number of a command, 3 a coordinate"""
        room = 400 * count
        while True:
            out, kinds = np.zeros(room, np.float32), np.zeros(room, np.uint8)
            n = library.hbx_outlines(self.font, first, count, b"glyf" not in self.data[:600], pointer(out), pointer(kinds), room)
            if n <= room:
                return out[:n], kinds[:n]
            room = n

    def paint(self, glyph: int, palette: int = 0, text: int = 0x123456FF) -> np.ndarray:
        """Rows of fourteen numbers, see hbx_paint in hb_internals.cc. None for a glyph without colours"""
        room = 14 * 500
        while True:
            out = np.zeros(room)
            n = library.hbx_paint(self.font, glyph, palette, ctypes.c_uint32(text), pointer(out), room)
            if 14 * n <= room:
                return out[:14 * n].reshape(n, 14)
            room = 14 * n

    def metric(self, name: str) -> int | None:
        out = ctypes.c_int()
        return out.value if library.hb_ot_metrics_get_position(self.font, tag(name), ctypes.byref(out)) else None

    def words(self, door, *args) -> np.ndarray:
        """What a door says that takes a place for 32-bit numbers and their number at the end, and gives how many there are"""
        room = 1 << 20
        while True:
            out = np.zeros(room, np.uint32)
            n = door(self.font, *args, pointer(out), room)
            if n <= room:
                return out[:n]
            room = n

    def layout(self, questions: np.ndarray) -> np.ndarray:
        """See hbx_layout in hb_internals.cc"""
        return self.words(library.hbx_layout, pointer(questions), len(questions) // 5)

    def lookups(self, table: int, texts: np.ndarray) -> np.ndarray:
        """See hbx_lookups"""
        return self.words(library.hbx_lookups, table, pointer(texts), len(texts))

    def normalized(self, texts: np.ndarray) -> np.ndarray:
        """See hbx_normalize"""
        return self.words(library.hbx_normalize, pointer(texts), len(texts))

    def boxes(self, count: int) -> np.ndarray:
        """Left, bottom, right and top of each glyph"""
        out = np.zeros(4 * count, np.int32)
        library.hbx_boxes(self.font, count, pointer(out))
        return out

    def shaped(self, texts: np.ndarray) -> np.ndarray:
        """See hbx_shape"""
        return self.words(library.hbx_shape, pointer(texts), len(texts))


def fonts() -> tuple[dict[str, bytes], dict[str, bytes], dict[str, bytes]]:
    """The pinned ones, those of HarfBuzz's tests, and the hostile ones. Names are the same on every machine, since texts at random depend on them"""
    pinned = {name: path.read_bytes() for name in lock() if name not in ("harfbuzz", "shape", "hostile", "ucd")
              for path in asset(name).iterdir() if path.suffix in (".ttf", ".otf")}
    tests = {str(path.relative_to(asset("shape"))): path.read_bytes() for path in sorted(asset("shape").rglob("*")) if path.suffix in (".ttf", ".otf", ".ttc")}
    hostile = {path.name: path.read_bytes() for path in sorted(asset("hostile").iterdir()) if path.is_file() and path.name[0] != "."}
    return pinned, tests, hostile


def with_table(font: bytes, tag: bytes, data: bytes, without: tuple[bytes, ...] = ()) -> bytes:
    """The font with this table, in place of one with the same tag, and without some others"""
    [n] = struct.unpack_from(">H", font, 4)
    tables = {t: font[at:at + size] for t, _, at, size in struct.iter_unpack(">4s3I", font[12:12 + 16 * n]) if t not in without} | {tag: data}
    head, body = struct.pack(">4s4H", font[:4], len(tables), 0, 0, 0), b""
    for t in sorted(tables):
        head += struct.pack(">4s3I", t, 0, 12 + 16 * len(tables) + len(body), len(tables[t]))
        body += tables[t] + bytes(-len(tables[t]) % 4)
    return head + body

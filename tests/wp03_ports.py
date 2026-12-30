#!/usr/bin/env python3
"""WP-03: what comes from npkcompress and npktext-bidi (part of AT-SHP-04). Streams of zlib, gzip and Brotli give their bytes back, only when they
have the promised length, and brackets have the mirror images that HarfBuzz gives them."""

import ctypes
import gzip
from pathlib import Path
import re
import struct
import zlib

from suite import ROOT, Program, harfbuzz
import brotli
import numpy as np

rng = np.random.default_rng(3)
program = Program(Path(__file__).with_suffix(".npk"))
program.no_floats()
packers = zlib.compress, gzip.compress, brotli.compress
texts = [b"", b"x", b"npk " * 9000, rng.bytes(5000), rng.integers(0, 4, 200_000, np.uint8).tobytes()]
cases, wants = [], []
for how, pack in enumerate(packers):
    for text in texts:
        packed = pack(text)
        cases += [(how, len(text), packed), (how, len(text) + 1, packed), (how, max(0, len(text) - 1), packed), (how, len(text), packed[:-1]), (how, len(text), b"")]
        wants += [text, None, None if text else text, None, None]
for case, want, (good, *_, out) in zip(cases, wants, program.batch("unpack", cases, True)):
    assert (good == 1) == (want is not None) and (want is None or out == want), (case[:2], good)

library = ctypes.CDLL(str(harfbuzz()))
library.hb_unicode_funcs_get_default.restype = ctypes.c_void_p
library.hb_unicode_mirroring.argtypes = [ctypes.c_void_p, ctypes.c_uint]
funcs = library.hb_unicode_funcs_get_default()
[(count, *_, pairs)] = program.batch("mirror", [(b"",)], True)
ours = dict(struct.iter_unpack("<2I", pairs))
theirs = {cp: m for cp in range(0x110000) if (m := library.hb_unicode_mirroring(funcs, cp)) != cp}
assert ours == theirs and len(ours) == count > 400, (len(ours), len(theirs))

# No other file imports a repository
for path in (ROOT / "src").rglob("*.npk"):
    assert path.name == "ext_ports.npk" or not re.search(r'use "(\.\./)+npk', path.read_text()), path
print(f"WP-03 PASS: {len(cases)} streams, and {count} characters with a mirror image")

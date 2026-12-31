#!/usr/bin/env python3
"""AT-SHP-23: every line of every .tests file of HarfBuzz 15.2.0, its own, those of the OpenType test suite (aots) and Unicode's text rendering tests, goes through
npk_hb_shape, and the text that comes out has to be the one that the line expects. What isn't for this library is excluded by the rules of
harfbuzz_exclusions.txt. Some lines that ask for flags expect the text without those that HarfBuzz forgets (HARFBUZZ_ERRORS in suite.py): there it has to be what
HarfBuzz says when that is mended. --show N prints N lines that differ."""

import argparse
from array import array
from collections import Counter
import ctypes
from pathlib import Path
import re
import shlex
import tempfile

from assets import asset
from suite import ROOT, Program
from reference import Reference, library
from wp11_variations import tables
from wp26_shape import kern_programs

library.hb_font_glyph_to_string.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint]
library.hb_buffer_create.restype = ctypes.c_void_p
for name, kinds in {"hb_buffer_destroy": "p", "hb_buffer_add_utf32": "psiui", "hb_buffer_set_flags": "pu", "hb_buffer_set_cluster_level": "pu", "hb_buffer_guess_segment_properties": "p", "hb_shape": "pppu",
                    "hb_buffer_serialize_glyphs": "puuBuPpuu"}.items():
    getattr(library, name).argtypes = [{"p": ctypes.c_void_p, "s": ctypes.c_char_p, "i": ctypes.c_int, "u": ctypes.c_uint, "B": ctypes.c_char_p, "P": ctypes.c_void_p}[k] for k in kinds]
FLAGS = {"--shapers=ot", "--font-funcs=ot", "--show-flags", "--unsafe-to-concat", "--safe-to-insert-tatweel"}
UNSEEN = "--remove-default-ignorables"
GLYPH = re.compile(r"(?<=[\[|])\d+(?=[=@+|\]#<])")


class Fonts:
    def __init__(self):
        self.kept: dict[tuple[Path, int], tuple[set[bytes], Reference | None]] = {}

    def get(self, path: Path, number: int) -> tuple[set[bytes], Reference | None]:
        if (path, number) not in self.kept:
            data = path.read_bytes()
            if data[:4] in (b"ttcf", b"wOFF", b"wOF2"):
                self.kept[path, number] = set(), Reference(data, number) if data[:4] == b"ttcf" else None
            else:
                self.kept[path, number] = set(tables(data)) | ({b"kern-programs"} if kern_programs(data) else set()), Reference(data)
        return self.kept[path, number]


def allows(directive: tuple[bool, list[str]] | None, what: str) -> bool:
    return directive is None or (what in directive[1]) != directive[0]


def lines(folder: Path) -> list[tuple[Path, str]]:
    """The lines that are for HarfBuzz's own shaper and its own way to read fonts, with their file. A directive holds for all that follows it. Some files HarfBuzz doesn't
    pass itself, and has them on a list."""
    out = []
    failing = {(path.parent / line).resolve() for path in folder.rglob("DISABLED") for line in path.read_text().splitlines() if line and line[0] != "#"}
    for path in sorted(set(folder.rglob("*.tests")) - failing):
        directives: dict[str, tuple[bool, list[str]]] = {}
        for line in path.read_text().splitlines():
            if line.startswith("@"):
                name, values = line.split("#")[0].strip()[1:].split("=")
                directives[name.rstrip("-").rstrip("s")] = name.endswith("-"), values.split(",")
            elif line and line[0] != "#" and allows(directives.get("shaper"), "ot") and allows(directives.get("font-func"), "ot") and allows(directives.get("face-loader"), "ot"):
                out.append((path, line))
    return out


def rules() -> list[tuple[str, str]]:
    text = Path(__file__).with_name("harfbuzz_exclusions.txt").read_text()
    return [tuple(line.split("\t")) for line in text.splitlines() if line and line[0] != "#"]


def excluded(options: str, font: Path, have: set[bytes]) -> str | None:
    for reason, rule in rules():
        kind, _, rest = rule.partition(" ")
        rest, _, also = rest.partition(" & ")
        if also and not re.search(also, options):
            continue
        if (any(t.encode() in have for t in rest.split()) if kind == "table" else re.search(rest, font.name) if kind == "font" else re.search(rule, options)):
            return reason
    return None


def named(text: str, font: Reference) -> str:
    """With the names of glyphs instead of their numbers"""
    def name(m: re.Match) -> str:
        buffer = ctypes.create_string_buffer(64)
        library.hb_font_glyph_to_string(font.font, int(m[0]), buffer, 64)
        return buffer.value.decode()
    return GLYPH.sub(name, text)


def mended(font: Reference | None, options: str, unicodes: str) -> str | None:
    """What the line gives with the HarfBuzz of suite.py, if it asks for all flags and at most a cluster level or one thing about characters that aren't seen"""
    level = re.search(r"--cluster-level=(\d)", options)
    if font is None or set(options.split()) - {level and level[0], UNSEEN} != FLAGS:
        return None
    characters = [int(u[2:], 16) for u in unicodes.split(",")]
    buffer, text = library.hb_buffer_create(), ctypes.create_string_buffer(65536)
    library.hb_buffer_add_utf32(buffer, array("I", characters).tobytes(), len(characters), 0, len(characters))
    library.hb_buffer_set_flags(buffer, 0x40 | 0x80 | (0x08 if UNSEEN in options else 0))
    library.hb_buffer_set_cluster_level(buffer, int(level[1]) if level else 0)
    library.hb_buffer_guess_segment_properties(buffer)
    library.hb_shape(font.font, buffer, None, 0)
    library.hb_buffer_serialize_glyphs(buffer, 0, 0xFFFFFFFF, text, len(text), None, font.font, int.from_bytes(b"TEXT", "big"), 0x10)
    library.hb_buffer_destroy(buffer)
    return text.value.decode()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", type=int, default=0)
    parser.add_argument("--only", default="", help="a part of the names of the .tests files")
    parser.add_argument("--least", type=float, default=99.5, help="percent of the lines that have to be right")
    args = parser.parse_args()
    program, fonts = Program(ROOT / "src/bin/npk_hb_shape.npk"), Fonts()
    asked, out = [], Counter()
    for path, line in lines(asset("shape")):
        font, options, unicodes, expected = line.split(";", 3)
        file = (path.parent / font).resolve()
        if args.only not in path.name:
            continue
        if not file.is_file():
            out["a font of an operating system"] += 1
            continue
        number = re.search(r"--face-index[= ](\d+)", options)
        have, reference = fonts.get(file, int(number[1]) if number else 0)
        reason = excluded(options, file, have)
        if reason:
            out[reason] += 1
        else:
            asked.append((path, file, reference, options, unicodes, expected))
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as batch:
        batch.write("".join(f"{file};{options};{unicodes}\n" for _, file, _, options, unicodes, _ in asked))
        batch.flush()
        answers = program.both("--batch", batch.name).decode().splitlines()
    assert len(answers) == len(asked)
    wrong, forgotten = Counter(), 0
    for (path, file, reference, options, unicodes, expected), answer in zip(asked, answers):
        text = answer if "--no-glyph-names" in shlex.split(options) or reference is None else named(answer, reference)
        if text != expected and text == mended(reference, options, unicodes):
            forgotten += 1
        elif text != expected and expected != "*":
            wrong[path.name] += 1
            if sum(wrong.values()) <= args.show:
                print(f"{path.name}: {file.name};{options};{unicodes}\n    here     {text}\n    HarfBuzz {expected}")
    right = len(asked) - sum(wrong.values())
    print(f"excluded: {', '.join(f'{n} for {r}' for r, n in out.most_common())}")
    if wrong:
        print(f"different: {dict(wrong.most_common(30))}")
    share = 100 * right / max(len(asked), 1)
    assert share >= args.least, f"{right} of {len(asked)} lines are right, {share:.2f} %"
    print(f"AT-SHP-23 PASS: {right:,} of {len(asked):,} lines of HarfBuzz's tests ({share:.2f} %) give the expected text, {forgotten} of them with flags that HarfBuzz forgets")


if __name__ == "__main__":
    main()

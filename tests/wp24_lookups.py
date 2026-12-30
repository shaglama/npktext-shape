#!/usr/bin/env python3
"""WP-19 to WP-24: the lookups of `GSUB` and `GPOS` (AT-SHP-13 to 16). HarfBuzz and this library apply the same lookups to the same texts of glyphs, and glyphs, clusters,
masks with the flags for breaking, what a glyph knows of its ligature, advances and offsets have to be the same. The texts are made from the rules of a lookup of a
font, with marks, joiners and other glyphs between; glyphs know at random which features they have, their syllable, and an older ligature; one to five lookups follow one
another. Then fonts that want to be endless."""

from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import io
from pathlib import Path
import random
import struct
import sys

from suite import Program
from reference import Reference, fonts, with_table
from wp11_variations import positions, tables
from wp18_tables import joined, made_classes, made_coverage, made_gdef, pointers, usable
import numpy as np
from fontTools.ttLib import TTFont

program = Program(Path(__file__).with_suffix(".npk"))
FORMAT, OTHER, UPPER, SPACING, MARK = 1, 7, 9, 10, 12
IGNORABLE, HIDDEN, ZWJ, ZWNJ = 32, 64, 256, 512
KINDS = [OTHER] * 24 + [UPPER] * 6 + [SPACING, MARK, MARK | 230 << 8, MARK | 9 << 8, FORMAT | IGNORABLE | ZWJ, FORMAT | IGNORABLE | ZWNJ, FORMAT | IGNORABLE,
                                      MARK | IGNORABLE | HIDDEN, OTHER | IGNORABLE | HIDDEN]


class Rules:
    """Gives pieces of text for which a lookup of a font has a rule"""

    def __init__(self, font: TTFont, tag: str, chance: random.Random):
        self.chance, self.positioning = chance, tag == "GPOS"
        self.number = font.getReverseGlyphMap()
        self.count = font["maxp"].numGlyphs
        found = font[tag].table.LookupList if tag in font else None
        self.lookups = found.Lookup if found else []
        self.classes: dict[int, dict[int, list[int]]] = {}
        classes = font["GDEF"].table.GlyphClassDef if "GDEF" in font else None
        self.marks = [self.number[g] for g, c in classes.classDefs.items() if c == 3 and g in self.number] if classes else []

    def pick(self, names: list[str]) -> int:
        return self.number.get(self.chance.choice(names), 0) if names else 0

    def of(self, coverage) -> int:
        return self.pick(coverage.glyphs) if coverage else 0

    def of_class(self, classes, k: int) -> int:
        """A glyph of a class. Of class 0 are most glyphs"""
        if id(classes) not in self.classes:
            sorted_out = defaultdict(list)
            for name, c in (classes.classDefs if classes else {}).items():
                sorted_out[c].append(self.number.get(name, 0))
            self.classes[id(classes)] = sorted_out
        have = self.classes[id(classes)].get(k)
        return self.chance.choice(have) if have else self.chance.randrange(self.count)

    def piece(self, lookup) -> list[int]:
        """Empty when there is nothing to make one of"""
        t = self.chance.choice(lookup.SubTable) if lookup.SubTable else None
        if t is None:
            return []
        if t.LookupType == (9 if self.positioning else 7):
            t = t.ExtSubTable
        kind = t.LookupType + (100 if self.positioning else 0)
        if kind in (1, 2, 3):
            return [self.pick(list(t.mapping if kind != 3 else t.alternates))]
        if kind == 4:
            first = self.chance.choice(list(t.ligatures)) if t.ligatures else None
            lig = self.chance.choice(t.ligatures[first]) if first and t.ligatures[first] else None
            return [self.number.get(g, 0) for g in (first, *lig.Component)] if lig else []
        if kind == 8:
            return [*map(self.of, reversed(t.BacktrackCoverage)), self.of(t.Coverage), *map(self.of, t.LookAheadCoverage)]
        if kind in (5, 107):
            return self.around(t, False)
        if kind in (6, 108):
            return self.around(t, True)
        if kind == 101:
            return [self.of(t.Coverage)]
        if kind == 102:
            i = self.chance.randrange(len(t.Coverage.glyphs)) if t.Coverage.glyphs else 0
            if t.Format == 1:
                records = t.PairSet[i].PairValueRecord if i < len(t.PairSet) else []
                return [self.number.get(t.Coverage.glyphs[i], 0), self.pick([r.SecondGlyph for r in records])] if records else []
            return [self.of(t.Coverage), self.of_class(t.ClassDef2, self.chance.randrange(max(t.Class2Count, 1)))]
        if kind == 103:
            return [self.of(t.Coverage) for _ in range(self.chance.randrange(2, 5))]
        if kind == 104:
            return [self.of(t.BaseCoverage), *(self.of(t.MarkCoverage) for _ in range(self.chance.randrange(1, 4)))]
        if kind == 105:
            return [self.of(t.LigatureCoverage), *(self.of(t.MarkCoverage) for _ in range(self.chance.randrange(1, 4)))]
        if kind == 106:
            return [self.chance.randrange(self.count), self.of(t.Mark2Coverage), self.of(t.Mark1Coverage)]
        return []

    def around(self, t, chain: bool) -> list[int]:
        if t.Format == 3:
            if chain:
                return [*map(self.of, reversed(t.BacktrackCoverage)), *map(self.of, t.InputCoverage), *map(self.of, t.LookAheadCoverage)]
            return [*map(self.of, t.Coverage)]
        first = self.of(t.Coverage)
        name = ("Chain" if chain else "") + ("Pos" if self.positioning else "Sub")
        if t.Format == 1:
            i = [self.number.get(g, 0) for g in t.Coverage.glyphs].index(first) if t.Coverage.glyphs else 0
            sets = getattr(t, name + "RuleSet")
            rules = getattr(sets[i], name + "Rule") if i < len(sets) and sets[i] else []
            before = inside = after = lambda g: self.number.get(g, 0)
        else:
            input_classes = t.InputClassDef if chain else t.ClassDef
            names = {g: self.number.get(g, 0) for g in t.Coverage.glyphs}
            k = input_classes.classDefs.get(next((g for g, n in names.items() if n == first), None), 0)
            sets = getattr(t, name + "ClassSet")
            rules = getattr(sets[k], name + "ClassRule") if k < len(sets) and sets[k] else []
            before = lambda c: self.of_class(t.BacktrackClassDef, c)
            inside = lambda c: self.of_class(input_classes, c)
            after = lambda c: self.of_class(t.LookAheadClassDef, c)
        if not rules:
            return [first]
        rule = self.chance.choice(rules)
        parts = lambda *names: next((getattr(rule, n) for n in names if hasattr(rule, n)), [])
        return [*map(before, reversed(parts("Backtrack")) if chain else []), first, *map(inside, parts("Input", "Class")), *map(after, parts("LookAhead") if chain else [])]


# --- Made fonts with lookups of all kinds, for a few glyphs, so that rules meet often ---------------------------------------------------------

FEW = 14


class Maker:
    def __init__(self, seed: str, positioning: bool):
        self.chance, self.positioning = random.Random(seed), positioning
        self.count = self.chance.randrange(1, 12)

    def some(self, least: int = 1, most: int = 8) -> list[int]:
        return sorted(self.chance.sample(range(FEW), self.chance.randrange(least, most + 1)))

    def coverage(self) -> bytes:
        return made_coverage(self.chance, self.some())

    def classes(self) -> bytes:
        return made_classes(self.chance, FEW, 4)

    def glyphs(self, least: int, most: int, below: int = FEW) -> bytes:
        some = [self.chance.randrange(below) for _ in range(self.chance.randrange(least, most + 1))]
        return struct.pack(f">{len(some)}H", *some)

    def records(self, own: int, inputs: int) -> tuple[int, bytes]:
        """Mostly for later lookups. Those that call themselves don't come to an end"""
        out = [(self.chance.randrange(inputs + (self.chance.random() < 0.1)), self.chance.randrange(own + 1, self.count + 1) if self.chance.random() < 0.98 else self.chance.randrange(self.count))
               for _ in range(self.chance.randrange(4))]
        return len(out), b"".join(struct.pack(">2H", *r) for r in out)

    def rule(self, own: int, chain: bool, below: int) -> bytes:
        inputs = self.glyphs(0, 3, below)
        n = len(inputs) // 2 + 1
        count, records = self.records(own, n)
        if not chain:
            return struct.pack(">2H", n, count) + inputs + records
        before, after = self.glyphs(0, 2, below), self.glyphs(0, 2, below)
        return (struct.pack(">H", len(before) // 2) + before + struct.pack(">H", n) + inputs + struct.pack(">H", len(after) // 2) + after
                + struct.pack(">H", count) + records)

    def rules(self, own: int, chain: bool, below: int) -> bytes | None:
        if self.chance.random() < 0.1:
            return None
        rules = [self.rule(own, chain, below) for _ in range(self.chance.choice((1, 2, 3, 6, 9)))]
        return pointers(struct.pack(">H", len(rules)), 2, rules)

    def around(self, own: int, chain: bool) -> bytes:
        form = self.chance.randrange(1, 4)
        if form == 1:
            glyphs = self.some()
            sets = [self.rules(own, chain, FEW) for _ in glyphs]
            return joined(pointers(struct.pack(">3H", 1, 0, len(sets)), 2, sets), [(2, 2, made_coverage(self.chance, glyphs))])
        if form == 2:
            classes = 3 if chain else 1
            sets = [self.rules(own, chain, 4) for _ in range(4)]
            return joined(pointers(struct.pack(f">{3 + classes}H", 2, *[0] * (classes + 1), 4), 2, sets), [
                (2, 2, self.coverage()), *((4 + 2 * i, 2, self.classes()) for i in range(classes))])
        inputs = self.chance.randrange(1, 4)
        count, records = self.records(own, inputs)
        if not chain:
            return joined(struct.pack(">3H", 3, inputs, count) + bytes(2 * inputs) + records, [(6 + 2 * i, 2, self.coverage()) for i in range(inputs)])
        out, parts = struct.pack(">H", 3), []
        for n in self.chance.randrange(3), inputs, self.chance.randrange(3):
            out += struct.pack(">H", n)
            parts += [(len(out) + 2 * i, 2, self.coverage()) for i in range(n)]
            out += bytes(2 * n)
        return joined(out + struct.pack(">H", count) + records, parts)

    def replacing(self, kind: int, own: int) -> bytes:
        glyphs, cover = self.some(), made_coverage
        if kind == 1 and self.chance.random() < 0.5:
            return joined(struct.pack(">2Hh", 1, 0, self.chance.randint(-4, 4)), [(2, 2, cover(self.chance, glyphs))])
        if kind == 1:
            return joined(struct.pack(">3H", 2, 0, len(glyphs)) + self.glyphs(len(glyphs), len(glyphs)), [(2, 2, cover(self.chance, glyphs))])
        if kind in (2, 3):
            sets = [self.glyphs(0, 4) for _ in glyphs]
            return joined(pointers(struct.pack(">3H", 1, 0, len(sets)), 2, [struct.pack(">H", len(s) // 2) + s for s in sets]), [(2, 2, cover(self.chance, glyphs))])
        if kind == 4:
            def ligature() -> bytes:
                parts = self.glyphs(0, 3)
                return struct.pack(">2H", self.chance.randrange(FEW), len(parts) // 2 + 1) + parts
            sets = [[ligature() for _ in range(self.chance.randrange(1, 5))] for _ in glyphs]
            return joined(pointers(struct.pack(">3H", 1, 0, len(sets)), 2, [pointers(struct.pack(">H", len(s)), 2, s) for s in sets]), [(2, 2, cover(self.chance, glyphs))])
        before, after = self.chance.randrange(3), self.chance.randrange(3)
        return joined(struct.pack(">3H", 1, 0, before) + bytes(2 * before) + struct.pack(">H", after) + bytes(2 * after) + struct.pack(">H", len(glyphs)) + self.glyphs(len(glyphs), len(glyphs)), [
            (2, 2, cover(self.chance, glyphs)), *((6 + 2 * i, 2, self.coverage()) for i in range(before)), *((8 + 2 * (before + i), 2, self.coverage()) for i in range(after))])

    def device(self) -> bytes | None:
        kind = self.chance.randrange(4)
        return None if kind == 0 else struct.pack(">4H", 9, 12, 1, 0x5500) if kind == 1 else struct.pack(">3H", 0, self.chance.randrange(9), 0x8000)

    def value(self, form: int, at: int) -> tuple[bytes, list]:
        """And its parts, when it is at this place of a table"""
        out, parts = b"", []
        for bit in range(8):
            if form >> bit & 1:
                if bit > 3:
                    parts.append((at + len(out), 2, self.device()))
                out += struct.pack(">h", self.chance.choice((0, 0, 100, -70, self.chance.randint(-900, 900))) if bit < 4 else 0)
        return out, parts

    def values(self, head: bytes, forms: list[int], rows: list[bytes]) -> bytes:
        """The head, and rows of something and a value for each of the forms"""
        parts = []
        for row in rows:
            head += row
            for form in forms:
                value, more = self.value(form, len(head))
                head, parts = head + value, parts + more
        return joined(head, parts)

    def anchor(self) -> bytes | None:
        kind, x, y = self.chance.randrange(4), self.chance.randint(-900, 900), self.chance.randint(-900, 900)
        if kind == 0:
            return None
        if kind == 3:
            return joined(struct.pack(">HhhHH", 3, x, y, 0, 0), [(6, 2, self.device()), (8, 2, self.device())])
        return struct.pack(">Hhh", 1, x, y) if kind == 1 else struct.pack(">HhhH", 2, x, y, 1)

    def moving(self, kind: int, own: int) -> bytes:
        glyphs, form = self.some(), self.chance.choice((4, 4, 1, 0x44, 0x55, self.chance.randrange(256)))
        cover = (2, 2, made_coverage(self.chance, glyphs))
        if kind == 1:
            one = self.chance.random() < 0.5
            return joined(self.values(struct.pack(">3H", 1, 0, form) if one else struct.pack(">4H", 2, 0, form, len(glyphs)), [form], [b""] * (1 if one else len(glyphs))), [cover])
        if kind == 2:
            forms = [form, self.chance.choice((0, 0, 0, 1, 0x44, 0x37))]
            if self.chance.random() < 0.5:
                seconds = [self.some(1, 5) for _ in glyphs]
                sets = [self.values(struct.pack(">H", len(s)), forms, [struct.pack(">H", g) for g in s]) for s in seconds]
                return joined(pointers(struct.pack(">5H", 1, 0, *forms, len(sets)), 2, sets), [cover])
            return joined(self.values(struct.pack(">8H", 2, 0, *forms, 0, 0, 4, 3), forms, [b""] * 12), [cover, (8, 2, self.classes()), (10, 2, self.classes())])
        if kind == 3:
            return joined(pointers(struct.pack(">3H", 1, 0, len(glyphs)), 2, [self.anchor() for _ in range(2 * len(glyphs))]), [cover])
        others, classes = self.some(), self.chance.randrange(1, 4)
        marks = joined(struct.pack(">H", len(glyphs)) + b"".join(struct.pack(">2H", self.chance.randrange(classes), 0) for _ in glyphs), [
            (4 + 4 * i, 2, self.anchor()) for i in range(len(glyphs))])
        matrix = lambda rows: pointers(struct.pack(">H", rows), 2, [self.anchor() for _ in range(rows * classes)])
        bases = pointers(struct.pack(">H", len(others)), 2, [matrix(self.chance.randrange(4)) for _ in others]) if kind == 5 else matrix(len(others))
        return joined(struct.pack(">6H", 1, 0, 0, classes, 0, 0), [cover, (4, 2, made_coverage(self.chance, others)), (8, 2, marks), (10, 2, bases)])

    def lookup(self, own: int) -> bytes:
        kind = self.chance.choice((1, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 8, 8) if self.positioning else (1, 2, 2, 3, 4, 4, 4, 5, 5, 6, 6, 8))
        around = kind - (2 if self.positioning else 0)
        make = lambda: self.around(own, around == 6) if around in (5, 6) else (self.moving if self.positioning else self.replacing)(kind, own)
        parts = [make() for _ in range(self.chance.randrange(1, 4))]
        flag = self.chance.choice((0, 0, 0, 1, 2, 4, 8, 8, 14, 0x100, 0x200, 16, 16, 18))
        far = self.chance.random() < 0.2
        if far:
            parts = [joined(struct.pack(">2HI", 1, kind, 0), [(4, 4, p)]) for p in parts]
        head = pointers(struct.pack(">3H", (9 if self.positioning else 7) if far else kind, flag, len(parts)), 2, [None] * len(parts))
        if flag & 16:
            head += struct.pack(">H", self.chance.randrange(6))
        return joined(head, [(6 + 2 * i, 2, p) for i, p in enumerate(parts)])

    def table(self) -> bytes:
        return joined(struct.pack(">5H", 1, 0, 0, 0, 0), [(8, 2, pointers(struct.pack(">H", self.count), 2, [self.lookup(i) for i in range(self.count)]))])


class Few(Rules):
    """Texts of the few glyphs that such a font is about"""

    def __init__(self, data: bytes, tag: str, chance: random.Random):
        at = tables(data)[tag.encode()][0]
        self.chance, self.count = chance, FEW
        self.marks, self.lookups = [], [None] * int.from_bytes(data[at + int.from_bytes(data[at + 8:at + 10], "big"):][:2], "big")

    def piece(self, lookup) -> list[int]:
        return [self.chance.randrange(FEW) for _ in range(self.chance.randrange(1, 6))]


def made_font(name: str, data: bytes) -> bytes:
    chance = random.Random(name)
    axes = int.from_bytes(data[tables(data)[b"fvar"][0] + 8:][:2], "big")
    for tag, table in (b"GDEF", made_gdef(chance, FEW, axes)), (b"GSUB", Maker(name, False).table()), (b"GPOS", Maker(name, True).table()):
        data = with_table(data, tag, table)
    return data


def text(rules: Rules, main: int) -> list[int]:
    """The numbers that hbx_lookups in hb_internals.cc wants for a text"""
    chance = rules.chance
    glyphs: list[int] = []
    for _ in range(chance.randrange(1, 5)):
        glyphs += rules.piece(rules.lookups[main if chance.random() < 0.8 else chance.randrange(len(rules.lookups))])
    noise = chance.choice((0, 0, 0.1, 0.3))
    glyphs = [g for one in glyphs for g in ([one] if chance.random() >= noise else [one, chance.choice(rules.marks) if rules.marks and chance.random() < 0.7 else chance.randrange(rules.count)])]
    glyphs = glyphs[:200] or [0]
    n = len(glyphs)
    apply = [main] if chance.random() < 0.5 else sorted([main, *(chance.randrange(len(rules.lookups)) for _ in range(chance.randrange(1, 5)))])
    lookups = [(i, chance.choice((0x100, 0x100, 0x100, 0x700, 0x3000, 0xFF0000)), chance.choice((3, 3, 3, 0, 1, 2, 7, 15, 11))) for i in apply]
    everywhere = chance.random() < 0.7
    old, cut, plain = chance.random() < 0.2, chance.random() < 0.3, chance.random() < 0.5
    leftwards, scarce = chance.random() < 0.4, chance.random() < 0.05
    clusters = [i // chance.choice((1, 1, 1, 2)) for i in range(n)]
    clusters = sorted(clusters)[::-1 if leftwards else 1]
    syllable, out = 1, []
    for g, c in zip(glyphs, clusters):
        if chance.random() < 0.2:
            syllable += 1
        ligature = chance.choice((0, 1 << 5 | 16 | 2, 1 << 5 | 1, 1 << 5 | 2, 2 << 5 | 16 | 3, 2 << 5 | 1, 2 << 5 | 3, 2)) if old else 0
        mask = 0x017F2100 if everywhere else chance.choice((0x017F2100, 0x01FF3700, 0x100, 0x300, 0x2000, 0))
        history = chance.choice((0, 16, 0x40, 0x40, 0x50, 0x70)) if old else 0
        out += [g, c, mask, ligature | (syllable % 256 << 8 if cut else 0) | history << 16, OTHER if plain else chance.choice(KINDS)]
    return [n, len(lookups), leftwards, chance.choice((0, 4)), chance.choice((0, 0, 1, 2, 3)), chance.randrange(1, 60) if scarce else 100_000,
            n + chance.randrange(6) if chance.random() < 0.05 else 5000, chance.randrange(1, 1 << 31 - 1), *(v for l in lookups for v in l), *out]


def compare(name: str, data: bytes, each: int, most: int) -> np.ndarray:
    """Texts, those in which something happened, glyphs, positions that differ a little, and texts for which there was too much to do"""
    chance = random.Random(name)
    font = TTFont(io.BytesIO(data), lazy=True)
    total = np.zeros(5, int)
    for table, tag in enumerate(("GSUB", "GPOS")):
        rules = Few(data, tag, chance) if name[:5] == "made " else Rules(font, tag, chance)
        if not rules.lookups:
            continue
        chosen = list(range(len(rules.lookups))) * each
        if len(chosen) > most:
            chosen = chance.sample(chosen, most)
        texts = [text(rules, i) for i in chosen]
        words = np.array([v for t in texts for v in t], np.uint32)
        places = positions(data, 1, 24)[-1:] if table and b"fvar" in tables(data) else []
        for place in [[], *places]:
            [(glyphs, *_, out)] = program.batch("texts", [(len(data), table + 1, len(place), data + b"".join(struct.pack("<Ii", *c) for c in place) + words.tobytes())])
            assert glyphs >= 0, name
            total += judge(name, tag, table, place, texts, np.frombuffer(out, np.uint32), Reference(data, 0, place).lookups(table, words))
    return total


def judge(name: str, tag: str, table: int, place: list, texts: list, mine: np.ndarray, theirs: np.ndarray) -> np.ndarray:
    size, a, b = 8 if table else 5, 0, 0
    total = np.zeros(5, int)
    for t in texts:
        one, two = (w[at:at + 2 + size * int(w[at + 1])] for w, at in ((mine, a), (theirs, b)))
        a, b = a + len(one), b + len(two)
        done = one[0] and two[0]
        total += 1, 0, t[0], 0, not done
        if not one[0] and (not two[0] or t[5] < 100 or t[6] < 5000 or two[1] > 5000):
            continue                    # what is there is of no use then. HarfBuzz doesn't begin with some lookups that find nothing, and uses all memory it has
        x, y = one[2:].reshape(-1, size), two[2:].reshape(-1, size)
        fine = one[0] == two[0] and len(x) == len(y) and (x[:, :5] == y[:, :5]).all()
        if fine and table:
            apart = np.abs(x[:, 5:].astype(np.int32) - y[:, 5:].astype(np.int32))
            fine = apart.max(initial=0) <= (3 if place else 0)
            total[3] += np.count_nonzero(apart)
        if not fine:
            show = lambda w: [[int(v) if i in (0, 1) else v - (v >> 31 << 32) if i > 4 else hex(v) for i, v in enumerate(row)] for row in w.tolist()]
            glyphs = np.array(t[8 + 3 * t[1]:]).reshape(-1, 5)
            sys.exit(f"{name} {tag} {place}\n{t[:8]} lookups {np.array(t[8:8 + 3 * t[1]]).reshape(-1, 3).tolist()}\ntext      {show(glyphs)}\nhere   {one[0]} {show(x)}\n"
                     f"HarfBuzz {two[0]} {show(y)}")
        before = np.array(t[8 + 3 * t[1]:], np.uint32).reshape(-1, 5)
        total[1] += len(x) != len(before) or (x[:, 0] != before[:, 0]).any() or bool(table and (x[:, 6:].any() or (x[:, 5] != 500 + x[:, 0] % 100).any()))
    assert a == len(mine) and b == len(theirs)
    return total


# --- What wants to be endless ------------------------------------------------

def plain_font(base: bytes, tag: bytes, lookups: list[bytes], gdef: bytes = b"") -> bytes:
    table = joined(struct.pack(">5H", 1, 0, 0, 0, 0), [(8, 2, pointers(struct.pack(">H", len(lookups)), 2, lookups))])
    return with_table(with_table(base, tag, table), b"GDEF", gdef or struct.pack(">6H", 1, 0, 0, 0, 0, 0))


def plain_text(glyphs: list[int], lookups: list[int], leftwards: bool = False, ops: int = 1 << 30, most: int = 65536) -> list[int]:
    return [len(glyphs), len(lookups), leftwards, 4, 0, ops, most, 1, *(v for l in lookups for v in (l, 0x100, 3)), *(v for i, g in enumerate(glyphs) for v in (g, i, 0x100, 0, OTHER))]


def one_lookup(kind: int, flag: int, *parts: bytes) -> bytes:
    return pointers(struct.pack(">3H", kind, flag, len(parts)), 2, list(parts))


def endless(base: bytes) -> int:
    chance = random.Random(99)
    one = struct.pack(">3H", 1, 1, 5)                           # the set of glyph 5
    calls = lambda records: joined(struct.pack(">4H", 3, 1, len(records), 0) + b"".join(struct.pack(">2H", *r) for r in records), [(6, 2, one)])
    doubles = joined(struct.pack(">4H", 1, 0, 1, 0), [(2, 2, one), (6, 2, struct.pack(">3H", 2, 5, 5))])
    fonts_ = []
    # Rules that call two others, 60 deep and each at the end a glyph more; one that calls itself; and a run of lookups, each of which doubles the text
    fonts_.append(("calls", b"GSUB", [one_lookup(5, 0, calls([(0, i + 1), (0, i + 1)])) for i in range(60)] + [one_lookup(2, 0, doubles)], [plain_text([5] * n, [0], ops=o) for n in (1, 3) for o in (2000, 300_000)]))
    fonts_.append(("itself", b"GSUB", [one_lookup(5, 0, calls([(0, 0)])), one_lookup(5, 0, calls([(0, 1), (0, 1)]))], [plain_text([5] * n, [k], ops=300_000) for n in (1, 40) for k in (0, 1)]))
    fonts_.append(("doubled", b"GSUB", [one_lookup(2, 0, doubles)] * 64, [plain_text([5], list(range(64))), plain_text([5] * 500, list(range(9)), most=500 * 512)]))
    # A rule whose first glyph becomes so many that the places of the others are just remembered, or not any more
    wide, shifts = [], joined(struct.pack(">3H", 1, 0, 1), [(2, 2, one)])
    for n in range(58, 68):
        wide += [one_lookup(5, 0, joined(struct.pack(">3H", 3, 3, 3) + bytes(6) + struct.pack(">6H", 0, len(wide) + 1, 2, len(wide) + 2, 1, len(wide) + 2), [(6 + 2 * i, 2, one) for i in range(3)])),
                 one_lookup(2, 0, joined(struct.pack(">4H", 1, 0, 1, 0), [(2, 2, one), (6, 2, struct.pack(f">H{n}H", n, *[5] * n))])), one_lookup(1, 0, shifts)]
    fonts_.append(("wide", b"GSUB", wide, [plain_text([5] * n, [k]) for n in (3, 7) for k in range(0, len(wide), 3)]))
    # Extensions of extensions aren't used
    inner = joined(struct.pack(">2HI", 1, 1, 0), [(4, 4, joined(struct.pack(">3H", 1, 0, 1), [(2, 2, one)]))])
    fonts_.append(("extended", b"GSUB", [one_lookup(7, 0, inner)], [plain_text([5, 5], [0])]))
    fonts_.append(("twice extended", b"GSUB", [one_lookup(7, 0, joined(struct.pack(">2HI", 1, 7, 0), [(4, 4, inner)]))], [plain_text([5, 5], [0])]))
    # Letters that hang on one another in long chains and rings: some from their end and some from their beginning, over marks or not
    points = struct.pack(">3H", 1, 100, 30), struct.pack(">Hhh", 1, 20, -400)
    curs = lambda a, b: joined(struct.pack(">7H", 1, 0, 2, 0, 0, 0, 0), [(2, 2, struct.pack(">4H", 1, 2, 5, 6)), *((at, 2, p) for at, p in zip((6, 8, 10, 12), (points[a], points[b], points[b], points[a])))])
    on_mark = joined(struct.pack(">6H", 1, 0, 0, 1, 0, 0), [(2, 2, struct.pack(">4H", 1, 2, 6, 7)), (4, 2, struct.pack(">4H", 1, 2, 6, 7)),
                                                             (8, 2, joined(struct.pack(">5H", 2, 0, 0, 0, 0), [(4, 2, points[0]), (8, 2, points[1])])),
                                                             (10, 2, joined(struct.pack(">3H", 2, 0, 0), [(2, 2, points[1]), (4, 2, points[0])]))])
    gdef = joined(struct.pack(">6H", 1, 0, 0, 0, 0, 0), [(4, 2, struct.pack(">5H", 2, 1, 6, 7, 3))])
    chains = [one_lookup(3, f, curs(a, b)) for f in (0, 1, 8, 9) for a, b in ((0, 1), (1, 0))] + [one_lookup(6, 0, on_mark)]
    texts = []
    for n in (2, 3, 30, 63, 64, 65, 66, 67, 128, 129, 130, 300, 1000):
        for _ in range(60):
            glyphs = [chance.choice((5, 5, 5, 6, 7) if n < 60 else (5,) * 30 + (6, 7)) for _ in range(n)]
            texts.append(plain_text(glyphs, sorted(chance.sample(range(len(chains)), chance.randrange(1, 5)), key=lambda _: chance.random()), chance.random() < 0.5))
    fonts_.append(("chains", b"GPOS", chains, texts))
    # An advance that grows and grows
    grows = one_lookup(1, 0, joined(struct.pack(">3Hh", 1, 0, 5, 32767) + struct.pack(">h", 32767), [(2, 2, one)]))
    fonts_.append(("grows", b"GPOS", [grows], [plain_text([5], [0] * 70_000)]))
    done = 0
    for name, tag, lookups, texts in fonts_:
        data, table = plain_font(base, tag, lookups, gdef), int(tag == b"GPOS")
        words = np.array([v for t in texts for v in t], np.uint32)
        [(_, _, _, _, out)] = program.batch("texts", [(len(data), table + 1, 0, data + words.tobytes())], True)
        mine = np.frombuffer(out, np.uint32)
        done += int(judge(f"endless {name}", tag.decode(), table, [], texts, mine, Reference(data).lookups(table, words))[0])
        assert name != "grows" or mine[7:9].astype(np.int32).tolist() == [2 ** 31 - 1] * 2, mine[:12]
        assert name != "doubled" or (mine[0] == 0 and 32768 < mine[1] <= 65536), mine[:2]
    return done


def damaged(name: str, data: bytes, count: int) -> int:
    """Errors in the three tables. Nothing may trap, and both builds have to do the same."""
    chance, cases = random.Random(name), []
    for _ in range(count):
        table = chance.randrange(2)
        file, where = bytearray(data), [tables(data)[t] for t in ((b"GSUB", b"GPOS")[table],) * 3 + (b"GDEF",) if t in tables(data)]
        if not where:
            break
        for _ in range(chance.choice((1, 1, 2, 5, 20))):
            at, size = chance.choice(where)
            if size:
                file[at + (chance.randrange(min(size, 60)) if chance.random() < 0.3 else chance.randrange(size))] = chance.choice((0, 1, 2, 5, 255, chance.randrange(256)))
        glyphs = [chance.randrange(FEW if name[:5] == "made " or chance.random() < 0.3 else 600) for _ in range(chance.randrange(1, 40))]
        texts = [plain_text(glyphs, [chance.randrange(12) for _ in range(4)], chance.random() < 0.5, ops=20_000, most=2000) for _ in range(6)]
        cases.append((len(file), table + 1, 0, bytes(file) + np.array([v for t in texts for v in t], np.uint32).tobytes()))
    program.batch("texts", cases, True)
    return len(cases)


if __name__ == "__main__":
    program.no_floats()
    pinned, tests, _ = fonts()
    whole = {n: f for n, f in (pinned | tests).items() if usable(n, f)}
    base = next(f for n, f in tests.items() if usable(n, f) and b"fvar" in tables(f) and len(f) < 9000)
    hard = endless(base)
    made = {f"made {i}": made_font(f"made {i}", base) for i in range(1500)}
    whole |= made
    with ProcessPoolExecutor(8) as jobs:
        texts, busy, glyphs, apart, ended = sum(jobs.map(compare, whole, whole.values(), [100 if n in pinned else 200 for n in whole], [20_000] * len(whole)))
        small = {n: f for n, f in whole.items() if len(f) < 60_000 and (n not in made or int(n[5:]) < 400)}
        errors = sum(jobs.map(damaged, small, small.values(), [100] * len(small), chunksize=9))
    here, matching = "wp24_lookups.", ("matching.match_input=input_model", "matching.match_before=before_model", "matching.match_after=after_model")
    looking = "matching.find_next=find_model", "matching.find_prev=find_model"
    for harness, models in {
            "match": (), "finish": (), "substitute": (*looking, *matching), "position": looking, "around": (*looking, *matching),
            "pass": ("gsub_engine.substitute=substitute_model", "gpos_engine.position=position_model", "lookups.try_around=around_model")}.items():
        program.prove(f"{harness}_harness", domains="interval", models=tuple(m.replace("=", f"={here}") for m in ("hb_buffer.ensure=ensure_model", *models)))
    print(f"AT-SHP-13 to 16 PASS: {texts:,} texts of {glyphs:,} glyphs through the lookups of {len(whole)} fonts, {len(made)} of them made, {busy:,} of them changed, are as after HarfBuzz; "
          f"{ended:,} had too much to do, {hard} others that never end or hang together in long chains too, and {apart} numbers at varied positions are a few units beside its. {errors:,} damaged fonts")

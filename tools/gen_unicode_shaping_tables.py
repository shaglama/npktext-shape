#!/usr/bin/env python3
"""tools/gen_unicode_shaping_tables.py [--check]

Makes src/ucd/norm_tables_u18.npk and src/ucd/script_join_tables_u18.npk from the Unicode 18.0.0 files and from the lists in which HarfBuzz
deviates from them (MIT licence, see NOTICE): both are pinned in tests/assets.lock. --check only compares with the files that are there.

A property of characters is a table in three stages: the high bits of the character choose a row of the second stage, the next ones a row
of the leaves. Equal rows are stored once, and the widths are those that give the smallest table."""

import ast
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "tools")]
from assets import asset
from gen_syllable_dfas import MACHINES, Grammar

UCD, HARFBUZZ = asset("ucd"), asset("harfbuzz")
LAST = 0x110000
# HarfBuzz's order
CATEGORIES = "Cc Cf Cn Co Cs Ll Lm Lo Lt Lu Mc Me Mn Nd Nl No Pc Pd Pe Pf Pi Po Ps Sc Sk Sm So Zl Zp Zs".split()
JOINING = {"U": 0, "L": 1, "R": 2, "D": 3, "C": 3, "ALAPH": 4, "DALATH RISH": 5, "T": 6}


# --- Reading ---------------------------------------------------------------

def rows(path: Path) -> list[list[str]]:
    lines = (line.partition("#")[0] for line in path.read_text().splitlines())
    return [[cell.strip() for cell in line.split(";")] for line in lines if ";" in line]


def span(text: str) -> range:
    first, _, last = text.partition("..")
    return range(int(first, 16), int(last or first, 16) + 1)


def ranges(path: Path, column: int = 1, only: str | None = None) -> dict[int, str]:
    return {c: cells[column] for cells in rows(path) for c in span(cells[0]) if only is None or cells[column] == only}


def unicode_data() -> tuple[dict[int, str], dict[int, int], dict[int, tuple[int, ...]]]:
    """General categories, combining classes and canonical decompositions but for those of Hangul"""
    category, classes, parts, first = {}, {}, {}, None
    for cells in rows(UCD / "UnicodeData.txt"):
        c = int(cells[0], 16)
        block = range(first, c + 1) if cells[1].endswith(", Last>") else (c,)
        first = c
        for one in block:
            category[one] = cells[2]
            if cells[3] != "0":
                classes[one] = int(cells[3])
        if cells[5] and cells[5][0] != "<":
            parts[c] = tuple(int(p, 16) for p in cells[5].split())
    return category, classes, parts


def literal(source: str, name: str):
    """The value of a list, a dictionary or a tuple in one of HarfBuzz's scripts"""
    for node in ast.parse((HARFBUZZ / source).read_text()).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


# --- What HarfBuzz makes of it ---------------------------------------------

def modified_classes() -> dict[int, int]:
    """Combining classes in the order that fonts expect for Hebrew, Arabic, Telugu, Thai and Tibetan (hb-unicode.hh)"""
    source = (HARFBUZZ / "hb-unicode.hh").read_text()
    return {int(a): int(b) for a, b in re.findall(r"define HB_MODIFIED_COMBINING_CLASS_CCC(\d+) (\d+)", source)}


def default_ignorable(c: int) -> bool:
    """Of Unicode's, but not the fillers of Hangul and the controls of shorthand (hb-unicode.hh)"""
    return (c in (0xAD, 0x34F, 0x61C, 0x17B4, 0x17B5, 0xFEFF) or 0x180B <= c <= 0x180F or 0x200B <= c <= 0x200F or 0x202A <= c <= 0x202E or 0x2060 <= c <= 0x206F
            or 0xFE00 <= c <= 0xFE0F or 0xFFF0 <= c <= 0xFFF8 or 0x1D173 <= c <= 0x1D17A or 0xE0000 <= c <= 0xE0FFF)


def variation_selector(c: int) -> bool:
    return 0xFE00 <= c <= 0xFE0F or 0xE0100 <= c <= 0xE01EF


def positions() -> dict[str, int]:
    names = re.search(r"enum ot_position_t {(.*?)};", (HARFBUZZ / "hb-ot-shaper-indic.hh").read_text(), re.S)[1]
    return {name: int(v) for name, v in re.findall(r"POS_(\w+)\s*=\s*(\d+)", names)}


def matra(block: str, c: int, where: str) -> str:
    """Where a vowel sign goes (gen-indic-table.py, matra_pos_*)"""
    if where == "PRE_C":
        return "PRE_M"
    if where == "POST_C":
        if block == "Telugu":
            return "BEFORE_SUB" if c <= 0x0C42 else "AFTER_SUB"
        if block == "Kannada":
            return "BEFORE_SUB" if c < 0x0CC3 or c > 0x0CD6 else "AFTER_SUB"
        return "AFTER_POST" if block in ("Bengali", "Gurmukhi", "Gujarati", "Oriya", "Tamil", "Malayalam") else "AFTER_SUB"
    if where == "ABOVE_C":
        return {"Gurmukhi": "AFTER_POST", "Oriya": "AFTER_MAIN", "Telugu": "BEFORE_SUB", "Kannada": "BEFORE_SUB"}.get(block, "AFTER_SUB")
    assert where == "BELOW_C"
    return ("AFTER_POST" if block in ("Gurmukhi", "Gujarati", "Tamil", "Malayalam") else "BEFORE_SUB" if block in ("Telugu", "Kannada") else "AFTER_SUB")


def indic_table(syllabic: dict[int, str], positional: dict[int, str], blocks: dict[int, str]) -> dict[int, int]:
    """Category and position (<< 8) for the shapers of Indic, Khmer and Myanmar, as gen-indic-table.py makes them"""
    source = "gen-indic-table.py"
    names = {n: v for machine in MACHINES if machine != "use" for n, v in Grammar(machine).categories.items()}
    categories, places = literal(source, "category_map"), literal(source, "position_map")
    allowed, singles = literal(source, "ALLOWED_BLOCKS"), literal(source, "ALLOWED_SINGLES")
    found = {}
    for c in syllabic.keys() | positional.keys():
        block = blocks.get(c, "No_Block")
        if block in allowed or c in singles:
            category, place = categories[syllabic.get(c, "Other")], positional.get(c, "Not_Applicable")
            found[c] = ("SMPst" if category == "SM" and place == "Not_Applicable" else category, places[place], block)
    for c, category in literal(source, "category_overrides").items():
        found[c] = (category, found[c][1] if c in found else "END", blocks[c])
    out = {}
    for c, (category, place, block) in found.items():
        if category not in ("CM", "SM", "RS", "H", "M", "MPst"):
            place = "END"
        if category in ("C", "CS", "Ra", "CM", "V", "PLACEHOLDER", "DOTTEDCIRCLE"):
            place = "BASE_C"
        elif category in ("M", "MPst"):
            if block.startswith(("Khmer", "Myanmar")):
                category = {"PRE_C": "VPre", "ABOVE_C": "VAbv", "BELOW_C": "VBlw", "POST_C": "VPst"}[place]
            else:
                place = matra(block, c, place)
        elif category in ("SM", "SMPst", "VD", "A", "Symbol"):
            place = "SMVD"
        out[c] = [category, place]
    for c, place in literal(source, "position_overrides").items():
        out[c][1] = place
    numbers = positions()
    return {c: names[category] | numbers[place] << 8 for c, (category, place) in out.items()}


def use_table(syllabic: dict[int, str], positional: dict[int, str], category: dict[int, str], scripts: dict[int, str]) -> dict[int, int]:
    """The category of the Universal Shaping Engine, as gen-use-table.py makes it"""
    syllabic, positional = dict(syllabic), dict(positional)
    for c, v in ranges(HARFBUZZ / "ms-use/IndicSyllabicCategory-Additional.txt").items():
        syllabic[c] = "Syllable_Modifier" if v == "Consonant_Final_Modifier" else v
    for c, v in ranges(HARFBUZZ / "ms-use/IndicPositionalCategory-Additional.txt").items():
        positional[c] = "Not_Applicable" if v == "NA" else v
    joining = ranges(UCD / "ArabicShaping.txt", 2)
    ignorable = ranges(UCD / "DerivedCoreProperties.txt", 1, "Default_Ignorable_Code_Point")
    disabled = literal("gen-use-table.py", "DISABLED_SCRIPTS")
    numbers = Grammar("use").categories
    out = {}
    for c in syllabic.keys() | positional.keys() | joining.keys() | ignorable.keys() | {c for c, v in category.items() if v == "Zs"}:
        if scripts.get(c) in disabled:
            continue
        s, p, g, hidden = syllabic.get(c, "Other"), positional.get(c, "Not_Applicable"), category.get(c, "Cn"), c in ignorable
        if 0x1CE2 <= c <= 0x1CE8:
            s = "Cantillation_Mark"
        if c in (0x0F18, 0x0F19, 0x0F3E, 0x0F3F):
            s = "Vowel_Dependent"
        if c == 0x1CED:
            s = "Tone_Mark"
        if c in (0x11302, 0x11303, 0x114C1):
            p = "Top"
        out[c] = numbers[use_category(c, s, p, g, joining.get(c, "X"), hidden)]
    return out


TOP, BOTTOM, LEFT, RIGHT = "Top", "Bottom", "Left", "Right"
USE_PLACES = {
    "F": {"Abv": {TOP}, "Blw": {BOTTOM}, "Pst": {RIGHT}},
    "M": {"Abv": {TOP}, "Blw": {BOTTOM, "Bottom_And_Left", "Bottom_And_Right"}, "Pst": {RIGHT}, "Pre": {LEFT, "Top_And_Bottom_And_Left"}},
    "CM": {"Abv": {TOP}, "Blw": {BOTTOM, "Overstruck"}},
    "V": {"Abv": {TOP, "Top_And_Bottom", "Top_And_Bottom_And_Right", "Top_And_Right"}, "Blw": {BOTTOM, "Overstruck", "Bottom_And_Right"}, "Pst": {RIGHT},
          "Pre": {LEFT, "Top_And_Left", "Top_And_Left_And_Right", "Left_And_Right"}},
    "VM": {"Abv": {TOP}, "Blw": {BOTTOM, "Overstruck"}, "Pst": {RIGHT}, "Pre": {LEFT}},
    "SM": {"Abv": {TOP}, "Blw": {BOTTOM}},
    "FM": {"Abv": {TOP}, "Blw": {BOTTOM}, "Pst": {"Not_Applicable"}},
}
USE_SIMPLE = {
    "Brahmi_Joining_Number": "N", "Consonant_Placeholder": "GB", "Consonant_Succeeding_Repha": "F", "Syllable_Modifier": "FM",
    "Consonant_Initial_Postfixed": "M", "Nukta": "CM", "Gemination_Mark": "CM", "Consonant_Killer": "CM", "Consonant_With_Stacker": "CS",
    "Virama": "H", "Number_Joiner": "HN", "Hieroglyph": "G", "Hieroglyph_Joiner": "J", "Hieroglyph_Mirror": "HR", "Hieroglyph_Modifier": "HM",
    "Hieroglyph_Mark_Begin": "SB", "Hieroglyph_Segment_Begin": "SB", "Hieroglyph_Mark_End": "SE", "Hieroglyph_Segment_End": "SE",
    "Invisible_Stacker": "IS", "Non_Joiner": "ZWNJ", "Reordering_Killer": "RK", "Consonant_Preceding_Repha": "R", "Consonant_Prefixed": "R",
    "Symbol_Modifier": "SM", "Pure_Killer": "V", "Tone_Mark": "VM", "Cantillation_Mark": "VM", "Register_Shifter": "VM", "Visarga": "VM",
}


def use_category(c: int, s: str, p: str, g: str, joining: str, hidden: bool) -> str:
    letter = g == "Lo"
    if s in ("Number", "Consonant", "Consonant_Head_Letter", "Tone_Letter", "Vowel_Independent") or (joining in "CDLR" and s != "Joiner") or (
            letter and s in ("Avagraha", "Bindu", "Consonant_Final", "Consonant_Medial", "Consonant_Subjoined", "Vowel", "Vowel_Dependent")):
        return "B"
    if s == "Joiner" or (hidden and g in ("Mc", "Me", "Mn")):
        return "CGJ"
    if c == 0x0DCA:
        return "HVM"
    if c == 0x1A60:
        return "Sk"
    if c in (0x2015, 0x2022, 0x25FB, 0x25FC, 0x25FD, 0x25FE):
        return "GB"
    use = USE_SIMPLE.get(s) or {"Consonant_Final": "F", "Consonant_Medial": "M", "Consonant_Subjoined": "SUB", "Vowel": "V", "Vowel_Dependent": "V", "Bindu": "VM"}.get(s)
    if use is None:
        if g == "Zs":
            return "SP"
        fillers = 0x115F, 0x1160, 0x3164, 0xFFA0, 0x1BCA0, 0x1BCA1, 0x1BCA2, 0x1BCA3
        return "WJ" if (hidden and c not in fillers and s == "Other") or g == "Cn" else "O"
    if use in USE_PLACES:
        [place] = [name for name, those in USE_PLACES[use].items() if p in those]
        return use + place
    return use


def languages() -> tuple[list[tuple[int, int]], list[int]]:
    """OpenType's tags for ISO 639 codes, and the three-letter codes that have none although one looks the same (hb-ot-tag-table.hh)"""
    source = (HARFBUZZ / "hb-ot-tag-table.hh").read_text()
    tag = r"HB_TAG\('(.)','(.)','(.)','(.)'\)"

    def table(name: str) -> str:
        return re.search(rf"{name}\[\] = {{(.*?)^}};", source, re.S | re.M)[1]

    def number(letters) -> int:
        return int.from_bytes("".join(letters).encode(), "big")

    pairs = []
    for name in "ot_languages2", "ot_languages3":
        pairs += [(number(m[:4]), number(m[4:])) for m in re.findall(rf"{tag},\s*{tag}", table(name))]
    values = [number(m) for m in re.findall(tag, table("ot_languages3_multi_values"))]
    for *code, offset, count in re.findall(rf"{tag},\s*(\d+),\s*(\d+)", table("ot_languages3_multi")):
        pairs += [(number(code), v) for v in values[int(offset):int(offset) + int(count)]]
    assert not re.search("HB_TAG_NONE", table("ot_languages2") + table("ot_languages3"))
    order = {}
    for i, (code, _) in enumerate(pairs):
        order.setdefault(code, i)
    return sorted(pairs, key=lambda p: p[0]), sorted(number(m) for m in re.findall(tag, table("ot_languages3_blocked")))


def language_rules() -> list[tuple[int, str, str, list[int]]]:
    """Languages with a script, a region or a variant that have tags of their own, in the order in which they are tried (hb-ot-tag-table.hh): how to look, two texts, and tags.
    0: the first text is a part of the name behind the first one, 1: the name begins with it, and a part ends there, 2: the name begins with it, and has the second one
    as a part, 3: it is the name"""
    source = (HARFBUZZ / "hb-ot-tag-table.hh").read_text()
    body = source[source.index("\nhb_ot_tags_from_complex_language"):]
    out, letter = [], ""
    for case, test, tags in re.findall(r"case '(.)':|if \((.*?)\)\s*\{(.*?)return true;", body[:body.index("\n}\n")], re.S):
        if case:
            letter = case
            continue
        texts = re.findall(r'"(.*?)"', test)
        found = [int.from_bytes("".join(m).encode(), "big") for m in re.findall(r"HB_TAG\('(.)','(.)','(.)','(.)'\)", tags)]
        how = 3 if "strcmp" in test else 2 if "strncmp" in test else 1 if "lang_matches" in test else 0
        if not texts:           # the length of the name, around the first ones
            test = re.search(r'subtag_matches \(p, limit, "(.*?)"', tags)[1]
            texts, how = [test], 0
        out.append((how, texts[0] if how == 0 else letter + texts[0], texts[1] if how == 2 else "", found))
    assert len(out) == body.count("return true;") and all(1 <= len(t) <= 2 for *_, t in out)
    return out


def vowels(scripts: dict[int, str]) -> list[tuple[str, tuple[int, ...]]]:
    """Vowels that look like another one, which a dotted circle keeps apart. A row whose beginning is a row itself says nothing."""
    found = [tuple(int(c, 16) for c in cells[0].split()) for cells in rows(HARFBUZZ / "ms-use/IndicShapingInvalidCluster.txt")]
    return [(scripts[f[0]], f) for f in sorted(found) if not any(f[:n] in found for n in range(1, len(f)))]


def windows_31(name: str) -> list[tuple[int, int]]:
    """Characters, and where Arabic fonts for Windows 3.1 have them: in the private use area"""
    lines = (HARFBUZZ / f"ArabicPUA{name}.txt").read_text().splitlines()
    return sorted({int(b, 16): int(a, 16) for a, b, *_ in (line.split("\t") for line in lines if line[:1] != "#")}.items())


def arabic_forms() -> tuple[int, list[int], list[list[tuple[int, ...]]]]:
    """For Arabic fonts without rules: the first letter of the list, for each letter the characters for its first, middle, last and lone form, and ligatures of three
    of these, of two, and of two marks, as (first, second, third or 0, ligature)"""
    source = (HARFBUZZ / "hb-ot-shaper-arabic-table.hh").read_text()
    hexes = lambda text: [int(v, 16) for v in re.findall(r"0x([0-9A-F]+)u", text)]
    forms = hexes(re.sub(r"/\*.*?\*/", "", re.search(r"shaping_table\[\]\[4\] =(.*?)\n};", source, re.S)[1]))
    ligatures = []
    for name in "ligature_3_table", "ligature_table", "ligature_mark_table":
        ligatures.append([])
        for first, those in re.findall(r"\{ 0x([0-9A-F]+)u, \{(.*?)\n  \}\}", re.search(name + r"\[\] =(.*?)\n};", source, re.S)[1], re.S):
            for one in re.findall(r"\{ \{(.*?)\}, (.*?)\}", those):
                a, b = hexes(one[0]), hexes(one[1])
                ligatures[-1].append((int(first, 16), a[0], a[1] if len(a) > 1 else 0, b[0]))
    return hexes(re.search(r"SHAPING_TABLE_FIRST\s+(\w+)", source)[1])[0], forms, ligatures


def windows_1256() -> bytes:
    """A `GSUB` with the lookups for fonts whose glyphs are the characters of that code page: those of `rlig`, `init`, `medi`, `fina` and `rlig` again"""
    source = (HARFBUZZ / "hb-ot-shaper-arabic-win1256.hh").read_text().split(" * Start of Windows-1256 shaping table.")[1]
    numbers = lambda text: [int(v) for v in re.findall(r"G\((\d+)\)", text)]
    words = lambda *v: b"".join(n.to_bytes(2, "big") for n in v)

    def pointed(head: bytes, parts: list[bytes]) -> bytes:
        places, at = [], len(head) + 2 * len(parts)
        for p in parts:
            places.append(at)
            at += len(p)
        return head + words(*places) + b"".join(parts)
    parts = {}
    for name, body in re.findall(r"^OT_SUBLOOKUP_SINGLE_SUBST_FORMAT2\((\w+),(.*?)^\)", source, re.S | re.M):
        both = numbers(body)
        n = len(both) // 2
        parts[name] = words(2, 6 + 2 * n, n, *both[n:], 1, n, *both[:n])
    ligature = {name: words(int(to), 2, int(part)) for name, part, to in re.findall(r"^OT_LIGATURE\((\w+), G\((\d+)\), G\((\d+)\)\)", source, re.M)}
    sets = {name: pointed(words(len(those)), [ligature[one] for one in those])
            for name, body in re.findall(r"^OT_LIGATURE_SET\((\w+),(.*?)^\)", source, re.S | re.M) if (those := re.findall(r", (\w+)\)", body))}
    for name, first, which in re.findall(r"^OT_SUBLOOKUP_LIGATURE_SUBST_FORMAT1\((\w+),\s+G\((\d+)\),\s+OT_OFFSET\(\w+, (\w+)\)", source, re.M):
        parts[name] = words(1, 8 + len(sets[which]), 1, 8) + sets[which] + words(1, 1, int(first))
    lookups = {name: pointed(words(1 if kind == "SINGLE" else 4, 8 if flag[:2] == "OT" else 0, len(those)), [parts[one] for one in those])
               for name, kind, flag, body in re.findall(r"^OT_LOOKUP\((\w+), OT_LOOKUP_TYPE_SUBST_(\w+), (\w+),(.*?)^\)", source, re.S | re.M)
               if (those := re.findall(r"OT_OFFSET\(\w+, (\w+)\)", body))}
    order = re.findall(r"MANIFEST_LOOKUP\(OT_TAG\((.*?)\), (\w+)\)", source)
    assert [tag.replace("'", "").replace(",", "") for tag, _ in order] == ["rlig", "init", "medi", "fina", "rlig"]
    return words(1, 0, 0, 0, 10) + pointed(words(len(order)), [lookups[name] for _, name in order])


# --- Writing ---------------------------------------------------------------

def width(values) -> int:
    top = max(values)
    return 8 if top < 256 else 16 if top < 65536 else 32 if top < 1 << 32 else 64


def array(name: str, values, note: str = "", bits: int = 0, public: bool = True) -> str:
    values = list(values)
    bits = bits or width(values)
    out = ([f"// {note}"] if note else []) + [f"{'pub ' if public else ''}fixed uint{bits}[{len(values)}]:{name} = ["]
    line = "   "
    for i, v in enumerate(values):
        cell = f" {v}u{bits}" + ("," if i + 1 < len(values) else "")
        if len(line) + len(cell) > 150:
            out.append(line)
            line = "   "
        line += cell
    return "\n".join([*out, line, "];"]) + "\n"


def stages(name: str, function: str, note: str, values: dict[int, int], default: int = 0) -> str:
    """Three arrays and the function that reads them"""
    whole = [default] * LAST
    for c, v in values.items():
        whole[c] = v
    best = None
    for low in range(3, 7):
        leaves, second = {}, []
        for at in range(0, LAST, 1 << low):
            second.append(leaves.setdefault(tuple(whole[at:at + (1 << low)]), len(leaves)))
        for middle in range(3, 8):
            parts, first = {}, []
            for at in range(0, len(second), 1 << middle):
                first.append(parts.setdefault(tuple(second[at:at + (1 << middle)]), len(parts)))
            tables = first, [v for part in parts for v in part], [v for leaf in leaves for v in leaf]
            size = sum(len(t) * width(t) // 8 for t in tables)
            if best is None or size < best[0]:
                best = size, low, middle, tables
    size, low, middle, (first, second, leaves) = best
    bits = width(leaves)
    out = [f"// {note} {size} bytes.",
           array(f"{name}_1", first, public=False), array(f"{name}_2", second, public=False), array(f"{name}_3", leaves, public=False),
           f"pub func:{function} = int64(uint32:c) never fails {{",
           f"    if (c >= {LAST}u32) {{ pass {default}i64; }}",
           "    int64:i = c => int64;",
           f"    int64:row = ({name}_1[i >> {low + middle}i64]) => int64;",
           f"    int64:leaf = ({name}_2[(row << {middle}i64) | ((i >> {low}i64) & {(1 << middle) - 1}i64)]) => int64;",
           f"    pass (({name}_3[(leaf << {low}i64) | (i & {(1 << low) - 1}i64)]) => int64);", "};", ""]
    return "\n".join(out)


def tag(name: str) -> int:
    return int.from_bytes(name.encode(), "big")


HEAD = ["// Generated by tools/gen_unicode_shaping_tables.py from the Unicode Character Database 18.0.0 (Unicode licence v3) and HarfBuzz 15.2.0's",
        "// lists (MIT licence, see NOTICE). Do not edit by hand.", ""]


def norm_tables() -> str:
    category, classes, parts = unicode_data()
    modified = modified_classes()
    # Three characters have places of their own: SAKOT behind the tone marks, PADMA behind the vowels, and TSA-PHRU before U+0F74.
    special = {0x1A60: 254, 0x0FC6: 254, 0x0F39: 127}
    pictures = ranges(UCD / "emoji/emoji-data.txt", 1, "Extended_Pictographic")
    joining = {int(cells[0], 16): JOINING.get(cells[3], JOINING.get(cells[2])) for cells in rows(UCD / "ArabicShaping.txt")}
    records, values = {0 | CATEGORIES.index("Cn"): 0}, {}
    for c in range(LAST):
        g = category.get(c, "Cn")
        joins = joining.get(c, JOINING["T"] if g in ("Mn", "Me", "Cf") else 0)
        ccc = classes.get(c, 0)
        record = (CATEGORIES.index(g) | joins << 5 | ccc << 8 | special.get(c, modified.get(ccc, ccc)) << 16 | (c in pictures) << 24
                  | default_ignorable(c) << 25 | variation_selector(c) << 26)
        values[c] = records.setdefault(record, len(records))
    excluded = ranges(UCD / "DerivedNormalizationProps.txt", 1, "Full_Composition_Exclusion")
    ones = sorted({p for p in parts.values() if len(p) == 1})
    twos = sorted((p, c) for c, p in parts.items() if len(p) == 2)
    place = {p: i + 1 for i, p in enumerate(ones)} | {p: i + 1 + len(ones) for i, (p, _) in enumerate(twos)}
    packed = [p[0] << 42 for p in ones] + [p[0] << 42 | p[1] << 21 | (0 if c in excluded else c) for p, c in twos]
    return "\n".join(["mod:norm_tables_u18;", "", *HEAD,
        *(f"pub fixed int64:GC_{name.upper()} = {i}i64;" for i, name in enumerate(CATEGORIES)), "",
        *(f"pub fixed int64:JOINS_{name.replace(' ', '_')} = {i}i64;" for name, i in JOINING.items() if name != "C"), "",
        array("CHAR_RECORDS", records, "Bits 0-4 are the general category, 5-7 how a letter joins its neighbours, 8-15 the combining class, 16-23 the one that sorts\n"
              "// marks for fonts, 24 Extended_Pictographic, 25 what isn't drawn (Default_Ignorable but for a few), 26 the variation selectors.", 32),
        stages("CHAR", "char_record", "The number of a character's record.", values),
        f"pub fixed int64:PAIRS_FROM = {len(ones)}i64;       // before it are decompositions to one character",
        f"pub fixed int64:PAIRS_TO = {len(packed)}i64;",
        array("PARTS", packed, "Canonical decompositions but for Hangul: the first character << 42, the second << 21, and what both compose to, 0 when they don't.\n"
              "// The pairs are in order.", 64),
        stages("DECOMPOSED", "parts_place", "The number of a character's decomposition in PARTS, plus 1.", {c: place[p] for c, p in parts.items()})])


def script_tables() -> str:
    category, _, _ = unicode_data()
    names = {long: short for kind, short, long, *_ in rows(UCD / "PropertyValueAliases.txt") if kind == "sc"}
    scripts = ranges(UCD / "Scripts.txt")
    tags = ["Zzzz", "Zyyy", "Zinh", *sorted({names[s] for s in scripts.values()} - {"Zzzz", "Zyyy", "Zinh"})]
    number = {long: tags.index(short) for long, short in names.items() if short in tags}
    sets, extended = {}, []
    for cells in rows(UCD / "ScriptExtensions.txt"):
        those = tuple(sorted(tags.index(s) for s in cells[1].split()))
        extended.append((span(cells[0]), sets.setdefault(those, len(sets))))
    extended.sort(key=lambda e: e[0].start)
    joined = []
    for block, which in extended:
        if joined and joined[-1][2] == which and joined[-1][1] + 1 == block.start:
            joined[-1][1] = block.stop - 1
        else:
            joined.append([block.start, block.stop - 1, which])
    starts, flat = [], []
    for those in sets:
        starts.append(len(flat))
        flat += those
    starts.append(len(flat))
    syllabic, positional = ranges(UCD / "IndicSyllabicCategory.txt"), ranges(UCD / "IndicPositionalCategory.txt")
    indic = indic_table(syllabic, positional, ranges(UCD / "Blocks.txt"))
    kinds = {0 | positions()["END"] << 8: 0}
    indic_values = {c: kinds.setdefault(v, len(kinds)) for c, v in sorted(indic.items())}
    pairs, blocked = languages()
    circles, rules = vowels(scripts), language_rules()
    pool, places = "", []
    for how, first, second, _ in rules:
        places += [how, len(pool), len(first), len(second)]
        pool += first + second
    private = [windows_31("Simplified"), windows_31("Traditional")]
    first_form, forms, ligatures = arabic_forms()
    page = windows_1256()
    return "\n".join(["mod:script_join_tables_u18;", "", *HEAD,
        *(f"pub fixed uint32:SCRIPT_{long.upper()} = {tag(short)}u32;" for long, short in sorted(names.items(), key=lambda n: n[1]) if short in tags), "",
        array("SCRIPT_TAGS", map(tag, tags), "ISO 15924", 32),
        stages("SCRIPT", "script_number", "The number of a character's script in SCRIPT_TAGS.", {c: number[s] for c, s in scripts.items()}),
        f"pub fixed int64:EXTENDED = {len(joined)}i64;",
        array("EXTENDED_FIRST", (e[0] for e in joined), "Characters of several scripts: ranges with a number of EXTENDED_SETS", 32),
        array("EXTENDED_LAST", (e[1] for e in joined), "", 32), array("EXTENDED_SET", (e[2] for e in joined)),
        array("EXTENDED_SETS", starts, "Where each set begins in EXTENDED_SCRIPTS, and the last one ends", 16), array("EXTENDED_SCRIPTS", flat, "Numbers of SCRIPT_TAGS"),
        *(f"pub fixed int64:POS_{name} = {v}i64;" for name, v in positions().items()), "",
        array("INDIC_KINDS", kinds, "Category, and position << 8", 16),
        stages("INDIC", "indic_number", "For Indic, Khmer and Myanmar: a number of INDIC_KINDS.", indic_values),
        stages("USE", "use_category", "The category of the Universal Shaping Engine.", use_table(syllabic, positional, category, scripts)),
        f"pub fixed int64:LANGUAGES = {len(pairs)}i64;",
        array("LANGUAGE_CODES", (p[0] for p in pairs), "ISO 639, small letters with spaces behind them, in order. One can have several tags, the best first.", 32),
        array("LANGUAGE_TAGS", (p[1] for p in pairs), "OpenType", 32),
        f"pub fixed int64:LANGUAGES_BLOCKED = {len(blocked)}i64;",
        array("LANGUAGE_BLOCKED", blocked, "Codes whose capitals are the tag of another language", 32),
        f"pub fixed int64:LANGUAGE_RULES = {len(rules)}i64;", f"pub fixed int64:LANGUAGE_NAMES_SIZE = {len(pool)}i64;",
        array("LANGUAGE_NAMES", pool.encode(), "Parts of names like zh-hant-hk, one behind the other"),
        array("LANGUAGE_RULE_NAMES", places, "For each rule: how to look for its name, where it is in LANGUAGE_NAMES, how long it is, and how long a second one behind it is", 16),
        array("LANGUAGE_RULE_TAGS", (v for *_, t in rules for v in (*t, 0)[:2]), "One or two for each rule", 32),
        f"pub fixed int64:CIRCLES = {len(circles)}i64;",
        array("CIRCLE_SCRIPT", (tag(names[s]) for s, _ in circles), "Vowels that look like another one: script and two or three characters", 32),
        array("CIRCLE_CHARS", (c for _, f in circles for c in (*f, 0)[:3]), "", 32),
        *(f"pub fixed int64:{name} = {n}i64;" for name, n in (("SIMPLE_ARABIC", len(private[0])), ("OLD_ARABIC", sum(map(len, private))))),
        array("OLD_ARABIC_CHARS", (c for table in private for c, _ in table), "Characters in Arabic fonts for Windows 3.1: first those for Simplified Arabic, then those for Traditional Arabic", 16),
        array("OLD_ARABIC_CODES", (v for table in private for _, v in table), "Where these fonts have them", 16),
        f"pub fixed uint32:ARABIC_FORMS_FROM = {first_form}u32;", f"pub fixed int64:ARABIC_FORMS_COUNT = {len(forms) // 4}i64;",
        array("ARABIC_FORMS", forms, "The characters for the first, middle, last and lone form of each letter, 0 for none", 16),
        *(f"pub fixed int64:ARABIC_{name} = {len(l)}i64;" for name, l in zip(("TRIPLES", "PAIRS", "MARK_PAIRS"), ligatures)),
        array("ARABIC_LIGATURES", (v for table in ligatures for l in table for v in l), "First those of three characters, then those of two, then those of two marks: the characters, the third 0 when there\n"
              "// are two, and the ligature. In order of the first character.", 16),
        f"pub fixed int64:WINDOWS_1256_SIZE = {len(page)}i64;",
        array("WINDOWS_1256_LOOKUPS", page, "A `GSUB` table for Arabic fonts whose glyphs are the characters of this code page. Its lookups are for `rlig`, `init`, `medi`, `fina` and `rlig`.")])


def main() -> None:
    if sys.argv[1:] not in ([], ["--check"]):
        sys.exit(__doc__)
    for name, text in ("norm_tables_u18", norm_tables()), ("script_join_tables_u18", script_tables()):
        target = ROOT / f"src/ucd/{name}.npk"
        if sys.argv[1:]:
            if target.read_text() != text:
                sys.exit(f"{target.name} isn't what tools/gen_unicode_shaping_tables.py makes")
        else:
            target.write_text(text)
            print(f"{target}: {len(text)} bytes")


if __name__ == "__main__":
    main()

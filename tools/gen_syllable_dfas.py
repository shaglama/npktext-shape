#!/usr/bin/env python3
"""tools/gen_syllable_dfas.py [--check]

Makes src/ucd/syllable_dfa_tables_u18.npk: the machines that cut Indic, Khmer, Myanmar and USE text into syllables. The expressions are
those of HarfBuzz's hb-ot-shaper-*-machine.rl (MIT licence, see NOTICE), read from the pinned source (tests/assets.lock). Ragel isn't needed:
this script turns an expression into a machine by the textbook, positions to sets of positions, and then joins states that can't be told
apart. --check only compares with the file that is there."""

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from assets import asset

MACHINES = "indic", "use", "myanmar", "khmer"
TARGET = ROOT / "src/ucd/syllable_dfa_tables_u18.npk"
CATEGORIES = 64         # more than any number of a category


class Grammar:
    """The Ragel source of one machine: the numbers of its categories, its definitions, and the alternatives of its scanner."""

    def __init__(self, name: str):
        source = (asset("harfbuzz") / f"hb-ot-shaper-{name}-machine.rl").read_text()
        kinds = re.search(rf"enum {name}_syllable_type_t {{(.*?)}};", source, re.S)[1]
        self.kinds = re.findall(rf"\b({name}_\w+)", kinds)
        text = max(re.findall(r"^%%{\n(.*?)^}%%", source, re.S | re.M), key=len)
        text = re.sub(r"#[^\n]*", "", text)
        self.categories = {n: int(v) for n, v in re.findall(r"export\s+(\w+)\s*=\s*(\d+)\s*;", text)}
        text = re.sub(r"export[^;]*;", "", text)
        before, scanner = text.split("main := |*")
        self.definitions = {n: tokens(e) for n, e in re.findall(r"(\w+)\s*=([^;]*);", before)}
        rules = re.findall(r"([^;{}]*?)=>\s*{\s*found_syllable\s*\((\w+)\)", scanner)
        self.rules = [(tokens(expression.lstrip("; \t\n}")), self.kinds.index(kind)) for expression, kind in rules]


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+|[|*+?().]", text)


class Machine:
    """States with ways that are taken for nothing, one start, and for each rule a last state."""

    def __init__(self, grammar: Grammar):
        self.grammar = grammar
        self.free: list[list[int]] = []                 # state -> states reached for nothing
        self.steps: list[list[tuple[frozenset, int]]] = []
        self.start = self.state()
        self.ends = {}
        for rule, (expression, kind) in enumerate(grammar.rules):
            first, last = self.parse(expression)
            self.free[self.start].append(first)
            self.ends[last] = (rule, kind)

    def state(self) -> int:
        self.free.append([])
        self.steps.append([])
        return len(self.free) - 1

    def parse(self, expression: list[str]) -> tuple[int, int]:
        rest = expression[::-1]
        found = self.union(rest)
        assert not rest, rest
        return found

    def union(self, rest: list[str]) -> tuple[int, int]:
        first, last = self.state(), self.state()
        while True:
            a, b = self.row(rest)
            self.free[first].append(a)
            self.free[b].append(last)
            if not rest or rest[-1] != "|":
                return first, last
            rest.pop()

    def row(self, rest: list[str]) -> tuple[int, int]:
        first = last = self.state()
        while rest and rest[-1] not in "|)":
            if rest[-1] == ".":
                rest.pop()
                continue
            a, b = self.atom(rest)
            while rest and rest[-1] in "*+?":
                sign = rest.pop()
                c, d = self.state(), self.state()
                self.free[c].append(a)
                self.free[b].append(d)
                if sign in "*?":
                    self.free[c].append(d)
                if sign in "*+":
                    self.free[b].append(a)
                a, b = c, d
            self.free[last].append(a)
            last = b
        return first, last

    def atom(self, rest: list[str]) -> tuple[int, int]:
        name = rest.pop()
        if name == "(":
            found = self.union(rest)
            assert rest.pop() == ")"
            return found
        if name in self.grammar.definitions and name not in self.grammar.categories:
            return self.parse(self.grammar.definitions[name])
        first, last = self.state(), self.state()
        self.steps[first].append((frozenset(range(CATEGORIES)) if name == "any" else frozenset([self.grammar.categories[name]]), last))
        return first, last

    def closed(self, states: set[int]) -> frozenset[int]:
        seen, todo = set(states), list(states)
        while todo:
            for state in self.free[todo.pop()]:
                if state not in seen:
                    seen.add(state)
                    todo.append(state)
        return frozenset(seen)

    def determined(self) -> tuple[list[list[int]], list[int]]:
        """Rows of next states for each category, 0 for none, and the kind that each state accepts plus 1. State 1 is the start."""
        order = [frozenset(), self.closed({self.start})]
        numbers = {s: i for i, s in enumerate(order)}
        rows, kinds = [], []
        for states in order:        # it grows
            row = []
            for category in range(CATEGORIES):
                after = self.closed({to for s in states for on, to in self.steps[s] if category in on})
                if after not in numbers:
                    numbers[after] = len(order)
                    order.append(after)
                row.append(numbers[after])
            rows.append(row)
            accepted = min((self.ends[s] for s in states if s in self.ends), default=None)
            kinds.append(accepted[1] + 1 if accepted else 0)
        # States are the same when they accept the same and lead to the same. Begin with all that accept the same, and split.
        group = kinds
        while True:
            keys = {}
            new = [keys.setdefault((group[i], *(group[t] for t in row)), len(keys)) for i, row in enumerate(rows)]
            if len(keys) == len(set(group)):
                break
            group = new
        assert group[0] == 0 and group[1] == 1      # both are the first of their kind
        first = [group.index(g) for g in range(len(set(group)))]
        return [[group[t] for t in rows[i]] for i in first], [kinds[i] for i in first]


def array(kind: str, name: str, values: list[int], note: str) -> str:
    out = [f"// {note}", f"pub fixed {kind}[{len(values)}]:{name} = ["]
    line = "   "
    for i, v in enumerate(values):
        cell = f" {v}{'u' + kind[4:]}" + ("," if i + 1 < len(values) else "")
        if len(line) + len(cell) > 150:
            out.append(line)
            line = "   "
        line += cell
    return "\n".join([*out, line, "];"]) + "\n"


def generated() -> str:
    out = ["mod:syllable_dfa_tables_u18;", "",
           "// Generated by tools/gen_syllable_dfas.py from the expressions of HarfBuzz 15.2.0 (hb-ot-shaper-*-machine.rl, MIT licence, see NOTICE).",
           "// Do not edit by hand. For each machine: the class of a category, the next state for each state and class, 0 for none, and the kind of",
           "// syllable that ends in a state, plus 1. State 1 is the start.", ""]
    grammars = {name: Grammar(name) for name in MACHINES}
    shared = {}
    for name in MACHINES:
        if name != "use":
            for category, number in grammars[name].categories.items():
                assert shared.setdefault(category, number) == number, category
    for prefix, title, numbers in ("OT", "Categories of Indic, Khmer and Myanmar", shared), ("USE", "Categories of the Universal Shaping Engine", grammars["use"].categories):
        out.append(f"// {title}")
        out += [f"pub fixed uint8:{prefix}_{n.upper()} = {v}u8;" for n, v in sorted(numbers.items(), key=lambda x: (x[1], x[0]))]
        out.append("")
    for name in MACHINES:
        grammar = grammars[name]
        rows, kinds = Machine(grammar).determined()
        columns, classes = [], []
        for category in range(CATEGORIES):
            column = [row[category] for row in rows]
            if column not in columns:
                columns.append(column)
            classes.append(columns.index(column))
        assert len(rows) < 256
        upper = name.upper()
        out += [f"pub fixed int64:{kind.upper()} = {i}i64;" for i, kind in enumerate(grammar.kinds)]
        out.append(f"pub fixed int64:{upper}_CLASSES = {len(columns)}i64;")
        out.append(array("uint8", f"{upper}_CLASS", classes, "Of each category"))
        out.append(array("uint8", f"{upper}_NEXT", [columns[c][s] for s in range(len(rows)) for c in range(len(columns))], f"{len(rows)} states"))
        out.append(array("uint8", f"{upper}_KIND", kinds, "Of each state"))
    return "\n".join(out)


def main() -> None:
    text = generated()
    if sys.argv[1:] == ["--check"]:
        if TARGET.read_text() != text:
            sys.exit(f"{TARGET.name} isn't what tools/gen_syllable_dfas.py makes")
    elif sys.argv[1:]:
        sys.exit(__doc__)
    else:
        TARGET.write_text(text)
        print(f"{TARGET}: {len(text)} bytes")


if __name__ == "__main__":
    main()

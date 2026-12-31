"""What the drivers tests/wpNN_*.py share: building and running a test program, the proof gate, and the
references: fontTools, and HarfBuzz as a shared library. `python3 tests/suite.py --references` makes these in ~/.cache/npktext-shape."""

from concurrent.futures import ThreadPoolExecutor
import atexit
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from assets import STAMP, asset

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CACHE = Path.home() / ".cache/npktext-shape"
LEVELS = "O0", "O2"
SIBLINGS = "npkcompress", "npktext-bidi"


def enum(name: str, source: str) -> list[str]:
    """The variants of an enum of the library, in the order of their numbers."""
    body = re.search(rf"enum:{name} = {{(.*?)}};", (ROOT / "src" / source).read_text(), re.S)[1]
    return re.findall(r"(\w+);", re.sub("//.*", "", body))


for modules in CACHE.glob(f"venv/lib/python3.{sys.version_info.minor}/site-packages"):
    sys.path.insert(0, str(modules))


def sources_hash() -> str:
    """Of everything that a program of the tests is built from."""
    total = hashlib.sha256()
    for folder in ROOT / "src", ROOT / "tests", ROOT / "scripts", *(ROOT.parent / s / "src" for s in SIBLINGS):
        for path in sorted(p for p in folder.rglob("*") if p.suffix in (".npk", ".sh")):
            total.update(f"{path}\n".encode() + path.read_bytes())
    total.update((ROOT / "nitpick.toml").read_bytes() + str(shutil.which("npkc")).encode())
    return total.hexdigest()[:20]


class Program:
    """A Nitpick program, built at -O0 and -O2. The build is kept in ~/.cache/npktext-shape/build until a source changes, so
    that several drivers can share it."""

    def __init__(self, source: Path):
        self.folder = Path(tempfile.mkdtemp(prefix=f"npktext-shape-{source.stem}-"))
        atexit.register(shutil.rmtree, self.folder, ignore_errors=True)
        builds = CACHE / "build"
        kept = builds / f"{sources_hash()}-{source.stem}"
        if not kept.is_dir():
            builds.mkdir(parents=True, exist_ok=True)
            if subprocess.run([SCRIPTS / "build.sh", "-o", self.folder / "program", source], stdout=subprocess.DEVNULL).returncode:
                sys.exit(f"{source.name} does not build")
            for old in builds.iterdir():
                if time.time() - old.stat().st_mtime > 3600 and not old.name.startswith(sources_hash()):
                    shutil.rmtree(old, ignore_errors=True)
            half = Path(tempfile.mkdtemp(dir=builds))
            shutil.copytree(self.folder / "program", half, dirs_exist_ok=True)
            try:
                half.rename(kept)
            except OSError:         # another driver was faster
                shutil.rmtree(half)
        self.prefix = kept / source.stem
        self.ir = Path(f"{self.prefix}.ll")

    def run(self, *args, level: str = "O2", status: int | None = 0, timeout: float = 600) -> bytes:
        """What the program prints. An exit code other than `status` fails; None takes any below 90, failsafe's first."""
        result = subprocess.run([f"{self.prefix}.{level}", *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        good = 0 <= result.returncode < 90 if status is None else result.returncode == status
        said = result.stderr.decode(errors="replace")[-500:]
        assert good, f"{self.prefix.name}.{level} {' '.join(map(str, args))}: exit code {result.returncode} {said}"
        return result.stdout

    def both(self, *args, status: int | None = 0) -> bytes:
        """The same at -O0 and -O2, which have to print the same."""
        with ThreadPoolExecutor(2) as jobs:
            plain, fast = jobs.map(lambda level: self.run(*args, level=level, status=status), LEVELS)
        assert plain == fast, f"{self.prefix.name} {args}: -O0 and -O2 differ"
        return fast

    def batch(self, what: str | list[str], cases: list[tuple], both: bool = False, many: bool = False) -> list[tuple]:
        """Runs many cases in one process (tests/batch.npk). A case is up to six integers and then bytes, an answer is
        four integers and then bytes. With `many` a case may have any number of answers."""
        with tempfile.NamedTemporaryFile(dir=self.folder) as file:
            for *numbers, data in cases:
                file.write(struct.pack("<7q", len(data), *numbers, *[0] * (6 - len(numbers))) + data)
            file.flush()
            command = [*([what] if isinstance(what, str) else what), file.name]
            out = self.both(*command) if both else self.run(*command)
        answers, at = [], 0
        while at < len(out):
            size, *numbers = struct.unpack_from("<5q", out, at)
            answers.append((*numbers, out[at + 40:at + 40 + size]))
            at += 40 + size
        assert at == len(out) and (many or len(answers) == len(cases)), f"{what}: {len(answers)} answers to {len(cases)} cases"
        return answers

    def no_floats(self) -> None:
        """No instruction of the program works with floating point."""
        body = [line for line in self.ir.read_text().splitlines() if line.startswith("  ")]
        found = [line for line in body if re.search(r"\b(half|bfloat|float|double|fp128|x86_fp80)\b", line)]
        assert body and not found, found[:3]

    def prove(self, *entries: str, traps: str | None = None, domains: str = "", models: tuple[str, ...] = ()) -> None:
        """Every check that NIKOS makes on what these functions reach is proven. Without names: nikos_proof_harness.
        `domains="interval"` leaves out the manifest's domain, which takes long on large functions. `models` are those of
        scripts/verify_nikos.sh, without the `npk.` of both names."""
        extra = (["--traps", traps] if traps is not None else []) + (["--domains", domains] if domains else [])
        for model in models:
            extra += ["--model", "npk." + model.replace("=", "=npk.")]
        def one(entry: str) -> str:
            command = [SCRIPTS / "verify_nikos.sh", *extra, self.ir]
            if entry:
                command.append(f"npk.{self.prefix.name}.{entry}")
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert result.returncode == 0, result.stdout
            return result.stdout.strip()
        with ThreadPoolExecutor(4) as jobs:
            for line in jobs.map(one, entries or ("",)):
                print(line)


# Errors of HarfBuzz 15.2.0 that this library doesn't share. The reference is built without them: file, what is there once, what it should be.
#   A rule with text before or after it whose input doesn't fit leaves no flag that text put here can change the glyphs. The next rule sets it all the same
#   when there are more than four, and so do rules without text around them.
#   Characters above U+FFFF lose their upper bits in the search for their place in Mac Roman, and find those of others.
#   The Universal Shaping Engine passes over characters that aren't drawn before the first syllable. They keep in the place for its number what lookups before have
#   left there, which decides whether later ones see past them.
#   A rule that begins in the output and ends in the input flags nothing as unsafe to break when lookups have made the text longer, because its first place then
#   has the larger number, and the difference looks like a very long rule.
#   A Syriac abbreviation mark is as long as the word behind it, but no flag says that text put behind that word can change it.
#   Of two broken syllables that are 15 apart the second gets no dotted circle, because the numbers of syllables go from 1 to 15 and it is taken for the first.
#   No flag says that letters and joiners at the beginning of a syllable can become a part of one that is put before them. Neither for the vowels and last
#   consonants of old Hangul.
#   Whether an Indic vowel sign is at the beginning of a word depends on the glyph that is drawn before it, or on the last character of the text before. That can
#   be another one when a syllable is before it, but there is no flag for it.
HARFBUZZ_ERRORS = [
    ("hb-ot-shaper-hangul.cc", "     * this will prevent tone-mark reordering happening.\n     */\n",
     "     * this will prevent tone-mark reordering happening.\n     */\n    if (isV (u) || isT (u)) buffer->unsafe_to_concat (buffer->idx, buffer->idx + 1);\n"),
    ("hb-ot-shaper-indic.cc", "      info[start].mask |= indic_plan->mask_array[INDIC_INIT];\n",
     "    {\n      info[start].mask |= indic_plan->mask_array[INDIC_INIT];\n      if (start && (info[start - 1].syllable () & 0x0F) != indic_non_indic_cluster)\n"
     "        buffer->unsafe_to_break (start - 1, start + 1);\n    }\n"),
    *((f"hb-ot-shaper-{name}.cc", "    hb_syllabic_record_cut (buffer, start, end);\n    buffer->unsafe_to_break (start, end);\n",
       "    hb_syllabic_record_cut (buffer, start, end);\n    buffer->unsafe_to_break (start, end);\n"
       f"    if (buffer->info[start].{name}_category ()) buffer->unsafe_to_concat (start, start + 1);\n") for name in ("indic", "khmer", "myanmar", "use")),
    ("hb-ot-shaper-syllabic.cc", "    else\n      (void) buffer->next_glyph ();\n  }\n", "    else\n    {\n      last_syllable = syllable;\n      (void) buffer->next_glyph ();\n    }\n  }\n"),
    ("hb-ot-shaper-arabic.cc", "\tbuffer->unsafe_to_break (context, end);\n", "\tbuffer->unsafe_to_break (context, end);\n\tbuffer->unsafe_to_concat (context ? context - 1 : 0, end);\n"),
    ("hb-buffer.hh", "    if (unlikely (end != (unsigned) -1 && end - start > 255))\n", "    if (unlikely (end != (unsigned) -1 && (from_out_buffer && have_output ? out_len - start + (end - idx) : end - start) > 255))\n"),
    ("hb-ot-cmap-table.hh", "      unsigned c = unicode_to_macroman (codepoint);", "      unsigned c = codepoint > 0xFFFFu ? 0 : unicode_to_macroman (codepoint);"),
    ("hb-ot-layout-gsubgpos.hh", "  if (!(match_input (c,\n\t\t     inputCount, input,\n\t\t     lookup_context.funcs.match[1], lookup_context.match_data[1],\n"
     "\t\t     &match_end) && (end_index = match_end)\n",
     "  if (!((match_input (c,\n\t\t     inputCount, input,\n\t\t     lookup_context.funcs.match[1], lookup_context.match_data[1],\n"
     "\t\t     &match_end) ? (end_index = match_end) : (end_index = hb_max (match_end, end_index), 0u))\n"),
    ("hb-ot-shaper-use.cc", "  find_syllables_use (buffer);\n", "  for (unsigned int i = 0; i < buffer->len; i++) buffer->info[i].syllable() = 0;\n  find_syllables_use (buffer);\n"),
]


def harfbuzz() -> Path:
    """HarfBuzz at the pinned commit as a shared library, without the errors above and with the doors of tests/hb_internals.cc. The whole of it is one C++
    file, which is compiled once."""
    source, doors = asset("harfbuzz"), Path(__file__).with_name("hb_internals.cc")
    stamp = (source / STAMP).read_bytes() + repr(HARFBUZZ_ERRORS).encode()
    mended = CACHE / f"harfbuzz-{hashlib.sha256(stamp).hexdigest()[:12]}"
    whole = Path(f"{mended}.o")
    made = CACHE / f"libharfbuzz-{hashlib.sha256(stamp + doors.read_bytes()).hexdigest()[:12]}.so"
    flags = ["g++", "-O2", "-fPIC", "-fno-exceptions", "-fno-rtti", "-DHB_NO_MT", "-I", mended]
    if not mended.is_dir():
        half = Path(tempfile.mkdtemp(dir=CACHE))
        shutil.copytree(source, half, dirs_exist_ok=True)
        for name, wrong, right in HARFBUZZ_ERRORS:
            text = (half / name).read_text()
            assert text.count(wrong) == 1, name
            (half / name).write_text(text.replace(wrong, right))
        try:
            half.rename(mended)
        except OSError:             # another driver was faster
            shutil.rmtree(half)

    def build(target: Path, *more) -> None:
        if not target.is_file():
            half = target.with_name(f"{os.getpid()}-{target.name}")
            subprocess.run([*flags, "-o", half, *more], check=True)
            half.rename(target)

    build(whole, "-c", mended / "harfbuzz.cc")
    build(made, "-shared", "-fno-access-control", doors, whole)
    return made


def get_references() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "venv", CACHE / "venv"], check=True)
    subprocess.run([CACHE / "venv/bin/pip", "install", "--quiet", "--no-deps", "--only-binary=:all:", "--require-hashes",
                    "-r", ROOT / ".github/ci/requirements.txt"], check=True)
    print(f"fontTools is in {CACHE}, and HarfBuzz is {harfbuzz()}")


if __name__ == "__main__":
    if sys.argv[1:] != ["--references"]:
        sys.exit("usage: python3 tests/suite.py --references")
    get_references()

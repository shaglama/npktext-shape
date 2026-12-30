#!/usr/bin/env python3
"""The blueprint against itself and against the code: each port has one owner that provides it, no file has writers in two
tracks, every file in the repository is in the file tree, and each gate belongs to a work package."""

from pathlib import Path, PurePosixPath
import re

ROOT = Path(__file__).resolve().parents[1]
[BLUEPRINT] = (ROOT / "research").glob("*MASTER*.md")
TEXT = BLUEPRINT.read_text()


def rows(prefix: str, numbers: range, columns: int = 6) -> dict[str, list[str]]:
    """The leading columns of a table. Later cells may contain pipes."""
    found = {}
    for line in TEXT.splitlines():
        if re.match(rf"\| `{prefix}\d\d` \|", line):
            cells = [cell.strip() for cell in line.split("|", columns)[1:]]
            key = cells[0].strip("`")
            assert key not in found and len(cells) == columns, f"{key} is there twice, or its row is malformed"
            found[key] = cells
    want = [f"{prefix}{n:02}" for n in numbers]
    assert list(found) == want, f"rows of {prefix}: {sorted(set(want) ^ set(found)) or 'out of order'}"
    return found


# --- Ports and work packages
owners = {port: re.match(r"`(WP-\d\d)`", cells[2])[1] for port, cells in rows("PORT-SHAPE-", range(1, 16)).items()}
work = rows("WP-", range(32))
providers, writers, tracks, gated = {}, {}, set(), set()
for wp, cells in work.items():
    port = re.fullmatch(r"`.+ -> (NONE|PORT-SHAPE-\d\d)`", cells[4])[1]
    if port != "NONE":
        assert port not in providers, f"{port} is provided by {providers[port]} and {wp}"
        providers[port] = wp
    track = re.fullmatch(r"`(Stage [04]|Stage [123] / Track ([A-F]))`", cells[1])
    tracks.add(track[2] or track[1])
    for name in re.findall(r"`([^`]+)`", re.sub(r"\(Part[^)]*\)", "", cells[3])):
        path = PurePosixPath(name)
        for its_track, its_wp in writers.get(path, ()):
            assert its_track == (track[2] or track[1]), f"{wp} and {its_wp} both write {path}"
        writers.setdefault(path, []).append((track[2] or track[1], wp))
    gates = {f"AT-SHP-{n:02}" for a, b in re.findall(r"`AT-SHP-(\d\d)(?:\.\.(\d\d))?`", cells[5]) for n in range(int(a), int(b or a) + 1)}
    assert gates, f"{wp} names no gate"
    gated |= gates
assert owners == providers, {p: (owners[p], providers.get(p)) for p in owners if owners[p] != providers.get(p)}
assert tracks == {"Stage 0", "Stage 4", *"ABCDEF"}
assert gated == set(rows("AT-SHP-", range(1, 27), 3)), sorted(gated ^ set(rows("AT-SHP-", range(1, 27), 3)))

# --- The file tree
start = TEXT.index("### 3.1")
tree, folders = set(), []
for line in TEXT[start:TEXT.index("\n### ", start + 5)].splitlines():
    if m := re.match(r"((?:│   |    )*)[├└]── ([\w./*,{} -]+?)(?:\s+#.*)?$", line):
        depth = len(m[1]) // 4
        for name in re.split(r", | / ", m[2].strip()):
            folders[depth:] = [name.strip("/")]
            if not name.endswith("/"):
                tree.add("/".join(folders))
there = {str(p.relative_to(ROOT)) for folder in ("src", "tools", "scripts") for p in (ROOT / folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts}
assert there <= tree, f"not in the file tree: {sorted(there - tree)}"

# --- The gates that scripts/ci.sh names
unknown = set(re.findall(r"AT-SHP-\d\d", (ROOT / "scripts/ci.sh").read_text())) - gated
assert not unknown, f"scripts/ci.sh names {sorted(unknown)}"
print(f"AT-SHP-02 PASS: 32 work packages, 15 ports and 26 gates fit together; {len(there)} of {len([p for p in tree if p.startswith(('src/', 'tools/', 'scripts/'))])} files are there")

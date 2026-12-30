#!/usr/bin/env python3
"""WP-01: tags, fixed-point numbers, limits, and a session's files, faces and fonts, run at -O0 and -O2 and proven with NIKOS."""

from pathlib import Path

from suite import Program

program = Program(Path(__file__).with_suffix(".npk"))
program.both()
program.no_floats()
program.prove(domains="interval")
print("WP-01 PASS: faces and fonts come and go, an old handle finds nothing, and a file goes with its last face")

Model: Neon
Date: 2026-12-27

# `shaglama/npktext-shape` Phase-0 Bootstrap Checklist

- **Upstream Repository**: `https://github.com/shaglama/npktext-shape` (skeleton commit `c7bd6c318bd0ff32146dcdff42f56fd32cf34dc1`)
- **Ecosystem Build Tier**: `Tier 0` (Linux-only)
- **Scope**: `32` Work Packages | `15` Frozen Interface Ports | `26` Acceptance Gates

## Included Blueprints
- `research/NPKTEXT-SHAPE-MASTER-BLUEPRINT.md`

## Phase-0 Seeds

Each seed compiles with `npkc --extra-picky=no-wildx`, links and exits `0` at `-O0` and `-O2`. A NIKOS pass covers the calls the seed's harness makes with its fixed arguments; it does not cover every input or Nitpick's own traps (`IntOverflow`, `ShiftRange`, ...). See the header of `scripts/verify_seed.sh`.

- `src/seed/npktext_shape_seed.npk`: NIKOS `0` errors, `0` warnings (`166` checks: `51` `Ok`, `115` `Unreachable`)

## Quick Verification Command
```bash
./scripts/verify_seed.sh                  # skips NIKOS, out loud, when it is not installed
./scripts/verify_seed.sh --require-nikos  # CI and before landing
```

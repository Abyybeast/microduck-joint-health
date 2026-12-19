"""Write the M3 tuning/test split, once, before anything is tuned (PLAN.md, M3).

Usage:  python scripts/m3_make_split.py
Writes: data/m3_split.json  (refuses to overwrite it)

The split is by whole run: tuning seeds 1000 and up, test seeds 2000 and up, and the
test severities are never used for tuning. docs/m3_design.md explains every draw.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from joint_health import dataset, evaluate

REPO = Path(__file__).resolve().parents[1]
SPLIT = REPO / "data" / "m3_split.json"


def main() -> int:
    specs = dataset.make_split()
    path = dataset.save_split(SPLIT, specs)
    rows = []
    for split in ("tuning", "test"):
        runs = [s for s in specs if s.split == split]
        kinds = Counter(s.fault.kind if s.fault else "healthy" for s in runs)
        severities = {kind: sorted({s.fault.severity for s in runs if s.fault and s.fault.kind == kind})
                      for kind in kinds if kind != "healthy"}
        rows.append([split, len(runs), f"{runs[0].seed} to {runs[-1].seed}",
                     ", ".join(f"{k} {kinds[k]}" for k in kinds),
                     "; ".join(f"{k} {', '.join(f'{v:g}' for v in vs)}" for k, vs in severities.items())])
    print(evaluate.markdown_table(["Split", "Runs", "Seeds", "Runs by kind", "Severities"], rows))
    print(f"wrote {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

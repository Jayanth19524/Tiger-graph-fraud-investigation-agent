import sys, collections
from pathlib import Path
from onboarding.ddl import parse_ddl
from onboarding.ground_truth import parse_ground_truth

root = Path(__file__).resolve().parents[1] / "dataset"
for f in sorted(root.glob("bank*.gsql")):
    d, gt = parse_ddl(f), parse_ground_truth(f)
    kinds = collections.Counter(v["kind"] for v in gt.values())
    print(f"{f.name}: graph={d['graph']} vertices={len(d['vertices'])} edges={len(d['edges'])} "
          f"attrs={sum(len(a) for a in d['vertices'].values())} | ground truth concepts={len(gt)} {dict(kinds)}")
if len(sys.argv) > 1:
    f = root / sys.argv[1]
    for k, v in parse_ground_truth(f).items():
        print(f"  {k:32s} {v['kind']:12s} {v['source'][:90]}")

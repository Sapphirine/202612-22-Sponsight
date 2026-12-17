"""Gate before 10_merge_llm.py: every post in out/candidates.jsonl must have a Claude label in data/labels_llm.csv.
Labeling is the one step that costs money and needs an API key, so the pipeline never runs it on its own.
If labels are missing, run it yourself:  cd out && ANTHROPIC_API_KEY=... python3 label_llm.py   then copy out/labels_llm.csv to data/."""
import json, sys, os
import pandas as pd
ids = [json.loads(l)["id"] for l in open("out/candidates.jsonl")]
have = set(pd.read_csv("data/labels_llm.csv").id) if os.path.exists("data/labels_llm.csv") else set()
missing = [i for i in ids if i not in have]
if missing:
    print(f"{len(missing)} of {len(ids)} posts have no Claude label yet. Run out/label_llm.py (needs ANTHROPIC_API_KEY), copy labels_llm.csv to data/, then rerun.")
    sys.exit(2)
print(f"all {len(ids)} candidate posts have a Claude label")

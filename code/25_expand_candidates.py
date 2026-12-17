"""Expansion step 3: US filter, keyword-rule labels, and the candidate sentences for Claude (same screen as 09_make_candidates.py)."""
import sys, re, json, hashlib, pandas as pd
sys.path.insert(0, "../sponsight/code")
from geo import geo
from rule_labels import label
LOOSE = re.compile(r"sponsor|visa|work authori[sz]ation|authori[sz]ed to work|eligible to work|right to work|immigration|h-?1b|\bopt\b|\bcpt\b|work permit|employment eligibility", re.I)
df = pd.read_parquet("expand/posts_new.parquet")
df["geo"] = df.location.map(geo)
res = df.text.map(label); df["label_rule"] = [r[0] for r in res]; df["evidence_rule"] = [r[1] for r in res]
df["id"] = [hashlib.md5((a + b + str(j)).encode()).hexdigest()[:12] for a, b, j in zip(df.source, df.board, df.job_id)]
df.drop(columns=["text"]).to_parquet("expand/post_labels_rule_new.parquet", index=False)
print("posts", len(df), "| geo:", df.geo.value_counts().to_dict(), "| employers", df.fein.nunique(), "| US employers", df[df.geo == "US"].fein.nunique())
us = df[df.geo == "US"]; print("rule labels (US):", us.label_rule.value_counts().to_dict())
out = []
for _, r in us.iterrows():
    t = r.text; ms = list(LOOSE.finditer(t))
    if not ms: continue
    a = max(0, ms[0].start() - 250); b = min(len(t), ms[-1].end() + 250)
    if b - a > 900: b = a + 900
    out.append(dict(id=r.id, company=r.company, title=r.title, url=r.url, context=t[a:b].strip()))
import os; os.makedirs("expand/pack", exist_ok=True)
with open("expand/pack/candidates.jsonl", "w") as f:
    for o in out: f.write(json.dumps(o, ensure_ascii=False) + "\n")
uniq = {re.sub(r"\s+", " ", o["context"].strip().lower()) for o in out}
print("candidate posts:", len(out), "| unique texts to label:", len(uniq), "| est. tokens in:", len(uniq) * 510, "out:", len(uniq) * 50)

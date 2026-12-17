"""Select posts that mention sponsorship / work authorization anywhere (loose screen) and cut a short context window around the mention."""
import re, json, hashlib, pandas as pd
LOOSE = re.compile(r"sponsor|visa|work authori[sz]ation|authori[sz]ed to work|eligible to work|right to work|immigration|h-?1b|\bopt\b|\bcpt\b|work permit|employment eligibility", re.I)
df = pd.read_parquet("data/posts.parquet"); out = []
for _, r in df.iterrows():
    t = r.text; ms = list(LOOSE.finditer(t))
    if not ms: continue
    a = max(0, ms[0].start() - 250); b = min(len(t), ms[-1].end() + 250)
    if b - a > 900: b = a + 900
    ctx = t[a:b].strip()
    out.append(dict(id=hashlib.md5((r.source + r.board + str(r.job_id)).encode()).hexdigest()[:12], company=r.company, title=r.title, url=r.url, context=ctx))
with open("out/candidates.jsonl", "w") as f:
    for o in out: f.write(json.dumps(o, ensure_ascii=False) + "\n")
print(len(out), "of", len(df), "posts;", sum(len(o["context"]) for o in out) // 4, "approx tokens")

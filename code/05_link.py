"""Link posting companies to LCA employer names. Exact-name baseline + fuzzy candidates (rapidfuzz)."""
import re, glob, pandas as pd
from rapidfuzz import fuzz
SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|holdings|holding|technologies|technology|labs|group|usa|us|opco|the)\b"
def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower()); s = re.sub(SUF, " ", s); return re.sub(r"\s+", " ", s).strip()
lca = pd.concat([pd.read_parquet(f, columns=["EMPLOYER_NAME","TRADE_NAME_DBA"]) for f in sorted(glob.glob("data/parq/*.parquet"))])
emp = lca.EMPLOYER_NAME.astype(str).value_counts().rename_axis("name").reset_index(name="n")
emp["norm"] = emp.name.map(norm)
posts = pd.read_parquet("data/post_labels_rule.parquet")
cos = posts.groupby(["board","company"]).size().reset_index(name="posts")
rows = []
for _, c in cos.iterrows():
    key = norm(c.company if c.company.lower()!=c.board.lower() else c.board)
    exact = emp[emp.norm == key]
    cand = emp[(emp.norm.str.startswith(key + " ")) | (emp.norm == key)]
    fz = emp[emp.norm.map(lambda x: fuzz.token_set_ratio(key, x) >= 95 and abs(len(x) - len(key)) < 15)]
    cand = pd.concat([cand, fz]).drop_duplicates("name").sort_values("n", ascending=False).head(6)
    rows.append(dict(board=c.board, company=c.company, key=key, posts=c.posts, exact_n=int(exact.n.sum()),
                     exact_names="; ".join(exact.name.head(3)), cand_names=" | ".join(f"{r['name']} ({r.n})" for _, r in cand.iterrows())))
out = pd.DataFrame(rows); out.to_csv("data/company_candidates.csv", index=False)
pd.set_option("display.width", 250, "display.max_colwidth", 110, "display.max_rows", 100)
print(out[["company","exact_n","cand_names"]].to_string())
print("unique employers", len(emp), "files", len(glob.glob("data/parq/*.parquet")))

"""Round 2 hand labeling: 30 NEW US posts per person, drawn after the geo fix, excluding every post and
every text template used in round 1. Does NOT touch the round-1 keys. Output: out/label_posts_round2_*.xlsx
and the private key data/label_key_posts_round2.csv (contains model labels; never give it to annotators)."""
import re, numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
rng = np.random.default_rng(2026)
norm_txt = lambda s: re.sub(r"\s+", " ", str(s).lower()).strip()
P = pd.read_parquet("data/post_labels.parquet"); C = pd.read_json("out/candidates.jsonl", lines=True)[["id", "context", "url"]]
P = P.merge(C, on="id", how="left", suffixes=("", "_c")); P["ctx_key"] = np.where(P.screened, P.context.fillna("").map(norm_txt), "u:" + P.id)
K1 = pd.read_csv("data/label_key_posts.csv"); old_ids = set(K1.id); old_co = set(K1.company)
old_ctx = set(P[P.id.isin(old_ids)].ctx_key)
P = P[(P.geo == "US") & ~P.id.isin(old_ids) & ~P.ctx_key.isin(old_ctx)]
S = P[P.screened]; used = set(); pc = {}
def pick(df, n):
    out = []
    # companies not seen in round 1 first, then the rest
    df = df.assign(new=~df.company.isin(old_co)).sample(frac=1, random_state=int(rng.integers(1e6))).sort_values("new", ascending=False, kind="stable")
    for _, r in df.iterrows():
        if len(out) >= n: break
        if r.ctx_key in used or pc.get(r.company, 0) >= 3: continue
        out.append(r); used.add(r.ctx_key); pc[r.company] = pc.get(r.company, 0) + 1
    return out
sel = []
for cls, n in [("explicit_yes", 12), ("explicit_no", 16), ("auth_required", 16), ("silent", 8)]:
    sel += [(r, "screened") for r in pick(S[S.label == cls], n)]
sel += [(r, "unscreened") for r in pick(P[~P.screened], 8)]
rows = pd.DataFrame([dict(id=r.id, company=r.company, title=r.title, url=r.url, context=(r.context if k == "screened" else ""), kind=k,
                          llm=r.label, rule=r.label_rule, llm_quote=r.evidence, llm_role_specific=r.role_specific, new_company=bool(r.new)) for r, k in sel])
rows = rows.sample(frac=1, random_state=11).reset_index(drop=True); rows["no"] = np.arange(1, len(rows) + 1)
rows["annotator"] = np.where(rows.no % 2 == 1, "Nuo", "Yizhi")
rows.drop(columns=["context"]).to_csv("data/label_key_posts_round2.csv", index=False)
print(len(rows), rows.llm.value_counts().to_dict(), rows.kind.value_counts().to_dict(), "new companies:", int(rows.new_company.sum()), "companies:", rows.company.nunique())
print(rows.groupby("annotator").size().to_dict())
src = open("code/11_make_label_sheets.py").read()
exec(src[src.index("HEAD = PatternFill"):src.index("for name, fn in")])
guide = [l.replace("label 50 job posts", "label about 30 job posts").replace("1.5 to 2 hours for 50 rows", "about 1 hour for 30 rows") for l in POST_GUIDE]
guide.insert(1, "This is ROUND 2: new posts, different from the ones you labeled in round 1. Same rules as round 1. Do not look at any model output.")
for name in ["Nuo", "Yizhi"]:
    wb = Workbook(); instr(wb, guide); wb.active["A1"].value = "Hand labeling round 2: sponsorship language in job posts (" + name + ")"
    d = rows[rows.annotator == name]
    sheet(wb, "posts", ["#", "Company", "Job title", "Post link", "Text near the mention", "YOUR LABEL", "Key sentence", "Limited to this role/program?"],
          [[int(r.no), r.company, r.title, r.url, (r.context if r.context else "(no keywords found by our screen: open the link and Ctrl+F)"), "", "", ""] for r in d.itertuples()],
          [5, 16, 28, 34, 90, 16, 50, 16], ["F", "H"], [["explicit_yes", "explicit_no", "auth_required", "silent", "unsure"], ["yes", "no", "na"]], [5, 6, 7])
    wb.save(f"out/label_posts_round2_{name}.xlsx")

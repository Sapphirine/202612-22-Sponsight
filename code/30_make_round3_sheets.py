"""Round 3 hand labeling, on the 680 ADDED employers only (their Claude labels and name matches were never hand-checked).
60 posts (30 per person) + 40 employer matches (20 per person), in one workbook per person. Private keys stay in the cloud."""
import re, glob, numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
rng = np.random.default_rng(1211)
norm_txt = lambda s: re.sub(r"\s+", " ", str(s).lower()).strip()
P = pd.read_parquet("expand/post_labels_new.parquet"); P = P[~P.board.isin(set(pd.read_csv("../sponsight/data/company_map.csv").board))]
P = P[P.geo == "US"].merge(pd.read_json("expand/pack/candidates.jsonl", lines=True)[["id", "context"]], on="id", how="left")
P["ctx_key"] = np.where(P.screened, P.context.fillna("").map(norm_txt), "u:" + P.id.astype(str))
S = P[P.screened].copy(); used = set(); pc = {}
def pick(df, n):
    out = []
    for _, r in df.sample(frac=1, random_state=int(rng.integers(1e6))).iterrows():
        if len(out) >= n: break
        if r.ctx_key in used or pc.get(r.board, 0) >= 2: continue
        out.append(r); used.add(r.ctx_key); pc[r.board] = pc.get(r.board, 0) + 1
    return out
direct_no = S[(S.label == "explicit_no") & (S.label_pre_fix == "explicit_no")]; rule_no = S[(S.label == "explicit_no") & (S.label_pre_fix != "explicit_no")]
sel = []
for name, df, n in [("no_by_claude", direct_no, 12), ("no_by_rule_override", rule_no, 12), ("yes", S[S.label == "explicit_yes"], 12),
                    ("auth", S[S.label == "auth_required"], 12), ("silent_with_keywords", S[S.label == "silent"], 12)]:
    sel += [(r, name) for r in pick(df, n)]
rows = pd.DataFrame([dict(id=r.id, company=r.company, board=r.board, title=r.title, url=r.url, context=r.context, group=g, claude=r.label, claude_before_fix=r.label_pre_fix,
                          rule=r.label_rule, claude_quote=r.evidence, claude_role_specific=r.role_specific) for r, g in sel]).sample(frac=1, random_state=3).reset_index(drop=True)
rows["no"] = np.arange(1, len(rows) + 1); rows["annotator"] = np.where(rows.no % 2 == 1, "Nuo", "Yizhi")
rows.drop(columns=["context"]).to_csv("expand/label_key_posts_round3.csv", index=False)
print("posts", len(rows), rows.group.value_counts().to_dict(), "employers", rows.board.nunique(), rows.groupby("annotator").size().to_dict())
# ---- pairs: random employer matches among the added boards ----
B = pd.read_csv("expand/boards_clean.csv").drop_duplicates("token"); B = B[B.token.isin(set(P.board))]
pr = B.sample(n=40, random_state=77).reset_index(drop=True)
cols = ["EMPLOYER_NAME", "EMPLOYER_CITY", "EMPLOYER_STATE", "JOB_TITLE"]; need = set(pr["name"])
L = pd.concat([pd.read_parquet(f, columns=cols) for f in sorted(glob.glob("../sponsight/data/parq/*.parquet"))]); L = L[L.EMPLOYER_NAME.isin(need)]
info = {n: dict(loc=", ".join(f"{a}, {b}" for (a, b), _ in g.groupby(["EMPLOYER_CITY", "EMPLOYER_STATE"]).size().sort_values(ascending=False).head(2).items()),
                titles="; ".join(g.JOB_TITLE.astype(str).value_counts().head(3).index), n=len(g)) for n, g in L.groupby("EMPLOYER_NAME")}
url = P.drop_duplicates("board").set_index("board").url.to_dict(); disp = P.drop_duplicates("board").set_index("board").company.to_dict()
pr["company"] = pr.token.map(lambda t: disp.get(t, t)); pr["job_url"] = pr.token.map(url)
pr["loc"] = pr["name"].map(lambda n: info.get(n, {}).get("loc", "")); pr["titles"] = pr["name"].map(lambda n: info.get(n, {}).get("titles", "")); pr["lca_n"] = pr["name"].map(lambda n: info.get(n, {}).get("n", 0))
print("pairs with LCA detail:", int((pr.lca_n > 0).sum()), "of", len(pr))
pr = pr.sample(frac=1, random_state=4).reset_index(drop=True); pr["no"] = np.arange(1, len(pr) + 1); pr["annotator"] = np.where(pr.no % 2 == 1, "Nuo", "Yizhi")
pr.to_csv("expand/label_key_pairs_round3.csv", index=False); print(pr.groupby("annotator").size().to_dict(), pr.method.value_counts().to_dict())
src = open("../sponsight/code/11_make_label_sheets.py").read(); exec(src[src.index("HEAD = PatternFill"):src.index("for name, fn in")])
guide = ["ROUND 3 (last one). Two tabs after this page: 'posts' (30 job posts) and 'pairs' (20 company matches). About 1 hour in total. These are NEW companies, different from rounds 1 and 2.",
         "Same rules as before. Do not look at any model output and do not discuss labels with your teammate until you have both finished."] + \
        ["--- TAB 'posts' ---"] + [l for l in POST_GUIDE[1:-2] if not l.startswith("Time")] + ["--- TAB 'pairs' (is the job-board company the same legal employer as the name in the US Department of Labor H-1B file?) ---",
         "Column B is the company as it appears on the job board; column D is an employer name from the DOL file, with its most common city/state (E) and the three most common job titles it filed for (F).",
         "Pick in column H:  yes = same company (a US entity of the same company counts, e.g. 'Foo Labs' and 'Foo, Inc.'; a subsidiary that is the employer for the same business counts).",
         "                   no  = a different company that merely has a similar name.   unsure = you cannot tell after a 1-minute check.",
         "How to check: do the job titles and city/state fit a tech company on a job board? Open the job link (C) to see where the company is based. If still unclear, search the company name."] + \
        ["When finished: save, and send the file back (one file, both tabs)."]
guide[0] = "ROUND 3 (last one), ONE shared file. Tabs: 'posts' (60 rows) and 'pairs' (40 rows). Each of you fills ONLY the rows assigned to you (last column, blue = Nuo, orange = Yizhi): 30 posts + 20 pairs each, about 1 hour. These are NEW companies, different from rounds 1 and 2."
guide.insert(0, "title")
guide.append("Save your own copy (for example label_round3_Nuo_done.xlsx) with only your rows filled and send it back; leave the other person's rows empty.")
COL = {"Nuo": PatternFill("solid", fgColor="BDD7EE"), "Yizhi": PatternFill("solid", fgColor="F8CBAD")}
wb = Workbook(); instr(wb, guide); wb.active["A1"].value = "Hand labeling round 3, new companies (both annotators)"
rows = rows.sort_values("no")
ws = sheet(wb, "posts", ["#", "Company", "Job title", "Post link", "Text near the mention", "YOUR LABEL", "Key sentence", "Limited to this role/program?", "Assigned to"],
           [[int(r.no), r.company, r.title, r.url, r.context, "", "", "", r.annotator] for r in rows.itertuples()],
           [5, 16, 28, 34, 90, 16, 50, 16, 12], ["F", "H"], [["explicit_yes", "explicit_no", "auth_required", "silent", "unsure"], ["yes", "no", "na"]], [5, 6, 7])
for row in ws.iter_rows(min_row=2):
    row[8].fill = COL[row[8].value]; row[8].font = Font(bold=True)
pr = pr.sort_values("no")
ws = sheet(wb, "pairs", ["#", "Company on job board", "Job link", "Employer name in DOL LCA file", "Most common city, state", "Most common LCA job titles", "# LCAs (FY22-26)", "SAME COMPANY?", "Note", "Assigned to"],
           [[int(r.no), r.company, r.job_url, r.name, r.loc, r.titles, int(r.lca_n), "", "", r.annotator] for r in pr.itertuples()],
           [5, 24, 34, 34, 26, 50, 12, 16, 30, 12], ["H"], [["yes", "no", "unsure"]], [7, 8])
for row in ws.iter_rows(min_row=2):
    row[9].fill = COL[row[9].value]; row[9].font = Font(bold=True)
wb.save("expand/label_round3_both.xlsx"); print("saved both")

"""Build the two blind hand-labeling workbooks (posts, company-employer pairs) + a private answer key."""
import re, glob, json, hashlib, numpy as np, pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
rng = np.random.default_rng(7)
norm_txt = lambda s: re.sub(r"\s+", " ", str(s).lower()).strip()
# ---------------- posts ----------------
P = pd.read_parquet("data/post_labels.parquet"); C = pd.read_json("out/candidates.jsonl", lines=True)[["id", "context", "url"]]
P = P.merge(C, on="id", how="left", suffixes=("", "_c")); P["ctx_key"] = np.where(P.screened, P.context.fillna("").map(norm_txt), "u:" + P.id)
sel = []
def pick(df, n, used_ctx, per_company):
    out = []; df = df.sample(frac=1, random_state=int(rng.integers(1e6)))
    for _, r in df.iterrows():
        if len(out) >= n: break
        if r.ctx_key in used_ctx or per_company.get(r.company, 0) >= 5: continue
        out.append(r); used_ctx.add(r.ctx_key); per_company[r.company] = per_company.get(r.company, 0) + 1
    return out
used, pc = set(), {}
P = P[P.geo == "US"]; S = P[P.screened]
for cls, n in [("explicit_yes", 28), ("explicit_no", 26), ("auth_required", 27), ("silent", 15)]:
    dis = S[(S.label == cls) & (S.label_rule != cls)]; agr = S[(S.label == cls) & (S.label_rule == cls)]
    got = pick(dis, n // 2, used, pc); got += pick(agr, n - len(got), used, pc)
    if len(got) < n: got += pick(dis, n - len(got), used, pc)
    sel += [(r, "screened") for r in got]
sel += [(r, "unscreened") for r in pick(P[~P.screened], 10, used, pc)]
rows = pd.DataFrame([dict(id=r.id, company=r.company, title=r.title, url=r.url, context=(r.context if k == "screened" else ""), kind=k,
                          llm=r.label, rule=r.label_rule, llm_quote=r.evidence, llm_role_specific=r.role_specific) for r, k in sel])
rows = rows.sample(frac=1, random_state=3).reset_index(drop=True); rows["no"] = np.arange(1, len(rows) + 1)
rows["annotator"] = np.where(rows.no % 2 == 1, "Nuo", "Yizhi")
rows.drop(columns=["context"]).to_csv("data/label_key_posts.csv", index=False)       # PRIVATE: contains model labels
# ---------------- pairs ----------------
SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower()); s = re.sub(SUF, " ", s); return re.sub(r"\s+", " ", s).strip()
cm = pd.read_csv("data/company_map.csv").fillna(""); cand = pd.read_csv("data/company_candidates.csv").fillna("")
pairs = []
for _, c in cand.iterrows():
    m = cm[cm.board == c.board].iloc[0]; keys = [k for k in m["keys"].split(";") if k] if m.method != "no match" else []
    for part in [p for p in c.cand_names.split(" | ") if p]:
        name = part.rsplit(" (", 1)[0].strip(); k = norm(name)
        sysacc = any(k == x or k.startswith(x + " ") for x in keys); base = (k == norm(c.company if c.company.lower() != c.board.lower() else c.board))
        pairs.append(dict(board=c.board, company=c.company, employer=name, sys=sysacc, base=base))
pairs = pd.DataFrame(pairs).drop_duplicates(["board", "employer"])
for e in range(1):
    pass
need = set(pairs.employer)
cols = ["EMPLOYER_NAME", "EMPLOYER_CITY", "EMPLOYER_STATE", "JOB_TITLE"]
L = pd.concat([pd.read_parquet(f, columns=cols) for f in sorted(glob.glob("data/parq/*.parquet"))]); L = L[L.EMPLOYER_NAME.isin(need)]
info = {n: dict(loc=", ".join(f"{a}, {b}" for (a, b), _ in g.groupby(["EMPLOYER_CITY", "EMPLOYER_STATE"]).size().sort_values(ascending=False).head(2).items()),
                titles="; ".join(g.JOB_TITLE.astype(str).value_counts().head(3).index), n=len(g)) for n, g in L.groupby("EMPLOYER_NAME")}
pairs["loc"] = pairs.employer.map(lambda n: info.get(n, {}).get("loc", "")); pairs["titles"] = pairs.employer.map(lambda n: info.get(n, {}).get("titles", ""))
pairs["lca_n"] = pairs.employer.map(lambda n: info.get(n, {}).get("n", 0))
posts_url = P.drop_duplicates("board").set_index("board").url.to_dict(); pairs["job_url"] = pairs.board.map(posts_url)
g1 = pairs[pairs.sys & pairs.base]; g2 = pairs[pairs.sys & ~pairs.base]; g3 = pairs[~pairs.sys]
take = lambda d, n: d.sample(n=min(n, len(d)), random_state=5)
ps = pd.concat([take(g1, 40), take(g2, 20), take(g3, 40)])
if len(ps) < 100: ps = pd.concat([ps, take(pairs.drop(ps.index), 100 - len(ps))])
ps = ps.sample(frac=1, random_state=9).reset_index(drop=True); ps["no"] = np.arange(1, len(ps) + 1); ps["annotator"] = np.where(ps.no % 2 == 1, "Nuo", "Yizhi")
ps.to_csv("data/label_key_pairs.csv", index=False)                                 # PRIVATE
print("posts", rows.kind.value_counts().to_dict(), rows.llm.value_counts().to_dict()); print("pairs", len(ps), "sys&base", int((ps.sys & ps.base).sum()), "sys only", int((ps.sys & ~ps.base).sum()), "rejected", int((~ps.sys).sum()))
# ---------------- workbooks ----------------
HEAD = PatternFill("solid", fgColor="1F3864"); INP = PatternFill("solid", fgColor="FFF2CC")
def sheet(wb, title, header, data, widths, dv_cols, dvs, inp_cols):
    ws = wb.create_sheet(title); ws.append(header)
    for c in ws[1]: c.font = Font(bold=True, color="FFFFFF"); c.fill = HEAD; c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in data: ws.append(r)
    for i, w in enumerate(widths, 1): ws.column_dimensions[chr(64 + i)].width = w
    for row in ws.iter_rows(min_row=2):
        ws.row_dimensions[row[0].row].height = 150
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
        for ci in inp_cols: row[ci].fill = INP
    for col, vals in zip(dv_cols, dvs):
        dv = DataValidation(type="list", formula1='"' + ",".join(vals) + '"', allow_blank=True); ws.add_data_validation(dv); dv.add(f"{col}2:{col}{len(data) + 1}")
    ws.freeze_panes = "C2"; return ws
def instr(wb, lines):
    ws = wb.active; ws.title = "READ FIRST"; ws.column_dimensions["A"].width = 130
    for l in lines: ws.append([l]); ws.cell(ws.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")
    ws["A1"].font = Font(bold=True, size=14)
POST_GUIDE = [
 "Task 1: label 50 job posts (your tab). Do NOT look at any model output. Label only from what the text says.",
 "For each row, read the text near the mention (column E). If it is cut off or says '(no keywords found...)', open the link in column D and press Ctrl+F for: sponsor, visa, authorized, authorised, work permit, immigration.",
 "Pick ONE label in column F:",
 "  explicit_yes  = the employer says it WILL sponsor / offers visa or immigration support for this role.  e.g. 'We sponsor visas', 'Visa sponsorship is available', 'we offer immigration support'.",
 "  explicit_no   = the employer says it will NOT / cannot sponsor, or the role is not eligible for sponsorship.  e.g. 'We are unable to sponsor visas', 'This role is not eligible for visa sponsorship', 'must be authorized to work without sponsorship'.",
 "  auth_required = it only requires work authorization, and says nothing about whether it sponsors.  e.g. 'Must be legally authorized to work in the US'.",
 "  silent        = nothing about sponsoring or work authorization for the candidate.  Also use silent when the word 'visa' or 'sponsor' appears about something else (a credit card, a clearance, a sports sponsor, a company's own sponsorship of an event).",
 "  unsure        = you honestly cannot decide. Use it sparingly (we count it).",
 "Rules for mixed cases: if the text says BOTH 'must be authorized to work' AND 'we cannot sponsor' -> explicit_no. If it says 'we sponsor' AND requires authorization -> explicit_yes. A security CLEARANCE is not visa sponsorship.",
 "Column G: copy-paste the one sentence you based your label on (leave empty for silent).",
 "Column H: is the statement limited to this role / a program (interns, fellows, a specific team) rather than a company-wide policy?  yes / no / na (na when silent or auth_required).",
 "Time: about 2 minutes per row, 1.5 to 2 hours for 50 rows. Label in one sitting if you can, so you stay consistent. Do not discuss labels with your teammate until both are done.",
 "When finished: save, and send the file back."]
PAIR_GUIDE = [
 "Task 2: decide whether a company on a job board is the SAME legal employer as a name in the US Department of Labor LCA (H-1B) filings. 50 rows in your tab. Do NOT look at any model output.",
 "Column A is the company as it appears on the job board; column C is an employer name from the DOL file, with its most common city/state (D) and the three most common job titles it filed for (E).",
 "Pick in column G:  yes = same company (a US entity of the same company counts: e.g. 'Foo Labs' and 'Foo, Inc.'; a subsidiary that is the employer for the same business counts).",
 "                   no  = a different company that merely has a similar name (e.g. a clinic, a school, a consulting firm with the same first word).",
 "                   unsure = you cannot tell after a 1-minute check.",
 "How to check: look at the job titles and city/state. Does a tech company on a job board plausibly file for these titles in that city? Open the job link (B) to see where the company is based. If still unclear, search the company name + 'Inc' + city.",
 "Time: about 1.5 minutes per row, about 1 hour for 50 rows. When finished: save, and send the file back."]
for name, fn in [("Nuo", "Nuo"), ("Yizhi", "Yizhi")]:
    wb = Workbook(); instr(wb, POST_GUIDE); wb.active["A1"].value = "Hand labeling 1: sponsorship language in job posts (" + name + ")"
    d = rows[rows.annotator == name]
    sheet(wb, "posts", ["#", "Company", "Job title", "Post link", "Text near the mention", "YOUR LABEL", "Key sentence", "Limited to this role/program?"],
          [[int(r.no), r.company, r.title, r.url, (r.context if r.context else "(no keywords found by our screen: open the link and Ctrl+F)"), "", "", ""] for r in d.itertuples()],
          [5, 16, 28, 34, 90, 16, 50, 16], ["F", "H"], [["explicit_yes", "explicit_no", "auth_required", "silent", "unsure"], ["yes", "no", "na"]], [5, 6, 7])
    wb.save(f"out/label_posts_{fn}.xlsx")
    wb = Workbook(); instr(wb, PAIR_GUIDE); wb.active["A1"].value = "Hand labeling 2: is this the same employer? (" + name + ")"
    d = ps[ps.annotator == name]
    sheet(wb, "pairs", ["Company on job board", "Job link", "Employer name in DOL LCA file", "Most common city, state", "Most common LCA job titles", "# LCAs (FY22-26)", "SAME COMPANY?", "Note"],
          [[r.company, r.job_url, r.employer, r.loc, r.titles, int(r.lca_n), "", ""] for r in d.itertuples()],
          [24, 34, 34, 26, 50, 12, 16, 30], ["G"], [["yes", "no", "unsure"]], [6, 7])
    wb.save(f"out/label_pairs_{fn}.xlsx")

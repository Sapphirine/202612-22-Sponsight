"""Round 3 hand check on the added employers: 60 posts (stratified by group, so overall % is not a population estimate) and 40 company matches.
Usage: python3 31_round3_eval.py rechecked.xlsx"""
import sys, json, re, openpyxl, pandas as pd
wb = openpyxl.load_workbook(sys.argv[1], data_only=True)
def tab(n):
    ws = wb[n]; rows = list(ws.iter_rows(values_only=True)); return pd.DataFrame(rows[1:], columns=rows[0])
P = tab("posts"); Q = tab("pairs")
kp = pd.read_csv("expand/label_key_posts_round3.csv"); kq = pd.read_csv("expand/label_key_pairs_round3.csv")
P["no"] = P["#"].astype(int); kp["no"] = kp["no"].astype(int) if "no" in kp.columns else range(1, len(kp) + 1)
D = P.merge(kp.drop(columns=["annotator"], errors="ignore"), on="no", suffixes=("", "_k"))
D["human"] = D["YOUR LABEL"].astype(str).str.strip()
D = D[D.human.isin(["explicit_yes", "explicit_no", "auth_required", "silent"])].copy()
ev = D.claude_quote.fillna("")
everify = (D.claude == "auth_required") & ev.str.contains(r"e-?verify|\bI-?9\b|employment eligibility verification", case=False, regex=True) & ~ev.str.contains(r"sponsor|visa|h-?1b|immigration", case=False, regex=True)
D["claude_m4"] = D.claude.where(~everify, "silent")
out = dict(n_labeled=len(D), n_unsure=int((P["YOUR LABEL"].astype(str).str.strip() == "unsure").sum()))
for k, col in [("claude_raw", "claude_before_fix"), ("claude_after_fixes_1_to_3", "claude"), ("claude_after_everify_fix", "claude_m4"), ("keyword_rules", "rule")]:
    out[k] = dict(correct=int((D[col] == D.human).sum()), acc=float((D[col] == D.human).mean()))
out["by_group"] = {g: dict(n=int(len(x)), claude_after_fixes_1_to_3=int((x.claude == x.human).sum()), claude_after_everify_fix=int((x.claude_m4 == x.human).sum()), rules=int((x.rule == x.human).sum()))
                   for g, x in D.groupby("group")}
out["misses_after_everify_fix"] = [dict(no=int(r.no), company=r.Company, group=r.group, claude=r.claude_m4, human=r.human) for r in D[D.claude_m4 != D.human].itertuples()]
Q["no"] = Q["#"].astype(int); kq = kq.reset_index(drop=True); kq["no"] = range(1, len(kq) + 1) if "no" not in kq.columns else kq["no"].astype(int)
M = Q.merge(kq[["no", "method", "fein", "token", "name"]], on="no"); M["human"] = M["SAME COMPANY?"].astype(str).str.strip()
M = M[M.human.isin(["yes", "no"])]
out["pairs"] = dict(n=len(M), same=int((M.human == "yes").sum()), acc=float((M.human == "yes").mean()),
                    by_method={m: dict(n=int(len(x)), same=int((x.human == "yes").sum())) for m, x in M.groupby("method")},
                    wrong=[dict(company=r._2, lca_name=r._4, token=r.token, fein=r.fein) for r in M[M.human == "no"].itertuples()])
json.dump(out, open("expand/results_round3.json", "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "by_group"}, indent=1, default=str)); print(json.dumps(out["by_group"], indent=1))

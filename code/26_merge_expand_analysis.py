"""Expansion step 4: merge Claude labels for the new employers, then re-run the say-vs-do comparison on old (83), new (682 US) and combined employers."""
import json, numpy as np, pandas as pd
from scipy.stats import fisher_exact
OLD = "../sponsight/data/"; NEW = "expand/"
# ---------- merge labels exactly like 10_merge_llm.py ----------
P = pd.read_parquet(NEW + "post_labels_rule_new.parquet").rename(columns={"label_rule": "label_rule", "evidence_rule": "evidence_rule"})
# the probe also found boards already in the original 98 (databricks, sofi): those posts are already counted there, so drop the second copy
_old_boards = set(pd.read_csv(OLD + "company_map.csv").board)
_dup = P.board.isin(_old_boards); print("dropped duplicate boards (already in the original 98):", sorted(P[_dup].board.unique()), "| posts", int(_dup.sum()))
P = P[~_dup].copy()
# three auto-matches the round-3 hand check found to be a different company (CAMP, Knit, Array): drop their boards
_wrong = {"camp", "knit", "array"}
print("dropped hand-checked wrong matches:", sorted(set(P.board) & _wrong), "| posts", int(P.board.isin(_wrong).sum()))
P = P[~P.board.isin(_wrong)].copy()
L = pd.read_csv(NEW + "labels_llm_new.csv").rename(columns={"label": "label_llm", "quote": "evidence_llm"})
P = P.merge(L[["id", "label_llm", "evidence_llm", "quote_ok", "role_specific"]], on="id", how="left")
P["screened"] = P.label_llm.notna()
P["label"] = P.label_llm.fillna("silent").replace("needs_review", "silent"); P["evidence"] = P.evidence_llm.fillna("")
P["label_pre_fix"] = P.label; ev = P.evidence.fillna("")
m1 = (P.label == "auth_required") & ev.str.contains(r"(?:without|no)\s+(?:the\s+)?need\s+for\s+(?:current\s+or\s+future\s+)?(?:employer\s+)?sponsorship", case=False, regex=True)
P.loc[m1, "label"] = "explicit_no"
m2 = (P.label == "auth_required") & ev.str.contains(r"no citizenship requirement|protected individual as defined|1324b|security clearance", case=False, regex=True)
P.loc[m2, "label"] = "silent"; P.loc[m2, "evidence"] = ""
# m4: an E-Verify / I-9 statement alone is a company notice, not a requirement on the candidate (hand labels agreed: 3 of 3 silent)
m4 = (P.label == "auth_required") & P.evidence.fillna("").str.contains(r"e-?verify|\bI-?9\b|employment eligibility verification", case=False, regex=True) & ~P.evidence.fillna("").str.contains(r"sponsor|visa|h-?1b|immigration", case=False, regex=True)
P.loc[m4, "label"] = "silent"; P.loc[m4, "evidence"] = ""
m3 = P.screened & (P.label == "silent") & (P.label_rule == "explicit_no")
P.loc[m3, "label"] = "explicit_no"; P.loc[m3, "evidence"] = P.loc[m3, "evidence_rule"].fillna("")
P["role_specific"] = P.role_specific.fillna(False).astype(bool)
print("posthoc fixes on new data: auth->no", int(m1.sum()), "| auth->silent", int(m2.sum()), "| rule-no over LLM silent", int(m3.sum()), "| E-Verify auth->silent", int(m4.sum()))
P.to_parquet(NEW + "post_labels_new.parquet", index=False)
US = P[P.geo == "US"].copy()
sc = US[US.screened & (US.label_llm.isin(["explicit_yes", "explicit_no", "auth_required"]))]
print("new US posts", len(US), "| labels", US.label.value_counts().to_dict(), "| LLM non-silent with verbatim quote", round(sc.quote_ok.astype(bool).mean(), 3), "| needs_review", int((L.label_llm == "needs_review").sum()))
agree = (US[US.screened].label_llm.replace("needs_review", "silent") == US[US.screened].label_rule).mean()
print("Claude vs keyword rules agree on", round(agree, 3), "of screened new posts")
print("role_specific among explicit_no:", US[US.label == "explicit_no"].role_specific.value_counts().to_dict())
# ---------- employer table: new ----------
PAN = pd.read_parquet(OLD + "panel.parquet"); r = PAN[PAN.FY >= 2025].groupby("fein").agg(lca=("n", "sum"), newh=("new", "sum")).reset_index()
g = US.groupby("fein").agg(n=("id", "size"), no=("label", lambda s: (s == "explicit_no").sum()), yes=("label", lambda s: (s == "explicit_yes").sum()),
        auth=("label", lambda s: (s == "auth_required").sum()), silent=("label", lambda s: (s == "silent").sum()),
        no_role=("role_specific", lambda s: 0)).reset_index()
nr = US[US.label == "explicit_no"].groupby("fein").role_specific.sum().rename("no_role"); g = g.drop(columns="no_role").merge(nr, on="fein", how="left").fillna({"no_role": 0})
g = g.merge(r, on="fein", how="left").fillna({"lca": 0, "newh": 0}); g["src"] = "new"; g["unit"] = g.fein
# ---------- employer table: old (83 matched boards) ----------
pg = pd.read_parquet(OLD + "post_gap.parquet")
o = pg.groupby("board").agg(n=("label", "size"), no=("label", lambda s: (s == "explicit_no").sum()), yes=("label", lambda s: (s == "explicit_yes").sum()),
        auth=("label", lambda s: (s == "auth_required").sum()), silent=("label", lambda s: (s == "silent").sum()), newh=("new_FY2025_26", "first"), lca=("lca_FY2025_26", "first")).reset_index()
orl = pg[pg.label == "explicit_no"].groupby("board").role_specific.sum().rename("no_role"); o = o.merge(orl, on="board", how="left").fillna({"no_role": 0})
o["src"] = "old"; o["unit"] = o.board
E=pd.concat([o, g], ignore_index=True); E["active"] = E.newh >= 10; E["has_no"] = E.no > 0
E.to_csv(NEW + "employer_table.csv", index=False)
print("employers old/new:", (E.src == "old").sum(), (E.src == "new").sum(), "| active:", E.groupby("src").active.sum().to_dict(), "| with a 'no' post:", E.groupby("src").has_no.sum().to_dict())
rng = np.random.default_rng(0)
def post_rates(d):
    no, sil = d.no.sum(), d.silent.sum()
    return dict(no_but_files=float((d.no * d.active).sum() / no) if no else np.nan, silent_but_files=float((d.silent * d.active).sum() / sil) if sil else np.nan)
def employer_test(d, label, strat=None, B=10000):
    a = d[d.has_no]; b = d[~d.has_no]
    ra, rb = a.active.mean(), b.active.mean()
    tab = [[int(a.active.sum()), int((~a.active).sum())], [int(b.active.sum()), int((~b.active).sum())]]
    obs = ra - rb; x = d.active.values; h = d.has_no.values.copy(); s = (d.src.values if strat else np.zeros(len(d)))
    cnt1 = cnt2 = 0
    idx = {k: np.where(s == k)[0] for k in np.unique(s)}
    for _ in range(B):
        hh = h.copy()
        for k, ii in idx.items(): hh[ii] = rng.permutation(h[ii])
        diff = x[hh].mean() - x[~hh].mean()
        cnt1 += diff >= obs; cnt2 += abs(diff) >= abs(obs)
    # bootstrap CI of the difference
    bs = []
    for _ in range(2000):
        dd = d.iloc[rng.integers(0, len(d), len(d))]
        if dd.has_no.sum() and (~dd.has_no).sum(): bs.append(dd[dd.has_no].active.mean() - dd[~dd.has_no].active.mean())
    return dict(label=label, n_employers=len(d), n_with_no=int(a.shape[0]), active_share_with_no=float(ra), active_share_without_no=float(rb), diff=float(obs),
                diff_ci=[float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], p_one_sided=float((cnt1 + 1) / (B + 1)), p_two_sided=float((cnt2 + 1) / (B + 1)),
                fisher_p=float(fisher_exact(tab)[1]), table_active_by_has_no=tab)
res = {}
for name, d in [("old_83", E[E.src == "old"]), ("new_682", E[E.src == "new"]), ("combined", E)]:
    pr = post_rates(d)
    # bootstrap CI for post-level rates (resample employers)
    bs = [post_rates(d.iloc[rng.integers(0, len(d), len(d))]) for _ in range(1000)]
    ci = {k: [float(np.nanpercentile([b[k] for b in bs], 2.5)), float(np.nanpercentile([b[k] for b in bs], 97.5))] for k in pr}
    res[name] = dict(post_level=pr, post_level_ci=ci, employer_level=employer_test(d, name), posts=int(d.n.sum()), no_posts=int(d.no.sum()),
                     label_share={k: float(d[k].sum() / d.n.sum()) for k in ["no", "yes", "auth", "silent"]})
res["combined_stratified"] = employer_test(E, "combined stratified by old/new", strat=True)
# robustness: threshold variants and "no" role-specific split on combined
for t in [3, 5, 20]:
    E2 = E.assign(active=E.newh >= t); res[f"combined_active_ge_{t}"] = employer_test(E2, f"active>={t}", B=3000)
res["no_role_specific_share"] = {s: float(E[E.src == s].no_role.sum() / max(1, E[E.src == s].no.sum())) for s in ["old", "new"]}
nr_ = E[E.has_no]; res["employers_with_no_by_role_policy"] = dict(
    company_wide_only=int(((nr_.no_role == 0)).sum()), mixed=int(((nr_.no_role > 0) & (nr_.no_role < nr_.no)).sum()), role_specific_only=int((nr_.no_role == nr_.no).sum()))
json.dump(res, open(NEW + "results_expand.json", "w"), indent=1, default=float)
for k, v in res.items():
    if isinstance(v, dict) and "employer_level" in v:
        e = v["employer_level"]; print(f"\n{k}: employers {e['n_employers']} (with 'no' {e['n_with_no']}) | posts {v['posts']} | label share {({a: round(b, 3) for a, b in v['label_share'].items()})}")
        print("  post-level: no->files", round(v["post_level"]["no_but_files"], 3), v["post_level_ci"]["no_but_files"], "| silent->files", round(v["post_level"]["silent_but_files"], 3), v["post_level_ci"]["silent_but_files"])
        print("  employer-level active: with-no", round(e["active_share_with_no"], 3), "vs without", round(e["active_share_without_no"], 3), "diff", round(e["diff"], 3), [round(x, 3) for x in e["diff_ci"]], "p1", round(e["p_one_sided"], 4), "p2", round(e["p_two_sided"], 4), "fisher", round(e["fisher_p"], 4), e["table_active_by_has_no"])
    elif isinstance(v, dict) and "diff" in v:
        print(f"\n{k}: n={v['n_employers']} with-no={v['n_with_no']} | {round(v['active_share_with_no'], 3)} vs {round(v['active_share_without_no'], 3)} diff {round(v['diff'], 3)} {[round(x, 3) for x in v['diff_ci']]} p2 {round(v['p_two_sided'], 4)} fisher {round(v['fisher_p'], 4)}")
print("\nrole-specific share among 'no' posts:", res["no_role_specific_share"], "| employers with a no by policy type:", res["employers_with_no_by_role_policy"])

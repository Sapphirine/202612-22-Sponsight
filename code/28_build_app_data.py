"""Build the combined app data (original 83 matched employers + added employers): company_map.csv, post_gap.parquet, gap_results.json.
Reads the delivered project data (../sponsight/data) and the expansion output (expand/); writes to app_data/ (a copy of the project data dir)."""
import json, shutil, numpy as np, pandas as pd
OLD = "../sponsight/data/"; NEW = "expand/"; OUT = "app_data/"
import os; shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
PAN = pd.read_parquet(OLD + "panel.parquet"); SIG = pd.read_parquet(OLD + "signal_scores.parquet").set_index("fein")
cm_old = pd.read_csv(OLD + "company_map.csv"); pg_old = pd.read_parquet(OLD + "post_gap.parquet")
P = pd.read_parquet(NEW + "post_labels_new.parquet"); B = pd.read_csv(NEW + "boards_clean.csv").drop_duplicates("token").set_index("token")
P = P[~P.board.isin(set(cm_old.board))].copy()                      # databricks and sofi are already in the original 98
def display(name):
    s = str(name).strip(); return s.title() if s.isupper() else s
rows = []
for board, g in P.groupby("board"):
    fein = g.fein.iloc[0]; m = PAN[PAN.fein == fein]; r = m[m.FY >= 2025]
    sg = SIG.loc[fein] if fein in SIG.index else None
    rows.append(dict(board=board, company=display(g.lca_name.iloc[0]), method="exact name" if B.loc[board, "method"] == "auto" else "hand-checked", keys=fein, employer_keys_hit=1,
                     lca_FY2022_26=int(m.n.sum()), lca_FY2025_26=int(r.n.sum()), new_FY2025_26=int(r.new.sum()),
                     lca_by_year=json.dumps({int(y): int(v) for y, v in m.groupby("FY").n.sum().items()}),
                     low_lvl_share=float(r.lvl_low.sum() / max(1, r.lvl_known.sum())), soft_share=float(r.soft.sum() / max(1, r.n.sum())),
                     posts=len(g), **{f"posts_{l}": int((g.label == l).sum()) for l in ["explicit_no", "explicit_yes", "auth_required", "silent"]},
                     p_files_FY2027=float(sg.p_files_FY2027) if sg is not None else np.nan, signal=sg.signal if sg is not None else "no LCA match"))
cm_new = pd.DataFrame(rows)[cm_old.columns]
cm = pd.concat([cm_old, cm_new], ignore_index=True); cm.to_csv(OUT + "company_map.csv", index=False)
ACTIVE = 10
u = P[P.geo == "US"].merge(cm_new[["board", "company", "lca_FY2025_26", "new_FY2025_26", "method", "signal"]].rename(columns={"company": "company_disp"}), on="board")
u["company"] = u.company_disp; u["posthoc_fixed"] = u.label != u.label_pre_fix
u["active_filer"] = u.new_FY2025_26 >= ACTIVE; u["active_total"] = u.lca_FY2025_26 >= ACTIVE
u["gap"] = np.select([(u.label == "explicit_no") & u.active_filer, (u.label == "silent") & u.active_filer, (u.label == "explicit_yes") & ~u.active_filer],
                     ["says-no-but-files", "silent-but-files", "says-yes-but-files-little"], "no gap")
u = u[pg_old.columns]
for c in pg_old.columns:
    if str(pg_old[c].dtype).startswith("string"): u[c] = u[c].astype(pg_old[c].dtype)
    elif pg_old[c].dtype == bool: u[c] = u[c].astype(bool)
pg = pd.concat([pg_old, u], ignore_index=True); pg.to_parquet(OUT + "post_gap.parquet", index=False)
# ---- gap_results.json: employer-cluster bootstrap on per-board counts ----
a = pg.assign(no=pg.label == "explicit_no", yes=pg.label == "explicit_yes", sil=pg.label == "silent")
def agg(act):
    d = a.assign(act=a[act])
    return d.groupby("board").apply(lambda g: pd.Series(dict(n=len(g), no=g.no.sum(), yes=g.yes.sum(), sil=g.sil.sum(), no_act=(g.no & g.act).sum(), yes_inact=(g.yes & ~g.act).sum(), sil_act=(g.sil & g.act).sum())), include_groups=False)
def _d(a, b): return float(a) / float(b) if b else np.nan
def rates_from(c):
    return dict(share_explicit_no=_d(c.no, c.n), share_explicit_yes=_d(c.yes, c.n), says_no_but_files=_d(c.no_act, c.no), says_yes_but_files_little=_d(c.yes_inact, c.yes), silent_but_files=_d(c.sil_act, c.sil))
def tot(C): return C.sum()
def rates_tot(C):
    t = C.sum(); return {k: float(v) for k, v in rates_from(t).items()}
C = agg("active_filer"); base = rates_tot(C); rng = np.random.default_rng(0); arr = C.values; cols = list(C.columns)
boots = []
for _ in range(2000):
    t = pd.Series(arr[rng.integers(0, len(arr), len(arr))].sum(axis=0), index=cols); boots.append({k: float(v) for k, v in rates_from(t).items()})
Bt = pd.DataFrame(boots)
out = {"n_posts_matched": int(len(pg)), "n_posts_matched_all_locations": int((cm.method != "no match").mul(cm.posts).sum()), "n_companies_matched": int(pg.board.nunique()), "active_threshold": ACTIVE,
       "active_definition": "at least 10 certified new-employment H-1B LCAs (new foreign hires, renewals excluded) in FY2025-26",
       "rates_if_any_lca_counts": rates_tot(agg("active_total")),
       "rates": {k: dict(point=base[k], lo=float(Bt[k].quantile(.025)), hi=float(Bt[k].quantile(.975))) for k in base},
       "counts": pg.gap.value_counts().to_dict(), "label_counts": pg.label.value_counts().to_dict(),
       "companies_no_match": cm[cm.method == "no match"].company.tolist()}
R = json.load(open(NEW + "results_expand.json")); C10 = json.load(open(NEW + "results_postcount_control.json"))["active_ge_10"]; E = R["combined"]["employer_level"]
out["sample"] = {"employers_picked_by_us": int(R["old_83"]["employer_level"]["n_employers"]), "employers_added_by_filing_volume": int(R["new_682"]["employer_level"]["n_employers"]),
                 "employers_total": int(E["n_employers"]), "note": "Employers with a public Greenhouse or Ashby job board; tech-leaning. Labels for the added employers were produced by the same Claude labeler; 57 of their posts and 40 of their company matches were hand-checked (round 3)."}
out["employer_level_comparison"] = {"headline": "Employers whose posts say 'no' vs employers whose posts do not, share still filing for new foreign hires",
    "n_employers": int(E["n_employers"]), "n_with_a_no_post": int(E["n_with_no"]), "active_share_with_no": E["active_share_with_no"], "active_share_without_no": E["active_share_without_no"],
    "difference": E["diff"], "difference_ci95": E["diff_ci"], "p_two_sided_permutation": E["p_two_sided"],
    "after_controlling_for_number_of_posts": {"weighted_difference": C10["weighted_diff"], "p_two_sided": C10["p_two_sided"]},
    "reading": "No reliable link between a 'no' line in job posts and whether the employer files for new foreign hires; employers with many posts are more likely to have both."}
out["caveat_post_level"] = "Post-level rates are dominated by a few employers with many identical posts (for example one employer has about 1,460 posts with the same no-sponsorship line); use the employer-level comparison for conclusions."
json.dump(out, open(OUT + "gap_results.json", "w"), indent=1, default=float)
print(len(cm), "boards in map |", len(pg), "US posts |", pg.board.nunique(), "boards with US posts | all-location matched posts", out["n_posts_matched_all_locations"])
print(json.dumps({k: out[k] for k in ["rates", "counts", "label_counts", "sample", "employer_level_comparison"]}, indent=1, default=float)[:3500])

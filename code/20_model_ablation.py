"""Does adding more feature groups improve the next-year new-hire filing forecast? Same split and model as 07_model.py.
Groups are added one at a time to the current feature set; then all together; then each group is left out of the full set.
Feature choices are judged on the validation year (t=2024); the test year (t=2025) is reported but not used to choose.
Run after 07 and 20a. Output: data/model_ablation.json"""
import json, numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score
src = open("code/07_model.py").read()
exec(src[:src.index('res = {"target"')])       # P, N, NEW, feats(), stack(), hist_ok(), Xtr, ytr, Xva, yva, Xte, yte
E = pd.read_parquet("data/panel_extra.parquet")
pe = lambda c: E.pivot_table(index="fein", columns="FY", values=c, aggfunc="sum", fill_value=0)
CHG, Q2, Q1 = pe("chg"), pe("new_q2"), pe("new_q1")
name = P.sort_values("FY").groupby("fein").name.last().astype(str).str.lower()
naics = P.sort_values("FY").groupby("fein").naics.last().astype(str).str[:2]
top = naics.value_counts().head(25).index.tolist(); ncode = naics.map({k: i for i, k in enumerate(top)}).fillna(25).astype(int)
ind_rate = {t: (NEW[t] > 0).groupby(naics.reindex(NEW.index).fillna("na")).mean() for t in NEW.columns}
EDU = r"universit|college|school|hospital|medical|health|institute|clinic|academy|foundation|research"
IT = r"consult|tech|solution|system|software|info|digital|data|staffing|global|labs|soft|networks|cloud|analytics"
def col(T, t, idx): return T[t].reindex(idx).fillna(0).values if t in T.columns else np.zeros(len(idx))
def extra(t, X):
    i = X.index; d = pd.DataFrame(index=i)
    c0, c1 = col(CHG, t, i), col(CHG, t - 1, i)
    d["log_chg0"], d["log_chg1"], d["chg_share0"] = np.log1p(c0), np.log1p(c1), c0 / np.maximum(X.n_t0.values, 1)     # G chg
    q2 = col(Q2, t, i); q1 = col(Q1, t, i); nw = np.maximum(X.new_t0.values, 1)
    d["new_q2"], d["share_q2"], d["share_q1"] = np.log1p(q2), np.where(X.new_t0 > 0, q2 / nw, -1), np.where(X.new_t0 > 0, q1 / nw, -1)  # G timing
    d["naics_code"] = ncode.reindex(i).fillna(25).astype(int).values
    ir0 = ind_rate[t].reindex(naics.reindex(i).fillna("na")).fillna(0).values; ir1 = ind_rate[t - 1].reindex(naics.reindex(i).fillna("na")).fillna(0).values if (t - 1) in ind_rate else ir0
    d["ind_rate0"], d["ind_mom"] = ir0, ir0 - ir1                                                                          # G industry
    nm = name.reindex(i).fillna("")
    d["is_edu_health"], d["is_it_consult"] = nm.str.contains(EDU).astype(int).values, nm.str.contains(IT).astype(int).values   # G type
    d["senior_share"] = np.where(X.low_lvl_share >= 0, 1 - X.low_lvl_share.values, -1)                                       # G seniority
    return d
GROUPS = {"change-of-employer": ["log_chg0", "log_chg1", "chg_share0"], "timing in year": ["new_q2", "share_q2", "share_q1"],
          "industry": ["naics_code", "ind_rate0", "ind_mom"], "employer type (name)": ["is_edu_health", "is_it_consult"], "seniority": ["senior_share"]}
def ext(t, X): return pd.concat([X, extra(t, X)], axis=1)
parts = [(feats(t)) for t in (2022, 2023)]
Xtr2 = pd.concat([ext(t, p[0]) for t, p in zip((2022, 2023), parts)]); Xva2, Xte2 = ext(2024, Xva), ext(2025, Xte)
base = list(Xtr.columns)
def fit_eval(cols, seed=0):
    cat = [c == "naics_code" for c in cols]
    gb = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, random_state=seed,
                                        categorical_features=cat if any(cat) else None).fit(Xtr2[cols], ytr)
    out = {}
    for sp, X, y in (("val", Xva2, yva), ("test", Xte2, yte)):
        mk = hist_ok(X).values; p = gb.predict_proba(X[cols])[:, 1]; yy = y.values
        z = (X.new_t0.values == 0) & mk; o = (X.new_t0.values >= 1) & (X.new_t0.values <= 4) & mk
        out[sp] = dict(auc=roc_auc_score(yy[mk], p[mk]), ap=average_precision_score(yy[mk], p[mk]),
                       auc_zero_last=roc_auc_score(yy[z], p[z]), auc_1to4=roc_auc_score(yy[o], p[o])); out[sp + "_p"] = p
    return out
def boot_delta(p_new, p_old, X, y, B=200):
    mk = hist_ok(X).values; yy, a, b = y.values[mk], p_new[mk], p_old[mk]; rng = np.random.default_rng(0); idx = np.arange(len(yy)); d = []
    for _ in range(B):
        s = rng.choice(idx, len(idx)); d.append(roc_auc_score(yy[s], a[s]) - roc_auc_score(yy[s], b[s]))
    return [round(float(x), 4) for x in np.percentile(d, [2.5, 97.5])]
res = {}; R0 = fit_eval(base); res["current features (base)"] = R0
for g, c in GROUPS.items(): res[f"base + {g}"] = fit_eval(base + c)
allc = base + sum(GROUPS.values(), []); RA = fit_eval(allc); res["base + all groups"] = RA
for g, c in GROUPS.items(): res[f"all without {g}"] = fit_eval([x for x in allc if x not in c])
rows = []
print(f"{'config':40s} {'val AUC':>8} {'test AUC':>9} {'dTest':>7} {'test AUC (0 last yr)':>21} {'AP':>6}")
for k, r in res.items():
    d = r["test"]["auc"] - R0["test"]["auc"]
    ci = boot_delta(r["test_p"], R0["test_p"], Xte2, yte) if k != "current features (base)" else [0, 0]
    print(f"{k:40s} {r['val']['auc']:8.4f} {r['test']['auc']:9.4f} {d:+7.4f} {r['test']['auc_zero_last']:21.4f} {r['test']['ap']:6.3f}   dCI {ci}")
    rows.append(dict(config=k, val_auc=round(r["val"]["auc"], 4), test_auc=round(r["test"]["auc"], 4), test_delta=round(d, 4), test_delta_ci95=ci,
                     test_ap=round(r["test"]["ap"], 4), test_auc_zero_last_year=round(r["test"]["auc_zero_last"], 4), test_auc_1to4=round(r["test"]["auc_1to4"], 4), val_auc_zero_last_year=round(r["val"]["auc_zero_last"], 4)))
json.dump(dict(rows=rows, groups=GROUPS, note="paired bootstrap 200 resamples of employers; test = as-of FY2025 -> FY2026 (partial year)"), open("data/model_ablation.json", "w"), indent=1)

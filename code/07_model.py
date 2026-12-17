"""Predict whether an employer files >=1 certified NEW-EMPLOYMENT H-1B LCA (a new foreign hire; renewals excluded) in the next fiscal year, using only years <= t.
Time split: train t in {2022,2023}->label 2023,2024 ; validate t=2024->2025 ; test t=2025->2026."""
import pandas as pd, numpy as np, json
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score, average_precision_score, precision_score, recall_score
P = pd.read_parquet("data/panel.parquet")
piv = lambda c: P.pivot_table(index="fein", columns="FY", values=c, aggfunc="sum", fill_value=0)
N, NEW, LOW, KN, SOFT, ST = piv("n"), piv("new"), piv("lvl_low"), piv("lvl_known"), piv("soft"), piv("states")
dep = P.groupby("fein").dep.max()
def feats(t):
    X = pd.DataFrame(index=N.index)
    for k in range(3):
        X[f"n_t{k}"] = N.get(t - k, 0) if (t - k) in N.columns else 0
    X["log_n0"] = np.log1p(X.n_t0); X["log_n1"] = np.log1p(X.n_t1); X["log_n2"] = np.log1p(X.n_t2)
    X["trend"] = X.log_n0 - X.log_n1
    X["yrs_active"] = sum((N[c] > 0).astype(int) for c in N.columns if c <= t)
    tot = sum(N[c] for c in N.columns if c <= t)
    X["log_total"] = np.log1p(tot)
    X["new_share"] = NEW[t] / N[t].replace(0, np.nan)
    X["low_lvl_share"] = LOW[t] / KN[t].replace(0, np.nan)
    X["soft_share"] = SOFT[t] / N[t].replace(0, np.nan)
    X["states"] = ST[t]; X["dep"] = dep.reindex(X.index).fillna(0)
    X["new_t0"] = NEW[t]; X["new_t1"] = NEW[t - 1] if (t - 1) in NEW.columns else 0
    X["log_new0"] = np.log1p(X.new_t0); X["log_new1"] = np.log1p(X.new_t1); X["new_trend"] = X.log_new0 - X.log_new1
    X["yrs_new_active"] = sum((NEW[c] > 0).astype(int) for c in NEW.columns if c <= t)
    X["filed_last"] = (NEW[t] > 0).astype(int)      # baseline: had a new-employment LCA last year
    X = X[tot > 0].fillna(-1)                      # only employers with some history up to t
    y = ((NEW[t + 1] > 0).astype(int) if (t + 1) in NEW.columns else pd.Series(0, index=N.index)).reindex(X.index)
    return X, y
def stack(ts):
    parts = [feats(t) for t in ts]; return pd.concat([p[0] for p in parts]), pd.concat([p[1] for p in parts])
Xtr, ytr = stack([2022, 2023]); Xva, yva = feats(2024); Xte, yte = feats(2025)
# minimum history rule for evaluation: employers with <3 filings up to t are "insufficient history" -> not predicted
def hist_ok(X): return np.expm1(X.log_total) >= 3
res = {"target": "files >=1 certified NEW-EMPLOYMENT H-1B LCA (a new foreign hire) in the next fiscal year; continuing-employment renewals do not count", "baseline": "had >=1 new-employment LCA last year"}
def evaluate(name, p_va, p_te):
    row = {}
    for sp, X, y, p in (("val", Xva, yva, p_va), ("test", Xte, yte, p_te)):
        m = hist_ok(X).values
        row[sp] = dict(n=int(m.sum()), base_rate=float(y[m].mean()), auc=float(roc_auc_score(y[m], p[m])),
                       ap=float(average_precision_score(y[m], p[m])),
                       p_at_top5pct=float(y[m].values[np.argsort(-p[m])[: max(1, int(0.05 * m.sum()))]].mean()))
    res[name] = row
evaluate("baseline_filed_last_year", Xva.filed_last.values.astype(float) + 1e-6 * Xva.log_n0.values, Xte.filed_last.values.astype(float) + 1e-6 * Xte.log_n0.values)
cols = list(Xtr.columns)
lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=1.0)).fit(Xtr[cols], ytr)
evaluate("logistic_regression", lr.predict_proba(Xva[cols])[:, 1], lr.predict_proba(Xte[cols])[:, 1])
gb = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, random_state=0).fit(Xtr[cols], ytr)
evaluate("gradient_boosted_trees", gb.predict_proba(Xva[cols])[:, 1], gb.predict_proba(Xte[cols])[:, 1])
# segment analysis on test: by size of last-year filing volume
m = hist_ok(Xte).values; seg = pd.cut(Xte.new_t0[m], [-1, 0, 4, 19, 1e9], labels=["0 last yr", "1-4", "5-19", "20+"])
pg = gb.predict_proba(Xte[cols])[:, 1][m]
res["segments_test_gbt"] = {str(s): dict(n=int((seg == s).sum()), actual=float(yte[m][(seg == s).values].mean()), auc=(float(roc_auc_score(yte[m][(seg == s).values], pg[(seg == s).values])) if yte[m][(seg == s).values].nunique() > 1 else None)) for s in seg.cat.categories}
imp = pd.Series(np.abs(lr[-1].coef_[0]), index=cols).sort_values(ascending=False).head(8)
res["top_logit_features"] = imp.round(3).to_dict()
json.dump(res, open("data/model_results.json", "w"), indent=1)
print(json.dumps(res, indent=1))

# ---- final signal: refit on all labelled years, score FY2026 history -> FY2027 ----
Xall, yall = stack([2022, 2023, 2024, 2025])
gb2 = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, random_state=0).fit(Xall[cols], yall)
X26, _ = feats(2026)
sig = pd.DataFrame({"p_files_FY2027": gb2.predict_proba(X26[cols])[:, 1], "filings_to_FY2026": np.expm1(X26.log_total).round().astype(int),
                    "n_FY2026": X26.n_t0.astype(int)}, index=X26.index)
sig["signal"] = np.where(sig.filings_to_FY2026 < 3, "insufficient history", np.where(sig.p_files_FY2027 >= 0.8, "high", np.where(sig.p_files_FY2027 >= 0.4, "medium", "low")))
sig.reset_index().rename(columns={"index": "fein"}).to_parquet("data/signal_scores.parquet", index=False)
print(sig.signal.value_counts())

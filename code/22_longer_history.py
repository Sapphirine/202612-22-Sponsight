"""v2 experiment: does de-duplicating the DOL files and adding FY2018-2021 history improve the next-year forecast?
Same task, same validation (t=2024) and test (t=2025) years as 07_model.py, so AUCs are comparable.
A = current panel, current features/training years (reproduces the delivered 0.817).
B = de-duplicated panel, same years and features.  C = B + training years 2019-2023 (needs the older files).
D = C + longer-history features (lags up to 5 years, 3-year means, years since last new-hire filing)."""
import pandas as pd, numpy as np, json
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score

def load(path):
    P = pd.read_parquet(path); piv = lambda c: P.pivot_table(index="fein", columns="FY", values=c, aggfunc="sum", fill_value=0)
    return dict(N=piv("n"), NEW=piv("new"), LOW=piv("lvl_low"), KN=piv("lvl_known"), SOFT=piv("soft"), ST=piv("states"), dep=P.groupby("fein").dep.max())

def feats(D, t, long=False):
    N, NEW, LOW, KN, SOFT, ST, dep = (D[k] for k in ("N", "NEW", "LOW", "KN", "SOFT", "ST", "dep"))
    g = lambda M, y: M[y] if y in M.columns else pd.Series(0, index=M.index)
    X = pd.DataFrame(index=N.index)
    for k in range(3): X[f"n_t{k}"] = g(N, t - k)
    X["log_n0"], X["log_n1"], X["log_n2"] = np.log1p(X.n_t0), np.log1p(X.n_t1), np.log1p(X.n_t2); X["trend"] = X.log_n0 - X.log_n1
    X["yrs_active"] = sum((N[c] > 0).astype(int) for c in N.columns if c <= t); tot = sum(N[c] for c in N.columns if c <= t); X["log_total"] = np.log1p(tot)
    X["new_share"] = g(NEW, t) / g(N, t).replace(0, np.nan); X["low_lvl_share"] = g(LOW, t) / g(KN, t).replace(0, np.nan); X["soft_share"] = g(SOFT, t) / g(N, t).replace(0, np.nan)
    X["states"] = g(ST, t); X["dep"] = dep.reindex(X.index).fillna(0)
    X["new_t0"], X["new_t1"] = g(NEW, t), g(NEW, t - 1); X["log_new0"], X["log_new1"] = np.log1p(X.new_t0), np.log1p(X.new_t1); X["new_trend"] = X.log_new0 - X.log_new1
    X["yrs_new_active"] = sum((NEW[c] > 0).astype(int) for c in NEW.columns if c <= t); X["filed_last"] = (X.new_t0 > 0).astype(int)
    if long:
        for k in (2, 3, 4): X[f"new_t{k}"] = g(NEW, t - k)
        for k in (3, 4): X[f"n_t{k}"] = g(N, t - k)
        X["new_mean3"] = (X.new_t0 + X.new_t1 + X.new_t2) / 3; X["new_mean5"] = (X.new_t0 + X.new_t1 + X.new_t2 + X.new_t3 + X.new_t4) / 5
        last = pd.Series(99, index=N.index)
        for k in range(5, -1, -1):
            last = last.where(~(g(NEW, t - k) > 0), k)
        X["yrs_since_new"] = last
        X["new_years_of_5"] = sum((g(NEW, t - k) > 0).astype(int) for k in range(5))
    X = X[tot > 0].fillna(-1)
    y = ((g(NEW, t + 1) > 0).astype(int)).reindex(X.index)
    return X, y

def run(D, train_ts, long, fixed=None):
    parts = [feats(D, t, long) for t in train_ts]; Xtr, ytr = pd.concat([p[0] for p in parts]), pd.concat([p[1] for p in parts])
    cols = list(Xtr.columns); gb = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, random_state=0).fit(Xtr[cols], ytr)
    out = {}
    for sp, t in (("val", 2024), ("test", 2025)):
        X, y = feats(D, t, long); m = (np.expm1(X.log_total) >= 3).values; p = gb.predict_proba(X[cols])[:, 1]
        if fixed is not None: m = m & X.index.isin(fixed[sp]); out.setdefault("pop_" + sp, int(m.sum()))
        seg0 = (X.new_t0 == 0).values & m
        out[sp] = dict(n=int(m.sum()), auc=float(roc_auc_score(y[m], p[m])), ap=float(average_precision_score(y[m], p[m])), n_zero_last=int(seg0.sum()),
                       auc_zero_last=float(roc_auc_score(y[seg0], p[seg0])) if y[seg0].nunique() > 1 else None, y=y[m].values, p=p[m])
    return out

def boot(a, b, n=300, seed=0):
    """paired bootstrap of test AUC difference b - a on the SAME employers (needs equal index; else report None)."""
    return None

cur = load("../sponsight/data/panel.parquet"); v2 = load("data/panel_v2.parquet")
exps = {"A current panel, years 2022-23, current features": (cur, [2022, 2023], False),
        "B de-duplicated panel, same years and features": (v2, [2022, 2023], False),
        "C B + train on 2019-2023": (v2, [2019, 2020, 2021, 2022, 2023], False),
        "D C + longer-history features": (v2, [2019, 2020, 2021, 2022, 2023], True)}
res = {}; keep = {}; fixed = None
for k, (D, ts, lg) in exps.items():
    r = run(D, ts, lg, fixed); keep[k] = r
    if fixed is None:   # the employers experiment A evaluates (>=3 filings to year t) define the common evaluation set
        fixed = {sp: set(feats(D, t, lg)[0].index[(np.expm1(feats(D, t, lg)[0].log_total) >= 3).values]) for sp, t in (("val", 2024), ("test", 2025))}
    r.pop("pop_val", None); r.pop("pop_test", None); res[k] = {sp: {a: b for a, b in v.items() if a not in ("y", "p")} for sp, v in r.items()}
    print(k, {sp: (round(v["auc"], 4), round(v["ap"], 4), v["n"], None if v["auc_zero_last"] is None else round(v["auc_zero_last"], 4)) for sp, v in r.items()}, flush=True)
# bootstrap CI for each test AUC, plus CI of the C-minus-B and D-minus-B differences (resampling employers; same test set sizes within B,C,D)
rng = np.random.default_rng(0); names = list(exps)
B, C, Dd = (keep[names[i]]["test"] for i in (1, 2, 3)); n = len(B["y"]); diffs = {"C-B": [], "D-B": []}
for _ in range(400):
    i = rng.integers(0, n, n); ab = roc_auc_score(B["y"][i], B["p"][i])
    diffs["C-B"].append(roc_auc_score(C["y"][i], C["p"][i]) - ab); diffs["D-B"].append(roc_auc_score(Dd["y"][i], Dd["p"][i]) - ab)
res["paired_bootstrap_test_auc_diff"] = {k: [float(np.mean(v)), float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in diffs.items()}
print(res["paired_bootstrap_test_auc_diff"])
json.dump(res, open("data/longer_history.json", "w"), indent=1)

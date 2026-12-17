"""Backtest of the assistant's verdict rule (Likely yes / Possibly / Unlikely) on past years.
For as-of year t the verdict uses only data up to t: the model score (trained on t<=2023 only), the new-hire LCAs in the
last two fiscal years (t-1 and t) and the length of history. Outcome: did the employer file >=1 new-hire LCA in year t+1?
As-of 2024 -> outcome FY2025, as-of 2025 -> outcome FY2026 (FY2026 is a partial year). Same rule as agent_demo/prompt.py."""
import json, numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
src = open("code/07_model.py").read()
exec(src[:src.index('res = {"target"')])            # loads the panel, feats(), stack(), hist_ok(), Xtr/ytr, Xva/yva, Xte/yte
cols = list(Xtr.columns)
gb = HistGradientBoostingClassifier(max_depth=4, learning_rate=0.08, max_iter=250, random_state=0).fit(Xtr[cols], ytr)
def verdict(p, new2, hist):
    sig = np.where(hist < 3, "insufficient", np.where(p >= 0.8, "high", np.where(p >= 0.4, "medium", "low")))
    v = np.where((sig == "insufficient") | (sig == "low") | (new2 == 0), "Unlikely",
        np.where((sig == "high") & (new2 >= 10), "Likely yes", "Possibly"))
    return v
def wilson(k, n, z=1.96):
    if n == 0: return (None, None)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - h) / d, 3), round((c + h) / d, 3))
matched = set()
for ks in pd.read_csv("data/company_map.csv")["keys"].dropna(): matched |= set(str(ks).split(";"))
out = {"rule": "Likely yes: signal high (p>=0.8) and >=10 new-hire LCAs in the last two fiscal years; Unlikely: signal low (p<0.4), "
               "0 new-hire LCAs in the last two years, or fewer than 3 filings of history; otherwise Possibly.", "model_trained_on": "labels for 2023 and 2024 only"}
for t, X, y in ((2024, Xva, yva), (2025, Xte, yte)):
    p = gb.predict_proba(X[cols])[:, 1]; hist = np.expm1(X.log_total).round().values
    new2 = (X.new_t0 + X.new_t1).values; v = verdict(p, new2, hist)
    D = pd.DataFrame({"v": v, "y": y.values, "p": p}, index=X.index)
    D["matched"] = D.index.isin(matched)
    for scope, d in (("all employers", D), ("our matched employers", D[D.matched])):
        rows = {}
        for lab in ["Likely yes", "Possibly", "Unlikely"]:
            s = d[d.v == lab]; k = int(s.y.sum()); n = len(s)
            rows[lab] = dict(n=n, filed_next_year=k, rate=round(k / n, 3) if n else None, ci95=wilson(k, n))
        rows["all"] = dict(n=len(d), rate=round(float(d.y.mean()), 3))
        out[f"as_of_{t}_outcome_FY{t+1} | {scope}"] = rows
        print(f"\nas-of FY{t}, outcome FY{t+1}, {scope}")
        for lab, r in rows.items(): print(f"  {lab:11s} n={r['n']:>6}  " + (f"{r.get('filed_next_year','')} filed -> {r['rate']}  CI {r.get('ci95','')}" if r['n'] else ""))
json.dump(out, open("data/verdict_backtest.json", "w"), indent=1)

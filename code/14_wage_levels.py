"""Q4: did the wage-level mix of certified H-1B LCAs change around the 2026 weighted-selection rule?
Rule (verified, see report): DHS final rule, Fed. Reg. 12/29/2025, effective 2/27/2026, applies to FY2027 cap registration
(3/4-3/19/2026); cap petitions filed 4/1-6/30/2026. Entries weighted I=1, II=2, III=3, IV=4.
Design: same-season comparison (LCAs certified Apr-Jun) 2022..2026, plus monthly series. Descriptive only, not causal."""
import glob, json, numpy as np, pandas as pd
cols = ["CASE_STATUS","DECISION_DATE","VISA_CLASS","SOC_CODE","TOTAL_WORKER_POSITIONS","NEW_EMPLOYMENT","EMPLOYER_NAME","PW_WAGE_LEVEL"]
D = pd.concat([pd.read_parquet(f, columns=cols) for f in sorted(glob.glob("data/parq/*.parquet"))])
D = D[(D.CASE_STATUS.str.upper().str.startswith("CERTIFIED")) & D.PW_WAGE_LEVEL.isin(["I","II","III","IV"])].copy()
D["date"] = pd.to_datetime(D.DECISION_DATE); D = D[D.date.notna()]
print("range", D.date.min().date(), D.date.max().date(), "rows", len(D))
D["ym"] = D.date.dt.to_period("M"); D["yr"] = D.date.dt.year; D["mo"] = D.date.dt.month
D["low"] = D.PW_WAGE_LEVEL.isin(["I","II"]); D["l1"] = D.PW_WAGE_LEVEL.eq("I"); D["l4"] = D.PW_WAGE_LEVEL.eq("IV")
D["soft"] = D.SOC_CODE.fillna("").str[:3].isin(["15-","17-"]); D["new"] = D.NEW_EMPLOYMENT.fillna(0) > 0
D["emp"] = D.EMPLOYER_NAME.fillna("").str.lower()
def share(d, col): return float(d[col].mean()) if len(d) else float("nan")
def cluster_ci(d, col, n=500, seed=0):
    rng = np.random.default_rng(seed); g = d.groupby("emp")[col].agg(["sum","count"]); s, c = g["sum"].values, g["count"].values
    v = []
    for _ in range(n):
        i = rng.integers(0, len(g), len(g)); v.append(s[i].sum()/c[i].sum())
    return np.percentile(v, [2.5, 97.5])
out = {"season_AprJun": {}}
groups = {"all certified": D, "new employment only": D[D.new], "software/engineering SOC (15-,17-)": D[D.soft]}
for gname, d in groups.items():
    res = {}
    for y in range(2022, 2027):
        s = d[(d.yr == y) & d.mo.isin([4,5,6])]
        if len(s) == 0: continue
        lo, hi = cluster_ci(s, "low")
        res[y] = {"n": int(len(s)), "low_share": round(share(s,"low"),4), "ci": [round(lo,4), round(hi,4)], "level1": round(share(s,"l1"),4), "level4": round(share(s,"l4"),4)}
    out["season_AprJun"][gname] = res
    print("\n", gname); [print(" ", y, r) for y, r in res.items()]
# monthly series
M = D.groupby("ym").agg(n=("low","size"), low=("low","mean"), l1=("l1","mean"), l4=("l4","mean")); M.index = M.index.astype(str)
M.to_csv("data/wage_levels_monthly.csv"); print(M.tail(14).round(3).to_string())
# matched sponsight companies only (name-key match through company_map keys is heavy; use fuzzy exact: lowercase contains of keys)
cm = pd.read_csv("data/company_map.csv"); keys = []
for k in cm[cm.method != "no match"]["keys"].dropna(): keys += [x for x in str(k).split(";") if len(x) > 3]
mk = D[D.emp.apply(lambda e: any(e.startswith(k) for k in keys))]
res = {}
for y in range(2022, 2027):
    s = mk[(mk.yr == y) & mk.mo.isin([4,5,6])]
    if len(s) >= 30: res[y] = {"n": int(len(s)), "low_share": round(share(s,"low"),4)}
out["season_AprJun"]["sponsight companies"] = res; print("\nsponsight companies", res)
json.dump(out, open("data/q4_wage_levels.json","w"), indent=1)

"""Extra employer-year columns for the forecast ablation (not used by the main panel): change-of-employer filings, timing of
new-hire filings inside the fiscal year, and wage-level seniority. Same filters and employer key as 06_features_pandas.py.
Output: data/panel_extra.parquet"""
import glob, pandas as pd, numpy as np, pyarrow.parquet as pq
COLS = ["DECISION_DATE", "RECEIVED_DATE", "CASE_STATUS", "EMPLOYER_NAME", "NEW_EMPLOYMENT", "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER", "PW_WAGE_LEVEL", "TOTAL_WORKER_POSITIONS"]
parts = []
for f in sorted(glob.glob("data/parq/*.parquet")):
    c = [x for x in COLS if x in pq.read_schema(f).names]; parts.append(pd.read_parquet(f, columns=c))
df = pd.concat(parts, ignore_index=True)
df["decision"] = pd.to_datetime(df.DECISION_DATE, errors="coerce").fillna(pd.to_datetime(df.RECEIVED_DATE, errors="coerce"))
df["FY"] = df.decision.dt.year + (df.decision.dt.month >= 10).astype(int)
df = df[df.FY.between(2022, 2026) & df.CASE_STATUS.astype(str).str.startswith("Certified")].copy()
SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
nm = df.EMPLOYER_NAME.astype(str).str.lower().str.replace(r"[^a-z0-9 ]", " ", regex=True).str.replace(SUF, " ", regex=True)
df["fein"] = nm.str.replace(r"\s+", " ", regex=True).str.strip()
m = df.decision.dt.month
df["new"] = (df.NEW_EMPLOYMENT.fillna(0) > 0).astype(int)
chg = (df.CHANGE_EMPLOYER.fillna(0) > 0) | (df.CHANGE_PREVIOUS_EMPLOYMENT.fillna(0) > 0)
df["chg"] = chg.astype(int)
df["new_q2"] = ((df.new == 1) & m.isin([1, 2, 3])).astype(int)       # new-hire LCAs certified Jan-Mar (cap-season filings)
df["new_q1"] = ((df.new == 1) & m.isin([10, 11, 12])).astype(int)
lvl = df.PW_WAGE_LEVEL.astype(str).str.upper().str.strip()
df["lvl_hi"] = lvl.isin(["III", "IV"]).astype(int)
g = df.groupby(["fein", "FY"]).agg(chg=("chg", "sum"), new_q2=("new_q2", "sum"), new_q1=("new_q1", "sum"), lvl_hi=("lvl_hi", "sum")).reset_index()
g.to_parquet("data/panel_extra.parquet", index=False); print(g.shape, g[["chg", "new_q2", "new_q1", "lvl_hi"]].sum().to_dict())

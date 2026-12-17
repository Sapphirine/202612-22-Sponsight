"""Convert the older DOL files (FY2018 to FY2021) to the same slim parquet layout as the FY2022-26 files (H-1B rows only).
Older files use other column names (TOTAL_WORKERS, H1B_DEPENDENT, CASE_SUBMITTED); they are renamed to the current names."""
import sys, os, gc, glob, pandas as pd
RENAME = {"TOTAL_WORKERS": "TOTAL_WORKER_POSITIONS", "H1B_DEPENDENT": "H_1B_DEPENDENT", "CASE_SUBMITTED": "RECEIVED_DATE", "SOC_NAME": "SOC_TITLE"}
KEEP = ["CASE_NUMBER", "CASE_STATUS", "RECEIVED_DATE", "DECISION_DATE", "VISA_CLASS", "SOC_CODE", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT",
        "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER", "EMPLOYER_NAME", "NAICS_CODE", "WORKSITE_STATE", "PW_WAGE_LEVEL", "H_1B_DEPENDENT"]
for f in sorted(glob.glob("data/raw/*.xlsx"), key=os.path.getsize):
    out = "data/parq/" + os.path.basename(f).replace("H-1B_Disclosure_Data_FY2018_EOY", "LCA_Disclosure_Data_FY2018").replace("H-1B_Disclosure_Data_FY2019", "LCA_Disclosure_Data_FY2019").replace(".xlsx", ".parquet")
    if os.path.exists(out): continue
    df = pd.read_excel(f, engine="calamine").rename(columns=RENAME)
    df = df[[c for c in KEEP if c in df.columns]]
    df = df[df["VISA_CLASS"].astype(str).str.upper().str.startswith("H-1B")].copy()
    for c in ["NAICS_CODE", "SOC_CODE"]:
        if c in df: df[c] = df[c].astype(str)
    for c in df.columns:
        if df[c].dtype == object: df[c] = df[c].astype(str).replace("nan", None)
    df.to_parquet(out, index=False); print(os.path.basename(out), len(df), flush=True); del df; gc.collect()

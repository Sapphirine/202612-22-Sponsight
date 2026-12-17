"""Convert DOL LCA disclosure xlsx files to slim parquet (H-1B rows only)."""
import sys, glob, os, pandas as pd
KEEP = ['CASE_NUMBER','CASE_STATUS','RECEIVED_DATE','DECISION_DATE','VISA_CLASS','JOB_TITLE','SOC_CODE','SOC_TITLE',
        'TOTAL_WORKER_POSITIONS','NEW_EMPLOYMENT','CONTINUED_EMPLOYMENT','CHANGE_PREVIOUS_EMPLOYMENT','CHANGE_EMPLOYER','AMENDED_PETITION',
        'EMPLOYER_NAME','TRADE_NAME_DBA','EMPLOYER_CITY','EMPLOYER_STATE','EMPLOYER_FEIN','NAICS_CODE',
        'WORKSITE_STATE','WAGE_RATE_OF_PAY_FROM','WAGE_UNIT_OF_PAY','PW_WAGE_LEVEL','H_1B_DEPENDENT']
d = sys.argv[1]
for f in sorted(glob.glob(f"{d}/LCA_Disclosure_Data_FY*.xlsx")):
    out = f"{d}/parq/" + os.path.basename(f).replace('.xlsx','.parquet')
    if os.path.exists(out): continue
    df = pd.read_excel(f, engine='calamine')
    df = df[[c for c in KEEP if c in df.columns]]
    df = df[df['VISA_CLASS'].astype(str).str.upper().str.startswith('H-1B')].copy()
    for c in ['EMPLOYER_FEIN','NAICS_CODE','SOC_CODE']:
        if c in df: df[c] = df[c].astype(str)
    for c in df.columns:
        if df[c].dtype==object: df[c]=df[c].astype(str).replace('nan',None)
    df['SRC'] = os.path.basename(f)
    df.to_parquet(out, index=False)
    print(os.path.basename(f), len(df), flush=True)

"""Convert one very large DOL xlsx without loading it into pandas: python-calamine yields rows, only the needed columns are kept and
written in chunks (the two biggest files ran out of memory with pandas.read_excel). Same output layout as 01b."""
import sys, os, gc, pyarrow as pa, pyarrow.parquet as pq, pandas as pd
from python_calamine import CalamineWorkbook
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
RENAME = {"TOTAL_WORKERS": "TOTAL_WORKER_POSITIONS", "H1B_DEPENDENT": "H_1B_DEPENDENT", "CASE_SUBMITTED": "RECEIVED_DATE", "SOC_NAME": "SOC_TITLE"}
KEEP = ["CASE_NUMBER", "CASE_STATUS", "RECEIVED_DATE", "DECISION_DATE", "VISA_CLASS", "SOC_CODE", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT",
        "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER", "EMPLOYER_NAME", "NAICS_CODE", "WORKSITE_STATE", "PW_WAGE_LEVEL", "H_1B_DEPENDENT"]
f = sys.argv[1]; out = "data/parq/" + os.path.basename(f).replace("H-1B_Disclosure_Data_FY2019", "LCA_Disclosure_Data_FY2019").replace(".xlsx", ".parquet")
sh = CalamineWorkbook.from_path(f).get_sheet_by_index(0); it = sh.iter_rows(); head = [RENAME.get(h, h) for h in next(it)]
pos = [(k, head.index(k)) for k in KEEP if k in head]; buf = []; w = None; total = 0
NUMC = {"TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT", "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER"}; DATEC = {"RECEIVED_DATE", "DECISION_DATE"}
def flush():
    global w, total, buf
    if not buf: return
    d = pd.DataFrame(buf, columns=[k for k, _ in pos]); buf = []
    d = d[d.VISA_CLASS.astype(str).str.upper().str.startswith("H-1B")].copy()
    for c in d.columns:
        if c in NUMC: d[c] = pd.to_numeric(d[c], errors="coerce").astype("Int64")
        elif c in DATEC: d[c] = pd.to_datetime(d[c], errors="coerce")
        else: d[c] = d[c].astype(str).replace({"nan": None, "": None})
    t = pa.Table.from_pandas(d, preserve_index=False)
    if w is None: w = pq.ParquetWriter(out, t.schema)
    else: t = t.cast(w.schema)
    w.write_table(t); total += len(d)
for r in it:
    buf.append([r[i] if i < len(r) else None for _, i in pos])
    if len(buf) >= 50000: flush(); gc.collect()
flush(); w.close(); print(os.path.basename(out), total, flush=True)

"""Memory-safe xlsx reader: stream the sheet XML straight out of the zip (no workbook load) and write parquet in chunks.
Used for the one file (FY2019, 283 MB) that neither pandas nor calamine could hold in 7 GB."""
import sys, os, re, zipfile, gc, datetime as dt
import xml.etree.ElementTree as ET
import pyarrow as pa, pyarrow.parquet as pq, pandas as pd
RENAME = {"TOTAL_WORKERS": "TOTAL_WORKER_POSITIONS", "H1B_DEPENDENT": "H_1B_DEPENDENT", "CASE_SUBMITTED": "RECEIVED_DATE", "SOC_NAME": "SOC_TITLE"}
KEEP = ["CASE_NUMBER", "CASE_STATUS", "RECEIVED_DATE", "DECISION_DATE", "VISA_CLASS", "SOC_CODE", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT",
        "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER", "EMPLOYER_NAME", "NAICS_CODE", "WORKSITE_STATE", "PW_WAGE_LEVEL", "H_1B_DEPENDENT"]
NUMC = {"TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT", "CONTINUED_EMPLOYMENT", "CHANGE_PREVIOUS_EMPLOYMENT", "CHANGE_EMPLOYER"}; DATEC = {"RECEIVED_DATE", "DECISION_DATE"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
f = sys.argv[1]; out = "data/parq/" + os.path.basename(f).replace("H-1B_Disclosure_Data_FY2019", "LCA_Disclosure_Data_FY2019").replace(".xlsx", ".parquet")
z = zipfile.ZipFile(f)
ss = []
if "xl/sharedStrings.xml" in z.namelist():
    with z.open("xl/sharedStrings.xml") as fh:
        for ev, el in ET.iterparse(fh):
            if el.tag == NS + "si":
                ss.append("".join(t.text or "" for t in el.iter(NS + "t"))); el.clear()
print("shared strings", len(ss), flush=True)
sheet = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet")][0]
def col(ref): 
    s = re.match(r"[A-Z]+", ref).group(0); n = 0
    for ch in s: n = n * 26 + ord(ch) - 64
    return n - 1
head = None; pos = None; buf = []; w = None; total = 0; rows = 0
def val(c):
    t = c.get("t"); v = c.find(NS + "v")
    if t == "inlineStr": return "".join(x.text or "" for x in c.iter(NS + "t"))
    if v is None or v.text is None: return None
    if t == "s": return ss[int(v.text)]
    if t in ("str", "e", "b"): return v.text
    return float(v.text)
def flush():
    global w, total, buf
    if not buf: return
    d = pd.DataFrame(buf, columns=[k for k, _ in pos]); buf = []
    d = d[d.VISA_CLASS.astype(str).str.upper().str.startswith("H-1B")].copy()
    for c in d.columns:
        if c in NUMC: d[c] = pd.to_numeric(d[c], errors="coerce").astype("Int64")
        elif c in DATEC:
            x = pd.to_numeric(d[c], errors="coerce"); s = pd.to_datetime(d[c].where(x.isna()), errors="coerce")
            d[c] = s.fillna(pd.to_datetime("1899-12-30") + pd.to_timedelta(x, unit="D"))
        else: d[c] = d[c].map(lambda v: None if (v is None or (isinstance(v, float) and v != v)) else (str(int(v)) if isinstance(v, float) and v == int(v) else str(v))).astype(object)
    t = pa.Table.from_pandas(d, preserve_index=False)
    if w is None: w = pq.ParquetWriter(out, t.schema)
    else: t = t.cast(w.schema)
    w.write_table(t); total += len(d)
with z.open(sheet) as fh:
    for ev, el in ET.iterparse(fh):
        if el.tag != NS + "row": continue
        cells = {col(c.get("r")): val(c) for c in el.findall(NS + "c")}; el.clear()
        if head is None:
            head = [RENAME.get(str(cells.get(i)), str(cells.get(i))) for i in range(max(cells) + 1)]
            pos = [(k, head.index(k)) for k in KEEP if k in head]; continue
        buf.append([cells.get(i) for _, i in pos]); rows += 1
        if len(buf) >= 50000: flush(); gc.collect(); print(rows, flush=True) if rows % 200000 == 0 else None
flush(); w.close(); print(os.path.basename(out), "rows read", rows, "H-1B kept", total, flush=True)

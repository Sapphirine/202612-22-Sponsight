"""Expansion step 1: find more employers that run a public Greenhouse or Ashby job board.
Start from the DOL panel: employers with at least 3 LCAs in FY2025-26 that we have not matched yet (active and inactive alike). Guess board tokens from the
employer name, keep a Greenhouse board only if the board's own name matches the employer (Ashby has no name endpoint, so only exact token = name)."""
import pandas as pd, re, json, requests, concurrent.futures as cf
from rapidfuzz import fuzz
P = pd.read_parquet("data/panel_v2.parquet"); cm = pd.read_csv("data/company_map.csv")
have = set(k for ks in cm["keys"].dropna() for k in str(ks).split(";"))
a = P[P.FY >= 2025].groupby("fein").agg(new=("new", "sum"), n=("n", "sum"), name=("name", "last")).reset_index()
a = a[(a.n >= 3) & ~a.fein.isin(have)].sort_values("n", ascending=False).reset_index(drop=True)   # any employer with a meaningful filing history, active or not (avoids only sampling active ones)
print("candidate employers:", len(a), flush=True)
def toks(fein):
    w = [x for x in re.sub(r"[^a-z0-9 ]", " ", fein).split() if x not in ("the", "of", "and", "group", "holdings", "technologies", "technology", "systems", "solutions", "services", "software")]
    out = []
    if w: out += ["".join(w), "-".join(w), w[0]] if len(w) > 1 else [w[0]]
    return list(dict.fromkeys(t for t in out if len(t) >= 3))
COMMON = set("""virginia national charles alliance system systems tetra universal future galaxy kodiak flex air wing beyond upgrade insight eve aura yuma fetch genesis keystone clearwater squad isn mobile american united global first advanced applied digital general pacific atlantic western eastern northern southern central texas california new york city state university college health medical hospital center group partners capital bank financial energy power electric steel motor auto blue red green black white north south east west america apex alpha beta delta omega summit pinnacle premier prime elite star sun moon sky ocean river lake mountain valley forest park bridge gate tower point peak core base edge line link net web data info tech soft ware logic labs lab works""".split())
S = requests.Session(); S.headers["User-Agent"] = "sponsight-class-project"
def gh(t):
    try:
        r = S.get(f"https://boards-api.greenhouse.io/v1/boards/{t}", timeout=15)
        if r.ok: return r.json().get("name") or ""
    except Exception: pass
def jobs_gh(t):
    try:
        r = S.get(f"https://boards-api.greenhouse.io/v1/boards/{t}/jobs", timeout=20)
        if r.ok: return len(r.json().get("jobs", []))
    except Exception: pass
def ash(t):
    try:
        r = S.get(f"https://api.ashbyhq.com/posting-api/job-board/{t}", timeout=20)
        if r.ok: return len(r.json().get("jobs", []))
    except Exception: pass
def probe(row):
    fein, name = row.fein, row["name"]; hits = []
    for t in toks(fein):
        nm = gh(t)
        if nm is not None and nm != "":
            norm = lambda x: " ".join(re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\b(inc|llc|corp|corporation|ltd|limited|lp|llp|co|company)\b", " ", x.lower())).split())
            bn, fn = norm(nm), " ".join(fein.split())
            sc = fuzz.ratio(bn.replace(" ", ""), fn.replace(" ", ""))
            prefix = fn.startswith(bn) and len(bn.replace(" ", "")) >= 4 and bn not in COMMON
            if sc >= 90 or prefix:
                n = jobs_gh(t)
                if n: hits.append(("greenhouse", t, n, nm, sc))
        if t == "".join(fein.split()):
            n = ash(t)
            if n: hits.append(("ashby", t, n, t, 100))
    return dict(fein=fein, name=name, new=int(row.new), hits=hits)
rows = [r for _, r in a.head(30000).iterrows()]
with cf.ThreadPoolExecutor(16) as ex: res = list(ex.map(probe, rows))
found = [r for r in res if r["hits"]]
json.dump(found, open("expand/probe_hits.json", "w"), indent=0)
print("employers with a board:", len(found), "boards:", sum(len(r["hits"]) for r in found), "open posts:", sum(h[2] for r in found for h in r["hits"]))
for r in found[:60]: print(r["new"], r["name"], [(h[0], h[1], h[2], h[3]) for h in r["hits"]])

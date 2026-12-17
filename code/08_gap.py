"""Company map (checked by hand), say-vs-do gap, and sponsorship signal per company."""
import re, json, numpy as np, pandas as pd
SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower()); s = re.sub(SUF, " ", s); return re.sub(r"\s+", " ", s).strip()
P = pd.read_parquet("data/panel.parquet"); SIG = pd.read_parquet("data/signal_scores.parquet").set_index("fein")
posts = pd.read_parquet("data/post_labels.parquet")
# hand-checked overrides: board -> list of employer keys (prefix match). Boards not listed use exact normalized company name.
OVR = {"anthropic": ["anthropic pbc"], "carta": ["eshares dba carta"], "cohere": ["cohere us"], "harvey": ["harvey ai"], "hex": ["hex technologies"],
       "instacart": ["maplebear"], "modal": ["modal labs"], "notion": ["notion labs"], "openai": ["openai opco", "openai"], "peloton": ["peloton interactive"],
       "perplexity": ["perplexity ai"], "ramp": ["ramp business"], "robinhood": ["robinhood markets"], "rubrik": ["rubrik"], "runway": ["runway ai"],
       "scaleai": ["scale ai"], "sofi": ["social finance"], "elastic": ["elasticsearch"], "decagon": ["decagon ai"],
       "cerebras": ["cerebras systems"], "fireworks": ["fireworks ai"], "greenhouse": ["greenhouse software"], "ideogram": ["ideogram ai us"], "kodiak": ["kodiak robotics"],
       "lucidmotors": ["lucid usa", "lucid group usa"], "mercor": ["mercor io"], "upstart": ["upstart network"], "airtable": ["formagrid"], "archer": None,
       "linear": None, "sierra": ["sierra technologies"], "baseten": ["baseten labs"], "crusoe": ["crusoe energy systems"],
       "watershed": ["watershed technology"], "elevenlabs": ["eleven labs"], "gitlab": None, "launchdarkly": None, "posthog": None, "ashby": None}   # None = no trustworthy match
rows = []
for (board, comp), g in posts.groupby(["board", "company"]):
    if board in OVR:
        keys = OVR[board]; method = "hand-checked" if keys else "no match"
    else:
        keys = [norm(comp)]; method = "exact name"
    m = pd.DataFrame()
    if keys:
        m = P[P.fein.isin(keys)] if method == "exact name" else P[P.fein.apply(lambda k: any(k == x or k.startswith(x + " ") for x in keys))]
    rows.append(dict(board=board, company=comp, method=method if len(m) else "no match", keys=";".join(keys or []), employer_keys_hit=m.fein.nunique() if len(m) else 0,
                     lca_FY2022_26=int(m.n.sum()) if len(m) else 0, lca_FY2025_26=int(m[m.FY >= 2025].n.sum()) if len(m) else 0,
                     new_FY2025_26=int(m[m.FY >= 2025].new.sum()) if len(m) else 0,
                     lca_by_year=json.dumps({int(y): int(v) for y, v in m.groupby("FY").n.sum().items()}) if len(m) else "{}",
                     low_lvl_share=float(m[m.FY >= 2025].lvl_low.sum() / max(1, m[m.FY >= 2025].lvl_known.sum())) if len(m) else np.nan,
                     soft_share=float(m[m.FY >= 2025].soft.sum() / max(1, m[m.FY >= 2025].n.sum())) if len(m) else np.nan,
                     posts=len(g), **{f"posts_{l}": int((g.label == l).sum()) for l in ["explicit_no", "explicit_yes", "auth_required", "silent"]}))
cm = pd.DataFrame(rows)
sg = []
for _, r in cm.iterrows():
    ks = r["keys"].split(";") if r["keys"] else []
    hit = SIG[SIG.index.map(lambda k: any(k == x or k.startswith(x + " ") for x in ks))] if ks and r.method != "no match" else SIG.iloc[0:0]
    if r.method == "exact name": hit = SIG[SIG.index.isin(ks)]
    sg.append((float(hit.p_files_FY2027.max()) if len(hit) else np.nan, hit.signal.iloc[hit.p_files_FY2027.argmax()] if len(hit) else "no LCA match"))
cm["p_files_FY2027"] = [x[0] for x in sg]; cm["signal"] = [x[1] for x in sg]
cm.to_csv("data/company_map.csv", index=False)
# ---- gap types at post level (matched companies only) ----
ACTIVE = 10     # "hires foreign workers" = >= 10 certified NEW-EMPLOYMENT H-1B LCAs in FY2025-26 (adjustable); renewals do not count
m = posts.merge(cm[["board", "lca_FY2025_26", "new_FY2025_26", "method", "signal"]], on="board")
n_all_matched = int((m.method != "no match").sum())
m = m[(m.method != "no match") & (m.geo == "US")].copy()      # US-located posts only: H-1B is a US visa
m["active_filer"] = m.new_FY2025_26 >= ACTIVE          # main definition: still filing for NEW foreign hires
m["active_total"] = m.lca_FY2025_26 >= ACTIVE           # looser definition (any LCA incl. renewals), kept for comparison
m["gap"] = np.select([(m.label == "explicit_no") & m.active_filer, (m.label == "silent") & m.active_filer, (m.label == "explicit_yes") & ~m.active_filer],
                     ["says-no-but-files", "silent-but-files", "says-yes-but-files-little"], "no gap")
m.drop(columns=["text"], errors="ignore").to_parquet("data/post_gap.parquet", index=False)
rng = np.random.default_rng(0); comps = m.board.unique(); out = {}
def rates(d):
    r = {}
    r["share_explicit_no"] = (d.label == "explicit_no").mean(); r["share_explicit_yes"] = (d.label == "explicit_yes").mean()
    no = d[d.label == "explicit_no"]; yes = d[d.label == "explicit_yes"]; sil = d[d.label == "silent"]
    r["says_no_but_files"] = no.active_filer.mean() if len(no) else np.nan
    r["says_yes_but_files_little"] = (~yes.active_filer).mean() if len(yes) else np.nan
    r["silent_but_files"] = sil.active_filer.mean() if len(sil) else np.nan
    return r
base = rates(m); boots = []
for _ in range(1000):
    pick = rng.choice(comps, len(comps)); d = pd.concat([m[m.board == c] for c in pick]); boots.append(rates(d))
B = pd.DataFrame(boots)
out["n_posts_matched"] = int(len(m)); out["n_posts_matched_all_locations"] = n_all_matched; out["n_companies_matched"] = int(len(comps)); out["active_threshold"] = ACTIVE
out["active_definition"] = "at least %d certified new-employment H-1B LCAs (new foreign hires, renewals excluded) in FY2025-26" % ACTIVE
m2 = m.assign(active_filer=m.active_total); out["rates_if_any_lca_counts"] = {k: float(v) for k, v in rates(m2).items()}
out["rates"] = {k: dict(point=float(v), lo=float(B[k].quantile(.025)), hi=float(B[k].quantile(.975))) for k, v in base.items()}
out["counts"] = m.gap.value_counts().to_dict(); out["label_counts"] = m.label.value_counts().to_dict()
out["companies_no_match"] = cm[cm.method == "no match"].company.tolist()
json.dump(out, open("data/gap_results.json", "w"), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))
pd.set_option("display.width", 220)
print(cm[cm.method != "no match"].sort_values("lca_FY2025_26", ascending=False)[["company", "method", "lca_FY2025_26", "posts", "posts_explicit_no", "posts_explicit_yes", "p_files_FY2027", "signal"]].to_string())

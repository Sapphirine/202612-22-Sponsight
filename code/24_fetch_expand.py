"""Expansion step 2: fetch all open posts (with text) from the cleaned boards (expand/boards_clean.csv)."""
import requests, re, html, concurrent.futures as cf, datetime, pandas as pd
B = pd.read_csv("expand/boards_clean.csv")
boards = [(r.kind, r.token, r.fein, r["name"]) for _, r in B.iterrows()]
def clean(t):
    t = html.unescape(html.unescape(t or "")); t = re.sub(r"<[^>]+>", " ", t); t = html.unescape(t).replace("\xa0", " "); return re.sub(r"\s+", " ", t).strip()
def fetch(b):
    src, tok, fein, nm = b; out = []
    try:
        if src == "greenhouse":
            r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs?content=true", timeout=90).json()
            for j in r["jobs"]:
                out.append(dict(source=src, board=tok, company=j.get("company_name") or tok, job_id=str(j["id"]), title=j["title"],
                    location=(j.get("location") or {}).get("name"), url=j["absolute_url"], updated=j.get("updated_at"),
                    dept=", ".join(d["name"] for d in j.get("departments", [])), text=clean(j.get("content")), fein=fein, lca_name=nm))
        else:
            r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{tok}?includeCompensation=true", timeout=90).json()
            for j in r["jobs"]:
                out.append(dict(source=src, board=tok, company=tok, job_id=j["id"], title=j["title"], location=j.get("location"),
                    url=j.get("jobUrl"), updated=j.get("publishedAt"), dept=j.get("department") or "", text=clean(j.get("descriptionHtml") or j.get("descriptionPlain")), fein=fein, lca_name=nm))
    except Exception as e:
        print("fail", tok, str(e)[:80], flush=True)
    return out
with cf.ThreadPoolExecutor(8) as ex: rows = [r for rs in ex.map(fetch, boards) for r in rs]
df = pd.DataFrame(rows); df["fetched_at"] = datetime.date.today().isoformat()
df.to_parquet("expand/posts_new.parquet", index=False)
print(len(df), df.board.nunique(), "text>200 chars:", round((df.text.str.len() > 200).mean(), 3))

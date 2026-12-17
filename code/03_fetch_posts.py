"""Fetch all open posts (with description text) from the probed Greenhouse/Ashby boards."""
import requests, json, re, html, concurrent.futures as cf, datetime
boards = [b for b in json.load(open("data/boards.json")) if b[2] > 0]
def clean(t):
    t = html.unescape(html.unescape(t or "")); t = re.sub(r"<[^>]+>", " ", t); t = html.unescape(t).replace('\xa0',' '); return re.sub(r"\s+", " ", t).strip()
def fetch(b):
    src, tok, _ = b; out = []
    try:
        if src == "greenhouse":
            r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs?content=true", timeout=60).json()
            for j in r["jobs"]:
                out.append(dict(source=src, board=tok, company=j.get("company_name") or tok, job_id=str(j["id"]), title=j["title"],
                    location=(j.get("location") or {}).get("name"), url=j["absolute_url"], updated=j.get("updated_at"),
                    dept=", ".join(d["name"] for d in j.get("departments", [])), text=clean(j.get("content"))))
        else:
            r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{tok}?includeCompensation=true", timeout=60).json()
            for j in r["jobs"]:
                out.append(dict(source=src, board=tok, company=tok, job_id=j["id"], title=j["title"], location=j.get("location"),
                    url=j.get("jobUrl"), updated=j.get("publishedAt"), dept=j.get("department") or "", text=clean(j.get("descriptionHtml") or j.get("descriptionPlain"))))
    except Exception as e:
        print("fail", tok, e)
    return out
with cf.ThreadPoolExecutor(8) as ex: rows = [r for rs in ex.map(fetch, boards) for r in rs]
import pandas as pd
df = pd.DataFrame(rows); df["fetched_at"] = datetime.date.today().isoformat()
df.to_parquet("data/posts.parquet", index=False)
print(len(df), df.company.nunique(), (df.text.str.len() > 200).mean())

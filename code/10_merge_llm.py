"""Final post labels = LLM label for posts that mention sponsorship/work authorization anywhere; 'silent' for the rest. Rule labels kept as the baseline."""
import hashlib, pandas as pd
P = pd.read_parquet("data/post_labels_rule.parquet"); raw = pd.read_parquet("data/posts.parquet", columns=["source", "board", "job_id"])
P["id"] = [hashlib.md5((a + b + str(j)).encode()).hexdigest()[:12] for a, b, j in zip(raw.source, raw.board, raw.job_id)]
P = P.rename(columns={"label": "label_rule", "evidence": "evidence_rule"})
L = pd.read_csv("data/labels_llm.csv").rename(columns={"label": "label_llm", "quote": "evidence_llm"})
P = P.merge(L[["id", "label_llm", "evidence_llm", "quote_ok", "role_specific"]], on="id", how="left")
P["screened"] = P.label_llm.notna()                       # went through the LLM
P["label"] = P.label_llm.fillna("silent").replace("needs_review", "silent")
P["evidence"] = P.evidence_llm.fillna("")

# ---- POST-HOC corrections, written AFTER reading the human-vs-LLM disagreements (12/9).  The held-out evaluation
# numbers (data/eval_posts.json) are for the labels BEFORE this block; do not report post-fix numbers as validation.
P["label_pre_fix"] = P.label
ev = P.evidence.fillna("")
m1 = (P.label == "auth_required") & ev.str.contains(r"(?:without|no)\s+(?:the\s+)?need\s+for\s+(?:current\s+or\s+future\s+)?(?:employer\s+)?sponsorship", case=False, regex=True)
P.loc[m1, "label"] = "explicit_no"
m2 = (P.label == "auth_required") & ev.str.contains(r"no citizenship requirement|protected individual as defined|1324b|security clearance", case=False, regex=True)
P.loc[m2, "label"] = "silent"; P.loc[m2, "evidence"] = ""
m3 = P.screened & (P.label == "silent") & (P.label_rule == "explicit_no")
print("posthoc: auth->explicit_no", int(m1.sum()), "| auth->silent (EEO/clearance)", int(m2.sum()), "| rule explicit_no where LLM silent (rule wins; rule explicit_no precision was 23/23 in the human sample):", int(m3.sum()))
P.loc[m3, "label"] = "explicit_no"; P.loc[m3, "evidence"] = P.loc[m3, "evidence_rule"].fillna("")
P["posthoc_fixed"] = m1 | m2 | m3

P["role_specific"] = P.role_specific.fillna(False).astype(bool)
import sys; sys.path.insert(0, "code"); from geo import geo
P["geo"] = P.location.map(geo)
P.to_parquet("data/post_labels.parquet", index=False)
print(P.geo.value_counts().to_dict())
s = P[P.screened & (P.label != "silent")]
print(P.label.value_counts().to_dict()); print("non-silent LLM labels with verbatim quote:", s.quote_ok.astype(bool).mean().round(4))
print(P[P.label == "explicit_no"].role_specific.value_counts().to_dict(), "(role_specific among explicit_no)")

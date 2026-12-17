"""Export the team's hand labels (posts and company pairs) as two readable CSV files, next to the model labels.
Usage: python3 code/15_export_hand_labels.py <Nuo_posts.xlsx> <Yizhi_posts.xlsx> <Nuo_pairs.xlsx> <Yizhi_pairs.xlsx>
Needs the private answer keys data/label_key_*.csv (written by 11_make_label_sheets.py). The labels were made blind to the model output;
the model columns are added here only after the evaluation."""
import sys, pandas as pd, openpyxl
def sheet(p, name, cols):
    ws = openpyxl.load_workbook(p)[name]
    return [dict(zip(cols, r)) for r in ws.iter_rows(min_row=2, values_only=True) if r[0] is not None]
PC = ["no", "company", "title", "url", "text_shown", "human_label", "human_key_sentence", "human_role_specific"]
H = pd.DataFrame([dict(x, annotator=w) for w, p in (("Nuo", sys.argv[1]), ("Yizhi", sys.argv[2])) for x in sheet(p, "posts", PC)])
H["no"] = H["no"].astype(int)
K = pd.read_csv("data/label_key_posts.csv")[["no", "annotator", "kind", "llm", "rule", "llm_quote"]]
out = H.merge(K, on=["no", "annotator"]).rename(columns={"kind": "sampled_as", "llm": "llm_label", "rule": "rule_label", "llm_quote": "llm_quote_sentence"})
out = out[["annotator", "no", "company", "title", "url", "sampled_as", "human_label", "human_key_sentence", "human_role_specific", "llm_label", "rule_label", "llm_quote_sentence"]]
out.to_csv("data/hand_labels_posts.csv", index=False); print("posts", len(out), out.human_label.value_counts().to_dict())
QC = ["company_board", "job_link", "lca_employer", "city_state", "lca_job_titles", "lca_count", "human_same_company", "human_note"]
P = pd.DataFrame([dict(x, annotator=w, pos=i) for w, p in (("Nuo", sys.argv[3]), ("Yizhi", sys.argv[4])) for i, x in enumerate(sheet(p, "pairs", QC))])
K = pd.read_csv("data/label_key_pairs.csv").sort_values(["annotator", "no"]); K["pos"] = K.groupby("annotator").cumcount()
q = P.merge(K[["annotator", "pos", "sys", "base"]], on=["annotator", "pos"]).rename(columns={"sys": "system_says_match", "base": "exact_name_says_match"})
q = q[["annotator", "company_board", "lca_employer", "city_state", "lca_job_titles", "lca_count", "job_link", "human_same_company", "human_note", "system_says_match", "exact_name_says_match"]]
q.to_csv("data/hand_labels_pairs.csv", index=False); print("pairs", len(q), q.human_same_company.value_counts().to_dict())

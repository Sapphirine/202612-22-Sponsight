"""The Sponsight pipeline as a list of tasks with dependencies. One source of truth for both
   run_pipeline.py (one command, no extra software) and airflow/dags/sponsight_dag.py (the same graph in Airflow).
Not included, on purpose: hand labeling and its evaluation (11, 12, 13, 15, 16), because they need people, and the Spark versus pandas benchmark (06d), which takes 30+ minutes."""
from dataclasses import dataclass, field

@dataclass
class Task:
    id: str
    cmd: str
    deps: list = field(default_factory=list)
    outputs: list = field(default_factory=list)      # files that exist when the task is done (used to skip finished work)
    refresh_only: bool = False                        # live snapshot steps: only rerun with --refresh, because a new snapshot invalidates the labels
    note: str = ""

TASKS = [
    Task("download_lca", "sh code/00_download_lca.sh", [], ["data/LCA_Disclosure_Data_FY2026_Q4.xlsx"], note="20 Labor Department files"),
    Task("lca_to_parquet", "python3 code/01_lca_to_parquet.py data", ["download_lca"], ["data/parq/LCA_Disclosure_Data_FY2026_Q4.parquet"], note="Excel to parquet, H-1B rows"),
    Task("spark_clean", "python3 code/06a_lca_clean.py", ["lca_to_parquet"], ["data/lca_clean/_SUCCESS"], note="Spark: certified rows, employer key, indicators"),
    Task("spark_panel", "python3 code/06b_panel.py", ["spark_clean"], ["data/panel.parquet"], note="Spark: employer-year panel"),
    Task("pandas_reference", "python3 code/06_features_pandas.py", ["lca_to_parquet"], ["data/panel_pandas.parquet"], note="pandas reference copy of the panel"),
    Task("verify_panel", "python3 code/06c_verify_panel.py", ["spark_panel", "pandas_reference"], ["data/.stamps/verify_panel"], note="Spark panel must equal pandas panel"),
    Task("forecast", "python3 code/07_model.py", ["verify_panel"], ["data/model_results.json", "data/signal_scores.parquet"], note="next-year new-hire forecast"),
    Task("probe_boards", "python3 code/02_probe_boards.py", [], ["data/boards.json"], refresh_only=True, note="which company boards exist"),
    Task("fetch_posts", "python3 code/03_fetch_posts.py", ["probe_boards"], ["data/posts.parquet"], refresh_only=True, note="job post snapshot"),
    Task("rule_labels", "python3 code/04_rule_labels.py", ["fetch_posts"], ["data/post_labels_rule.parquet"], note="keyword-rule baseline labels"),
    Task("link_candidates", "python3 code/05_link.py", ["rule_labels", "lca_to_parquet"], ["data/company_candidates.csv"], note="employer name candidates"),
    Task("make_candidates", "python3 code/09_make_candidates.py", ["rule_labels"], ["out/candidates.jsonl"], note="visa sentences to send to Claude"),
    Task("check_llm_labels", "python3 code/check_llm_labels.py", ["make_candidates"], ["data/.stamps/check_llm_labels"], note="Claude labels must exist (manual, paid step)"),
    Task("merge_labels", "python3 code/10_merge_llm.py", ["check_llm_labels"], ["data/post_labels.parquet"], note="final post labels"),
    Task("gap_analysis", "python3 code/08_gap.py", ["forecast", "merge_labels"], ["data/gap_results.json", "data/company_map.csv", "data/post_gap.parquet"], note="say-versus-do gap"),
    Task("wage_levels", "python3 code/14_wage_levels.py", ["gap_analysis"], ["data/q4_wage_levels.json"], note="question 4: wage levels around the 2026 rule"),
]
BY_ID = {t.id: t for t in TASKS}

def order():
    """Topological order (dependencies first)."""
    seen, out = set(), []
    def visit(t):
        if t.id in seen: return
        seen.add(t.id)
        for d in t.deps: visit(BY_ID[d])
        out.append(t)
    for t in TASKS: visit(t)
    return out

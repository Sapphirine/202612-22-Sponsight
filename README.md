# Sponsight: Say vs. Do in H-1B Sponsorship

EECS E6893 Big Data Analytics, Fall 2026. Nuo Shi and Yizhi Hu, Columbia University.

Sponsight puts what employers say in job posts next to what they actually file with the Department of Labor.
For each of 760 employers it shows (1) what its US job posts say about H-1B sponsorship, (2) how many new-employment
LCAs it filed, and (3) a forecast of whether it will file new-hire LCAs again next year (Likely yes / Possibly / Unlikely).

Report: `docs/Sponsight_Final_Report.pdf`.

## Quick start: run the workbench

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r agent_demo/requirements-claude.txt pytest
python -m pytest agent_demo/tests -q            # 91 tests
export ANTHROPIC_API_KEY=...                     # your own key, typed only in this terminal
streamlit run agent_demo/chat_app.py             # workbench + chat assistant, English / Chinese
```

Never put a key in a file or in the UI. The assistant uses Claude (default model `claude-haiku-5-5`);
the earlier Groq-hosted prototype is still in the code as a fallback (see `agent_demo/GROQ_SETUP.md`).

The app reads the small result snapshot in `data/` (employer map, per-post gap table, forecast scores, evaluation
results). It does not need the raw Labor Department files or the raw job posts.

## Layout

| Path | What it is |
|---|---|
| `code/` | The pipeline, one numbered script per step (00 download, 01 xlsx to parquet, 02-03 job boards, 04 keyword rules, 05 employer matching, 06 Spark clean / panel / benchmark, 07 forecast, 08 gap, 12-19, 29-32 evaluation, 18 verdict backtest, 20 ablation, 21 streaming replay, 23-28 company expansion and app data) |
| `code/pipeline.py`, `code/run_pipeline.py` | The task graph in one place, and a one-command runner |
| `airflow/dags/sponsight_dag.py` | The same 16-task graph as an Airflow DAG |
| `agent_demo/` | Streamlit workbench, chat assistant, six read-only query tools, tests |
| `data/` | Small result files used by the app, plus our hand labels (`hand_labels_*.csv`) |
| `docs/` | Final report |

## Re-running the pipeline

Scripts are run from the project root in numeric order (`python3 code/run_pipeline.py`, or trigger the Airflow DAG).
The pipeline needs Python 3.10+, Java 17 (Spark), `pandas pyarrow pyspark scikit-learn rapidfuzz scipy requests openpyxl`,
and for the labeling step an `ANTHROPIC_API_KEY`. Two inputs are not stored in this repository because of size or
because they are re-fetched live: the 20 public Labor Department LCA disclosure files (`code/00_download_lca.sh`) and the
job-post snapshot (`code/03_fetch_posts.py`, public Greenhouse and Ashby board APIs). The raw posts and the model
labels are therefore not included. Because job boards change over time, a new snapshot will not reproduce our exact counts.

## Data sources

- U.S. Department of Labor, Office of Foreign Labor Certification: LCA disclosure data, FY2022-FY2026.
- U.S. Citizenship and Immigration Services: H-1B Employer Data Hub (used as a cross-check).
- Public job-board APIs from Greenhouse and Ashby.

## Use of AI

Claude Haiku labels job posts and powers the chat assistant at run time (an earlier Groq-hosted prototype remains as a fallback). The code was written with the help of
Claude Code. Evaluation sets were hand labeled by the authors without seeing model outputs.

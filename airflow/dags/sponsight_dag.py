"""Airflow DAG for the Sponsight pipeline: the same task graph as code/pipeline.py, one BashOperator per step.
Trigger by hand (schedule=None). Set the DAG param refresh=True to re-download the job-post snapshot.
Setup: pip install apache-airflow ; export AIRFLOW_HOME=$PWD/airflow ; airflow dags test sponsight_pipeline
The project root is found from this file's location; override with the SPONSIGHT_ROOT environment variable."""
import os, sys, datetime
ROOT = os.environ.get("SPONSIGHT_ROOT") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "code"))
from airflow import DAG
from airflow.models.param import Param
try:
    from airflow.providers.standard.operators.bash import BashOperator    # Airflow 3
except ImportError:
    from airflow.operators.bash import BashOperator                         # Airflow 2
from pipeline import TASKS

with DAG("sponsight_pipeline", start_date=datetime.datetime(2026, 12, 1), schedule=None, catchup=False,
         params={"refresh": Param(False, type="boolean", description="Re-download the job-post snapshot (changes the data; labels must be redone)")},
         default_args={"retries": 1, "retry_delay": datetime.timedelta(seconds=30)}, doc_md=__doc__, tags=["sponsight"]) as dag:
    ops = {}
    for t in TASKS:
        cmd = f"cd '{ROOT}' && {t.cmd}"
        if t.refresh_only:
            cmd = f"cd '{ROOT}' && if [ \"{{{{ params.refresh }}}}\" = \"True\" ]; then {t.cmd}; else echo 'keeping the existing snapshot'; fi"
        retries = 0 if t.id == "check_llm_labels" else None                    # a missing-labels failure cannot fix itself
        cmd += " "      # trailing space: Airflow would treat a command ending in .sh as a template file name
        ops[t.id] = BashOperator(task_id=t.id, bash_command=cmd, doc_md=t.note, **({"retries": retries} if retries is not None else {}))
    for t in TASKS:
        for d in t.deps: ops[d] >> ops[t.id]

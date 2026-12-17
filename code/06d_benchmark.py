"""Step 06d: Spark versus pandas on the same job (LCA parquet -> employer-year panel), at several data sizes.
Each measurement runs in a fresh process. Time is wall-clock from reading the files to the panel written to disk;
for Spark the JVM/session start-up is reported separately. Both use only the 12 columns the job needs.
Local mode on one machine; the Spark rows with 1 or 2 cores describe a single machine, not a cluster.
Run:  python3 code/06d_benchmark.py           (about 30 to 45 minutes)      writes data/benchmark.csv and out/benchmark.png"""
import sys, os, json, time, glob, subprocess, resource, argparse
sys.path.insert(0, "code")
FILES = sorted(glob.glob("data/parq/*.parquet"))
COLS = ["DECISION_DATE", "RECEIVED_DATE", "CASE_STATUS", "EMPLOYER_NAME", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT",
        "CONTINUED_EMPLOYMENT", "PW_WAGE_LEVEL", "SOC_CODE", "H_1B_DEPENDENT", "WORKSITE_STATE", "NAICS_CODE"]


def worker_pandas(files, out, vec=False):
    import pandas as pd
    resource.setrlimit(resource.RLIMIT_DATA, (5632 * 1024**2, 5632 * 1024**2))   # about 5.5 GB of heap: raise MemoryError instead of being OOM-killed
    t0 = time.time()
    import pyarrow.parquet as pq
    df = pd.concat([pd.read_parquet(f, columns=[c for c in COLS if c in pq.read_schema(f).names]) for f in files], ignore_index=True)   # FY2025_Q1 has no H_1B_DEPENDENT column
    df["decision"] = pd.to_datetime(df.DECISION_DATE, errors="coerce").fillna(pd.to_datetime(df.RECEIVED_DATE, errors="coerce"))
    df["FY"] = df.decision.dt.year + (df.decision.dt.month >= 10).astype(int)
    df = df[df.FY.between(2022, 2026)]
    df = df[df.CASE_STATUS.astype(str).str.startswith("Certified")].copy()
    SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
    nm = df.EMPLOYER_NAME.astype(str).str.lower().str.replace(r"[^a-z0-9 ]", " ", regex=True).str.replace(SUF, " ", regex=True)
    df["fein"] = nm.str.replace(r"\s+", " ", regex=True).str.strip()
    df["workers"] = df.TOTAL_WORKER_POSITIONS.fillna(1).clip(1, 200)
    df["new"] = (df.NEW_EMPLOYMENT.fillna(0) > 0).astype(int); df["cont"] = (df.CONTINUED_EMPLOYMENT.fillna(0) > 0).astype(int)
    lvl = df.PW_WAGE_LEVEL.astype(str).str.upper().str.strip()
    df["lvl_low"] = lvl.isin(["I", "II"]).astype(int); df["lvl_known"] = lvl.isin(["I", "II", "III", "IV"]).astype(int)
    df["soft"] = df.SOC_CODE.astype(str).str.startswith(("15-", "17-")).astype(int)
    df["dep"] = df.H_1B_DEPENDENT.astype(str).str.upper().str.startswith("Y").astype(int)
    p = df.groupby(["fein", "FY"]).agg(n=("new", "size"), workers=("workers", "sum"), new=("new", "sum"), cont=("cont", "sum"),
        lvl_low=("lvl_low", "sum"), lvl_known=("lvl_known", "sum"), soft=("soft", "sum"), dep=("dep", "max"),
        states=("WORKSITE_STATE", "nunique"), **({} if vec else {"name": ("EMPLOYER_NAME", lambda s: s.value_counts().index[0])})).reset_index()
    if vec:       # same answer without a Python function per group: count each spelling, keep the most common, ties broken alphabetically
        top = (df.groupby(["fein", "FY", "EMPLOYER_NAME"]).size().rename("c").reset_index()
                 .sort_values(["fein", "FY", "c", "EMPLOYER_NAME"], ascending=[True, True, False, True]).drop_duplicates(["fein", "FY"])
                 .rename(columns={"EMPLOYER_NAME": "name"}).drop(columns="c"))
        p = p.merge(top, on=["fein", "FY"])
    p.to_parquet(out, index=False)
    return dict(job_s=time.time() - t0, startup_s=0.0, rows_in=len(df), panel_rows=len(p), peak_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)


def worker_spark(files, out, cores):
    from spark_panel import get_spark, read_lca, clean, aggregate, write_single_parquet
    t0 = time.time(); spark = get_spark(cores=cores); startup = time.time() - t0
    t1 = time.time()
    c = clean(read_lca(spark, files)); panel = aggregate(c); write_single_parquet(panel, out)
    job = time.time() - t1
    import pandas as pd
    n = len(pd.read_parquet(out)); spark.stop()
    return dict(job_s=job, startup_s=startup, rows_in=-1, panel_rows=n, peak_mb=-1)


def run_worker(a):
    files = (FILES[:a.files]) * a.dup
    out = f"/tmp/bench_{a.engine}_{a.cores}_{os.getpid()}.parquet"
    r = worker_pandas(files, out, vec=(a.engine == "pandas_vec")) if a.engine.startswith("pandas") else worker_spark(files, out, a.cores)
    try: os.remove(out)
    except OSError: pass
    print("RESULT " + json.dumps(r))


def main(only_pandas_from=None, add_engine=None):
    import pandas as pd
    rows_per_file = 146000
    sizes = [(1, 1), (4, 1), (10, 1), (20, 1), (20, 2), (20, 4)]
    configs = [("pandas", 1), ("spark", 1), ("spark", 2)]
    reps = 2
    res = []
    if add_engine:               # keep the old csv, add this engine at every size
        old = pd.read_csv("data/benchmark.csv"); old = old[old.engine != add_engine]; res = old.to_dict("records"); configs = [(add_engine, 1)]
    elif only_pandas_from:        # redo the pandas runs at this many files or more, keep every other row of the old csv
        old = pd.read_csv("data/benchmark.csv"); old = old[~((old.engine == "pandas") & (old.files >= only_pandas_from))]
        res = old.to_dict("records"); sizes = [x for x in sizes if x[0] >= only_pandas_from]; configs = [("pandas", 1)]
    for files, dup in sizes:
        for eng, cores in configs:
            for rep in range(reps):
                cmd = [sys.executable, "-I", __file__, "--worker", "--engine", eng, "--cores", str(cores), "--files", str(files), "--dup", str(dup)]
                env = dict(os.environ, PYTHONPATH="code")
                t = time.time(); p = subprocess.run(cmd, capture_output=True, text=True, env=env)
                line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
                if p.returncode == 0 and line:
                    r = json.loads(line[0][7:]); r["status"] = "ok"
                else:
                    err = (p.stderr or "")[-300:]
                    r = dict(job_s=None, startup_s=None, rows_in=None, panel_rows=None, peak_mb=None, status="MemoryError" if "MemoryError" in err else "failed")
                r.update(engine=eng, cores=cores, files=files, dup=dup, rep=rep, input_rows_approx=files * dup * rows_per_file)
                res.append(r); print(r, f"(wall {time.time()-t:.0f}s)", flush=True)
                pd.DataFrame(res).to_csv("data/benchmark.csv", index=False)
    plot()


def plot():
    import pandas as pd, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    d = pd.read_csv("data/benchmark.csv")
    ok = d[d.status == "ok"]
    g = ok.groupby(["engine", "cores", "input_rows_approx"]).agg(seconds=("job_s", "median"), startup=("startup_s", "median")).reset_index()
    g.to_csv("data/benchmark_summary.csv", index=False)
    style = {("pandas", 1): ("pandas, as first written (Python function per group)", "#8A9BB0", "o"),
             ("pandas_vec", 1): ("pandas, vectorized", "#127475", "s"),
             ("spark", 1): ("Spark local, 1 core", "#D9822B", "^"), ("spark", 2): ("Spark local, 2 cores", "#B23A48", "v")}
    fig, ax = plt.subplots(figsize=(7.6, 4.4))
    for (eng, cores), s2 in g.groupby(["engine", "cores"]):
        lab, col, mk = style[(eng, cores)]; ax.plot(s2.input_rows_approx / 1e6, s2.seconds, marker=mk, color=col, label=lab)
    fail = d[d.status == "MemoryError"]
    if len(fail): ax.scatter([fail.input_rows_approx.min() / 1e6] * 2, [1.0, 1.0], marker="X", s=70, color=["#8A9BB0", "#127475"], zorder=5)
    ax.annotate("pandas out of memory\n(5.5 GB limit)", xy=(11.68, 1.0), xytext=(7.3, 0.6), fontsize=8, color="#444", arrowprops=dict(arrowstyle="->", color="#888"))
    ax.set_yscale("log"); ax.set_xlabel("Input rows (millions). The real data is 2.9M rows; the last two points repeat it 2 and 4 times.")
    ax.set_ylabel("Seconds, log scale (median of 2 runs)"); ax.set_title("Employer-year panel job: Spark (local) versus pandas, 2-core machine")
    ax.legend(fontsize=8); ax.grid(alpha=.3, which="both"); fig.tight_layout(); os.makedirs("out", exist_ok=True); fig.savefig("out/benchmark.png", dpi=170)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--worker", action="store_true"); ap.add_argument("--engine"); ap.add_argument("--cores", type=int, default=1)
    ap.add_argument("--files", type=int, default=20); ap.add_argument("--dup", type=int, default=1); ap.add_argument("--plot", action="store_true"); ap.add_argument("--redo-pandas-from", type=int, default=None); ap.add_argument("--add-engine", default=None)
    a = ap.parse_args()
    run_worker(a) if a.worker else (plot() if a.plot else main(a.redo_pandas_from, a.add_engine))

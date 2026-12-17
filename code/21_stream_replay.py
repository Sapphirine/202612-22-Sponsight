"""Replay the 20 quarterly DOL LCA files as a stream with Spark Structured Streaming (local mode, one machine).
Each quarter file is dropped into a landing folder one at a time, as the Department of Labor would publish it. A stateful streaming
aggregation (Spark keeps the employer-by-year counts as state, with a checkpoint) updates only the employers that appear in the new file.
After every quarter we record: end-to-end latency (file arrives -> state updated), rows per second, how many employers are
'active' (>= 10 new-hire LCAs in the last two fiscal years) and how many of our matched employers are active.
At the end the streamed table is compared with the batch panel (exactness), and the per-quarter latency is compared with recomputing
the whole table from scratch after each arrival. Not real-time: a historical replay on one machine. Output: data/stream_replay.json/.csv"""
import os, sys, time, glob, shutil, json, re
import numpy as np, pandas as pd, pyarrow.parquet as pq
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pyspark.sql import functions as F, types as T
import spark_panel as sp
CORES = sys.argv[sys.argv.index("--cores") + 1] if "--cores" in sys.argv else "2"
LAND, CKPT = "data/stream/in", "data/stream/ckpt"
for d in (LAND, CKPT, "data/stream/tmp"): shutil.rmtree(d, ignore_errors=True)
os.makedirs(LAND); os.makedirs("data/stream/tmp")
files = sorted(glob.glob("data/parq/LCA_Disclosure_Data_FY*_Q*.parquet"), key=lambda f: tuple(map(int, re.findall(r"FY(\d+)_Q(\d)", f)[0])))
file_rows = [pq.ParquetFile(f).metadata.num_rows for f in files]
SCHEMA = T.StructType([T.StructField("DECISION_DATE", T.TimestampType()), T.StructField("RECEIVED_DATE", T.TimestampType()),
    T.StructField("CASE_STATUS", T.StringType()), T.StructField("EMPLOYER_NAME", T.StringType()), T.StructField("TOTAL_WORKER_POSITIONS", T.LongType()),
    T.StructField("NEW_EMPLOYMENT", T.LongType()), T.StructField("CONTINUED_EMPLOYMENT", T.LongType()), T.StructField("PW_WAGE_LEVEL", T.StringType()),
    T.StructField("SOC_CODE", T.StringType()), T.StructField("H_1B_DEPENDENT", T.StringType()), T.StructField("WORKSITE_STATE", T.StringType()),
    T.StructField("NAICS_CODE", T.StringType())])
NUM = ["n", "workers", "new", "cont", "lvl_low", "lvl_known", "soft", "dep"]
def agg_stream(c):          # streaming-safe aggregation (no distinct count, no join): the 8 additive/max columns of the panel
    return c.groupBy("fein", "FY").agg(F.count("*").alias("n"), F.sum("workers").alias("workers"), F.sum("new").alias("new"), F.sum("cont").alias("cont"),
        F.sum("lvl_low").alias("lvl_low"), F.sum("lvl_known").alias("lvl_known"), F.sum("soft").alias("soft"), F.max("dep").alias("dep"))
matched = set()
for ks in pd.read_csv("data/company_map.csv")["keys"].dropna(): matched |= set(str(ks).split(";"))
spark = sp.get_spark(cores=CORES, shuffle=8, mem="4g")
spark.conf.set("spark.sql.streaming.stateStore.providerClass", "org.apache.spark.sql.execution.streaming.state.HDFSBackedStateStoreProvider")
raw = spark.readStream.schema(SCHEMA).option("maxFilesPerTrigger", 1).parquet(LAND)
agg = agg_stream(sp.clean(raw))
state = pd.DataFrame(columns=["fein", "FY"] + NUM).set_index(["fein", "FY"]); log = []; done = {"n": 0, "t": None}
def on_batch(df, bid):
    global state
    t0 = time.time(); upd = df.toPandas().set_index(["fein", "FY"])
    old_n = state.n.reindex(upd.index).fillna(0).values
    used = int((upd.n.values - old_n).sum()); touched = int(upd.reset_index().fein.nunique())
    state = pd.concat([state[~state.index.isin(upd.index)], upd]).sort_index()
    T_ = int(state.reset_index().FY.max()); nw = state["new"].unstack(fill_value=0)
    new2 = nw.get(T_, 0) + (nw.get(T_ - 1, 0) if (T_ - 1) in nw.columns else 0); active = new2 >= 10
    log.append(dict(batch=int(bid), employers_updated=touched, certified_rows_used=used, state_rows=int(len(state)), as_of_FY=T_, active_employers=int(active.sum()),
                    matched_active=int(active.reindex(list(matched)).fillna(False).sum()), foreach_seconds=round(time.time() - t0, 3)))
    done["n"] += 1; done["t"] = time.time()
q = agg.writeStream.outputMode("update").foreachBatch(on_batch).option("checkpointLocation", CKPT).trigger(processingTime="500 milliseconds").start()
for k, f in enumerate(files):
    t_arr = time.time(); shutil.copy(f, os.path.join("data/stream/tmp", os.path.basename(f))); os.replace(os.path.join("data/stream/tmp", os.path.basename(f)), os.path.join(LAND, os.path.basename(f))); target = k + 1   # copy then atomic rename: Spark never sees a half-written file
    while done["n"] < target:
        if not q.isActive: raise RuntimeError(q.exception())
        time.sleep(0.05)
        if time.time() - t_arr > 900: raise TimeoutError(f"batch {k} did not finish")
    lat = done["t"] - t_arr; r = log[-1]; r.update(file=os.path.basename(f).replace("LCA_Disclosure_Data_", "").replace(".parquet", ""), file_rows=int(file_rows[k]),
        latency_s=round(lat, 2), rows_per_s=round(file_rows[k] / lat)); print(r, flush=True)
q.stop()
# ---- exactness against the batch panel ----
B = pd.read_parquet("data/panel.parquet").set_index(["fein", "FY"])[NUM]
S = state[NUM].astype(float); J = B.astype(float).join(S, how="outer", lsuffix="_batch", rsuffix="_stream")
mism = {c: int((J[c + "_batch"].fillna(-1) != J[c + "_stream"].fillna(-1)).sum()) for c in NUM}
exact = dict(batch_rows=int(len(B)), stream_rows=int(len(S)), mismatching_rows_per_column=mism)
print("EXACTNESS", exact, flush=True)
# ---- cost of recomputing everything from scratch after each arrival ----
rec = []
for k in (1, 5, 10, 15, 20):
    t0 = time.time(); df = spark.read.schema(SCHEMA).parquet(*files[:k]); n_ = agg_stream(sp.clean(df)).count(); rec.append(dict(after_files=k, seconds=round(time.time() - t0, 2), keys=int(n_)))
    print("recompute", rec[-1], flush=True)
L = pd.DataFrame(log); L.to_csv("data/stream_replay.csv", index=False)
res = dict(cores=CORES, quarters=len(files), median_latency_s=round(float(L.latency_s.median()), 2), max_latency_s=float(L.latency_s.max()),
           median_rows_per_s=int(L.rows_per_s.median()), total_rows=int(sum(file_rows)), exactness=exact, full_recompute_after_k_files=rec,
           note="replay of historical quarterly files on one machine; Spark Structured Streaming, local mode; not real-time")
json.dump(res, open("data/stream_replay.json", "w"), indent=1); print(json.dumps(res, indent=1)); spark.stop()

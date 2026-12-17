"""Step 06b (Spark): cleaned LCAs -> employer-by-year panel. Reads data/lca_clean/, writes data/panel.parquet.
This panel feeds the forecast (07) and the gap analysis (08). Run: python3 code/06b_panel.py"""
import sys, time
sys.path.insert(0, "code")
from spark_panel import get_spark, aggregate, write_single_parquet
t0 = time.time()
spark = get_spark()
panel = aggregate(spark.read.parquet("data/lca_clean_v2"))
write_single_parquet(panel, "data/panel_v2.parquet")
import pandas as pd
p = pd.read_parquet("data/panel_v2.parquet")
print("panel:", p.shape, "employer keys:", p.fein.nunique(), f"({time.time()-t0:.0f}s)")
print(p.groupby("FY").agg(employers=("fein", "nunique"), lca=("n", "sum")))
spark.stop()

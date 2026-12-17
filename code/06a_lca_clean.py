"""Step 06a (Spark): LCA parquet files -> cleaned, certified H-1B rows with the employer key, partitioned by fiscal year.
Reads data/parq/*.parquet, writes data/lca_clean/FY=*/ . Run: python3 code/06a_lca_clean.py"""
import sys, time, glob
sys.path.insert(0, "code")
from spark_panel import get_spark, read_lca, clean
t0 = time.time()
spark = get_spark()
files = sorted(glob.glob("data/parq/*.parquet"))
c = clean(read_lca(spark, files), 2018, 2026, dedupe=True)
c.write.mode("overwrite").partitionBy("FY").parquet("data/lca_clean_v2")
n = spark.read.parquet("data/lca_clean_v2").count()
print(f"cleaned certified LCAs, FY2018-26: {n:,} rows -> data/lca_clean_v2/  ({time.time()-t0:.0f}s)")
spark.stop()

"""Spark implementation of the LCA clean and employer-year panel steps (the main path).
Used by 06a_lca_clean.py, 06b_panel.py and 06d_benchmark.py. Local mode only: one machine, no cluster."""
import glob, os, shutil
from pyspark.sql import SparkSession, functions as F, Window

SUF = r"\b(inc|incorporated|llc|l l c|corp|corporation|co|company|ltd|limited|lp|llp|plc|pc|pllc)\b"
NEED = ["CASE_NUMBER", "DECISION_DATE", "RECEIVED_DATE", "CASE_STATUS", "EMPLOYER_NAME", "TOTAL_WORKER_POSITIONS", "NEW_EMPLOYMENT",
        "CONTINUED_EMPLOYMENT", "PW_WAGE_LEVEL", "SOC_CODE", "H_1B_DEPENDENT", "WORKSITE_STATE", "NAICS_CODE"]
CLEAN_COLS = ["fein", "FY", "EMPLOYER_NAME", "WORKSITE_STATE", "naics2", "workers", "new", "cont", "lvl_low", "lvl_known", "soft", "dep"]


def get_spark(cores="*", shuffle=8, mem="4g"):
    s = (SparkSession.builder.master(f"local[{cores}]").appName("sponsight").config("spark.driver.memory", mem)
         .config("spark.sql.session.timeZone", "UTC").config("spark.sql.shuffle.partitions", str(shuffle))
         .config("spark.ui.enabled", "false").getOrCreate())
    s.sparkContext.setLogLevel("ERROR")
    return s


def read_lca(spark, files):
    df = spark.read.option("mergeSchema", "true").parquet(*files)
    return df.select(*[c for c in NEED if c in df.columns])


def clean(df, fy_lo=2022, fy_hi=2026, dedupe=False):
    """Certified LCAs in fiscal years fy_lo to fy_hi (default FY2022 to 2026; v2 uses 2018 to 2026), with the employer key and the 0/1 indicator columns used by the panel."""
    dec = F.coalesce(F.to_timestamp("DECISION_DATE"), F.to_timestamp("RECEIVED_DATE"))
    df = df.withColumn("decision", dec).withColumn("FY", F.year("decision") + F.when(F.month("decision") >= 10, 1).otherwise(0))
    df = df.filter(F.col("FY").between(fy_lo, fy_hi)).filter(F.upper(F.col("CASE_STATUS")).startswith("CERTIFIED"))
    if dedupe:   # DOL files list some cases twice (certified, then certified-withdrawn; or repeated in the next quarter's file): keep the earliest record per case
        w = Window.partitionBy("CASE_NUMBER").orderBy(F.col("decision").asc_nulls_last(), F.col("CASE_STATUS").asc())
        df = df.filter(F.col("CASE_NUMBER").isNotNull()).withColumn("_r", F.row_number().over(w)).filter("_r = 1").drop("_r")
    nm = F.regexp_replace(F.regexp_replace(F.lower(F.col("EMPLOYER_NAME")), r"[^a-z0-9 ]", " "), SUF, " ")
    df = df.withColumn("fein", F.trim(F.regexp_replace(nm, r"\s+", " ")))   # 'fein' = normalized employer key (FEIN is blank in FY2022-23)
    lvl = F.upper(F.trim(F.col("PW_WAGE_LEVEL").cast("string")))
    df = (df.withColumn("workers", F.least(F.greatest(F.coalesce(F.col("TOTAL_WORKER_POSITIONS").cast("double"), F.lit(1.0)), F.lit(1.0)), F.lit(200.0)))
            .withColumn("new", F.when(F.coalesce(F.col("NEW_EMPLOYMENT").cast("double"), F.lit(0.0)) > 0, 1).otherwise(0))
            .withColumn("cont", F.when(F.coalesce(F.col("CONTINUED_EMPLOYMENT").cast("double"), F.lit(0.0)) > 0, 1).otherwise(0))
            .withColumn("lvl_low", F.when(lvl.isin("I", "II"), 1).otherwise(0))
            .withColumn("lvl_known", F.when(lvl.isin("I", "II", "III", "IV"), 1).otherwise(0))
            .withColumn("soft", F.when(F.coalesce(F.col("SOC_CODE").cast("string").rlike(r"^(15-|17-)"), F.lit(False)), 1).otherwise(0))
            .withColumn("dep", F.when(F.coalesce(F.upper(F.col("H_1B_DEPENDENT").cast("string")).startswith("Y"), F.lit(False)), 1).otherwise(0))
            .withColumn("naics2", F.substring(F.col("NAICS_CODE").cast("string"), 1, 2)))
    return df.select(*CLEAN_COLS)


def aggregate(c):
    """One row per (employer key, fiscal year)."""
    panel = c.groupBy("fein", "FY").agg(
        F.count("*").alias("n"), F.sum("workers").alias("workers"), F.sum("new").alias("new"), F.sum("cont").alias("cont"),
        F.sum("lvl_low").alias("lvl_low"), F.sum("lvl_known").alias("lvl_known"), F.sum("soft").alias("soft"), F.max("dep").alias("dep"),
        F.countDistinct("WORKSITE_STATE").alias("states"), F.first("naics2").alias("naics"))
    cnt = c.groupBy("fein", "FY", "EMPLOYER_NAME").count()
    w = Window.partitionBy("fein", "FY").orderBy(F.desc("count"), F.asc("EMPLOYER_NAME"))
    top = cnt.withColumn("r", F.row_number().over(w)).filter("r = 1").select("fein", "FY", F.col("EMPLOYER_NAME").alias("name"))
    return panel.join(top, ["fein", "FY"])


def write_single_parquet(sdf, path):
    """Write a small result as one ordinary parquet file at `path` (so pandas reads it like any other file)."""
    tmp = path + "._spark_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    sdf.coalesce(1).write.mode("overwrite").parquet(tmp)
    part = glob.glob(os.path.join(tmp, "part-*.parquet"))[0]
    if os.path.exists(path):
        os.remove(path) if os.path.isfile(path) else shutil.rmtree(path)
    shutil.move(part, path)
    shutil.rmtree(tmp, ignore_errors=True)

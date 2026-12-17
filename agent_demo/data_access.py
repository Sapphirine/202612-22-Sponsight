"""Load existing snapshots without importing or executing the original app/pipeline."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

LABELS = ("explicit_yes", "explicit_no", "auth_required", "silent")
GAPS = ("says-no-but-files", "silent-but-files", "says-yes-but-files-little", "no gap")
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class DataAccessError(Exception):
    """A required snapshot is absent or incompatible."""


def json_safe(value: Any) -> Any:
    """Convert pandas/numpy scalars and missing values to strict JSON values."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if value is None or (not isinstance(value, (str, dict, list, tuple)) and pd.isna(value)):
        return None
    if hasattr(value, "item"):
        return json_safe(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


class DataStore:
    def __init__(self, data_dir: str | Path | None = None):
        self.data_dir = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
        self._tables: dict[str, pd.DataFrame] = {}
        self._json: dict[str, Any] = {}

    def table(self, filename: str, required: tuple[str, ...] = ()) -> pd.DataFrame:
        if filename not in self._tables:
            path = self.data_dir / filename
            try:
                table = pd.read_parquet(path) if path.suffix == ".parquet" else pd.read_csv(path)
            except (OSError, ValueError, ImportError) as exc:
                raise DataAccessError(f"Cannot read {filename}; check the file and pandas/pyarrow installation.") from exc
            self._tables[filename] = table
        table = self._tables[filename]
        missing = set(required) - set(table.columns)
        if missing:
            raise DataAccessError(f"{filename} is missing columns: {', '.join(sorted(missing))}")
        return table.copy(deep=True)

    def read_json(self, filename: str) -> Any:
        if filename not in self._json:
            try:
                with (self.data_dir / filename).open(encoding="utf-8") as handle:
                    self._json[filename] = json.load(handle)
            except (OSError, ValueError) as exc:
                raise DataAccessError(f"Cannot read {filename}; check the snapshot.") from exc
        # Callers must not mutate the cached source data.
        return json.loads(json.dumps(self._json[filename]))

    @property
    def companies(self) -> pd.DataFrame:
        return self.table("company_map.csv", ("board", "company", "method", "lca_by_year",
                         "lca_FY2022_26", "lca_FY2025_26", "new_FY2025_26",
                         "keys", "signal", "p_files_FY2027"))

    @property
    def posts(self) -> pd.DataFrame:
        posts = self.table("post_gap.parquet", ("id", "board", "company", "title", "location",
                           "url", "label", "evidence", "geo", "gap", "fetched_at"))
        # This file is a matched-employer US subset, not the universe of scraped posts.
        return posts.loc[posts["geo"].eq("US")].copy()

    def _employer_count(self, posts: pd.DataFrame) -> int:
        """Distinct employers (not job boards): a few employers run two boards, so boards over-count by a couple."""
        try:
            cm = self.table("company_map.csv", ("board", "keys"))
            keys = cm.loc[cm["board"].isin(posts["board"].unique()), "keys"].astype(str).str.split(";").str[0]
            return int(keys.nunique()) or int(posts["board"].nunique())
        except Exception:
            return int(posts["board"].nunique())

    def scope(self) -> dict:
        posts = self.posts
        dates = sorted(posts.fetched_at.dropna().astype(str).unique().tolist())
        return {
            "post_population": "US posts in post_gap.parquet (matched employers only)",
            "post_count": len(posts), "employers_with_us_posts": self._employer_count(posts),
            "snapshot_dates": dates, "filing_fiscal_years": [2022, 2023, 2024, 2025, 2026],
            "forecast_fiscal_year": 2027, "live_data": False,
        }

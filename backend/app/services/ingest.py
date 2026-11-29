"""Validate tabular indicator data from CSV/Excel uploads or external APIs."""
import io
from dataclasses import dataclass, field

import pandas as pd

REQUIRED_COLUMNS = ["region", "year", "category", "metric", "value", "unit"]
CATEGORIES = {"infrastructure", "energy", "transport", "emissions", "environment"}
MAX_ROWS = 50_000


@dataclass
class ValidationResult:
    rows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and bool(self.rows)


def read_table(filename: str, content: bytes) -> pd.DataFrame:
    name = filename.lower()
    if name.endswith(".csv"):
        return pd.read_csv(io.BytesIO(content))
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(content))
    raise ValueError("Only .csv and .xlsx files are supported")


def validate(df: pd.DataFrame, region_ids: dict[str, int]) -> ValidationResult:
    """Check columns, types and references; return clean rows or a list of row-level errors."""
    result = ValidationResult()
    df = df.rename(columns=lambda c: str(c).strip().lower())
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        result.errors.append(f"Missing required columns: {', '.join(missing)}")
        return result
    if len(df) == 0:
        result.errors.append("File contains no data rows")
        return result
    if len(df) > MAX_ROWS:
        result.errors.append(f"Too many rows ({len(df)}); limit is {MAX_ROWS}")
        return result

    lookup = {k.lower(): v for k, v in region_ids.items()}
    seen = set()
    for i, rec in enumerate(df[REQUIRED_COLUMNS].to_dict("records"), start=2):  # row 1 = header
        problems = []
        region = str(rec["region"]).strip()
        region_id = lookup.get(region.lower())
        if region_id is None:
            problems.append(f"unknown region '{region}'")
        try:
            year = int(rec["year"])
            if not 1900 <= year <= 2100:
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"invalid year '{rec['year']}'")
            year = None
        category = str(rec["category"]).strip().lower()
        if category not in CATEGORIES:
            problems.append(f"invalid category '{rec['category']}'")
        metric = str(rec["metric"]).strip().lower().replace(" ", "_")
        if not metric or metric == "nan":
            problems.append("metric is empty")
        try:
            value = float(rec["value"])
            if pd.isna(value):
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"invalid value '{rec['value']}'")
            value = None
        unit = str(rec["unit"]).strip()
        if not unit or unit == "nan":
            problems.append("unit is empty")

        key = (region_id, year, metric)
        if not problems and key in seen:
            problems.append("duplicate region/year/metric row")
        seen.add(key)

        if problems:
            if len(result.errors) < 50:
                result.errors.append(f"Row {i}: " + "; ".join(problems))
            continue
        result.rows.append({"region_id": region_id, "year": year, "category": category,
                            "metric": metric, "value": value, "unit": unit})
    return result

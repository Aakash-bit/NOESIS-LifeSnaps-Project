
from pathlib import Path
import pandas as pd

SILVER_DIR = Path("data/silver")
GOLD_DIR = Path("data/gold")
REPORT_DIR = Path("docs/data_quality")

GOLD_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# Keep only fields needed for the first analytical dashboard.
DAILY_COLUMNS = [
    "id",
    "date",
    "steps",
    "calories",
    "distance",
    "resting_hr",
    "sleep_duration",
    "minutesAsleep",
    "minutesAwake",
    "sleep_efficiency",
    "stress_score",
    "quality_flag",
]

HOURLY_COLUMNS = [
    "id",
    "date",
    "hour",
    "steps",
    "calories",
    "distance",
    "bpm",
    "temperature",
    "quality_flag",
]


def load_available_columns(path, desired_columns):
    df = pd.read_parquet(path)
    selected = [c for c in desired_columns if c in df.columns]
    return df[selected].copy()


def create_daily_gold():
    path = (
        SILVER_DIR / "daily"
        / "daily_fitbit_sema_df_unprocessed_silver.parquet"
    )
    df = load_available_columns(path, DAILY_COLUMNS)

    # Convert analytical measurements to numeric where applicable.
    numeric_columns = [
        c for c in df.columns
        if c not in ["id", "date", "quality_flag"]
    ]
    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["date"] = pd.to_datetime(df["date"], errors="coerce")

    # Do not fill missing measurements with zero.
    df["measurement_count"] = df[numeric_columns].notna().sum(axis=1)

    output = GOLD_DIR / "daily_analytics.parquet"
    df.to_parquet(output, index=False)

    print("\nDaily Gold")
    print("Rows:", f"{len(df):,}")
    print("Columns:", len(df.columns))
    print("Saved:", output)


def create_hourly_gold():
    path = (
        SILVER_DIR / "hourly"
        / "hourly_fitbit_sema_df_unprocessed_silver.parquet"
    )
    df = load_available_columns(path, HOURLY_COLUMNS)

    numeric_columns = [
        c for c in df.columns
        if c not in ["id", "date", "quality_flag"]
    ]
    for col in numeric_columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["date"] = pd.to_datetime(df["date"], errors="coerce")

    df["measurement_count"] = df[numeric_columns].notna().sum(axis=1)

    output = GOLD_DIR / "hourly_analytics.parquet"
    df.to_parquet(output, index=False)

    print("\nHourly Gold")
    print("Rows:", f"{len(df):,}")
    print("Columns:", len(df.columns))
    print("Saved:", output)


def create_quality_summary():
    rows = []

    for path in sorted(SILVER_DIR.rglob("*.parquet")):
        df = pd.read_parquet(path)

        rows.append({
            "dataset": path.name,
            "row_count": len(df),
            "column_count": len(df.columns),
            "quality_valid_rows": int(
                (df["quality_flag"] == "valid").sum()
            ),
            "duplicate_review_rows": int(
                (df["quality_flag"] == "duplicate_key_review").sum()
            ),
            "conflicting_rows": int(
                (
                    df["quality_flag"]
                    == "conflicting_duplicate_preserved"
                ).sum()
            ),
            "missing_cells": int(df.isna().sum().sum()),
        })

    report = pd.DataFrame(rows)
    output = GOLD_DIR / "data_quality_summary.csv"
    report.to_csv(output, index=False)

    print("\nQuality summary")
    print(report.to_string(index=False))
    print("Saved:", output)


def main():
    create_daily_gold()
    create_hourly_gold()
    create_quality_summary()
    print("\nGold layer created successfully.")


if __name__ == "__main__":
    main()


from pathlib import Path
import pandas as pd

BRONZE_DIR = Path("data/bronze")
SILVER_DIR = Path("data/silver")
REPORT_DIR = Path("docs/data_quality")

TECHNICAL_COLUMNS = [
    "Unnamed: 0",
    "_source_file",
    "_source_granularity",
    "_ingestion_timestamp",
]


def create_silver(source: Path) -> None:
    print(f"\nProcessing: {source}")

    df = pd.read_parquet(source)
    original_rows = len(df)

    # Validate required columns before transformation.
    required = ["id", "date"]
    missing_columns = [
        col for col in required if col not in df.columns
    ]
    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    # Standardize date values without silently dropping invalid dates.
    df["date"] = pd.to_datetime(
        df["date"], errors="coerce"
    ).dt.normalize()

    if df["date"].isna().any():
        raise ValueError(
            f"{source}: invalid dates found; investigate before Silver"
        )

    # Create a consistent participant-date-hour key.
    keys = ["id", "date"]
    if "hour" in df.columns:
        df["hour"] = pd.to_numeric(
            df["hour"], errors="coerce"
        )

        invalid_hours = (
            df["hour"].isna()
            | ~df["hour"].between(0, 23)
            | (df["hour"] % 1 != 0)
        )
        if invalid_hours.any():
            raise ValueError(
                f"{source}: invalid hourly values found"
            )

        df["hour"] = df["hour"].astype("int64")
        keys.append("hour")

    # Exclude source indexes and ingestion metadata from comparison.
    measurement_columns = [
        col for col in df.columns
        if col not in keys + TECHNICAL_COLUMNS
    ]

    # Compare original measurements, not the technical metadata.
    duplicated_mask = df.duplicated(
        subset=keys, keep=False
    )

    df["quality_flag"] = "valid"

    # Mark all rows belonging to duplicate key groups.
    df.loc[duplicated_mask, "quality_flag"] = (
        "duplicate_key_review"
    )

    # Check whether each duplicate key group has conflicting values.
    duplicate_groups = df.loc[duplicated_mask].groupby(
        keys, dropna=False, sort=False
    )

    conflicting_keys = []

    for key_values, group in duplicate_groups:
        has_conflict = any(
            group[col].nunique(dropna=False) > 1
            for col in measurement_columns
        )

        if has_conflict:
            if not isinstance(key_values, tuple):
                key_values = (key_values,)
            conflicting_keys.append(key_values)

    # Exact measurement duplicates can be safely reduced to one row.
    # Keep the first source record for reproducibility.
    dedup_columns = keys + measurement_columns
    before_dedup = len(df)

    df = df.drop_duplicates(
        subset=dedup_columns,
        keep="first",
    ).copy()

    exact_duplicates_removed = before_dedup - len(df)

    # Mark any remaining conflicting key groups.
    remaining_duplicate_mask = df.duplicated(
        subset=keys, keep=False
    )

    df.loc[
        remaining_duplicate_mask, "quality_flag"
    ] = "conflicting_duplicate_preserved"

    # Record quality indicators without altering source measurements.
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")

    missing_pct = (
        df[measurement_columns].isna().mean().mean() * 100
        if measurement_columns else 0
    )

    output_dir = SILVER_DIR / (
        "hourly" if "hour" in df.columns else "daily"
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / f"{source.stem}_silver.parquet"
    df.to_parquet(output_path, index=False)

    # Verify output.
    check = pd.read_parquet(output_path)

    report = {
        "source_file": source.name,
        "input_rows": original_rows,
        "output_rows": len(check),
        "exact_duplicates_removed": exact_duplicates_removed,
        "remaining_duplicate_key_rows": int(
            check.duplicated(subset=keys, keep=False).sum()
        ),
        "conflicting_key_groups": len(conflicting_keys),
        "average_measurement_missing_pct": round(
            missing_pct, 2
        ),
        "output_file": str(output_path),
    }

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"{source.stem}_silver_report.csv"
    pd.DataFrame([report]).to_csv(report_path, index=False)

    print(f"Input rows: {original_rows:,}")
    print(f"Output rows: {len(check):,}")
    print(f"Exact duplicates removed: {exact_duplicates_removed:,}")
    print(
        "Remaining duplicate-key rows:",
        report["remaining_duplicate_key_rows"],
    )
    print("Saved:", output_path)
    print("Quality report:", report_path)


def main():
    files = [
        BRONZE_DIR / "daily" /
        "daily_fitbit_sema_df_unprocessed.parquet",
        BRONZE_DIR / "hourly" /
        "hourly_fitbit_sema_df_unprocessed.parquet",
    ]

    for source in files:
        if not source.exists():
            raise FileNotFoundError(source)
        create_silver(source)

    print("\nSilver transformation completed.")


if __name__ == "__main__":
    main()

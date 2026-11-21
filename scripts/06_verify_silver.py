
from pathlib import Path
import pandas as pd

FILES = [
    Path("data/silver/daily/daily_fitbit_sema_df_unprocessed_silver.parquet"),
    Path("data/silver/hourly/hourly_fitbit_sema_df_unprocessed_silver.parquet"),
]

for path in FILES:
    df = pd.read_parquet(path)
    keys = ["id", "date"]

    if "hour" in df.columns:
        keys.append("hour")

    print(f"\nFILE: {path}")
    print(f"Rows: {len(df):,}")
    print("Quality flags:")
    print(df["quality_flag"].value_counts(dropna=False).to_string())

    duplicates = df[df.duplicated(keys, keep=False)]

    print(f"Rows with duplicate keys: {len(duplicates)}")

    if not duplicates.empty:
        print("\nRemaining duplicate records:")
        print(
            duplicates[
                keys + ["quality_flag"]
            ].to_string(index=False)
        )

        print("\nMeasurement differences:")
        measurement_columns = [
            c for c in duplicates.columns
            if c not in keys + [
                "Unnamed: 0",
                "_source_file",
                "_source_granularity",
                "_ingestion_timestamp",
                "quality_flag",
            ]
        ]

        for col in measurement_columns:
            if duplicates[col].nunique(dropna=False) > 1:
                print(col, ":", duplicates[col].tolist())

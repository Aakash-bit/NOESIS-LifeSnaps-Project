
from pathlib import Path
import pandas as pd

SOURCE = Path(
    "data/bronze/hourly/"
    "hourly_fitbit_sema_df_unprocessed.parquet"
)

OUTPUT_DIR = Path("docs/data_quality")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

KEYS = ["id", "date", "hour"]

TECHNICAL_COLUMNS = [
    "Unnamed: 0",
    "_source_file",
    "_source_granularity",
    "_ingestion_timestamp",
]


def main():
    df = pd.read_parquet(SOURCE)

    # Exclude technical columns from measurement comparison.
    measurement_columns = [
        col for col in df.columns
        if col not in KEYS + TECHNICAL_COLUMNS
    ]

    duplicate_mask = df.duplicated(
        subset=KEYS, keep=False
    )
    duplicates = df.loc[duplicate_mask].copy()

    if duplicates.empty:
        print("No duplicate key groups found.")
        return

    results = []

    for key_values, group in duplicates.groupby(
        KEYS, dropna=False, sort=False
    ):
        different_columns = []

        for col in measurement_columns:
            # Treat missing values as a distinct value.
            if group[col].nunique(dropna=False) > 1:
                different_columns.append(col)

        results.append({
            "id": key_values[0],
            "date": key_values[1],
            "hour": key_values[2],
            "row_count": len(group),
            "different_column_count": len(different_columns),
            "different_columns": ", ".join(different_columns),
        })

    report = pd.DataFrame(results)

    print("Duplicate key groups:", len(report))
    print("\nNumber of differing measurement columns per group:")
    print(
        report["different_column_count"]
        .value_counts()
        .sort_index()
        .to_string()
    )

    conflicting = report[
        report["different_column_count"] > 0
    ]

    print(
        "\nGroups with different original measurements:",
        len(conflicting),
    )

    if not conflicting.empty:
        print("\nConflicting groups:")
        print(conflicting.to_string(index=False))

        # Show the actual values for these groups.
        for _, item in conflicting.iterrows():
            mask = (
                (duplicates["id"] == item["id"])
                & (duplicates["date"] == item["date"])
                & (duplicates["hour"] == item["hour"])
            )

            group = duplicates.loc[mask]
            columns = KEYS + [
                c for c in item["different_columns"].split(", ")
                if c
            ]

            print("\nKey:", item["id"], item["date"], item["hour"])
            print(group[columns].to_string(index=False))

    report.to_csv(
        OUTPUT_DIR / "hourly_duplicate_measurement_analysis.csv",
        index=False,
    )

    print(
        "\nReport saved to:",
        OUTPUT_DIR / "hourly_duplicate_measurement_analysis.csv",
    )


if __name__ == "__main__":
    main()

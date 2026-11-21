
from pathlib import Path
import pandas as pd

GOLD_DIR = Path("data/gold")

FILES = [
    GOLD_DIR / "daily_analytics.parquet",
    GOLD_DIR / "hourly_analytics.parquet",
]

for path in FILES:
    print("\n" + "=" * 55)
    print(f"FILE: {path}")

    if not path.exists():
        print("ERROR: File not found")
        continue

    df = pd.read_parquet(path)

    print(f"Rows: {len(df):,}")
    print(f"Columns: {len(df.columns)}")
    print("Column names:", list(df.columns))

    if "date" in df.columns:
        dates = pd.to_datetime(df["date"], errors="coerce")
        print("Invalid dates:", dates.isna().sum())

        if dates.notna().any():
            print("Start date:", dates.min().date())
            print("End date:", dates.max().date())

    if "quality_flag" in df.columns:
        print("\nQuality flags:")
        print(df["quality_flag"].value_counts(dropna=False))

    print("\nTop 5 columns by missing values:")
    print(
        df.isna().sum()
        .sort_values(ascending=False)
        .head(5)
        .to_string()
    )

quality_file = GOLD_DIR / "data_quality_summary.csv"
print("\nQuality summary exists:", quality_file.exists())

if quality_file.exists():
    print(pd.read_csv(quality_file).to_string(index=False))

print("\nGold verification completed.")

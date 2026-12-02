
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOLD_DIR = PROJECT_ROOT / "data" / "gold"

FILES = [
    "daily_analytics.parquet",
    "hourly_analytics.parquet",
]

for filename in FILES:
    path = GOLD_DIR / filename

    print("\n" + "=" * 60)
    print(f"DATASET: {filename}")
    print("=" * 60)

    df = pd.read_parquet(path)

    print("Rows:", len(df))
    print("Columns:", len(df.columns))

    print("\nColumn names and types:")
    print(df.dtypes.to_string())

    print("\nMissing values:")
    print(df.isna().sum().to_string())

    print("\nSample records:")
    print(df.head(2).to_string(index=False))

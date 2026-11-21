
from pathlib import Path
import pandas as pd

BRONZE_DIR = Path("data/bronze")
REPORT_DIR = Path("docs/data_quality")
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def validate_file(path):
    df = pd.read_parquet(path)

    print("\n" + "=" * 65)
    print(f"FILE: {path}")
    print("=" * 65)
    print(f"Rows: {len(df):,}")
    print(f"Columns: {len(df.columns)}")

    # Check required participant and date fields.
    required = ["id", "date"]
    for col in required:
        if col not in df.columns:
            print(f"ERROR: Missing required column {col}")
        else:
            print(f"{col}: missing={df[col].isna().sum():,}")

    # Parse dates for validation only; do not overwrite Bronze.
    parsed_dates = pd.to_datetime(df["date"], errors="coerce")
    print(f"Invalid dates: {parsed_dates.isna().sum():,}")

    # Participant/date duplicates.
    keys = ["id", "date"]
    if "hour" in df.columns:
        keys.append("hour")

    duplicate_count = df.duplicated(subset=keys).sum()
    print(f"Duplicate key combinations {keys}: {duplicate_count:,}")

    # Missingness by column.
    missing = df.isna().sum().sort_values(ascending=False)
    missing_report = pd.DataFrame({
        "column": missing.index,
        "missing_count": missing.values,
        "missing_pct": (missing.values / len(df) * 100).round(2)
    })

    print("\nTop 10 columns by missingness:")
    print(missing_report.head(10).to_string(index=False))

    # Hour validation, if present.
    if "hour" in df.columns:
        hours = pd.to_numeric(df["hour"], errors="coerce")
        invalid_hours = hours.notna() & ~hours.between(0, 23)
        print(f"Invalid hour values: {invalid_hours.sum():,}")

    report_path = REPORT_DIR / f"{path.stem}_quality.csv"
    missing_report.to_csv(report_path, index=False)
    print(f"Missingness report: {report_path}")


def main():
    files = sorted(BRONZE_DIR.rglob("*.parquet"))

    if not files:
        raise FileNotFoundError("No Bronze Parquet files found.")

    for path in files:
        validate_file(path)

    print("\nValidation completed.")


if __name__ == "__main__":
    main()

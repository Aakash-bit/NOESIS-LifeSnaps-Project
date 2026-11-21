from pathlib import Path
import pandas as pd

DATA_DIR = Path("data/raw")
REPORT_DIR = Path("docs/data_profile")
REPORT_DIR.mkdir(parents=True, exist_ok=True)

for file_path in sorted(DATA_DIR.rglob("*.csv")):
    print("\n" + "=" * 80)
    print(f"FILE: {file_path}")
    print("=" * 80)

    try:
        # Read all rows for reliable profiling of these two files.
        df = pd.read_csv(file_path, low_memory=False)

        print(f"Rows: {len(df):,}")
        print(f"Columns: {len(df.columns)}")
        print(f"Memory: {df.memory_usage(deep=True).sum() / 1024**2:.2f} MB")

        print("\nColumn names:")
        for column in df.columns:
            print(f" - {column}")

        print("\nData types:")
        print(df.dtypes.to_string())

        print("\nMissing values:")
        print(
            df.isna().sum()
            .sort_values(ascending=False)
            .to_string()
        )

        print(f"\nDuplicate rows: {df.duplicated().sum():,}")
        print("\nFirst 5 rows:")
        print(df.head().to_string(index=False))

        # Save a profiling report, not the original dataset.
        report_path = REPORT_DIR / f"{file_path.stem}_profile.txt"

        with report_path.open("w", encoding="utf-8") as report:
            report.write(f"File: {file_path}\n")
            report.write(f"Rows: {len(df)}\n")
            report.write(f"Columns: {len(df.columns)}\n\n")
            report.write("COLUMN NAMES\n")
            report.write("\n".join(map(str, df.columns)))
            report.write("\n\nDATA TYPES\n")
            report.write(df.dtypes.to_string())
            report.write("\n\nMISSING VALUES\n")
            report.write(df.isna().sum().to_string())
            report.write(f"\n\nDUPLICATE ROWS: {df.duplicated().sum()}\n")

        print(f"\nReport saved: {report_path}")

    except Exception as error:
        print(f"Could not inspect {file_path}: {error}")

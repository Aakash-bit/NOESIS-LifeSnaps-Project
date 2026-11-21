
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

RAW_DIR = Path("data/raw")
BRONZE_DIR = Path("data/bronze")


def create_bronze(file_path: Path) -> None:
    print(f"\nProcessing: {file_path}")

    # Preserve the source data without cleaning or dropping columns.
    df = pd.read_csv(file_path, low_memory=False)

    df["_source_file"] = file_path.name
    df["_source_granularity"] = file_path.parent.name
    df["_ingestion_timestamp"] = datetime.now(timezone.utc).isoformat()

    relative_path = file_path.relative_to(RAW_DIR)
    output_dir = BRONZE_DIR / relative_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / f"{file_path.stem}.parquet"

    df.to_parquet(output_path, index=False, engine="pyarrow")

    # Verify the written file.
    result = pd.read_parquet(output_path)

    if len(result) != len(df):
        raise ValueError(f"Row count mismatch for {file_path}")

    if list(result.columns) != list(df.columns):
        raise ValueError(f"Column mismatch for {file_path}")

    print(f"Input rows : {len(df):,}")
    print(f"Output rows: {len(result):,}")
    print(f"Output size: {output_path.stat().st_size / 1024**2:.2f} MB")
    print(f"Verified   : {output_path}")


def main():
    files = sorted(RAW_DIR.rglob("*.csv"))

    if not files:
        raise FileNotFoundError(
            f"No CSV files found in {RAW_DIR.resolve()}"
        )

    for file_path in files:
        create_bronze(file_path)

    print("\nBronze ingestion completed successfully.")


if __name__ == "__main__":
    main()

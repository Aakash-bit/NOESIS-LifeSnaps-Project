import os
import sys
import getpass
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DAILY_FILE = PROJECT_ROOT / "data" / "gold" / "daily_analytics.parquet"
HOURLY_FILE = PROJECT_ROOT / "data" / "gold" / "hourly_analytics.parquet"

# Local Neo4j Docker connection
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")

BATCH_SIZE = 10000


# ============================================================
# 2. REQUIRED DATA COLUMNS
# ============================================================

DAILY_REQUIRED_COLUMNS = {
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
    "measurement_count",
}

HOURLY_REQUIRED_COLUMNS = {
    "id",
    "date",
    "hour",
    "steps",
    "calories",
    "distance",
    "bpm",
    "temperature",
    "quality_flag",
    "measurement_count",
}


# ============================================================
# 3. DATA CONVERSION
# ============================================================

def to_neo4j_value(value):
    """
    Convert pandas/numpy values into Neo4j-compatible values.
    Missing values become None.
    Dates become ISO strings.
    """

    if value is None:
        return None

    # Handle pandas missing values safely.
    try:
        missing = pd.isna(value)
        if isinstance(missing, bool) and missing:
            return None

        # numpy.bool_ is not always a native Python bool.
        if getattr(missing, "shape", None) == ():
            if bool(missing):
                return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()

    # Convert numpy scalar types to Python scalar types.
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, TypeError):
            pass

    # Handle missing values again after scalar conversion.
    if value is None:
        return None

    if isinstance(value, float):
        if pd.isna(value):
            return None

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    return value


def prepare_record(record):
    """Prepare one Parquet record for Neo4j."""

    prepared = {}

    for key, value in record.items():
        prepared[key] = to_neo4j_value(value)

    # Participant IDs are treated consistently as strings.
    if prepared.get("id") is not None:
        prepared["id"] = str(prepared["id"])

    # Normalize the date property.
    if prepared.get("date") is not None:
        prepared["date"] = str(prepared["date"])[:10]

    # Normalize hour values, when present.
    hour = prepared.get("hour")

    if hour is not None:
        try:
            numeric_hour = float(hour)

            if numeric_hour.is_integer():
                prepared["hour"] = int(numeric_hour)
        except (TypeError, ValueError):
            pass

    return prepared


# ============================================================
# 4. VALIDATE INPUT FILES
# ============================================================

def load_and_validate_file(file_path, required_columns, dataset_name):
    """Read a Gold Parquet file and validate its schema."""

    if not file_path.exists():
        raise FileNotFoundError(
            f"{dataset_name} file not found:\n{file_path}"
        )

    print(f"\nReading {dataset_name}: {file_path}")

    df = pd.read_parquet(file_path)

    print(f"Rows found: {len(df):,}")
    print(f"Columns found: {len(df.columns)}")

    missing_columns = required_columns - set(df.columns)

    if missing_columns:
        raise ValueError(
            f"{dataset_name} is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    # Records without a participant ID or date cannot be safely merged.
    invalid_keys = df["id"].isna() | df["date"].isna()

    if invalid_keys.any():
        print(
            f"WARNING: Skipping {int(invalid_keys.sum())} "
            f"{dataset_name} records with missing ID or date."
        )

        df = df.loc[~invalid_keys].copy()

    return df


# ============================================================
# 5. NEO4J QUERIES
# ============================================================

CREATE_PARTICIPANTS_QUERY = """
UNWIND $rows AS row

MERGE (p:Participant {id: row.id})

RETURN count(p) AS processed
"""


SYNC_DAILY_QUERY = """
UNWIND $rows AS row

MERGE (p:Participant {id: row.id})

MERGE (day:Date {date: row.date})

MERGE (d:DailyActivity {
    id: row.id,
    date: row.date
})

SET d += row

MERGE (p)-[:HAS_DAILY_ACTIVITY]->(d)

MERGE (d)-[:RECORDED_ON]->(day)

RETURN count(d) AS processed
"""


SYNC_HOURLY_QUERY = """
UNWIND $rows AS row

MERGE (p:Participant {id: row.id})

MERGE (day:Date {date: row.date})

MERGE (h:HourlyActivity {
    id: row.id,
    date: row.date,
    hour: row.hour
})

SET h += row

MERGE (p)-[:HAS_HOURLY_ACTIVITY]->(h)

MERGE (h)-[:RECORDED_ON]->(day)

RETURN count(h) AS processed
"""


# ============================================================
# 6. BATCH PROCESSING
# ============================================================

def sync_dataframe(session, df, query, dataset_name):
    """
    Synchronize records in batches.

    MERGE matches records using their identifying properties.
    SET updates the properties of matched activity nodes.
    """

    total = len(df)

    if total == 0:
        print(f"No {dataset_name} records to synchronize.")
        return 0

    processed = 0

    for start in range(0, total, BATCH_SIZE):
        end = min(start + BATCH_SIZE, total)

        batch_df = df.iloc[start:end]

        rows = [
            prepare_record(record)
            for record in batch_df.to_dict(orient="records")
        ]

        # Hour is part of the hourly activity key.
        if dataset_name == "hourly":
            rows = [
                row
                for row in rows
                if row.get("hour") is not None
            ]

        if not rows:
            continue

        result = session.run(query, rows=rows)
        result.consume()

        processed += len(rows)

        print(
            f"\r{dataset_name.capitalize()} synchronized: "
            f"{processed:,}/{total:,}",
            end="",
            flush=True,
        )

    print()

    return processed


# ============================================================
# 7. DATABASE SUMMARY
# ============================================================

def print_database_summary(session):
    """Print the current graph node and relationship counts."""

    print("\n" + "=" * 55)
    print("NOESIS NEO4J DATABASE SUMMARY")
    print("=" * 55)

    node_query = """
    MATCH (n)
    UNWIND labels(n) AS label
    RETURN label AS node_type, count(*) AS total
    ORDER BY total DESC
    """

    relationship_query = """
    MATCH ()-[r]->()
    RETURN type(r) AS relationship_type, count(r) AS total
    ORDER BY total DESC
    """

    print("\nNODE COUNTS:")

    for record in session.run(node_query):
        print(f"  {record['node_type']}: {record['total']:,}")

    print("\nRELATIONSHIP COUNTS:")

    for record in session.run(relationship_query):
        print(
            f"  {record['relationship_type']}: "
            f"{record['total']:,}"
        )

    print("=" * 55)


# ============================================================
# 8. MAIN EXECUTION
# ============================================================

def main():

    print("=" * 55)
    print("NOESIS - LIFESNAPS TO NEO4J SYNCHRONIZATION")
    print("=" * 55)

    print(f"Project directory: {PROJECT_ROOT}")
    print(f"Neo4j URI: {NEO4J_URI}")

    # Load and validate the Gold datasets.
    daily_df = load_and_validate_file(
        DAILY_FILE,
        DAILY_REQUIRED_COLUMNS,
        "Daily analytics",
    )

    hourly_df = load_and_validate_file(
        HOURLY_FILE,
        HOURLY_REQUIRED_COLUMNS,
        "Hourly analytics",
    )

    # Get credentials without storing the password in the script.
    password = os.getenv("NEO4J_PASSWORD")

    if not password:
        password = getpass.getpass("Enter Neo4j password: ")

    driver = GraphDatabase.driver(
        NEO4J_URI,
        auth=(NEO4J_USERNAME, password),
    )

    try:
        # Verify connectivity before attempting an import.
        driver.verify_connectivity()

        print("\nSuccessfully connected to Neo4j.")

        with driver.session(database="neo4j") as session:

            # Synchronize daily activity.
            sync_dataframe(
                session,
                daily_df,
                SYNC_DAILY_QUERY,
                "daily",
            )

            # Synchronize hourly activity.
            sync_dataframe(
                session,
                hourly_df,
                SYNC_HOURLY_QUERY,
                "hourly",
            )

            # Display final database counts.
            print_database_summary(session)

        print("\nSynchronization completed successfully!")

    except Exception as error:
        print("\nERROR: Synchronization failed.")
        print(f"Details: {error}")
        print(
            "\nCheck that Neo4j is running, the password is correct, "
            "and the connection URI points to your local database."
        )

        sys.exit(1)

    finally:
        driver.close()


if __name__ == "__main__":
    main()
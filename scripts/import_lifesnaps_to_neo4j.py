from pathlib import Path
import math
import pandas as pd
from neo4j import GraphDatabase

# ============================================================
# NOESIS - LifeSnaps to Neo4j Knowledge Graph
# ============================================================

# Project paths
ROOT = Path(__file__).resolve().parent.parent
GOLD_DIR = ROOT / "data" / "gold"

DAILY_FILE = GOLD_DIR / "daily_analytics.parquet"
HOURLY_FILE = GOLD_DIR / "hourly_analytics.parquet"

# Neo4j connection
URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
PASSWORD = os.getenv("NEO4J_PASSWORD")

if not PASSWORD:
    PASSWORD = getpass.getpass("Enter Neo4j password: ")

BATCH_SIZE = 1000


# ============================================================
# Data preparation
# ============================================================

def clean_value(value):
    """Convert pandas/numpy values into Neo4j-compatible values."""

    if value is None or pd.isna(value):
        return None

    if hasattr(value, "item"):
        value = value.item()

    if isinstance(value, float) and not math.isfinite(value):
        return None

    if isinstance(value, (pd.Timestamp,)):
        return value.date().isoformat()

    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()

    if isinstance(value, (str, int, float, bool)):
        return value

    return str(value)


def load_parquet(file_path):
    """Read and validate a Gold Parquet file."""

    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    df = pd.read_parquet(file_path)

    # Normalize dates to YYYY-MM-DD strings.
    if "date" not in df.columns:
        raise ValueError(
            f"Missing required 'date' column in {file_path.name}. "
            f"Available columns: {list(df.columns)}"
        )

    if "id" not in df.columns:
        raise ValueError(
            f"Missing required 'id' column in {file_path.name}. "
            f"Available columns: {list(df.columns)}"
        )

    df["id"] = df["id"].astype("string")
    df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.strftime(
        "%Y-%m-%d"
    )

    # Rows without an ID or valid date cannot be assigned a stable key.
    before = len(df)
    df = df.dropna(subset=["id", "date"])
    removed = before - len(df)

    if removed:
        print(f"Skipped {removed} rows with missing IDs or invalid dates.")

    return df


def make_records(df, data_type):
    """Build records for batch import."""

    records = []

    for row in df.to_dict(orient="records"):
        participant_id = str(row["id"])
        date_value = str(row["date"])

        # Store all measurement columns as node properties.
        excluded = {"id", "date"}

        if data_type == "hourly":
            if "hour" not in row:
                raise ValueError(
                    "Hourly dataset must contain an 'hour' column. "
                    f"Available columns: {list(df.columns)}"
                )
            excluded.add("hour")

        properties = {
            key: clean_value(value)
            for key, value in row.items()
            if key not in excluded
        }

        record = {
            "id": participant_id,
            "date": date_value,
            "properties": properties,
        }

        if data_type == "hourly":
            hour_value = clean_value(row["hour"])

            if hour_value is None:
                continue

            record["hour"] = hour_value

        records.append(record)

    return records


# ============================================================
# Create graph schema
# ============================================================

def create_constraints(session):
    session.run("""
        CREATE CONSTRAINT participant_id IF NOT EXISTS
        FOR (p:Participant)
        REQUIRE p.id IS UNIQUE
    """)

    session.run("""
        CREATE CONSTRAINT date_value IF NOT EXISTS
        FOR (d:Date)
        REQUIRE d.value IS UNIQUE
    """)

    session.run("""
        CREATE CONSTRAINT daily_activity_key IF NOT EXISTS
        FOR (a:DailyActivity)
        REQUIRE (a.participant_id, a.date) IS UNIQUE
    """)

    session.run("""
        CREATE CONSTRAINT hourly_activity_key IF NOT EXISTS
        FOR (a:HourlyActivity)
        REQUIRE (a.participant_id, a.date, a.hour) IS UNIQUE
    """)


# ============================================================
# Import daily activity
# ============================================================

def import_daily(session, records):
    query = """
    UNWIND $rows AS row

    MERGE (p:Participant {id: row.id})
    ON CREATE SET p.source = 'LifeSnaps'

    MERGE (dt:Date {value: row.date})

    MERGE (a:DailyActivity {
        participant_id: row.id,
        date: row.date
    })

    SET a += row.properties

    MERGE (p)-[:HAS_DAILY_ACTIVITY]->(a)
    MERGE (a)-[:RECORDED_ON]->(dt)
    """

    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start:start + BATCH_SIZE]
        session.run(query, rows=batch).consume()

        print(
            f"Daily import: "
            f"{min(start + BATCH_SIZE, len(records))}/{len(records)}"
        )


# ============================================================
# Import hourly activity
# ============================================================

def import_hourly(session, records):
    query = """
    UNWIND $rows AS row

    MERGE (p:Participant {id: row.id})
    ON CREATE SET p.source = 'LifeSnaps'

    MERGE (dt:Date {value: row.date})

    MERGE (a:HourlyActivity {
        participant_id: row.id,
        date: row.date,
        hour: row.hour
    })

    SET a += row.properties

    MERGE (p)-[:HAS_HOURLY_ACTIVITY]->(a)
    MERGE (a)-[:RECORDED_ON]->(dt)
    """

    for start in range(0, len(records), BATCH_SIZE):
        batch = records[start:start + BATCH_SIZE]
        session.run(query, rows=batch).consume()

        print(
            f"Hourly import: "
            f"{min(start + BATCH_SIZE, len(records))}/{len(records)}"
        )


# ============================================================
# Main
# ============================================================

def main():
    print("=" * 60)
    print("NOESIS LifeSnaps -> Neo4j Knowledge Graph")
    print("=" * 60)

    print("\nReading daily Gold data...")
    daily_df = load_parquet(DAILY_FILE)

    print(f"Daily rows: {len(daily_df):,}")
    print(f"Daily columns: {list(daily_df.columns)}")

    print("\nReading hourly Gold data...")
    hourly_df = load_parquet(HOURLY_FILE)

    print(f"Hourly rows: {len(hourly_df):,}")
    print(f"Hourly columns: {list(hourly_df.columns)}")

    daily_records = make_records(daily_df, "daily")
    hourly_records = make_records(hourly_df, "hourly")

    print("\nConnecting to Neo4j...")
    driver = GraphDatabase.driver(
        URI,
        auth=(USERNAME, PASSWORD)
    )

    try:
        driver.verify_connectivity()
        print("Neo4j connection successful!")

        with driver.session() as session:
            print("\nCreating constraints...")
            create_constraints(session)

            print("\nImporting daily activity...")
            import_daily(session, daily_records)

            print("\nImporting hourly activity...")
            import_hourly(session, hourly_records)

            print("\nVerifying graph...")

            result = session.run("""
                MATCH (n)
                RETURN labels(n) AS labels, count(*) AS total
                ORDER BY labels
            """)

            for record in result:
                print(f"{record['labels']}: {record['total']:,}")

            relationships = session.run("""
                MATCH ()-[r]->()
                RETURN type(r) AS relationship, count(*) AS total
                ORDER BY relationship
            """)

            print("\nRelationships:")
            for record in relationships:
                print(
                    f"{record['relationship']}: "
                    f"{record['total']:,}"
                )

        print("\nSUCCESS: LifeSnaps data imported into Neo4j.")

    except Exception as error:
        print(f"\nIMPORT FAILED: {error}")
        raise

    finally:
        driver.close()


if __name__ == "__main__":
    main()
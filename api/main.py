from pathlib import Path
import pandas as pd
from fastapi import FastAPI, HTTPException

app = FastAPI(
    title="NOESIS LifeSnaps API",
    description="API for LifeSnaps daily and hourly analytics",
    version="1.1.0",
)

# Assumes main.py is located in the NOESIS project root.
ROOT = Path(__file__).resolve().parent

GOLD_DIR = ROOT / "data" / "gold"
DEMO_GOLD_DIR = ROOT / "data" / "demo" / "gold"

DAILY_GOLD = GOLD_DIR / "daily_analytics.parquet"
HOURLY_GOLD = GOLD_DIR / "hourly_analytics.parquet"

DAILY_DEMO_GOLD = DEMO_GOLD_DIR / "daily_analytics_demo.parquet"
HOURLY_DEMO_GOLD = DEMO_GOLD_DIR / "hourly_analytics_demo.parquet"


def get_dataset(demo_path: Path, production_path: Path) -> pd.DataFrame:
    """Use demo Gold when available; otherwise use production Gold."""
    selected_path = (
        demo_path if demo_path.exists() else production_path
    )

    if not selected_path.exists():
        raise HTTPException(
            status_code=503,
            detail=f"Dataset file not found: {selected_path}",
        )

    try:
        return pd.read_parquet(selected_path)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not read dataset: {exc}",
        ) from exc


def get_daily() -> pd.DataFrame:
    return get_dataset(DAILY_DEMO_GOLD, DAILY_GOLD)


def get_hourly() -> pd.DataFrame:
    return get_dataset(HOURLY_DEMO_GOLD, HOURLY_GOLD)


@app.get("/")
def home():
    return {
        "project": "NOESIS LifeSnaps",
        "status": "running",
        "docs": "/docs",
        "records_api": "/api/records",
    }


@app.get("/api/records")
def records():
    """Return current daily and hourly record counts."""
    daily = get_daily()
    hourly = get_hourly()

    return {
        "project": "NOESIS LifeSnaps",
        "data_type": "historical",
        "date_start": "2021-04-08",
        "date_end": "2022-01-22",
        "daily_records": len(daily),
        "hourly_records": len(hourly),
        "daily_columns": len(daily.columns),
        "hourly_columns": len(hourly.columns),
    }


@app.get("/api/records/daily")
def daily_records(limit: int = 100):
    """Return daily records."""
    if not 1 <= limit <= 1000:
        raise HTTPException(
            status_code=400,
            detail="limit must be between 1 and 1000",
        )

    df = get_daily()
    return {
        "total_records": len(df),
        "columns": list(df.columns),
        "records": df.head(limit).astype(object).where(
            pd.notna(df.head(limit)), None
        ).to_dict(orient="records"),
    }


@app.get("/api/records/hourly")
def hourly_records(limit: int = 100):
    """Return hourly records."""
    if not 1 <= limit <= 1000:
        raise HTTPException(
            status_code=400,
            detail="limit must be between 1 and 1000",
        )

    df = get_hourly()
    sample = df.head(limit)

    return {
        "total_records": len(df),
        "columns": list(df.columns),
        "records": sample.astype(object).where(
            pd.notna(sample), None
        ).to_dict(orient="records"),
    }


@app.get("/api/health")
def health():
    return {"status": "healthy"}

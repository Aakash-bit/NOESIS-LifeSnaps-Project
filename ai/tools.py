
from pathlib import Path
from functools import lru_cache

import pandas as pd


# Resolve the project root automatically.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
GOLD_DIR = PROJECT_ROOT / "data" / "gold"

DAILY_FILE = GOLD_DIR / "daily_analytics.parquet"
HOURLY_FILE = GOLD_DIR / "hourly_analytics.parquet"


@lru_cache(maxsize=2)
def load_dataset(dataset_name):
    """Load and cache a Gold Parquet dataset."""

    files = {
        "daily": DAILY_FILE,
        "hourly": HOURLY_FILE,
    }

    if dataset_name not in files:
        raise ValueError("Dataset must be 'daily' or 'hourly'.")

    path = files[dataset_name]

    if not path.exists():
        raise FileNotFoundError(f"Dataset not found: {path}")

    return pd.read_parquet(path)


def _safe_number(value):
    """Convert numeric results to JSON-friendly values."""

    if pd.isna(value):
        return None

    return round(float(value), 2)


def _date_range(df):
    return {
        "start_date": str(df["date"].min().date()),
        "end_date": str(df["date"].max().date()),
    }


def get_dataset_summary():
    """Return actual daily and hourly dataset statistics."""

    daily = load_dataset("daily")
    hourly = load_dataset("hourly")

    return {
        "daily": {
            "records": len(daily),
            "participants": int(daily["id"].nunique()),
            "columns": list(daily.columns),
            **_date_range(daily),
        },
        "hourly": {
            "records": len(hourly),
            "participants": int(hourly["id"].nunique()),
            "columns": list(hourly.columns),
            **_date_range(hourly),
        },
    }


def get_participant_summary(participant_id):
    """Return daily and hourly statistics for one participant."""

    daily = load_dataset("daily")
    hourly = load_dataset("hourly")

    daily_user = daily[daily["id"] == participant_id]
    hourly_user = hourly[hourly["id"] == participant_id]

    if daily_user.empty and hourly_user.empty:
        return {"error": "Participant ID not found."}

    result = {
        "participant_id": participant_id,
        "daily_records": len(daily_user),
        "hourly_records": len(hourly_user),
    }

    if not daily_user.empty:
        result["daily"] = {
            "total_steps": _safe_number(
                daily_user["steps"].sum(min_count=1)
            ),
            "average_daily_steps": _safe_number(
                daily_user["steps"].mean()
            ),
            "average_calories": _safe_number(
                daily_user["calories"].mean()
            ),
            "average_resting_hr": _safe_number(
                daily_user["resting_hr"].mean()
            ),
            "average_sleep_minutes": _safe_number(
                daily_user["minutesAsleep"].mean()
            ),
            "average_sleep_efficiency": _safe_number(
                daily_user["sleep_efficiency"].mean()
            ),
            "average_stress_score": _safe_number(
                daily_user["stress_score"].mean()
            ),
        }

    if not hourly_user.empty:
        result["hourly"] = {
            "average_bpm": _safe_number(hourly_user["bpm"].mean()),
            "total_steps": _safe_number(
                hourly_user["steps"].sum(min_count=1)
            ),
            "average_calories": _safe_number(
                hourly_user["calories"].mean()
            ),
        }

    return result


def get_top_participants(metric="steps", limit=10):
    """Rank participants using daily Gold measurements."""

    allowed_metrics = [
        "steps",
        "calories",
        "distance",
        "resting_hr",
        "minutesAsleep",
        "sleep_efficiency",
    ]

    if metric not in allowed_metrics:
        return {
            "error": f"Unsupported metric. Choose from {allowed_metrics}"
        }

    daily = load_dataset("daily")

    grouped = daily.groupby("id")[metric].agg(
        total="sum",
        average="mean",
        records="count",
    )

    # Exclude participants with no actual measurements.
    grouped = grouped[grouped["records"] > 0]

    if grouped.empty:
        return {"metric": metric, "participants": []}

    # For steps, calories and distance use totals.
    # For other metrics, use averages.
    if metric in ["steps", "calories", "distance"]:
        grouped = grouped.sort_values("total", ascending=False)
        ranking_column = "total"
    else:
        grouped = grouped.sort_values("average", ascending=False)
        ranking_column = "average"

    results = []

    for participant_id, row in grouped.head(limit).iterrows():
        results.append({
            "participant_id": participant_id,
            "total": _safe_number(row["total"]),
            "average": _safe_number(row["average"]),
            "records": int(row["records"]),
            "ranking_value": _safe_number(row[ranking_column]),
        })

    return {
        "metric": metric,
        "ranking_basis": ranking_column,
        "participants": results,
    }


def get_activity_trends(participant_id=None, frequency="month"):
    """Calculate actual daily or monthly activity trends."""

    if frequency not in ["day", "month"]:
        return {"error": "Frequency must be 'day' or 'month'."}

    daily = load_dataset("daily").copy()

    if participant_id is not None:
        daily = daily[daily["id"] == participant_id]

        if daily.empty:
            return {"error": "Participant ID not found."}

    daily = daily.set_index("date")

    aggregation = {
        "steps": "mean",
        "calories": "mean",
        "distance": "mean",
        "resting_hr": "mean",
        "minutesAsleep": "mean",
    }

    if frequency == "day":
        grouped = daily.groupby(
            [daily.index.date, daily["id"]]
        ).agg(aggregation)

        grouped.index.names = ["date", "participant_id"]

    else:
        grouped = daily.groupby([
            daily.index.to_period("M"),
            daily["id"]
        ]).agg(aggregation)

        grouped.index.names = ["month", "participant_id"]

    results = []

    for index, row in grouped.iterrows():
        period, user_id = index

        results.append({
            "period": str(period),
            "participant_id": user_id,
            "average_steps": _safe_number(row["steps"]),
            "average_calories": _safe_number(row["calories"]),
            "average_distance": _safe_number(row["distance"]),
            "average_resting_hr": _safe_number(row["resting_hr"]),
            "average_sleep_minutes": _safe_number(
                row["minutesAsleep"]
            ),
        })

    return {
        "frequency": frequency,
        "participant_id": participant_id,
        "results": results[:500],
        "results_returned": min(len(results), 500),
        "total_periods": len(results),
        "truncated": len(results) > 500,
    }


def get_sleep_analysis(participant_id=None):
    """Analyse sleep measurements from the daily dataset."""

    daily = load_dataset("daily")

    if participant_id is not None:
        daily = daily[daily["id"] == participant_id]

        if daily.empty:
            return {"error": "Participant ID not found."}

    valid_sleep = daily.dropna(subset=["minutesAsleep"])

    return {
        "participant_id": participant_id,
        "records_with_sleep_data": len(valid_sleep),
        "average_sleep_minutes": _safe_number(
            valid_sleep["minutesAsleep"].mean()
        ),
        "average_sleep_hours": _safe_number(
            valid_sleep["minutesAsleep"].mean() / 60
        ),
        "average_sleep_efficiency": _safe_number(
            valid_sleep["sleep_efficiency"].mean()
        ),
        "average_minutes_awake": _safe_number(
            valid_sleep["minutesAwake"].mean()
        ),
        "note": "Statistics use available measurements only. "
                "Missing values are not treated as zero.",
    }


def get_heart_rate_analysis(participant_id=None):
    """Analyse hourly BPM measurements."""

    hourly = load_dataset("hourly")

    if participant_id is not None:
        hourly = hourly[hourly["id"] == participant_id]

        if hourly.empty:
            return {"error": "Participant ID not found."}

    valid_bpm = hourly.dropna(subset=["bpm"])

    if valid_bpm.empty:
        return {
            "participant_id": participant_id,
            "records_with_bpm": 0,
            "message": "No heart-rate measurements available.",
        }

    return {
        "participant_id": participant_id,
        "records_with_bpm": len(valid_bpm),
        "average_bpm": _safe_number(valid_bpm["bpm"].mean()),
        "minimum_bpm": _safe_number(valid_bpm["bpm"].min()),
        "maximum_bpm": _safe_number(valid_bpm["bpm"].max()),
        "note": "Descriptive dataset statistics only, not medical advice.",
    }

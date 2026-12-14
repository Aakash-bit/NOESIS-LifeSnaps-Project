from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from noesis.paths import DATASETS_DIR, GOLD_DIR

LIFESNAPS_SLUG = "lifesnaps"


@dataclass(frozen=True)
class Measure:
    column: str
    label: str
    unit: str = ""

    @property
    def title(self) -> str:
        return f"{self.label} ({self.unit})" if self.unit else self.label


@dataclass(frozen=True)
class Table:
    key: str
    label: str
    path: Path
    participant: str
    time: str
    time_kind: str
    hour: str | None = None
    measures: tuple[Measure, ...] = ()
    attributes: tuple[str, ...] = ()
    quality: str | None = "quality_flag"

    def measure(self, column: str) -> Measure:
        return next(m for m in self.measures if m.column == column)


@dataclass(frozen=True)
class Dataset:
    slug: str
    name: str
    description: str
    source: str
    tables: tuple[Table, ...]
    builtin: bool = False
    names_file: Path | None = None
    folder: Path | None = None
    meta: dict = field(default_factory=dict, compare=False, hash=False)

    def table(self, key: str) -> Table:
        return next(t for t in self.tables if t.key == key)

    @property
    def table_keys(self) -> list[str]:
        return [t.key for t in self.tables]


LIFESNAPS = Dataset(
    slug=LIFESNAPS_SLUG,
    name="LifeSnaps",
    description="Fitbit and survey data from 71 participants",
    source="LifeSnaps dataset, original daily and hourly CSV files",
    builtin=True,
    names_file=GOLD_DIR / "lifesnaps_user_mapping.csv",
    tables=(
        Table(
            key="daily", label="Daily", path=GOLD_DIR / "daily_analytics.parquet",
            participant="id", time="date", time_kind="date",
            measures=(
                Measure("steps", "Steps"),
                Measure("resting_hr", "Resting heart rate", "bpm"),
                Measure("calories", "Calories"),
                Measure("distance", "Distance"),
                Measure("minutesAsleep", "Time asleep", "min"),
                Measure("minutesAwake", "Time awake", "min"),
                Measure("sleep_efficiency", "Sleep efficiency", "%"),
                Measure("stress_score", "Stress score"),
            ),
        ),
        Table(
            key="hourly", label="Hourly", path=GOLD_DIR / "hourly_analytics.parquet",
            participant="id", time="date", time_kind="date", hour="hour",
            measures=(
                Measure("steps", "Steps"),
                Measure("bpm", "Heart rate", "bpm"),
                Measure("calories", "Calories"),
                Measure("distance", "Distance"),
                Measure("temperature", "Temperature"),
            ),
        ),
    ),
)


def _imported_dataset(folder: Path) -> Dataset | None:
    descriptor = folder / "dataset.json"
    if not descriptor.exists():
        return None
    meta = json.loads(descriptor.read_text(encoding="utf-8"))
    mapping = meta["mapping"]
    measures = tuple(
        Measure(m["column"], m["column"], m.get("unit", "")) for m in mapping if m["role"] == "Measurement"
    )
    attributes = tuple(m["column"] for m in mapping if m["role"] == "Participant attribute")
    table = Table(
        key="records", label="Records", path=folder / "gold.parquet",
        participant="participant", time="time", time_kind=meta["time_kind"],
        measures=measures, attributes=attributes,
    )
    return Dataset(
        slug=meta["slug"], name=meta["name"], description=meta.get("description", ""),
        source=meta.get("source", ""), tables=(table,), folder=folder, meta=meta,
    )


def imported_datasets() -> list[Dataset]:
    if not DATASETS_DIR.exists():
        return []
    found = (_imported_dataset(folder) for folder in sorted(DATASETS_DIR.iterdir()) if folder.is_dir())
    return [d for d in found if d is not None]


def all_datasets() -> list[Dataset]:
    return [LIFESNAPS, *imported_datasets()]


def get_dataset(slug: str) -> Dataset:
    return next((d for d in all_datasets() if d.slug == slug), LIFESNAPS)


def display_names(dataset: Dataset) -> dict[str, str]:
    if dataset.names_file is None or not dataset.names_file.exists():
        return {}
    names = pd.read_csv(dataset.names_file, dtype=str)
    return dict(zip(names["id"], names["display_name"]))


def load_table(table: Table) -> pd.DataFrame:
    frame = pd.read_parquet(table.path)
    frame[table.participant] = frame[table.participant].astype(str)
    if table.time_kind in ("date", "datetime"):
        frame[table.time] = pd.to_datetime(frame[table.time], errors="coerce")
    return frame

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import rdf_kg  # noqa: E402

GOLD_DIR = Path("data/gold")


def main() -> None:
    daily = pd.read_parquet(GOLD_DIR / "daily_analytics.parquet")
    hourly = pd.read_parquet(GOLD_DIR / "hourly_analytics.parquet")
    print(f"Gold loaded: {len(daily):,} daily rows, {len(hourly):,} hourly rows")
    graph = rdf_kg.build_full_graph(daily, hourly)
    rdf_kg.save_graph(graph, metadata=rdf_kg._cache_signature(daily, hourly))
    print(f"Knowledge graph saved: {len(graph):,} triples in {rdf_kg.DATA_NT}")


if __name__ == "__main__":
    main()

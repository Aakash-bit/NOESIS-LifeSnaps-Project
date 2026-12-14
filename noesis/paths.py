from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"
DEMO_DIR = DATA_DIR / "demo"
DATASETS_DIR = DATA_DIR / "datasets"
RUNS_DIR = DATA_DIR / "pipeline_runs"
SCRIPTS_DIR = ROOT / "scripts"
KG_DIR = ROOT / "knowledge_graph"

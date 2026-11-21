
import pandas as pd
from pathlib import Path

# NOESIS project paths
daily_path = Path(
    "data/raw/daily/daily_fitbit_sema_df_unprocessed.csv"
)
hourly_path = Path(
    "data/raw/hourly/hourly_fitbit_sema_df_unprocessed.csv"
)

output_dir = Path("data/gold")
output_dir.mkdir(parents=True, exist_ok=True)

# 71 fictional display names
names = [
    "Alex", "Sam", "Jordan", "Taylor", "Morgan",
    "Riley", "Jamie", "Casey", "Avery", "Robin",
    "Charlie", "Drew", "Cameron", "Skyler", "Quinn",
    "Harper", "Rowan", "Emerson", "Parker", "Reese",
    "Finley", "Dakota", "Sage", "Elliot", "Blake",
    "Logan", "Milan", "Noah", "Maya", "Liam",
    "Emma", "Lucas", "Olivia", "Ethan", "Sofia",
    "Aria", "Leo", "Zoe", "Adam", "Nina",
    "Daniel", "Amira", "Ryan", "Lena", "David",
    "Sara", "Theo", "Iris", "Oscar", "Leah",
    "Hugo", "Ella", "Nathan", "Aisha", "Felix",
    "Chloe", "Aaron", "Mila", "Isaac", "Layla",
    "Gabriel", "Elena", "Julian", "Freya", "Thomas",
    "Anya", "Victor", "Ines", "Marcus", "Naomi",
    "Elias"
]

# Read only participant IDs to identify all users
daily_ids = pd.read_csv(
    daily_path, usecols=["id"]
)["id"].dropna().astype(str)

hourly_ids = pd.read_csv(
    hourly_path, usecols=["id"]
)["id"].dropna().astype(str)

# Combine and sort IDs for stable name assignments
all_ids = sorted(set(daily_ids) | set(hourly_ids))

if len(all_ids) != len(names):
    raise ValueError(
        f"Expected 71 participants, found {len(all_ids)}. "
        "Check the dataset before assigning names."
    )

# Create permanent ID-to-display-name mapping
mapping = pd.DataFrame({
    "id": all_ids,
    "display_name": names
})

mapping_path = output_dir / "lifesnaps_user_mapping.csv"
mapping.to_csv(mapping_path, index=False)

# Add display names to daily and hourly copies
for source_path, output_name in [
    (daily_path, "daily_with_user_names.csv"),
    (hourly_path, "hourly_with_user_names.csv")
]:
    df = pd.read_csv(source_path)

    # Remove a previous display_name column if present
    df = df.drop(columns=["display_name"], errors="ignore")

    df["id"] = df["id"].astype("string")
    df = df.merge(mapping, on="id", how="left", validate="many_to_one")

    if df["display_name"].isna().any():
        raise ValueError(f"Some IDs were not mapped in {output_name}")

    df.to_csv(output_dir / output_name, index=False)
    print(f"Saved: {output_dir / output_name}")
    print(f"Rows: {len(df):,}")

print("\nParticipant mapping:")
print(mapping.to_string(index=False))
print(f"\nTotal participants: {len(mapping)}")
print(f"Mapping saved: {mapping_path}")
print("\nOriginal raw files were not modified.")

import pandas as pd

daily_path = (
    "data/raw/daily/"
    "daily_fitbit_sema_df_unprocessed.csv"
)
hourly_path = (
    "data/raw/hourly/"
    "hourly_fitbit_sema_df_unprocessed.csv"
)

daily = pd.read_csv(daily_path, usecols=["id"])
hourly = pd.read_csv(hourly_path, usecols=["id"])

daily_ids = set(daily["id"].dropna().astype(str).unique())
hourly_ids = set(hourly["id"].dropna().astype(str).unique())

all_ids = sorted(daily_ids | hourly_ids)

print("Daily users:", len(daily_ids))
print("Hourly users:", len(hourly_ids))
print("Total unique users:", len(all_ids))

for number, participant_id in enumerate(all_ids, start=1):
    print(f"Participant {number}: {participant_id}")

users = pd.DataFrame({
    "Participant_Number": range(1, len(all_ids) + 1),
    "Participant_ID": all_ids
})

users.to_csv(
    "data/gold/lifesnaps_participants.csv",
    index=False
)

print("\nSaved participant list to data/gold/lifesnaps_participants.csv")

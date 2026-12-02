
from pprint import pprint

from ai.tools import (
    get_dataset_summary,
    get_participant_summary,
    get_top_participants,
    get_activity_trends,
    get_sleep_analysis,
    get_heart_rate_analysis,
    load_dataset,
)


def main():
    print("=" * 60)
    print("NOESIS AI - DATA ANALYTICS TOOLS TEST")
    print("=" * 60)

    print("\n1. DATASET SUMMARY")
    pprint(get_dataset_summary())

    daily = load_dataset("daily")
    participant_id = daily["id"].iloc[0]

    print("\nUsing participant ID:", participant_id)

    print("\n2. PARTICIPANT SUMMARY")
    pprint(get_participant_summary(participant_id))

    print("\n3. TOP 5 PARTICIPANTS BY STEPS")
    pprint(get_top_participants("steps", 5))

    print("\n4. MONTHLY ACTIVITY TRENDS")
    pprint(
        get_activity_trends(
            participant_id=participant_id,
            frequency="month"
        )
    )

    print("\n5. SLEEP ANALYSIS")
    pprint(get_sleep_analysis(participant_id))

    print("\n6. HEART RATE ANALYSIS")
    pprint(get_heart_rate_analysis(participant_id))

    print("\n" + "=" * 60)
    print("DATA ANALYTICS TEST COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    main()

from __future__ import annotations

import json

from ai.config import AIConfig

TOOLS = {
    "dataset_summary": ("Dataset summary", "daily_analytics and hourly_analytics"),
    "participant_summary": ("Participant summary", "daily_analytics"),
    "top_participants": ("Participant ranking", "daily_analytics"),
    "activity_trends": ("Activity trend", "daily_analytics"),
    "sleep_analysis": ("Sleep analysis", "daily_analytics, sleep columns"),
    "heart_rate_analysis": ("Heart-rate analysis", "hourly_analytics, column bpm"),
}

SUGGESTIONS = [
    "What is the average heart rate across all participants?",
    "Who are the most active participants?",
    "How did activity change month by month?",
    "How well do participants sleep on average?",
]


def model_name() -> str:
    return AIConfig.OLLAMA_MODEL


def compute(question: str) -> tuple[str, dict]:
    from ai.data_assistant import NOESISDataAssistant

    analyst = NOESISDataAssistant.__new__(NOESISDataAssistant)
    return analyst.select_analytics_tool(question)


def _compact(figures: dict) -> dict:
    """Shrink long result lists before sending them to the small local model.

    The table shown in the app is unchanged; only the text given to the model is
    shortened so it fits in the model's context window.
    """
    rows = figures.get("results") if isinstance(figures, dict) else None
    if not isinstance(rows, list) or len(rows) <= 30:
        return figures
    others = {key: value for key, value in figures.items() if key != "results"}
    if isinstance(rows[0], dict) and "period" in rows[0]:
        import pandas as pd

        frame = pd.DataFrame(rows).drop(columns=["participant_id"], errors="ignore")
        per_period = frame.groupby("period").mean(numeric_only=True).round(2)
        per_period = per_period.dropna(how="all").astype(object).where(per_period.notna(), None)
        return {**others,
                "note": "Mean across participants for each period, computed from the per-participant rows.",
                "results": per_period.reset_index().to_dict("records")}
    return {**others, "note": f"Only the first 30 of {len(rows)} rows are shown to the model.",
            "results": rows[:30]}


def explain(question: str, tool: str, figures: dict) -> str:
    from ai.data_assistant import DATA_ASSISTANT_PROMPT
    from ai.llm_client import NOESISLLMClient

    context = {"analytics_operation": tool, "source": "NOESIS Gold Parquet datasets",
               "results": _compact(figures)}
    messages = [
        {"role": "system", "content": DATA_ASSISTANT_PROMPT},
        {"role": "user", "content": (f"Question: {question}\n\nVerified Python analytics results:\n"
                                     + json.dumps(context, default=str)
                                     + "\n\nExplain these results accurately.")},
    ]
    return NOESISLLMClient().generate_response(messages)
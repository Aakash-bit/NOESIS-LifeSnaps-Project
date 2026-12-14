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


def explain(question: str, tool: str, figures: dict) -> str:
    from ai.data_assistant import DATA_ASSISTANT_PROMPT
    from ai.llm_client import NOESISLLMClient

    context = {"analytics_operation": tool, "source": "NOESIS Gold Parquet datasets", "results": figures}
    messages = [
        {"role": "system", "content": DATA_ASSISTANT_PROMPT},
        {"role": "user", "content": (f"Question: {question}\n\nVerified Python analytics results:\n"
                                     + json.dumps(context, indent=2, default=str)
                                     + "\n\nExplain these results accurately.")},
    ]
    return NOESISLLMClient().generate_response(messages)

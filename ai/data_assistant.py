
import json
import re

from ai.assistant import NOESISAIAssistant
from ai.tools import (
    get_dataset_summary,
    get_participant_summary,
    get_top_participants,
    get_activity_trends,
    get_sleep_analysis,
    get_heart_rate_analysis,
)


DATA_ASSISTANT_PROMPT = """
You are NOESIS Data Intelligence Assistant.

You answer questions about the NOESIS LifeSnaps wearable-data project.

You will receive:
1. The user's question.
2. Results calculated directly from the Gold Parquet datasets.

STRICT RULES:
- Use only the supplied analytics results for numerical claims.
- Never invent participant IDs, statistics, dates or rankings.
- Do not calculate new statistics yourself.
- If information is unavailable, say so.
- Explain missing data clearly.
- Do not interpret wearable measurements as medical diagnoses.
- Distinguish averages from totals.
- Be clear, concise and professional.
- Do not claim that you queried Neo4j or RDF unless that operation
  was actually performed.
"""


class NOESISDataAssistant:

    def __init__(self):
        self.assistant = NOESISAIAssistant()

    @staticmethod
    def extract_participant_id(question):
        """Find a 24-character LifeSnaps participant ID."""

        match = re.search(
            r"\b[a-fA-F0-9]{24}\b",
            question
        )

        return match.group(0) if match else None

    def select_analytics_tool(self, question):
        """Select a Python analytics function based on the question."""

        q = question.lower()
        participant_id = self.extract_participant_id(question)

        if any(word in q for word in [
            "top participant",
            "highest steps",
            "most steps",
            "rank",
            "ranking",
            "most active",
            "highest calories",
        ]):
            metric = "steps"

            if "calorie" in q:
                metric = "calories"
            elif "distance" in q:
                metric = "distance"

            return "top_participants", get_top_participants(
                metric=metric,
                limit=10
            )

        if any(word in q for word in [
            "heart rate",
            "heart-rate",
            "bpm",
            "pulse",
        ]):
            return "heart_rate_analysis", get_heart_rate_analysis(
                participant_id
            )

        if any(word in q for word in [
            "sleep",
            "sleeping",
            "asleep",
            "sleep efficiency",
        ]):
            return "sleep_analysis", get_sleep_analysis(
                participant_id
            )

        if any(word in q for word in [
            "trend",
            "monthly",
            "month by month",
            "daily trend",
        ]):
            frequency = "month"

            if "daily trend" in q or "day by day" in q:
                frequency = "day"

            return "activity_trends", get_activity_trends(
                participant_id=participant_id,
                frequency=frequency
            )

        if participant_id and any(word in q for word in [
            "participant",
            "summary",
            "profile",
            "average",
            "steps",
            "calories",
            "activity",
        ]):
            return "participant_summary", get_participant_summary(
                participant_id
            )

        return "dataset_summary", get_dataset_summary()

    def ask(self, question):
        """Retrieve actual analytics and ask Qwen to explain them."""

        if not question or not question.strip():
            return "Please enter a question."

        tool_name, tool_result = self.select_analytics_tool(question)

        context = {
            "analytics_operation": tool_name,
            "source": "NOESIS Gold Parquet datasets",
            "results": tool_result,
        }

        messages = [
            {
                "role": "system",
                "content": DATA_ASSISTANT_PROMPT,
            },
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\n"
                    "Verified Python analytics results:\n"
                    + json.dumps(context, indent=2, default=str)
                    + "\n\nExplain these results accurately."
                ),
            },
        ]

        response = self.assistant.llm.generate_response(messages)

        return {
            "tool_used": tool_name,
            "data": tool_result,
            "answer": response,
        }

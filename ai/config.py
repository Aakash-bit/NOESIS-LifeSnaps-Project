
import os
from dotenv import load_dotenv

load_dotenv()


class AIConfig:
    """Configuration for the local NOESIS AI engine."""

    APP_NAME = "NOESIS AI"
    APP_VERSION = "1.0.0"

    OLLAMA_HOST = os.getenv(
        "OLLAMA_HOST",
        "http://localhost:11434"
    )

    OLLAMA_MODEL = os.getenv(
        "OLLAMA_MODEL",
        "qwen3.5:4b"
    )

    TEMPERATURE = float(
        os.getenv("OLLAMA_TEMPERATURE", "0.2")
    )

    MAX_OUTPUT_TOKENS = int(
        os.getenv("OLLAMA_MAX_TOKENS", "1500")
    )

    @classmethod
    def validate(cls):
        if not cls.OLLAMA_HOST:
            raise ValueError("Ollama host is missing.")

        if not cls.OLLAMA_MODEL:
            raise ValueError("Ollama model is missing.")

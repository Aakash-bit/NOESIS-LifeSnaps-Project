
from ollama import Client
from ai.config import AIConfig


class NOESISLLMClient:

    def __init__(self):
        AIConfig.validate()
        self.client = Client(host=AIConfig.OLLAMA_HOST)
        self.model = AIConfig.OLLAMA_MODEL

    def generate_response(self, messages):

        try:
            response = self.client.chat(
                model=self.model,
                messages=messages,
                stream=False,
                think=False,
                options={
                    "temperature": AIConfig.TEMPERATURE,
                    "num_predict": 1500,
                    "num_ctx": 8192
                }
            )

            content = response.message.content

            if not content or not content.strip():
                thinking = getattr(response.message, "thinking", None)

                if thinking:
                    raise RuntimeError(
                        "The model generated reasoning but no final answer. "
                        "Check the model's thinking configuration."
                    )

                raise RuntimeError("Ollama returned an empty response.")

            return content.strip()

        except Exception as exc:
            raise RuntimeError(
                f"NOESIS AI generation failed: {exc}"
            ) from exc

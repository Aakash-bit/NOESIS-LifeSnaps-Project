
from ollama import Client

OLLAMA_HOST = "http://localhost:11434"
MODEL = "qwen3.5:4b"


def main():
    print("Connecting to Ollama...")

    client = Client(host=OLLAMA_HOST)

    print("Testing Qwen with thinking disabled...")

    response = client.chat(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": (
                    "Explain the NOESIS LifeSnaps project "
                    "in exactly three simple sentences."
                )
            }
        ],
        think=False,
        stream=False,
        options={
            "temperature": 0.2,
            "num_predict": 1024
        }
    )

    content = response.message.content

    print("\nMODEL:", response.model)
    print("FINISH REASON:", response.done_reason)
    print("\nNOESIS AI RESPONSE:")
    print(repr(content))

    if not content or not content.strip():
        print("\nWARNING: The model returned an empty answer.")
        print("Thinking:", repr(
            getattr(response.message, "thinking", None)
        ))
    else:
        print("\nSUCCESS: NOESIS AI is generating responses!")


if __name__ == "__main__":
    main()

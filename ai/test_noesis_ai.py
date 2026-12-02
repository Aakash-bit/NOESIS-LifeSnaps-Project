
from ai.assistant import NOESISAIAssistant


def main():

    print("=" * 55)
    print("          NOESIS AI - OLLAMA LOCAL TEST")
    print("=" * 55)

    assistant = NOESISAIAssistant()

    question = (
        "Explain the NOESIS Bronze, Silver and Gold "
        "data engineering architecture. "
        "Explain the purpose of each layer."
    )

    print("\nQuestion:")
    print(question)

    print("\nGenerating response using local Ollama model...\n")

    answer = assistant.ask(question)

    print("=" * 55)
    print("NOESIS AI RESPONSE")
    print("=" * 55)

    print(answer)

    print("\n" + "=" * 55)
    print("LOCAL AI TEST COMPLETED")
    print("=" * 55)


if __name__ == "__main__":
    main()

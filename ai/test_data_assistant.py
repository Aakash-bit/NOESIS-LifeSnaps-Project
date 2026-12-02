
from ai.data_assistant import NOESISDataAssistant


def main():

    print("=" * 60)
    print("NOESIS AI - DATA-AWARE ASSISTANT TEST")
    print("=" * 60)

    assistant = NOESISDataAssistant()

    questions = [
        "How many participants and records are in NOESIS?",
        "Which participant recorded the most steps?",
        "Explain the overall sleep statistics.",
        "What is the average heart rate in the dataset?",
    ]

    for question in questions:

        print("\n" + "=" * 60)
        print("QUESTION:", question)

        result = assistant.ask(question)

        print("\nANALYTICS TOOL:", result["tool_used"])

        print("\nVERIFIED PYTHON RESULTS:")
        print(result["data"])

        print("\nNOESIS AI ANSWER:")
        print(result["answer"])

    print("\n" + "=" * 60)
    print("DATA-AWARE ASSISTANT TEST COMPLETED")
    print("=" * 60)


if __name__ == "__main__":
    main()

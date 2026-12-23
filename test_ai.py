import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from ai.question_generator import generate_upsc_question


def main():
    result = generate_upsc_question(
        subject="GS2",
        topic="Federalism",
        marks=15,
        difficulty="Medium"
    )

    print("\nGENERATED QUESTION:\n")
    print(result["question"])

    print("\nDIRECTIVE:")
    print(result["directive"])

    print("\nWORD LIMIT:")
    print(result["word_limit"])

    print("\nDEMANDS:")
    for demand in result["demands"]:
        print("-", demand)

    print("\nDIMENSIONS:")
    for dimension in result["dimensions"]:
        print("-", dimension)

    print("\nDIFFICULTY:")
    print(result["difficulty"])

    print("\nMARKS:")
    print(result["marks"])


if __name__ == "__main__":
    main()
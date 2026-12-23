from ai.evaluator import evaluate_upsc_answer


question = """
Discuss the role of cooperative federalism
in India's development.
"""


answer = """
Cooperative federalism is an important feature
of India's federal system. It requires the Union
and State governments to work together for
national development.

Institutions such as the GST Council provide
a platform for cooperation between the Union
and States. Similarly, centrally sponsored
schemes require coordination between different
levels of government.

However, differences over fiscal resources,
political disagreements and concerns regarding
centralisation can affect cooperative federalism.

Therefore, stronger institutional cooperation,
greater fiscal autonomy and continuous dialogue
are necessary for effective federal governance.
"""


def main():
    result = evaluate_upsc_answer(
        question=question,
        answer=answer,
        marks=15,
        word_limit=250,
        demands=[
            "Explain cooperative federalism",
            "Discuss its role in development",
            "Explain major challenges",
            "Provide relevant examples"
        ],
        dimensions=[
            "Constitutional",
            "Political",
            "Economic",
            "Administrative"
        ]
    )

    print("\nSCORE:")
    print(result["score"], "/", result["max_score"])

    print("\nBREAKDOWN:")
    print(result["breakdown"])

    print("\nSTRENGTHS:")
    for item in result["strengths"]:
        print("-", item)

    print("\nMISSING POINTS:")
    for item in result["missing_points"]:
        print("-", item)

    print("\nIMPROVEMENTS:")
    for item in result["improvements"]:
        print("-", item)

    print("\nOVERALL FEEDBACK:")
    print(result["overall_feedback"])

    print("\nMODEL ANSWER:")
    print(result["model_answer"])


if __name__ == "__main__":
    main()
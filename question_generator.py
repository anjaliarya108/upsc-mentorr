import os
import json

from dotenv import load_dotenv

try:
    from groq import Groq
except ImportError as exc:
    Groq = None
    GROQ_IMPORT_ERROR = (
        "The 'groq' package is not installed in the active Python environment."
    )
else:
    GROQ_IMPORT_ERROR = None


load_dotenv()

client = None


def _get_client():
    global client

    if GROQ_IMPORT_ERROR:
        raise RuntimeError(GROQ_IMPORT_ERROR)

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Add it to backend/.env or the environment."
        )

    if client is None:
        client = Groq(api_key=api_key)

    return client


def generate_upsc_question(
    subject,
    topic,
    marks,
    difficulty
):

    prompt = f"""
You are an expert UPSC Civil Services Examination
Mains question setter and evaluator.

Generate ONE high-quality UPSC Mains question.

Subject: {subject}
Topic: {topic}
Marks: {marks}
Difficulty: {difficulty}

The question must:

1. Follow the style of UPSC Civil Services Mains.
2. Test conceptual understanding.
3. Require analytical thinking.
4. Avoid simple factual recall.
5. Use an appropriate UPSC directive.
6. Match the specified marks and difficulty.
7. Be relevant to the specified topic.
8. Be answerable within the expected UPSC Mains word limit.
9. Not contain its answer.

After generating the question, identify what the candidate
is expected to address.

Return ONLY valid JSON.

Use exactly this structure:

{{
    "question": "The complete UPSC question",
    "directive": "Discuss",
    "word_limit": 250,
    "demands": [
        "First thing the candidate must address",
        "Second thing the candidate must address",
        "Third thing the candidate must address"
    ],
    "dimensions": [
        "Constitutional",
        "Political",
        "Economic",
        "Social"
    ],
    "difficulty": "{difficulty}",
    "marks": {marks}
}}
"""

    response = _get_client().chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an expert UPSC Civil Services "
                    "Mains question setter and evaluator."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.4,
        max_completion_tokens=800
    )

    text = response.choices[0].message.content.strip()

    # Remove markdown code fences if the model adds them
    if text.startswith("```"):
        text = text.replace("```json", "")
        text = text.replace("```", "")
        text = text.strip()

    return json.loads(text)
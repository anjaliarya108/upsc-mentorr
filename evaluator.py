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


def evaluate_upsc_answer(
    question,
    answer,
    marks,
    word_limit,
    demands,
    dimensions
):

    prompt = f"""
You are an expert UPSC Civil Services Examination
Mains evaluator.

Evaluate the candidate's answer strictly at the level
expected in the UPSC Civil Services Mains examination.

QUESTION:
{question}

MAXIMUM MARKS:
{marks}

EXPECTED WORD LIMIT:
{word_limit}

QUESTION DEMANDS:
{json.dumps(demands, indent=2)}

RELEVANT DIMENSIONS:
{json.dumps(dimensions, indent=2)}

CANDIDATE'S ANSWER:
{answer}

Evaluate the answer on:

1. Content and factual understanding
2. Analytical depth
3. Coverage of the question's demands
4. Structure and presentation
5. Use of examples, facts and relevant references
6. Introduction and conclusion
7. Balance and multiple dimensions
8. Language and clarity

IMPORTANT:

- Evaluate strictly.
- Do not give unnecessarily high marks.
- UPSC Mains answers should be analytical rather than
  merely descriptive.
- Check whether every demand of the question has been
  addressed.
- Identify important missing points.
- Consider relevance and factual accuracy.
- Do not reward irrelevant information.
- Consider the word limit.
- Do not compare the candidate with other candidates.
- Give practical feedback that can help the candidate
  improve.

Return ONLY valid JSON.

Use exactly this structure:

{{
    "score": 0,
    "max_score": {marks},

    "breakdown": {{
        "content": 0,
        "analysis": 0,
        "structure": 0,
        "examples": 0,
        "language": 0
    }},

    "strengths": [
        "strength 1",
        "strength 2",
        "strength 3"
    ],

    "missing_points": [
        "important missing point 1",
        "important missing point 2"
    ],

    "improvements": [
        "specific improvement 1",
        "specific improvement 2",
        "specific improvement 3"
    ],

    "overall_feedback": "Detailed UPSC-oriented feedback",

    "model_answer": "A concise high-quality model answer"
}}

The score must be between 0 and {marks}.
"""

    response = _get_client().chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a strict UPSC Civil Services "
                    "Mains answer evaluator."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=0.2,
        max_completion_tokens=2000
    )

    text = response.choices[0].message.content.strip()

    if text.startswith("```"):
        text = text.replace("```json", "")
        text = text.replace("```", "")
        text = text.strip()

    return json.loads(text)
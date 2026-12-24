
import sys
from pathlib import Path

import streamlit as st

# --------------------------------------------------
# 1. Project paths and configuration
# --------------------------------------------------

PROJECT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_DIR / "backend"
APP_DIR = Path(__file__).resolve().parent

for directory in (BACKEND_DIR, APP_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from ui_theme import apply_app_theme

# Load environment variables from backend/.env, if available.
try:
    from dotenv import load_dotenv
    load_dotenv(BACKEND_DIR / ".env")
except ImportError:
    pass

# Import your existing AI evaluator.
try:
    from ai.evaluator import evaluate_upsc_answer
    EVALUATOR_IMPORT_ERROR = None
except Exception as exc:
    evaluate_upsc_answer = None
    EVALUATOR_IMPORT_ERROR = str(exc)

try:
    from ai.question_generator import generate_upsc_question
    QUESTION_GENERATOR_IMPORT_ERROR = None
except Exception as exc:
    generate_upsc_question = None
    QUESTION_GENERATOR_IMPORT_ERROR = str(exc)


# --------------------------------------------------
# 2. Page configuration
# --------------------------------------------------

st.set_page_config(
    page_title="Question generator",
    page_icon="📚",
    layout="wide",
)
apply_app_theme()

st.title("📚 Question generator")
st.write(
    "Your personal UPSC Mains practice mentor. "
    "Generate a question, write your answer, and receive AI feedback."
)

st.divider()


# --------------------------------------------------
# 3. Initialize session state
# --------------------------------------------------

defaults = {
    "current_question": None,
    "answer_text": "",
    "evaluation": None,
    "question_number": 0,
}

for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


# --------------------------------------------------
# --------------------------------------------------
# 4. Generate a question
# --------------------------------------------------

st.header("1. Generate your UPSC question")

col1, col2 = st.columns(2)

with col1:
    subject = st.selectbox(
        "Choose subject",
        ["GS-I", "GS-II", "GS-III", "GS-IV", "Essay"],
    )

    topic = st.text_input(
        "Enter topic",
        placeholder="Enter topic",
    )

with col2:
    difficulty = "Mixed"

    marks = st.number_input(
        "Maximum marks",
        min_value=1,
        value=15,
        step=1,
    )
    word_limit = st.number_input(
        "Word limit",
        min_value=1,
        value=250,
        step=1,
    )

if st.button("✨ Generate Question", type="primary"):
    if not topic.strip():
        st.warning("Please enter a topic.")

    elif generate_upsc_question is None:
        st.error("Could not import the question generator.")
        st.code(QUESTION_GENERATOR_IMPORT_ERROR or "Unknown import error")

    else:
        try:
            with st.spinner("Generating your UPSC question..."):
                data = generate_upsc_question(
                    subject=subject,
                    topic=topic.strip(),
                    marks=marks,
                    difficulty=difficulty,
                )

            if not isinstance(data, dict):
                st.error("The question generator did not return an object.")
            else:
                question_text = (
                    data.get("question_text")
                    or data.get("question")
                )

                if not question_text:
                    st.error("The question generator did not return question text.")
                    st.json(data)

                else:
                    # The question ID is deliberately not required.
                    st.session_state.current_question = {
                        **data,
                        "question_text": question_text,
                        "subject": subject,
                        "topic": topic.strip(),
                        "difficulty": difficulty,
                        "marks": marks,
                        "word_limit": word_limit,
                    }

                    st.session_state.answer_text = ""
                    st.session_state.evaluation = None
                    st.session_state.question_number += 1

                    st.success("Your question is ready!")

        except Exception as exc:
            st.error(f"Question generation failed: {exc}")


# --------------------------------------------------
# 5. Display the generated question
# --------------------------------------------------

question = st.session_state.current_question

if question:
    st.divider()
    st.header("2. Your question")

    col1, col2, col3 = st.columns(3)

    col1.metric("Subject", question["subject"])
    col2.metric("Maximum marks", question["marks"])
    col3.metric("Word limit", question["word_limit"])

    st.caption(
        f"Topic: {question['topic']} | "
        f"Difficulty: {question['difficulty']}"
    )

    st.markdown("### UPSC Mains Question")

    st.info(question["question_text"])

    if question.get("directive"):
        st.caption(f"Directive: {question['directive']}")

    if question.get("demands"):
        st.markdown("**What your answer should address:**")
        for demand in question["demands"]:
            st.markdown(f"- {demand}")

    # --------------------------------------------------
    # 6. Answer writing area
    # --------------------------------------------------

    st.divider()
    st.header("3. Write your answer")

    word_limit = question["word_limit"]

    answer_text = st.text_area(
        "Your answer",
        key="answer_text",
        height=300,
        placeholder=(
            "Write your introduction here...\n\n"
            "Develop your main arguments with examples...\n\n"
            "Conclude with a balanced way forward..."
        ),
        disabled=st.session_state.evaluation is not None,
    )

    word_count = len(answer_text.split())

    left, right = st.columns(2)

    left.caption(f"Words written: {word_count}")
    right.caption(f"Suggested limit: {word_limit} words")

    if word_count > word_limit:
        st.warning(
            f"Your answer exceeds the suggested limit by "
            f"{word_count - word_limit} words."
        )

    # --------------------------------------------------
    # 7. Evaluate directly, without database IDs
    # --------------------------------------------------

    if st.session_state.evaluation is None:
        if st.button(
            "📝 Submit Answer & Evaluate",
            type="primary",
            use_container_width=True,
        ):
            if not answer_text.strip():
                st.warning("Write your answer before submitting.")

            elif evaluate_upsc_answer is None:
                st.error(
                    "Could not import your AI evaluator. "
                    "Check the import error below."
                )
                st.code(EVALUATOR_IMPORT_ERROR or "Unknown import error")

            else:
                try:
                    with st.spinner(
                        "Your AI mentor is evaluating your answer..."
                    ):
                        result = evaluate_upsc_answer(
                            question=question["question_text"],
                            answer=answer_text.strip(),
                            marks=question["marks"],
                            word_limit=question["word_limit"],
                            demands=question.get("demands", []),
                            dimensions=question.get("dimensions", []),
                        )

                    if not isinstance(result, dict):
                        st.error(
                            "The evaluator did not return a dictionary."
                        )
                    else:
                        st.session_state.evaluation = result
                        st.rerun()

                except Exception as exc:
                    st.error(f"Evaluation failed: {exc}")


# --------------------------------------------------
# 8. Display evaluation results
# --------------------------------------------------

evaluation = st.session_state.evaluation

if evaluation:
    st.divider()
    st.header("4. Your UPSC evaluation")

    score = evaluation.get("score", 0)
    max_score = evaluation.get(
        "max_score",
        question.get("marks", 15) if question else 15,
    )

    score_col, feedback_col = st.columns([1, 2])

    with score_col:
        st.metric(
            "Marks obtained",
            f"{score}/{max_score}",
        )

        try:
            percentage = float(score) / float(max_score) * 100
            st.progress(
                max(0.0, min(1.0, percentage / 100))
            )
            st.caption(f"Score: {percentage:.1f}%")
        except (ValueError, TypeError, ZeroDivisionError):
            pass

    with feedback_col:
        st.subheader("Overall feedback")
        st.write(
            evaluation.get(
                "overall_feedback",
                "No overall feedback returned.",
            )
        )

    st.divider()

    def display_feedback(title, value):
        st.subheader(title)

        if value is None or value == "":
            st.write("No information returned.")
        elif isinstance(value, (dict, list)):
            st.json(value)
        else:
            st.write(value)

    display_feedback(
        "📊 Marks breakdown",
        evaluation.get("breakdown"),
    )

    display_feedback(
        "✅ Strengths",
        evaluation.get("strengths"),
    )

    display_feedback(
        "📌 Missing points",
        evaluation.get("missing_points"),
    )

    display_feedback(
        "🛠️ Areas for improvement",
        evaluation.get("improvements"),
    )

    with st.expander("📖 View model answer", expanded=False):
        st.write(
            evaluation.get(
                "model_answer",
                "No model answer returned.",
            )
        )

    if st.button(
        "🔄 Generate Another Question",
        type="primary",
    ):
        st.session_state.current_question = None
        st.session_state.answer_text = ""
        st.session_state.evaluation = None
        st.rerun()

st.divider()
st.caption(
    "Question generator | AI-generated evaluations are guidance, "
    "not official UPSC marks."
)

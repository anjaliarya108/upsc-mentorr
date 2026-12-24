import html
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_DIR / "backend"
APP_DIR = PROJECT_DIR / "streamlit_app"
for directory in (BACKEND_DIR, APP_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from ai.quiz_generator import (
    QUIZ_SUBJECTS,
    TOPIC_CATEGORIES,
    enrich_mcq_questions,
    generate_ai_quiz_questions,
)
from pdf_utils import extract_pdf_text, parse_mcq_candidates
from practice_store import (
    add_quiz_questions_bulk,
    get_quiz_questions_by_ids,
    list_mistakes,
    list_quiz_questions,
    memory_heatmap_data,
    save_quiz_run,
    select_quiz_questions,
)
from ui_theme import apply_app_theme


SUBJECTS = ["All subjects", *QUIZ_SUBJECTS]
QUESTION_TYPES = ["MCQ", "Statement-based", "Match the following"]
MAX_TOPIC_UPLOAD_BYTES = 400 * 1024 * 1024
QUESTION_IMPORT_BATCH_SIZE = 10


def _import_uploaded_pdf_questions(pdf_files, progress_bar):
    imported_count = 0
    duplicate_count = 0
    errors = []
    for pdf_index, pdf in enumerate(pdf_files):
        try:
            def update_ocr_progress(completed_pages, total_pages):
                progress = (
                    pdf_index + 0.25 * completed_pages / total_pages
                ) / len(pdf_files)
                progress_bar.progress(
                    progress,
                    text=(
                        f"OCR {pdf.name}: page {completed_pages} "
                        f"of {total_pages}"
                    ),
                )

            pdf_text = extract_pdf_text(
                pdf.getvalue(),
                ocr_if_needed=True,
                progress_callback=update_ocr_progress,
            )
            candidates = parse_mcq_candidates(pdf_text)
        except Exception as exc:
            errors.append(f"{pdf.name}: {exc}")
            progress_bar.progress((pdf_index + 1) / len(pdf_files))
            continue

        if not candidates:
            errors.append(
                f"{pdf.name}: no four-option MCQs could be recognized from its "
                "text or OCR."
            )
            progress_bar.progress((pdf_index + 1) / len(pdf_files))
            continue

        for start in range(0, len(candidates), QUESTION_IMPORT_BATCH_SIZE):
            batch = candidates[start : start + QUESTION_IMPORT_BATCH_SIZE]
            try:
                enriched = enrich_mcq_questions(batch)
            except Exception as exc:
                errors.append(
                    f"{pdf.name}, questions {start + 1}-{start + len(batch)}: {exc}"
                )
                progress = (
                    pdf_index
                    + (start + len(batch)) / len(candidates)
                ) / len(pdf_files)
                progress_bar.progress(progress)
                continue

            records = [
                {**question, "source": pdf.name}
                for question in enriched
            ]
            try:
                question_ids = add_quiz_questions_bulk(
                    records,
                    {
                        "exam": "Prelims",
                        "subject": "All subjects",
                        "difficulty": "Moderate",
                        "question_type": "MCQ",
                        "source": pdf.name,
                        "source_type": "Uploaded PDF",
                    },
                )
            except Exception as exc:
                errors.append(
                    f"{pdf.name}, questions {start + 1}-{start + len(batch)} "
                    f"could not be saved: {exc}"
                )
                progress = (
                    pdf_index
                    + (start + len(batch)) / len(candidates)
                ) / len(pdf_files)
                progress_bar.progress(progress)
                continue

            imported_count += len(question_ids)
            duplicate_count += len(enriched) - len(question_ids)
            progress = (
                pdf_index
                + (start + len(batch)) / len(candidates)
            ) / len(pdf_files)
            progress_bar.progress(progress)

    return imported_count, duplicate_count, errors

apply_app_theme()


def _answer_key(session_id, index):
    return f"quiz_{session_id}_answer_{index}"


def _start_quiz(questions, preferences):
    session_id = uuid.uuid4().hex
    deadline = None
    if preferences["timed"]:
        deadline = (
            datetime.now(timezone.utc)
            + timedelta(minutes=int(preferences["time_limit_minutes"]))
        ).isoformat()
    st.session_state["quiz_session"] = {
        "id": session_id,
        "questions": questions,
        "preferences": dict(preferences),
        "deadline": deadline,
    }
    st.session_state.pop("quiz_result", None)
    st.session_state.pop("quiz_result_preferences", None)


def _finish_quiz():
    quiz = st.session_state.get("quiz_session")
    if quiz is None:
        return
    questions = quiz["questions"]
    selected_options = [
        st.session_state.get(_answer_key(quiz["id"], index))
        for index in range(len(questions))
    ]
    result = save_quiz_run(questions, selected_options, quiz["preferences"])
    result["timed_out"] = bool(
        quiz["deadline"]
        and datetime.now(timezone.utc)
        >= datetime.fromisoformat(quiz["deadline"])
    )
    st.session_state["quiz_result"] = result
    st.session_state["quiz_result_preferences"] = quiz["preferences"]
    st.session_state.pop("quiz_session", None)


@st.fragment(run_every="1s")
def _render_countdown():
    quiz = st.session_state.get("quiz_session")
    if not quiz or not quiz["deadline"]:
        return
    deadline = datetime.fromisoformat(quiz["deadline"])
    remaining = max(
        0,
        int((deadline - datetime.now(timezone.utc)).total_seconds()),
    )
    minutes, seconds = divmod(remaining, 60)
    st.metric("Time remaining", f"{minutes:02d}:{seconds:02d}")
    if remaining == 0:
        try:
            _finish_quiz()
        except Exception as exc:
            st.error(f"Could not submit the timed quiz: {exc}")
        else:
            st.rerun(scope="app")


def _render_memory_heatmap(rows):
    if not rows:
        st.info("Add questions to your quiz bank to build a topic heatmap.")
        return
    statuses = ("Strong", "Average", "Weak", "Not assessed")
    status_counts = {
        status: sum(row["status"] == status for row in rows)
        for status in statuses
    }
    summary_columns = st.columns(4)
    for column, status in zip(summary_columns, statuses):
        column.metric(status, status_counts[status])

    st.markdown(
        """
        <style>
        .memory-legend, .memory-grid { display: grid; gap: 8px; }
        .memory-legend { grid-template-columns: repeat(4, minmax(0, 1fr)); }
        .memory-legend-item, .memory-topic {
            border: 1px solid;
            border-radius: 8px;
            padding: 10px 12px;
        }
        .memory-legend-item { font-weight: 600; }
        .memory-grid {
            grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
        }
        .memory-topic summary {
            cursor: pointer;
            display: flex;
            gap: 8px;
            justify-content: space-between;
            font-weight: 600;
        }
        .memory-topic-details { padding-top: 8px; font-size: 0.9em; }
        .memory-strong {
            background: #e8f5e9;
            border-color: #2e7d32;
        }
        .memory-average {
            background: #fff8e1;
            border-color: #edb800;
        }
        .memory-weak {
            background: #fdeaea;
            border-color: #c62828;
        }
        .memory-not-assessed {
            background: #f3f4f6;
            border-color: #9e9e9e;
        }
        @media (max-width: 640px) {
            .memory-legend { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .memory-grid { grid-template-columns: 1fr; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    legend = "".join(
        '<div class="memory-legend-item memory-{}">{}</div>'.format(
            status.lower().replace(" ", "-"), html.escape(status)
        )
        for status in statuses
    )
    st.markdown(
        '<div class="memory-legend">' + legend + "</div>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Mastery blends overall accuracy (60%) with accuracy across up to the "
        "five most recent answers (40%). Strong requires at least three answers "
        "and consistent 80%+ accuracy; Weak means mastery below 50% over at "
        "least two answers. Other assessed topics are Average; topics with no "
        "answer history are Not assessed."
    )

    subjects = {}
    for row in rows:
        subjects.setdefault(str(row["subject"]), []).append(row)
    for subject, subject_topics in subjects.items():
        counts = {
            status: sum(row["status"] == status for row in subject_topics)
            for status in statuses
        }
        with st.expander(
            f"{subject} · {counts['Strong']} strong · "
            f"{counts['Average']} average · {counts['Weak']} weak",
            expanded=False,
        ):
            cells = []
            for row in subject_topics:
                status = str(row["status"])
                status_class = status.lower().replace(" ", "-")
                topic = html.escape(str(row["topic"]))
                if row["mastery"] is None:
                    summary = "Not assessed"
                    details = "No answer history is available for this topic yet."
                else:
                    mastery = float(row["mastery"])
                    overall = float(row["overall_accuracy"])
                    recent = float(row["recent_accuracy"])
                    summary = f"{status} · {mastery:.0f}%"
                    details = (
                        f"Estimated mastery: {mastery:.0f}% · "
                        f"Overall correctness: {overall:.0f}% · "
                        f"Recent correctness: {recent:.0f}%"
                    )
                cells.append(
                    '<details class="memory-topic memory-{}">'
                    "<summary><span>{}</span><span>{}</span></summary>"
                    '<div class="memory-topic-details">{}</div></details>'.format(
                        status_class,
                        topic,
                        html.escape(summary),
                        html.escape(details),
                    )
                )
            st.markdown(
                '<div class="memory-grid">' + "".join(cells) + "</div>",
                unsafe_allow_html=True,
            )


st.title("Quiz")
st.caption(
    "Choose your subject and format. Prelims quizzes combine matching saved "
    "questions with new AI-generated practice questions."
)

with st.expander("Import MCQs and answers from PDFs"):
    st.caption(
        "Embedded answer labels are used when detected; otherwise the configured "
        "AI provider identifies an answer and categorizes each MCQ. Imported "
        "questions, options, answers, and explanations are saved to the question "
        "bank automatically after both confirmations below. Scanned pages are "
        "processed with local OCR. Review inferred answer keys and the provider's "
        "data-handling terms."
    )
    topic_pdfs = st.file_uploader(
        "Upload PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        key="mcq_pdf_upload",
        max_upload_size=250,
        help="Upload multiple PDFs per batch; the combined size limit is 400 MB.",
    )
    rights_confirmed = st.checkbox(
        "I own or am authorized to reproduce and store the questions and answers "
        "in these PDFs.",
        key="mcq_import_rights_confirmed",
    )
    provider_consent = st.checkbox(
        "I understand extracted questions and options may be sent to the configured "
        "AI provider to identify answers and assign topics.",
        key="mcq_import_provider_consent",
    )
    if topic_pdfs:
        imported_upload_ids = st.session_state.setdefault(
            "pdf_imported_upload_ids_ocr", set()
        )
        pending_pdfs = [
            pdf for pdf in topic_pdfs if pdf.file_id not in imported_upload_ids
        ]
        if (
            pending_pdfs
            and sum(pdf.size for pdf in pending_pdfs) > MAX_TOPIC_UPLOAD_BYTES
        ):
            st.error("The combined PDF size must not exceed 400 MB.")
        elif pending_pdfs and rights_confirmed and provider_consent:
            progress_bar = st.progress(0, text="Preparing PDF import...")
            with st.spinner("Extracting, answering, and categorizing MCQs..."):
                (
                    imported_count,
                    duplicate_count,
                    import_errors,
                ) = _import_uploaded_pdf_questions(pending_pdfs, progress_bar)
            progress_bar.empty()

            imported_upload_ids.update(pdf.file_id for pdf in pending_pdfs)
            st.session_state["pdf_imported_upload_ids"] = imported_upload_ids

            if imported_count:
                st.success(
                    f"Imported {imported_count} new MCQs. "
                    f"Skipped {duplicate_count} duplicates."
                )
            elif duplicate_count:
                st.info(
                    f"All {duplicate_count} recognized MCQs were already in "
                    "the question bank."
                )
            else:
                st.error("No MCQs were imported.")
            for import_error in import_errors:
                st.warning(import_error)
        elif pending_pdfs:
            st.info(
                "Confirm both permissions above to start importing these "
                "PDFs automatically."
            )

st.subheader("Quiz preferences")
preference_exam = "Prelims"
preference_difficulty = "Mixed"
st.caption("Exam: Prelims · Difficulty: Mixed")
selected_topics = []
preference_subject = st.selectbox(
    "Subject", SUBJECTS, key="preference_subject"
)
if preference_subject == "All subjects":
    selected_topics = st.multiselect(
        "Topics (select up to 3)",
        TOPIC_CATEGORIES,
        max_selections=3,
        key="preference_topics",
        help="New AI-generated questions will use the selected topics.",
    )
    st.caption(
        "Choose one or more categories to guide the AI-generated questions."
    )
preference_type = st.selectbox(
    "Question type", QUESTION_TYPES + ["Mixed"], key="preference_type"
)
preference_count = st.selectbox(
    "Number of questions", [10, 20, 30, 50], key="preference_count"
)
year_mode = st.selectbox(
    "PYQ year", ["All years", "Custom year range"], key="preference_year_mode"
)
year_start = None
year_end = None
if year_mode == "Custom year range":
    start_col, end_col = st.columns(2)
    year_start = start_col.number_input(
        "From year",
        min_value=1950,
        max_value=datetime.now().year,
        value=2015,
        key="preference_year_start",
    )
    year_end = end_col.number_input(
        "To year",
        min_value=1950,
        max_value=datetime.now().year,
        value=datetime.now().year,
        key="preference_year_end",
    )
preference_timer = st.selectbox(
    "Timer", ["Untimed", "Timed"], key="preference_timer"
)
time_limit = st.number_input(
    "Time limit (minutes)",
    min_value=1,
    max_value=600,
    value=max(1, int(preference_count) * 2),
    disabled=preference_timer == "Untimed",
    key="preference_time_limit",
)
generate_quiz = st.button(
    "Generate personalised quiz", type="primary", key="generate_quiz"
)

if generate_quiz:
    if year_mode == "Custom year range" and year_start > year_end:
        st.error("The start year must not be later than the end year.")
    elif preference_subject == "All subjects" and not selected_topics:
        st.error("Select at least one topic when choosing All subjects.")
    else:
        year_from = int(year_start) if year_mode == "Custom year range" else None
        year_to = int(year_end) if year_mode == "Custom year range" else None
        settings = {
            "exam": preference_exam,
            "subject": preference_subject,
            "topics": list(selected_topics),
            "difficulty": preference_difficulty,
            "question_type": preference_type,
            "source_type": "Combined",
            "source_detail": "",
            "year_start": year_from,
            "year_end": year_to,
            "timed": preference_timer == "Timed",
            "time_limit_minutes": (
                int(time_limit) if preference_timer == "Timed" else None
            ),
        }
        try:
            with st.spinner("Building your quiz..."):
                requested_count = int(preference_count)
                database_count = requested_count // 2
                database_questions = select_quiz_questions(
                    exam=preference_exam,
                    subject=preference_subject,
                    difficulty=preference_difficulty,
                    question_type=preference_type,
                    source_type="Combined",
                    count=database_count,
                    year_start=year_from,
                    year_end=year_to,
                    topics=selected_topics,
                )
                ai_count = requested_count - len(database_questions)
                questions = list(database_questions)
                if ai_count:
                    generated = generate_ai_quiz_questions(
                        exam=preference_exam,
                        subject=preference_subject,
                        difficulty=preference_difficulty,
                        question_type=preference_type,
                        count=ai_count,
                        year_start=year_from,
                        year_end=year_to,
                        topics=selected_topics,
                    )
                    question_ids = add_quiz_questions_bulk(
                        generated,
                        {
                            "exam": preference_exam,
                            "subject": preference_subject,
                            "difficulty": preference_difficulty,
                            "question_type": preference_type,
                            "source": "AI-generated practice",
                            "source_type": "AI-generated",
                        },
                    )
                    questions.extend(get_quiz_questions_by_ids(question_ids))
                random.shuffle(questions)
            if len(questions) != requested_count:
                st.error(
                    f"Only {len(questions)} questions were assembled; "
                    f"{requested_count} are required. Broaden your filters "
                    "and try again."
                )
            else:
                _start_quiz(questions, settings)
                st.rerun()
        except Exception as exc:
            st.error(f"Could not generate the quiz: {exc}")

question_count = len(list_quiz_questions())
st.caption(f"Question bank: {question_count} saved question(s).")
if question_count == 0:
    st.info("Add questions manually to build your local question bank.")

quiz = st.session_state.get("quiz_session")
if quiz:
    settings = quiz["preferences"]
    st.divider()
    st.subheader(
        f"{settings['exam']} quiz · {len(quiz['questions'])} questions"
    )
    st.caption(
        f"{settings['subject']} · {settings['difficulty']} · "
        f"{settings['question_type']} · {settings['source_type']}"
    )
    if settings.get("topics"):
        st.caption("Topics: " + ", ".join(settings["topics"]))
    if quiz["deadline"]:
        _render_countdown()

    for index, question in enumerate(quiz["questions"]):
        st.markdown(f"**{index + 1}. {question['question']}**")
        st.caption(
            f"{question['subject']} · {question['topic'] or 'Topic not tagged'} · "
            f"{question['question_type']}"
        )
        st.radio(
            "Select one answer",
            range(4),
            index=None,
            format_func=lambda option, options=question["options"]: (
                f"{'ABCD'[option]}. {options[option]}"
            ),
            key=_answer_key(quiz["id"], index),
            disabled=bool(quiz["deadline"])
            and datetime.now(timezone.utc)
            >= datetime.fromisoformat(quiz["deadline"]),
            label_visibility="collapsed",
        )
    if st.button("Submit quiz", type="primary", key=f"submit_{quiz['id']}"):
        try:
            _finish_quiz()
            st.rerun()
        except Exception as exc:
            st.error(f"Could not submit the quiz: {exc}")

quiz_result = st.session_state.get("quiz_result")
if quiz_result:
    st.divider()
    st.subheader("Quiz results")
    score_col, attempted_col, skipped_col = st.columns(3)
    score_col.metric(
        "Score",
        f"{quiz_result['correct']}/{quiz_result['total']}",
        f"{quiz_result['percentage']:.1f}%",
    )
    attempted_col.metric("Answered", quiz_result["answered"])
    skipped_col.metric("Skipped", quiz_result["skipped"])
    if quiz_result.get("timed_out"):
        st.warning("Time expired. Your selected answers were submitted.")

    st.subheader("Detailed explanations")
    st.markdown(
        """
        <style>
        div[class*="st-key-quiz-result-correct"] [data-testid="stExpander"] {
            background-color: #e8f5e9 !important;
            border: 1px solid #2e7d32 !important;
            border-radius: 12px !important;
        }
        div[class*="st-key-quiz-result-incorrect"] [data-testid="stExpander"] {
            background-color: #fdeaea !important;
            border: 1px solid #c62828 !important;
            border-radius: 12px !important;
        }
        div[class*="st-key-quiz-result-skipped"] [data-testid="stExpander"] {
            background-color: #f5f5f5 !important;
            border: 1px solid #9e9e9e !important;
            border-radius: 12px !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    for index, item in enumerate(quiz_result["results"], start=1):
        question = item["question"]
        correct_option = int(question["correct_option"])
        selected_option = item["selected_option"]
        status = (
            "Correct"
            if item["is_correct"] is True
            else "Skipped"
            if selected_option is None
            else "Incorrect"
        )
        result_class = status.lower()
        with st.container(
            border=True, key=f"quiz-result-{result_class}-{index}"
        ):
            with st.expander(f"{index}. {status}: {question['question']}"):
                st.write(
                    f"Correct answer: {'ABCD'[correct_option]}. "
                    f"{question['options'][correct_option]}"
                )
                if selected_option is not None:
                    st.write(
                        f"Your answer: {'ABCD'[selected_option]}. "
                        f"{question['options'][selected_option]}"
                    )
                if question["explanation"]:
                    st.write(question["explanation"])
                st.caption(
                    f"{question['subject']} · "
                    f"{question['topic'] or 'Topic not tagged'}"
                    + (
                        f" · PYQ {question['pyq_year']}"
                        if question["pyq_year"]
                        else ""
                    )
                )

    incorrect_questions = [
        item["question"]
        for item in quiz_result["results"]
        if item["is_correct"] is False
    ]
    if incorrect_questions and st.button("Retry incorrect questions"):
        retry_preferences = dict(
            st.session_state["quiz_result_preferences"]
        )
        retry_preferences["timed"] = False
        retry_preferences["time_limit_minutes"] = None
        _start_quiz(incorrect_questions, retry_preferences)
        st.rerun()

st.divider()
st.subheader("Memory Heatmap")
_render_memory_heatmap(memory_heatmap_data())

mistakes = list_mistakes()
st.divider()
st.subheader(
    f"Mistake notebook · {len(mistakes)} question(s) with incorrect attempts"
)
if not mistakes:
    st.info(
        "Questions answered incorrectly are saved here and stay for review, "
        "even after a correct retry."
    )
for mistake in mistakes:
    with st.expander(str(mistake["question"])):
        st.caption(
            f"{mistake['exam']} · {mistake['subject']} · "
            f"{mistake['topic'] or 'Topic not tagged'}"
        )
        correct_option = int(mistake["correct_option"])
        st.write(
            f"Correct answer: {'ABCD'[correct_option]}. "
            f"{mistake['options'][correct_option]}"
        )
        if mistake["explanation"]:
            st.write(mistake["explanation"])
        if mistake["source"]:
            st.caption(str(mistake["source"]))
        if st.button("Retry this question", key=f"retry_mistake_{mistake['id']}"):
            retry_settings = {
                "exam": mistake["exam"],
                "subject": mistake["subject"],
                "difficulty": mistake["difficulty"],
                "question_type": mistake["question_type"],
                "source_type": mistake["source_type"],
                "source_detail": mistake["source"],
                "year_start": mistake["pyq_year"],
                "year_end": mistake["pyq_year"],
                "timed": False,
                "time_limit_minutes": None,
            }
            _start_quiz([mistake], retry_settings)
            st.rerun()

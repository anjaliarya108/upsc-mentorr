import sys
from pathlib import Path

import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_DIR / "backend"
APP_DIR = PROJECT_DIR / "streamlit_app"
for directory in (PROJECT_DIR, BACKEND_DIR, APP_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from backend.ai.essay_coach import evaluate_upsc_essay, transcribe_handwritten_essay
from essay_topics import ESSAY_TOPICS
from practice_store import (
    list_essay_submissions,
    save_essay_submission,
    select_unused_essay_topic,
)
from ui_theme import apply_app_theme


MAX_UPLOAD_BYTES = 40 * 1024 * 1024

apply_app_theme()

st.title("Essay")
st.caption(
    "Practice the UPSC Mains Essay paper: choose a topic, write or upload your "
    "handwritten essay, and receive a detailed indicative evaluation."
)
st.caption(
    "Submitted essays and images are processed by the configured AI service. "
    "Essay text and reports are saved locally; original images are not retained."
)

if st.button("Generate Essay Topic", type="primary"):
    try:
        st.session_state["essay_generated_topic"] = select_unused_essay_topic(
            ESSAY_TOPICS
        )
        st.session_state.pop("essay_topic_paper", None)
        st.session_state.pop("essay_typed_text", None)
        st.session_state.pop("essay_submission_result", None)
        st.success("A new UPSC-style essay topic is ready.")
    except (ValueError, RuntimeError) as exc:
        st.error(f"Could not generate an essay topic: {exc}")

generated_topic = st.session_state.get("essay_generated_topic")
selected_topic = None
if generated_topic:
    selected_section, selected_topic = generated_topic
    st.subheader("Your essay topic")
    st.caption(
        "Practice one UPSC Mains essay at a time. Aim for approximately "
        "1,000–1,200 words; this essay is evaluated out of 125 marks."
    )
    st.info(f"**{selected_section}**  \n{selected_topic}")
else:
    st.info("Generate an essay topic to get started.")

st.subheader("Submit your essay")
submission_type = st.radio(
    "How would you like to submit?",
    ["Type Essay", "Upload Essay Image"],
    horizontal=True,
)

essay_text = ""
uploaded_images = []
if submission_type == "Type Essay":
    essay_text = st.text_area(
        "Write your complete essay",
        key="essay_typed_text",
        height=420,
        placeholder=(
            "Develop a clear central argument, organize it into coherent "
            "paragraphs, use relevant examples and dimensions, and conclude "
            "with a balanced way forward."
        ),
    )
    st.caption(f"Words written: {len(essay_text.split())} · Suggested: 1,000–1,200")
else:
    uploaded_images = st.file_uploader(
        "Upload clear photographs or scans of your handwritten essay pages",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
        help=(
            "Upload pages in reading order. Up to 12 images are supported; "
            "each image can be up to 20 MB, with a 40 MB total limit. Images "
            "are sent to the configured AI service for transcription and are "
            "not stored by the app."
        ),
    )
    if uploaded_images:
        upload_bytes = sum(image.size for image in uploaded_images)
        st.caption(
            f"{len(uploaded_images)} page image(s) selected. Check that they are "
            "in the correct page order and the handwriting is legible."
        )
        if upload_bytes > MAX_UPLOAD_BYTES:
            st.error("The total upload size must not exceed 40 MB.")

if st.button(
    "Submit for Evaluation",
    type="primary",
    disabled=not bool(selected_topic),
):
    if not selected_topic:
        st.warning("Generate an essay paper and choose a topic first.")
    else:
        try:
            with st.spinner("Preparing your essay for evaluation..."):
                image_names = []
                if submission_type == "Upload Essay Image":
                    if not uploaded_images:
                        st.warning("Upload at least one essay page image.")
                    elif len(uploaded_images) > 12:
                        st.warning("Upload no more than 12 essay page images.")
                    elif sum(image.size for image in uploaded_images) > MAX_UPLOAD_BYTES:
                        st.warning("The total upload size must not exceed 40 MB.")
                    else:
                        pages = [
                            {"name": image.name, "bytes": image.getvalue()}
                            for image in uploaded_images
                        ]
                        essay_text = transcribe_handwritten_essay(pages)
                        image_names = [image.name for image in uploaded_images]

                if essay_text.strip():
                    evaluation = evaluate_upsc_essay(
                        selected_topic, essay_text.strip()
                    )
                    submission_id = save_essay_submission(
                        topic=selected_topic,
                        essay_text=essay_text.strip(),
                        submission_type=(
                            "Typed"
                            if submission_type == "Type Essay"
                            else "Handwritten images"
                        ),
                        image_names=image_names,
                        evaluation=evaluation,
                    )
                    st.session_state["essay_submission_result"] = {
                        "id": submission_id,
                        "topic": selected_topic,
                        "essay_text": essay_text.strip(),
                        "submission_type": submission_type,
                        "evaluation": evaluation,
                    }
                    st.success("Your essay and evaluation report have been saved.")
                    st.rerun()
                elif submission_type == "Type Essay":
                    st.warning("Write your essay before submitting.")
        except Exception as exc:
            st.error(f"Essay evaluation failed: {exc}")

latest = st.session_state.get("essay_submission_result")
if latest:
    st.divider()
    st.subheader("Evaluation report")
    st.markdown(f"**Topic:** {latest['topic']}")
    report = latest["evaluation"]
    score_column, words_column = st.columns(2)
    score_column.metric("Indicative score", f"{report['score']}/125")
    words_column.metric(
        "Essay word count",
        f"{report.get('word_count', len(latest['essay_text'].split()))}",
    )
    st.write(report.get("overall_feedback", "No overall feedback returned."))

    with st.expander("Review essay text / handwriting transcription"):
        st.text_area(
            "Submitted essay",
            value=latest["essay_text"],
            height=320,
            disabled=True,
            key=f"latest_essay_text_{latest['id']}",
        )

    score_breakdown = report.get("dimension_scores", {})
    if score_breakdown:
        st.markdown("**Assessment by dimension**")
        for dimension, details in score_breakdown.items():
            if isinstance(details, dict):
                st.markdown(
                    f"- **{dimension.replace('_', ' ').title()}:** "
                    f"{details.get('score', 0)}/{details.get('max_score', 0)} — "
                    f"{details.get('feedback', '')}"
                )

    feedback_columns = st.columns(3)
    for column, title, key in zip(
        feedback_columns,
        ("Strengths", "Weaknesses", "Specific suggestions"),
        ("strengths", "weaknesses", "improvements"),
    ):
        with column:
            st.markdown(f"**{title}**")
            for item in report.get(key, []):
                st.markdown(f"- {item}")

st.subheader("Past essays and evaluation reports")
submissions = list_essay_submissions()
if not submissions:
    st.info("Your submitted essays and reports will appear here.")
for submission in submissions:
    evaluation = submission["evaluation"]
    timestamp = str(submission["created_at"])
    label = (
        f"{submission['topic']} · {submission['submission_type']} · "
        f"{evaluation.get('score', 0)}/125 · {timestamp}"
    )
    with st.expander(label):
        st.markdown(f"**Topic:** {submission['topic']}")
        st.markdown(
            f"**Word count:** {evaluation.get('word_count', len(str(submission['essay_text']).split()))}"
        )
        st.write(evaluation.get("overall_feedback", "No overall feedback."))
        if submission["image_names"]:
            st.caption("Uploaded pages: " + ", ".join(submission["image_names"]))
        st.text_area(
            "Essay text / transcription",
            value=str(submission["essay_text"]),
            height=240,
            disabled=True,
            key=f"saved_essay_{submission['id']}",
        )
        st.json(evaluation)

st.caption(
    "AI feedback is advisory, uses OCR for handwritten submissions, and is "
    "not an official UPSC evaluation. Essay text and reports are saved locally."
)

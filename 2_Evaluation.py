import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import streamlit as st
from pypdf import PdfReader

PROJECT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_DIR / "backend"
APP_DIR = PROJECT_DIR / "streamlit_app"
for directory in (PROJECT_DIR, BACKEND_DIR, APP_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from backend.ai.essay_coach import transcribe_handwritten_essay
from backend.ai.evaluator import evaluate_upsc_answer
from pdf_utils import extract_pdf_text
from practice_store import list_references
from ui_theme import apply_app_theme


WORD_NAMESPACE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MAX_UPLOAD_FILES = 12
MAX_UPLOAD_BYTES = 40 * 1024 * 1024
WORD_TEXT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$word = $null
$document = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3
    $document = $word.Documents.Open($env:UPSC_ANSWER_DOC_PATH, $false, $true, $false)
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    [Console]::Write($document.Content.Text)
}
finally {
    if ($document) { $document.Close(0) }
    if ($word) { $word.Quit(0) }
}
"""

apply_app_theme()


def _extract_docx_text(file_bytes):
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            document_xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(document_xml)
    except (KeyError, ElementTree.ParseError, zipfile.BadZipFile) as exc:
        raise ValueError("The uploaded DOCX file is invalid or unreadable.") from exc

    paragraphs = [
        "".join(node.text or "" for node in paragraph.iter(WORD_NAMESPACE + "t"))
        for paragraph in root.iter(WORD_NAMESPACE + "p")
    ]
    text = "\n".join(paragraph for paragraph in paragraphs if paragraph.strip())
    if not text.strip():
        raise ValueError("No readable text was found in the DOCX file.")
    return text


def _extract_doc_text(file_bytes):
    powershell = shutil.which("powershell.exe") or shutil.which("powershell")
    if not powershell:
        raise RuntimeError(
            "Legacy DOC extraction requires Windows PowerShell and Microsoft Word."
        )

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as temp_file:
            temp_file.write(file_bytes)
            temp_path = temp_file.name

        environment = os.environ.copy()
        environment["UPSC_ANSWER_DOC_PATH"] = temp_path
        completed = subprocess.run(
            [
                powershell,
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                WORD_TEXT_SCRIPT,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            timeout=60,
            check=False,
        )
        if completed.returncode:
            raise RuntimeError(
                "Microsoft Word could not extract text from the uploaded DOC file."
            )
        text = completed.stdout.replace("\x07", "").strip()
        if not text:
            raise ValueError("No readable text was found in the DOC file.")
        return text
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def _extract_pdf_answer(file_bytes):
    try:
        return extract_pdf_text(file_bytes)
    except ValueError as exc:
        if "No selectable text was found" not in str(exc):
            raise

        reader = PdfReader(io.BytesIO(file_bytes))
        image_pages = [
            {
                "name": f"PDF page {page_number}, image {image_number}",
                "bytes": image.data,
            }
            for page_number, page in enumerate(reader.pages, start=1)
            for image_number, image in enumerate(page.images, start=1)
        ]
        if not image_pages:
            raise ValueError(
                "No selectable text or embedded page images were found. "
                "Try uploading clear page images instead."
            ) from exc
        return transcribe_handwritten_essay(image_pages)


def _extract_uploaded_answers(uploaded_files):
    answer_parts = []
    image_pages = []
    filenames = []

    def transcribe_pending_images():
        if image_pages:
            answer_parts.append(transcribe_handwritten_essay(image_pages))
            image_pages.clear()

    for uploaded_file in uploaded_files:
        filename = uploaded_file.name
        extension = Path(filename).suffix.lower()
        file_bytes = uploaded_file.getvalue()
        filenames.append(filename)

        if extension in (".jpg", ".jpeg", ".png"):
            image_pages.append({"name": filename, "bytes": file_bytes})
            continue

        transcribe_pending_images()
        if extension == ".pdf":
            answer_parts.append(_extract_pdf_answer(file_bytes))
        elif extension == ".docx":
            answer_parts.append(_extract_docx_text(file_bytes))
        elif extension == ".doc":
            answer_parts.append(_extract_doc_text(file_bytes))
        else:
            raise ValueError(f"Unsupported answer file format: {extension}")

    transcribe_pending_images()
    answer_text = "\n\n".join(part.strip() for part in answer_parts if part.strip())
    if not answer_text:
        raise ValueError("No readable answer text was found in the uploaded files.")
    return answer_text, filenames


st.title("Evaluation")
st.caption("Enter a UPSC Mains question, submit your answer, and get feedback.")

references = list_references("GS4")
question_source = "Enter manually"
if references:
    question_source = st.radio(
        "Question source",
        ["Enter manually", "Use a saved GS4 question"],
        horizontal=True,
    )

if question_source == "Use a saved GS4 question":
    reference_labels = [
        f"[{item['id']}] {item['year'] + ' - ' if item['year'] else ''}{item['prompt']}"
        for item in references
    ]
    selected_label = st.selectbox("Saved question", reference_labels)
    question_text = str(
        references[reference_labels.index(selected_label)]["prompt"]
    )
    st.info(question_text)
else:
    question_text = st.text_area(
        "Question",
        height=120,
        placeholder="Enter or paste the UPSC Mains question you are answering.",
    )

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
st.caption(f"Suggested word limit: {word_limit} words")

submission_method = st.radio(
    "Answer submission method",
    ["Type Answer", "Upload Answer"],
    horizontal=True,
)

uploaded_files = []
typed_answer = ""
if submission_method == "Type Answer":
    typed_answer = st.text_area(
        "Your answer",
        height=320,
        placeholder="Write or paste your answer here.",
    )
    word_count = len(typed_answer.split())
    st.caption(f"Word count: {word_count} / {word_limit}")
    if word_count:
        if word_count <= word_limit:
            st.success("Your answer is within the prescribed word limit.")
        else:
            st.warning(
                f"Your answer exceeds the limit by {word_count - word_limit} words."
            )
else:
    uploaded_files = st.file_uploader(
        "Upload answer files",
        type=["pdf", "doc", "docx", "jpg", "jpeg", "png"],
        accept_multiple_files=True,
        help=(
            "Upload up to 12 documents or handwritten answer images. Each file "
            "can be up to 20 MB, with a 40 MB total limit. Files are processed "
            "by the configured AI service when OCR is needed."
        ),
    )
    if uploaded_files:
        upload_bytes = sum(uploaded_file.size for uploaded_file in uploaded_files)
        st.caption(
            f"{len(uploaded_files)} file(s) selected. Add image pages in reading order."
        )
        if len(uploaded_files) > MAX_UPLOAD_FILES:
            st.error(f"Upload no more than {MAX_UPLOAD_FILES} answer files.")
        elif upload_bytes > MAX_UPLOAD_BYTES:
            st.error("The total upload size must not exceed 40 MB.")

if st.button("Evaluate Answer", type="primary"):
    if not question_text.strip():
        st.warning("Enter or select a question before evaluating.")
    elif submission_method == "Type Answer" and not typed_answer.strip():
        st.warning("Write your answer before evaluating.")
    elif submission_method == "Upload Answer" and not uploaded_files:
        st.warning("Upload at least one answer file before evaluating.")
    elif submission_method == "Upload Answer" and len(uploaded_files) > MAX_UPLOAD_FILES:
        st.warning(f"Upload no more than {MAX_UPLOAD_FILES} answer files.")
    elif submission_method == "Upload Answer" and sum(
        uploaded_file.size for uploaded_file in uploaded_files
    ) > MAX_UPLOAD_BYTES:
        st.warning("The total upload size must not exceed 40 MB.")
    else:
        try:
            with st.spinner("Extracting and evaluating your answer..."):
                if submission_method == "Type Answer":
                    answer_text = typed_answer.strip()
                    filenames = []
                else:
                    answer_text, filenames = _extract_uploaded_answers(
                        uploaded_files
                    )

                result = evaluate_upsc_answer(
                    question=question_text.strip(),
                    answer=answer_text,
                    marks=marks,
                    word_limit=word_limit,
                    demands=[],
                    dimensions=[],
                )
            st.session_state["evaluation_report"] = {
                "question": question_text.strip(),
                "answer": answer_text,
                "filenames": filenames,
                "marks": marks,
                "word_limit": word_limit,
                "result": result,
            }
        except Exception as exc:
            st.error(f"Answer evaluation failed: {exc}")

report = st.session_state.get("evaluation_report")
if report:
    result = report["result"]
    answer_word_count = len(report["answer"].split())
    st.divider()
    st.subheader("Evaluation results")
    st.caption(report["question"])
    score_column, words_column = st.columns(2)
    score_column.metric(
        "Marks obtained",
        f"{result.get('score', 0)}/{result.get('max_score', report['marks'])}",
    )
    words_column.metric(
        "Word count",
        f"{answer_word_count}/{report['word_limit']}",
    )
    if answer_word_count <= report["word_limit"]:
        st.success("The answer is within the prescribed word limit.")
    else:
        st.warning(
            f"The answer exceeds the limit by "
            f"{answer_word_count - report['word_limit']} words."
        )

    st.subheader("Overall feedback")
    st.write(result.get("overall_feedback", ""))
    for title, key in (
        ("Marks breakdown", "breakdown"),
        ("Strengths", "strengths"),
        ("Missing points and dimensions", "missing_points"),
        ("Suggestions for improvement", "improvements"),
    ):
        st.subheader(title)
        st.write(result.get(key, "No feedback returned."))
    with st.expander("Improved model answer"):
        st.write(result.get("model_answer", "No model answer returned."))
    if report["filenames"]:
        st.caption("Uploaded: " + ", ".join(report["filenames"]))
        with st.expander("Review extracted answer text"):
            st.text_area(
                "Extracted answer",
                value=report["answer"],
                height=320,
                disabled=True,
                key="evaluation_extracted_answer",
            )

st.caption("AI-generated marks are guidance, not official UPSC marks.")

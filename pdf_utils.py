import io
import re
import unicodedata
from typing import Callable, Dict, List, Optional

from pypdf import PdfReader

_OCR_ENGINE = None
_OCR_RENDER_SCALE = 2.0


def _ocr_pdf_pages(
    pdf_bytes: bytes,
    page_indexes: List[int],
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> Dict[int, str]:
    try:
        import numpy as np
        import pypdfium2
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as exc:
        raise RuntimeError(
            "Scanned-PDF OCR requires the project dependencies. "
            "Install them with: pip install -r requirements.txt"
        ) from exc

    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        _OCR_ENGINE = RapidOCR()

    document = pypdfium2.PdfDocument(pdf_bytes)
    page_texts = {}
    try:
        for processed_count, page_index in enumerate(page_indexes, start=1):
            page = document[page_index]
            try:
                bitmap = page.render(scale=_OCR_RENDER_SCALE)
                try:
                    image = bitmap.to_pil().convert("RGB")
                    image_width = image.width
                    try:
                        detections, _ = _OCR_ENGINE(np.asarray(image))
                    finally:
                        image.close()
                finally:
                    bitmap.close()
            finally:
                page.close()

            text_boxes = []
            for box, text, _score in detections or []:
                if isinstance(text, str) and text.strip():
                    text_boxes.append(
                        (
                            min(float(point[1]) for point in box),
                            min(float(point[0]) for point in box),
                            text.strip(),
                        )
                    )

            left_edges = sorted(
                item[1]
                for item in text_boxes
                if item[1] < image_width * 0.42 or item[1] > image_width * 0.5
            )
            gaps = [
                (left_edges[index + 1] - left_edges[index], index)
                for index in range(len(left_edges) - 1)
            ]
            column_gap, gap_index = max(gaps, default=(0, 0))
            if column_gap > image_width * 0.15:
                split_x = (left_edges[gap_index] + left_edges[gap_index + 1]) / 2
                columns = (
                    [item for item in text_boxes if item[1] < split_x],
                    [item for item in text_boxes if item[1] >= split_x],
                )
            else:
                columns = (text_boxes,)

            text_lines = []
            for column in columns:
                lines = []
                for item in sorted(column, key=lambda row: (row[0], row[1])):
                    if lines and item[0] - lines[-1][0] <= 8:
                        lines[-1][1].append(item)
                    else:
                        lines.append((item[0], [item]))
                column_lines = [
                    (
                        line_top,
                        " ".join(
                            text
                            for _top, _left, text in sorted(
                                line_items, key=lambda row: row[1]
                            )
                        ),
                    )
                    for line_top, line_items in lines
                ]
                line_gaps = [
                    column_lines[index + 1][0] - column_lines[index][0]
                    for index in range(len(column_lines) - 1)
                ]
                typical_gap = (
                    sorted(line_gaps)[len(line_gaps) // 2] if line_gaps else 0
                )
                paragraph_gap = max(12, typical_gap * 1.5)
                for line_index, (line_top, line_text) in enumerate(column_lines):
                    if (
                        line_index
                        and line_top - column_lines[line_index - 1][0] > paragraph_gap
                    ):
                        text_lines.append("")
                    text_lines.append(line_text)
            page_texts[page_index] = "\n".join(text_lines)
            if progress_callback:
                progress_callback(processed_count, len(page_indexes))
    finally:
        document.close()
    return page_texts


def extract_pdf_text(
    pdf_bytes: bytes,
    *,
    ocr_if_needed: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> str:
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("The uploaded file is not a valid PDF.")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    if reader.is_encrypted:
        raise ValueError("Password-protected PDFs are not supported.")

    page_texts = [page.extract_text() or "" for page in reader.pages]
    if ocr_if_needed:
        pages_to_ocr = [
            index for index, text in enumerate(page_texts) if not text.strip()
        ]
        if pages_to_ocr:
            ocr_texts = _ocr_pdf_pages(
                pdf_bytes,
                pages_to_ocr,
                progress_callback=progress_callback,
            )
            for page_index, ocr_text in ocr_texts.items():
                page_texts[page_index] = ocr_text

    text = "\n".join(page_texts).strip()
    if not text:
        if ocr_if_needed:
            raise ValueError("No readable text was found, even after OCR.")
        raise ValueError("No selectable text was found. Scanned PDFs need OCR.")
    return text


def _restore_missing_c_option(text: str) -> str:
    option_pattern = re.compile(
        r"(?:^|[\s?])\(?([A-D])\)?[.)?]\s*",
        flags=re.IGNORECASE,
    )
    markers = list(option_pattern.finditer(text))
    for index in range(len(markers) - 2):
        if [
            markers[index].group(1).upper(),
            markers[index + 1].group(1).upper(),
            markers[index + 2].group(1).upper(),
        ] != ["A", "B", "D"]:
            continue
        paragraph_break = text.find(
            "\n\n", markers[index + 1].end(), markers[index + 2].start()
        )
        if paragraph_break >= 0:
            insertion_point = paragraph_break + 2
            return text[:insertion_point] + "(c) " + text[insertion_point:]
    return text


def parse_mcq_candidates(text: str) -> List[Dict[str, object]]:
    text = unicodedata.normalize("NFKC", text)
    text = _restore_missing_c_option(text)
    question_starts = list(
        re.finditer(
            r"(?m)^\s*(?:Q(?:uestion)?\s*)?(\d{1,3})[.)]\s*",
            text,
        )
    )
    option_matches = list(
        re.finditer(r"(?:^|[\s?])\(?([A-Da-d])\)?[.)?]\s*", text)
    )
    option_groups = []
    option_index = 0
    while option_index <= len(option_matches) - 4:
        group = option_matches[option_index : option_index + 4]
        if [match.group(1).upper() for match in group] == list("ABCD"):
            option_groups.append(group)
            option_index += 4
        else:
            option_index += 1

    candidates = []
    previous_option_end = 0
    previous_question_number = None
    for group in option_groups:
        starts = [
            start
            for start in question_starts
            if previous_option_end <= start.start() < group[0].start()
        ]
        if not starts:
            previous_option_end = group[-1].end()
            continue

        start = starts[0]
        numbered_questions = [
            candidate_start
            for candidate_start in starts
            if int(candidate_start.group(1)) > 5
        ]
        if numbered_questions:
            advancing_questions = [
                candidate_start
                for candidate_start in numbered_questions
                if previous_question_number is None
                or int(candidate_start.group(1)) > previous_question_number
            ]
            start = (advancing_questions or numbered_questions)[-1]
        previous_question_number = int(start.group(1))
        following_starts = [
            candidate_start
            for candidate_start in question_starts
            if candidate_start.start() > group[-1].end()
        ]
        end = following_starts[0].start() if following_starts else len(text)
        question = re.sub(
            r"\s+",
            " ",
            text[start.end() : group[0].start()],
        ).strip()
        answer_region = text[start.end() : end]
        answer_match = re.search(
            r"\b(?:correct\s+)?(?:answer|ans)\s*[:=.-]\s*"
            r"(?:option\s*)?[\(\[]?([A-D])\b",
            answer_region,
            flags=re.IGNORECASE,
        )
        options = []
        for option_index, option_start in enumerate(group):
            option_end = (
                group[option_index + 1].start()
                if option_index + 1 < len(group)
                else end
            )
            option = re.sub(
                r"\s+",
                " ",
                text[option_start.end() : option_end],
            ).strip()
            option = re.split(
                r"\b(?:Correct\s+)?(?:Answer|Ans)\s*[:=.-]",
                option,
                maxsplit=1,
                flags=re.IGNORECASE,
            )
            options.append(option[0].strip())
        if question and all(options):
            candidate = {
                "question_number": int(start.group(1)),
                "question": question,
                "options": options,
            }
            if answer_match:
                candidate["answer_key"] = ord(answer_match.group(1).upper()) - ord("A")
            candidates.append(candidate)
        previous_option_end = group[-1].end()
    return candidates

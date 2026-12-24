import json
import sys
import tempfile
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pypdf import PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from ai.quiz_generator import (
    classify_mcq_question,
    classify_mcq_questions,
    enrich_mcq_questions,
    generate_ai_quiz_questions,
)
from pdf_utils import extract_pdf_text, parse_mcq_candidates
from practice_store import (
    add_quiz_question,
    add_quiz_question_if_new,
    add_quiz_questions_bulk,
    add_reference,
    daily_performance,
    find_related_references,
    find_duplicate_quiz_question,
    get_quiz_questions_by_ids,
    get_random_quiz_question,
    list_mistakes,
    list_quiz_questions,
    list_essay_submissions,
    memory_heatmap_data,
    overall_analytics,
    save_essay_submission,
    save_quiz_run,
    select_quiz_questions,
    select_unused_essay_topic,
    save_quiz_attempt,
    topic_accuracy,
)


class PracticeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "practice.sqlite3"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_reference_lookup_matches_topic_and_kind(self):
        add_reference(
            "Essay",
            "Ethics in public administration",
            "Reference notes",
            database_path=self.database_path,
        )
        add_reference(
            "GS4",
            "Integrity and impartiality",
            database_path=self.database_path,
        )

        matches = find_related_references(
            "Essay", "ethics", database_path=self.database_path
        )

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["model_answer"], "Reference notes")

    def test_essay_topic_generation_returns_one_unseen_topic_each_time(self):
        topics = {
            "Section A": ["A1"],
            "Section B": ["B1"],
        }

        first = select_unused_essay_topic(
            topics, database_path=self.database_path
        )
        second = select_unused_essay_topic(
            topics, database_path=self.database_path
        )

        self.assertIn(first[0], topics)
        self.assertIn(second[0], topics)
        self.assertNotEqual(first, second)

    def test_essay_submission_and_evaluation_are_saved_for_review(self):
        evaluation = {
            "score": 82,
            "max_score": 125,
            "strengths": ["Clear thesis"],
        }
        submission_id = save_essay_submission(
            "Education and equality",
            "An essay with a central argument.",
            "Typed",
            [],
            evaluation,
            database_path=self.database_path,
        )

        saved = list_essay_submissions(database_path=self.database_path)

        self.assertEqual(saved[0]["id"], submission_id)
        self.assertEqual(saved[0]["topic"], "Education and equality")
        self.assertEqual(saved[0]["evaluation"], evaluation)

    def test_wrong_answer_is_saved_and_counted_in_performance(self):
        question_id = add_quiz_question(
            "Which is correct?",
            ["A", "B", "C", "D"],
            1,
            database_path=self.database_path,
        )

        self.assertFalse(save_quiz_attempt(question_id, 0, self.database_path))
        self.assertEqual(len(list_mistakes(self.database_path)), 1)
        mistake_question = get_random_quiz_question(
            mistakes_only=True, database_path=self.database_path
        )
        self.assertEqual(mistake_question["id"], question_id)
        performance = daily_performance(date.today(), self.database_path)
        self.assertEqual(sum(item["total"] for item in performance.values()), 1)
        self.assertEqual(sum(item["correct"] for item in performance.values()), 0)

    def test_pdf_parser_requires_four_labeled_options(self):
        text = (
            "1. Which is a value?\n"
            "A) Integrity\nB) Delay\nC) Bias\nD) Secrecy\n"
            "2. Not an MCQ\nOnly two options\nA) One\nB) Two"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["question"], "Which is a value?")
        self.assertEqual(parsed[0]["options"], ["Integrity", "Delay", "Bias", "Secrecy"])

    def test_pdf_parser_extracts_inline_answer_key(self):
        text = (
            "1. Which is a value?\n"
            "A) Integrity\nB) Delay\nC) Bias\nD) Secrecy\n"
            "Answer: A"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["answer_key"], 0)

    def test_pdf_parser_normalizes_fullwidth_option_labels(self):
        text = (
            "1. Which is a value?\n"
            "（a）Integrity\n（b）Delay\n（c）Bias\n（d）Secrecy"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["options"], ["Integrity", "Delay", "Bias", "Secrecy"])

    def test_pdf_parser_does_not_assign_later_options_to_incomplete_question(self):
        text = (
            "98. First question?\n"
            "A) First A\nB) First B\nC) First C\nD) First D\n"
            "99. Incomplete question?\nA) Incomplete A\nB) Incomplete B\n"
            "100. Later question?\n"
            "A) Later A\nB) Later B\nC) Later C\nD) Later D"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(
            [question["question_number"] for question in parsed], [98, 100]
        )
        self.assertEqual(parsed[1]["options"], ["Later A", "Later B", "Later C", "Later D"])

    def test_pdf_parser_restores_missing_c_label_between_paragraphs(self):
        text = (
            "1. Which sequence is correct?\n"
            "(a) First option\n"
            "(b) Second option\n\n"
            "Third option without its OCR label\n\n"
            "(d) Fourth option"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(len(parsed), 1)
        self.assertEqual(
            parsed[0]["options"],
            [
                "First option",
                "Second option",
                "Third option without its OCR label",
                "Fourth option",
            ],
        )

    def test_pdf_parser_keeps_numbered_statements_in_the_question_stem(self):
        text = (
            "1. Which of the following statements are correct?\n"
            "1. Statement about the first concept.\n"
            "2. Statement about the second concept.\n"
            "A) 1 only\nB) 2 only\nC) Both 1 and 2\nD) Neither 1 nor 2"
        )

        parsed = parse_mcq_candidates(text)

        self.assertEqual(len(parsed), 1)
        self.assertIn("Which of the following statements", parsed[0]["question"])
        self.assertIn("Statement about the first concept", parsed[0]["question"])
        self.assertEqual(parsed[0]["options"][2], "Both 1 and 2")

    def test_pdf_text_extractor_rejects_non_pdf_input(self):
        with self.assertRaisesRegex(ValueError, "valid PDF"):
            extract_pdf_text(b"not a PDF")

    def test_pdf_text_extractor_uses_ocr_for_pages_without_text(self):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf_buffer = BytesIO()
        writer.write(pdf_buffer)
        ocr_text = "1. Which is a value?\nA) Integrity\nB) Delay\nC) Bias\nD) Secrecy"

        with patch("pdf_utils._ocr_pdf_pages", return_value={0: ocr_text}) as ocr:
            extracted = extract_pdf_text(pdf_buffer.getvalue(), ocr_if_needed=True)

        self.assertEqual(extracted, ocr_text)
        ocr.assert_called_once_with(
            pdf_buffer.getvalue(), [0], progress_callback=None
        )

    def test_quiz_selection_filters_preferences_and_year_range(self):
        for year, source_type, difficulty in (
            (2018, "PYQ Database", "Easy"),
            (2022, "PYQ Database", "Difficult"),
            (2022, "Uploaded PDF", "Difficult"),
        ):
            add_quiz_question(
                f"Question {year} {source_type}",
                ["A", "B", "C", "D"],
                0,
                database_path=self.database_path,
                subject="Polity",
                difficulty=difficulty,
                source_type=source_type,
                pyq_year=year,
            )

        selected = select_quiz_questions(
            exam="Prelims",
            subject="Polity",
            difficulty="Difficult",
            question_type="Mixed",
            source_type="PYQ Database",
            count=10,
            year_start=2020,
            year_end=2024,
            database_path=self.database_path,
        )

        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["pyq_year"], 2022)
        self.assertEqual(selected[0]["source_type"], "PYQ Database")

    def test_combined_quiz_selection_includes_saved_sources_and_ai_questions(self):
        source_types_and_years = (
            ("PYQ Database", 2018),
            ("PYQ Database", 2022),
            ("Uploaded PDF", 2022),
            ("AI-generated", None),
        )
        for index, (source_type, year) in enumerate(source_types_and_years):
            add_quiz_question(
                f"Combined source question {index}",
                ["A", "B", "C", "D"],
                0,
                database_path=self.database_path,
                subject="Polity",
                difficulty="Moderate",
                source_type=source_type,
                pyq_year=year,
            )

        selected = select_quiz_questions(
            exam="Prelims",
            subject="Polity",
            difficulty="Moderate",
            question_type="Mixed",
            source_type="Combined",
            count=10,
            year_start=2020,
            year_end=2024,
            database_path=self.database_path,
        )

        self.assertEqual(
            {question["source_type"] for question in selected},
            {"PYQ Database", "Uploaded PDF", "AI-generated"},
        )
        self.assertNotIn(2018, {question["pyq_year"] for question in selected})

    def test_selected_topics_filter_combined_database_questions(self):
        for question, subject, topic, source_type in (
            ("Budget question", "Economy", "Fiscal policy", "PYQ Database"),
            ("Generated economy question", "All subjects", "Economy", "AI-generated"),
            ("Polity question", "Polity", "Constitution", "PYQ Database"),
        ):
            add_quiz_question(
                question,
                ["A", "B", "C", "D"],
                0,
                database_path=self.database_path,
                subject=subject,
                topic=topic,
                source_type=source_type,
            )

        selected = select_quiz_questions(
            exam="Prelims",
            subject="All subjects",
            difficulty="Mixed",
            question_type="Mixed",
            source_type="Combined",
            count=10,
            database_path=self.database_path,
            topics=["Economy"],
        )

        self.assertEqual(
            {question["question"] for question in selected},
            {"Budget question", "Generated economy question"},
        )

    def test_saving_quiz_run_keeps_mistakes_after_a_correct_retry(self):
        questions = []
        for topic in ("Federalism", "Federalism", "Parliament"):
            questions.append(
                add_quiz_question(
                    f"Question {topic} {len(questions)}",
                    ["A", "B", "C", "D"],
                    0,
                    explanation="Answer explanation",
                    topic=topic,
                    database_path=self.database_path,
                    subject="Polity",
                )
            )
        stored_questions = get_quiz_questions_by_ids(
            questions, database_path=self.database_path
        )
        settings = {
            "exam": "Prelims",
            "subject": "Polity",
            "difficulty": "Mixed",
            "question_type": "Mixed",
            "source_type": "PYQ Database",
            "timed": False,
        }

        result = save_quiz_run(
            stored_questions,
            [0, 1, None],
            settings,
            database_path=self.database_path,
        )

        self.assertEqual((result["correct"], result["total"], result["skipped"]), (1, 3, 1))
        self.assertEqual(len(list_mistakes(self.database_path)), 1)
        topics = {
            row["topic"]: row
            for row in topic_accuracy(result["run_id"], self.database_path)
        }
        self.assertEqual((topics["Federalism"]["correct"], topics["Federalism"]["total"]), (1, 2))
        self.assertEqual(overall_analytics(self.database_path)["runs"], 1)

        retry = get_quiz_questions_by_ids(
            [questions[1]], database_path=self.database_path
        )
        save_quiz_run(
            retry,
            [0],
            settings,
            database_path=self.database_path,
        )
        retained_mistakes = list_mistakes(self.database_path)
        self.assertEqual(len(retained_mistakes), 1)
        self.assertEqual(retained_mistakes[0]["id"], questions[1])

    def test_memory_heatmap_uses_history_and_includes_unattempted_topics(self):
        topic_attempts = {
            "Strong topic": [0, 0, 0],
            "Average topic": [0, 1],
            "Weak topic": [1, 1],
        }
        for topic, answers in topic_attempts.items():
            question_id = add_quiz_question(
                f"Question about {topic}",
                ["Correct", "Incorrect", "Other", "None"],
                0,
                topic=topic,
                database_path=self.database_path,
                subject="Geography",
            )
            for answer in answers:
                save_quiz_attempt(
                    question_id, answer, database_path=self.database_path
                )
        add_quiz_question(
            "Question about an unattempted topic",
            ["A", "B", "C", "D"],
            0,
            topic="Unattempted topic",
            database_path=self.database_path,
            subject="Polity",
        )

        heatmap = {
            row["topic"]: row
            for row in memory_heatmap_data(self.database_path)
        }

        self.assertEqual(heatmap["Strong topic"]["status"], "Strong")
        self.assertEqual(heatmap["Average topic"]["status"], "Average")
        self.assertEqual(heatmap["Average topic"]["mastery"], 50.0)
        self.assertEqual(heatmap["Weak topic"]["status"], "Weak")
        self.assertEqual(heatmap["Unattempted topic"]["status"], "Not assessed")
        self.assertEqual(heatmap["Unattempted topic"]["subject"], "Polity")

    def test_bulk_insert_is_atomic_when_a_question_is_invalid(self):
        with self.assertRaises(ValueError):
            add_quiz_questions_bulk(
                [
                    {
                        "question": "Valid",
                        "options": ["A", "B", "C", "D"],
                        "correct_option": 0,
                    },
                    {
                        "question": "Invalid",
                        "options": ["Only one"],
                        "correct_option": 0,
                    },
                ],
                {
                    "exam": "Prelims",
                    "subject": "History",
                    "difficulty": "Easy",
                    "question_type": "MCQ",
                    "source_type": "AI-generated",
                },
                self.database_path,
            )

    def test_pdf_mcq_answers_and_categories_fit_the_existing_quiz_schema(self):
        question_ids = add_quiz_questions_bulk(
            [
                {
                    "question": "Which institution audits the accounts of the Union?",
                    "options": [
                        "Finance Commission",
                        "Comptroller and Auditor General",
                        "Union Public Service Commission",
                        "Election Commission",
                    ],
                    "correct_option": 1,
                    "explanation": "The CAG audits Union government accounts.",
                    "subject": "Polity",
                    "topic": "Constitutional bodies",
                    "difficulty": "Moderate",
                    "question_type": "MCQ",
                    "source": "authorized-source.pdf",
                }
            ],
            {
                "exam": "Prelims",
                "subject": "All subjects",
                "difficulty": "Moderate",
                "question_type": "MCQ",
                "source_type": "Uploaded PDF",
            },
            self.database_path,
        )

        saved = get_quiz_questions_by_ids(question_ids, self.database_path)

        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["correct_option"], 1)
        self.assertEqual(saved[0]["subject"], "Polity")
        self.assertEqual(saved[0]["topic"], "Constitutional bodies")
        self.assertEqual(saved[0]["source_type"], "Uploaded PDF")
        self.assertEqual(saved[0]["source"], "authorized-source.pdf")

    def test_bulk_insert_skips_duplicates_and_maps_all_subjects_by_topic(self):
        add_quiz_question(
            "An existing question?",
            ["A", "B", "C", "D"],
            0,
            database_path=self.database_path,
        )
        inserted_ids = add_quiz_questions_bulk(
            [
                {
                    "question": "AN EXISTING QUESTION",
                    "options": ["A", "B", "C", "D"],
                    "correct_option": 0,
                },
                {
                    "question": "A new ecology question?",
                    "options": ["A", "B", "C", "D"],
                    "correct_option": 1,
                    "topic": "Environment and Ecology",
                },
                {
                    "question": "A NEW ecology question",
                    "options": ["A", "B", "C", "D"],
                    "correct_option": 1,
                    "topic": "Environment and Ecology",
                },
            ],
            {
                "exam": "Prelims",
                "subject": "All subjects",
                "difficulty": "Moderate",
                "question_type": "Statement-based",
                "source_type": "AI-generated",
            },
            self.database_path,
        )

        saved_questions = list_quiz_questions(self.database_path)
        self.assertEqual(len(inserted_ids), 1)
        self.assertEqual(len(saved_questions), 2)
        generated = next(
            question
            for question in saved_questions
            if question["question"] == "A new ecology question?"
        )
        self.assertEqual(generated["subject"], "Environment")
        self.assertEqual(generated["topic"], "Environment and Ecology")
        self.assertEqual(select_quiz_questions(
            "Prelims", "History", "Mixed", "Mixed", "AI-generated", 10,
            database_path=self.database_path,
        ), [])

    def test_existing_quiz_database_is_upgraded_without_losing_questions(self):
        import sqlite3

        with sqlite3.connect(str(self.database_path)) as connection:
            connection.executescript(
                """
                CREATE TABLE quiz_questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    correct_option INTEGER NOT NULL,
                    explanation TEXT NOT NULL DEFAULT '',
                    topic TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE quiz_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question_id INTEGER NOT NULL,
                    selected_option INTEGER NOT NULL,
                    is_correct INTEGER NOT NULL,
                    attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO quiz_questions (question, options_json, correct_option)
                VALUES ('Legacy question', '[\"A\", \"B\", \"C\", \"D\"]', 1);
                """
            )

        from practice_store import list_quiz_questions

        questions = list_quiz_questions(self.database_path)

        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0]["question"], "Legacy question")
        self.assertEqual(questions[0]["source_type"], "PYQ Database")

    def test_ai_generator_validates_and_returns_requested_mixed_questions(self):
        expected_types = ["MCQ", "Statement-based", "Match the following"]
        expected_difficulties = ["Easy", "Moderate", "Difficult"]
        questions = [
            {
                "question": (
                    "Consider the following statements:\n"
                    "1. Statement one.\n"
                    "2. Statement two.\n"
                    "Which of the statements given above is/are correct?"
                    if expected_types[index] == "Statement-based"
                    else f"Question {index}"
                ),
                "options": ["A", "B", "C", "D"],
                "correct_option": 1,
                "explanation": "Reason",
                "topic": "Federalism",
                "question_type": expected_types[index],
                "difficulty": expected_difficulties[index],
            }
            for index in range(3)
        ]
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"questions": questions})
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            generated = generate_ai_quiz_questions(
                "Prelims", "Polity", "Mixed", "Mixed", 3
            )

        self.assertEqual([item["question_type"] for item in generated], expected_types)
        self.assertEqual([item["difficulty"] for item in generated], expected_difficulties)

    def test_ai_generator_restricts_topics_and_persists_them(self):
        selected_topics = ["Economy", "Agriculture"]
        questions = [
            {
                "question": f"Question {index}",
                "options": ["A", "B", "C", "D"],
                "correct_option": 0,
                "explanation": "Explanation",
                "topic": topic,
                "question_type": "MCQ",
                "difficulty": "Moderate",
            }
            for index, topic in enumerate(selected_topics)
        ]
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"questions": questions})
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            generated = generate_ai_quiz_questions(
                "Prelims",
                "All subjects",
                "Moderate",
                "MCQ",
                2,
                topics=selected_topics,
            )

        add_quiz_questions_bulk(
            generated,
            {
                "exam": "Prelims",
                "subject": "All subjects",
                "difficulty": "Moderate",
                "question_type": "MCQ",
                "source_type": "AI-generated",
            },
            self.database_path,
        )
        saved = list_quiz_questions(self.database_path)
        self.assertCountEqual(
            [question["topic"] for question in saved], selected_topics
        )

    def test_ai_generator_rejects_question_outside_selected_topic(self):
        question = {
            "question": "Question",
            "options": ["A", "B", "C", "D"],
            "correct_option": 0,
            "explanation": "Explanation",
            "topic": "Indian Polity and Governance",
            "question_type": "MCQ",
            "difficulty": "Moderate",
        }
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"questions": [question]})
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "outside its selected topic"):
                generate_ai_quiz_questions(
                    "Prelims",
                    "All subjects",
                    "Moderate",
                    "MCQ",
                    1,
                    topics=["Economy"],
                )

    def test_mcq_classifier_returns_validated_subject_and_topic(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "subject": "Geography",
                                "topic": "Indian monsoon",
                            }
                        )
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            classification = classify_mcq_question(
                "Which factor most strongly influences the onset of the Indian monsoon?",
                ["Option A", "Option B", "Option C", "Option D"],
            )

        self.assertEqual(classification, ("Geography", "Indian monsoon"))

    def test_batch_classifier_returns_only_validated_topic_labels(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "classifications": [
                                    {
                                        "index": 1,
                                        "subject": "Environment",
                                        "topic": "Wetlands",
                                    },
                                    {
                                        "index": 0,
                                        "subject": "Geography",
                                        "topic": "Indian monsoon",
                                    },
                                ]
                            }
                        )
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            classifications = classify_mcq_questions(
                [
                    {
                        "question": "Question one?",
                        "options": ["A", "B", "C", "D"],
                    },
                    {
                        "question": "Question two?",
                        "options": ["A", "B", "C", "D"],
                    },
                ]
            )

        self.assertEqual(
            classifications,
            [
                {"subject": "Geography", "topic": "Indian monsoon"},
                {"subject": "Environment", "topic": "Wetlands"},
            ],
        )
        client.chat.completions.create.assert_called_once()

    def test_batch_classifier_splits_large_inputs_into_bounded_requests(self):
        def response_for(count):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content=json.dumps(
                                {
                                    "classifications": [
                                        {
                                            "index": index,
                                            "subject": "Geography",
                                            "topic": f"Topic {index}",
                                        }
                                        for index in range(count)
                                    ]
                                }
                            )
                        )
                    )
                ]
            )

        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=Mock(
                        side_effect=[response_for(10), response_for(1)]
                    )
                )
            )
        )
        candidates = [
            {"question": f"Question {index}", "options": ["A", "B", "C", "D"]}
            for index in range(11)
        ]

        with patch("ai.quiz_generator._get_client", return_value=client):
            classifications = classify_mcq_questions(candidates)

        self.assertEqual(len(classifications), 11)
        self.assertEqual(classifications[-1]["topic"], "Topic 0")
        self.assertEqual(client.chat.completions.create.call_count, 2)

    def test_mcq_enrichment_uses_pdf_key_or_inferred_answer_and_categorizes(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "questions": [
                                    {
                                        "index": 1,
                                        "subject": "Polity",
                                        "topic": "Fundamental Rights",
                                        "correct_option": 2,
                                        "explanation": "Option C is supported.",
                                        "difficulty": "Difficult",
                                        "question_type": "MCQ",
                                    },
                                    {
                                        "index": 0,
                                        "subject": "Geography",
                                        "topic": "Indian monsoon",
                                        "correct_option": 3,
                                        "explanation": "Model answer that should not override the PDF key.",
                                        "difficulty": "Moderate",
                                        "question_type": "Statement-based",
                                    },
                                ]
                            }
                        )
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )
        questions = [
            {
                "question": "Which option is supported by the printed key?",
                "options": ["A", "B", "C", "D"],
                "answer_key": 1,
            },
            {
                "question": "Which statement about a constitutional right is correct?",
                "options": ["A", "B", "C", "D"],
            },
        ]

        with patch("ai.quiz_generator._get_client", return_value=client):
            enriched = enrich_mcq_questions(questions)

        self.assertEqual(enriched[0]["correct_option"], 1)
        self.assertEqual(enriched[0]["answer_origin"], "PDF answer key")
        self.assertIn("Option B", enriched[0]["explanation"])
        self.assertEqual(enriched[0]["topic"], "Indian monsoon")
        self.assertEqual(enriched[1]["correct_option"], 2)
        self.assertEqual(enriched[1]["answer_origin"], "AI-inferred")
        self.assertEqual(enriched[1]["subject"], "Polity")
        self.assertEqual(enriched[1]["difficulty"], "Difficult")

    def test_mcq_enrichment_processes_ten_questions_in_one_ai_request(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "questions": [
                                    {
                                        "index": index,
                                        "subject": "Geography",
                                        "topic": "Climate",
                                        "correct_option": 0,
                                        "explanation": "Option A is correct.",
                                        "difficulty": "Moderate",
                                        "question_type": "MCQ",
                                    }
                                    for index in range(10)
                                ]
                            }
                        )
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )
        questions = [
            {
                "question": f"Question {index}?",
                "options": ["A", "B", "C", "D"],
            }
            for index in range(10)
        ]

        with patch("ai.quiz_generator._get_client", return_value=client):
            enriched = enrich_mcq_questions(questions)

        self.assertEqual(len(enriched), 10)
        client.chat.completions.create.assert_called_once()

    def test_ai_generator_accepts_custom_topics_only_when_enabled(self):
        question = {
            "question": (
                "Consider the following statements about an ocean-atmosphere pattern:\n"
                "1. Statement one.\n"
                "2. Statement two.\n"
                "Which of the statements given above is/are correct?"
            ),
            "options": ["A", "B", "C", "D"],
            "correct_option": 0,
            "explanation": "Explanation",
            "topic": "Indian Ocean Dipole",
            "question_type": "Statement-based",
            "difficulty": "Easy",
        }
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"questions": [question]})
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "available UPSC categories"):
                generate_ai_quiz_questions(
                    "Prelims",
                    "Geography",
                    "Mixed",
                    "Statement-based",
                    1,
                    topics=["Indian Ocean Dipole"],
                )

            generated = generate_ai_quiz_questions(
                "Prelims",
                "Geography",
                "Mixed",
                "Statement-based",
                1,
                topics=["Indian Ocean Dipole"],
                allow_custom_topics=True,
            )

        self.assertEqual(generated[0]["topic"], "Indian Ocean Dipole")

    def test_ai_generator_rejects_statement_questions_without_numbered_statements(self):
        question = {
            "question": "Consider the following statements about monsoon rainfall.",
            "options": ["A", "B", "C", "D"],
            "correct_option": 0,
            "explanation": "Explanation",
            "topic": "Indian monsoon",
            "question_type": "Statement-based",
            "difficulty": "Easy",
        }
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps({"questions": [question]})
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "two numbered statements"):
                generate_ai_quiz_questions(
                    "Prelims",
                    "Geography",
                    "Mixed",
                    "Statement-based",
                    1,
                )

    def test_mcq_classifier_rejects_unknown_subject(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {"subject": "Geography and Climate", "topic": "Monsoon"}
                        )
                    )
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=Mock(return_value=response))
            )
        )

        with patch("ai.quiz_generator._get_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "unsupported question subject"):
                classify_mcq_question(
                    "Question",
                    ["Option A", "Option B", "Option C", "Option D"],
                )

    def test_manual_question_insert_skips_normalized_duplicates(self):
        question_id, inserted = add_quiz_question_if_new(
            "Where is the Western Ghats?",
            ["Option A", "Option B", "Option C", "Option D"],
            0,
            topic="Indian physiography",
            subject="Geography",
            difficulty="Mixed",
            database_path=self.database_path,
        )
        duplicate_id, duplicate_inserted = add_quiz_question_if_new(
            "WHERE is the Western Ghats",
            ["Option A", "Option B", "Option C", "Option D"],
            0,
            topic="Different topic",
            subject="History",
            database_path=self.database_path,
        )

        self.assertTrue(inserted)
        self.assertFalse(duplicate_inserted)
        self.assertEqual(duplicate_id, question_id)
        saved_questions = list_quiz_questions(self.database_path)
        self.assertEqual(len(saved_questions), 1)
        self.assertEqual(saved_questions[0]["difficulty"], "Mixed")
        duplicate = find_duplicate_quiz_question(
            "Where is the Western Ghats", self.database_path
        )
        self.assertEqual(duplicate["subject"], "Geography")
        quiz_questions = select_quiz_questions(
            "Prelims",
            "Geography",
            "Mixed",
            "Mixed",
            "PYQ Database",
            1,
            database_path=self.database_path,
        )
        self.assertEqual(quiz_questions[0]["topic"], "Indian physiography")


if __name__ == "__main__":
    unittest.main()

import json
import os
import random
import re
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple


PROJECT_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = Path(
    os.getenv(
        "UPSC_PRACTICE_DB_PATH",
        str(PROJECT_DIR / "backend" / "practice_data.sqlite3"),
    )
)
_TOPIC_SUBJECTS = {
    "Current Affairs (July)": "Miscellaneous",
    "Current Affairs (August)": "Miscellaneous",
    "Current Affairs (September)": "Miscellaneous",
    "Economy": "Economy",
    "Modern Indian History": "History",
    "Science and Technology": "Science and Technology",
    "Environment and Ecology": "Environment",
    "Indian Polity and Governance": "Polity",
    "Geography": "Geography",
    "Agriculture": "Agriculture",
    "Ancient Indian History": "History",
    "Medieval Indian History": "History",
    "Art and Culture": "Art and Culture",
    "International Relations": "International Relations",
    "Miscellaneous": "Miscellaneous",
}


@contextmanager
def _connect(database_path: Path = DATABASE_PATH) -> Iterator[sqlite3.Connection]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_store(database_path: Path = DATABASE_PATH) -> None:
    with _connect(database_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS reference_materials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL CHECK (kind IN ('GS4', 'Essay')),
                prompt TEXT NOT NULL,
                model_answer TEXT NOT NULL DEFAULT '',
                year TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS essay_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section TEXT NOT NULL,
                topic TEXT NOT NULL,
                generated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (section, topic)
            );
            CREATE TABLE IF NOT EXISTS essay_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                essay_text TEXT NOT NULL,
                submission_type TEXT NOT NULL CHECK (
                    submission_type IN ('Typed', 'Handwritten images')
                ),
                image_names_json TEXT NOT NULL DEFAULT '[]',
                evaluation_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS quiz_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exam TEXT NOT NULL,
                subject TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                question_type TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_detail TEXT NOT NULL DEFAULT '',
                pyq_year_start INTEGER,
                pyq_year_end INTEGER,
                timed INTEGER NOT NULL DEFAULT 0,
                time_limit_minutes INTEGER,
                question_count INTEGER NOT NULL,
                correct_count INTEGER NOT NULL,
                submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS quiz_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                options_json TEXT NOT NULL,
                correct_option INTEGER NOT NULL CHECK (correct_option BETWEEN 0 AND 3),
                explanation TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT '',
                exam TEXT NOT NULL DEFAULT 'Prelims',
                subject TEXT NOT NULL DEFAULT 'Miscellaneous',
                difficulty TEXT NOT NULL DEFAULT 'Moderate',
                question_type TEXT NOT NULL DEFAULT 'MCQ',
                source_type TEXT NOT NULL DEFAULT 'PYQ Database',
                pyq_year INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL REFERENCES quiz_questions(id) ON DELETE CASCADE,
                selected_option INTEGER NOT NULL CHECK (selected_option BETWEEN 0 AND 3),
                is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
                run_id INTEGER REFERENCES quiz_runs(id) ON DELETE SET NULL,
                attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS quiz_run_questions (
                run_id INTEGER NOT NULL REFERENCES quiz_runs(id) ON DELETE CASCADE,
                question_id INTEGER NOT NULL REFERENCES quiz_questions(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                selected_option INTEGER,
                is_correct INTEGER,
                PRIMARY KEY (run_id, question_id)
            );
            """
        )
        _ensure_column(connection, "quiz_questions", "exam", "TEXT NOT NULL DEFAULT 'Prelims'")
        _ensure_column(
            connection,
            "quiz_questions",
            "subject",
            "TEXT NOT NULL DEFAULT 'Miscellaneous'",
        )
        _ensure_column(
            connection,
            "quiz_questions",
            "difficulty",
            "TEXT NOT NULL DEFAULT 'Moderate'",
        )
        _ensure_column(
            connection, "quiz_questions", "question_type", "TEXT NOT NULL DEFAULT 'MCQ'"
        )
        _ensure_column(
            connection,
            "quiz_questions",
            "source_type",
            "TEXT NOT NULL DEFAULT 'PYQ Database'",
        )
        _ensure_column(connection, "quiz_questions", "pyq_year", "INTEGER")
        _ensure_column(
            connection,
            "quiz_attempts",
            "run_id",
            "INTEGER REFERENCES quiz_runs(id) ON DELETE SET NULL",
        )


def _ensure_column(
    connection: sqlite3.Connection, table: str, column: str, definition: str
) -> None:
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info({})".format(table))
    }
    if column not in columns:
        connection.execute(
            "ALTER TABLE {} ADD COLUMN {} {}".format(table, column, definition)
        )


def add_reference(
    kind: str,
    prompt: str,
    model_answer: str = "",
    year: str = "",
    source: str = "",
    database_path: Path = DATABASE_PATH,
) -> int:
    if kind not in ("GS4", "Essay"):
        raise ValueError("Reference kind must be GS4 or Essay.")
    if not prompt.strip():
        raise ValueError("A question or essay topic is required.")

    initialize_store(database_path)
    with _connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO reference_materials (kind, prompt, model_answer, year, source)
            VALUES (?, ?, ?, ?, ?)
            """,
            (kind, prompt.strip(), model_answer.strip(), year.strip(), source.strip()),
        )
        return int(cursor.lastrowid)


def list_references(
    kind: Optional[str] = None, database_path: Path = DATABASE_PATH
) -> List[Dict[str, object]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        if kind:
            rows = connection.execute(
                "SELECT * FROM reference_materials WHERE kind = ? ORDER BY created_at DESC, id DESC",
                (kind,),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM reference_materials ORDER BY created_at DESC, id DESC"
            ).fetchall()
    return [dict(row) for row in rows]


def select_unused_essay_topic(
    section_topics: Dict[str, List[str]],
    database_path: Path = DATABASE_PATH,
) -> Tuple[str, str]:
    candidates = [
        (section, topic)
        for section, topics in section_topics.items()
        for topic in topics
    ]
    if not candidates:
        raise ValueError("At least one essay topic is required.")

    initialize_store(database_path)
    with _connect(database_path) as connection:
        used = {
            (str(row["section"]), str(row["topic"]))
            for row in connection.execute(
                "SELECT section, topic FROM essay_topics"
            )
        }
        available = [candidate for candidate in candidates if candidate not in used]
        if not available:
            connection.execute("DELETE FROM essay_topics")
            available = candidates

        selected = random.choice(available)
        connection.execute(
            "INSERT INTO essay_topics (section, topic) VALUES (?, ?)", selected
        )
    return selected


def save_essay_submission(
    topic: str,
    essay_text: str,
    submission_type: str,
    image_names: List[str],
    evaluation: Dict[str, object],
    database_path: Path = DATABASE_PATH,
) -> int:
    if not topic.strip() or not essay_text.strip():
        raise ValueError("An essay topic and essay text are required.")
    if submission_type not in ("Typed", "Handwritten images"):
        raise ValueError("Unsupported essay submission type.")

    initialize_store(database_path)
    with _connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO essay_submissions
                (topic, essay_text, submission_type, image_names_json, evaluation_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                topic.strip(),
                essay_text.strip(),
                submission_type,
                json.dumps(image_names, ensure_ascii=False),
                json.dumps(evaluation, ensure_ascii=False),
            ),
        )
        return int(cursor.lastrowid)


def list_essay_submissions(
    limit: int = 50, database_path: Path = DATABASE_PATH
) -> List[Dict[str, object]]:
    if limit < 1:
        raise ValueError("Submission limit must be positive.")
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM essay_submissions
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    submissions = []
    for row in rows:
        submission = dict(row)
        submission["image_names"] = json.loads(
            str(submission.pop("image_names_json"))
        )
        submission["evaluation"] = json.loads(
            str(submission.pop("evaluation_json"))
        )
        submissions.append(submission)
    return submissions


def find_related_references(
    kind: str,
    topic: str,
    limit: int = 5,
    database_path: Path = DATABASE_PATH,
) -> List[Dict[str, object]]:
    materials = list_references(kind, database_path)
    keywords = {
        word.lower()
        for word in re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}", topic)
    }
    if not keywords:
        return materials[:limit]

    def relevance(material: Dict[str, object]) -> int:
        searchable = (
            str(material["prompt"]) + " " + str(material["model_answer"])
        ).lower()
        return sum(1 for keyword in keywords if keyword in searchable)

    return sorted(
        (material for material in materials if relevance(material) > 0),
        key=relevance,
        reverse=True,
    )[:limit]


def add_quiz_question(
    question: str,
    options: List[str],
    correct_option: int,
    explanation: str = "",
    topic: str = "",
    source: str = "",
    database_path: Path = DATABASE_PATH,
    exam: str = "Prelims",
    subject: str = "Miscellaneous",
    difficulty: str = "Moderate",
    question_type: str = "MCQ",
    source_type: str = "PYQ Database",
    pyq_year: Optional[int] = None,
) -> int:
    record = _prepare_quiz_question(
        question,
        options,
        correct_option,
        explanation,
        topic,
        source,
        exam,
        subject,
        difficulty,
        question_type,
        source_type,
        pyq_year,
    )

    initialize_store(database_path)
    with _connect(database_path) as connection:
        cursor = _insert_quiz_question(connection, record)
        return int(cursor.lastrowid)


def _normalized_question_key(question: str) -> str:
    words = re.sub(r"[^\w]+", " ", question.casefold(), flags=re.UNICODE)
    return " ".join(words.split())


def find_duplicate_quiz_question(
    question: str, database_path: Path = DATABASE_PATH
) -> Optional[Dict[str, object]]:
    normalized_question = _normalized_question_key(question)
    if not normalized_question:
        return None

    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            "SELECT id, question, subject, topic FROM quiz_questions"
        ).fetchall()
    for row in rows:
        if _normalized_question_key(str(row["question"])) == normalized_question:
            return dict(row)
    return None


def add_quiz_question_if_new(
    question: str,
    options: List[str],
    correct_option: int,
    explanation: str = "",
    topic: str = "",
    source: str = "",
    database_path: Path = DATABASE_PATH,
    exam: str = "Prelims",
    subject: str = "Miscellaneous",
    difficulty: str = "Moderate",
    question_type: str = "MCQ",
    source_type: str = "PYQ Database",
    pyq_year: Optional[int] = None,
) -> Tuple[int, bool]:
    record = _prepare_quiz_question(
        question,
        options,
        correct_option,
        explanation,
        topic,
        source,
        exam,
        subject,
        difficulty,
        question_type,
        source_type,
        pyq_year,
    )

    initialize_store(database_path)
    normalized_question = _normalized_question_key(str(record["question"]))
    with _connect(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            "SELECT id, question FROM quiz_questions"
        ).fetchall()
        for row in rows:
            if _normalized_question_key(str(row["question"])) == normalized_question:
                return int(row["id"]), False
        cursor = _insert_quiz_question(connection, record)
        return int(cursor.lastrowid), True


def _prepare_quiz_question(
    question: str,
    options: List[str],
    correct_option: int,
    explanation: str,
    topic: str,
    source: str,
    exam: str,
    subject: str,
    difficulty: str,
    question_type: str,
    source_type: str,
    pyq_year: Optional[int],
) -> Dict[str, object]:
    cleaned_options = [option.strip() for option in options]
    if not question.strip():
        raise ValueError("A quiz question is required.")
    if len(cleaned_options) != 4 or any(not option for option in cleaned_options):
        raise ValueError("Exactly four non-empty options are required.")
    if correct_option not in range(4):
        raise ValueError("The correct option must be between 0 and 3.")
    if exam not in ("Prelims", "Mains"):
        raise ValueError("Exam must be Prelims or Mains.")
    if difficulty not in ("Easy", "Moderate", "Difficult", "Mixed"):
        raise ValueError("Difficulty must be Easy, Moderate, Difficult, or Mixed.")
    if question_type not in ("MCQ", "Statement-based", "Match the following"):
        raise ValueError("Unsupported question type.")
    if source_type not in ("PYQ Database", "AI-generated", "Uploaded PDF"):
        raise ValueError("Unsupported question source.")
    if pyq_year is not None and not 1950 <= int(pyq_year) <= 2100:
        raise ValueError("PYQ year is outside the supported range.")
    return {
        "question": question.strip(),
        "options": cleaned_options,
        "correct_option": correct_option,
        "explanation": explanation.strip(),
        "topic": topic.strip(),
        "source": source.strip(),
        "exam": exam,
        "subject": subject.strip() or "Miscellaneous",
        "difficulty": difficulty,
        "question_type": question_type,
        "source_type": source_type,
        "pyq_year": int(pyq_year) if pyq_year is not None else None,
    }


def _insert_quiz_question(
    connection: sqlite3.Connection, record: Dict[str, object]
) -> sqlite3.Cursor:
    return connection.execute(
        """
        INSERT INTO quiz_questions
            (question, options_json, correct_option, explanation, topic, source,
             exam, subject, difficulty, question_type, source_type, pyq_year)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            record["question"],
            json.dumps(record["options"]),
            record["correct_option"],
            record["explanation"],
            record["topic"],
            record["source"],
            record["exam"],
            record["subject"],
            record["difficulty"],
            record["question_type"],
            record["source_type"],
            record["pyq_year"],
        ),
    )


def add_quiz_questions_bulk(
    records: List[Dict[str, object]],
    metadata: Dict[str, object],
    database_path: Path = DATABASE_PATH,
) -> List[int]:
    prepared = []
    for record in records:
        topic = str(record.get("topic", ""))
        subject = str(record.get("subject", metadata["subject"]))
        if subject == "All subjects":
            subject = _TOPIC_SUBJECTS.get(topic, "Miscellaneous")
        prepared.append(
            _prepare_quiz_question(
                str(record["question"]),
                list(record["options"]),
                int(record["correct_option"]),
                str(record.get("explanation", "")),
                topic,
                str(record.get("source", metadata.get("source", ""))),
                str(metadata["exam"]),
                subject,
                str(record.get("difficulty", metadata["difficulty"])),
                str(record.get("question_type", metadata["question_type"])),
                str(metadata["source_type"]),
                record.get("pyq_year", metadata.get("pyq_year")),
            )
        )
    if not prepared:
        raise ValueError("No quiz questions were provided.")

    initialize_store(database_path)
    with _connect(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = {
            _normalized_question_key(str(row["question"])): int(row["id"])
            for row in connection.execute(
                "SELECT id, question FROM quiz_questions"
            ).fetchall()
        }
        seen = set(existing)
        question_ids = []
        for record in prepared:
            question_key = _normalized_question_key(str(record["question"]))
            if question_key in seen:
                continue
            seen.add(question_key)
            cursor = _insert_quiz_question(connection, record)
            question_ids.append(int(cursor.lastrowid))
        return question_ids


def list_quiz_questions(database_path: Path = DATABASE_PATH) -> List[Dict[str, object]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            "SELECT * FROM quiz_questions ORDER BY created_at DESC, id DESC"
        ).fetchall()
    questions = []
    for row in rows:
        question = dict(row)
        question["options"] = json.loads(str(question.pop("options_json")))
        questions.append(question)
    return questions


def list_quiz_sources(
    source_type: str, database_path: Path = DATABASE_PATH
) -> List[str]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT DISTINCT source FROM quiz_questions
            WHERE source_type = ? AND source != ''
            ORDER BY source
            """,
            (source_type,),
        ).fetchall()
    return [str(row["source"]) for row in rows]


def select_quiz_questions(
    exam: str,
    subject: str,
    difficulty: str,
    question_type: str,
    source_type: str,
    count: int,
    year_start: Optional[int] = None,
    year_end: Optional[int] = None,
    source_detail: str = "",
    database_path: Path = DATABASE_PATH,
    topics: Optional[List[str]] = None,
) -> List[Dict[str, object]]:
    conditions = ["exam = ?"]
    values: List[object] = [exam]
    if source_type != "Combined":
        conditions.append("source_type = ?")
        values.append(source_type)
    if subject != "All subjects":
        conditions.append("subject = ?")
        values.append(subject)
    if difficulty != "Mixed":
        conditions.append("difficulty = ?")
        values.append(difficulty)
    if question_type != "Mixed":
        conditions.append("question_type = ?")
        values.append(question_type)
    if source_detail:
        conditions.append("source = ?")
        values.append(source_detail)
    if topics:
        topic_conditions = []
        topic_placeholders = ",".join("?" for _ in topics)
        topic_conditions.append("topic IN ({})".format(topic_placeholders))
        values.extend(topics)
        related_subjects = sorted(
            {_TOPIC_SUBJECTS[topic] for topic in topics if topic in _TOPIC_SUBJECTS}
        )
        if related_subjects:
            subject_placeholders = ",".join("?" for _ in related_subjects)
            topic_conditions.append(
                "subject IN ({})".format(subject_placeholders)
            )
            values.extend(related_subjects)
        conditions.append("(" + " OR ".join(topic_conditions) + ")")
    if source_type == "Combined" and year_start is not None:
        conditions.append("(source_type = 'AI-generated' OR pyq_year >= ?)")
        values.append(year_start)
    elif source_type != "AI-generated" and year_start is not None:
        conditions.append("pyq_year >= ?")
        values.append(year_start)
    if source_type == "Combined" and year_end is not None:
        conditions.append("(source_type = 'AI-generated' OR pyq_year <= ?)")
        values.append(year_end)
    elif source_type != "AI-generated" and year_end is not None:
        conditions.append("pyq_year <= ?")
        values.append(year_end)

    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT * FROM quiz_questions
            WHERE {}
            ORDER BY RANDOM()
            LIMIT ?
            """.format(" AND ".join(conditions)),
            values + [count],
        ).fetchall()
    questions = []
    for row in rows:
        question = dict(row)
        question["options"] = json.loads(str(question.pop("options_json")))
        questions.append(question)
    return questions


def get_quiz_questions_by_ids(
    question_ids: List[int], database_path: Path = DATABASE_PATH
) -> List[Dict[str, object]]:
    if not question_ids:
        return []
    placeholders = ",".join("?" for _ in question_ids)
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            "SELECT * FROM quiz_questions WHERE id IN ({})".format(placeholders),
            question_ids,
        ).fetchall()
    by_id = {}
    for row in rows:
        question = dict(row)
        question["options"] = json.loads(str(question.pop("options_json")))
        by_id[int(question["id"])] = question
    return [by_id[question_id] for question_id in question_ids if question_id in by_id]


def get_random_quiz_question(
    mistakes_only: bool = False, database_path: Path = DATABASE_PATH
) -> Optional[Dict[str, object]]:
    questions = list_quiz_questions(database_path)
    if mistakes_only:
        mistakes = {
            int(mistake["id"]) for mistake in list_mistakes(database_path)
        }
        questions = [
            question for question in questions if int(question["id"]) in mistakes
        ]
    return random.choice(questions) if questions else None


def save_quiz_attempt(
    question_id: int,
    selected_option: int,
    database_path: Path = DATABASE_PATH,
) -> bool:
    if selected_option not in range(4):
        raise ValueError("The selected option must be between 0 and 3.")
    initialize_store(database_path)
    with _connect(database_path) as connection:
        row = connection.execute(
            "SELECT correct_option FROM quiz_questions WHERE id = ?",
            (question_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Quiz question not found.")
        is_correct = selected_option == int(row["correct_option"])
        connection.execute(
            """
            INSERT INTO quiz_attempts (question_id, selected_option, is_correct)
            VALUES (?, ?, ?)
            """,
            (question_id, selected_option, int(is_correct)),
        )
    return is_correct


def save_quiz_run(
    questions: List[Dict[str, object]],
    selected_options: List[Optional[int]],
    settings: Dict[str, object],
    database_path: Path = DATABASE_PATH,
) -> Dict[str, object]:
    if not questions or len(questions) != len(selected_options):
        raise ValueError("Quiz responses do not match the quiz questions.")
    if any(option is not None and option not in range(4) for option in selected_options):
        raise ValueError("A quiz response contains an invalid option.")

    initialize_store(database_path)
    results = []
    with _connect(database_path) as connection:
        question_ids = [int(question["id"]) for question in questions]
        placeholders = ",".join("?" for _ in question_ids)
        stored_questions = connection.execute(
            "SELECT id, correct_option FROM quiz_questions WHERE id IN ({})".format(
                placeholders
            ),
            question_ids,
        ).fetchall()
        correct_by_id = {
            int(row["id"]): int(row["correct_option"]) for row in stored_questions
        }
        if len(correct_by_id) != len(set(question_ids)):
            raise ValueError("One or more quiz questions are no longer available.")

        correct_count = sum(
            1
            for question, selected in zip(questions, selected_options)
            if selected is not None
            and selected == correct_by_id[int(question["id"])]
        )
        cursor = connection.execute(
            """
            INSERT INTO quiz_runs
                (exam, subject, difficulty, question_type, source_type, source_detail,
                 pyq_year_start, pyq_year_end, timed, time_limit_minutes,
                 question_count, correct_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                settings["exam"],
                settings["subject"],
                settings["difficulty"],
                settings["question_type"],
                settings["source_type"],
                settings.get("source_detail", ""),
                settings.get("year_start"),
                settings.get("year_end"),
                int(bool(settings.get("timed"))),
                settings.get("time_limit_minutes"),
                len(questions),
                correct_count,
            ),
        )
        run_id = int(cursor.lastrowid)

        for position, (question, selected) in enumerate(
            zip(questions, selected_options), start=1
        ):
            question_id = int(question["id"])
            is_correct = (
                selected == correct_by_id[question_id]
                if selected is not None
                else None
            )
            connection.execute(
                """
                INSERT INTO quiz_run_questions
                    (run_id, question_id, position, selected_option, is_correct)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, question_id, position, selected, is_correct),
            )
            if selected is not None:
                connection.execute(
                    """
                    INSERT INTO quiz_attempts
                        (question_id, selected_option, is_correct, run_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (question_id, selected, int(bool(is_correct)), run_id),
                )
            results.append(
                {
                    "question": question,
                    "selected_option": selected,
                    "is_correct": is_correct,
                }
            )

    return {
        "run_id": run_id,
        "correct": correct_count,
        "total": len(questions),
        "answered": sum(option is not None for option in selected_options),
        "skipped": sum(option is None for option in selected_options),
        "percentage": correct_count / len(questions) * 100,
        "results": results,
    }


def list_mistakes(database_path: Path = DATABASE_PATH) -> List[Dict[str, object]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT q.id, q.question, q.options_json, q.correct_option,
                   q.explanation, q.topic, q.source, q.source_type, q.exam,
                   q.subject, q.difficulty, q.question_type, q.pyq_year
            FROM quiz_questions q
            WHERE EXISTS (
                SELECT 1
                FROM quiz_attempts mistake
                WHERE mistake.question_id = q.id
                  AND mistake.is_correct = 0
            )
            ORDER BY (
                SELECT MAX(mistake.id)
                FROM quiz_attempts mistake
                WHERE mistake.question_id = q.id
                  AND mistake.is_correct = 0
            ) DESC
            """
        ).fetchall()
    mistakes = []
    for row in rows:
        mistake = dict(row)
        mistake["options"] = json.loads(str(mistake.pop("options_json")))
        mistakes.append(mistake)
    return mistakes


def daily_performance(
    start_date: date, database_path: Path = DATABASE_PATH
) -> Dict[str, Dict[str, int]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT date(attempted_at) AS day, COUNT(*) AS total,
                   SUM(is_correct) AS correct
            FROM quiz_attempts
            WHERE date(attempted_at) >= ?
            GROUP BY date(attempted_at)
            """,
            (start_date.isoformat(),),
        ).fetchall()
    return {
        str(row["day"]): {
            "total": int(row["total"]),
            "correct": int(row["correct"] or 0),
        }
        for row in rows
    }


def memory_heatmap_data(database_path: Path = DATABASE_PATH) -> List[Dict[str, object]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT q.subject, q.topic, a.id AS attempt_id, a.is_correct
            FROM quiz_questions q
            LEFT JOIN quiz_attempts a ON a.question_id = q.id
            ORDER BY q.subject COLLATE NOCASE, q.topic COLLATE NOCASE, a.id
            """
        ).fetchall()

    topic_labels: Dict[Tuple[str, str], Tuple[str, str]] = {}
    topic_outcomes: Dict[Tuple[str, str], List[bool]] = {}
    for row in rows:
        subject = str(row["subject"]).strip() or "Miscellaneous"
        topic = str(row["topic"]).strip() or "Other / untagged"
        key = (subject.casefold(), topic.casefold())
        topic_labels.setdefault(key, (subject, topic))
        if row["attempt_id"] is not None:
            topic_outcomes.setdefault(key, []).append(bool(row["is_correct"]))

    results = []
    for key, (subject, topic) in topic_labels.items():
        outcomes = topic_outcomes.get(key, [])
        if not outcomes:
            status = "Not assessed"
            mastery = None
            overall_accuracy = None
            recent_accuracy = None
        else:
            overall_accuracy = sum(outcomes) / len(outcomes) * 100
            recent_outcomes = outcomes[-5:]
            recent_accuracy = sum(recent_outcomes) / len(recent_outcomes) * 100
            mastery = overall_accuracy * 0.6 + recent_accuracy * 0.4
            if (
                len(outcomes) >= 3
                and overall_accuracy >= 80
                and recent_accuracy >= 80
            ):
                status = "Strong"
            elif len(outcomes) >= 2 and mastery < 50:
                status = "Weak"
            else:
                status = "Average"

        results.append(
            {
                "subject": subject,
                "topic": topic,
                "status": status,
                "mastery": round(mastery, 1) if mastery is not None else None,
                "overall_accuracy": (
                    round(overall_accuracy, 1)
                    if overall_accuracy is not None
                    else None
                ),
                "recent_accuracy": (
                    round(recent_accuracy, 1)
                    if recent_accuracy is not None
                    else None
                ),
                "attempts": len(outcomes),
            }
        )
    return sorted(
        results,
        key=lambda item: (
            str(item["subject"]).casefold(),
            str(item["topic"]).casefold(),
        ),
    )


def topic_accuracy(
    run_id: Optional[int] = None, database_path: Path = DATABASE_PATH
) -> List[Dict[str, object]]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        if run_id is None:
            rows = connection.execute(
                """
                SELECT COALESCE(NULLIF(q.topic, ''), q.subject) AS topic,
                       COUNT(*) AS total, SUM(a.is_correct) AS correct
                FROM quiz_attempts a
                JOIN quiz_questions q ON q.id = a.question_id
                GROUP BY COALESCE(NULLIF(q.topic, ''), q.subject)
                ORDER BY topic
                """
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT COALESCE(NULLIF(q.topic, ''), q.subject) AS topic,
                       COUNT(*) AS total,
                       SUM(CASE WHEN rq.is_correct = 1 THEN 1 ELSE 0 END) AS correct
                FROM quiz_run_questions rq
                JOIN quiz_questions q ON q.id = rq.question_id
                WHERE rq.run_id = ?
                GROUP BY COALESCE(NULLIF(q.topic, ''), q.subject)
                ORDER BY topic
                """,
                (run_id,),
            ).fetchall()
    return [
        {
            "topic": str(row["topic"]),
            "total": int(row["total"]),
            "correct": int(row["correct"] or 0),
            "accuracy": int(row["correct"] or 0) / int(row["total"]) * 100,
        }
        for row in rows
    ]


def overall_analytics(database_path: Path = DATABASE_PATH) -> Dict[str, object]:
    initialize_store(database_path)
    with _connect(database_path) as connection:
        run = connection.execute(
            """
            SELECT COUNT(*) AS runs, AVG(100.0 * correct_count / question_count) AS avg_score
            FROM quiz_runs
            """
        ).fetchone()
        attempts = connection.execute(
            """
            SELECT COUNT(*) AS total, SUM(is_correct) AS correct
            FROM quiz_attempts
            """
        ).fetchone()
    total_answers = int(attempts["total"] or 0)
    correct_answers = int(attempts["correct"] or 0)
    return {
        "runs": int(run["runs"]),
        "average_score": float(run["avg_score"] or 0),
        "answers": total_answers,
        "correct": correct_answers,
        "accuracy": correct_answers / total_answers * 100 if total_answers else 0,
    }

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List


PROJECT_DIR = Path(__file__).resolve().parent.parent
PAPERS = {"GS1", "GS2", "GS3", "GS4"}
SOURCE_TYPES = {"PYQ", "AI-generated practice"}


def load_records(input_path: Path) -> List[Dict[str, object]]:
    try:
        records = json.loads(input_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read question-bank JSON: {input_path}") from exc

    if not isinstance(records, list) or not records:
        raise ValueError("The question-bank file must contain a non-empty JSON list.")

    validated = []
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise ValueError(f"Question-bank record {index} must be a JSON object.")

        paper = record.get("paper")
        question = record.get("question")
        topic = record.get("topic")
        source_type = record.get("source_type")
        if paper not in PAPERS:
            raise ValueError(f"Question-bank record {index} has an unsupported paper.")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"Question-bank record {index} has no question text.")
        if not isinstance(topic, str) or not topic.strip():
            raise ValueError(f"Question-bank record {index} has no topic.")
        if source_type not in SOURCE_TYPES:
            raise ValueError(f"Question-bank record {index} has an unsupported source.")

        try:
            marks = float(record["marks"])
            word_limit = int(record["word_limit"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"Question-bank record {index} has invalid marks or word limit."
            ) from exc
        if marks <= 0 or word_limit <= 0:
            raise ValueError(
                f"Question-bank record {index} must have positive marks and word limit."
            )

        source = record.get("source", "")
        directive = record.get("directive", "")
        if not isinstance(source, str) or not isinstance(directive, str):
            raise ValueError(
                f"Question-bank record {index} has invalid source metadata."
            )

        validated.append(
            {
                "paper": paper,
                "question": question.strip(),
                "topic": topic.strip(),
                "marks": marks,
                "word_limit": word_limit,
                "difficulty": record.get("difficulty", "Moderate"),
                "directive": directive.strip(),
                "source_type": source_type,
                "source": source.strip(),
            }
        )
    return validated


def import_records(records: List[Dict[str, object]]) -> None:
    from django.db import transaction
    from questions.models import Question, Subject, Topic

    with transaction.atomic():
        for record in records:
            subject, _ = Subject.objects.get_or_create(name=record["paper"])
            topic, _ = Topic.objects.get_or_create(
                subject=subject, name=record["topic"]
            )
            Question.objects.update_or_create(
                subject=subject,
                topic=topic,
                question_text=record["question"],
                marks=record["marks"],
                source=record["source"],
                defaults={
                    "difficulty": (
                        "Hard" if record["difficulty"] == "Hard" else "Medium"
                    ),
                    "directive": record["directive"],
                    "word_limit": record["word_limit"],
                    "demands": [],
                    "dimensions": [record["topic"]],
                },
            )


def main():
    parser = argparse.ArgumentParser(
        description="Import the UPSC Mains question-bank JSON into Django."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=PROJECT_DIR / "upsc_mains_question_bank.json",
        help="Path to the validated question-bank JSON file.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the question-bank file without connecting to the database.",
    )
    args = parser.parse_args()

    records = load_records(args.input)
    summary = {
        "total": len(records),
        "pyq": sum(record["source_type"] == "PYQ" for record in records),
        "ai_generated": sum(
            record["source_type"] == "AI-generated practice" for record in records
        ),
        "by_paper": {
            paper: sum(record["paper"] == paper for record in records)
            for paper in sorted(PAPERS)
        },
    }

    if args.dry_run:
        print(json.dumps(summary, indent=2))
        return

    sys.path.insert(0, str(PROJECT_DIR / "backend"))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    import django

    django.setup()
    import_records(records)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

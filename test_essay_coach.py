import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from ai.essay_coach import evaluate_upsc_essay, transcribe_handwritten_essay


def _response(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _image_bytes():
    buffer = BytesIO()
    Image.new("RGB", (20, 20), color="white").save(buffer, format="PNG")
    return buffer.getvalue()


class EssayCoachTests(unittest.TestCase):
    def test_handwritten_transcription_sends_all_pages_to_vision_model(self):
        create = Mock(return_value=_response("First paragraph.\n\nSecond page."))
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=create)
            )
        )

        with patch("ai.essay_coach._get_client", return_value=client):
            transcript = transcribe_handwritten_essay(
                [
                    {"name": "page-1.png", "bytes": _image_bytes()},
                    {"name": "page-2.png", "bytes": _image_bytes()},
                ]
            )

        self.assertIn("Second page", transcript)
        request = create.call_args.kwargs
        self.assertEqual(request["model"], "qwen/qwen3.8-27b")
        content = request["messages"][1]["content"]
        self.assertEqual(
            sum(part["type"] == "image_url" for part in content), 2
        )

    def test_long_handwritten_essays_are_transcribed_in_ordered_image_batches(self):
        create = Mock(
            side_effect=[
                _response("Pages one to three."),
                _response("Pages four to six."),
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=create)
            )
        )

        with patch("ai.essay_coach._get_client", return_value=client):
            transcript = transcribe_handwritten_essay(
                [{"name": f"page-{n}.png", "bytes": _image_bytes()} for n in range(1, 7)]
            )

        self.assertEqual(
            transcript, "Pages one to three.\n\nPages four to six."
        )
        self.assertEqual(create.call_count, 2)
        first_page_count = sum(
            part["type"] == "image_url"
            for part in create.call_args_list[0].kwargs["messages"][1]["content"]
        )
        second_page_count = sum(
            part["type"] == "image_url"
            for part in create.call_args_list[1].kwargs["messages"][1]["content"]
        )
        self.assertEqual((first_page_count, second_page_count), (3, 3))

    def test_essay_evaluation_returns_score_and_actual_word_count(self):
        report = {
            "score": 80,
            "max_score": 125,
            "word_count": 0,
            "overall_feedback": "A coherent argument.",
            "strengths": ["Relevant examples"],
            "weaknesses": ["Limited counterargument"],
            "improvements": ["Develop the counterargument"],
            "dimension_scores": {},
        }
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=Mock(return_value=_response(json.dumps(report)))
                )
            )
        )

        with patch("ai.essay_coach._get_client", return_value=client):
            result = evaluate_upsc_essay(
                "Education and social change",
                "Education can expand opportunity. Public institutions matter.",
            )

        self.assertEqual(result["score"], 80)
        self.assertEqual(result["max_score"], 125)
        self.assertEqual(result["word_count"], 7)

    def test_evaluation_rejects_out_of_range_model_score(self):
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=Mock(
                        return_value=_response(
                            json.dumps({"score": 126, "max_score": 125})
                        )
                    )
                )
            )
        )

        with patch("ai.essay_coach._get_client", return_value=client):
            with self.assertRaisesRegex(ValueError, "invalid score"):
                evaluate_upsc_essay("A topic", "An essay.")


if __name__ == "__main__":
    unittest.main()

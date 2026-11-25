
import unittest

from court_transcription.gemini_service import GeminiService


class GeminiServiceTests(unittest.TestCase):

    def setUp(self):
        self.service = GeminiService()

    def test_initialization_marks_gateway_as_not_configured(self):
        self.assertFalse(self.service.gateway_configured)

    def test_generate_content_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError) as context:
            self.service.generate_content("test prompt")

        self.assertIn(
            "not configured",
            str(context.exception).lower(),
        )

    def test_submit_batch_job_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError) as context:
            self.service.submit_batch_job(
                "gs://input-bucket/input.jsonl",
                "gs://output-bucket/results/",
            )

        self.assertIn(
            "not configured",
            str(context.exception).lower(),
        )

    def test_get_batch_job_raises_not_implemented(self):
        with self.assertRaises(NotImplementedError) as context:
            self.service.get_batch_job("batch-jobs/test-123")

        self.assertIn(
            "not configured",
            str(context.exception).lower(),
        )


if __name__ == "__main__":
    unittest.main()

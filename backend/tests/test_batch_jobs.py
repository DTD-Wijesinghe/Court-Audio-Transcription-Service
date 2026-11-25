
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from google.genai.types import JobState

from court_transcription.batch_jobs import (
    build_transcription_jsonl,
    is_frequency_penalty_validation_error,
    wait_for_batch_job,
)
from court_transcription.config import (
    TRANSCRIPTION_MAX_OUTPUT_TOKENS,
    TRANSCRIPTION_TOP_P,
)
from court_transcription.prompts import TRANSCRIPTION_SYSTEM_INSTRUCTION


class TranscriptionBatchJsonlTests(unittest.TestCase):

    def _build_single_entry(self) -> dict:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jsonl")
        tmp.close()
        path = Path(tmp.name)

        try:
            entries = build_transcription_jsonl(
                ["gs://input-bucket/uploads/manual/full_hearing.flac"],
                str(path),
                quality="accurate",
            )
            self.assertEqual(entries, 1)
            return json.loads(path.read_text(encoding="utf-8").strip())
        finally:
            path.unlink(missing_ok=True)

    def test_transcription_jsonl_uses_literal_system_instruction_and_deterministic_config(self):
        entry = self._build_single_entry()
        request = entry["request"]

        self.assertEqual(
            request["systemInstruction"]["parts"][0]["text"],
            TRANSCRIPTION_SYSTEM_INSTRUCTION.strip(),
        )
        self.assertEqual(
            request["generationConfig"],
            {
                "temperature": 0.0,
                "topP": TRANSCRIPTION_TOP_P,
                "maxOutputTokens": TRANSCRIPTION_MAX_OUTPUT_TOKENS,
            },
        )

        user_parts = request["contents"][0]["parts"]

        self.assertEqual(
            user_parts[0]["fileData"]["fileUri"],
            "gs://input-bucket/uploads/manual/full_hearing.flac",
        )
        self.assertIn("WHOLE AUDIO RULES", user_parts[1]["text"])
        self.assertNotIn("CHUNKED AUDIO RULES", user_parts[1]["text"])

    def test_transcription_jsonl_uses_chunk_prompt_for_chunk_uri(self):
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".jsonl")
        tmp.close()
        path = Path(tmp.name)

        try:
            entries = build_transcription_jsonl(
                [
                    "gs://input-bucket/uploads/manual/hearing/"
                    "chunk_001_of_002_000000-000600.flac"
                ],
                str(path),
                quality="accurate",
            )
            self.assertEqual(entries, 1)
            entry = json.loads(path.read_text(encoding="utf-8").strip())
        finally:
            path.unlink(missing_ok=True)

        user_prompt = entry["request"]["contents"][0]["parts"][1]["text"]

        self.assertIn("CHUNKED AUDIO RULES", user_prompt)
        self.assertNotIn("WHOLE AUDIO RULES", user_prompt)

    def test_frequency_penalty_validation_error_detector(self):
        self.assertTrue(
            is_frequency_penalty_validation_error(
                ValueError("Invalid field frequencyPenalty for Gemini 3.6 Flash")
            )
        )
        self.assertFalse(
            is_frequency_penalty_validation_error(
                ValueError("model not found")
            )
        )


class BatchJobPollingRetryTests(unittest.TestCase):

    @patch("court_transcription.batch_jobs.time.sleep")
    def test_polling_retries_after_temporary_network_error(self, mock_sleep):
        initial_job = MagicMock()
        initial_job.name = "batch-jobs/test-job"
        initial_job.state = JobState.JOB_STATE_RUNNING

        completed_job = MagicMock()
        completed_job.name = initial_job.name
        completed_job.state = JobState.JOB_STATE_SUCCEEDED

        client = MagicMock()
        client.batches.get.side_effect = [
            RuntimeError("Temporary network error"),
            completed_job,
        ]

        success, result = wait_for_batch_job(initial_job, client)

        self.assertTrue(success)
        self.assertIs(result, completed_job)
        self.assertEqual(client.batches.get.call_count, 2)

        self.assertEqual(
            [call.args[0] for call in mock_sleep.call_args_list],
            [30, 10],
        )

    @patch("court_transcription.batch_jobs.time.sleep")
    def test_polling_raises_after_five_failed_attempts(self, mock_sleep):
        job = MagicMock()
        job.name = "batch-jobs/test-job"
        job.state = JobState.JOB_STATE_RUNNING

        client = MagicMock()
        client.batches.get.side_effect = RuntimeError("Network unavailable")

        with self.assertRaisesRegex(RuntimeError, "Network unavailable"):
            wait_for_batch_job(job, client)

        self.assertEqual(client.batches.get.call_count, 5)

        self.assertEqual(
            [call.args[0] for call in mock_sleep.call_args_list],
            [30, 10, 20, 30, 40],
        )

    @patch("court_transcription.batch_jobs.time.sleep")
    def test_polling_returns_success_when_job_already_completed(self, mock_sleep):
        job = MagicMock()
        job.name = "batch-jobs/test-job"
        job.state = JobState.JOB_STATE_SUCCEEDED

        client = MagicMock()

        success, result = wait_for_batch_job(job, client)

        self.assertTrue(success)
        self.assertIs(result, job)
        client.batches.get.assert_not_called()
        mock_sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()

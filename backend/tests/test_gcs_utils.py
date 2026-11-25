
import json
import unittest
from unittest.mock import MagicMock, patch

from court_transcription.gcs_utils import download_and_parse_results


class GCSResultValidationTests(unittest.TestCase):

    def _run_parser(self, lines):
        blob = MagicMock()
        blob.name = "batch_outputs/result.jsonl"

        blob.download_as_text.return_value = "\n".join(
            json.dumps(line) if isinstance(line, (dict, list)) else line
            for line in lines
        )

        bucket = MagicMock()
        bucket.list_blobs.return_value = [blob]

        with patch(
            "court_transcription.gcs_utils.storage.Client"
        ) as client_factory:
            client_factory.return_value.bucket.return_value = bucket

            return download_and_parse_results(
                "gs://test-bucket/batch_outputs/"
            )

    def test_valid_response_returns_text_and_usage(self):
        results = self._run_parser([
            {
                "id": "request-1",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Court transcript"}
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 10,
                        "candidatesTokenCount": 5,
                        "totalTokenCount": 15,
                    },
                },
            }
        ])

        self.assertEqual(
            results["request-1"],
            "Court transcript"
        )
        self.assertIn("request-1__usage", results)
        self.assertEqual(
            results["request-1__usage"]["total"],
            15
        )

    def test_invalid_json_line_is_skipped(self):
        results = self._run_parser([
            "{invalid json"
        ])

        self.assertEqual(results, {})

    def test_missing_request_id_is_skipped(self):
        results = self._run_parser([
            {
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Transcript"}
                                ]
                            }
                        }
                    ]
                },
            }
        ])

        self.assertEqual(results, {})

    def test_empty_request_id_is_skipped(self):
        results = self._run_parser([
            {
                "id": "   ",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Transcript"}
                                ]
                            }
                        }
                    ]
                },
            }
        ])

        self.assertEqual(results, {})

    def test_missing_candidates_does_not_return_transcript(self):
        results = self._run_parser([
            {
                "id": "request-2",
                "status": "OK",
                "response": {
                    "candidates": []
                },
            }
        ])

        self.assertNotIn("request-2", results)

    def test_malformed_candidate_is_skipped(self):
        results = self._run_parser([
            {
                "id": "request-3",
                "status": "OK",
                "response": {
                    "candidates": ["invalid candidate"]
                },
            }
        ])

        self.assertNotIn("request-3", results)

    def test_empty_text_does_not_return_transcript(self):
        results = self._run_parser([
            {
                "id": "request-4",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": ""}
                                ]
                            }
                        }
                    ]
                },
            }
        ])

        self.assertNotIn("request-4", results)

    def test_whitespace_text_does_not_return_transcript(self):
        results = self._run_parser([
            {
                "id": "request-5",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "   "}
                                ]
                            }
                        }
                    ]
                },
            }
        ])

        self.assertNotIn("request-5", results)

    def test_missing_usage_metadata_preserves_text(self):
        results = self._run_parser([
            {
                "id": "request-6",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Valid transcript"}
                                ]
                            }
                        }
                    ]
                },
            }
        ])

        self.assertEqual(
            results["request-6"],
            "Valid transcript"
        )
        self.assertNotIn("request-6__usage", results)

    def test_invalid_usage_metadata_preserves_text(self):
        results = self._run_parser([
            {
                "id": "request-7",
                "status": "OK",
                "response": {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Valid transcript"}
                                ]
                            }
                        }
                    ],
                    "usageMetadata": "invalid usage metadata",
                },
            }
        ])

        self.assertEqual(
            results["request-7"],
            "Valid transcript"
        )

    def test_failed_request_is_skipped(self):
        results = self._run_parser([
            {
                "id": "request-8",
                "status": "ERROR",
                "response": {},
            }
        ])

        self.assertNotIn("request-8", results)

    def test_non_dictionary_json_record_is_skipped(self):
        results = self._run_parser([
            ["invalid", "record"]
        ])

        self.assertEqual(results, {})


if __name__ == "__main__":
    unittest.main()

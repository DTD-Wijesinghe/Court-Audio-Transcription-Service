
import json
import tempfile
import unittest
from pathlib import Path

from court_transcription.batch_jobs import (
    build_text_jsonl,
    build_proceeding_chunks_jsonl,
    build_translation_chunks_jsonl,
    build_transcript_audit_jsonl,
    build_transcript_repair_jsonl,
)
from court_transcription.prompts import (
    SUMMARY_PROMPT,
    TRANSLATION_PROMPT,
)


class Member2BatchJobTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.jsonl_path = Path(self.temp_dir.name) / "test.jsonl"

    def tearDown(self):
        self.temp_dir.cleanup()

    def read_entries(self):
        return [
            json.loads(line)
            for line in self.jsonl_path.read_text(
                encoding="utf-8"
            ).splitlines()
        ]

    def test_translation_and_summary_jsonl(self):
        transcripts = {
            "0|hearing|transcript": "Sample court transcript"
        }

        build_text_jsonl(
            ["gs://test-bucket/hearing.wav"],
            transcripts,
            ["si", "ta", "en"],
            True,
            str(self.jsonl_path),
        )

        entries = self.read_entries()

        self.assertEqual(len(entries), 4)

        request_ids = [entry["id"] for entry in entries]

        self.assertIn("0|hearing|translate_si", request_ids)
        self.assertIn("0|hearing|translate_ta", request_ids)
        self.assertIn("0|hearing|translate_en", request_ids)
        self.assertIn("0|hearing|summary", request_ids)

        for entry in entries:
            self.assertIn(
                "Sample court transcript",
                entry["request"]["contents"][0]["parts"][0]["text"],
            )

    def test_translation_skips_missing_transcript(self):
        build_text_jsonl(
            ["gs://test-bucket/hearing.wav"],
            {},
            ["si"],
            True,
            str(self.jsonl_path),
        )

        self.assertEqual(self.read_entries(), [])

    def test_proceeding_chunks_jsonl(self):
        chunks = [
            "First transcript section",
            "Second transcript section",
        ]

        count = build_proceeding_chunks_jsonl(
            chunks,
            str(self.jsonl_path),
        )

        entries = self.read_entries()

        self.assertEqual(count, 2)
        self.assertEqual(len(entries), 2)
        self.assertEqual(
            entries[0]["id"],
            "proceeding_chunk_0",
        )
        self.assertEqual(
            entries[1]["id"],
            "proceeding_chunk_1",
        )

        self.assertIn(
            SUMMARY_PROMPT.strip(),
            entries[0]["request"]["contents"][0]["parts"][0]["text"],
        )

    def test_translation_chunks_jsonl(self):
        lang_chunks = {
            "si": ["Sinhala chunk"],
            "ta": ["Tamil chunk"],
            "en": ["English chunk"],
        }

        count = build_translation_chunks_jsonl(
            lang_chunks,
            str(self.jsonl_path),
        )

        entries = self.read_entries()

        self.assertEqual(count, 3)
        self.assertEqual(len(entries), 3)

        request_ids = [entry["id"] for entry in entries]

        self.assertIn("translation_chunk_0_si", request_ids)
        self.assertIn("translation_chunk_0_ta", request_ids)
        self.assertIn("translation_chunk_0_en", request_ids)

        for entry in entries:
            self.assertTrue(
                entry["request"]["contents"][0]["parts"][0]["text"]
            )

    def test_transcript_audit_jsonl(self):
        audio_uris = [
            "gs://test-bucket/hearing.wav"
        ]

        transcripts = {
            "0|hearing|transcript": "Draft court transcript"
        }

        count = build_transcript_audit_jsonl(
            audio_uris,
            transcripts,
            str(self.jsonl_path),
        )

        entries = self.read_entries()

        self.assertEqual(count, 1)
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["id"],
            "0|hearing|transcript",
        )

        parts = entries[0]["request"]["contents"][0]["parts"]

        self.assertEqual(
            parts[0]["fileData"]["fileUri"],
            audio_uris[0],
        )

        self.assertTrue(parts[1]["text"])

    def test_transcript_audit_skips_missing_transcript(self):
        count = build_transcript_audit_jsonl(
            ["gs://test-bucket/hearing.wav"],
            {},
            str(self.jsonl_path),
        )

        self.assertEqual(count, 0)
        self.assertEqual(self.read_entries(), [])

    def test_transcript_repair_jsonl(self):
        repair_items = [
            (
                0,
                "gs://test-bucket/hearing.wav",
                "Draft transcript with repeated words",
            )
        ]

        count = build_transcript_repair_jsonl(
            repair_items,
            str(self.jsonl_path),
        )

        entries = self.read_entries()

        self.assertEqual(count, 1)
        self.assertEqual(len(entries), 1)
        self.assertEqual(
            entries[0]["id"],
            "0|hearing|transcript",
        )

        parts = entries[0]["request"]["contents"][0]["parts"]

        self.assertEqual(
            parts[0]["fileData"]["fileUri"],
            "gs://test-bucket/hearing.wav",
        )

        self.assertTrue(parts[1]["text"])

    def test_transcript_repair_skips_empty_transcript(self):
        count = build_transcript_repair_jsonl(
            [
                (
                    0,
                    "gs://test-bucket/hearing.wav",
                    "   ",
                )
            ],
            str(self.jsonl_path),
        )

        self.assertEqual(count, 0)
        self.assertEqual(self.read_entries(), [])


if __name__ == "__main__":
    unittest.main()


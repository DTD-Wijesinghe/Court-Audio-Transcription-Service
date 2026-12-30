import unittest
from unittest.mock import MagicMock, patch

from court_transcription import gcs_utils


class GCSUtilsTests(unittest.TestCase):

    @patch("court_transcription.gcs_utils.GCS_UPLOAD_TIMEOUT", "120")
    @patch("court_transcription.gcs_utils.GCS_UPLOAD_CHUNK_SIZE_MB", "2")
    @patch("court_transcription.gcs_utils.storage.Client")
    def test_upload_to_gcs_uses_configured_chunk_size_and_timeout(self, client_factory):
        client = client_factory.return_value
        bucket = client.bucket.return_value
        blob = bucket.blob.return_value

        uri = gcs_utils.upload_to_gcs(
            "sample.wav",
            "court-audio-bucket",
            "uploads/sample.wav",
        )

        client.bucket.assert_called_once_with("court-audio-bucket")
        bucket.blob.assert_called_once_with("uploads/sample.wav")
        self.assertEqual(blob.chunk_size, 2 * 1024 * 1024)
        blob.upload_from_filename.assert_called_once_with(
            "sample.wav",
            timeout=120,
        )
        self.assertEqual(
            uri,
            "gs://court-audio-bucket/uploads/sample.wav",
        )

    @patch("court_transcription.gcs_utils.storage.Client")
    def test_list_audio_files_filters_unsupported_extensions(self, client_factory):
        client = client_factory.return_value
        bucket = client.bucket.return_value

        bucket.list_blobs.return_value = [
            MagicMock(name="audio.wav"),
            MagicMock(name="document.pdf"),
        ]
        bucket.list_blobs.return_value[0].name = "uploads/audio.wav"
        bucket.list_blobs.return_value[1].name = "uploads/document.pdf"

        result = gcs_utils.list_audio_files_in_bucket(
            "court-audio-bucket",
            "uploads",
        )

        bucket.list_blobs.assert_called_once_with(prefix="uploads")
        self.assertEqual(
            result,
            ["gs://court-audio-bucket/uploads/audio.wav"],
        )

    @patch("court_transcription.gcs_utils.storage.Client")
    def test_download_and_parse_results_extracts_transcription(self, client_factory):
        client = client_factory.return_value
        bucket = client.bucket.return_value
        blob = MagicMock()
        blob.name = "results/output.jsonl"
        blob.download_as_text.return_value = (
            '{"id":"request-001","status":"OK",'
            '"response":{"candidates":[{"content":{"parts":'
            '[{"text":"Court transcription result"}]}}]}}'
        )
        bucket.list_blobs.return_value = [blob]

        result = gcs_utils.download_and_parse_results(
            "gs://court-audio-bucket/results"
        )

        client.bucket.assert_called_once_with("court-audio-bucket")
        self.assertEqual(
            result["request-001"],
            "Court transcription result",
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from court_transcription.media_security import (
    MediaSecurityError,
    detect_magic_signature,
    probe_audio_metadata,
    run_restricted_media_command,
    validate_quarantined_audio,
    validate_safe_filename,
)


def test_validate_safe_filename_accepts_valid_audio_names():
    assert validate_safe_filename("case_101.wav") == "case_101.wav"
    assert validate_safe_filename("hearing-2026.mp3") == "hearing-2026.mp3"


@pytest.mark.parametrize(
    "bad_name",
    [
        "../../etc/passwd.wav",
        "subdir/audio.wav",
        "audio\\file.mp3",
        "malware.exe",
        "script.wav.sh",
        "audio\x00.wav",
        ".hidden.wav",
        "",
    ],
)
def test_validate_safe_filename_rejects_malicious_names(bad_name: str):
    with pytest.raises(MediaSecurityError):
        validate_safe_filename(bad_name)


def test_detect_magic_signature_accepts_valid_wav(tmp_path: Path):
    wav_file = tmp_path / "sample.wav"
    wav_file.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")
    assert detect_magic_signature(wav_file) == "wav"


def test_detect_magic_signature_rejects_renamed_executable(tmp_path: Path):
    fake_wav = tmp_path / "fake.wav"
    fake_wav.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00")
    with pytest.raises(MediaSecurityError, match="Executable"):
        detect_magic_signature(fake_wav)


def test_detect_magic_signature_rejects_elf_and_text(tmp_path: Path):
    elf_file = tmp_path / "fake.mp3"
    elf_file.write_bytes(b"\x7fELF\x02\x01\x01\x00")
    with pytest.raises(MediaSecurityError, match="Executable"):
        detect_magic_signature(elf_file)

    text_file = tmp_path / "notes.wav"
    text_file.write_bytes(b"just plain text pretending to be audio")
    with pytest.raises(MediaSecurityError, match="signature"):
        detect_magic_signature(text_file)


def test_run_restricted_media_command_timeout():
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["ffmpeg"], timeout=1)):
        with pytest.raises(MediaSecurityError, match="timeout"):
            run_restricted_media_command(["ffmpeg", "-i", "in.wav"], timeout_seconds=1)


def test_probe_audio_metadata_rejects_oversized_duration(tmp_path: Path):
    wav_file = tmp_path / "long.wav"
    wav_file.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")

    fake_ffprobe_output = json.dumps(
        {
            "streams": [{"codec_name": "pcm_s16le", "sample_rate": "16000", "channels": 1}],
            "format": {"duration": str(10 * 3600), "size": "1000"},
        }
    )
    mock_proc = subprocess.CompletedProcess(args=["ffprobe"], returncode=0, stdout=fake_ffprobe_output, stderr="")

    with patch("shutil.which", return_value="/usr/bin/ffprobe"), patch(
        "court_transcription.media_security.run_restricted_media_command", return_value=mock_proc
    ):
        with pytest.raises(MediaSecurityError, match="duration"):
            probe_audio_metadata(wav_file)


def test_validate_quarantined_audio_success(tmp_path: Path):
    wav_file = tmp_path / "valid.wav"
    wav_file.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt ")

    fake_ffprobe_output = json.dumps(
        {
            "streams": [{"codec_name": "pcm_s16le", "sample_rate": "16000", "channels": 1}],
            "format": {"duration": "12.5", "size": "400000"},
        }
    )
    mock_proc = subprocess.CompletedProcess(args=["ffprobe"], returncode=0, stdout=fake_ffprobe_output, stderr="")

    with patch("shutil.which", side_effect=lambda tool: "/usr/bin/ffprobe" if tool == "ffprobe" else None), patch(
        "court_transcription.media_security.run_restricted_media_command", return_value=mock_proc
    ):
        result = validate_quarantined_audio(wav_file, "valid.wav", require_malware_scan=False)

    assert result.safe_filename == "valid.wav"
    assert result.detected_signature == "wav"
    assert result.codec_name == "pcm_s16le"
    assert result.duration_seconds == 12.5
    assert result.quarantine_status == "scan_skipped"
from __future__ import annotations

import json
import logging
import os
import re
try:
    import resource
except ImportError:  # Windows does not provide the POSIX 'resource' module
    resource = None  # type: ignore[assignment]
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Allowed magic byte signatures for court audio formats
MAGIC_SIGNATURES: Dict[str, List[Tuple[int, bytes]]] = {
    "wav": [(0, b"RIFF"), (8, b"WAVE")],
    "mp3_id3": [(0, b"ID3")],
    "mp3_sync_1": [(0, b"\xff\xfb")],
    "mp3_sync_2": [(0, b"\xff\xf3")],
    "mp3_sync_3": [(0, b"\xff\xf2")],
    "flac": [(0, b"fLaC")],
    "ogg": [(0, b"OggS")],
    "m4a_ftyp": [(4, b"ftyp")],
    "webm": [(0, b"\x1a\x45\xdf\xa3")],
}

ALLOWED_EXTENSIONS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".mp4", ".aac", ".webm"}
ALLOWED_CODECS = {
    "pcm_s16le",
    "pcm_s24le",
    "pcm_s32le",
    "pcm_f32le",
    "mp3",
    "flac",
    "aac",
    "vorbis",
    "opus",
}

DEFAULT_MAX_DURATION_SEC = int(os.getenv("MEDIA_MAX_DURATION_SECONDS", str(4 * 3600)))  # 4 hours
DEFAULT_MAX_FILE_BYTES = int(os.getenv("MEDIA_MAX_FILE_BYTES", str(1024 * 1024 * 1024)))  # 1 GB
DEFAULT_MAX_DECODED_BYTES = int(os.getenv("MEDIA_MAX_DECODED_BYTES", str(4 * 1024 * 1024 * 1024)))  # 4 GB
DEFAULT_MIN_SAMPLE_RATE = int(os.getenv("MEDIA_MIN_SAMPLE_RATE", "8000"))
DEFAULT_MAX_SAMPLE_RATE = int(os.getenv("MEDIA_MAX_SAMPLE_RATE", "192000"))
DEFAULT_MAX_CHANNELS = int(os.getenv("MEDIA_MAX_CHANNELS", "8"))
DEFAULT_FFMPEG_TIMEOUT_SEC = int(os.getenv("FFMPEG_TIMEOUT_SECONDS", "300"))
DEFAULT_FFMPEG_MEMORY_LIMIT_MB = int(os.getenv("FFMPEG_MEMORY_LIMIT_MB", "1024"))
DEFAULT_FFMPEG_CPU_LIMIT_SEC = int(os.getenv("FFMPEG_CPU_LIMIT_SECONDS", "240"))

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class MediaSecurityError(ValueError):
    """Raised when an uploaded media file fails security or integrity validation."""


@dataclass(frozen=True)
class MediaValidationResult:
    """Shared contract consumed by the transcription worker and pipeline."""

    safe_filename: str
    quarantine_status: str  # "clean" | "rejected" | "scan_skipped"
    detected_signature: str
    codec_name: str
    duration_seconds: float
    sample_rate: int
    channels: int
    file_size_bytes: int
    estimated_decoded_bytes: int
    scanner_note: str = ""
    raw_metadata: Dict[str, object] = field(default_factory=dict)


def validate_safe_filename(filename: str) -> str:
    """Reject path traversal, null bytes, hidden files, and unsafe extensions."""
    if not filename or "\x00" in filename:
        raise MediaSecurityError("Invalid filename.")

    if "/" in filename or "\\" in filename or ".." in filename:
        raise MediaSecurityError("Path traversal detected in filename.")

    base_name = Path(filename).name
    if not SAFE_FILENAME_RE.match(base_name):
        raise MediaSecurityError("Filename contains disallowed characters or length.")

    ext = Path(base_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise MediaSecurityError(f"Unsupported audio file extension: {ext or 'none'}")

    return base_name


def detect_magic_signature(file_path: Path) -> str:
    """Verify file magic bytes instead of trusting extension or declared MIME type."""
    if not file_path.exists() or not file_path.is_file():
        raise MediaSecurityError("Media file does not exist.")

    with file_path.open("rb") as fh:
        header = fh.read(32)

    if len(header) < 4:
        raise MediaSecurityError("File is too small to be a valid audio file.")

    # Explicitly reject common executable headers
    if header.startswith(b"MZ") or header.startswith(b"\x7fELF") or header.startswith(b"#!"):
        raise MediaSecurityError("Executable content detected; upload rejected.")

    for name, checks in MAGIC_SIGNATURES.items():
        if all(len(header) >= offset + len(sig) and header[offset : offset + len(sig)] == sig for offset, sig in checks):
            return name

    raise MediaSecurityError("File signature does not match any supported audio format.")


def scan_file_for_malware(file_path: Path, *, required: bool = False) -> Tuple[str, str]:
    """
    Hook for ClamAV (`clamscan`) quarantine scanning.
    If `required=True` and no scanner is installed, fails closed.
    """
    clamscan = shutil.which("clamscan")
    if not clamscan:
        if required:
            raise MediaSecurityError("Malware scanner is required but not available.")
        return "scan_skipped", "clamscan not installed; quarantine scanner documented for deployment"

    try:
        proc = subprocess.run(
            [clamscan, "--no-summary", str(file_path)],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaSecurityError("Malware scan timed out.") from exc

    if proc.returncode == 0:
        return "clean", "clamscan passed"
    if proc.returncode == 1:
        raise MediaSecurityError("Malware detected in uploaded file.")

    raise MediaSecurityError(f"Malware scan failed with exit code {proc.returncode}.")


def _build_resource_limiter(memory_mb: int, cpu_seconds: int):
    """Apply OS-level resource limits to FFmpeg/ffprobe child processes (Linux/POSIX)."""

    def _limit() -> None:
        def _limit() -> None:
        if os.name != "posix" or resource is None:
            return
        mem_bytes = memory_mb * 1024 * 1024
        try:
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        except (ValueError, OSError):
            pass
        try:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        except (ValueError, OSError):
            pass
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))
        except (ValueError, OSError):
            pass

    return _limit


def run_restricted_media_command(
    command: Sequence[str],
    *,
    timeout_seconds: int = DEFAULT_FFMPEG_TIMEOUT_SEC,
    memory_limit_mb: int = DEFAULT_FFMPEG_MEMORY_LIMIT_MB,
    cpu_limit_seconds: int = DEFAULT_FFMPEG_CPU_LIMIT_SEC,
) -> subprocess.CompletedProcess[str]:
    """Run ffprobe/ffmpeg with enforced timeout, CPU, memory, and process-count limits."""
    if not command:
        raise MediaSecurityError("Empty media command.")

    preexec = _build_resource_limiter(memory_limit_mb, cpu_limit_seconds) if os.name == "posix" else None
    try:
        return subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
            preexec_fn=preexec,
        )
    except subprocess.TimeoutExpired as exc:
        raise MediaSecurityError(f"Media processing exceeded timeout of {timeout_seconds}s.") from exc


def probe_audio_metadata(file_path: Path, *, timeout_seconds: int = 30) -> Dict[str, object]:
    """Inspect uploaded audio using ffprobe and enforce codec, duration, and stream limits."""
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise MediaSecurityError("ffprobe is not installed or unavailable in PATH.")

    cmd = [
        ffprobe,
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_name,sample_rate,channels:format=duration,size",
        "-of",
        "json",
        str(file_path),
    ]
    proc = run_restricted_media_command(cmd, timeout_seconds=timeout_seconds, memory_limit_mb=512, cpu_limit_seconds=25)
    if proc.returncode != 0:
        raise MediaSecurityError("ffprobe failed to parse audio file.")

    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise MediaSecurityError("ffprobe returned invalid JSON metadata.") from exc

    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    if not streams:
        raise MediaSecurityError("No valid audio stream found in file.")

    stream = streams[0]
    codec_name = str(stream.get("codec_name") or "").lower()
    if codec_name not in ALLOWED_CODECS:
        raise MediaSecurityError(f"Unsupported audio codec: {codec_name or 'unknown'}")

    try:
        duration = float(fmt.get("duration") or 0.0)
        sample_rate = int(stream.get("sample_rate") or 0)
        channels = int(stream.get("channels") or 0)
    except (TypeError, ValueError) as exc:
        raise MediaSecurityError("Invalid numeric metadata returned by ffprobe.") from exc

    if duration <= 0 or duration > DEFAULT_MAX_DURATION_SEC:
        raise MediaSecurityError(
            f"Audio duration ({duration:.2f}s) is outside allowed limit (0-{DEFAULT_MAX_DURATION_SEC}s)."
        )

    if sample_rate < DEFAULT_MIN_SAMPLE_RATE or sample_rate > DEFAULT_MAX_SAMPLE_RATE:
        raise MediaSecurityError(
            f"Audio sample rate ({sample_rate}Hz) is outside allowed limit "
            f"({DEFAULT_MIN_SAMPLE_RATE}-{DEFAULT_MAX_SAMPLE_RATE}Hz)."
        )

    if channels < 1 or channels > DEFAULT_MAX_CHANNELS:
        raise MediaSecurityError(f"Audio channel count ({channels}) exceeds limit ({DEFAULT_MAX_CHANNELS}).")

    # Estimate uncompressed 16-bit PCM size to guard against decompression bombs
    estimated_decoded_bytes = int(duration * sample_rate * channels * 2)
    if estimated_decoded_bytes > DEFAULT_MAX_DECODED_BYTES:
        raise MediaSecurityError("Estimated decoded audio size exceeds safety limit.")

    return {
        "codec_name": codec_name,
        "duration_seconds": duration,
        "sample_rate": sample_rate,
        "channels": channels,
        "estimated_decoded_bytes": estimated_decoded_bytes,
    }


def validate_quarantined_audio(
    file_path: Path,
    original_filename: str,
    *,
    require_malware_scan: bool = False,
) -> MediaValidationResult:
    """
    Full quarantine gate before audio enters FFmpeg chunking or Vertex AI.
    """
    safe_name = validate_safe_filename(original_filename)

    if not file_path.exists() or not file_path.is_file():
        raise MediaSecurityError("Quarantined media file not found.")

    file_size = file_path.stat().st_size
    if file_size <= 0 or file_size > DEFAULT_MAX_FILE_BYTES:
        raise MediaSecurityError(f"File size ({file_size} bytes) is outside allowed limit.")

    detected_sig = detect_magic_signature(file_path)
    scan_status, scan_note = scan_file_for_malware(file_path, required=require_malware_scan)
    metadata = probe_audio_metadata(file_path)

    return MediaValidationResult(
        safe_filename=safe_name,
        quarantine_status=scan_status,
        detected_signature=detected_sig,
        codec_name=str(metadata["codec_name"]),
        duration_seconds=float(metadata["duration_seconds"]),
        sample_rate=int(metadata["sample_rate"]),
        channels=int(metadata["channels"]),
        file_size_bytes=file_size,
        estimated_decoded_bytes=int(metadata["estimated_decoded_bytes"]),
        scanner_note=scan_note,
        raw_metadata=metadata,
    )
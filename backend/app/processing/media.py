"""FFmpeg / ffprobe wrappers. Every call runs the binary as a subprocess with a fixed argument list."""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.config import Settings
from app.processing.errors import ProcessingFailedError

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000  # what speech models expect: 16 kHz mono
# Peak level at or below which a recording is treated as silent (ffmpeg reports -91 dB for digital silence).
SILENCE_PEAK_DB = -60.0
# Quiet recordings are raised so their peak sits here; louder ones are left alone.
TARGET_PEAK_DB = -1.0
MIN_GAIN_DB = 1.0
MAX_GAIN_DB = 30.0

_MAX_VOLUME = re.compile(r"max_volume:\s*(-?[\d.]+|-inf) dB")
UNREADABLE = "The recording couldn't be read. It may be damaged or use an unsupported encoding."


@dataclass(frozen=True, slots=True)
class MediaInfo:
    duration: float  # seconds
    audio_streams: int
    format_name: str


async def _run(*args: str) -> tuple[int, str, str]:
    """Run a command to completion; returns (exit code, stdout, stderr)."""
    process = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, stdin=asyncio.subprocess.DEVNULL
    )
    try:
        stdout, stderr = await process.communicate()
    except BaseException:
        # Cancelled or interrupted (e.g. the pipeline's deadline): don't leave ffmpeg running.
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    return process.returncode or 0, stdout.decode(errors="replace"), stderr.decode(errors="replace")


def _has_content(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _tail(text: str, lines: int = 5) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


async def probe(path: Path, settings: Settings) -> MediaInfo:
    code, stdout, stderr = await _run(
        settings.ffprobe_binary, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)
    )
    if code != 0:
        raise ProcessingFailedError(UNREADABLE, f"ffprobe exited with {code}: {_tail(stderr)}")
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ProcessingFailedError(UNREADABLE, f"ffprobe returned invalid JSON: {exc}") from None

    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    durations = [_float(fmt.get("duration"))] + [_float(s.get("duration")) for s in audio]
    duration = max((d for d in durations if d is not None), default=0.0)
    return MediaInfo(duration=duration, audio_streams=len(audio), format_name=str(fmt.get("format_name", "")))


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


async def extract_audio(source: Path, target: Path, settings: Settings) -> None:
    """First audio track → 16 kHz mono 16-bit PCM WAV (drops any video)."""
    code, _, stderr = await _run(
        settings.ffmpeg_binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-c:a", "pcm_s16le", str(target),
    )  # fmt: skip
    if code != 0 or not await asyncio.to_thread(_has_content, target):
        raise ProcessingFailedError(
            "The audio couldn't be extracted from the recording. It may be damaged.",
            f"ffmpeg extract exited with {code}: {_tail(stderr)}",
        )


async def peak_db(path: Path, settings: Settings) -> float:
    """The loudest sample, in dBFS (0 = full scale)."""
    code, _, stderr = await _run(
        settings.ffmpeg_binary, "-nostdin", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"
    )
    match = _MAX_VOLUME.search(stderr)
    if code != 0 or match is None:
        raise ProcessingFailedError(UNREADABLE, f"ffmpeg volumedetect exited with {code}: {_tail(stderr)}")
    value = match.group(1)
    return float("-inf") if value == "-inf" else float(value)


async def apply_gain(source: Path, target: Path, gain_db: float, settings: Settings) -> None:
    code, _, stderr = await _run(
        settings.ffmpeg_binary, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(source), "-af", f"volume={gain_db:.2f}dB", "-ar", str(SAMPLE_RATE), "-ac", "1",
        "-c:a", "pcm_s16le", str(target),
    )  # fmt: skip
    if code != 0:
        raise RuntimeError(f"ffmpeg gain exited with {code}: {_tail(stderr)}")


def gain_for_peak(peak: float) -> float | None:
    """Gain (dB) that brings a quiet recording's peak to the target, or None if none is needed."""
    gain = TARGET_PEAK_DB - peak
    if gain < MIN_GAIN_DB:
        return None
    return min(gain, MAX_GAIN_DB)

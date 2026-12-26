"""Speech engines: transcription, alignment and diarization behind small interfaces.

The pipeline only talks to these protocols, so tests and CI use ``FakeSpeechEngine`` while
the worker uses WhisperX and pyannote (``app.processing.speech_models``, imported only when
needed). Engine methods are synchronous and CPU-bound; the pipeline runs them in a thread.
An optional stage that can't run raises ``StageSkippedError``.
"""

import importlib.util
import wave
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Protocol

from app.core.config import Settings
from app.processing.errors import ProcessingFailedError


@dataclass(frozen=True, slots=True)
class Word:
    text: str
    start: float | None = None  # seconds; None when the aligner can't place the word
    end: float | None = None
    confidence: float | None = None


@dataclass(frozen=True, slots=True)
class Segment:
    start: float
    end: float
    text: str
    confidence: float | None = None
    words: tuple[Word, ...] = ()
    speaker: str | None = None  # diarization label, e.g. "SPEAKER_00"


@dataclass(frozen=True, slots=True)
class Transcript:
    language: str
    segments: tuple[Segment, ...] = field(default_factory=tuple)


class SpeechEngine(Protocol):
    name: str

    def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
        """Speech → text segments. ``language`` None = detect."""
        ...

    def align(self, transcript: Transcript, audio: Path) -> Transcript:
        """Add word-level timestamps."""
        ...


class Diarizer(Protocol):
    name: str

    def diarize(self, transcript: Transcript, audio: Path, *, expected_speakers: int | None) -> Transcript:
        """Label each segment (and word) with a speaker."""
        ...


class FakeSpeechEngine:
    """Deterministic placeholder transcript, for tests and E2E runs without speech models.

    One segment per ``segment_seconds`` of audio, clearly marked as placeholder text.
    """

    name = "fake"

    def __init__(self, segment_seconds: float = 5.0) -> None:
        self.segment_seconds = segment_seconds

    def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
        with wave.open(str(audio), "rb") as wav:
            duration = wav.getnframes() / float(wav.getframerate())
        segments = []
        start, index = 0.0, 0
        while start < duration:
            end = min(start + self.segment_seconds, duration)
            segments.append(Segment(start=round(start, 3), end=round(end, 3), text=f"Placeholder segment {index + 1}."))
            start, index = end, index + 1
        return Transcript(language=language or "en", segments=tuple(segments))

    def align(self, transcript: Transcript, audio: Path) -> Transcript:
        aligned = []
        for segment in transcript.segments:
            tokens = segment.text.split()
            step = (segment.end - segment.start) / len(tokens)
            words = tuple(
                Word(
                    text=token,
                    start=round(segment.start + i * step, 3),
                    end=round(segment.start + (i + 1) * step, 3),
                    confidence=1.0,
                )
                for i, token in enumerate(tokens)
            )
            aligned.append(replace(segment, words=words, confidence=1.0))
        return replace(transcript, segments=tuple(aligned))


def model_language(requested: str | None, supported: Collection[str]) -> str | None:
    """The speech model's code for the meeting's requested language; None = detect it.

    The API accepts ISO 639 codes with an optional region (``en-US``) and three-letter codes, but
    Whisper knows only its own codes (mostly two-letter) and rejects anything else. The region is
    dropped; a language the model doesn't know fails the job with a reason instead of a crash.
    """
    if requested is None:
        return None
    code = requested.split("-", 1)[0].lower()
    if code not in supported:
        raise ProcessingFailedError(
            f"Speech recognition doesn't support the meeting's language ({requested}).",
            f"language {requested!r} is not supported by the speech model",
        )
    return code


def assign_speakers(transcript: Transcript, turns: Iterable[tuple[float, float, str]]) -> Transcript:
    """Label each segment with the speaker who talks most during it (nearest turn if none overlap).

    ``turns`` are (start, end, label) spans from a diarizer. Labels are renumbered by first
    appearance (SPEAKER_00 speaks first), so "Speaker 1" is whoever opens the meeting.
    """
    spans = [(start, end, label) for start, end, label in turns if end > start]
    if not spans or not transcript.segments:
        return transcript

    def nearest(time: float) -> str:
        return min(spans, key=lambda t: 0.0 if t[0] <= time <= t[1] else min(abs(time - t[0]), abs(time - t[1])))[2]

    renumbered: dict[str, str] = {}
    labelled = []
    for segment in transcript.segments:
        overlap: dict[str, float] = {}
        for start, end, label in spans:
            shared = min(end, segment.end) - max(start, segment.start)
            if shared > 0:
                overlap[label] = overlap.get(label, 0.0) + shared
        raw = max(overlap, key=overlap.__getitem__) if overlap else nearest((segment.start + segment.end) / 2)
        speaker = renumbered.setdefault(raw, f"SPEAKER_{len(renumbered):02d}")
        labelled.append(replace(segment, speaker=speaker))
    return replace(transcript, segments=tuple(labelled))


def get_speech_engine(settings: Settings) -> SpeechEngine:
    if settings.transcription_engine == "fake":
        return FakeSpeechEngine()
    if importlib.util.find_spec("whisperx") is None:
        raise ProcessingFailedError(
            "Speech recognition isn't available on this server.",
            "TRANSCRIPTION_ENGINE=whisperx but whisperx isn't installed: install requirements-worker-ml.txt",
        )
    from app.processing.speech_models import WhisperXEngine  # heavy and worker-only: import on first use

    return WhisperXEngine(settings)


def get_diarizer(settings: Settings) -> Diarizer | None:
    """None = skip speaker identification (fake engine, or no Hugging Face token configured)."""
    if settings.transcription_engine == "fake" or not settings.huggingface_token:
        return None
    from app.processing.speech_models import PyannoteDiarizer  # heavy and worker-only: import on first use

    return PyannoteDiarizer(settings)

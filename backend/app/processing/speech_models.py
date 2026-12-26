"""WhisperX speech recognition and alignment, pyannote speaker identification.

Only the transcription worker imports this module, and only when TRANSCRIPTION_ENGINE=whisperx.
torch, whisperx and pyannote come from requirements-worker-ml.txt and are imported inside the
methods, so the API image and the test suite never need them.

Models load on first use and stay cached for the life of the worker process. The worker runs
one job at a time (--concurrency=1), so there is one copy of each model. The first job after a
start downloads the weights into the Hugging Face cache (HF_HOME), which should be a volume.
"""

import logging
import math
import threading
import warnings
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from app.core.config import Settings
from app.processing.engines import Segment, Transcript, Word, assign_speakers, model_language
from app.processing.errors import StageSkippedError
from app.processing.media import SAMPLE_RATE

logger = logging.getLogger(__name__)

DIARIZATION_MODEL = "pyannote/speaker-diarization-community-1"
# Audio chunks transcribed together; larger is faster on a GPU and costs memory.
BATCH_SIZE = {"cpu": 8, "cuda": 16}

T = TypeVar("T")
_models: dict[tuple[str, ...], Any] = {}
_models_lock = threading.Lock()


def _cached(key: tuple[str, ...], load: Callable[[], T]) -> T:
    with _models_lock:
        if key not in _models:
            logger.info("Loading speech model", extra={"model": "/".join(key)})
            _models[key] = load()
        model: T = _models[key]
        return model


def load_waveform(path: Path) -> Any:
    """The normalized WAV (16 kHz mono 16-bit) as float32 samples in [-1, 1], as WhisperX expects."""
    import numpy as np

    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise ValueError(f"{path.name} is not 16 kHz mono 16-bit PCM")
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def _probability(avg_logprob: float | None) -> float | None:
    if avg_logprob is None:
        return None
    return round(min(1.0, max(0.0, math.exp(avg_logprob))), 4)


def _rounded(value: Any) -> float | None:
    return None if value is None else round(float(value), 3)


class WhisperXEngine:
    """faster-whisper transcription with VAD batching, then wav2vec2 word alignment."""

    name = "whisperx"

    def __init__(self, settings: Settings) -> None:
        self.model_name = settings.whisper_model
        self.device = settings.whisper_device
        self.compute_type = settings.whisper_compute_type

    def _asr(self) -> Any:
        import whisperx

        # No language at load time: one cached model serves every language, detected per file.
        return _cached(
            ("asr", self.model_name, self.device, self.compute_type),
            lambda: whisperx.load_model(self.model_name, self.device, compute_type=self.compute_type),
        )

    def transcribe(self, audio: Path, *, language: str | None) -> Transcript:
        from whisperx.utils import LANGUAGES

        language = model_language(language, LANGUAGES)
        result = self._asr().transcribe(load_waveform(audio), batch_size=BATCH_SIZE[self.device], language=language)
        segments = tuple(
            Segment(
                start=round(float(s["start"]), 3),
                end=round(float(s["end"]), 3),
                text=s["text"].strip(),
                confidence=_probability(s.get("avg_logprob")),
            )
            for s in result["segments"]
            if s["text"].strip()
        )
        return Transcript(language=language or result["language"], segments=segments)

    def align(self, transcript: Transcript, audio: Path) -> Transcript:
        if not transcript.segments:
            return transcript
        import whisperx

        try:
            model, metadata = _cached(
                ("align", transcript.language, self.device),
                lambda: whisperx.load_align_model(transcript.language, self.device),
            )
        except Exception as exc:  # no wav2vec2 model for this language, or it couldn't be downloaded
            raise StageSkippedError(f"word timings aren't available for language '{transcript.language}'") from exc

        result = whisperx.align(
            [{"start": s.start, "end": s.end, "text": s.text} for s in transcript.segments],
            model,
            metadata,
            load_waveform(audio),
            self.device,
            return_char_alignments=False,
        )
        # Alignment may split a segment into sentences, so the segments are rebuilt from its output.
        segments = []
        for s in result["segments"]:
            text = s["text"].strip()
            if not text:
                continue
            # Words the aligner can't place (e.g. numerals) have no start/end: kept with NULL times.
            words = tuple(
                Word(
                    text=w["word"],
                    start=_rounded(w.get("start")),
                    end=_rounded(w.get("end")),
                    confidence=_rounded(w.get("score")),
                )
                for w in s.get("words", [])
            )
            scores = [w.confidence for w in words if w.confidence is not None]
            segments.append(
                Segment(
                    start=round(float(s["start"]), 3),
                    end=round(float(s["end"]), 3),
                    text=text,
                    confidence=round(sum(scores) / len(scores), 4) if scores else None,
                    words=words,
                )
            )
        return Transcript(language=transcript.language, segments=tuple(segments))


class PyannoteDiarizer:
    """pyannote speaker-diarization-community-1 (a gated model: needs a Hugging Face token whose
    account has accepted the model's terms)."""

    name = "pyannote"

    def __init__(self, settings: Settings) -> None:
        self.token = settings.huggingface_token
        self.device = settings.whisper_device

    def _pipeline(self) -> Any:
        with warnings.catch_warnings():
            # pyannote warns when torchcodec can't load FFmpeg; it's unused, as audio is passed in memory.
            warnings.filterwarnings("ignore", message="torchcodec is not installed correctly")
            from whisperx.diarize import DiarizationPipeline

        return _cached(
            ("diarize", DIARIZATION_MODEL, self.device),
            lambda: DiarizationPipeline(model_name=DIARIZATION_MODEL, token=self.token, device=self.device),
        )

    def diarize(self, transcript: Transcript, audio: Path, *, expected_speakers: int | None) -> Transcript:
        if not transcript.segments:
            return transcript
        try:
            pipeline = self._pipeline()
        except Exception as exc:  # bad token, terms not accepted, offline: the transcript is still good
            raise StageSkippedError("the speaker identification model couldn't be loaded") from exc
        turns = pipeline(load_waveform(audio), num_speakers=expected_speakers)
        return assign_speakers(
            transcript, [(float(t.start), float(t.end), str(t.speaker)) for t in turns.itertuples(index=False)]
        )

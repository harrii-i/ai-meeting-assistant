"""Real speech models on a short synthetic conversation. Opt-in and local only:

    .venv-ml/bin/pytest -m ml          # downloads the models on first run (~1 GB)

Needs the ML packages (requirements-worker-ml.txt), FFmpeg and macOS `say` for the voices.
Diarization also needs HUGGINGFACE_TOKEN for an account that accepted the model's terms.
"""

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.processing.engines import Transcript
from app.processing.speech_models import PyannoteDiarizer, WhisperXEngine

pytestmark = [
    pytest.mark.ml,
    pytest.mark.skipif(importlib.util.find_spec("whisperx") is None, reason="speech packages not installed"),
    pytest.mark.skipif(
        shutil.which("say") is None or shutil.which("ffmpeg") is None, reason="needs macOS say and FFmpeg"
    ),
]

# Each voice talks for several seconds: with only a few seconds of speech per voice, diarization
# can't tell synthetic voices apart (a 3.5 s first turn was heard as one speaker).
LINES = [
    (
        "Samantha",
        "Good morning everyone. Let's review the budget for the third quarter. "
        "We spent twelve thousand dollars on cloud hosting, which is more than we planned.",
    ),
    (
        "Daniel",
        "Thanks. I think we should move the launch to November, because the design review is not finished. "
        "The team also needs two more weeks for testing.",
    ),
    ("Samantha", "Okay. Let's agree on the new date at next week's meeting."),
]


@pytest.fixture(scope="module")
def conversation(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Two voices, one after the other, as the pipeline's normalized audio (16 kHz mono WAV)."""
    work = tmp_path_factory.mktemp("speech")
    parts = []
    for i, (voice, text) in enumerate(LINES):
        part = work / f"{i}.aiff"
        subprocess.run(["say", "-v", voice, "-o", str(part), text], check=True)  # noqa: S603, S607
        parts.append(part)
    out = work / "conversation.wav"
    inputs = [arg for part in parts for arg in ("-i", str(part))]
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *inputs, "-filter_complex",  # noqa: S607
         f"concat=n={len(parts)}:v=0:a=1", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out)],
        check=True,
    )  # fmt: skip
    return out


@pytest.fixture(scope="module")
def transcript(conversation: Path) -> Transcript:
    engine = WhisperXEngine(get_settings())
    return engine.align(engine.transcribe(conversation, language=None), conversation)


def test_transcription_and_word_timings(transcript: Transcript) -> None:
    assert transcript.language == "en"
    text = " ".join(s.text for s in transcript.segments).lower()
    for phrase in ("good morning", "budget", "third quarter", "november", "design review"):
        assert phrase in text
    words = [w for s in transcript.segments for w in s.words]
    starts = [w.start for w in words if w.start is not None and w.end is not None]
    assert len(starts) >= 0.9 * len(words) > 0
    assert starts == sorted(starts)
    assert all(s.confidence is not None and 0 < s.confidence <= 1 for s in transcript.segments)


@pytest.mark.skipif(not os.environ.get("HUGGINGFACE_TOKEN"), reason="HUGGINGFACE_TOKEN not set")
def test_two_voices_become_two_speakers(transcript: Transcript, conversation: Path) -> None:
    labelled = PyannoteDiarizer(get_settings()).diarize(transcript, conversation, expected_speakers=None)

    def speaker_of(phrase: str) -> str | None:
        return next(s.speaker for s in labelled.segments if phrase in s.text.lower())

    # Numbered by first appearance, and the first voice keeps its label when it speaks again.
    assert (speaker_of("morning"), speaker_of("november"), speaker_of("next week")) == (
        "SPEAKER_00",
        "SPEAKER_01",
        "SPEAKER_00",
    )

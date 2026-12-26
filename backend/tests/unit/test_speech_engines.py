"""Speaker assignment and engine selection (no speech models needed)."""

import importlib.util
import math
from pathlib import Path
from typing import Any

import pytest

from app.core.config import get_settings
from app.processing import engines
from app.processing.engines import FakeSpeechEngine, Segment, Transcript, assign_speakers, get_diarizer
from app.processing.errors import ProcessingFailedError, StageSkippedError
from app.processing.speech_models import PyannoteDiarizer, WhisperXEngine


def _transcript(*spans: tuple[float, float]) -> Transcript:
    return Transcript(language="en", segments=tuple(Segment(start=a, end=b, text="x") for a, b in spans))


def _speakers(transcript: Transcript) -> list[str | None]:
    return [s.speaker for s in transcript.segments]


def test_segments_take_the_speaker_who_talks_most_during_them() -> None:
    transcript = _transcript((0, 4), (4, 10), (10, 12))
    turns = [(0.0, 3.0, "B"), (3.0, 5.0, "A"), (5.0, 9.0, "B"), (9.0, 12.0, "A")]
    # (0,4): B 3s vs A 1s; (4,10): B 4s vs A 2s; (10,12): A only.
    assert _speakers(assign_speakers(transcript, turns)) == ["SPEAKER_00", "SPEAKER_00", "SPEAKER_01"]


def test_labels_are_renumbered_by_first_appearance() -> None:
    transcript = _transcript((0, 1), (1, 2), (2, 3))
    turns = [(0.0, 1.0, "SPEAKER_03"), (1.0, 2.0, "SPEAKER_00"), (2.0, 3.0, "SPEAKER_03")]
    assert _speakers(assign_speakers(transcript, turns)) == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"]


def test_segments_without_overlap_take_the_nearest_turn() -> None:
    transcript = _transcript((0, 1), (5, 6), (20, 21))
    turns = [(1.5, 3.0, "A"), (6.5, 7.0, "B")]
    assert _speakers(assign_speakers(transcript, turns)) == ["SPEAKER_00", "SPEAKER_01", "SPEAKER_01"]


def test_no_usable_turns_leaves_the_transcript_alone() -> None:
    transcript = _transcript((0, 1))
    assert assign_speakers(transcript, []) is transcript
    assert assign_speakers(transcript, [(2.0, 2.0, "A")]) is transcript  # zero-length turns are ignored
    empty = Transcript(language="en")
    assert assign_speakers(empty, [(0.0, math.inf, "A")]) is empty


def test_engine_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings().model_copy(update={"transcription_engine": "fake", "huggingface_token": "hf_x"})
    assert isinstance(engines.get_speech_engine(settings), FakeSpeechEngine)
    assert get_diarizer(settings) is None  # fake mode never loads models

    real = settings.model_copy(update={"transcription_engine": "whisperx", "huggingface_token": None})
    assert get_diarizer(real) is None  # no token: speaker identification is skipped
    diarizer = get_diarizer(real.model_copy(update={"huggingface_token": "hf_x"}))
    assert isinstance(diarizer, PyannoteDiarizer) and diarizer.token == "hf_x"

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: object() if name == "whisperx" else None)
    engine = engines.get_speech_engine(real)
    assert isinstance(engine, WhisperXEngine) and engine.model_name == real.whisper_model

    monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
    with pytest.raises(ProcessingFailedError) as failure:
        engines.get_speech_engine(real)
    assert failure.value.user_message == "Speech recognition isn't available on this server."


def test_diarizer_skips_when_the_model_cannot_load(monkeypatch: pytest.MonkeyPatch) -> None:
    diarizer = PyannoteDiarizer(get_settings().model_copy(update={"huggingface_token": "hf_bad"}))

    def refuse() -> Any:
        raise RuntimeError("401 Unauthorized: accept the model's terms")

    monkeypatch.setattr(diarizer, "_pipeline", refuse)
    with pytest.raises(StageSkippedError) as skip:
        diarizer.diarize(_transcript((0, 1)), Path("unused.wav"), expected_speakers=None)
    assert skip.value.reason == "the speaker identification model couldn't be loaded"
    # Nothing to label: no model is loaded at all.
    empty = Transcript(language="en")
    assert diarizer.diarize(empty, Path("unused.wav"), expected_speakers=2) is empty


def test_alignment_of_nothing_needs_no_model() -> None:
    engine = WhisperXEngine(get_settings())
    empty = Transcript(language="en")
    assert engine.align(empty, Path("unused.wav")) is empty


WHISPER_CODES = {"en", "de", "pt", "yue", "haw"}


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(None, None), ("en", "en"), ("en-US", "en"), ("pt-BR", "pt"), ("yue", "yue"), ("de-at", "de")],
)
def test_requested_languages_map_onto_the_models_codes(requested: str | None, expected: str | None) -> None:
    assert engines.model_language(requested, WHISPER_CODES) == expected


@pytest.mark.parametrize("requested", ["eng", "xx", "zz-ZZ"])
def test_languages_the_model_does_not_know_fail_with_a_reason(requested: str) -> None:
    with pytest.raises(ProcessingFailedError) as failure:
        engines.model_language(requested, WHISPER_CODES)
    assert requested in failure.value.user_message

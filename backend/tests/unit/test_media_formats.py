import pytest

from app.services.media_formats import (
    ACCEPTED_EXTENSIONS,
    MAX_FILENAME_LENGTH,
    Container,
    container_for_extension,
    display_filename,
    is_acceptable_mime_type,
    sniff_container,
)

WAV = b"RIFF\x24\x08\x00\x00WAVEfmt "
MP3_ID3 = b"ID3\x04\x00\x00\x00\x00\x00\x00\x00\x00"
MP3_FRAME = b"\xff\xfb\x90\x64" + b"\x00" * 8
AAC_ADTS = b"\xff\xf1\x50\x80" + b"\x00" * 8
FLAC = b"fLaC\x00\x00\x00\x22" + b"\x00" * 4
OGG = b"OggS\x00\x02" + b"\x00" * 6
MP4 = b"\x00\x00\x00\x20ftypisom\x00\x00"
MOV_OLD = b"\x00\x00\x00\x08wide\x00\x00\x00\x00"
WEBM = b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81" + b"\x00" * 4


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (WAV, Container.WAV),
        (MP3_ID3, Container.MPEG_AUDIO),
        (MP3_FRAME, Container.MPEG_AUDIO),
        (AAC_ADTS, Container.MPEG_AUDIO),
        (FLAC, Container.FLAC),
        (OGG, Container.OGG),
        (MP4, Container.ISO_BMFF),
        (MOV_OLD, Container.ISO_BMFF),
        (WEBM, Container.MATROSKA),
        (b"", None),
        (b"RIFF\x00\x00\x00\x00AVI ", None),  # RIFF, but video, not WAVE
        (b"%PDF-1.7\n%\xe2\xe3", None),
        (b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0d", None),
        (b"hello world!", None),
    ],
)
def test_sniff_container(head: bytes, expected: Container | None) -> None:
    assert sniff_container(head) is expected


def test_every_extension_maps_to_a_container() -> None:
    assert ACCEPTED_EXTENSIONS
    for ext in ACCEPTED_EXTENSIONS:
        assert container_for_extension(f"meeting{ext.upper()}") is not None


@pytest.mark.parametrize("name", ["notes.txt", "meeting", "archive.mp3.zip", ".mp3x"])
def test_unknown_extensions(name: str) -> None:
    assert container_for_extension(name) is None


@pytest.mark.parametrize(
    ("mime", "ok"),
    [
        (None, True),
        ("", True),
        ("application/octet-stream", True),
        ("audio/mpeg", True),
        ("audio/x-m4a", True),
        ("video/quicktime", True),
        ("Audio/WAV; codecs=1", True),
        ("text/plain", False),
        ("image/png", False),
        ("application/pdf", False),
    ],
)
def test_mime_types(mime: str | None, ok: bool) -> None:
    assert is_acceptable_mime_type(mime) is ok


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("standup.mp3", "standup.mp3"),
        ("../../etc/passwd.mp3", "passwd.mp3"),
        ("C:\\Users\\me\\Desktop\\call.m4a", "call.m4a"),
        ("  bad\x00name\x1f.wav  ", "badname.wav"),
        ("", "recording"),
        (None, "recording"),
        ("..", "recording"),
        ("dir/", "recording"),
    ],
)
def test_display_filename(raw: str | None, expected: str) -> None:
    assert display_filename(raw) == expected


def test_display_filename_truncates_but_keeps_extension() -> None:
    name = display_filename("x" * 400 + ".webm")
    assert len(name) == MAX_FILENAME_LENGTH and name.endswith(".webm")

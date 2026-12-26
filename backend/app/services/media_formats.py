"""Recording formats accepted for upload.

A file is accepted only when its extension, its declared MIME type and its first bytes (the
container signature) agree. The signature is the check that matters: extensions and MIME types
are chosen by the client. Decoding problems inside a valid container (corrupt streams, no audio
track, over-long recordings) are found later by ffprobe in the transcription worker.
"""

import re
import unicodedata
from enum import StrEnum
from pathlib import PurePosixPath

# Enough to identify every container below.
SIGNATURE_BYTES = 12


class Container(StrEnum):
    WAV = "wav"
    MPEG_AUDIO = "mpeg_audio"  # MP3, and AAC in ADTS framing
    FLAC = "flac"
    OGG = "ogg"  # Vorbis, Opus
    ISO_BMFF = "iso_bmff"  # MP4, M4A, MOV
    MATROSKA = "matroska"  # MKV, WebM


EXTENSION_CONTAINERS: dict[str, Container] = {
    ".wav": Container.WAV,
    ".mp3": Container.MPEG_AUDIO,
    ".aac": Container.MPEG_AUDIO,
    ".flac": Container.FLAC,
    ".ogg": Container.OGG,
    ".oga": Container.OGG,
    ".opus": Container.OGG,
    ".m4a": Container.ISO_BMFF,
    ".mp4": Container.ISO_BMFF,
    ".mov": Container.ISO_BMFF,
    ".webm": Container.MATROSKA,
    ".mkv": Container.MATROSKA,
}

ACCEPTED_EXTENSIONS: tuple[str, ...] = tuple(sorted(EXTENSION_CONTAINERS))

# The first box of an MP4/MOV file. Most start with "ftyp"; older QuickTime files may not.
_ISO_BMFF_BOXES = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot"}
# Browsers send no type, a generic one, or audio/* / video/* for media.
_GENERIC_MIME_TYPES = {"", "application/octet-stream", "binary/octet-stream"}
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
MAX_FILENAME_LENGTH = 255
DEFAULT_FILENAME = "recording"


def sniff_container(head: bytes) -> Container | None:
    """Identify the container from the file's first bytes, or None if unrecognised."""
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return Container.WAV
    if head[:4] == b"fLaC":
        return Container.FLAC
    if head[:4] == b"OggS":
        return Container.OGG
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return Container.MATROSKA
    if len(head) >= 8 and head[4:8] in _ISO_BMFF_BOXES:
        return Container.ISO_BMFF
    if head[:3] == b"ID3":  # ID3v2 tag in front of MP3 (or ADTS AAC) frames
        return Container.MPEG_AUDIO
    if len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:  # MPEG/ADTS frame sync
        return Container.MPEG_AUDIO
    return None


def extension_of(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower()


def container_for_extension(filename: str) -> Container | None:
    return EXTENSION_CONTAINERS.get(extension_of(filename))


def is_acceptable_mime_type(mime_type: str | None) -> bool:
    mime = (mime_type or "").split(";", 1)[0].strip().lower()
    return mime in _GENERIC_MIME_TYPES or mime.startswith(("audio/", "video/"))


def display_filename(raw: str | None) -> str:
    """The client's filename made safe to store and show: no directories, no control characters.

    Only ever used for display. Files are stored under generated keys, never under this name.
    """
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _CONTROL_CHARS.sub("", unicodedata.normalize("NFC", name)).strip()
    if not name or name in {".", ".."}:
        return DEFAULT_FILENAME
    if len(name) > MAX_FILENAME_LENGTH:
        suffix = PurePosixPath(name).suffix
        suffix = suffix if len(suffix) <= 16 else ""
        name = name[: MAX_FILENAME_LENGTH - len(suffix)] + suffix
    return name

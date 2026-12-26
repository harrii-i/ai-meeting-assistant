from typing import Any


class ProcessingFailedError(Exception):
    """An expected failure: this recording can't be processed. Retrying won't help without a new file.

    ``user_message`` is shown to the meeting's owner; ``detail`` is for logs and the job record.
    ``meeting_updates`` are facts learned before failing (e.g. the duration of an over-long file).
    """

    def __init__(self, user_message: str, detail: str | None = None, **meeting_updates: Any) -> None:
        super().__init__(detail or user_message)
        self.user_message = user_message
        self.detail = detail or user_message
        self.meeting_updates = meeting_updates


class JobStoppedError(Exception):
    """The job was cancelled, deleted, or taken over by another run: stop without writing anything."""


class StageSkippedError(Exception):
    """An optional stage (alignment, diarization) can't run for this recording or on this server.

    The transcript is still usable, so the job carries on and records the stage as skipped
    with ``reason`` (shown to the owner in the stage list).
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
